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

# # Open-Meteo weather: files to table
# Second half of `pl_api_weather`: the pipeline Copy activity lands raw Open-Meteo JSON in `Files/api/weather/<city>/<yyyy-MM-dd>.json`; this notebook validates the payloads and merges them into `lh_bronze.dbo.weather_daily` on (`city`, `obs_date`).

# PARAMETERS CELL ********************

source_folder = "Files/api/weather"
environment = "dev"
run_id = "manual"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import json
from datetime import date

OPEN_METEO_DAILY_FIELDS = ("time", "temperature_2m_max", "temperature_2m_min", "precipitation_sum")


def city_from_path(path):
    parts = [part for part in path.replace("\\", "/").split("/") if part]
    return parts[-2].lower()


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


def latest_per_key(rows):
    latest = {}
    for row in rows:
        latest[(row["city"], row["obs_date"])] = row
    return list(latest.values())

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

files = (
    spark.read.option("wholetext", True)
    .option("recursiveFileLookup", True)
    .text(source_folder)
    .withColumn("path", F.input_file_name())
    .orderBy("path")
    .collect()
)
rows = latest_per_key(
    [row for file in files for row in parse_open_meteo(json.loads(file["value"]), city_from_path(file["path"]))]
)
print(f"Parsed {len(rows)} city-days from {len(files)} files")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

if rows:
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

notebookutils.notebook.exit(json.dumps({"files": len(files), "rows": len(rows)}))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
