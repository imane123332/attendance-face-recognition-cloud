"""attendance-service contre une vraie base : seance, calcul P/A, correction manuelle, retention.
Kafka est remplace par une liste en memoire."""
from pathlib import Path

import pytest

pytest.importorskip("psycopg2")
pytest.importorskip("kafka")
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import main  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.security import create_access_token  # noqa: E402

client = TestClient(main.app)


@pytest.fixture
def events(monkeypatch):
    sent = []
    monkeypatch.setattr(main, "publish_event", lambda topic, key, payload: sent.append((topic, payload)))
    return sent


def q(sql, **params):
    db = SessionLocal()
    try:
        res = db.execute(text(sql), params)
        rows = res.fetchall() if res.returns_rows else []
        db.commit()
        return rows
    finally:
        db.close()


def create_session(t, official_list_id=None):
    data = {"module_id": t.MODULE_ID, "session_date": "2026-12-20"}
    if official_list_id:
        data["official_list_id"] = official_list_id
    r = client.post("/sessions", headers=t.bearer("teacher"), data=data,
                    files={"photo": ("group.jpg", t.jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 200, r.text
    return r.json()


def statuses(session_id):
    return dict(q("""SELECT st.student_number, r.status || '/' || r.source FROM attendance_records r
                     JOIN students st ON st.id = r.student_id WHERE r.session_id = :s""", s=session_id))


def recognized(t, session_id, ids):
    main._handle_face_recognized({"session_id": session_id, "recognized_student_ids": ids,
                                  "confidences": {i: 0.8 for i in ids},
                                  "matches": [{"student_id": i, "matched": True, "confidence": 0.8, "face_index": n}
                                              for n, i in enumerate(ids)]})


def test_session_stores_photo_and_publishes_event(db_ready, events):
    t = db_ready
    assert client.post("/sessions", data={"module_id": t.MODULE_ID, "session_date": "2026-12-20"},
                       files={"photo": ("g.jpg", b"x", "image/jpeg")}).status_code == 401
    s = create_session(t)
    assert s["status"] == "PROCESSING"
    assert (Path(settings.local_storage_path) / settings.swift_container_photos / s["object_key"]).exists()
    topic, payload = events[0]
    assert topic == settings.kafka_topic_photo_uploaded
    assert payload["session_id"] == s["session_id"] and payload["swift_object_key"] == s["object_key"]


def test_recognition_result_gives_present_absent_sheet(db_ready, events):
    t = db_ready
    s = create_session(t)["session_id"]
    recognized(t, s, [t.S001])
    assert statuses(s) == {"S001": "P/AUTO", "S002": "A/AUTO", "S003": "A/AUTO"}
    assert client.get(f"/sessions/{s}", headers=t.bearer("teacher")).json()["status"] == "COMPLETED"
    topic, sheet = events[-1]
    assert topic == settings.kafka_topic_sheet_generated
    assert (sheet["present"], sheet["absent"], sheet["total"]) == (1, 2, 3)


def test_official_list_limits_the_roster(db_ready, events):
    t = db_ready
    ol = q("""INSERT INTO official_lists (module_id, session_date, session_label) VALUES (:m, '2026-12-20', 'TP')
              RETURNING id::text""", m=t.MODULE_ID)[0][0]
    q("INSERT INTO official_list_items (official_list_id, student_id) VALUES (:l, :a), (:l, :c)", l=ol, a=t.S001, c=t.S003)
    s = create_session(t, official_list_id=ol)["session_id"]
    recognized(t, s, [t.S001, t.S002])  # S002 present mais pas sur la liste officielle
    assert statuses(s) == {"S001": "P/AUTO", "S003": "A/AUTO"}


def test_manual_correction_is_audited_and_survives_kafka_replay(db_ready, events):
    t = db_ready
    s = create_session(t)["session_id"]
    recognized(t, s, [t.S001])
    url = f"/sessions/{s}/records/{t.S002}"
    assert client.patch(url, headers=t.bearer("teacher"), json={"status": "X"}).status_code == 422
    assert client.patch(url, headers=t.bearer("student"), json={"status": "P"}).status_code == 403
    other = {"Authorization": "Bearer " + create_access_token(
        {"sub": "44444444-4444-4444-4444-444444444444", "role": "teacher"})}
    assert client.patch(url, headers=other, json={"status": "P"}).status_code == 403  # pas son module
    r = client.patch(url, headers=t.bearer("teacher"), json={"status": "P", "reason": "visage cache"})
    assert r.status_code == 200 and r.json()["source"] == "MANUAL"

    recognized(t, s, [t.S001])  # message Kafka rejoue
    assert statuses(s)["S002"] == "P/MANUAL"
    audit = q("SELECT details->>'from', details->>'to' FROM audit_logs WHERE action='MANUAL_ATTENDANCE_CORRECTION'")
    assert audit == [("A", "P")]
    csv_text = client.get(f"/sessions/{s}/export.csv", headers=t.bearer("teacher")).text
    assert "S002,Youssef,El Idrissi,P,,MANUAL" in csv_text.replace("\r", "")


def test_export_and_records_require_teacher(db_ready, events):
    t = db_ready
    s = create_session(t)["session_id"]
    assert client.get(f"/sessions/{s}/export.csv").status_code == 401
    assert client.get(f"/sessions/{s}/records", headers=t.bearer("student")).status_code == 403


def test_retention_purge_deletes_photo_but_keeps_the_sheet(db_ready, events):
    t = db_ready
    s = create_session(t)
    recognized(t, s["session_id"], [t.S001])
    photo = Path(settings.local_storage_path) / settings.swift_container_photos / s["object_key"]
    assert client.post("/admin/retention/purge?older_than_days=0", headers=t.bearer("teacher")).status_code == 403
    r = client.post("/admin/retention/purge?older_than_days=0", headers=t.bearer("admin"))
    assert r.json() == {"older_than_days": 0, "deleted": 1, "errors": 0}
    assert not photo.exists()
    assert len(statuses(s["session_id"])) == 3


def test_retention_skips_sessions_still_processing(db_ready, events):
    t = db_ready
    create_session(t)  # pas de resultat : la seance reste PROCESSING
    r = client.post("/admin/retention/purge?older_than_days=0", headers=t.bearer("admin"))
    assert r.json()["deleted"] == 0
