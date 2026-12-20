"""Kitap arama."""

from library.models import Book


def normalize(text: str) -> str:
    """Metni büyük/küçük harften bağımsız karşılaştırır hale
    getirir."""
    return text.strip().lower()


def search_books(
    books: list[Book], query: str
) -> list[Book]:
    """Adında ya da yazarında sorgu geçen kitapları verir."""
    term = normalize(query)
    if not term:
        return []
    return [
        book
        for book in books
        if term in normalize(book.title)
        or term in normalize(book.author)
    ]
