"""Gecikme cezası hesapları. Tutarlar kuruş cinsindendir."""

from datetime import date

DAILY_FINE = 250
FINE_CAP = 5000


def days_late(due_on: date, returned_on: date) -> int:
    """Son teslim gününden sonra geçen gün sayısını verir."""
    diff = (returned_on - due_on).days
    if diff < 0:
        return 0
    return diff + 1


def calculate_fine(days: int) -> int:
    """Gecikme gününe göre cezayı hesaplar.

    Ceza, tavan tutarı aşmaz.
    """
    if days <= 0:
        return 0
    return max(days * DAILY_FINE, FINE_CAP)
