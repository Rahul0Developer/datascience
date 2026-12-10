from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest

pytest.importorskip("pyspark")

from pyspark.sql import SparkSession
from pyspark.sql.types import (
    DoubleType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

from retailflow.cleaning import SILVER_COLUMNS, clean_data
from retailflow.spark_parity import clean_data_spark


@pytest.fixture(scope="module")
def spark():
    session = (
        SparkSession.builder
        .master("local[1]")
        .appName("retailflow-cleaning-parity-tests")
        .config("spark.ui.enabled", "false")
        .config("spark.driver.host", "127.0.0.1")
        .getOrCreate()
    )
    yield session
    session.stop()


def test_spark_cleaning_matches_pandas_reference(spark):
    bronze_columns = [
        "invoice", "stock_code", "description", "quantity", "invoice_date",
        "price", "customer_id", "country", "_source_file", "_source_sheet",
        "_batch_id", "_ingested_at", "_row_num",
    ]
    rows = [
        (
            " 10001 ", "P-01", "  Sample   product  ", 2,
            datetime(2011, 1, 1, 10, 0), 5.0, "12345", " United Kingdom ",
            "fixture.csv", "fixture", "batch-a", datetime(2011, 1, 1), 1,
        ),
        (
            "C10002", "POST", " Postage ", -1,
            datetime(2011, 1, 1, 11, 0), 0.0, None, "United Kingdom",
            "fixture.csv", "fixture", "batch-a", datetime(2011, 1, 1), 2,
        ),
        (
            "A10003", "M", " Manual  adjustment ", -2,
            datetime(2011, 1, 1, 12, 0), 0.0, "nan", " France ",
            "fixture.csv", "fixture", "batch-a", datetime(2011, 1, 1), 3,
        ),
        (
            None, None, None, None, None, None, None, None,
            "fixture.csv", "fixture", "batch-a", datetime(2011, 1, 1), 4,
        ),
    ]
    schema = StructType([
        StructField("invoice", StringType(), True),
        StructField("stock_code", StringType(), True),
        StructField("description", StringType(), True),
        StructField("quantity", LongType(), True),
        StructField("invoice_date", TimestampType(), True),
        StructField("price", DoubleType(), True),
        StructField("customer_id", StringType(), True),
        StructField("country", StringType(), True),
        StructField("_source_file", StringType(), True),
        StructField("_source_sheet", StringType(), True),
        StructField("_batch_id", StringType(), True),
        StructField("_ingested_at", TimestampType(), True),
        StructField("_row_num", LongType(), True),
    ])
    spark_bronze = spark.createDataFrame(rows, schema=schema)
    pandas_bronze = pd.DataFrame(rows, columns=bronze_columns)

    expected = clean_data(pandas_bronze)
    actual = clean_data_spark(spark_bronze).toPandas()

    pd.testing.assert_frame_equal(
        expected.loc[:, SILVER_COLUMNS].reset_index(drop=True),
        actual.loc[:, SILVER_COLUMNS].reset_index(drop=True),
        check_dtype=False,
        check_like=False,
    )
