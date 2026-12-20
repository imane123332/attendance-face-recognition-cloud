import logging, uuid, csv, io
from datetime import datetime
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text
from .config import settings, cors_origin_list, check_production_settings
from .observability import setup_observability
from prometheus_client import Counter
from .db import get_db
from .security import get_current_user, require_role
from .storage import storage
from . import rgpd
from .retention import reference_retention_days, purge_expired_references, start_retention_worker

app = FastAPI(title="Student Service", version="1.0.0")
setup_observability(app, "student-service", log_level=settings.log_level)
REF_PHOTOS = Counter("reference_photos_uploaded_total", "Reference photos stored in object storage")
OFFICIAL_LISTS = Counter("official_lists_imported_total", "Official lists imported")
OFFICIAL_MISSING = Counter("official_list_unknown_students_total", "Student numbers of an official list not found in the database")

check_production_settings()
app.add_middleware(CORSMiddleware, allow_origins=cors_origin_list(), allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

class StudentIn(BaseModel):
    student_number: str
    first_name: str
    last_name: str
    email: str | None = None
    consent_biometric: bool = False

class ConsentIn(BaseModel):
    consent_biometric: bool

class ModuleIn(BaseModel):
    code: str
    name: str
    teacher_id: str | None = None

class EnrollmentIn(BaseModel):
    student_id: str
    module_id: str
    academic_year: str

@app.on_event("startup")
def _start_retention():
    start_retention_worker()

@app.post("/admin/retention/purge-references")
def run_reference_purge(older_than_days: int | None = None, db=Depends(get_db), user=Depends(require_role("admin"))):
    """Purge immediate des photos de reference expirees (Swift + base). Sinon elle tourne toutes les heures."""
    if older_than_days is None:
        days = reference_retention_days()
        if days <= 0:
            raise HTTPException(400, "Reference retention is disabled; pass older_than_days")
    elif older_than_days < 0:
        raise HTTPException(400, "older_than_days must be >= 0")
    else:
        days = older_than_days
    return purge_expired_references(db, days, actor=user.get("sub"))

@app.get("/health")
def health():
    return {"status": "ok", "service": "student-service"}

# --- Students ---
@app.post("/students")
def create_student(body: StudentIn, db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    sid = str(uuid.uuid4())
    db.execute(text("""
        INSERT INTO students (id, student_number, first_name, last_name, email, consent_biometric, consent_at)
        VALUES (:id,:sn,:fn,:ln,:em,:c,:ca)
    """), {"id":sid,"sn":body.student_number,"fn":body.first_name,"ln":body.last_name,"em":body.email,
           "c":body.consent_biometric,"ca": datetime.utcnow() if body.consent_biometric else None})
    db.commit()
    return {"id": sid, **body.model_dump()}

@app.get("/students")
def list_students(db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    rows = db.execute(text("SELECT id::text, student_number, first_name, last_name, email, consent_biometric FROM students ORDER BY last_name")).mappings().all()
    return [dict(r) for r in rows]

@app.get("/students/{student_id}")
def get_student(student_id: str, db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    row = db.execute(text("SELECT id::text, student_number, first_name, last_name, email, consent_biometric FROM students WHERE id=:id"), {"id":student_id}).mappings().fetchone()
    if not row: raise HTTPException(404, "Student not found")
    return dict(row)

# --- Reference photo upload (stored in Swift/local, metadata in PG) ---
@app.post("/students/{student_id}/reference-photo")
async def upload_reference_photo(student_id: str, file: UploadFile = File(...), db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    student = db.execute(text("SELECT id, consent_biometric FROM students WHERE id=:id"), {"id":student_id}).fetchone()
    if not student: raise HTTPException(404, "Student not found")
    if not student[1]:
        # RGPD art. 9 : pas de donnee biometrique sans consentement explicite
        raise HTTPException(409, "Biometric consent required before storing a reference photo")
    data = await file.read()
    key = f"{student_id}/{uuid.uuid4()}_{file.filename or 'ref.jpg'}"
    storage.ensure_container(settings.swift_container_references)
    meta = storage.put_object(settings.swift_container_references, key, data, file.content_type or "image/jpeg",
                              retention_days=reference_retention_days(), metadata={"Student-Id": student_id})
    photo_id = str(uuid.uuid4())
    db.execute(text("""
        INSERT INTO reference_photos (id, student_id, swift_container, swift_object_key, content_type, checksum_sha256, size_bytes)
        VALUES (:id,:sid,:c,:k,:ct,:ch,:sz)
    """), {"id":photo_id,"sid":student_id,"c":meta["container"],"k":meta["key"],"ct":file.content_type or "image/jpeg","ch":meta["checksum"],"sz":meta["size"]})
    db.execute(text("INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, details) VALUES (:a,'UPLOAD_REFERENCE_PHOTO','reference_photo',:eid,CAST(:d AS jsonb))"),
               {"a": user.get("sub"), "eid": photo_id, "d": '{"student_id":"%s"}' % student_id})
    db.commit()
    REF_PHOTOS.inc()
    return {"id": photo_id, "student_id": student_id, "object_key": key, "container": meta["container"],
            "delete_after_seconds": meta["delete_after"]}

@app.get("/students/{student_id}/reference-photos")
def list_reference_photos(student_id: str, db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    rows = db.execute(text("""
        SELECT id::text, swift_container, swift_object_key, content_type, size_bytes, is_active, created_at
        FROM reference_photos WHERE student_id=:id ORDER BY created_at DESC
    """), {"id":student_id}).mappings().all()
    return [dict(r) for r in rows]

# --- RGPD : consentement, droit d'acces, droit a l'effacement ---
@app.put("/students/{student_id}/consent")
def set_consent(student_id: str, body: ConsentIn, db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    """Donner ou retirer le consentement biometrique. Le retrait efface immediatement
    les photos de reference (Swift) et les vecteurs (PostgreSQL)."""
    rgpd.get_student_or_404(db, student_id)
    deleted = 0
    if not body.consent_biometric:
        deleted = rgpd.erase_biometric_data(db, student_id)
    db.execute(text("UPDATE students SET consent_biometric=:c, consent_at=:ca WHERE id=CAST(:id AS uuid)"),
               {"c": body.consent_biometric, "ca": datetime.utcnow() if body.consent_biometric else None, "id": student_id})
    rgpd.audit(db, user.get("sub"), "CONSENT_GIVEN" if body.consent_biometric else "CONSENT_WITHDRAWN",
               "student", student_id, {"reference_photos_deleted": deleted})
    db.commit()
    if not body.consent_biometric:
        rgpd.ERASURES.labels("consent_withdrawn").inc()
    return {"student_id": student_id, "consent_biometric": body.consent_biometric, "reference_photos_deleted": deleted}

@app.get("/students/{student_id}/data-export")
def export_student_data(student_id: str, db=Depends(get_db), user=Depends(require_role("admin"))):
    """Droit d'acces et portabilite (art. 15 et 20) : toutes les donnees de l'etudiant en JSON."""
    data = rgpd.export_student_data(db, student_id)
    rgpd.audit(db, user.get("sub"), "DATA_EXPORT", "student", student_id, {})
    db.commit()
    return data

@app.delete("/students/{student_id}/biometric-data")
def delete_biometric_data(student_id: str, db=Depends(get_db), user=Depends(require_role("admin"))):
    """Effacement des seules donnees biometriques (photos Swift + vecteurs) ; l'etudiant reste inscrit."""
    rgpd.get_student_or_404(db, student_id)
    deleted = rgpd.erase_biometric_data(db, student_id)
    db.execute(text("UPDATE students SET consent_biometric=false, consent_at=NULL WHERE id=CAST(:id AS uuid)"), {"id": student_id})
    rgpd.audit(db, user.get("sub"), "ERASE_BIOMETRIC_DATA", "student", student_id, {"reference_photos_deleted": deleted})
    db.commit()
    rgpd.ERASURES.labels("biometric").inc()
    return {"student_id": student_id, "reference_photos_deleted": deleted}

@app.delete("/students/{student_id}")
def delete_student(student_id: str, db=Depends(get_db), user=Depends(require_role("admin"))):
    """Droit a l'effacement (art. 17) : photos Swift, vecteurs, inscriptions, presences et fiche etudiant.
    Le journal d'audit ne garde que l'identifiant technique, sans nom ni e-mail."""
    rgpd.get_student_or_404(db, student_id)
    deleted = rgpd.erase_biometric_data(db, student_id)
    counts = db.execute(text("""
        SELECT (SELECT COUNT(*) FROM attendance_records WHERE student_id=CAST(:id AS uuid)) AS attendance_records,
               (SELECT COUNT(*) FROM enrollments WHERE student_id=CAST(:id AS uuid)) AS enrollments
    """), {"id": student_id}).mappings().fetchone()
    # ON DELETE CASCADE : enrollments, official_list_items, attendance_records ; recognition_results -> NULL
    db.execute(text("DELETE FROM students WHERE id=CAST(:id AS uuid)"), {"id": student_id})
    details = {"reference_photos_deleted": deleted, **{k: int(v) for k, v in counts.items()}}
    rgpd.audit(db, user.get("sub"), "ERASE_STUDENT", "student", student_id, details)
    db.commit()
    rgpd.ERASURES.labels("student").inc()
    return {"student_id": student_id, "deleted": True, **details}

@app.get("/audit-logs")
def list_audit_logs(limit: int = 100, action: str | None = None, db=Depends(get_db), user=Depends(require_role("admin"))):
    """Journal d'audit (qui a fait quoi, quand) - reserve aux administrateurs."""
    limit = max(1, min(limit, 1000))
    rows = db.execute(text("""
        SELECT id::text, actor_user_id::text, action, entity_type, entity_id::text, details, created_at
        FROM audit_logs WHERE (CAST(:a AS text) IS NULL OR action = :a)
        ORDER BY created_at DESC LIMIT :l
    """), {"a": action, "l": limit}).mappings().all()
    return [dict(r) for r in rows]

# --- Modules ---
@app.post("/modules")
def create_module(body: ModuleIn, db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    mid = str(uuid.uuid4())
    db.execute(text("INSERT INTO modules (id, code, name, teacher_id) VALUES (:id,:c,:n,:t)"),
               {"id":mid,"c":body.code,"n":body.name,"t":body.teacher_id})
    db.commit()
    return {"id": mid, **body.model_dump()}

@app.get("/modules")
def list_modules(db=Depends(get_db), user=Depends(get_current_user)):
    rows = db.execute(text("SELECT id::text, code, name, teacher_id::text FROM modules ORDER BY code")).mappings().all()
    return [dict(r) for r in rows]

# --- Enrollments ---
@app.post("/enrollments")
def enroll(body: EnrollmentIn, db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    eid = str(uuid.uuid4())
    db.execute(text("""
        INSERT INTO enrollments (id, student_id, module_id, academic_year)
        VALUES (:id,:s,:m,:y) ON CONFLICT DO NOTHING
    """), {"id":eid,"s":body.student_id,"m":body.module_id,"y":body.academic_year})
    db.commit()
    return {"id": eid, **body.model_dump()}

@app.get("/modules/{module_id}/students")
def list_module_students(module_id: str, db=Depends(get_db), user=Depends(get_current_user)):
    rows = db.execute(text("""
        SELECT s.id::text, s.student_number, s.first_name, s.last_name, s.email
        FROM enrollments e JOIN students s ON s.id=e.student_id
        WHERE e.module_id=:m ORDER BY s.last_name
    """), {"m":module_id}).mappings().all()
    return [dict(r) for r in rows]

# --- Official list import (CSV with column student_number) ---
@app.post("/modules/{module_id}/official-list")
async def upload_official_list(module_id: str, session_date: str = Form(...), session_label: str = Form(""), file: UploadFile = File(...), db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    content = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(content))
    list_id = str(uuid.uuid4())
    db.execute(text("""
        INSERT INTO official_lists (id, module_id, session_date, session_label, uploaded_by, source_filename)
        VALUES (:id,:m,:d,:l,:u,:f)
    """), {"id":list_id,"m":module_id,"d":session_date,"l":session_label,"u":user.get("sub"),"f":file.filename})
    added = []
    missing = []
    for row in reader:
        sn = (row.get("student_number") or row.get("student_id") or "").strip()
        if not sn: continue
        s = db.execute(text("SELECT id::text FROM students WHERE student_number=:sn"), {"sn":sn}).fetchone()
        if not s:
            missing.append(sn); continue
        db.execute(text("""
            INSERT INTO official_list_items (official_list_id, student_id) VALUES (:l,:s) ON CONFLICT DO NOTHING
        """), {"l":list_id,"s":s[0]})
        added.append(sn)
    db.commit()
    OFFICIAL_LISTS.inc()
    OFFICIAL_MISSING.inc(len(missing))
    return {"official_list_id": list_id, "added": added, "missing_student_numbers": missing}

@app.get("/modules/{module_id}/official-lists")
def list_official_lists(module_id: str, db=Depends(get_db), user=Depends(get_current_user)):
    rows = db.execute(text("""
        SELECT ol.id::text, ol.session_date, ol.session_label, ol.source_filename, ol.created_at,
               (SELECT COUNT(*) FROM official_list_items oli WHERE oli.official_list_id=ol.id) as student_count
        FROM official_lists ol WHERE ol.module_id=:m ORDER BY ol.session_date DESC
    """), {"m":module_id}).mappings().all()
    return [dict(r) for r in rows]

@app.get("/official-lists/{list_id}/items")
def list_official_list_items(list_id: str, db=Depends(get_db), user=Depends(get_current_user)):
    rows = db.execute(text("""
        SELECT s.id::text, s.student_number, s.first_name, s.last_name
        FROM official_list_items oli JOIN students s ON s.id=oli.student_id
        WHERE oli.official_list_id=:l ORDER BY s.last_name
    """), {"l":list_id}).mappings().all()
    return [dict(r) for r in rows]
