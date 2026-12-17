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
        out = stock.output(apts, TODAY, plan={"27260": 2}, houses={})
        self.assertEqual(out, {"대구광역시/수성구": {"n": 4, "age": 10 + 11 + 31 + 25, "ages": [1, 1, 1, 1], "plan": 2,
                                                "area": [0, 10, 20, 5, 5], "guess": 1, "noarea": 1, "wait": 1, "left": 1},
                               "서울특별시/종로구": {"n": 0, "age": 0, "ages": [0] * 4, "plan": 0, "area": [0] * 5, "guess": 0, "noarea": 0, "wait": 0, "left": 1}})

    def test_public_price_first_then_split_by_similar(self):
        r = lambda sale, area=None: {"use": "20160301", "kind": "아파트", "sale": sale, **({"area": area} if area else {})}
        info = {"a": r("임대"), "b": r("분양"), "c": r("임대", [100, 0, 0, 0]), "d": r("분양", [100, 50, 0, 0])}
        out = stock.output({"codes": {c: "2726010100" for c in info}, "info": info}, TODAY, plan={},
                           houses={"a": [900, 100, 0, 0, 0], "b": [100, 900, 5, 0, 0]})["대구광역시/수성구"]
        # c는 임대 비율(90%), d는 분양 비율(10%)로 나눈다. 면적을 못 받은 a·b도 공시가격이 있으면 기다리지 않는다
        self.assertEqual((out["area"], out["guess"], out["wait"]), ([900 + 100 + 90 + 10, 100 + 900 + 10 + 90, 55, 0, 0], 2, 0))

    def test_nothing_received(self):
        self.assertEqual(stock.output(None, TODAY, plan={}), {})

    def test_presale_skips_rental_and_past(self):
        p = stock.presale(TODAY, {"27110": "대구광역시 중구", "27260": "대구광역시 수성구"})
        self.assertEqual(p, {"27260": 2})   # 만촌파크드림에디움·수성구청솔로. 중구는 2026-10 입주와 임대뿐


if __name__ == "__main__":
    unittest.main()
