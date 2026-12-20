"""Teslim tarihi hesapları."""

from datetime import date, timedelta

LOAN_DAYS = 14
SATURDAY = 5


def shift_to_weekday(day: date) -> date:
    """Hafta sonuna gelen tarihi izleyen pazartesiye taşır."""
    if day.weekday() >= SATURDAY:
        return day + timedelta(days=1)
    return day


def due_date(start: date, days: int = LOAN_DAYS) -> date:
    """Tarihe gün ekler, sonucu iş gününe kaydırır."""
    return shift_to_weekday(start + timedelta(days=days))
