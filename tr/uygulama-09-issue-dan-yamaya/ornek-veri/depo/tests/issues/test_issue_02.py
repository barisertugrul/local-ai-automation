from datetime import date

from library.dates import due_date, shift_to_weekday


def test_saturday_shifts_to_monday():
    saturday = date(2026, 3, 14)
    assert shift_to_weekday(saturday) == date(2026, 3, 16)


def test_sunday_shifts_to_monday():
    sunday = date(2026, 3, 15)
    assert shift_to_weekday(sunday) == date(2026, 3, 16)


def test_book_borrowed_on_saturday():
    assert due_date(date(2026, 2, 28)) == date(2026, 3, 16)
