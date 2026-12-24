"""The starter Flight's own logic, run against local DuckDB instead of MotherDuck and Wikimedia."""
from __future__ import annotations

import datetime as dt
import http.client
import importlib.util
import io
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import duckdb
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FLIGHTS = ["flights/wikipedia-pageviews-ingest/src/flight.py", "examples/ncs-field-recovery/src/flight.py"]


def load(path: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location("starter_flight_under_test", REPO_ROOT / path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


@pytest.mark.parametrize("path", FLIGHTS)
@pytest.mark.parametrize("raw", ["{broken", "[]"])
def test_invalid_json_config_stops_the_run(path: str, raw: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # Falling back to the defaults would make a preview write the production database.
    monkeypatch.setenv("MOTHERDUCK_FLIGHT_CONFIG", raw)
    with pytest.raises(SystemExit, match="refusing to fall back to defaults"):
        load(path)


@pytest.mark.parametrize("path", FLIGHTS)
@pytest.mark.parametrize("error", [TimeoutError("read"), ConnectionResetError(), http.client.IncompleteRead(b"")])
def test_a_dropped_response_is_retried(path: str, error: Exception, monkeypatch: pytest.MonkeyPatch) -> None:
    flight = load(path)

    class Dropped(io.BytesIO):
        def read(self, size: int | None = -1, /) -> bytes:
            raise error

    responses: list[Any] = [Dropped(), io.BytesIO(json.dumps({"items": []}).encode())]
    monkeypatch.setattr(flight.urllib.request, "urlopen", lambda *args, **kwargs: responses.pop(0))
    monkeypatch.setattr(flight.time, "sleep", lambda seconds: None)
    assert flight.fetch_json("https://example.test", "agent") == {"items": []}


def test_a_repeated_article_is_loaded_once(monkeypatch: pytest.MonkeyPatch) -> None:
    flight = load(FLIGHTS[0])
    urls: list[str] = []

    def fetch(url: str, user_agent: str) -> dict[str, Any]:
        urls.append(url)
        return {"items": []}

    monkeypatch.setenv("WIKIPEDIA_PAGEVIEWS_ARTICLES", "DuckDB, MotherDuck,DuckDB")
    monkeypatch.setattr(flight, "fetch_json", fetch)
    flight.fetch_pageviews()
    assert [url.split("/")[-4] for url in urls] == ["DuckDB", "MotherDuck"]


def test_upsert_replaces_loaded_days_and_keeps_older_ones() -> None:
    flight = load(FLIGHTS[0])
    now = dt.datetime(2026, 9, 9, tzinfo=dt.timezone.utc)

    def row(day: int, views: int) -> tuple[Any, ...]:
        return ("en.wikipedia.org", "DuckDB", "all-access", "user", "daily", dt.date(2026, 9, day), views, now)

    with duckdb.connect() as con:
        con.execute("ATTACH ':memory:' AS pageviews")

        class MotherDuckConnection:
            """Local DuckDB has no CREATE DATABASE; everything else runs as written."""

            def execute(self, sql: str) -> Any:
                return None if sql.startswith("CREATE DATABASE ") else con.execute(sql)

        flight.ensure_schema(MotherDuckConnection(), "pageviews", "main")
        flight.upsert_rows(con, "main", [row(1, 10), row(2, 20)])
        con.execute("DROP TABLE incoming_pageviews")
        flight.upsert_rows(con, "main", [row(2, 25), row(3, 30)])
        assert con.execute("SELECT day(viewed_on), views FROM main.pageviews_daily ORDER BY 1").fetchall() == [
            (1, 10), (2, 25), (3, 30),
        ]
