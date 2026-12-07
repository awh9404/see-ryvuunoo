import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import molit  # noqa: E402


class RegionPathTest(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(molit.region_path("경기도 수원시 장안구"), ["경기도", "수원시", "장안구"])
        self.assertEqual(molit.region_path("부산광역시 해운대구"), ["부산광역시", "해운대구"])

    def test_jeonnam_gwangju_split(self):
        self.assertEqual(molit.region_path("전남광주통합특별시 광산구"), ["광주광역시", "광산구"])
        self.assertEqual(molit.region_path("전남광주통합특별시 순천시"), ["전라남도", "순천시"])

    def test_sejong_jeju(self):
        self.assertEqual(molit.region_path("세종특별자치시 세종시"), ["세종특별자치시"])
        self.assertEqual(molit.region_path("제주특별자치도 서귀포시"), ["제주특별자치도", "제주·서귀포"])

    def test_codes_file(self):
        codes = molit.load_codes()
        self.assertGreater(len(codes), 200)
        self.assertEqual(codes.get("26350"), "부산광역시 해운대구")


class OutputTest(unittest.TestCase):
    def test_sums_up_to_parents(self):
        codes = {"41111": "경기도 수원시 장안구", "41113": "경기도 수원시 권선구"}
        st = molit.empty_state()
        st["counts"]["trade"] = {"41111": {"202609": 10, "202610": 5}, "41113": {"202610": 7}}
        with mock.patch.object(molit, "load_codes", return_value=codes):
            out = molit.output(st, today=date(2026, 12, 3))
        t = out["series"]["trade"]
        m = (2026 - 1986) * 12 + 8   # 2026.09
        self.assertEqual(t["경기도/수원시/장안구"], [m, [10, 5]])
        self.assertEqual(t["경기도/수원시/권선구"], [m + 1, [7]])
        self.assertEqual(t["경기도/수원시"], [m, [10, 12]])
        self.assertEqual(t["경기도"], [m, [10, 12]])
        self.assertEqual(out["provisional_from"], "2026-11")

    def test_ym_add(self):
        self.assertEqual(molit._ym_add("202601", -1), "202512")
        self.assertEqual(molit._ym_add("202612", 1), "202701")


def _rent_xml(rows):
    items = "".join(
        "<item>" + "".join(f"<{k}>{v}</{k}>" for k, v in r.items()) + "</item>" for r in rows)
    return (f"<response><header><resultCode>000</resultCode></header><body><items>{items}</items>"
            f"<totalCount>{len(rows)}</totalCount></body></response>").encode("utf-8")


class RentRuleTest(unittest.TestCase):
    def test_dedup_and_small_deposit(self):
        a = {"aptSeq": "26350-1", "floor": "5", "dealDay": "3"}
        rows = [
            {**a, "deposit": "30,000", "monthlyRent": "0"},       # 전세
            {**a, "deposit": "30,000", "monthlyRent": "0"},       # 같은 단지·층·날 전세 → 중복
            {**a, "deposit": "5,000", "monthlyRent": "80"},       # 같은 단지·층·날이지만 월세 → 따로 셈
            {**a, "floor": "6", "deposit": "30,000", "monthlyRent": "0"},   # 다른 층 전세
            {**a, "floor": "7", "deposit": "300", "monthlyRent": "50"},     # 보증금 300만 원 월세 → 뺌
            {**a, "floor": "8", "deposit": "500", "monthlyRent": "50"},     # 보증금 500만 원 월세 → 셈
        ]
        with mock.patch.object(molit, "_open", return_value=_rent_xml(rows)):
            self.assertEqual(molit.fetch_month("rent", "k", "26350", "202611"), {"jeonse": 2, "wolse": 2})


class PagingTest(unittest.TestCase):
    def test_empty_middle_page_raises(self):
        # 1,500건이라는데 2쪽이 빈 채로 오면, 1쪽만 센 값을 돌려주지 않고 실패(그 칸은 다음에 다시)
        def page(n, total):
            items = "<item><cdealType></cdealType></item>" * n
            return (f"<response><header><resultCode>000</resultCode></header><body><items>{items}</items>"
                    f"<totalCount>{total}</totalCount></body></response>").encode("utf-8")
        with mock.patch.object(molit, "_open", side_effect=[page(1000, 1500), page(0, 1500)]):
            with self.assertRaises(ValueError):
                molit.fetch_month("trade", "k", "11110", "202611")
        with mock.patch.object(molit, "_open", side_effect=[page(1000, 1500), page(500, 1500)]):
            self.assertEqual(molit.fetch_month("trade", "k", "11110", "202611"), {"trade": 1500})
        with mock.patch.object(molit, "_open", side_effect=[page(0, 0)]):   # 거래 없는 달은 0
            self.assertEqual(molit.fetch_month("trade", "k", "11110", "202611"), {"trade": 0})


class UpdateTest(unittest.TestCase):
    def test_recent_once_then_backfill(self):
        codes = {"11110": "서울특별시 종로구", "11140": "서울특별시 중구"}
        calls = []

        def fake(svc, key, code, ym):
            calls.append((svc, code, ym))
            return {"trade": 1} if svc == "trade" else {"jeonse": 1, "wolse": 0}

        cfg = {"datagokr_trade_key": "x"}   # 매매 키만
        with mock.patch.object(molit, "load_codes", return_value=codes), \
             mock.patch.object(molit, "fetch_month", side_effect=fake):
            st = molit.update(cfg, None, max_calls=10, today=date(2026, 12, 3), log=lambda *_: None)
            first, first_oldest = list(calls), st["oldest"]["trade"]["11110"]
            calls.clear()
            st = molit.update(cfg, st, max_calls=4, today=date(2026, 12, 3), log=lambda *_: None)
        self.assertEqual(len(first), 10)                       # 최근 3개월 6칸 + 과거 4칸
        self.assertIn(("trade", "11110", "202612"), first)
        self.assertEqual(first_oldest, "202608")               # 과거 2달(9월, 8월)
        # 24시간 안에 다시 돌면 최근 3개월은 건너뛰고 과거만 이어서
        self.assertTrue(all(ym < "202609" for _, _, ym in calls))
        self.assertEqual(sorted({ym for _, _, ym in calls}), ["202606", "202607"])
        self.assertEqual(st["oldest"]["trade"]["11110"], "202606")

    def test_failed_cells_only_retried(self):
        """최근 3개월 중 한 칸만 실패하면 다음 실행에서 그 칸만 다시 받고, 과거에서 빠진 칸도 그 칸만 다시."""
        codes = {"11110": "서울특별시 종로구", "11140": "서울특별시 중구"}
        calls, fail = [], {("11140", "202611"), ("11110", "202608")}

        def fake(svc, key, code, ym):
            calls.append((code, ym))
            if (code, ym) in fail:
                raise OSError("잠깐 오류")
            return {"trade": 1}

        cfg = {"datagokr_trade_key": "x"}
        with mock.patch.object(molit, "load_codes", return_value=codes), \
             mock.patch.object(molit, "fetch_month", side_effect=fake):
            st = molit.update(cfg, None, max_calls=12, today=date(2026, 12, 3), log=lambda *_: None)
            self.assertEqual(st["oldest"]["trade"]["11110"], "202609")   # 8월이 빠져 9월에서 멈춤
            calls.clear()
            fail.clear()
            st = molit.update(cfg, st, max_calls=3, today=date(2026, 12, 3), log=lambda *_: None)
        # 실패했던 최근 칸 하나 + 과거 빠진 칸 하나 + 이어서 새 칸 하나. 이미 받은 7월(종로구)은 다시 안 받음
        self.assertEqual(sorted(calls), [("11110", "202606"), ("11110", "202608"), ("11140", "202611")])
        self.assertEqual(st["oldest"]["trade"]["11110"], "202606")
        self.assertNotIn("recent_at", st)

    def test_outage_stops_instead_of_spinning(self):
        codes = {f"11{i:03d}": "서울특별시 종로구" for i in range(100)}
        calls = []

        def fake(svc, key, code, ym):
            calls.append(1)
            raise OSError("timed out")

        with mock.patch.object(molit, "load_codes", return_value=codes),              mock.patch.object(molit, "fetch_month", side_effect=fake):
            st = molit.update({"datagokr_trade_key": "x"}, None, max_calls=1000, workers=1,
                              today=date(2026, 12, 3), log=lambda *_: None)
        self.assertEqual(len(calls), molit.FAIL_STREAK)
        self.assertTrue(any("연달아 실패" in e for e in st["errors"]))

    def test_daily_limit_429_stops_at_once(self):
        import io
        import urllib.error
        calls = []

        def fake_urlopen(url, timeout=None):
            calls.append(1)
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, io.BytesIO(
                b'{"OpenAPI_ServiceResponse":{"cmmMsgHeader":{"errMsg":"LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR"}}}'))

        with mock.patch.object(molit.urllib.request, "urlopen", side_effect=fake_urlopen),              mock.patch.object(molit.time, "sleep") as slept:
            with self.assertRaises(molit.LimitReached):
                molit._open("http://x")
        self.assertEqual(len(calls), 1)
        slept.assert_not_called()

    def test_empty_response_is_not_limit(self):
        # 빈 응답 하나로 그 시간 받기를 통째로 멈추지 않는다 (그 칸만 다음에 다시)
        with mock.patch.object(molit, "_open", return_value=b""):
            with self.assertRaises(ValueError):
                molit.fetch_month("trade", "k", "11110", "202611")


if __name__ == "__main__":
    unittest.main()
