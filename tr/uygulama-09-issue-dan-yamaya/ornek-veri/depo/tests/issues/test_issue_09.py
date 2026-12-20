from library.members import add_interest, create_member


def test_interests_are_not_shared_between_members():
    elif_ = create_member(1, "Elif")
    mert = create_member(2, "Mert")
    add_interest(elif_, "tarih")
    assert elif_.interests == ["tarih"]
    assert mert.interests == []


def test_later_member_starts_with_empty_list():
    add_interest(create_member(3, "Deniz"), "bilim")
    assert create_member(4, "Ece").interests == []
