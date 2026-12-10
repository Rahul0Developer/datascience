from __future__ import annotations

import pandas as pd
import pytest

from retailflow.cleaning import classify_transaction


@pytest.mark.parametrize(
    ("invoice", "quantity", "expected"),
    [
        (pd.NA, 2, "sale"),
        (pd.NA, -2, "adjustment"),
        (pd.NA, pd.NA, "unknown"),
        ("C1001", -1, "cancellation"),
        ("A1001", 1, "adjustment"),
        ("1001", 0, "unknown"),
    ],
)
def test_classify_transaction_handles_nullable_invoice_and_quantity(
    invoice, quantity, expected
):
    assert classify_transaction(invoice, quantity) == expected
