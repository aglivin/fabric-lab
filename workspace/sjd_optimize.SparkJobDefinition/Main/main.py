import sys

from pyspark.sql import SparkSession

RETENTION_HOURS = 168


def maintain(spark: SparkSession, lakehouse: str, table: str) -> None:
    name = f"{lakehouse}.dbo.{table}"
    spark.sql(f"OPTIMIZE {name} VORDER")
    spark.sql(f"VACUUM {name} RETAIN {RETENTION_HOURS} HOURS")


def main(argv: list[str]) -> None:
    lakehouse, *tables = argv
    spark = SparkSession.builder.appName("sjd_optimize").getOrCreate()
    for table in tables:
        maintain(spark, lakehouse, table)
    spark.stop()


if __name__ == "__main__":
    main(sys.argv[1:])
