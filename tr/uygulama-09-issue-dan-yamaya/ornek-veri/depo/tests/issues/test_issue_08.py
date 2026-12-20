from datetime import date

from library.models import Loan
from library.reports import monthly_loan_count


def make_loan(borrowed_on):
    return Loan(1, "1", borrowed_on, borrowed_on)


def test_same_month_of_other_year_is_not_counted():
    loans = [
        make_loan(date(2025, 3, 5)),
        make_loan(date(2025, 3, 9)),
        make_loan(date(2026, 3, 2)),
        make_loan(date(2026, 4, 2)),
    ]
    assert monthly_loan_count(loans, 2026, 3) == 1
    assert monthly_loan_count(loans, 2025, 3) == 2
    assert monthly_loan_count(loans, 2024, 3) == 0
