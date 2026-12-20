from datetime import date

import pytest

from library.loans import LoanError, LoanLedger
from library.models import Book

TODAY = date(2026, 3, 2)


def make_book(isbn):
    return Book(isbn, f"Kitap {isbn}", "Yazar", 1, 1)


def test_fourth_book_is_refused():
    ledger = LoanLedger()
    for isbn in "123":
        ledger.lend(7, make_book(isbn), TODAY)
    fourth = make_book("4")
    with pytest.raises(LoanError):
        ledger.lend(7, fourth, TODAY)
    assert fourth.on_shelf == 1


def test_new_book_after_a_return():
    ledger = LoanLedger()
    books = [make_book(isbn) for isbn in "123"]
    loans = [ledger.lend(7, book, TODAY) for book in books]
    ledger.return_book(loans[0], books[0], TODAY)
    ledger.lend(7, make_book("4"), TODAY)
    assert len(ledger.active_loans(7)) == 3
