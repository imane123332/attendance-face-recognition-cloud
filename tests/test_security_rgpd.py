"""Securite : correspondance des roles Keystone, validation de jeton, verrouillage des connexions,
secret JWT en production. (Les parcours RGPD avec Swift et PostgreSQL sont verifies de bout en bout,
voir docs/securite-rgpd.md.)"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "auth-service"))
pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from fastapi import HTTPException  # noqa: E402

from app import config, keystone  # noqa: E402


def test_role_map_keeps_strongest_role():
    m = "attendance_admin:admin,admin:admin,teacher:teacher,member:student"
    assert keystone.map_roles(["member"], m) == "student"
    assert keystone.map_roles(["member", "teacher"], m) == "teacher"
    assert keystone.map_roles(["reader", "Attendance_Admin", "member"], m) == "admin"
    assert keystone.map_roles(["reader"], m) is None
    # une valeur inconnue a droite est ignoree (pas d'elevation de privilege par erreur de config)
    assert keystone.map_roles(["member"], "member:root") is None


def _token(project="attendance", roles=("teacher",)):
    return {"project": {"name": project}, "roles": [{"name": r} for r in roles],
            "user": {"id": "a1b2c3", "name": "prof.alami"}}


def test_identity_requires_attendance_project_and_allowed_role():
    ident = keystone.identity_from_token(_token())
    assert ident == {"keystone_user_id": "a1b2c3", "name": "prof.alami", "role": "teacher", "keystone_roles": ["teacher"]}
    with pytest.raises(HTTPException) as e:
        keystone.identity_from_token(_token(project="admin"))
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        keystone.identity_from_token(_token(roles=("reader",)))
    assert e.value.status_code == 403


def test_validate_token_calls_keystone_with_subject_token(monkeypatch):
    seen = {}

    def fake_get(url, headers, timeout):
        seen.update(url=url, headers=headers)
        if headers["X-Subject-Token"] == "good":
            return httpx.Response(200, json={"token": _token()})
        return httpx.Response(404, json={"error": {"code": 404}})

    monkeypatch.setattr(keystone.settings, "os_auth_url", "http://keystone:5000/v3/")
    monkeypatch.setattr(keystone.httpx, "get", fake_get)
    assert keystone.validate_token("good")["user"]["id"] == "a1b2c3"
    assert seen["url"] == "http://keystone:5000/v3/auth/tokens"
    with pytest.raises(HTTPException) as e:
        keystone.validate_token("expired")
    assert e.value.status_code == 401


def test_password_login_is_scoped_to_attendance_project(monkeypatch):
    sent = {}

    def fake_post(url, json, timeout):
        sent.update(json)
        return httpx.Response(201, headers={"X-Subject-Token": "tok123"}, json={"token": {}})

    monkeypatch.setattr(keystone.httpx, "post", fake_post)
    assert keystone.password_to_token("prof.alami", "pw") == "tok123"
    assert sent["auth"]["scope"]["project"]["name"] == "attendance"


def test_keystone_unreachable_gives_502(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(keystone.httpx, "get", boom)
    with pytest.raises(HTTPException) as e:
        keystone.validate_token("x")
    assert e.value.status_code == 502


def test_production_refuses_default_jwt_secret(monkeypatch):
    monkeypatch.setattr(config.settings, "app_env", "production")
    monkeypatch.setattr(config.settings, "jwt_secret", config.DEFAULT_JWT_SECRET)
    with pytest.raises(RuntimeError):
        config.check_production_settings()
    monkeypatch.setattr(config.settings, "jwt_secret", "a-long-random-secret")
    config.check_production_settings()


def test_cors_origins_parsing(monkeypatch):
    monkeypatch.setattr(config.settings, "cors_origins", " https://a.example , https://b.example ,")
    assert config.cors_origin_list() == ["https://a.example", "https://b.example"]
    monkeypatch.setattr(config.settings, "cors_origins", "")
    assert config.cors_origin_list() == ["*"]


class _Result:
    def __init__(self, row):
        self.row = row

    def mappings(self):
        return self

    def fetchone(self):
        return self.row


class _FakeDB:
    row = {"id": "u1", "email": "teacher@demo.local", "full_name": "Prof", "role": "teacher",
           "password_hash": "$2b$12$demo_hash_replace", "is_active": True}

    def execute(self, *a, **k):
        return _Result(self.row)


def test_login_lockout_and_demo_accounts_switch(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    from app.db import get_db

    main.app.dependency_overrides[get_db] = lambda: _FakeDB()
    main._failures.clear()
    monkeypatch.setattr(main.settings, "login_max_failures", 3)
    c = TestClient(main.app)
    try:
        ok = {"email": "teacher@demo.local", "password": "teacher123"}
        bad = {"email": "teacher@demo.local", "password": "nope"}
        assert c.post("/auth/login", json=ok).status_code == 200
        assert [c.post("/auth/login", json=bad).status_code for _ in range(3)] == [401, 401, 401]
        assert c.post("/auth/login", json=ok).status_code == 429  # verrouille, meme avec le bon mot de passe
        main._failures.clear()
        monkeypatch.setattr(main.settings, "allow_demo_accounts", False)
        assert c.post("/auth/login", json=ok).status_code == 401
        # creation de compte : jamais anonyme
        assert c.post("/auth/register", json={"email": "x@x", "full_name": "x", "password": "password1"}).status_code == 401
    finally:
        main.app.dependency_overrides.clear()
        main._failures.clear()
