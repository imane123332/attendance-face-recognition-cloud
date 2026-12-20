"""RGPD : droit d'acces (art. 15/20), retrait du consentement et droit a l'effacement (art. 17).

Les photos de reference sont dans Swift, les metadonnees et les vecteurs biometriques dans
PostgreSQL. L'effacement supprime d'abord les objets Swift : si Swift echoue, la base n'est pas
modifiee et l'operation peut etre relancee (elle est idempotente).
"""
import json
import logging

from fastapi import HTTPException
from prometheus_client import Counter
from sqlalchemy import text

from .storage import storage

logger = logging.getLogger(__name__)

ERASURES = Counter("rgpd_erasures_total", "Demandes RGPD executees", ["kind"])


def audit(db, actor: str | None, action: str, entity_type: str, entity_id: str | None, details: dict):
    """Journal d'audit. Ne jamais y mettre de donnee personnelle (nom, e-mail, photo) : des ids seulement."""
    db.execute(text("""
        INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, details)
        VALUES (CAST(:a AS uuid), :ac, :et, CAST(:eid AS uuid), CAST(:d AS jsonb))
    """), {"a": actor, "ac": action, "et": entity_type, "eid": entity_id, "d": json.dumps(details)})


def get_student_or_404(db, student_id: str):
    row = db.execute(text("""
        SELECT id::text, student_number, first_name, last_name, email, consent_biometric, consent_at, created_at
        FROM students WHERE id = CAST(:id AS uuid)
    """), {"id": student_id}).mappings().fetchone()
    if not row:
        raise HTTPException(404, "Student not found")
    return row


def erase_biometric_data(db, student_id: str) -> int:
    """Supprime les photos de reference (Swift) puis les lignes reference_photos (et leurs vecteurs).
    Ne fait pas de commit : l'appelant decide."""
    photos = db.execute(text("""
        SELECT id::text, swift_container, swift_object_key FROM reference_photos
        WHERE student_id = CAST(:id AS uuid)
    """), {"id": student_id}).mappings().all()
    failed = []
    for p in photos:
        try:
            storage.delete_object(p["swift_container"], p["swift_object_key"])
        except Exception:
            logger.exception("Suppression Swift impossible pour la photo de reference %s", p["id"])
            failed.append(p["id"])
    if failed:
        # rien n'est supprime en base : la demande pourra etre relancee
        raise HTTPException(502, f"Object storage unavailable, {len(failed)} photo(s) not deleted; retry later")
    db.execute(text("DELETE FROM reference_photos WHERE student_id = CAST(:id AS uuid)"), {"id": student_id})
    # les resultats de reconnaissance gardent l'historique mais plus l'identite dans le JSON brut
    db.execute(text("""
        UPDATE recognition_results SET raw_payload = raw_payload - 'student_id' - 'student_number'
        WHERE student_id = CAST(:id AS uuid)
    """), {"id": student_id})
    return len(photos)


def export_student_data(db, student_id: str) -> dict:
    """Toutes les donnees personnelles d'un etudiant, dans un format lisible (JSON).
    Les vecteurs biometriques ne sont pas exportes (on indique seulement s'ils existent)."""
    student = dict(get_student_or_404(db, student_id))
    enrollments = db.execute(text("""
        SELECT m.code AS module_code, m.name AS module_name, e.academic_year
        FROM enrollments e JOIN modules m ON m.id = e.module_id
        WHERE e.student_id = CAST(:id AS uuid) ORDER BY e.academic_year, m.code
    """), {"id": student_id}).mappings().all()
    photos = db.execute(text("""
        SELECT id::text, swift_container, swift_object_key, content_type, size_bytes, is_active,
               created_at, embedding IS NOT NULL AS biometric_vector_stored
        FROM reference_photos WHERE student_id = CAST(:id AS uuid) ORDER BY created_at
    """), {"id": student_id}).mappings().all()
    attendance = db.execute(text("""
        SELECT s.session_date, m.code AS module_code, r.status, r.source, r.confidence, r.decided_at
        FROM attendance_records r
        JOIN attendance_sessions s ON s.id = r.session_id
        JOIN modules m ON m.id = s.module_id
        WHERE r.student_id = CAST(:id AS uuid) ORDER BY s.session_date
    """), {"id": student_id}).mappings().all()
    return {
        "student": student,
        "enrollments": [dict(r) for r in enrollments],
        "reference_photos": [dict(r) for r in photos],
        "attendance_records": [dict(r) for r in attendance],
        "processing": {
            "purpose": "Gestion des presences par reconnaissance faciale",
            "legal_basis": "Consentement explicite (art. 9.2.a RGPD) pour les donnees biometriques",
            "biometric_data": "Photo de reference dans OpenStack Swift, vecteur de 128 valeurs dans PostgreSQL",
        },
    }
