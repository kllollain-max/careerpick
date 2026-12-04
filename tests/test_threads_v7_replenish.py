import unittest
from scripts.threads_v7_replenish import board_scope, normalize, sha


class RunnerPacketTests(unittest.TestCase):
    def test_board_exact_scope(self):
        raw = """<table><tr><td>12</td><td><span>[채용정보]</span> 새로운 채용</td><td>123</td></tr>
        <tr><td>11</td><td>원래 공고</td><td>999</td></tr></table>""".encode()
        self.assertIn("11 원래 공고", board_scope(raw, [["12", "새로운 채용"], ["11", "원래 공고"]]))

    def test_changed_board_fails_closed(self):
        raw = b"<table><tr><td>13</td><td>new</td></tr><tr><td>11</td><td>old</td></tr></table>"
        with self.assertRaisesRegex(ValueError, "CORRECTION_BOARD"):
            board_scope(raw, [["11", "old"]])

    def test_missing_board_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "CORRECTION_BOARD"):
            board_scope(b"<html>error</html>", [["11", "old"]])

    def test_digest_and_whitespace(self):
        self.assertEqual(sha(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        self.assertEqual(normalize("a \n b"), "a b")


if __name__ == "__main__":
    unittest.main()
