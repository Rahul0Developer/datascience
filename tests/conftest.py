from __future__ import annotations

import pandas as pd
import pytest


@pytest.fixture
def bronze_factory():
    def make(rows: list[dict]) -> pd.DataFrame:
        defaults = {
            "Invoice": "10001",
            "StockCode": "P-01",
            "Description": "Sample product",
            "Quantity": 2,
            "InvoiceDate": "2011-01-01 10:00:00",
            "Price": 5.0,
            "Customer ID": "12345",
            "Country": "United Kingdom",
        }
        if not rows:
            return pd.DataFrame(columns=list(defaults))
        return pd.DataFrame([{**defaults, **row} for row in rows])
    return make
