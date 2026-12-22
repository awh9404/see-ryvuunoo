import re
import unittest
from pathlib import Path

import recent


def data(cpi="2026-11-01", extra=None):
    s = {
        "kr_cpi_yoy": {"points": [["2026-10-01", 2.0], [cpi, 2.1]], "freq": "M"},
        "kr_usdkrw": {"points": [["2026-12-14", 1400]], "freq": "D"},
        "us_icsa": {"points": [["2026-12-05", 220000]], "freq": "W"},
        "kr_gdp_yoy": {"points": [["2026-07-01", 1.5]], "freq": "Q"},
    }
    s.update(extra or {})
    # 1986-01 = 0 → 2026-10 = 489
    re_ = {"unsold": {"data": {"전국": [488, [100.0, 120.0, None]]}},
           "population": {"month": "2026-11", "data": {}}}
    return {"series": s, "realestate": re_}


class PeriodsTest(unittest.TestCase):
    def test_latest_periods(self):
        p = recent.latest_periods(data(), {"base": "1986-01", "series": {"sale": {"data": {"전국": [0, [1.0] * 490]}}}})
        self.assertEqual(p["cpi"], "2026-11")
        self.assertEqual(p["gdp"], "2026-07")
        self.assertEqual(p["unsold"], "2026-10")          # 값이 없는 마지막 칸은 건너뜀
        self.assertEqual(p["population"], "2026-11")
        self.assertEqual(p["kb_month"], "2026-10")

    def test_daily_and_weekly_left_out(self):
        names = {g[0] for g in recent.GROUPS.values()}
        for k in recent.GROUPS.values():
            self.assertNotIn("kr_usdkrw", k[2])
            self.assertNotIn("us_icsa", k[2])
        self.assertFalse(any(n.startswith("원/달러") or "실업수당" in n or "거래량" in n or "기준금리" in n
                             for n in names))

    def test_sample_series_ignored(self):
        p = recent.latest_periods(data(extra={"kr_cpi_yoy": {"points": [["2030-01-01", 1]], "sample": True}}))
        self.assertNotIn("cpi", p)

    def test_kb_error_ignored(self):
        self.assertNotIn("kb_month", recent.latest_periods(data(), {"error": "x"}))


class NothingLeftOutTest(unittest.TestCase):
    """사용자 요청(2026-12-22): 사이트가 받는 자료는 모두 공표주기를 표에 적고 기록에 넣는다. 빠뜨리면 여기서 걸린다."""

    ROOT = Path(__file__).resolve().parent.parent

    def test_every_data_is_listed(self):
        src = (self.ROOT / "dataset.py").read_text(encoding="utf-8")
        keys = set(re.findall(r'realestate\["(\w+)"\]', src)) | set(re.findall(r'\bput\("(\w+)"', src))
        self.assertGreater(len(keys), 20)
        self.assertEqual(recent.missing({"series": dict.fromkeys(keys)}), [])

    def test_every_group_is_in_schedule_table(self):
        page = (self.ROOT / "static" / "index.html").read_text(encoding="utf-8")
        rows = set(re.findall(r'<tr data-k="(\w+)"', page))
        self.assertEqual(set(recent.GROUPS) - rows, set())

    def test_missing_is_found(self):
        self.assertEqual(recent.missing({"series": {"kr_cpi_yoy": 1, "new_one": 1}, "realestate": {"khai": 1}}), ["new_one"])

    def test_household_loan_first_record(self):
        r = recent.update({"version": 2, "items": {}}, {"hh_loan": "2026-10", "cofix": "2026-11"}, "2026-12-23 07:30")["items"]
        self.assertNotIn("first", r["hh_loan"])
        self.assertIn("12.17", r["hh_loan"]["about"])
        self.assertTrue(r["cofix"]["first"])
        r = recent.update({"version": 2, "items": r}, {"hh_loan": "2026-11"}, "2027-01-20 07:30")["items"]
        self.assertEqual(r["hh_loan"]["seen_at"], "2027-01-20 07:30")
        self.assertNotIn("about", r["hh_loan"])


class UpdateTest(unittest.TestCase):
    def test_first_run_marks_now(self):
        r = recent.update(None, {"cpi": "2026-11"}, "2026-12-14 07:00")
        self.assertEqual(r["items"]["cpi"]["seen_at"], "2026-12-14 07:00")
        self.assertEqual(r["items"]["cpi"]["name"], "소비자물가")
        self.assertTrue(r["items"]["cpi"]["first"])   # 처음 기록은 발표일이 아님

    def test_same_period_keeps_time(self):
        r1 = recent.update(None, {"cpi": "2026-11"}, "2026-12-14 07:00")
        r2 = recent.update(r1, {"cpi": "2026-11"}, "2026-12-15 07:00")
        self.assertEqual(r2["items"]["cpi"]["seen_at"], "2026-12-14 07:00")

    def test_new_period_updates_time(self):
        r1 = recent.update(None, {"cpi": "2026-11"}, "2026-12-14 07:00")
        r2 = recent.update(r1, {"cpi": "2026-12"}, "2027-01-02 07:00")
        self.assertEqual(r2["items"]["cpi"], {"name": "소비자물가", "freq": "M", "period": "2026-12",
                                              "seen_at": "2027-01-02 07:00"})

    def test_missing_or_older_keeps_previous(self):
        r1 = recent.update(None, {"cpi": "2026-11"}, "2026-12-14 07:00")
        self.assertEqual(recent.update(r1, {}, "2026-12-15 07:00")["items"]["cpi"]["period"], "2026-11")
        r3 = recent.update(r1, {"cpi": "2026-10"}, "2026-12-15 07:00")["items"]["cpi"]
        self.assertEqual((r3["period"], r3["seen_at"]), ("2026-11", "2026-12-14 07:00"))

    def test_old_records_mark_bulk_start_as_first(self):
        # 기록을 처음 시작할 때 한꺼번에 들어간 것만 'first' (기록 표에서 빠짐), 그 뒤 자동으로 들어온 것은 그대로
        bulk = {k: {"period": "2026-11", "seen_at": "2026-12-14 19:36"} for k in ("cpi", "gdp", "conv", "khai", "unsold")}
        old = {"version": 1, "items": {**bulk, "money": {"period": "2026-10", "seen_at": "2026-12-15 17:58"}}}
        r = recent.update(old, {"cpi": "2026-11", "money": "2026-10"}, "2026-12-21 07:00")
        self.assertEqual(r["version"], recent.VERSION)
        self.assertTrue(all(r["items"][k].get("first") for k in bulk))
        self.assertNotIn("first", r["items"]["money"])
        r2 = recent.update(r, {"cpi": "2026-12"}, "2027-01-02 07:00")   # 새 자료가 오면 표에 나옴
        self.assertNotIn("first", r2["items"]["cpi"])

    def test_unknown_version_starts_over(self):
        r = recent.update({"version": 0, "items": {"cpi": {"period": "2099-01"}}}, {"cpi": "2026-11"}, "t")
        self.assertEqual(r["items"]["cpi"]["period"], "2026-11")


if __name__ == "__main__":
    unittest.main()
