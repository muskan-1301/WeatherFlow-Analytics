"""Create Delta tables and merge completed captures in a Databricks schema."""
from weatherflow import CITIES, SQL, read_landing

TABLES = {
    "city_dim": ("city STRING, city_name STRING, latitude DOUBLE, longitude DOUBLE", ("city",)),
    "bronze_capture": ("capture_id STRING, city STRING, captured_at STRING, raw_json STRING", ("capture_id",)),
    "silver_capture": ("capture_id STRING, city STRING, captured_at STRING", ("capture_id",)),
    "silver_hour": (
        "capture_id STRING, valid_hour STRING, temp_c DOUBLE, humidity DOUBLE, rain_mm DOUBLE",
        ("capture_id", "valid_hour"),
    ),
    "date_dim": ("utc_date STRING, forecast_year INT, forecast_month INT, forecast_day INT", ("utc_date",)),
    "hourly_fact": (
        "city STRING, valid_hour STRING, utc_date STRING, capture_id STRING, captured_at STRING, "
        "temp_c DOUBLE, humidity DOUBLE, rain_mm DOUBLE",
        ("city", "valid_hour"),
    ),
}


def merge(spark, table, source, keys, update=False):
    source.createOrReplaceTempView("weatherflow_incoming")
    on = " AND ".join(f"target.{key} = incoming.{key}" for key in keys)
    match = "WHEN MATCHED THEN UPDATE SET *" if update else ""
    try:
        spark.sql(f"""
            MERGE INTO {table} AS target USING weatherflow_incoming AS incoming ON {on}
            {match}
            WHEN NOT MATCHED THEN INSERT *
        """)
    finally:
        spark.catalog.dropTempView("weatherflow_incoming")


def load_delta(spark, landing):
    bronze, captures, readings = read_landing(landing)
    for name, (schema, _) in TABLES.items():
        spark.sql(f"CREATE TABLE IF NOT EXISTS {name} ({schema}) USING DELTA")

    def load_rows(table, rows):
        if rows:
            schema, keys = TABLES[table]
            merge(spark, table, spark.createDataFrame(rows, schema), keys)

    load_rows("city_dim", [(city, *information) for city, information in CITIES.items()])
    load_rows("bronze_capture", bronze)
    load_rows("silver_capture", captures)
    load_rows("silver_hour", readings)

    latest = spark.sql((SQL / "latest.sql").read_text())
    dates = latest.selectExpr(
        "utc_date", "year(to_date(utc_date)) AS forecast_year",
        "month(to_date(utc_date)) AS forecast_month", "day(to_date(utc_date)) AS forecast_day",
    ).distinct()
    merge(spark, "date_dim", dates, TABLES["date_dim"][1])
    merge(spark, "hourly_fact", latest, TABLES["hourly_fact"][1], update=True)
    spark.sql(f"CREATE OR REPLACE VIEW daily_forecast AS {(SQL / 'daily.sql').read_text()}")
    return spark.table("daily_forecast").orderBy("utc_date", "city")
