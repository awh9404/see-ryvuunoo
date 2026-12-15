import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stock  # noqa: E402

TODAY = date(2026, 12, 15)


def rec(use, area, kind="아파트"):
    return {"use": use, "kind": kind, "area": area}


class OutputTest(unittest.TestCase):
    def test_counts(self):
        info = {"a": rec("20160301", [10, 20, 0, 0]), "b": rec("20150301", [0, 0, 5, 5]), "c": rec("19950301", [0, 0, 0, 0], "주상복합"),
                "d": rec("20200101", [9, 9, 9, 9], "연립주택"), "e": rec("", [1, 0, 0, 0])}
        listed = {**{c: "2726010100" for c in info}, "f": "2726010100", "g": "1111010100"}
        listed["h"] = "2726010100"   # 면적은 아직, 사용승인일은 입주물량 자료에 있음
        apts = {"codes": listed, "info": {**info, "h": {"use": "20010101", "kind": "아파트"}}}
        out = stock.output(apts, TODAY, plan={"27260": 2})
        self.assertEqual(out, {"대구광역시/수성구": {"n": 4, "age": 10 + 11 + 31 + 25, "ages": [1, 1, 1, 1], "plan": 2,
                                                "area": [10, 20, 5, 5], "noarea": 1, "wait": 1, "left": 1},
                               "서울특별시/종로구": {"n": 0, "age": 0, "ages": [0] * 4, "plan": 0, "area": [0] * 4, "noarea": 0, "wait": 0, "left": 1}})

    def test_nothing_received(self):
        self.assertEqual(stock.output(None, TODAY, plan={}), {})

    def test_presale_skips_rental_and_past(self):
        p = stock.presale(TODAY, {"27110": "대구광역시 중구", "27260": "대구광역시 수성구"})
        self.assertEqual(p, {"27260": 2})   # 만촌파크드림에디움·수성구청솔로. 중구는 2026-10 입주와 임대뿐


if __name__ == "__main__":
    unittest.main()
