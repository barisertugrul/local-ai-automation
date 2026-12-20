"""Üye kaydı ve ilgi alanları."""

from library.models import Member


def create_member(
    member_id: int, name: str, interests: list[str] = []
) -> Member:
    """Yeni üye kaydı oluşturur."""
    return Member(member_id, name.strip(), interests)


def add_interest(member: Member, interest: str) -> None:
    """Üyeye ilgi alanı ekler.

    Boş ve yinelenen alanlar atlanır.
    """
    clean = interest.strip()
    if clean and clean not in member.interests:
        member.interests.append(clean)
