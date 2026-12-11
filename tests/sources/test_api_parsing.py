import json
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests
from notebook_cells import load_cell

FIXTURES = Path(__file__).resolve().parent / "fixtures"
FX = load_cell("nb_07_api_fx_rates.Notebook", "parse_ecb_csv")
WEATHER = load_cell("nb_07_api_weather_load.Notebook", "parse_open_meteo")
WEATHER_FETCH = load_cell("nb_07_api_weather_load.Notebook", "get_with_retry")
ADMIN = load_cell("nb_08_api_fabric_admin.Notebook", "paginate")


def response(status=200, text="", payload=None, headers=None):
    mock = MagicMock()
    mock.status_code = status
    mock.text = text
    mock.headers = headers or {}
    mock.json.return_value = payload
    mock.raise_for_status.side_effect = requests.HTTPError(str(status)) if status >= 400 else None
    return mock


def session_returning(*responses):
    session = MagicMock()
    session.get.side_effect = list(responses)
    return session


def ecb_text():
    return (FIXTURES / "ecb_exr_daily.csv").read_text(encoding="utf-8")


def test_parse_ecb_csv_reads_recorded_response():
    rows = FX["parse_ecb_csv"](ecb_text())
    assert len(rows) == 12
    assert {row["currency"] for row in rows} == {"CHF", "GBP", "USD"}
    assert {row["base_currency"] for row in rows} == {"EUR"}
    assert rows[0] == {"rate_date": date(2026, 12, 1), "currency": "CHF", "base_currency": "EUR", "rate": 0.9193}


def test_parse_ecb_csv_rejects_missing_columns():
    with pytest.raises(ValueError, match="OBS_VALUE"):
        FX["parse_ecb_csv"]("KEY,CURRENCY,CURRENCY_DENOM,TIME_PERIOD\nx,USD,EUR,2026-12-01\n")


def test_parse_ecb_csv_skips_empty_and_rejects_non_positive():
    header = "CURRENCY,CURRENCY_DENOM,TIME_PERIOD,OBS_VALUE\n"
    assert FX["parse_ecb_csv"](header + "USD,EUR,2026-12-01,\nUSD,EUR,2026-12-02,NaN\n") == []
    with pytest.raises(ValueError, match="Non-positive"):
        FX["parse_ecb_csv"](header + "USD,EUR,2026-12-01,0\n")


def test_ecb_request_shape():
    url = FX["ecb_series_url"](["USD", "GBP"])
    params = FX["ecb_params"](date(2026, 12, 1), date(2026, 12, 5))
    assert url == "https://data-api.ecb.europa.eu/service/data/EXR/D.USD+GBP.EUR.SP00.A"
    assert params == {"startPeriod": "2026-12-01", "endPeriod": "2026-12-05", "format": "csvdata"}


def test_next_start_date_is_incremental():
    today = date(2026, 12, 11)
    assert FX["next_start_date"](date(2026, 12, 9), today, 30) == date(2026, 12, 10)
    assert FX["next_start_date"](None, today, 30) == date(2026, 11, 11)


def test_fetch_retries_429_then_parses():
    sleeps = []
    session = session_returning(response(429, headers={"Retry-After": "7"}), response(503), response(200, ecb_text()))
    rows = FX["fetch_fx_rates"](session, ["USD"], date(2026, 12, 1), date(2026, 12, 5), sleep=sleeps.append)
    assert len(rows) == 12
    assert sleeps[0] == 7.0
    assert len(sleeps) == 2


def test_fetch_retries_connection_errors_then_gives_up():
    session = MagicMock()
    session.get.side_effect = requests.ConnectionError("down")
    with pytest.raises(requests.ConnectionError):
        FX["get_with_retry"](session, "https://x", attempts=3, sleep=lambda _: None)
    assert session.get.call_count == 3


def test_fetch_treats_404_as_no_new_data():
    session = session_returning(response(404, "No results found"))
    assert FX["fetch_fx_rates"](session, ["USD"], date(2026, 12, 6), date(2026, 12, 6), sleep=lambda _: None) == []


def test_fetch_raises_on_client_error():
    session = session_returning(response(400, "bad key"))
    with pytest.raises(requests.HTTPError):
        FX["fetch_fx_rates"](session, ["USD"], date(2026, 12, 1), date(2026, 12, 5), sleep=lambda _: None)


def test_backoff_is_capped():
    assert FX["backoff_seconds"](10, jitter=lambda: 0.0) == 60.0
    assert FX["backoff_seconds"](1, jitter=lambda: 0.5) == 2.5


def open_meteo_payload():
    return json.loads((FIXTURES / "open_meteo_vienna.json").read_text(encoding="utf-8"))


def test_parse_open_meteo_reads_recorded_response():
    rows = WEATHER["parse_open_meteo"](open_meteo_payload(), "vienna")
    assert len(rows) == 4
    assert rows[0]["obs_date"] == date(2026, 12, 8)
    assert rows[0]["temp_max_c"] == 2.0
    assert rows[0]["precipitation_mm"] == 3.3
    assert {row["city"] for row in rows} == {"vienna"}


def test_parse_open_meteo_rejects_bad_payloads():
    payload = open_meteo_payload()
    payload["daily"]["precipitation_sum"] = payload["daily"]["precipitation_sum"][:-1]
    with pytest.raises(ValueError, match="differ in length"):
        WEATHER["parse_open_meteo"](payload, "vienna")
    with pytest.raises(ValueError, match="no daily block"):
        WEATHER["parse_open_meteo"]({"latitude": 1, "longitude": 2}, "vienna")
    del payload["daily"]["temperature_2m_min"]
    with pytest.raises(ValueError, match="temperature_2m_min"):
        WEATHER["parse_open_meteo"](payload, "vienna")


def test_parse_open_meteo_keeps_null_measurements():
    payload = open_meteo_payload()
    payload["daily"]["precipitation_sum"][0] = None
    assert WEATHER["parse_open_meteo"](payload, "vienna")[0]["precipitation_mm"] is None


def test_weather_fetch_honours_retry_after_then_succeeds():
    sleeps = []
    session = session_returning(response(429, headers={"Retry-After": "9"}), response(200, payload={}))
    result = WEATHER_FETCH["get_with_retry"](session, "https://x", sleep=sleeps.append)
    assert result.status_code == 200
    assert sleeps == [9.0]


def test_weather_fetch_params_request_one_forecast_day_in_utc():
    params = WEATHER_FETCH["open_meteo_params"](48.21, 16.37, 7)
    assert params["past_days"] == 7 and params["forecast_days"] == 1 and params["timezone"] == "UTC"
    assert params["daily"] == "temperature_2m_max,temperature_2m_min,precipitation_sum"


def test_fabric_admin_paginates_with_continuation_uri():
    session = session_returning(
        response(payload={"value": [{"id": "w1"}], "continuationUri": "https://api/next"}),
        response(429, headers={"Retry-After": "1"}),
        response(payload={"value": [{"id": "w2"}]}),
    )
    rows = ADMIN["paginate"](session, "https://api/workspaces", sleep=lambda _: None)
    assert [row["id"] for row in rows] == ["w1", "w2"]
    assert session.get.call_args_list[-1].args[0] == "https://api/next"


def test_fabric_admin_flattens_jobs_for_job_capable_items():
    items = [
        {"id": "i1", "displayName": "pl_daily", "type": "DataPipeline"},
        {"id": "i2", "displayName": "lh_bronze", "type": "Lakehouse"},
    ]
    capable = ADMIN["job_capable"](items)
    assert [item["id"] for item in capable] == ["i1"]
    instances = [{"id": "j1", "jobType": "Pipeline", "status": "Failed", "failureReason": {"message": "boom"}}]
    rows = ADMIN["job_rows"]("w1", capable[0], instances, "2026-12-11T00:00:00+00:00")
    assert rows[0]["failure_reason"] == "boom"
    assert rows[0]["item_name"] == "pl_daily"
