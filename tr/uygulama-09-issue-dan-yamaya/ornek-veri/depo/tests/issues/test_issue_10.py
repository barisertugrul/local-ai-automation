from library.reservations import ReservationQueue


def test_first_to_reserve_gets_the_book_first():
    queue = ReservationQueue()
    for member_id in (10, 20, 30):
        queue.add("1", member_id)
    order = [queue.next_member("1") for _ in range(4)]
    assert order == [10, 20, 30, None]
