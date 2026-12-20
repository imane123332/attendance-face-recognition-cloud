"""Test de bout en bout sur la pile docker-compose qui tourne (vrais modeles Hugging Face, Kafka, PostgreSQL).

    docker compose up -d --build
    E2E=1 python -m pytest -q tests/e2e

Photos de test : jeu de donnees public du depot serengil/deepface (MIT), telecharge a la demande,
jamais stocke dans ce depot. S001 = personne A, S002 = personne B, S003 = personne C ;
la photo de groupe contient A et B (photos differentes de leurs references) -> S001 P, S002 P, S003 A.
"""
import os
import time
import uuid
from pathlib import Path

import pytest

if os.getenv("E2E") != "1":
    pytest.skip("test de bout en bout : lancer avec E2E=1 sur une pile demarree", allow_module_level=True)

httpx = pytest.importorskip("httpx")
cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

AUTH = os.getenv("E2E_AUTH_URL", "http://localhost:8001")
STUDENT = os.getenv("E2E_STUDENT_URL", "http://localhost:8002")
ATTENDANCE = os.getenv("E2E_ATTENDANCE_URL", "http://localhost:8004")
FACE = os.getenv("E2E_FACE_URL", "http://localhost:8003")

DATASET = "https://raw.githubusercontent.com/serengil/deepface/73ca5234be96736e63bc3488303f34605474b465/tests/unit/dataset/"
CACHE = Path(os.getenv("E2E_IMAGES_DIR", Path.home() / ".cache" / "attendance-e2e"))
MODULE = "33333333-3333-3333-3333-333333333333"
STUDENTS = {"S001": ("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "img1.jpg"),
            "S002": ("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "img8.jpg"),
            "S003": ("cccccccc-cccc-cccc-cccc-cccccccccccc", "img3.jpg")}


def image(name: str) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / name
    if not p.exists():
        r = httpx.get(DATASET + name, timeout=60, follow_redirects=True)
        r.raise_for_status()
        p.write_bytes(r.content)
    return p.read_bytes()


def group_photo() -> bytes:
    """Photo de groupe : img2 (personne A) et img9 (personne B) cote a cote."""
    faces = [cv2.imdecode(np.frombuffer(image(n), np.uint8), cv2.IMREAD_COLOR) for n in ("img2.jpg", "img9.jpg")]
    h = 600
    faces = [cv2.resize(f, (int(f.shape[1] * h / f.shape[0]), h)) for f in faces]
    ok, buf = cv2.imencode(".jpg", cv2.hconcat(faces))
    assert ok
    return buf.tobytes()


def wait_ready(timeout=300):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(FACE + "/health", timeout=5).json().get("loaded") and \
                    all(httpx.get(u + "/health", timeout=5).status_code == 200 for u in (AUTH, STUDENT, ATTENDANCE)):
                return
        except Exception:
            pass
        time.sleep(3)
    pytest.fail("services not ready")


def test_photo_to_attendance_sheet():
    wait_ready()
    tok = httpx.post(AUTH + "/auth/login", json={"email": "teacher@demo.local", "password": "teacher123"}).json()
    h = {"Authorization": "Bearer " + tok["access_token"]}

    for number, (sid, ref) in STUDENTS.items():
        r = httpx.post(f"{STUDENT}/students/{sid}/reference-photo", headers=h,
                       files={"file": (ref, image(ref), "image/jpeg")}, timeout=60)
        assert r.status_code == 200, (number, r.text)

    csv_list = "student_number\nS001\nS002\nS003\n".encode()
    ol = httpx.post(f"{STUDENT}/modules/{MODULE}/official-list", headers=h,
                    data={"session_date": "2026-12-20", "session_label": f"e2e-{uuid.uuid4().hex[:8]}"},
                    files={"file": ("liste.csv", csv_list, "text/csv")}).json()
    assert ol["missing_student_numbers"] == []

    s = httpx.post(f"{ATTENDANCE}/sessions", headers=h, timeout=60,
                   data={"module_id": MODULE, "session_date": "2026-12-20", "official_list_id": ol["official_list_id"]},
                   files={"photo": ("groupe.jpg", group_photo(), "image/jpeg")}).json()
    session_id = s["session_id"]

    status = None
    for _ in range(90):
        status = httpx.get(f"{ATTENDANCE}/sessions/{session_id}", headers=h).json()["status"]
        if status in ("COMPLETED", "FAILED"):
            break
        time.sleep(2)
    assert status == "COMPLETED"

    records = {r["student_number"]: r["status"]
               for r in httpx.get(f"{ATTENDANCE}/sessions/{session_id}/records", headers=h).json()}
    assert records == {"S001": "P", "S002": "P", "S003": "A"}

    csv_text = httpx.get(f"{ATTENDANCE}/sessions/{session_id}/export.csv", headers=h).text
    assert csv_text.startswith("student_number,first_name,last_name,status,confidence,source")
    assert httpx.get(f"{ATTENDANCE}/sessions/{session_id}/export.csv").status_code == 401
