"""Doğru çalışan davranışları korur.

Her yamadan sonra geçmeye devam etmelidir.
"""

from datetime import date

import pytest

from library.dates import due_date
from library.fines import calculate_fine, days_late
from library.loans import LoanError, LoanLedger
from library.members import add_interest, create_member
from library.models import Book
from library.reports import monthly_loan_count, most_borrowed
from library.reservations import ReservationQueue
from library.search import search_books
from library.stock import (
    StockError,
    return_to_shelf,
    take_from_shelf,
)

MONDAY = date(2026, 3, 2)


def make_book(isbn="1", title="Deniz Feneri", total=2):
    return Book(isbn, title, "Ada Yelken", total, total)


def test_weekday_due_date_does_not_shift():
    assert due_date(MONDAY) == date(2026, 3, 16)


def test_sunday_shifts_to_monday():
    assert due_date(date(2026, 3, 1)) == date(2026, 3, 16)


def test_early_return_is_not_late():
    due, back = date(2026, 3, 16), date(2026, 3, 10)
    assert days_late(due, back) == 0


def test_no_fine_without_delay():
    assert calculate_fine(0) == 0


def test_take_and_return_to_shelf():
    book = make_book()
    take_from_shelf(book)
    assert book.on_shelf == 1
    return_to_shelf(book)
    assert book.on_shelf == 2


def test_cannot_take_from_empty_shelf():
    book = make_book(total=1)
    take_from_shelf(book)
    with pytest.raises(StockError):
        take_from_shelf(book)


def test_lend_and_return_early():
    ledger = LoanLedger()
    book = make_book()
    loan = ledger.lend(7, book, MONDAY)
    assert book.on_shelf == 1
    assert ledger.active_loans(7) == [loan]
    fine = ledger.return_book(loan, book, date(2026, 3, 9))
    assert fine == 0
    assert book.on_shelf == 2
    assert ledger.active_loans(7) == []


def test_member_can_borrow_three_books():
    ledger = LoanLedger()
    for isbn in "123":
        ledger.lend(7, make_book(isbn), MONDAY)
    assert len(ledger.active_loans(7)) == 3


def test_loan_cannot_be_returned_twice():
    ledger = LoanLedger()
    book = make_book()
    loan = ledger.lend(7, book, MONDAY)
    ledger.return_book(loan, book, MONDAY)
    with pytest.raises(LoanError):
        ledger.return_book(loan, book, MONDAY)


def test_first_extension_adds_seven_days():
    ledger = LoanLedger()
    loan = ledger.lend(7, make_book(), MONDAY)
    assert ledger.extend(loan) == date(2026, 3, 23)


def test_search_matches_title_and_author():
    book = make_book()
    assert search_books([book], "deniz") == [book]
    assert search_books([book], "YELKEN") == [book]
    assert search_books([book], "orman") == []
    assert search_books([book], "  ") == []


def test_create_member():
    member = create_member(1, " Elif ", ["tarih"])
    add_interest(member, "bilim")
    add_interest(member, "tarih")
    add_interest(member, " ")
    assert member.name == "Elif"
    assert member.interests == ["tarih", "bilim"]


def test_reservation_positions():
    queue = ReservationQueue()
    assert queue.add("1", 10) == 1
    assert queue.add("1", 20) == 2
    assert queue.add("1", 10) == 1
    assert queue.next_member("2") is None


def test_reports_within_one_year():
    ledger = LoanLedger()
    ledger.lend(1, make_book("1"), date(2026, 3, 2))
    ledger.lend(2, make_book("1"), date(2026, 3, 3))
    ledger.lend(3, make_book("2"), date(2026, 4, 1))
    assert monthly_loan_count(ledger.loans, 2026, 3) == 2
    assert most_borrowed(ledger.loans, 1) == [("1", 2)]
