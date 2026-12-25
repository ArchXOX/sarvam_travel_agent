import asyncio
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import config, main, recording
from app.models import PlanError, RunStats
from app.planner import Planner
from app.store import LimitReached, Store
from scripts import sheets
from scripts.compare import table, worst
from tests.helpers import FakeSarvam, FakeSearch, trip

BODY = json.loads(trip().model_dump_json())


@pytest.fixture
def client(monkeypatch, tmp_path):
    values = dict(SERPER_API_KEY="x", SARVAM_API_KEY="x", VISITOR_SALT="s", DATA_DIR=str(tmp_path),
                  TRIPS_PER_VISITOR="2", TRIPS_PER_DAY="3", PROXY_HOPS="1")
    for k, v in values.items():
        monkeypatch.setenv(k, v)
    config.get_settings.cache_clear()
    with TestClient(main.app) as c:
        main.app.state.planner = Planner(FakeSearch(), FakeSarvam(), "s")
        c.folder = tmp_path
        yield c
    config.get_settings.cache_clear()


def test_recovers_from_bad_and_partial_replies():
    stats = RunStats()
    plan = asyncio.run(Planner(FakeSearch(), FakeSarvam(), "s").plan(trip(), stats))
    scores = recording.score_plan(plan, '12671')
    assert scores["stops_written_pct"] == 100 and scores["stops_in_language_pct"] == 100
    assert scores["overlaps"] == scores["repeated_sights"] == scores["closed_visits"] == 0
    assert "99999" not in str(plan["o"])  # a train number with no source is removed
    assert [c["amount"] for c in plan["o"]["costs"]][:2] == [1800, 5000]
    assert stats.retries > 0


def test_gives_a_clear_error_when_the_model_keeps_failing():
    with pytest.raises(PlanError):
        asyncio.run(Planner(FakeSearch(), FakeSarvam(broken=True), "s").plan(trip(), RunStats()))


def test_limits_per_visitor_and_per_day(client):
    def go(ip):
        return client.post("/plan", json=BODY, headers={"X-Forwarded-For": ip}).status_code
    assert [go("1.1.1.1") for _ in range(3)] == [200, 200, 429]
    assert go("6.6.6.6, 1.1.1.1") == 429  # a made-up first address does not get round the limit
    assert go("2.2.2.2") == 200
    assert go("3.3.3.3") == 429           # daily total reached


def test_failed_trip_is_given_back_but_counts_towards_the_total(client):
    main.app.state.planner = Planner(FakeSearch(), FakeSarvam(broken=True), "s")
    codes = [client.post("/plan", json=BODY).status_code for _ in range(4)]
    assert codes == [502, 502, 502, 429]


def test_log_has_the_run_but_no_address(client):
    client.post("/plan", json=BODY, headers={"X-Forwarded-For": "9.8.7.6"})
    db = sqlite3.connect(client.folder / "app.db")
    row = db.execute("SELECT origin, destination, language, ok FROM runs").fetchone()
    assert row == ("Bengaluru", "Munnar", "Hindi", 1)
    assert b"9.8.7.6" not in (client.folder / "app.db").read_bytes()


@pytest.mark.parametrize("change", [{"end": "2027-01-01"}, {"end": "2027-01-30"}, {"language": "Klingon"},
                                    {"destination": "Bengaluru"}, {"travellers": 0}])
def test_rejects_bad_requests_without_using_a_trip(client, change):
    assert client.post("/plan", json={**BODY, **change}).status_code == 422
    assert sqlite3.connect(client.folder / "app.db").execute("SELECT count(*) FROM usage").fetchone() == (0,)


def test_limit_is_exact_when_requests_arrive_together(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    store = Store(str(tmp_path), "s")

    def one(_):
        try:
            store.take("1.1.1.1", "trip", 5, 100)
            return 1
        except LimitReached:
            return 0
    with ThreadPoolExecutor(12) as pool:
        assert sum(pool.map(one, range(40))) == 5


def test_saved_runs_become_a_comparison_table(tmp_path, monkeypatch):
    plan = asyncio.run(Planner(FakeSearch(), FakeSarvam(), "s").plan(trip(), RunStats()))
    for version in ("v3.0", "v3.1"):
        monkeypatch.setattr(config, "VERSION", version)
        recording.save_run(str(tmp_path), "Munnar", plan, 12.3, RunStats(), facts="nothing")
    recording.save_run(str(tmp_path), "Only in v3.1", None, 1, RunStats(), "It failed")
    text = table(str(tmp_path))
    assert "over the 1 test trips" in text and "|  | v3.0 | v3.1 |" in text
    assert "| Seconds | 12.3 | 12.3 |" in text and "| Trips finished | 1/1 | 1/1 |" in text
    assert "Only in v3.1: FAILED, It failed" in worst(str(tmp_path))


def test_rating_pages_hide_the_version_and_feed_the_table(tmp_path, monkeypatch):
    plan = asyncio.run(Planner(FakeSearch(), FakeSarvam(), "s").plan(trip(), RunStats()))
    recording.save_run(str(tmp_path / "runs"), "Munnar", plan, 12.3, RunStats())
    pages, runs = tmp_path / "pages", str(tmp_path / "runs")
    sheets.main(runs, str(pages))
    html = (pages / "Hindi_P001.html").read_text("utf-8")
    assert config.VERSION not in html and "Tea Valley Resort" in html
    file = tmp_path / "runs" / "ratings.csv"
    lines = file.read_text("utf-8-sig").splitlines()
    file.write_text(lines[0] + "\n" + f"P001,{config.VERSION},Munnar,A,4,2,5,3,4,too costly\n", "utf-8")
    sheets.main(runs, str(pages))  # running it again must keep the answers
    assert "| People's rating: costs (1-5) | 2 |" in table(runs)
