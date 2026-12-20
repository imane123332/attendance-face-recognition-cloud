import hashlib
import logging
from pathlib import Path
from .config import settings

logger = logging.getLogger(__name__)

DAY = 86400
# L'application purge les objets expires (base + Swift) ; X-Delete-After n'est qu'un filet de securite
# pose un jour plus tard, pour que la base ne pointe jamais vers un objet deja disparu.
EXPIRY_GRACE_SECONDS = DAY

class StorageClient:
    """Abstraction over OpenStack Swift (prod) and local filesystem (dev/demo)."""

    def __init__(self):
        self.backend = settings.storage_backend
        self.local_root = Path(settings.local_storage_path)
        self._retention_cache: dict[str, int | None] = {}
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

    def container_retention_days(self, container: str) -> int | None:
        """Duree de retention declaree sur le conteneur par Terraform (X-Container-Meta-Retention-Days)."""
        if self.backend == "local":
            return None
        if container in self._retention_cache:
            return self._retention_cache[container]
        try:
            headers = self._swift_conn().head_container(container)
        except Exception as e:  # conteneur absent ou Swift indisponible : on reessaiera
            logger.warning("Lecture de la retention du conteneur %s impossible: %s", container, e)
            return None
        raw = headers.get("x-container-meta-retention-days")
        try:
            days = int(raw) if raw not in (None, "") else None
        except ValueError:
            days = None
        self._retention_cache[container] = days
        return days

    def put_object(self, container: str, key: str, data: bytes, content_type: str = "application/octet-stream",
                   retention_days: int | None = None, metadata: dict | None = None) -> dict:
        """Stocke un objet. Avec retention_days > 0, Swift le supprime seul apres ce delai (X-Delete-After)."""
        checksum = hashlib.sha256(data).hexdigest()
        # en stockage local il n'y a pas d'expiration automatique : seule la purge applicative supprime
        swift_ttl = self.backend != "local" and retention_days and retention_days > 0
        delete_after = retention_days * DAY + EXPIRY_GRACE_SECONDS if swift_ttl else None
        result = {"container": container, "key": key, "checksum": checksum, "size": len(data), "delete_after": delete_after}
        if self.backend == "local":
            p = self._local_path(container, key)
            p.write_bytes(data)
            return result
        headers = {f"X-Object-Meta-{k}": str(v) for k, v in (metadata or {}).items()}
        if delete_after:
            headers["X-Delete-After"] = str(delete_after)
            headers["X-Object-Meta-Retention-Days"] = str(retention_days)
        conn = self._swift_conn()
        conn.put_object(container, key, contents=data, content_type=content_type, headers=headers)
        return result

    def head_object(self, container: str, key: str) -> dict:
        if self.backend == "local":
            p = self._local_path(container, key)
            return {"content-length": str(p.stat().st_size)}
        return self._swift_conn().head_object(container, key)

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
        if settings.os_auth_version == "1":
            # authentification Swift "tempauth" (conteneur de test Swift All-In-One), sans Keystone
            return Connection(authurl=settings.os_auth_url, user=settings.os_username, key=settings.os_password)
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


def resolve_retention_days(configured: int | None, container: str, fallback: int) -> int:
    """Retention effective : variable d'environnement si elle est definie, sinon la metadonnee
    Retention-Days posee par Terraform sur le conteneur Swift, sinon la valeur par defaut."""
    if configured is not None:
        return configured
    days = storage.container_retention_days(container)
    return fallback if days is None else days
