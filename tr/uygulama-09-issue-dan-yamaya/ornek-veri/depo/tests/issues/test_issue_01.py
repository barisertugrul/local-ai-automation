from datetime import date

import pytest

from library.fines import days_late

DUE = date(2026, 3, 16)


@pytest.mark.parametrize(
    ("returned", "expected"),
    [
        (date(2026, 3, 16), 0),
        (date(2026, 3, 17), 1),
        (date(2026, 3, 26), 10),
    ],
)
def test_delay_starts_after_due_date(returned, expected):
    assert days_late(DUE, returned) == expected
