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

# # ECB FX rates (REST API ingest)
# Loads daily euro reference rates from the public ECB Data Portal API (`https://data-api.ecb.europa.eu`, no key) into `lh_bronze.dbo.fx_rates`.
# - Incremental: starts the day after the last loaded `rate_date`, or `initial_days` back on the first run.
# - Retries: exponential backoff with jitter on connection errors, 429 and 5xx; honours `Retry-After`.
# - Schema enforcement: the parser checks the CSV header and value types; the Delta table has a fixed schema and the load is a `MERGE` on (`rate_date`, `currency`), so reruns are idempotent.

# PARAMETERS CELL ********************

currencies = "USD,GBP,CHF,PLN,CZK"
initial_days = 30
run_id = "manual"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import csv
import io
import random
import time
from datetime import date, timedelta

import requests

ECB_API = "https://data-api.ecb.europa.eu/service/data/EXR"
ECB_REQUIRED_COLUMNS = ("CURRENCY", "CURRENCY_DENOM", "TIME_PERIOD", "OBS_VALUE")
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


def ecb_series_url(currency_codes):
    return f"{ECB_API}/D.{'+'.join(currency_codes)}.EUR.SP00.A"


def ecb_params(start, end):
    return {"startPeriod": start.isoformat(), "endPeriod": end.isoformat(), "format": "csvdata"}


def parse_ecb_csv(text):
    reader = csv.DictReader(io.StringIO(text))
    missing = [column for column in ECB_REQUIRED_COLUMNS if column not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"ECB response misses columns {missing}")
    rows = []
    for record in reader:
        if not record["OBS_VALUE"] or record["OBS_VALUE"] == "NaN":
            continue
        rate = float(record["OBS_VALUE"])
        if rate <= 0:
            raise ValueError(f"Non-positive rate {rate} for {record['CURRENCY']} on {record['TIME_PERIOD']}")
        rows.append(
            {
                "rate_date": date.fromisoformat(record["TIME_PERIOD"]),
                "currency": record["CURRENCY"],
                "base_currency": record["CURRENCY_DENOM"],
                "rate": rate,
            }
        )
    return rows


def next_start_date(last_loaded, today, initial_days):
    return last_loaded + timedelta(days=1) if last_loaded else today - timedelta(days=initial_days)


def fetch_fx_rates(session, currency_codes, start, end, sleep=time.sleep):
    response = get_with_retry(session, ecb_series_url(currency_codes), ecb_params(start, end), sleep=sleep)
    if response.status_code == 404:
        return []
    response.raise_for_status()
    return parse_ecb_csv(response.text)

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
target = f"{settings.lh_bronze}.dbo.fx_rates"

FX_SCHEMA = StructType(
    [
        StructField("rate_date", DateType(), False),
        StructField("currency", StringType(), False),
        StructField("base_currency", StringType(), False),
        StructField("rate", DoubleType(), False),
    ]
)

spark.sql(
    f"CREATE TABLE IF NOT EXISTS {target} "
    "(rate_date DATE NOT NULL, currency STRING NOT NULL, base_currency STRING NOT NULL, rate DOUBLE NOT NULL, "
    "_ingested_at TIMESTAMP, _run_id STRING) USING DELTA"
)

last_loaded = spark.table(target).agg(F.max("rate_date")).first()[0]
today = date.today()
start = next_start_date(last_loaded, today, int(initial_days))
codes = [code.strip().upper() for code in currencies.split(",") if code.strip()]

rows = fetch_fx_rates(requests.Session(), codes, start, today) if start <= today else []
print(f"ECB returned {len(rows)} rows for {codes} from {start} to {today}")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

if rows:
    updates = (
        spark.createDataFrame(rows, FX_SCHEMA)
        .withColumn("_ingested_at", F.current_timestamp())
        .withColumn("_run_id", F.lit(run_id))
    )
    (
        DeltaTable.forName(spark, target)
        .alias("t")
        .merge(updates.alias("s"), "t.rate_date = s.rate_date AND t.currency = s.currency")
        .whenMatchedUpdateAll()
        .whenNotMatchedInsertAll()
        .execute()
    )

display(spark.table(target).groupBy("currency").agg(F.count("*").alias("rows"), F.max("rate_date").alias("last_date")))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import json

notebookutils.notebook.exit(json.dumps({"rows": len(rows), "start": start.isoformat(), "end": today.isoformat()}))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
