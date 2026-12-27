"""Core guarantees: the ledger detects tampering, the agent guard blocks unsafe SQL,
AQI sub-indices match CPCB breakpoints."""
import json
import shutil

import duckdb
import pytest

from vp import agent, ledger, warehouse


@pytest.fixture()
def tmp_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "ENTRIES", tmp_path / "entries")
    monkeypatch.setattr(ledger, "CHAIN", tmp_path / "chain.jsonl")
    monkeypatch.setattr(ledger, "today_ist", lambda: "2026-09-30")  # fixed clock: the dates below stay in the future
    (tmp_path / "entries").mkdir()
    return tmp_path


def rows(d):
    return [{"source": "vayu", "issue_date": d, "target_date": d, "horizon_h": h, "p10": 300.0, "p50": 350.0 + h,
             "p90": 420.0, "p_severe": 0.2} for h in (24, 48, 72)]


def test_chain_verifies(tmp_ledger):
    for d in ("2026-10-01", "2026-10-02", "2026-10-03"):
        ledger.commit(rows(d), d, "abc123")
    v = ledger.verify()
    assert v["ok"] and v["blocks"] == 3


def test_append_only(tmp_ledger):
    ledger.commit(rows("2026-10-01"), "2026-10-01", "x")
    with pytest.raises(RuntimeError):
        ledger.commit(rows("2026-10-01"), "2026-10-01", "x")


def test_edit_entry_detected(tmp_ledger):
    for d in ("2026-10-01", "2026-10-02"):
        ledger.commit(rows(d), d, "x")
    p = tmp_ledger / "entries" / "2026-10-01.jsonl"
    p.write_text(p.read_text().replace('"p50":374', '"p50":300'))
    v = ledger.verify()
    assert not v["ok"] and any("merkle" in x for x in v["problems"])


def test_rewrite_block_detected(tmp_ledger):
    for d in ("2026-10-01", "2026-10-02"):
        ledger.commit(rows(d), d, "x")
    blocks = [json.loads(l) for l in (tmp_ledger / "chain.jsonl").read_text().splitlines()]
    blocks[0]["n"] = 99
    (tmp_ledger / "chain.jsonl").write_text("\n".join(json.dumps(b) for b in blocks) + "\n")
    assert not ledger.verify()["ok"]


def test_merkle_proof_roundtrip():
    hs = [ledger.sha(str(i)) for i in range(7)]
    root = ledger.merkle(hs)
    for i, h in enumerate(hs):
        acc = h
        for side, sib in ledger.merkle_proof(hs, i):
            acc = ledger.sha(sib + acc) if side == "L" else ledger.sha(acc + sib)
        assert acc == root


@pytest.mark.parametrize("sql", [
    "drop table aqi_daily", "select 1; drop table x", "select * from raw_aqi",
    "select * from read_csv('/etc/passwd')", "copy v_aqi_daily to 'x.csv'", "update v_aqi_daily set aqi=1"])
def test_guard_blocks(sql):
    with pytest.raises(ValueError):
        agent.guard(sql)


def test_guard_allows_views_and_ctes():
    g = agent.guard("with s as (select date, aqi from v_aqi_daily) select * from s join v_wind_daily w using (date)")
    assert g.endswith("limit 1000")


@pytest.mark.parametrize("pm25,expected", [(30, 50), (60, 100), (90, 200), (120, 300), (250, 400)])
def test_cpcb_pm25_breakpoints(pm25, expected):
    con = duckdb.connect()
    con.execute(warehouse.MACROS)
    assert round(con.execute(f"select si_pm25({pm25})").fetchone()[0]) == expected


def test_psi_flags_real_shift_not_noise():
    import numpy as np
    from vp.extras import _psi
    rng = np.random.default_rng(0)
    ref = rng.normal(0, 1, 600)
    same = _psi(ref, rng.normal(0, 1, 30))
    shifted = _psi(ref, rng.normal(2.5, 1, 30))
    assert shifted > 1.0 and shifted > 4 * same


GRID = ('Year,2017\r\nJanuary-2017,' + ",".join(f"{h:02d}:00:00" for h in range(24)) + '\r\n"\n"\r\n'
        'February-2017,' + ",".join(f"{h:02d}:00:00" for h in range(24)) + '\r\n'
        '1,,,,,,,,,,,,,,,,,,,,,,,,\r\n2,,,,,,,,,,,,,,375.0,,316.0,,310.0,,220.0,,308.0,,157.0\r\n'
        '3,120.0,,98.0,,93.0,,87.0,,147.0,98.0,140.0,120.0,,64.0,,95.0,,113.0,,120.0,,150.0,180.0,167.0\r\n')


def test_cpcb_grid_parser():
    from vp.ingest import _parse_cpcb_grid
    df = _parse_cpcb_grid(GRID, "Alipur")
    assert len(df) == 6 + 15
    first = df.sort_values("ts").iloc[0]
    assert str(first.ts) == "2017-02-02 13:00:00" and first.aqi == 375.0


def test_station_names_match_across_series():
    from vp.ingest import station_key
    assert station_key("ihbas-dilshad-garden-cpcb-aqi-data-2017-2023") == station_key("ihbas-cpcb-15-minute-aqi-data-for-2024-25")
    assert station_key("okhla-phase-2-dpcc-aqi-data-2017-2023") == station_key("Okhla Phase 2 15 minute AQI Data for 2024-25")


def test_parse_json_tolerates_fences_and_prose():
    from vp.agent import parse_json
    assert parse_json('```json\n{"sql": "select 1"}\n```')["sql"] == "select 1"
    assert parse_json('Sure: {"sql": "select 2", "why": "x"} hope that helps')["sql"] == "select 2"


def test_ledger_refuses_past_targets(tmp_path):
    from vp import ledger
    ledger.use_dir(tmp_path)
    past = {"source": "vayu", "issue_date": "2020-01-01", "target_date": "2020-01-02", "horizon_h": 24, "p50": 100.0}
    with pytest.raises(RuntimeError, match="not in the future"):
        ledger.commit([past], "2020-01-01", "test")


def test_grade_after_scalar_query(tmp_ledger):
    """DuckDB 2 rejects register() while an earlier result is open; this broke the daily run."""
    ledger.commit(rows("2026-10-01"), "2026-10-01", "x")
    con = duckdb.connect()
    con.execute(warehouse.MACROS)
    con.execute("create table aqi_daily as select date '2026-10-01' as date, 360 as aqi, 'cpcb_bulletin' as source")
    assert warehouse.scalar(con, "select si_pm25(?)", [60]) == 100
    assert len(ledger.grade(con)) == 3


@pytest.mark.parametrize("age,ok", [(1, True), (3, True), (4, False)])
def test_feed_outage_uses_recent_snapshot_only(tmp_path, monkeypatch, age, ok):
    from datetime import date, timedelta
    import pandas as pd
    from vp import config, ingest
    from vp.runner import Run
    monkeypatch.setattr(config, "RAW", tmp_path)
    (tmp_path / "weather").mkdir()
    pd.DataFrame({"x": [1]}).to_parquet(tmp_path / "weather" / f"forecast_{date.today() - timedelta(days=age):%Y%m%d}.parquet")
    pd.DataFrame({"x": [1, 2]}).to_parquet(tmp_path / "weather" / "hist_delhi_2026.parquet")

    def down(res):
        raise RuntimeError("HTTP 429")

    run = Run("daily")
    with run.step("ingest", "weather") as r:
        r.rows_out = len(ingest.live_or_recent(r, down, "weather", "forecast"))
    assert run.steps[0].status == ("warn" if ok else "failed")
    assert run.failed is not ok


BULLETINS = {  # the three layouts CPCB has used in 2026
    "one line": "Air Quality Index on Jan 21 , 2026 @ 4 PM (Average of past 24 hours) 21 Baddi Poor 210 PM10 1/1 "
                "70 Delhi Very Poor 322 PM2.5, PM10 38/40 71 Dewas Moderate 122 PM10 1/1",
    "cell per line": "Air Quality Index on Jan 21 , 2026\n@ 4 PM\n70\nDelhi\nVery Poor\n322\nPM 2.5\n38/40\n71\nDewas\nModerate\n122",
    "category last": "Air Quality Index on Jan 21, 2026 @ 4 PM\n69 Dehradun 91 1/1\nSatisfactory PM 2.5\n70 Delhi 322 38/40\nVery Poor PM 2.5, PM 10\n71 Dewas 122 1/1",
}


@pytest.mark.parametrize("layout", BULLETINS)
def test_bulletin_parser(layout):
    from datetime import date
    from vp.ingest import parse_bulletin
    assert parse_bulletin(BULLETINS[layout], date(2026, 1, 21)) == {"aqi": 322, "stations": 38, "stations_total": 40}
    assert parse_bulletin(BULLETINS[layout], date(2026, 1, 22)) is None  # another day's file
    assert parse_bulletin(BULLETINS[layout].replace("322", "222"), date(2026, 1, 21)) is None  # figure and category disagree


def test_bulletins_resume_and_survive_an_outage(tmp_path, monkeypatch):
    from vp import config, ingest
    from vp.runner import StepResult
    monkeypatch.setattr(config, "RAW", tmp_path)
    asked = []

    def fake(day, status="ok"):
        asked.append(day)
        return {"date": day, "aqi": 300 if status == "ok" else None, "stations": 40, "stations_total": 40, "status": status}

    monkeypatch.setattr(ingest, "_bulletin", fake)
    first = ingest.cpcb_official(StepResult("ingest", "x"))
    assert len(first) == len(asked) > 300
    asked.clear()
    ingest.cpcb_official(StepResult("ingest", "x"))
    assert not asked  # nothing is fetched twice
    (tmp_path / "official" / "delhi.parquet").unlink()
    monkeypatch.setattr(ingest, "_bulletin", lambda d: fake(d, "unreachable: HTTP 503"))
    asked.clear()
    res = StepResult("ingest", "x")
    assert ingest.cpcb_official(res).empty and len(asked) == 6  # gives up after one batch instead of hammering
    assert not res.checks[0].passed and res.checks[0].severity == "warn"


def test_station_clock_is_indian_time():
    import pandas as pd
    from vp.ingest import _parse_long
    from vp.runner import StepResult
    for suffix in ("", "Z", "+05:30"):
        df = pd.DataFrame({"Timestamp": [f"2024-11-01 {h:02d}:00:00{suffix}" for h in range(24)], "PM2.5 (µg/m³)": range(24)})
        out = _parse_long(df, "X", StepResult("ingest", "x"))
        assert str(out.ts.min()) == "2024-11-01 00:00:00" and str(out.ts.max()) == "2024-11-01 23:00:00"


@pytest.fixture()
def raw(tmp_path, monkeypatch):
    import pandas as pd
    from vp import config
    monkeypatch.setattr(config, "RAW", tmp_path)
    monkeypatch.setattr(warehouse, "RAW", tmp_path.as_posix())
    for s in ("official", "aqi", "fires"):
        (tmp_path / s).mkdir()
    ts = pd.date_range("2026-01-01 16:00", periods=48, freq="h")  # two AQI days: 2 and 3 January
    pd.concat([pd.DataFrame({"station": f"S{i}", "ts": ts, "pm25": 60.0, "pm10": 100.0, "aqi": float("nan")}) for i in range(5)]) \
        .to_parquet(tmp_path / "aqi" / "a.parquet")
    pd.DataFrame({"date": pd.to_datetime(["2026-01-02"]), "aqi": [380.0], "stations": [39.0], "stations_total": [40.0], "status": ["ok"]}) \
        .to_parquet(tmp_path / "official" / "delhi.parquet")
    fire = {"time_utc": "0800", "lat": 30.0, "lon": 75.0, "frp": 1.0, "confidence": "n", "satellite": "N", "state": "Punjab"}
    for name, days in (("live_20260107", ["2026-01-03"]), ("live_20260120", ["2026-01-20"])):
        pd.DataFrame([{"date": pd.Timestamp(d).date(), **fire} for d in days]).to_parquet(tmp_path / "fires" / f"{name}.parquet")
    con = duckdb.connect()
    con.execute(warehouse.MACROS)
    from vp.runner import StepResult
    warehouse.load_raw(con, StepResult("validate", "x"))
    for t in ("station_daily", "aqi_daily", "fires_daily"):
        warehouse.transform(con, t)
    return con


def test_official_aqi_wins_and_day_ends_at_4pm(raw):
    rows = raw.execute("select date::varchar, aqi, source, n_stations from aqi_daily order by date").fetchall()
    assert rows == [("2026-01-02", 380, "cpcb_bulletin", 39), ("2026-01-03", 100, "stations", 5)]


def test_missing_fire_days_are_unknown_not_zero(raw):
    f = dict(raw.execute("select date::varchar, fires from fires_daily").fetchall())
    assert f["2026-01-03"] == 1 and f["2026-01-05"] == 0  # inside a file's window
    assert f["2026-01-10"] is None  # no file covers it
