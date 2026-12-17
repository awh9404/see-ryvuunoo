import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gongsi  # noqa: E402


def apt(name, bjd, n, kind="아파트"):
    return {"name": name, "bjd": bjd, "da": n, "ho": n, "kind": kind}


class MatchTest(unittest.TestCase):
    def test_band_edges(self):
        self.assertEqual([gongsi.band(x) for x in (40, 40.1, 59.9, 60, 84.9, 85, 85.1, 135, 135.1)], [0, 1, 1, 1, 2, 2, 3, 3, 4])

    def test_match(self):
        info = {"a": apt("래미안1단지아파트", "1111010100", 100), "b": apt("래미안2단지아파트", "1111010100", 101),
                "c": apt("큰마을", "1111010200", 300), "d": apt("임대빠짐", "1111010300", 500),
                "e": apt("서진", "1233010100", 200), "f": apt("빌라", "1111010100", 100, "연립주택")}
        houses = [("1111010100", "래미안(1단지)", [0, 100, 0, 0, 0]), ("1111010100", "래미안2단지", [0, 0, 101, 0, 0]),
                  ("1111010200", "큰마을1차", [100, 0, 0, 0, 0]), ("1111010200", "큰마을2차", [0, 200, 0, 0, 0]),
                  ("1111010300", "임대빠짐", [0, 0, 350, 0, 0]), ("2920010100", "서진아파트", [0, 0, 0, 200, 0])]
        self.assertEqual(gongsi.match({}, info, houses), {
            "a": [0, 100, 0, 0, 0], "b": [0, 0, 101, 0, 0],   # 차수 숫자까지 본다
            "c": [100, 200, 0, 0, 0],                          # 나뉜 단지는 더한다
            "e": [0, 0, 0, 200, 0]})                           # 개편된 광산구. 세대수가 크게 다른 d는 버린다


if __name__ == "__main__":
    unittest.main()
