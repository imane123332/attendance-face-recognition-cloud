import logging
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text
from .config import settings
from .observability import setup_observability
from prometheus_client import Counter
from .db import get_db
from .security import create_access_token, verify_password, hash_password, get_current_user

app = FastAPI(title="Auth Service", version="1.0.0")
setup_observability(app, "auth-service", log_level=settings.log_level)
LOGINS = Counter("auth_logins_total", "Login attempts", ["result"])

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

class LoginRequest(BaseModel):
    email: str
    password: str

class RegisterRequest(BaseModel):
    email: str
    full_name: str
    password: str
    role: str = "teacher"

@app.get("/health")
def health():
    return {"status": "ok", "service": "auth-service"}

@app.post("/auth/register")
def register(body: RegisterRequest, db=Depends(get_db)):
    if body.role not in ("admin","teacher","student"):
        raise HTTPException(400, "Invalid role")
    exists = db.execute(text("SELECT id FROM users WHERE email=:e"), {"e": body.email}).fetchone()
    if exists:
        raise HTTPException(409, "User already exists")
    db.execute(text("""
        INSERT INTO users (email, full_name, role, password_hash)
        VALUES (:e, :n, :r, :p)
    """), {"e": body.email, "n": body.full_name, "r": body.role, "p": hash_password(body.password)})
    db.commit()
    return {"message": "registered"}

@app.post("/auth/login")
def login(body: LoginRequest, db=Depends(get_db)):
    row = db.execute(text("SELECT id::text, email, full_name, role, password_hash, is_active FROM users WHERE email=:e"), {"e": body.email}).mappings().fetchone()
    if not row or not row["is_active"]:
        LOGINS.labels("failure").inc()
        raise HTTPException(401, "Invalid credentials")
    # Demo-friendly: accept the seeded placeholder hash for the demo accounts
    if row["password_hash"] == "$2b$12$demo_hash_replace":
        if body.password not in ("admin123", "teacher123"):
            LOGINS.labels("failure").inc()
            raise HTTPException(401, "Invalid credentials")
    else:
        if not verify_password(body.password, row["password_hash"]):
            LOGINS.labels("failure").inc()
            raise HTTPException(401, "Invalid credentials")
    LOGINS.labels("success").inc()
    token = create_access_token({"sub": row["id"], "email": row["email"], "role": row["role"], "name": row["full_name"]})
    return {"access_token": token, "token_type": "bearer", "role": row["role"], "name": row["full_name"]}

@app.get("/auth/me")
def me(user=Depends(get_current_user)):
    return user

@app.post("/auth/keystone/validate")
def keystone_validate(token: str):
    """Optional: validate a Keystone token via Keystone API (used on DevStack).
    This keeps IAM centralized in Keystone as required by the architecture."""
    import httpx
    try:
        r = httpx.get(f"{settings.os_auth_url.replace('/v3','')}/v3/auth/tokens",
                      headers={"X-Auth-Token": token, "X-Subject-Token": token}, timeout=10)
        if r.status_code not in (200, 201):
            raise HTTPException(401, "Invalid Keystone token")
        data = r.json()["token"]
        user = data["user"]
        role = "teacher"  # map Keystone roles -> app roles in real deployment
        jwt_token = create_access_token({"sub": user["id"], "email": user.get("name"), "role": role, "name": user.get("name"), "keystone": True})
        return {"access_token": jwt_token, "token_type": "bearer", "keystone_user": user}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"Keystone unavailable: {e}")
