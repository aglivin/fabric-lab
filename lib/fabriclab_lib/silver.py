from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

INGESTED_AT = "_ingested_at"


def quoted(name: str):
    return F.col(f"`{name}`")


def cast_types(frame: DataFrame, types: dict[str, str]) -> DataFrame:
    return frame.select(
        *[F.trim(quoted(name)).cast(data_type).alias(name) for name, data_type in types.items()],
        F.col(INGESTED_AT),
    )


def drop_null_keys(frame: DataFrame, keys: list[str]) -> DataFrame:
    return frame.dropna(subset=keys)


def deduplicate_latest(frame: DataFrame, keys: list[str]) -> DataFrame:
    latest_first = Window.partitionBy(*[quoted(key) for key in keys]).orderBy(F.col(INGESTED_AT).desc())
    return (
        frame.withColumn("_rank", F.row_number().over(latest_first))
        .filter(F.col("_rank") == 1)
        .drop("_rank")
    )


def to_silver(frame: DataFrame, spec: dict) -> DataFrame:
    typed = cast_types(frame, spec["types"])
    return deduplicate_latest(drop_null_keys(typed, spec["keys"]), spec["keys"])
