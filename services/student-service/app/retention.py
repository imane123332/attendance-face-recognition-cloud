"""Retention des photos de reference (donnees biometriques).

Une photo de reference sert pendant l'annee universitaire. Apres REFERENCE_RETENTION_DAYS jours
(par defaut la valeur Retention-Days posee par Terraform sur le conteneur Swift, 365 jours), la photo
est supprimee de Swift ET la ligne reference_photos (avec son vecteur) est supprimee de la base.
Les deux restent ainsi coherents : Swift ne garde pas d'image orpheline et la base ne garde pas
de vecteur dont la photo a expire. L'etudiant devra fournir une nouvelle photo.
"""
import json
import logging
import threading
import time

from prometheus_client import Counter
from sqlalchemy import text

from .config import settings
from .storage import storage, resolve_retention_days

logger = logging.getLogger(__name__)

PURGED = Counter("retention_reference_photos_purged_total", "Photos de reference supprimees par la retention")
PURGE_ERRORS = Counter("retention_reference_purge_errors_total", "Photos de reference que la purge n'a pas pu supprimer")

BATCH_SIZE = 200
DEFAULT_REFERENCE_RETENTION_DAYS = 0  # sans Terraform ni variable : pas d'expiration


def reference_retention_days() -> int:
    return resolve_retention_days(settings.reference_retention_days, settings.swift_container_references,
                                  DEFAULT_REFERENCE_RETENTION_DAYS)


def purge_expired_references(db, older_than_days: int, actor: str | None = None) -> dict:
    rows = db.execute(text("""
        SELECT id::text, swift_container, swift_object_key FROM reference_photos
        WHERE created_at < NOW() - make_interval(days => :d)
        ORDER BY created_at LIMIT :n
        FOR UPDATE SKIP LOCKED
    """), {"d": older_than_days, "n": BATCH_SIZE}).mappings().all()
    deleted, errors = [], 0
    for r in rows:
        try:
            storage.delete_object(r["swift_container"], r["swift_object_key"])  # 404 ignore (X-Delete-After)
            deleted.append(r["id"])
        except Exception:
            errors += 1
            logger.exception("Retention: suppression Swift impossible pour la reference %s", r["id"])
    if deleted:
        db.execute(text("DELETE FROM reference_photos WHERE id = ANY(CAST(:ids AS uuid[]))"), {"ids": deleted})
    if deleted or errors:
        db.execute(text("""
            INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, details)
            VALUES (CAST(:a AS uuid), 'RETENTION_PURGE', 'reference_photo', NULL, CAST(:d AS jsonb))
        """), {"a": actor, "d": json.dumps({"older_than_days": older_than_days, "deleted": len(deleted), "errors": errors})})
    db.commit()
    PURGED.inc(len(deleted))
    PURGE_ERRORS.inc(errors)
    if deleted:
        logger.info("Retention: %s photo(s) de reference supprimee(s) (> %s jours)", len(deleted), older_than_days)
    return {"older_than_days": older_than_days, "deleted": len(deleted), "errors": errors}


def _loop():
    from .db import SessionLocal
    while True:
        db = SessionLocal()
        try:
            days = reference_retention_days()
            if days > 0:
                purge_expired_references(db, days)
        except Exception:
            logger.exception("Retention: echec de la purge des references")
            db.rollback()
        finally:
            db.close()
        time.sleep(max(60, settings.retention_check_interval_seconds))


def start_retention_worker():
    threading.Thread(target=_loop, daemon=True, name="reference-retention").start()
