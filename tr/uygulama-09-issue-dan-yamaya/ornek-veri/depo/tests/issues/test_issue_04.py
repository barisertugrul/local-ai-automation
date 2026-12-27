import pytest

from library.models import Book
from library.stock import StockError, return_to_shelf

# Sınır kitaba göre değişir: her kitabın toplam sayısı ayrıdır.
TOTALS = [1, 2, 3]


def make_book(total, on_shelf):
    return Book("1", "Deniz Feneri", "Ada Yelken", total, on_shelf)


@pytest.mark.parametrize("total", TOTALS)
def test_shelf_count_cannot_exceed_total(total):
    book = make_book(total, on_shelf=total)
    with pytest.raises(StockError):
        return_to_shelf(book)
    assert book.on_shelf == total


@pytest.mark.parametrize("total", TOTALS)
def test_missing_copy_goes_back_to_shelf(total):
    book = make_book(total, on_shelf=total - 1)
    return_to_shelf(book)
    assert book.on_shelf == total
