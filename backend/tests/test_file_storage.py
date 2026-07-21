from __future__ import annotations

from pathlib import Path

import pytest

from backend.app.services.file_storage import LocalFileStorage, LocalModelStorage


def test_local_file_storage_round_trip(tmp_path: Path) -> None:
    """Local demo artifacts can be written and read through the storage contract."""
    storage = LocalFileStorage(tmp_path, url_prefix="local://demo")

    reference = storage.upload_bytes(
        "tenant-a/reports/report.pdf",
        b"demo-report",
        "application/pdf",
    )

    assert reference == "local://demo/tenant-a/reports/report.pdf"
    assert storage.download_bytes("tenant-a/reports/report.pdf") == b"demo-report"


def test_local_file_storage_rejects_parent_traversal(tmp_path: Path) -> None:
    """A blob name cannot escape the configured demo artifact directory."""
    storage = LocalFileStorage(tmp_path)

    with pytest.raises(ValueError, match="Invalid local storage path"):
        storage.upload_bytes("../outside.bin", b"unsafe")


def test_local_model_storage_uses_model_protocol(tmp_path: Path) -> None:
    """The ML adapter persists models while keeping the protocol's None return."""
    storage = LocalModelStorage(tmp_path)

    result = storage.upload_bytes("tenant-a/model.joblib", b"model")

    assert result is None
    assert storage.download_bytes("tenant-a/model.joblib") == b"model"
