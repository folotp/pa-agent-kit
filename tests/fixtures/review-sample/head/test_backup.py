from backup import copy_all


def test_copy_all(tmp_path):
    assert copy_all([], tmp_path) == "ok"
