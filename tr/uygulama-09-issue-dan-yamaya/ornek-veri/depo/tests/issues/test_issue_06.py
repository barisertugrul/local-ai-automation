from datetime import date

import pytest

from library.loans import LoanError, LoanLedger
from library.models import Book


def test_second_extension_is_refused():
    ledger = LoanLedger()
    book = Book("1", "Deniz Feneri", "Ada Yelken", 1, 1)
    loan = ledger.lend(7, book, date(2026, 3, 2))
    assert ledger.extend(loan) == date(2026, 3, 23)
    with pytest.raises(LoanError):
        ledger.extend(loan)
    assert loan.due_on == date(2026, 3, 23)
