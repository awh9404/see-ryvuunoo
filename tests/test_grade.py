import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import grade  # noqa: E402
import molit  # noqa: E402

TODAY = date(2026, 12, 15)


def xml(rows):
    items = "".join("<item>" + "".join(f"<{k}>{v}</{k}>" for k, v in r.items()) + "</item>" for r in rows)
    return (f"<response><header><resultCode>000</resultCode></header><body><items>{items}</items>"
            f"<totalCount>{len(rows)}</totalCount></body></response>").encode("utf-8")


def deals(*pps, area=84):
    return [[pp, 10, area, "가단지"] if 80 <= area <= 85 else [pp, 10, area] for pp in pps]


class TopTest(unittest.TestCase):
    def test_middle_of_top_20_percent(self):
        self.assertEqual(grade.top_price(list(range(100, 2100, 100))), 1850)   # 20건 → 비싼 4건(2000~1700)의 가운데
        self.assertEqual(grade.top_price([5000, 3000, 2900, 1000, 900]), 3000)   # 적어도 3건을 본다 (비싼 거래 하나에 끌려가지 않게)


class FetchTest(unittest.TestCase):
    def test_prices_skip_cancelled_and_broken(self):
        ok = {"umdNm": "범어동", "dealAmount": "102,000", "excluUseAr": "84.5", "buildYear": "2016", "dealYear": "2026", "cdealType": " ", "aptNm": "가단지"}
        rows = [ok, {**ok, "cdealType": "O"}, {**ok, "buildYear": ""}, {**ok, "umdNm": ""}, {**ok, "excluUseAr": "59.9"}]
        with mock.patch.object(molit, "_open", return_value=xml(rows)):
            got = grade.fetch_prices("k", "27260", "202611")
        self.assertEqual(got, {"범어동": [[3000, 10, 84, "가단지"], [4233, 10, 59]]})   # 102,000만 원 ÷ 34.0평, 단지 이름은 84㎡만

    def test_eup_myeon_not_split_by_ri(self):
        row = {"umdNm": "다사읍 세천리", "dealAmount": "102,000", "excluUseAr": "84.5", "buildYear": "2016", "dealYear": "2026"}
        with mock.patch.object(molit, "_open", return_value=xml([row])):
            self.assertEqual(list(grade.fetch_prices("k", "27710", "202611")), ["다사읍"])


class DongTest(unittest.TestCase):
    def test_12_then_24_months_then_short(self):
        months = {
            "202611": {"가동": deals(3000, 3000, 3000, 3000, 9000), "나동": deals(2000, 2000, 2000), "다동": deals(1000)},
            "202503": {"가동": deals(*[100] * 9), "나동": deals(2200, 2200, 2200)},   # 12개월 밖, 24개월 안
            "202401": {"다동": deals(*[1000] * 9)},                                  # 24개월 밖
        }
        self.assertEqual(grade.dong_values(months, TODAY),
                         {"가동": [3000, 5, 12], "나동": [2200, 6, 24], "다동": [None, 1, 24]})

    def test_real_price_whatever_the_age(self):
        months = {"202611": {"신축동": [[4200, 0, 84, "가"]] * 5, "구축동": [[3100, 40, 84, "나"]] * 5}}
        v = grade.dong_values(months, TODAY)
        self.assertEqual((v["신축동"][0], v["구축동"][0]), (4200, 3100))

    def test_bigger_than_84_counts(self):   # 둔산동처럼 대장 아파트가 큰 평수인 동네
        months = {"202611": {"가동": deals(*[1800] * 12) + deals(*[3500] * 3, area=134)}}
        self.assertEqual(grade.dong_values(months, TODAY), {"가동": [3500, 15, 12]})

    def test_smaller_sizes_only_when_84_is_short(self):
        months = {"202611": {"가동": deals(*[2000] * 5) + deals(*[9000] * 9, area=59),       # 84㎡가 충분하면 84㎡만
                             "나동": deals(*[2000] * 2) + deals(*[3000] * 9, area=59),       # 부족하면 모든 평수 (끝에 1)
                             "다동": deals(*[2000] * 2) + deals(3000, area=59)}}
        self.assertEqual(grade.dong_values(months, TODAY),
                         {"가동": [2000, 5, 12], "나동": [3000, 11, 12, 1], "다동": [None, 3, 24]})

    def test_same_dong_name_prefers_84(self):   # 제주처럼 두 시가 한 경로로 합쳐지는 곳
        old = {ym: {"가동": deals(3000, area=59)} for ym in grade.window(TODAY)}
        new = {ym: {"가동": deals(2000)} for ym in grade.window(TODAY)[:6]}
        new.update({ym: {} for ym in grade.window(TODAY)[6:]})
        for a, b in ((old, new), (new, old)):
            with mock.patch.object(molit, "load_codes", return_value={"1": "가도 나시", "2": "가도 나시"}):
                r = grade.output({"prices": {"1": a, "2": b}}, TODAY)["regions"]
            self.assertEqual(list(r.values())[0]["가동"], [2000, 6, 12])


class UpdateTest(unittest.TestCase):
    def test_fill_refresh_and_drop(self):
        calls, fail_once = [], [("27260", "202505")]

        def fake(key, code, ym):
            calls.append((code, ym))
            if (code, ym) in fail_once:
                fail_once.clear()
                raise ValueError("일시 오류")
            return {"범어동": deals(3000)}
        with mock.patch.object(grade, "fetch_prices", side_effect=fake):
            st = grade.update("k", None, ["27260"], today=TODAY, log=lambda *_: None)
            self.assertEqual(len(calls), 25)                      # 24칸 + 실패한 칸만 한 번 더
            self.assertEqual(calls[-1], ("27260", "202505"))
            calls.clear()
            del st["prices"]["27260"]["202505"]
            self.assertIn("대구광역시/수성구", grade.output(st, TODAY)["pending"])   # 한 달이 비면 아직 안 보여준다
            st["prices"]["27260"]["202301"] = {}
            st = grade.update("k", st, ["27260"], today=TODAY, log=lambda *_: None)
        self.assertEqual(calls, [("27260", "202505")])            # 빠진 칸만 다시
        self.assertNotIn("202301", st["prices"]["27260"])
        self.assertEqual(grade.output(st, TODAY)["regions"], {"대구광역시/수성구": {"범어동": [3000, 12, 12]}})

    def test_scattered_failures_do_not_stop(self):
        n = [0]

        def flaky(key, code, ym):
            n[0] += 1
            if n[0] % 3:
                raise ValueError("끊김")
            return {}
        with mock.patch.object(grade, "fetch_prices", side_effect=flaky), mock.patch.object(grade, "PASSES", 20), \
             mock.patch.object(molit, "FAIL_STREAK", 5):
            st = grade.update("k", None, ["27260", "27110"], workers=1, today=TODAY, log=lambda *_: None)
        self.assertEqual([len(m) for m in st["prices"].values()], [24, 24])

    def test_limit_keeps_what_was_received(self):
        with mock.patch.object(grade, "fetch_prices", side_effect=[{"범어동": deals(3000)}, molit.LimitReached("한도")]):
            st = grade.update("k", None, ["27260"], workers=1, today=TODAY, log=lambda *_: None)
        self.assertEqual(len(st["prices"]["27260"]), 1)


class RegionTest(unittest.TestCase):
    def test_only_homepage_regions(self):
        codes = {"1": "서울특별시 강남구", "2": "경상남도 양산시", "3": "경기도 수원시 장안구", "4": "경상북도 경주시", "5": "세종특별자치시 세종시",
                 "6": "제주특별자치도 서귀포시", "7": "부산광역시 기장군"}
        keys = ["서울특별시", "서울특별시/강남11개구", "서울특별시/강남11개구/강남구", "경상남도/양산", "경기도/수원시", "경상북도",
                "세종특별자치시", "제주특별자치도/제주·서귀포", "부산광역시"]
        self.assertEqual(grade.wanted_codes(codes, keys), ["1", "2", "3", "5", "6"])   # 시·도만 있는 경주·기장은 뺀다
        self.assertEqual(grade.wanted_codes(codes, []), [])


class MirrorTest(unittest.TestCase):
    def test_smaller_remote_does_not_replace(self):
        big, small = {"prices": {"a": {"1": {}, "2": {}}}}, {"prices": {"a": {"1": {}}}}
        self.assertTrue(grade.newer(big, small))
        self.assertTrue(grade.newer(small, None))
        self.assertFalse(grade.newer(small, big))
        self.assertFalse(grade.newer(None, None))

    def test_bad_remote_is_ignored(self):
        import io
        for body in (b"404: Not Found", b'{"version": 0, "prices": {"a": {}}}', b'{"version": 1, "prices": {"a": {}}}', b'{"version": 2, "prices": {}}'):
            with mock.patch.object(grade.urllib.request, "urlopen", return_value=io.BytesIO(body)):
                self.assertIsNone(grade.mirror())


if __name__ == "__main__":
    unittest.main()
