from __future__ import annotations

import os
from pathlib import Path

LOCAL_STORAGE_ENV = "VKALLPA_LOCAL_STORAGE_DIR"


class LocalFileStorage:
    """Persist binary application artifacts below a local directory."""

    def __init__(self, root: Path, *, url_prefix: str = "local://") -> None:
        self._root = root.resolve()
        self._url_prefix = url_prefix.rstrip("/")

    def upload_bytes(
        self,
        blob_name: str,
        data: bytes,
        content_type: str | None = None,
    ) -> str:
        """Persist bytes and return a stable local storage reference."""
        del content_type
        destination = self._resolve_blob(blob_name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        normalized_name = Path(blob_name).as_posix().lstrip("/")
        return f"{self._url_prefix}/{normalized_name}"

    def download_bytes(self, blob_name: str) -> bytes:
        """Load bytes previously written under the supplied blob name."""
        return self._resolve_blob(blob_name).read_bytes()

    def _resolve_blob(self, blob_name: str) -> Path:
        destination = (self._root / blob_name).resolve()
        if destination == self._root or self._root not in destination.parents:
            raise ValueError("Invalid local storage path")
        return destination


class LocalModelStorage:
    """Adapt local file persistence to the ML model storage contract."""

    def __init__(self, root: Path) -> None:
        self._storage = LocalFileStorage(root, url_prefix="local://models")

    def upload_bytes(self, blob_name: str, data: bytes) -> None:
        """Persist model bytes below the configured local model directory."""
        self._storage.upload_bytes(blob_name, data)

    def download_bytes(self, blob_name: str) -> bytes:
        """Load model bytes from the configured local model directory."""
        return self._storage.download_bytes(blob_name)


def get_local_storage_root() -> Path | None:
    """Return the configured local artifact root, when local mode is enabled."""
    configured_root = os.getenv(LOCAL_STORAGE_ENV)
    if not configured_root:
        return None
    return Path(configured_root).expanduser().resolve()
