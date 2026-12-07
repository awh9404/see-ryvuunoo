import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import dataset  # noqa: E402
import sources  # noqa: E402
from unittest import mock  # noqa: E402


class BuildHasUsMoneyTest(unittest.TestCase):
    def test_sample_build(self):
        # 키가 없을 때(샘플 자료)도 미국 M1·M2 증가율이 만들어져야 한다
        cache = dataset.collect({}, None)
        out = dataset.build(cache)
        for sid in ("us_m1_yoy", "us_m1_mom", "us_m2_yoy", "us_m2_mom", "us_cpi_yoy", "us_core_cpi_yoy",
                    "us_pce_yoy", "us_core_pce_yoy", "oil_wti", "oil_brent", "us_unrate", "us_icsa"):
            self.assertIn(sid, out["series"])
            self.assertTrue(out["series"][sid]["points"])



class YahooMonthlyTest(unittest.TestCase):
    def test_monthly_average_in_exchange_time(self):
        # 뉴욕 시간(UTC-5) 기준 날짜로 묶어 달마다 평균. 빈 값(None)은 건너뛴다.
        # 1759208400 = 2025-09-30 05:00 UTC → 뉴욕 2025-09-30 00:00
        # 1759294800 = 2025-10-01 05:00 UTC → 뉴욕 2025-10-01 00:00
        fake = {"chart": {"result": [{
            "meta": {"gmtoffset": -18000},
            "timestamp": [1759122000, 1759208400, 1759294800, 1759381200],
            "indicators": {"quote": [{"close": [60.0, 62.0, None, 70.0]}]},
        }]}}
        with mock.patch.object(sources, "_get_json", return_value=fake):
            out = sources.fetch_yahoo_monthly("CL=F", dataset.date(2025, 9, 1), dataset.date(2025, 10, 31))
        self.assertEqual(out, [("2025-09-01", 61.0), ("2025-10-01", 70.0)])

    def test_error_message(self):
        fake = {"chart": {"result": None, "error": {"code": "Not Found", "description": "No data found"}}}
        with mock.patch.object(sources, "_get_json", return_value=fake):
            with self.assertRaises(sources.SourceError):
                sources.fetch_yahoo_monthly("XX=F", dataset.date(2025, 9, 1), dataset.date(2025, 10, 31))


if __name__ == "__main__":
    unittest.main()
