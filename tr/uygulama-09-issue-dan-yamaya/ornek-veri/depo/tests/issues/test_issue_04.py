import pytest

from library.models import Book
from library.stock import StockError, return_to_shelf


def make_book(on_shelf):
    return Book("1", "Deniz Feneri", "Ada Yelken", 2, on_shelf)


def test_shelf_count_cannot_exceed_total():
    book = make_book(on_shelf=2)
    with pytest.raises(StockError):
        return_to_shelf(book)
    assert book.on_shelf == 2


def test_missing_copy_goes_back_to_shelf():
    book = make_book(on_shelf=1)
    return_to_shelf(book)
    assert book.on_shelf == 2
