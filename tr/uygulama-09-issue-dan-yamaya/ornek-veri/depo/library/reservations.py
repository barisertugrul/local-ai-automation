"""Rafta olmayan kitaplar için rezervasyon sırası."""


class ReservationQueue:
    def __init__(self) -> None:
        self._queues: dict[str, list[int]] = {}

    def add(self, isbn: str, member_id: int) -> int:
        """Üyeyi sıraya ekler, sıradaki yerini verir (1'den
        başlar)."""
        queue = self._queues.setdefault(isbn, [])
        if member_id not in queue:
            queue.append(member_id)
        return queue.index(member_id) + 1

    def next_member(self, isbn: str) -> int | None:
        """Kitabı alacak üyeyi sıradan çıkarıp verir.

        Sıra boşsa None verir.
        """
        queue = self._queues.get(isbn)
        if not queue:
            return None
        return queue.pop()
