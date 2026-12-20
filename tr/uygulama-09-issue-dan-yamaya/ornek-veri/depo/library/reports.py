"""Ödünç kayıtlarından raporlar."""

from collections import Counter

from library.models import Loan


def monthly_loan_count(
    loans: list[Loan], year: int, month: int
) -> int:
    """Verilen yıl ve aydaki ödünç sayısını verir."""
    return sum(
        1 for loan in loans if loan.borrowed_on.month == month
    )


def most_borrowed(
    loans: list[Loan], count: int = 5
) -> list[tuple[str, int]]:
    """En çok ödünç alınanları (isbn, sayı) olarak verir."""
    isbns = Counter(loan.isbn for loan in loans)
    return isbns.most_common(count)
