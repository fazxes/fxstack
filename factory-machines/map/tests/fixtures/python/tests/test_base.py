import unittest

from pkg.base import atomic_write as aw


def test_writes(tmp_path):
    aw(str(tmp_path / "x"), "y")


class WriteTests(unittest.TestCase):
    def test_writes_again(self):
        aw("x", "y")
