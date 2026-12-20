"""Ödünç verme, uzatma ve iade işlemleri."""

from datetime import date

from library.dates import due_date
from library.fines import calculate_fine, days_late
from library.models import Book, Loan
from library.stock import return_to_shelf, take_from_shelf

BOOK_LIMIT = 3
EXTENSION_LIMIT = 1
EXTENSION_DAYS = 7


class LoanError(Exception):
    """Ödünç işlemi kurallara uymadığında yükseltilir."""


class LoanLedger:
    def __init__(self) -> None:
        self.loans: list[Loan] = []

    def active_loans(self, member_id: int) -> list[Loan]:
        """Üyenin henüz iade etmediği kayıtları verir."""
        return [
            loan
            for loan in self.loans
            if loan.member_id == member_id
            and loan.returned_on is None
        ]

    def lend(self, member_id: int, book: Book, today: date) -> Loan:
        """Kitabı üyeye verir.

        Üyede en çok BOOK_LIMIT kadar kitap olabilir.
        """
        active = self.active_loans(member_id)
        if len(active) > BOOK_LIMIT:
            raise LoanError("Üye kitap sınırına ulaştı")
        take_from_shelf(book)
        loan = Loan(member_id, book.isbn, today, due_date(today))
        self.loans.append(loan)
        return loan

    def extend(self, loan: Loan) -> date:
        """Teslim süresini uzatır.

        Bir kayıt en çok EXTENSION_LIMIT kez uzatılır.
        """
        if loan.returned_on is not None:
            raise LoanError("İade edilmiş kayıt uzatılamaz")
        if loan.extensions >= EXTENSION_LIMIT:
            raise LoanError("Uzatma hakkı doldu")
        loan.due_on = due_date(loan.due_on, EXTENSION_DAYS)
        return loan.due_on

    def return_book(
        self, loan: Loan, book: Book, today: date
    ) -> int:
        """Kitabı geri alır, cezayı kuruş olarak verir."""
        if loan.returned_on is not None:
            raise LoanError("Kitap zaten iade edilmiş")
        return_to_shelf(book)
        loan.returned_on = today
        return calculate_fine(days_late(loan.due_on, today))
