"""Face detection + embedding engines.

Default engine "huggingface": two pretrained ONNX models downloaded from huggingface.co
(OpenCV model zoo, Apache-2.0):
  - detector  : opencv/face_detection_yunet   (faces + 5 landmarks)
  - recognizer: opencv/face_recognition_sface (128-d embedding of the aligned face)
Both run with opencv-python-headless (cv2.FaceDetectorYN / cv2.FaceRecognizerSF), no
TensorFlow or GPU needed.

Legacy engine "deepface": DeepFace + Facenet (optional, needs requirements-deepface.txt).
"""
import logging
import threading

import cv2
import numpy as np

from .config import settings

logger = logging.getLogger(__name__)


def decode_image(image_bytes: bytes):
    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image")
    return img


def download_hf_model(repo_id: str, filename: str) -> str:
    """Download (or reuse from cache) a model file from huggingface.co and return its local path."""
    from huggingface_hub import hf_hub_download

    path = hf_hub_download(
        repo_id=repo_id,
        filename=filename,
        revision=settings.hf_revision,
        cache_dir=settings.hf_cache_dir,
    )
    logger.info("Hugging Face model ready: %s/%s@%s -> %s", repo_id, filename, settings.hf_revision, path)
    return path


class HuggingFaceEngine:
    name = "huggingface"
    # SFace: cosine similarity >= 0.363 => same person (OpenCV reference value),
    # i.e. cosine distance <= 0.637
    default_distance_threshold = 0.637

    def __init__(self):
        det_path = download_hf_model(settings.hf_detector_repo, settings.hf_detector_file)
        rec_path = download_hf_model(settings.hf_recognizer_repo, settings.hf_recognizer_file)
        self.detector = cv2.FaceDetectorYN.create(
            det_path, "", (320, 320),
            score_threshold=settings.face_detection_score,
            nms_threshold=0.3,
            top_k=5000,
        )
        self.recognizer = cv2.FaceRecognizerSF.create(rec_path, "")
        self.model_id = f"{settings.hf_recognizer_repo}/{settings.hf_recognizer_file}@{settings.hf_revision}"
        # cv2 DNN objects are not thread-safe: one call at a time
        self._lock = threading.Lock()

    def represent(self, img):
        h, w = img.shape[:2]
        # Very large photos: downscale for detection speed, keep full resolution for the crop
        scale = min(1.0, settings.face_max_side / max(h, w))
        det_img = cv2.resize(img, (int(w * scale), int(h * scale))) if scale < 1.0 else img
        with self._lock:
            self.detector.setInputSize((det_img.shape[1], det_img.shape[0]))
            _, faces = self.detector.detect(det_img)
            results = []
            if faces is None:
                return results
            for i, face in enumerate(faces):
                face = face.copy()
                face[:14] /= scale  # box (4) + 5 landmarks (10) back to original coordinates
                aligned = self.recognizer.alignCrop(img, face)
                emb = self.recognizer.feature(aligned).flatten().astype(float)
                x, y, fw, fh = (int(v) for v in face[:4])
                results.append({
                    "face_index": i,
                    "embedding": emb.tolist(),
                    "facial_area": {"x": x, "y": y, "w": fw, "h": fh},
                    "detection_score": round(float(face[14]), 4),
                })
        return results


class DeepFaceEngine:
    name = "deepface"
    default_distance_threshold = 0.4  # Facenet cosine distance

    def __init__(self):
        from deepface import DeepFace  # optional dependency (requirements-deepface.txt)

        self.deepface = DeepFace
        self.model_id = f"deepface/{settings.face_model_name}"

    def represent(self, img):
        reps = self.deepface.represent(
            img_path=img,
            model_name=settings.face_model_name,
            detector_backend=settings.face_detector_backend,
            enforce_detection=False,
        )
        return [
            {"face_index": i, "embedding": r["embedding"], "facial_area": r.get("facial_area")}
            for i, r in enumerate(reps) if r.get("embedding")
        ]


ENGINES = {"huggingface": HuggingFaceEngine, "deepface": DeepFaceEngine}
_engine = None
_engine_lock = threading.Lock()


def get_engine():
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                cls = ENGINES.get(settings.face_engine)
                if cls is None:
                    raise ValueError(f"Unknown FACE_ENGINE={settings.face_engine!r} (expected one of {list(ENGINES)})")
                _engine = cls()
                logger.info("Face engine '%s' loaded (model=%s)", _engine.name, _engine.model_id)
    return _engine


def distance_threshold() -> float:
    if settings.face_distance_threshold is not None:
        return settings.face_distance_threshold
    return get_engine().default_distance_threshold


if __name__ == "__main__":
    # `python -m app.face_engine` : pre-download the models (used at docker build time)
    logging.basicConfig(level="INFO")
    e = get_engine()
    print(f"OK: engine={e.name} model={e.model_id}")
