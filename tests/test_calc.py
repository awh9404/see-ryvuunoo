import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import calc  # noqa: E402
import dataset  # noqa: E402
from sources import SourceError  # noqa: E402


class CalcTest(unittest.TestCase):
    def test_shift_month(self):
        self.assertEqual(calc.shift_month("2024-01", -1), "2023-12")
        self.assertEqual(calc.shift_month("2024-12", 1), "2025-01")
        self.assertEqual(calc.shift_month("2024-03", -12), "2023-03")

    def test_yoy_and_mom(self):
        s = [(f"2023-{m:02d}-01", 100.0) for m in range(1, 13)] + [("2024-01-01", 110.0)]
        self.assertEqual(calc.yoy(s), [("2024-01-01", 10.0)])
        self.assertEqual(calc.mom(s)[-1], ("2024-01-01", 10.0))
        self.assertEqual(len(calc.mom(s)), 12)

    def test_yoy_skips_missing_base(self):
        s = [("2023-01-01", 100.0), ("2024-02-01", 120.0)]
        self.assertEqual(calc.yoy(s), [])

    def test_ratio_and_diff_align_by_month(self):
        a = [("2024-01-01", 30.0), ("2024-02-01", 40.0)]
        b = [("2024-02-01", 100.0), ("2024-03-01", 100.0)]
        self.assertEqual(calc.ratio_pct(a, b), [("2024-02-01", 40.0)])
        self.assertEqual(calc.diff(a, b), [("2024-02-01", -60.0)])

    def test_monthly_average_step_change_days_only(self):
        # 1일 3.0, 16일부터 2.5로 인하 → 4월(30일): (15*3 + 15*2.5)/30 = 2.75
        daily = [("2024-04-01", 3.0), ("2024-04-16", 2.5), ("2024-05-31", 2.5)]
        out = dict(calc.monthly_average_step(daily))
        self.assertAlmostEqual(out["2024-04-01"], 2.75)
        self.assertAlmostEqual(out["2024-05-01"], 2.5)


class CollectTest(unittest.TestCase):
    def test_no_keys_means_all_sample(self):
        c = dataset.collect({}, None, today=date(2026, 11, 28))
        out = dataset.build(c, today=date(2026, 11, 28))
        self.assertEqual(out["mode"], "sample")
        self.assertFalse(out["errors"])

    def test_failure_keeps_previous_live_value(self):
        prev = {"version": dataset.CACHE_VERSION, "raw": {"us_fed_upper": [("2026-09-01", 4.0)]}, "sample_ids": []}
        # 주택금융공사·정책브리핑도 막아 둔다: 검사가 실제 서버를 기다리다 멈추지 않게
        with mock.patch("dataset._fetch_one", side_effect=SourceError("HTTP 400: bad key")), \
                mock.patch("hf.fetch_khai", side_effect=SourceError("접속 안 함")), \
                mock.patch("policy.fetch_news", side_effect=SourceError("접속 안 함")), \
                mock.patch("kofia.fetch_bank_bond", side_effect=SourceError("접속 안 함")), \
                mock.patch("kfb.fetch_cofix", side_effect=SourceError("접속 안 함")), \
                mock.patch("bis.fetch_gap", side_effect=SourceError("접속 안 함")):
            c = dataset.collect({"fred_api_key": "x"}, prev, today=date(2026, 11, 28))
        self.assertEqual(c["raw"]["us_fed_upper"], [("2026-09-01", 4.0)])
        self.assertNotIn("us_fed_upper", c["sample_ids"])
        self.assertIn("us_ust10", c["sample_ids"])  # 이전 값이 없으면 샘플
        self.assertTrue(any(e["id"] == "us_fed_upper" for e in c["errors"]))

    def test_old_version_keeps_kosis_only(self):
        # 버전이 바뀌면 이전 지표 값은 버리지만, KOSIS 자료는 이어 쓴다 (처음부터 다시 받지 않게)
        prev = {"version": dataset.CACHE_VERSION - 1, "raw": {"us_fed_upper": [("2026-09-01", 4.0)]},
                "sample_ids": [], "kosis": {"unsold": {"서울특별시": [0, [1]]}}}
        # 주택금융공사·정책브리핑도 막아 둔다: 검사가 실제 서버를 기다리다 멈추지 않게
        with mock.patch("dataset._fetch_one", side_effect=SourceError("HTTP 400: bad key")), \
                mock.patch("hf.fetch_khai", side_effect=SourceError("접속 안 함")), \
                mock.patch("policy.fetch_news", side_effect=SourceError("접속 안 함")), \
                mock.patch("kofia.fetch_bank_bond", side_effect=SourceError("접속 안 함")), \
                mock.patch("kfb.fetch_cofix", side_effect=SourceError("접속 안 함")), \
                mock.patch("bis.fetch_gap", side_effect=SourceError("접속 안 함")):
            c = dataset.collect({"fred_api_key": "x"}, prev, today=date(2026, 11, 28))
        self.assertIn("us_fed_upper", c["sample_ids"])   # 옛 버전 값은 쓰지 않음
        self.assertEqual(c["kosis"], prev["kosis"])

    def test_money_series_and_start_dates(self):
        out = dataset.build(dataset.collect({}, None, today=date(2026, 11, 28)), today=date(2026, 11, 28))
        s = out["series"]
        for sid in ("m1_yoy", "m1_mom", "m2_yoy_new", "m2_yoy_old", "m1m2_new", "m1m2_long"):
            self.assertTrue(s[sid]["points"], sid)
        self.assertNotIn("m1_yoy_old", s)  # M1은 신·구 구분 없음
        self.assertLess(s["m1m2_new"]["points"][0][0], "2005")  # 통화량은 전체 기간 유지
        # 장기 M1/구 M2: 과거 통계(~2004.09) + 현재 통계(2004.10~)를 한 줄로
        long_ = dict(s["m1m2_long"]["points"])
        self.assertEqual(s["m1m2_long"]["points"][0][0], "1986-01-01")
        # 2004.10~2007.03은 참고 그래프 값으로 채우고, 현재 통계는 2007.04부터
        self.assertEqual(s["m1m2_long"]["patched"], ["2004-10-01", "2007-03-01"])
        self.assertEqual(s["m1m2_long"]["break_at"], "2007-04-01")
        self.assertAlmostEqual(dict(s["m1m2_long"]["points"])["2005-03-01"], 34.19)
        # 신 M2도 1986.01부터: 과거 통계(~2003.09) + 신 M2(2003.10~)
        self.assertEqual(s["m1m2_long_new"]["points"][0][0], "1986-01-01")
        self.assertEqual(s["m1m2_long_new"]["break_at"], "2003-10-01")
        self.assertEqual(len({d for d, _ in s["m1m2_long_new"]["points"]}), len(s["m1m2_long_new"]["points"]))
        self.assertIn("2004-09-01", long_)
        self.assertIn("2004-10-01", long_)
        self.assertEqual(len(long_), len(s["m1m2_long"]["points"]))  # 겹치는 달 중복 없음
        self.assertEqual(s["kr_house_seoul_apt"]["points"][0][0], "1986-01-01")
        self.assertEqual(s["kr_usdkrw_m_long"]["points"][0][0], "1990-03-01")  # 종가 통계 시작
        self.assertEqual(s["kr_fx_reserves_long"]["points"][0][0], "1986-01-01")
        self.assertGreaterEqual(s["kr_usdkrw"]["points"][0][0], "2020-01-01")  # 나머지는 2020~
        self.assertGreaterEqual(s["svy_demand_total"]["points"][0][0], "2020-01-01")
        self.assertLess(s["kr_mortgage_spread"]["points"][0][0], "2002")  # 가산금리는 2001년부터
        self.assertGreaterEqual(s["kr_base_rate"]["points"][0][0], "2020-01-01")  # 기준금리 카드는 2020~

    def test_survey_forecast_flag(self):
        c = dataset.collect({}, None, today=date(2026, 11, 28))
        out = dataset.build(c, today=date(2026, 11, 28))
        self.assertEqual(out["series"]["svy_demand_total"]["forecast_from"], "2026-10-01")


if __name__ == "__main__":
    unittest.main()
