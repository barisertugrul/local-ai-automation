"""Raftaki kitap sayısını yönetir."""

from library.models import Book


class StockError(Exception):
    """Stok işlemi yapılamadığında yükseltilir."""


def take_from_shelf(book: Book) -> None:
    """Raftaki sayıyı bir azaltır."""
    if book.on_shelf <= 0:
        raise StockError(f"Rafta kalmadı: {book.title}")
    book.on_shelf -= 1


def return_to_shelf(book: Book) -> None:
    """Raftaki sayıyı bir artırır."""
    book.on_shelf += 1
