"""Uygulamanın veri sınıfları."""

from dataclasses import dataclass
from datetime import date


@dataclass
class Book:
    isbn: str
    title: str
    author: str
    total: int
    on_shelf: int


@dataclass
class Member:
    id: int
    name: str
    interests: list[str]


@dataclass
class Loan:
    member_id: int
    isbn: str
    borrowed_on: date
    due_on: date
    returned_on: date | None = None
    extensions: int = 0
