import hashlib
from pathlib import Path
from .config import settings

class StorageClient:
    """Abstraction over OpenStack Swift (prod) and local filesystem (dev/demo)."""

    def __init__(self):
        self.backend = settings.storage_backend
        self.local_root = Path(settings.local_storage_path)
        if self.backend == "local":
            self.local_root.mkdir(parents=True, exist_ok=True)

    def _local_path(self, container: str, key: str) -> Path:
        p = self.local_root / container / key
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def ensure_container(self, container: str):
        if self.backend == "local":
            (self.local_root / container).mkdir(parents=True, exist_ok=True)
            return
        conn = self._swift_conn()
        try:
            conn.put_container(container)
        except Exception:
            pass

    def put_object(self, container: str, key: str, data: bytes, content_type: str = "application/octet-stream") -> dict:
        checksum = hashlib.sha256(data).hexdigest()
        if self.backend == "local":
            p = self._local_path(container, key)
            p.write_bytes(data)
            return {"container": container, "key": key, "checksum": checksum, "size": len(data)}
        conn = self._swift_conn()
        conn.put_object(container, key, contents=data, content_type=content_type)
        return {"container": container, "key": key, "checksum": checksum, "size": len(data)}

    def get_object(self, container: str, key: str) -> bytes:
        if self.backend == "local":
            return self._local_path(container, key).read_bytes()
        conn = self._swift_conn()
        _, content = conn.get_object(container, key)
        return content

    def delete_object(self, container: str, key: str):
        if self.backend == "local":
            p = self._local_path(container, key)
            if p.exists():
                p.unlink()
            return
        from swiftclient.exceptions import ClientException
        conn = self._swift_conn()
        try:
            conn.delete_object(container, key)
        except ClientException as e:
            if e.http_status != 404:  # deja supprime (ex. X-Delete-After) : rien a faire
                raise

    def _swift_conn(self):
        from swiftclient import Connection
        return Connection(
            authurl=settings.os_auth_url,
            user=settings.os_username,
            key=settings.os_password,
            os_options={
                "project_name": settings.os_project_name,
                "user_domain_name": settings.os_user_domain_name,
                "project_domain_name": settings.os_project_domain_name,
                "region_name": settings.os_region_name,
            },
            auth_version="3",
        )

storage = StorageClient()
