import pytest

from library.models import Book
from library.search import search_books

BOOKS = [
    Book("1", "IŞIK BAHÇESİ", "Ada Yelken", 1, 1),
    Book("2", "İpek Yolu Notları", "Irmak Çınar", 1, 1),
]


@pytest.mark.parametrize(
    ("query", "isbn"),
    [
        ("ışık", "1"),
        ("Işık", "1"),
        ("bahçesi", "1"),
        ("ipek", "2"),
        ("İPEK", "2"),
        ("ırmak", "2"),
    ],
)
def test_search_with_turkish_letters(query, isbn):
    found = search_books(BOOKS, query)
    assert [book.isbn for book in found] == [isbn]
