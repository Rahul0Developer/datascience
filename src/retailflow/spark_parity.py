"""Optional PySpark implementation of the pandas Bronze-to-Silver cleaning step.

Install with: python -m pip install -e ".[spark]"

This is a parity/reference adapter, not a claim that the full validation and
Gold layers are Spark-native. Business validation remains in the pandas
reference implementation until a separately tested Spark equivalent exists.
"""

from __future__ import annotations

import pandas as pd

from retailflow.cleaning import SILVER_COLUMNS, classify_transaction, compute_line_key


def clean_data_spark(bronze, special_stock_codes: tuple[str, ...] = ("POST", "C2", "M", "D", "B")):
    """Return a Spark DataFrame with the same columns and row semantics as clean_data.

    The caller must supply canonical Bronze columns. Most normalization uses
    Spark SQL expressions; the transaction classifier and line-key formatter
    use small Python UDFs to preserve exact compatibility with the pandas
    reference semantics.
    """
    try:
        from pyspark.sql import functions as F
        from pyspark.sql.types import StringType
    except ImportError as exc:  # pragma: no cover - exercised without optional extra
        raise RuntimeError(
            "PySpark is optional. Install it with python -m pip install -e .[spark]."
        ) from exc

    required = {
        "invoice", "stock_code", "description", "quantity", "invoice_date",
        "price", "customer_id", "country", "_source_file", "_source_sheet",
        "_batch_id", "_ingested_at", "_row_num",
    }
    missing = sorted(required.difference(bronze.columns))
    if missing:
        raise ValueError(f"Spark Bronze input is missing required columns: {missing}")

    df = bronze
    for column in ("invoice", "stock_code", "country"):
        value = F.trim(F.col(column).cast("string"))
        df = df.withColumn(
            column,
            F.when(value == "", F.lit(None).cast("string")).otherwise(value),
        )

    description = F.trim(F.regexp_replace(F.col("description").cast("string"), r"\s+", " "))
    df = df.withColumn(
        "description",
        F.when(description == "", F.lit(None).cast("string")).otherwise(description),
    )
    customer_id = F.trim(F.col("customer_id").cast("string"))
    df = df.withColumn(
        "customer_id",
        F.when(
            (customer_id == "") | (F.lower(customer_id) == "nan"),
            F.lit(None).cast("string"),
        ).otherwise(customer_id),
    )
    df = (
        df.withColumn("quantity", F.col("quantity").cast("long"))
        .withColumn("price", F.col("price").cast("double"))
        .withColumn("invoice_date", F.col("invoice_date").cast("timestamp"))
    )

    classify_udf = F.udf(classify_transaction, StringType())
    df = df.withColumn(
        "transaction_type", classify_udf(F.col("invoice"), F.col("quantity"))
    )
    special_codes = [code.upper() for code in special_stock_codes]
    df = df.withColumn(
        "is_special_stock_code",
        F.coalesce(F.upper(F.col("stock_code")).isin(special_codes), F.lit(False)),
    )

    def line_key(invoice, stock_code, quantity, price, invoice_date):
        row = pd.Series(
            {
                "invoice": invoice,
                "stock_code": stock_code,
                "quantity": quantity,
                "price": price,
                "invoice_date": invoice_date,
            }
        )
        return compute_line_key(row)

    line_key_udf = F.udf(line_key, StringType())
    df = df.withColumn(
        "line_key",
        line_key_udf(
            F.col("invoice"),
            F.col("stock_code"),
            F.col("quantity"),
            F.col("price"),
            F.col("invoice_date"),
        ),
    )
    return df.select(*SILVER_COLUMNS)
