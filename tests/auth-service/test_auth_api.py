"""auth-service contre une vraie base : connexion, creation de compte, provisioning Keystone."""
import pytest

pytest.importorskip("psycopg2")
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import keystone, main  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.security import decode_token  # noqa: E402

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _clear_lockout():
    main._failures.clear()
    yield
    main._failures.clear()


def test_demo_login_and_me(db_ready):
    r = client.post("/auth/login", json={"email": "Teacher@demo.local", "password": "teacher123"})
    assert r.status_code == 200 and r.json()["role"] == "teacher"
    me = client.get("/auth/me", headers={"Authorization": "Bearer " + r.json()["access_token"]}).json()
    assert me["sub"] == db_ready.TEACHER_ID
    assert client.post("/auth/login", json={"email": "teacher@demo.local", "password": "bad"}).status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer forged"}).status_code == 401


def test_admin_creates_account_with_hashed_password(db_ready):
    t = db_ready
    body = {"email": "prof2@demo.local", "full_name": "Prof Deux", "password": "s3cret-pass", "role": "teacher"}
    assert client.post("/auth/register", json=body, headers=t.bearer("teacher")).status_code == 403
    assert client.post("/auth/register", json=body, headers=t.bearer("admin")).status_code == 200
    assert client.post("/auth/register", json=body, headers=t.bearer("admin")).status_code == 409
    db = SessionLocal()
    stored = db.execute(text("SELECT password_hash FROM users WHERE email='prof2@demo.local'")).scalar()
    db.close()
    assert stored.startswith("$2b$") and "s3cret-pass" not in stored
    r = client.post("/auth/login", json={"email": "prof2@demo.local", "password": "s3cret-pass"})
    assert r.status_code == 200 and r.json()["role"] == "teacher"


def test_keystone_user_is_provisioned_and_role_follows_keystone(db_ready, monkeypatch):
    token = {"project": {"name": "attendance"}, "roles": [{"name": "member"}],
             "user": {"id": "0123456789abcdef0123456789abcdef", "name": "etudiant.k"}}
    monkeypatch.setattr(keystone, "validate_token", lambda tok: token)

    r = client.post("/auth/keystone/validate", json={"token": "ks"})
    assert r.status_code == 200 and r.json()["role"] == "student"
    sub = decode_token(r.json()["access_token"])["sub"]

    token["roles"] = [{"name": "teacher"}]
    r2 = client.post("/auth/keystone/validate", json={"token": "ks"})
    assert r2.json()["role"] == "teacher"
    assert decode_token(r2.json()["access_token"])["sub"] == sub  # meme utilisateur local
    db = SessionLocal()
    rows = db.execute(text("SELECT role FROM users WHERE keystone_user_id=:k"), {"k": token["user"]["id"]}).fetchall()
    db.close()
    assert rows == [("teacher",)]
