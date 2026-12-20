"""Retention RGPD des photos de seance (minimisation, art. 5.1.e).

Une photo de groupe ne sert qu'a calculer la feuille P/A. Une fois la seance terminee, elle est
supprimee de Swift apres PHOTO_RETENTION_DAYS jours. La feuille P/A (attendance_records) est conservee.

La purge tourne dans chaque replica toutes les RETENTION_CHECK_INTERVAL_SECONDS secondes.
`FOR UPDATE SKIP LOCKED` evite que deux replicas traitent la meme photo.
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

PURGED = Counter("retention_photos_purged_total", "Photos de seance supprimees par la politique de retention")
PURGE_ERRORS = Counter("retention_purge_errors_total", "Photos de seance que la purge n'a pas pu supprimer")

BATCH_SIZE = 200
DEFAULT_PHOTO_RETENTION_DAYS = 30


def photo_retention_days() -> int:
    return resolve_retention_days(settings.photo_retention_days, settings.swift_container_photos,
                                  DEFAULT_PHOTO_RETENTION_DAYS)


def purge_expired_photos(db, older_than_days: int, actor: str | None = None) -> dict:
    """Supprime de Swift (puis de la base) les photos des seances terminees plus vieilles que N jours."""
    rows = db.execute(text("""
        SELECT p.id::text, p.swift_container, p.swift_object_key
        FROM photo_objects p JOIN attendance_sessions s ON s.id = p.session_id
        WHERE s.status IN ('COMPLETED', 'FAILED')
          AND p.created_at < NOW() - make_interval(days => :d)
        ORDER BY p.created_at
        LIMIT :n
        FOR UPDATE OF p SKIP LOCKED
    """), {"d": older_than_days, "n": BATCH_SIZE}).mappings().all()
    deleted, errors = [], 0
    for r in rows:
        try:
            storage.delete_object(r["swift_container"], r["swift_object_key"])
            deleted.append(r["id"])
        except Exception:
            errors += 1
            logger.exception("Retention: suppression Swift impossible pour %s", r["id"])
    if deleted:
        # recognition_results.photo_object_id passe a NULL (ON DELETE SET NULL)
        db.execute(text("DELETE FROM photo_objects WHERE id = ANY(CAST(:ids AS uuid[]))"), {"ids": deleted})
    if deleted or errors:
        db.execute(text("""
            INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, details)
            VALUES (CAST(:a AS uuid), 'RETENTION_PURGE', 'photo_object', NULL, CAST(:d AS jsonb))
        """), {"a": actor, "d": json.dumps({"older_than_days": older_than_days, "deleted": len(deleted), "errors": errors})})
    db.commit()
    PURGED.inc(len(deleted))
    PURGE_ERRORS.inc(errors)
    if deleted:
        logger.info("Retention: %s photo(s) de seance supprimee(s) (> %s jours)", len(deleted), older_than_days)
    return {"older_than_days": older_than_days, "deleted": len(deleted), "errors": errors}


def _loop():
    from .db import SessionLocal
    while True:
        db = SessionLocal()
        try:
            days = photo_retention_days()
            if days > 0:
                purge_expired_photos(db, days)
        except Exception:
            logger.exception("Retention: echec de la purge")
            db.rollback()
        finally:
            db.close()
        time.sleep(max(60, settings.retention_check_interval_seconds))


def start_retention_worker():
    threading.Thread(target=_loop, daemon=True, name="photo-retention").start()
