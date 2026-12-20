"""Connexion via OpenStack Keystone (IAM centralise).

1. On obtient (ou on recoit) un jeton Keystone scope sur le projet `attendance`.
2. On le valide aupres de Keystone (GET /v3/auth/tokens, X-Subject-Token).
3. Les roles Keystone du projet sont traduits en role applicatif (KEYSTONE_ROLE_MAP).
4. L'utilisateur est cree ou mis a jour dans la table users (keystone_user_id), puis l'application
   emet son propre JWT court, compris par tous les microservices.
"""
import httpx
from fastapi import HTTPException
from sqlalchemy import text

from .config import settings

ROLE_PRIORITY = {"admin": 3, "teacher": 2, "student": 1}


def keystone_url(path: str) -> str:
    base = settings.os_auth_url.rstrip("/")
    if not base.endswith("/v3"):
        base += "/v3"
    return base + path


def parse_role_map(raw: str) -> dict[str, str]:
    mapping = {}
    for item in raw.split(","):
        if ":" not in item:
            continue
        ks_role, app_role = (x.strip() for x in item.split(":", 1))
        if ks_role and app_role in ROLE_PRIORITY:
            mapping[ks_role.lower()] = app_role
    return mapping


def map_roles(keystone_roles: list[str], raw_map: str | None = None) -> str | None:
    """Role applicatif le plus fort parmi les roles Keystone, ou None si aucun n'est autorise."""
    mapping = parse_role_map(raw_map if raw_map is not None else settings.keystone_role_map)
    candidates = [mapping[r.lower()] for r in keystone_roles if r.lower() in mapping]
    if not candidates:
        return None
    return max(candidates, key=ROLE_PRIORITY.__getitem__)


def password_to_token(username: str, password: str, domain: str = "Default") -> str:
    """Echange identifiant / mot de passe Keystone contre un jeton scope sur le projet attendance."""
    body = {"auth": {
        "identity": {"methods": ["password"], "password": {"user": {
            "name": username, "domain": {"name": domain}, "password": password}}},
        "scope": {"project": {"name": settings.keystone_project_name,
                              "domain": {"name": settings.os_project_domain_name}}},
    }}
    try:
        r = httpx.post(keystone_url("/auth/tokens"), json=body, timeout=10)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Keystone unavailable: {e.__class__.__name__}")
    if r.status_code != 201:
        raise HTTPException(401, "Invalid Keystone credentials or no role on the attendance project")
    return r.headers["X-Subject-Token"]


def validate_token(token: str) -> dict:
    """Valide un jeton aupres de Keystone. Un jeton a le droit de se valider lui-meme
    (politique Keystone par defaut 'token_subject')."""
    try:
        r = httpx.get(keystone_url("/auth/tokens"),
                      headers={"X-Auth-Token": token, "X-Subject-Token": token}, timeout=10)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Keystone unavailable: {e.__class__.__name__}")
    if r.status_code != 200:
        raise HTTPException(401, "Invalid or expired Keystone token")
    return r.json()["token"]


def identity_from_token(data: dict) -> dict:
    project = data.get("project") or {}
    if project.get("name") != settings.keystone_project_name:
        raise HTTPException(403, f"Token must be scoped to the '{settings.keystone_project_name}' project")
    roles = [r["name"] for r in data.get("roles", [])]
    role = map_roles(roles)
    if not role:
        raise HTTPException(403, "No Keystone role of this project is allowed in the application")
    user = data["user"]
    return {"keystone_user_id": user["id"], "name": user.get("name") or user["id"], "role": role, "keystone_roles": roles}


def upsert_keystone_user(db, ident: dict) -> str:
    """Cree / met a jour l'utilisateur local lie a Keystone ; renvoie users.id.
    Le role est recalcule a chaque connexion : un retrait de role dans Keystone est donc pris en compte."""
    row = db.execute(text("""
        INSERT INTO users (keystone_user_id, email, full_name, role, password_hash)
        VALUES (:k, :e, :n, :r, NULL)
        ON CONFLICT (keystone_user_id) DO UPDATE SET role = EXCLUDED.role, full_name = EXCLUDED.full_name
        RETURNING id::text, is_active
    """), {"k": ident["keystone_user_id"], "e": f"{ident['keystone_user_id']}@keystone.local",
           "n": ident["name"], "r": ident["role"]}).fetchone()
    db.commit()
    if not row[1]:
        raise HTTPException(403, "Account disabled")
    return row[0]
