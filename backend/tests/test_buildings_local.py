from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import mongomock
import pytest

from backend.app.auth.service import CurrentUserContext
from backend.app.core.constants import ROLE_VKALLPA_ADMIN
from backend.app.core.mongo import (
    get_enedis_usage_points_collection,
    reset_database_state,
    set_test_database,
)
from backend.app.routers.buildings import list_buildings
from backend.app.services.data_repository import DataRepository


@pytest.fixture(autouse=True)
def isolated_database() -> Generator[None]:
    """Use an isolated Mongo database for local building catalog tests."""
    reset_database_state()
    set_test_database(mongomock.MongoClient()["vkallpa_buildings_local_test"])
    yield
    reset_database_state()


def test_platform_building_catalog_uses_mongo_in_local_mode(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Tenant creation stays available when the demo has no Azure settings."""
    monkeypatch.setenv("VKALLPA_LOCAL_STORAGE_DIR", str(tmp_path))
    get_enedis_usage_points_collection().insert_many(
        [
            {"building_id": "site-b", "label": "Site B"},
            {"building_id": "site-a", "label": "Site A"},
        ]
    )
    actor = cast(
        CurrentUserContext,
        SimpleNamespace(role=ROLE_VKALLPA_ADMIN),
    )
    default_repo = DataRepository()

    result = list_buildings(
        tenant_id=None,
        current_user=actor,
        default_repo=default_repo,
        scoped_repo=default_repo,
    )

    assert result == {
        "items": [
            {"id": "site-a", "label": "Site A"},
            {"id": "site-b", "label": "Site B"},
        ]
    }
