import pytest

from library.fines import calculate_fine


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        (1, 250), (2, 500), (3, 750), (4, 1000),
        (20, 5000), (21, 5000), (100, 5000),
    ],
)
def test_fine_grows_daily_and_stops_at_cap(days, expected):
    assert calculate_fine(days) == expected
