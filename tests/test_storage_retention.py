"""Retention Swift : X-Delete-After pose par l'application, duree lue sur le conteneur (Terraform)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "student-service"))
pytest.importorskip("pydantic_settings")

from app import storage as st  # noqa: E402


class FakeSwift:
    def __init__(self, container_headers):
        self.container_headers = container_headers
        self.puts = []
        self.heads = 0

    def head_container(self, container):
        self.heads += 1
        if container not in self.container_headers:
            raise RuntimeError("404 container")
        return self.container_headers[container]

    def put_object(self, container, key, contents, content_type, headers):
        self.puts.append((container, key, headers))


@pytest.fixture
def swift(monkeypatch):
    fake = FakeSwift({
        "attendance-photos": {"x-container-meta-retention-days": "90"},
        "student-references": {"x-container-meta-retention-days": "365"},
        "no-policy": {},
    })
    client = st.StorageClient.__new__(st.StorageClient)
    client.backend = "swift"
    client._retention_cache = {}
    client._swift_conn = lambda: fake
    monkeypatch.setattr(st, "storage", client)
    return client, fake


def test_put_object_sets_delete_after_with_grace_and_metadata(swift):
    client, fake = swift
    meta = client.put_object("attendance-photos", "m/s/p.jpg", b"img", "image/jpeg",
                             retention_days=90, metadata={"Session-Id": "s1"})
    _, _, headers = fake.puts[-1]
    assert headers["X-Delete-After"] == str(90 * 86400 + 86400)  # +1 jour : l'application purge d'abord
    assert headers["X-Object-Meta-Retention-Days"] == "90"
    assert headers["X-Object-Meta-Session-Id"] == "s1"
    assert meta["delete_after"] == 91 * 86400


def test_zero_or_no_retention_means_no_expiry(swift):
    client, fake = swift
    client.put_object("no-policy", "a", b"x", retention_days=0)
    client.put_object("no-policy", "b", b"x")
    assert all("X-Delete-After" not in h for _, _, h in fake.puts)


def test_retention_read_from_container_metadata_and_cached(swift):
    client, fake = swift
    assert client.container_retention_days("attendance-photos") == 90
    assert client.container_retention_days("attendance-photos") == 90
    assert fake.heads == 1
    assert client.container_retention_days("no-policy") is None
    assert client.container_retention_days("missing") is None  # erreur Swift : pas de crash


def test_resolve_priority_env_then_container_then_default(swift):
    assert st.resolve_retention_days(7, "attendance-photos", 30) == 7        # variable d'environnement
    assert st.resolve_retention_days(0, "attendance-photos", 30) == 0        # 0 explicite = jamais
    assert st.resolve_retention_days(None, "student-references", 0) == 365   # metadonnee Terraform
    assert st.resolve_retention_days(None, "no-policy", 30) == 30            # valeur par defaut


def test_local_backend_has_no_swift_ttl(tmp_path, monkeypatch):
    monkeypatch.setattr(st.settings, "storage_backend", "local")
    monkeypatch.setattr(st.settings, "local_storage_path", str(tmp_path))
    client = st.StorageClient()
    meta = client.put_object("attendance-photos", "k.jpg", b"x", retention_days=30)
    assert meta["delete_after"] is None
    assert client.container_retention_days("attendance-photos") is None
    client.delete_object("attendance-photos", "k.jpg")
    client.delete_object("attendance-photos", "k.jpg")  # idempotent
