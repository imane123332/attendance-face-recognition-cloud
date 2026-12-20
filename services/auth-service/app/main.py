import logging
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import json
from sqlalchemy import text
from .config import settings, cors_origin_list, check_production_settings
from .observability import setup_observability
from prometheus_client import Counter
from .db import get_db
from .security import create_access_token, verify_password, hash_password, get_current_user, require_role
from . import keystone
import threading, time

app = FastAPI(title="Auth Service", version="1.0.0")
setup_observability(app, "auth-service", log_level=settings.log_level)
LOGINS = Counter("auth_logins_total", "Login attempts", ["result"])

check_production_settings()
app.add_middleware(CORSMiddleware, allow_origins=cors_origin_list(), allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

class LoginRequest(BaseModel):
    email: str
    password: str

class RegisterRequest(BaseModel):
    email: str
    full_name: str
    password: str = Field(min_length=8)
    role: str = "teacher"

class KeystoneLoginRequest(BaseModel):
    username: str
    password: str
    domain: str = "Default"

class KeystoneTokenRequest(BaseModel):
    token: str

DEMO_HASH = "$2b$12$demo_hash_replace"
DEMO_PASSWORDS = ("admin123", "teacher123")

# --- protection contre la force brute (par replica, en memoire) ---
_failures: dict[str, list[float]] = {}
_failures_lock = threading.Lock()

def _recent_failures(email: str) -> list[float]:
    now = time.time()
    with _failures_lock:
        hits = [t for t in _failures.get(email, []) if now - t < settings.login_lockout_seconds]
        _failures[email] = hits
        return hits

def _record_failure(email: str):
    with _failures_lock:
        _failures.setdefault(email, []).append(time.time())

@app.get("/health")
def health():
    return {"status": "ok", "service": "auth-service"}

@app.post("/auth/register")
def register(body: RegisterRequest, db=Depends(get_db), admin=Depends(require_role("admin"))):
    """Creation de compte local : reservee aux administrateurs (en production, preferer Keystone)."""
    if body.role not in ("admin","teacher","student"):
        raise HTTPException(400, "Invalid role")
    exists = db.execute(text("SELECT id FROM users WHERE email=:e"), {"e": body.email}).fetchone()
    if exists:
        raise HTTPException(409, "User already exists")
    db.execute(text("""
        INSERT INTO users (email, full_name, role, password_hash)
        VALUES (:e, :n, :r, :p)
    """), {"e": body.email, "n": body.full_name, "r": body.role, "p": hash_password(body.password)})
    db.execute(text("""
        INSERT INTO audit_logs (actor_user_id, action, entity_type, details)
        VALUES (CAST(:a AS uuid), 'CREATE_USER', 'user', CAST(:d AS jsonb))
    """), {"a": admin.get("sub"), "d": json.dumps({"role": body.role})})
    db.commit()
    return {"message": "registered"}

@app.post("/auth/login")
def login(body: LoginRequest, db=Depends(get_db)):
    email = body.email.strip().lower()
    if len(_recent_failures(email)) >= settings.login_max_failures:
        LOGINS.labels("locked").inc()
        raise HTTPException(429, "Too many failed attempts, try again later")
    row = db.execute(text("SELECT id::text, email, full_name, role, password_hash, is_active FROM users WHERE lower(email)=:e"), {"e": email}).mappings().fetchone()
    ok = False
    if row and row["is_active"] and row["password_hash"]:
        if row["password_hash"] == DEMO_HASH:
            # comptes de demonstration (002_seed.sql) : a desactiver en production
            ok = settings.allow_demo_accounts and body.password in DEMO_PASSWORDS
        else:
            ok = verify_password(body.password, row["password_hash"])
    if not ok:
        _record_failure(email)
        LOGINS.labels("failure").inc()
        raise HTTPException(401, "Invalid credentials")
    with _failures_lock:
        _failures.pop(email, None)
    LOGINS.labels("success").inc()
    token = create_access_token({"sub": row["id"], "email": row["email"], "role": row["role"], "name": row["full_name"]})
    return {"access_token": token, "token_type": "bearer", "role": row["role"], "name": row["full_name"]}

@app.get("/auth/me")
def me(user=Depends(get_current_user)):
    return user

def _issue_from_keystone(db, ks_token_data: dict) -> dict:
    ident = keystone.identity_from_token(ks_token_data)
    user_id = keystone.upsert_keystone_user(db, ident)
    LOGINS.labels("keystone").inc()
    jwt_token = create_access_token({"sub": user_id, "email": None, "role": ident["role"],
                                     "name": ident["name"], "keystone": True})
    return {"access_token": jwt_token, "token_type": "bearer", "role": ident["role"], "name": ident["name"],
            "keystone_roles": ident["keystone_roles"]}

@app.post("/auth/keystone/login")
def keystone_login(body: KeystoneLoginRequest, db=Depends(get_db)):
    """Connexion avec un compte Keystone (projet attendance) ; le role vient de Keystone."""
    ks_token = keystone.password_to_token(body.username, body.password, body.domain)
    return _issue_from_keystone(db, keystone.validate_token(ks_token))

@app.post("/auth/keystone/validate")
def keystone_validate(body: KeystoneTokenRequest, db=Depends(get_db)):
    """Echange un jeton Keystone deja obtenu (ex. `openstack token issue`) contre un JWT applicatif."""
    return _issue_from_keystone(db, keystone.validate_token(body.token))
