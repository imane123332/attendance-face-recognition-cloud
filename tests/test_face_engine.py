"""Tests of the face-recognition service.

- Matching / cache tests: pure Python, run everywhere (need numpy, cv2, fastapi, ...).
- Model test: downloads the Hugging Face models; run with RUN_HF_TESTS=1
  and FACE_TEST_IMAGES=<dir with img1.jpg img2.jpg img8.jpg> (same person: img1/img2).
"""
import os
import sys
from pathlib import Path

import pytest

SERVICE = Path(__file__).resolve().parents[1] / "services" / "face-recognition-service"
sys.path.insert(0, str(SERVICE))

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
pytest.importorskip("fastapi")
pytest.importorskip("kafka")

from app import main  # noqa: E402  (create_engine does not connect)


def test_cosine_distance():
    assert main.cosine_distance([1, 0], [1, 0]) == pytest.approx(0.0)
    assert main.cosine_distance([1, 0], [0, 1]) == pytest.approx(1.0)
    assert main.cosine_distance([0, 0], [1, 0]) == 1.0


def test_match_faces_picks_closest_reference_under_threshold():
    refs = [
        {"student_id": "a", "student_number": "S001", "embedding": [1.0, 0.0, 0.0]},
        {"student_id": "b", "student_number": "S002", "embedding": [0.0, 1.0, 0.0]},
    ]
    detected = [
        {"face_index": 0, "embedding": [0.9, 0.1, 0.0]},   # close to a
        {"face_index": 1, "embedding": [0.0, 0.0, 1.0]},   # nobody
    ]
    matches, recognized, conf = main.match_faces(detected, refs, threshold=0.3)
    assert recognized == ["a"]
    assert matches[0]["matched"] and matches[0]["student_number"] == "S001"
    assert not matches[1]["matched"] and matches[1]["student_id"] is None
    assert 0 < conf["a"] <= 1


def test_cached_vector_only_reused_for_same_model():
    vec = [0.1, 0.2]
    assert main._cached_vector({"model": "m1", "vector": vec}, "m1") == vec
    assert main._cached_vector('{"model": "m1", "vector": [0.1, 0.2]}', "m1") == vec
    assert main._cached_vector({"model": "old", "vector": vec}, "m1") is None
    assert main._cached_vector(vec, "m1") is None          # legacy bare list (Facenet)
    assert main._cached_vector(None, "m1") is None


@pytest.mark.skipif(os.getenv("RUN_HF_TESTS") != "1", reason="set RUN_HF_TESTS=1 (downloads models from huggingface.co)")
def test_huggingface_models_same_vs_different_person():
    from app import face_engine

    images = Path(os.environ["FACE_TEST_IMAGES"])
    eng = face_engine.get_engine()

    def emb(name):
        faces = eng.represent(face_engine.decode_image((images / name).read_bytes()))
        assert len(faces) == 1
        assert len(faces[0]["embedding"]) == 128
        return faces[0]["embedding"]

    a1, a2, b = emb("img1.jpg"), emb("img2.jpg"), emb("img8.jpg")
    thr = face_engine.distance_threshold()
    assert main.cosine_distance(a1, a2) < thr     # same person
    assert main.cosine_distance(a1, b) > thr      # different people
