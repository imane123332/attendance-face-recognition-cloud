import logging, uuid, csv, io
from datetime import datetime
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text
from .config import settings
from .observability import setup_observability
from prometheus_client import Counter
from .db import get_db
from .security import get_current_user, require_role
from .storage import storage

app = FastAPI(title="Student Service", version="1.0.0")
setup_observability(app, "student-service", log_level=settings.log_level)
REF_PHOTOS = Counter("reference_photos_uploaded_total", "Reference photos stored in object storage")
OFFICIAL_LISTS = Counter("official_lists_imported_total", "Official lists imported")
OFFICIAL_MISSING = Counter("official_list_unknown_students_total", "Student numbers of an official list not found in the database")

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

class StudentIn(BaseModel):
    student_number: str
    first_name: str
    last_name: str
    email: str | None = None
    consent_biometric: bool = False

class ModuleIn(BaseModel):
    code: str
    name: str
    teacher_id: str | None = None

class EnrollmentIn(BaseModel):
    student_id: str
    module_id: str
    academic_year: str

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
def list_students(db=Depends(get_db), user=Depends(get_current_user)):
    rows = db.execute(text("SELECT id::text, student_number, first_name, last_name, email, consent_biometric FROM students ORDER BY last_name")).mappings().all()
    return [dict(r) for r in rows]

@app.get("/students/{student_id}")
def get_student(student_id: str, db=Depends(get_db), user=Depends(get_current_user)):
    row = db.execute(text("SELECT id::text, student_number, first_name, last_name, email, consent_biometric FROM students WHERE id=:id"), {"id":student_id}).mappings().fetchone()
    if not row: raise HTTPException(404, "Student not found")
    return dict(row)

# --- Reference photo upload (stored in Swift/local, metadata in PG) ---
@app.post("/students/{student_id}/reference-photo")
async def upload_reference_photo(student_id: str, file: UploadFile = File(...), db=Depends(get_db), user=Depends(require_role("admin","teacher"))):
    student = db.execute(text("SELECT id FROM students WHERE id=:id"), {"id":student_id}).fetchone()
    if not student: raise HTTPException(404, "Student not found")
    data = await file.read()
    key = f"{student_id}/{uuid.uuid4()}_{file.filename or 'ref.jpg'}"
    storage.ensure_container(settings.swift_container_references)
    meta = storage.put_object(settings.swift_container_references, key, data, file.content_type or "image/jpeg")
    photo_id = str(uuid.uuid4())
    db.execute(text("""
        INSERT INTO reference_photos (id, student_id, swift_container, swift_object_key, content_type, checksum_sha256, size_bytes)
        VALUES (:id,:sid,:c,:k,:ct,:ch,:sz)
    """), {"id":photo_id,"sid":student_id,"c":meta["container"],"k":meta["key"],"ct":file.content_type or "image/jpeg","ch":meta["checksum"],"sz":meta["size"]})
    db.execute(text("INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, details) VALUES (:a,'UPLOAD_REFERENCE_PHOTO','reference_photo',:eid,CAST(:d AS jsonb))"),
               {"a": user.get("sub"), "eid": photo_id, "d": '{"student_id":"%s"}' % student_id})
    db.commit()
    REF_PHOTOS.inc()
    return {"id": photo_id, "student_id": student_id, "object_key": key, "container": meta["container"]}

@app.get("/students/{student_id}/reference-photos")
def list_reference_photos(student_id: str, db=Depends(get_db), user=Depends(get_current_user)):
    rows = db.execute(text("""
        SELECT id::text, swift_container, swift_object_key, content_type, size_bytes, is_active, created_at
        FROM reference_photos WHERE student_id=:id ORDER BY created_at DESC
    """), {"id":student_id}).mappings().all()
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
