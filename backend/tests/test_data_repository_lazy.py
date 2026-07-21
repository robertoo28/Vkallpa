from __future__ import annotations

from pathlib import Path

import pytest

from backend.app.services import data_repository
from backend.app.services.data_repository import AzureDataError, DataRepository


def test_data_repository_defers_azure_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Enedis-backed requests can build dependencies without Azure settings."""

    def raise_missing_config() -> None:
        raise RuntimeError("Azure is not configured")

    monkeypatch.setattr(data_repository, "AzureBlobClient", raise_missing_config)

    repository = DataRepository()

    with pytest.raises(AzureDataError, match="Azure is not configured"):
        repository.list_blobs()


def test_data_repository_returns_empty_catalog_in_local_mode(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The local presentation stack must not attempt an Azure connection."""

    def raise_missing_config() -> None:
        raise RuntimeError("Azure should not be initialized")

    monkeypatch.setenv("VKALLPA_LOCAL_STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr(data_repository, "AzureBlobClient", raise_missing_config)

    assert DataRepository().list_blobs() == []
