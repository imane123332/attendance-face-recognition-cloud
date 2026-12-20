"""student-service contre une vraie base PostgreSQL : roles, consentement, RGPD, liste officielle."""
from pathlib import Path

import pytest

pytest.importorskip("psycopg2")
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import main  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402

client = TestClient(main.app)  # sans "with" : les threads de demarrage (retention) ne tournent pas


def q(sql, **params):
    db = SessionLocal()
    try:
        res = db.execute(text(sql), params)
        rows = res.fetchall() if res.returns_rows else []
        db.commit()
        return rows
    finally:
        db.close()


def stored(container, key):
    return (Path(settings.local_storage_path) / container / key).exists()


def upload_reference(t, student_id, role="teacher"):
    return client.post(f"/students/{student_id}/reference-photo", headers=t.bearer(role),
                       files={"file": ("ref.jpg", t.jpeg_bytes(), "image/jpeg")})


def test_reading_students_requires_teacher_or_admin(db_ready):
    t = db_ready
    assert client.get("/students").status_code == 401
    assert client.get("/students", headers=t.bearer("student")).status_code == 403
    r = client.get("/students", headers=t.bearer("teacher"))
    assert r.status_code == 200
    assert {s["student_number"] for s in r.json()} == {"S001", "S002", "S003"}


def test_reference_photo_requires_consent_then_withdrawal_erases_it(db_ready):
    t = db_ready
    r = client.post("/students", headers=t.bearer("teacher"), json={
        "student_number": "S100", "first_name": "Test", "last_name": "Consent", "consent_biometric": False})
    sid = r.json()["id"]
    assert upload_reference(t, sid).status_code == 409

    assert client.put(f"/students/{sid}/consent", headers=t.bearer("teacher"),
                      json={"consent_biometric": True}).status_code == 200
    up = upload_reference(t, sid)
    assert up.status_code == 200
    key = up.json()["object_key"]
    assert stored(settings.swift_container_references, key)

    r = client.put(f"/students/{sid}/consent", headers=t.bearer("teacher"), json={"consent_biometric": False})
    assert r.json()["reference_photos_deleted"] == 1
    assert not stored(settings.swift_container_references, key)
    assert q("SELECT COUNT(*) FROM reference_photos WHERE student_id=:s", s=sid)[0][0] == 0
    assert q("SELECT action FROM audit_logs WHERE entity_id=:s ORDER BY created_at DESC LIMIT 1", s=sid)[0][0] == "CONSENT_WITHDRAWN"


def test_data_export_is_admin_only_and_has_no_biometric_vector(db_ready):
    t = db_ready
    upload_reference(t, t.S001)
    q("UPDATE reference_photos SET embedding='{\"model\":\"m\",\"vector\":[0.123456789,0.987654321]}' WHERE student_id=:s", s=t.S001)
    assert client.get(f"/students/{t.S001}/data-export", headers=t.bearer("teacher")).status_code == 403
    r = client.get(f"/students/{t.S001}/data-export", headers=t.bearer("admin"))
    assert r.status_code == 200
    data = r.json()
    assert data["student"]["student_number"] == "S001"
    assert data["enrollments"][0]["module_code"] == "CLOUD101"
    assert data["reference_photos"][0]["biometric_vector_stored"] is True
    assert "0.123456789" not in r.text and "\"vector\"" not in r.text  # valeurs du vecteur jamais exportees


def test_right_to_erasure_removes_objects_and_rows(db_ready):
    t = db_ready
    key = upload_reference(t, t.S003).json()["object_key"]
    assert client.delete(f"/students/{t.S003}", headers=t.bearer("teacher")).status_code == 403
    r = client.delete(f"/students/{t.S003}", headers=t.bearer("admin"))
    assert r.status_code == 200
    assert r.json()["reference_photos_deleted"] == 1 and r.json()["enrollments"] == 1
    assert not stored(settings.swift_container_references, key)
    assert q("SELECT COUNT(*) FROM students WHERE id=:s", s=t.S003)[0][0] == 0
    assert q("SELECT COUNT(*) FROM enrollments WHERE student_id=:s", s=t.S003)[0][0] == 0
    details = q("SELECT details::text FROM audit_logs WHERE action='ERASE_STUDENT'")[0][0]
    assert "Bennani" not in details and "imane@" not in details  # pas de donnee personnelle dans l'audit
    assert client.delete(f"/students/{t.S003}", headers=t.bearer("admin")).status_code == 404


def test_official_list_reports_unknown_student_numbers(db_ready):
    t = db_ready
    r = client.post(f"/modules/{t.MODULE_ID}/official-list", headers=t.bearer("teacher"),
                    data={"session_date": "2026-12-20", "session_label": "TP1"},
                    files={"file": ("list.csv", b"student_number\nS001\nS002\nS999\n", "text/csv")})
    assert r.status_code == 200
    assert r.json()["added"] == ["S001", "S002"]
    assert r.json()["missing_student_numbers"] == ["S999"]
    items = client.get(f"/official-lists/{r.json()['official_list_id']}/items", headers=t.bearer("teacher")).json()
    assert [i["student_number"] for i in items] == ["S001", "S002"]


def test_reference_retention_purge(db_ready):
    t = db_ready
    key = upload_reference(t, t.S002).json()["object_key"]
    assert client.post("/admin/retention/purge-references?older_than_days=0",
                       headers=t.bearer("teacher")).status_code == 403
    r = client.post("/admin/retention/purge-references?older_than_days=0", headers=t.bearer("admin"))
    assert r.json()["deleted"] == 1
    assert not stored(settings.swift_container_references, key)


def test_audit_log_is_admin_only(db_ready):
    t = db_ready
    upload_reference(t, t.S001)
    assert client.get("/audit-logs", headers=t.bearer("teacher")).status_code == 403
    actions = [a["action"] for a in client.get("/audit-logs", headers=t.bearer("admin")).json()]
    assert "UPLOAD_REFERENCE_PHOTO" in actions
