# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "00000000-0000-0000-0000-000000000001",
# META       "default_lakehouse_name": "lh_bronze",
# META       "default_lakehouse_workspace_id": "00000000-0000-0000-0000-000000000000"
# META     }
# META   }
# META }

# MARKDOWN ********************

# # Open-Meteo weather: fetch and merge one city
# Called by `pl_api_weather` once per city (ForEach). The notebook fetches Open-Meteo with `requests` (timeout, retry with backoff, `Retry-After`), keeps the raw JSON in `Files/api/weather/<city>/<yyyy-MM-dd>.json` and merges the daily rows into `lh_bronze.dbo.weather_daily` on (`city`, `obs_date`).

# PARAMETERS CELL ********************

city = "vienna"
latitude = 48.21
longitude = 16.37
past_days = 7
run_date = ""
landing_folder = "api/weather"
environment = "dev"
run_id = "manual"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import json
import random
import time
from datetime import date

import requests

OPEN_METEO_API = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_DAILY_FIELDS = ("time", "temperature_2m_max", "temperature_2m_min", "precipitation_sum")
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


def backoff_seconds(attempt, base=2.0, cap=60.0, jitter=random.random):
    return min(cap, base**attempt) + jitter()


def retry_delay(response, attempt):
    retry_after = response.headers.get("Retry-After", "")
    return float(retry_after) if retry_after.isdigit() else backoff_seconds(attempt)


def get_with_retry(session, url, params=None, attempts=5, sleep=time.sleep):
    for attempt in range(1, attempts + 1):
        last = attempt == attempts
        try:
            response = session.get(url, params=params, timeout=30)
        except (requests.ConnectionError, requests.Timeout):
            if last:
                raise
            sleep(backoff_seconds(attempt))
            continue
        if response.status_code not in RETRYABLE_STATUS or last:
            return response
        sleep(retry_delay(response, attempt))


def open_meteo_params(latitude, longitude, past_days):
    return {
        "latitude": latitude,
        "longitude": longitude,
        "daily": ",".join(OPEN_METEO_DAILY_FIELDS[1:]),
        "timezone": "UTC",
        "forecast_days": 1,
        "past_days": past_days,
    }


def optional_float(value):
    return None if value is None else float(value)


def parse_open_meteo(payload, city):
    daily = payload.get("daily")
    if not isinstance(daily, dict):
        raise ValueError(f"{city}: Open-Meteo payload has no daily block")
    missing = [field for field in OPEN_METEO_DAILY_FIELDS if field not in daily]
    if missing:
        raise ValueError(f"{city}: Open-Meteo daily block misses {missing}")
    lengths = {len(daily[field]) for field in OPEN_METEO_DAILY_FIELDS}
    if len(lengths) != 1:
        raise ValueError(f"{city}: Open-Meteo daily arrays differ in length {sorted(lengths)}")
    return [
        {
            "city": city,
            "latitude": float(payload["latitude"]),
            "longitude": float(payload["longitude"]),
            "obs_date": date.fromisoformat(day),
            "temp_max_c": optional_float(t_max),
            "temp_min_c": optional_float(t_min),
            "precipitation_mm": optional_float(rain),
        }
        for day, t_max, t_min, rain in zip(
            daily["time"], daily["temperature_2m_max"], daily["temperature_2m_min"], daily["precipitation_sum"]
        )
    ]

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

city_key = city.lower()
landing_date = run_date or date.today().isoformat()

response = get_with_retry(requests.Session(), OPEN_METEO_API, open_meteo_params(latitude, longitude, past_days))
response.raise_for_status()
payload = response.json()
rows = parse_open_meteo(payload, city_key)

raw_path = f"Files/{landing_folder}/{city_key}/{landing_date}.json"
notebookutils.fs.put(raw_path, json.dumps(payload), True)
print(f"{city_key}: {len(rows)} city-days, raw JSON in {raw_path}")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.types import DateType, DoubleType, StringType, StructField, StructType

settings = notebookutils.variableLibrary.getLibrary("vl_settings")
target = f"{settings.lh_bronze}.dbo.weather_daily"

WEATHER_SCHEMA = StructType(
    [
        StructField("city", StringType(), False),
        StructField("latitude", DoubleType(), False),
        StructField("longitude", DoubleType(), False),
        StructField("obs_date", DateType(), False),
        StructField("temp_max_c", DoubleType(), True),
        StructField("temp_min_c", DoubleType(), True),
        StructField("precipitation_mm", DoubleType(), True),
    ]
)

spark.sql(
    f"CREATE TABLE IF NOT EXISTS {target} "
    "(city STRING NOT NULL, latitude DOUBLE NOT NULL, longitude DOUBLE NOT NULL, obs_date DATE NOT NULL, "
    "temp_max_c DOUBLE, temp_min_c DOUBLE, precipitation_mm DOUBLE, _ingested_at TIMESTAMP, _run_id STRING, "
    "_environment STRING) USING DELTA"
)

updates = (
    spark.createDataFrame(rows, WEATHER_SCHEMA)
    .withColumn("_ingested_at", F.current_timestamp())
    .withColumn("_run_id", F.lit(run_id))
    .withColumn("_environment", F.lit(environment))
)
(
    DeltaTable.forName(spark, target)
    .alias("t")
    .merge(updates.alias("s"), "t.city = s.city AND t.obs_date = s.obs_date")
    .whenMatchedUpdateAll()
    .whenNotMatchedInsertAll()
    .execute()
)

notebookutils.notebook.exit(json.dumps({"city": city_key, "rows": len(rows), "raw_path": raw_path}))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
