"""Outils partages par les tests des microservices.

Chaque microservice a son propre paquet `app` : les tests d'un service tournent donc dans un
processus pytest a part (voir scripts/run-tests.sh). Ce module prepare l'environnement AVANT
l'import de `app` (base de test, stockage local temporaire, pas de Kafka).
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"

ADMIN_ID = "11111111-1111-1111-1111-111111111111"
TEACHER_ID = "22222222-2222-2222-2222-222222222222"
MODULE_ID = "33333333-3333-3333-3333-333333333333"
S001, S002, S003 = ("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
                    "cccccccc-cccc-cccc-cccc-cccccccccccc")

# Base PostgreSQL de test (CI : conteneur service "postgres"). Les tests qui en ont besoin sont
# ignores si elle ne repond pas.
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL",
                              "postgresql+psycopg2://attendance:attendance_pwd@localhost:5432/attendance_test")


def setup_service(name: str) -> None:
    sys.path.insert(0, str(ROOT / "services" / name))
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
    os.environ["STORAGE_BACKEND"] = "local"
    os.environ.setdefault("LOCAL_STORAGE_PATH", tempfile.mkdtemp(prefix=f"{name}-storage-"))
    os.environ.setdefault("JWT_SECRET", "test-secret")
    os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = ""


def reset_database() -> bool:
    """Recree le schema public a partir de sql/001_schema.sql et sql/002_seed.sql.
    Renvoie False si la base de test n'est pas joignable."""
    from sqlalchemy import create_engine, text
    try:
        engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
            for f in sorted(SQL_DIR.glob("*.sql")):
                conn.exec_driver_sql(f.read_text(encoding="utf-8-sig"))
        engine.dispose()
        return True
    except Exception as e:  # base absente : on ignore les tests d'integration
        print(f"[tests] base de test indisponible ({e.__class__.__name__}) : tests d'integration ignores")
        return False


def bearer(role: str) -> dict:
    """En-tete Authorization avec un JWT signe par le service teste."""
    from app.security import create_access_token
    sub = {"admin": ADMIN_ID, "teacher": TEACHER_ID}.get(role, "99999999-9999-9999-9999-999999999999")
    return {"Authorization": "Bearer " + create_access_token({"sub": sub, "role": role, "name": role})}


def jpeg_bytes() -> bytes:
    """Contenu de fichier pour les envois (les services ne decodent pas l'image a l'envoi)."""
    return b"\xff\xd8\xff\xe0" + b"test-image" * 10
