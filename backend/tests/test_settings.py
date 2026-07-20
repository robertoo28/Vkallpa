from __future__ import annotations

from pytest import MonkeyPatch

from backend.app.core.settings import Settings


def test_settings_accepts_comma_separated_cors_origins(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "CORS_ALLOW_ORIGINS",
        "https://test.example.com,http://localhost:8080",
    )

    parsed_settings = Settings()  # pyright: ignore[reportCallIssue]

    assert parsed_settings.cors_allow_origins == [
        "https://test.example.com",
        "http://localhost:8080",
    ]


def test_settings_accepts_json_cors_origins(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv(
        "CORS_ALLOW_ORIGINS",
        '["https://test.example.com", "http://localhost:8080"]',
    )

    parsed_settings = Settings()  # pyright: ignore[reportCallIssue]

    assert parsed_settings.cors_allow_origins == [
        "https://test.example.com",
        "http://localhost:8080",
    ]
