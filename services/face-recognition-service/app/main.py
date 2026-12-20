import logging, json, threading, uuid, io, time
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
import numpy as np
from .config import settings, cors_origin_list, check_production_settings
from .observability import setup_observability, span
from prometheus_client import Counter, Gauge, Histogram
from .db import SessionLocal
from .storage import storage
from .kafka_utils import make_consumer, publish_event, consume_forever
from .face_engine import get_engine, decode_image, distance_threshold

logger = logging.getLogger(__name__)
app = FastAPI(title="Face Recognition Service", version="1.0.0")
setup_observability(app, "face-recognition-service", log_level=settings.log_level)
RECOGNITION_TIME = Histogram("face_recognition_duration_seconds", "Group photo processing time (download + detection + matching)",
                             buckets=(0.25, 0.5, 1, 2, 5, 10, 20, 30, 60))
FACES_DETECTED = Histogram("faces_detected_per_photo", "Faces detected on a group photo", buckets=(0, 1, 2, 5, 10, 20, 40, 80))
FACES_MATCHED = Counter("faces_matched_total", "Detected faces matched to an enrolled student")
FACES_UNMATCHED = Counter("faces_unmatched_total", "Detected faces not matched to any enrolled student")
SESSIONS_FAILED = Counter("face_sessions_failed_total", "Attendance sessions marked FAILED by the recognition service")
ENGINE_LOADED = Gauge("face_engine_loaded", "1 when the face recognition models are loaded")

check_production_settings()
app.add_middleware(CORSMiddleware, allow_origins=cors_origin_list(), allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

def cosine_distance(a, b):
    a = np.array(a, dtype=float)
    b = np.array(b, dtype=float)
    denom = (np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 1.0
    return 1.0 - float(np.dot(a, b) / denom)

def extract_embeddings(image_bytes: bytes):
    """Return list of {face_index, embedding, facial_area} for faces found in image."""
    return get_engine().represent(decode_image(image_bytes))

def _cached_vector(emb, model_id):
    """Reference embeddings are cached as {"model": ..., "vector": [...]}. A cache computed
    by another model (or the old bare-list format) is ignored and recomputed."""
    if isinstance(emb, str):
        emb = json.loads(emb)
    if isinstance(emb, dict) and emb.get("model") == model_id:
        return emb.get("vector")
    return None

def load_reference_embeddings(db, module_id: str):
    """Load reference embeddings for students enrolled in the module. Computes on the fly if missing."""
    model_id = get_engine().model_id
    rows = db.execute(text("""
        SELECT s.id::text as student_id, s.student_number, rp.id::text as photo_id,
               rp.swift_container, rp.swift_object_key, rp.embedding
        FROM enrollments e
        JOIN students s ON s.id=e.student_id
        JOIN reference_photos rp ON rp.student_id=s.id AND rp.is_active=true
        WHERE e.module_id=:m AND s.consent_biometric = true  -- RGPD : jamais de matching sans consentement
    """), {"m": module_id}).mappings().all()

    refs = []
    for r in rows:
        emb = _cached_vector(r["embedding"], model_id)
        if emb is None:
            # compute embedding from the reference photo stored in Swift/local
            try:
                img_bytes = storage.get_object(r["swift_container"], r["swift_object_key"])
                faces = extract_embeddings(img_bytes)
                if not faces:
                    logger.warning("No face found on reference photo %s", r["photo_id"])
                    continue
                # a reference photo should show one person: keep the biggest face
                best = max(faces, key=lambda f: (f.get("facial_area") or {}).get("w", 0) * (f.get("facial_area") or {}).get("h", 0))
                emb = best["embedding"]
                db.execute(text("UPDATE reference_photos SET embedding=CAST(:e AS jsonb) WHERE id=:id"),
                           {"e": json.dumps({"model": model_id, "vector": emb}), "id": r["photo_id"]})
                db.commit()
            except Exception as e:
                logger.warning("Failed to compute embedding for ref photo %s: %s", r["photo_id"], e)
                continue
        refs.append({"student_id": r["student_id"], "student_number": r["student_number"], "embedding": emb})
    return refs

def match_faces(detected, references, threshold: float):
    matches = []
    recognized_student_ids = set()
    confidences = {}
    for face in detected:
        best = None
        best_dist = 999.0
        for ref in references:
            dist = cosine_distance(face["embedding"], ref["embedding"])
            if dist < best_dist:
                best_dist = dist
                best = ref
        matched = best is not None and best_dist <= threshold
        confidence = round(max(0.0, 1.0 - best_dist), 4)
        rec = {
            "face_index": face["face_index"],
            "matched": matched,
            "student_id": best["student_id"] if matched else None,
            "student_number": best["student_number"] if matched else None,
            "distance": round(best_dist, 4),
            "confidence": confidence,
            "facial_area": face.get("facial_area"),
        }
        matches.append(rec)
        if matched:
            recognized_student_ids.add(best["student_id"])
            # keep highest confidence per student
            prev = confidences.get(best["student_id"], 0)
            confidences[best["student_id"]] = max(prev, confidence)
    return matches, list(recognized_student_ids), confidences

def process_photo_uploaded(payload: dict):
    db = SessionLocal()
    try:
        session_id = payload["session_id"]
        module_id = payload["module_id"]
        photo_object_id = payload.get("photo_object_id")
        container = payload["swift_container"]
        key = payload["swift_object_key"]

        logger.info("Processing session=%s photo=%s/%s", session_id, container, key)
        started = time.perf_counter()
        with span("storage.get_object", container=container, key=key):
            image_bytes = storage.get_object(container, key)

        with span("face.detect_and_embed", model=get_engine().model_id) as s:
            detected = extract_embeddings(image_bytes)
            if s is not None:
                s.set_attribute("faces.detected", len(detected))
        logger.info("Detected %s faces", len(detected))
        with span("face.load_references", module_id=module_id):
            references = load_reference_embeddings(db, module_id)
        logger.info("Loaded %s reference embeddings", len(references))

        with span("face.match", references=len(references)):
            matches, recognized_student_ids, confidences = match_faces(
                detected, references, distance_threshold()
            )
        RECOGNITION_TIME.observe(time.perf_counter() - started)
        FACES_DETECTED.observe(len(detected))
        n_matched = sum(1 for m in matches if m["matched"])
        FACES_MATCHED.inc(n_matched)
        FACES_UNMATCHED.inc(len(matches) - n_matched)

        result_payload = {
            "session_id": session_id,
            "module_id": module_id,
            "photo_object_id": photo_object_id,
            "detected_face_count": len(detected),
            "recognized_student_ids": recognized_student_ids,
            "confidences": confidences,
            "matches": matches,
            "model": get_engine().model_id,
        }
        publish_event(settings.kafka_topic_face_recognized, session_id, result_payload)
        logger.info("Published recognition result for session %s recognized=%s", session_id, len(recognized_student_ids))
    except Exception:
        logger.exception("Error processing photo.uploaded event")
        # do not leave the session stuck in PROCESSING
        SESSIONS_FAILED.inc()
        try:
            db.rollback()
            if payload.get("session_id"):
                db.execute(text("UPDATE attendance_sessions SET status='FAILED' WHERE id=:id"), {"id": payload["session_id"]})
                db.commit()
        except Exception:
            logger.exception("Could not mark session as FAILED")
    finally:
        db.close()

def _consumer_loop():
    consume_forever(settings.kafka_topic_photo_uploaded, "face-recognition-service", process_photo_uploaded)

_engine_error = None

def _warmup_and_consume():
    """Load (download) the models first, then start consuming Kafka events."""
    global _engine_error
    try:
        get_engine()
        ENGINE_LOADED.set(1)
    except Exception as e:
        _engine_error = str(e)
        logger.exception("Face engine failed to load")
        return
    _consumer_loop()

@app.on_event("startup")
def startup():
    t = threading.Thread(target=_warmup_and_consume, daemon=True)
    t.start()

def _model_info():
    from . import face_engine
    e = face_engine._engine
    return {
        "engine": settings.face_engine,
        "model": e.model_id if e else None,
        "loaded": e is not None,
        "error": _engine_error,
        "detector": f"{settings.hf_detector_repo}/{settings.hf_detector_file}" if settings.face_engine == "huggingface" else settings.face_detector_backend,
    }

@app.get("/health")
def health():
    return {"status": "ok", "service": "face-recognition-service", **_model_info()}

@app.get("/")
def root():
    return {"service": "face-recognition-service", **_model_info()}
