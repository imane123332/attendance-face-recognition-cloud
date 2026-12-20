import logging, uuid, csv, io
from datetime import datetime
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from .config import settings, cors_origin_list, check_production_settings
from .observability import setup_observability, current_session_id
from prometheus_client import Counter, Histogram
from .db import get_db
from .security import get_current_user, require_role
from .storage import storage, resolve_retention_days
from .kafka_utils import publish_event, make_consumer, consume_forever
import threading, json
from .retention import purge_expired_photos, start_retention_worker, photo_retention_days

logger = logging.getLogger(__name__)
app = FastAPI(title="Attendance Service", version="1.0.0")
setup_observability(app, "attendance-service", log_level=settings.log_level)
SESSIONS_CREATED = Counter("attendance_sessions_created_total", "Attendance sessions created (photo uploaded)")
SHEETS = Counter("attendance_sheets_generated_total", "Final P/A sheets generated")
STUDENT_STATUS = Counter("attendance_student_status_total", "Students marked present/absent", ["status"])
PIPELINE = Histogram("attendance_pipeline_duration_seconds", "Photo upload -> final P/A sheet",
                     buckets=(1, 2.5, 5, 10, 20, 30, 60, 120, 300))
PHOTO_BYTES = Histogram("attendance_photo_size_bytes", "Size of uploaded group photos",
                        buckets=(1e5, 5e5, 1e6, 2e6, 5e6, 1e7, 2e7))

MANUAL_CORRECTIONS = Counter("attendance_manual_corrections_total", "Statuts P/A corriges a la main", ["status"])


class RecordCorrection(BaseModel):
    status: str = Field(pattern="^[PA]$")
    reason: str | None = Field(default=None, max_length=500)

check_production_settings()
app.add_middleware(CORSMiddleware, allow_origins=cors_origin_list(), allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

@app.get("/health")
def health():
    return {"status": "ok", "service": "attendance-service"}

# --- Create attendance session and upload group photo ---
@app.post("/sessions")
async def create_session(
    module_id: str = Form(...),
    session_date: str = Form(...),
    official_list_id: str = Form(None),
    photo: UploadFile = File(...),
    db=Depends(get_db),
    user=Depends(require_role("admin","teacher")),
):
    session_id = str(uuid.uuid4())
    current_session_id.set(session_id)
    db.execute(text("""
        INSERT INTO attendance_sessions (id, module_id, teacher_id, official_list_id, session_date, status)
        VALUES (:id,:m,:t,:ol,:d,'PENDING')
    """), {"id":session_id,"m":module_id,"t":user.get("sub"),"ol":official_list_id or None,"d":session_date})

    # store photo in Swift/local (NOT in DB)
    data = await photo.read()
    key = f"{module_id}/{session_id}/{uuid.uuid4()}_{photo.filename or 'photo.jpg'}"
    storage.ensure_container(settings.swift_container_photos)
    # X-Delete-After : Swift supprimera la photo seul a la fin de la retention (filet de securite RGPD)
    meta = storage.put_object(settings.swift_container_photos, key, data, photo.content_type or "image/jpeg",
                              retention_days=photo_retention_days(),
                              metadata={"Session-Id": session_id, "Module-Id": module_id})

    photo_id = str(uuid.uuid4())
    db.execute(text("""
        INSERT INTO photo_objects (id, session_id, swift_container, swift_object_key, content_type, checksum_sha256, size_bytes, uploaded_by)
        VALUES (:id,:sid,:c,:k,:ct,:ch,:sz,:u)
    """), {"id":photo_id,"sid":session_id,"c":meta["container"],"k":meta["key"],"ct":photo.content_type or "image/jpeg","ch":meta["checksum"],"sz":meta["size"],"u":user.get("sub")})
    db.execute(text("UPDATE attendance_sessions SET status='PROCESSING' WHERE id=:id"), {"id":session_id})
    db.execute(text("INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, details) VALUES (:a,'CREATE_ATTENDANCE_SESSION','attendance_session',:eid,CAST(:d AS jsonb))"),
               {"a": user.get("sub"), "eid": session_id, "d": json.dumps({"module_id": module_id, "photo_object_key": key})})
    db.commit()
    SESSIONS_CREATED.inc()
    PHOTO_BYTES.observe(len(data))

    # publish Kafka event for face-recognition-service
    event = {
        "session_id": session_id,
        "module_id": module_id,
        "official_list_id": official_list_id,
        "photo_object_id": photo_id,
        "swift_container": meta["container"],
        "swift_object_key": meta["key"],
        "session_date": session_date,
        "requested_by": user.get("sub"),
    }
    try:
        publish_event(settings.kafka_topic_photo_uploaded, session_id, event)
    except Exception as e:
        logger.exception("Kafka publish failed (session still created): %s", e)
        # session remains PROCESSING; a retry mechanism could re-publish

    return {"session_id": session_id, "photo_object_id": photo_id, "status": "PROCESSING", "object_key": key,
            "delete_after_seconds": meta["delete_after"]}

@app.get("/sessions")
def list_sessions(module_id: str = None, db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    if module_id:
        rows = db.execute(text("""
            SELECT id::text, module_id::text, session_date, status, official_list_id::text, created_at, completed_at
            FROM attendance_sessions WHERE module_id=:m ORDER BY created_at DESC
        """), {"m":module_id}).mappings().all()
    else:
        rows = db.execute(text("""
            SELECT id::text, module_id::text, session_date, status, official_list_id::text, created_at, completed_at
            FROM attendance_sessions ORDER BY created_at DESC LIMIT 100
        """)).mappings().all()
    return [dict(r) for r in rows]

@app.get("/sessions/{session_id}")
def get_session(session_id: str, db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    row = db.execute(text("""
        SELECT s.id::text, s.module_id::text, s.session_date, s.status, s.official_list_id::text, s.created_at, s.completed_at,
               m.code as module_code, m.name as module_name
        FROM attendance_sessions s LEFT JOIN modules m ON m.id=s.module_id
        WHERE s.id=:id
    """), {"id":session_id}).mappings().fetchone()
    if not row: raise HTTPException(404, "Session not found")
    return dict(row)

@app.get("/sessions/{session_id}/records")
def get_records(session_id: str, db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    rows = db.execute(text("""
        SELECT ar.id::text, ar.student_id::text, st.student_number, st.first_name, st.last_name,
               ar.status, ar.source, ar.confidence, ar.decided_at
        FROM attendance_records ar
        JOIN students st ON st.id=ar.student_id
        WHERE ar.session_id=:s ORDER BY st.last_name
    """), {"s":session_id}).mappings().all()
    return [dict(r) for r in rows]

@app.get("/sessions/{session_id}/export.csv")
def export_csv(session_id: str, db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    rows = db.execute(text("""
        SELECT st.student_number, st.first_name, st.last_name, ar.status, ar.confidence, ar.source
        FROM attendance_records ar
        JOIN students st ON st.id=ar.student_id
        WHERE ar.session_id=:s ORDER BY st.last_name
    """), {"s":session_id}).mappings().all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["student_number","first_name","last_name","status","confidence","source"])
    for r in rows:
        writer.writerow([r["student_number"], r["first_name"], r["last_name"], r["status"], r["confidence"], r["source"]])
    output.seek(0)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=attendance_{session_id}.csv"})

# --- Consume recognition results from Kafka and produce final P/A list ---
@app.patch("/sessions/{session_id}/records/{student_id}")
def correct_record(session_id: str, student_id: str, body: RecordCorrection, db=Depends(get_db),
                   user=Depends(require_role("admin","teacher"))):
    """Correction manuelle P/A par l'enseignant (visage cache, photo floue...). Le statut passe en
    source MANUAL : un nouveau passage de la reconnaissance ne l'ecrase plus. Chaque correction est auditee."""
    sess = db.execute(text("""
        SELECT s.status, m.teacher_id::text AS teacher_id
        FROM attendance_sessions s JOIN modules m ON m.id = s.module_id WHERE s.id = CAST(:s AS uuid)
    """), {"s": session_id}).mappings().fetchone()
    if not sess:
        raise HTTPException(404, "Session not found")
    if user.get("role") != "admin" and sess["teacher_id"] not in (None, user.get("sub")):
        raise HTTPException(403, "Only the module's teacher can correct this session")
    old = db.execute(text("""
        SELECT status, source FROM attendance_records
        WHERE session_id = CAST(:s AS uuid) AND student_id = CAST(:st AS uuid)
    """), {"s": session_id, "st": student_id}).mappings().fetchone()
    if not old:
        raise HTTPException(404, "Student is not on this attendance sheet")
    db.execute(text("""
        UPDATE attendance_records SET status = :st, source = 'MANUAL', decided_at = NOW()
        WHERE session_id = CAST(:s AS uuid) AND student_id = CAST(:stu AS uuid)
    """), {"st": body.status, "s": session_id, "stu": student_id})
    db.execute(text("""
        INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, details)
        VALUES (CAST(:a AS uuid), 'MANUAL_ATTENDANCE_CORRECTION', 'attendance_session', CAST(:e AS uuid), CAST(:d AS jsonb))
    """), {"a": user.get("sub"), "e": session_id, "d": json.dumps({
        "student_id": student_id, "from": old["status"], "to": body.status,
        "previous_source": old["source"], "reason": body.reason})})
    db.commit()
    MANUAL_CORRECTIONS.labels(body.status).inc()
    return {"session_id": session_id, "student_id": student_id, "status": body.status, "source": "MANUAL"}

@app.post("/admin/retention/purge")
def run_retention_purge(older_than_days: int | None = None, db=Depends(get_db), user=Depends(require_role("admin"))):
    """Lance la purge RGPD des photos de seance tout de suite (sinon elle tourne toutes les heures).
    older_than_days=0 permet de la montrer en demo."""
    days = photo_retention_days() if older_than_days is None else older_than_days
    if days < 0:
        raise HTTPException(400, "older_than_days must be >= 0")
    return purge_expired_photos(db, days, actor=user.get("sub"))

def _handle_face_recognized(payload: dict):
    from .db import SessionLocal
    db = SessionLocal()
    try:
        session_id = payload["session_id"]
        recognized_student_ids = set(payload.get("recognized_student_ids", []))
        confidences = payload.get("confidences", {})  # student_id -> confidence

        session = db.execute(text("SELECT module_id::text, official_list_id::text, EXTRACT(EPOCH FROM NOW()-created_at) AS age FROM attendance_sessions WHERE id=:id"), {"id":session_id}).mappings().fetchone()
        if not session:
            logger.error("Session not found: %s", session_id); return
        module_id = session["module_id"]
        official_list_id = session["official_list_id"]

        # Determine the official roster to compare against
        if official_list_id:
            roster = db.execute(text("""
                SELECT s.id::text as student_id FROM official_list_items oli
                JOIN students s ON s.id=oli.student_id WHERE oli.official_list_id=:l
            """), {"l":official_list_id}).mappings().all()
        else:
            roster = db.execute(text("""
                SELECT s.id::text as student_id FROM enrollments e
                JOIN students s ON s.id=e.student_id WHERE e.module_id=:m
            """), {"m":module_id}).mappings().all()

        roster_ids = [r["student_id"] for r in roster]
        present = 0
        absent = 0
        for sid in roster_ids:
            status = "P" if sid in recognized_student_ids else "A"
            conf = confidences.get(sid)
            if status == "P": present += 1
            else: absent += 1
            db.execute(text("""
                INSERT INTO attendance_records (id, session_id, student_id, status, source, confidence)
                VALUES (:id,:sess,:stu,:st,'AUTO',:c)
                ON CONFLICT (session_id, student_id) DO UPDATE SET status=EXCLUDED.status, confidence=EXCLUDED.confidence, decided_at=NOW()
                WHERE attendance_records.source <> 'MANUAL'
            """), {"id":str(uuid.uuid4()),"sess":session_id,"stu":sid,"st":status,"c":conf})

        # Also store recognition rows (including unmatched) for audit
        for rec in payload.get("matches", []):
            db.execute(text("""
                INSERT INTO recognition_results (session_id, photo_object_id, student_id, confidence, face_index, matched, raw_payload)
                VALUES (:sess,:pid,:stu,:c,:fi,:m,CAST(:raw AS jsonb))
            """), {"sess":session_id,"pid":payload.get("photo_object_id"),"stu":rec.get("student_id"),"c":rec.get("confidence"),"fi":rec.get("face_index"),"m":rec.get("matched", False),"raw":json.dumps(rec)})

        db.execute(text("UPDATE attendance_sessions SET status='COMPLETED', completed_at=NOW() WHERE id=:id"), {"id":session_id})
        db.commit()
        SHEETS.inc()
        STUDENT_STATUS.labels("P").inc(present)
        STUDENT_STATUS.labels("A").inc(absent)
        PIPELINE.observe(float(session["age"]))

        # publish sheet generated
        sheet_event = {"session_id": session_id, "module_id": module_id, "present": present, "absent": absent, "total": len(roster_ids)}
        try:
            publish_event(settings.kafka_topic_sheet_generated, session_id, sheet_event)
        except Exception as e:
            logger.exception("Failed to publish sheet.generated: %s", e)
        logger.info("Attendance finalized for session %s: P=%s A=%s", session_id, present, absent)
    except Exception:
        logger.exception("Failed to handle face.recognized")
        db.rollback()
    finally:
        db.close()

def _consumer_loop():
    consume_forever(settings.kafka_topic_face_recognized, "attendance-service", _handle_face_recognized)

@app.on_event("startup")
def start_consumer():
    t = threading.Thread(target=_consumer_loop, daemon=True)
    t.start()
    start_retention_worker()
