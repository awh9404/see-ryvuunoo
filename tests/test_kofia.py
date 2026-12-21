"""금융투자협회 은행채 5년 금리: 응답 읽기, 예전·새 평균 잇기, 스프레드 (인터넷 없이)."""
import os
import unittest
from unittest import mock
from datetime import date

import calc
import dataset
import kfb
import kofia

ROW = ("<BISBndSrtPrcTrmDTO><standardDt>{d}</standardDt><val1>9.9</val1><val2 /><val6>{v}</val6>"
       "<val7 /></BISBndSrtPrcTrmDTO>")


class KofiaTest(unittest.TestCase):
    def test_parse_reads_average_column(self):
        xml = ("<root><BISBndSrtPrcTrmListDTO><dbio_total_count_>2</dbio_total_count_>"
               + ROW.format(d="20261218", v="3.890") + ROW.format(d="20261217", v="3.844")
               + "<BISBndSrtPrcTrmDTO><standardDt>20261216</standardDt><val6 /></BISBndSrtPrcTrmDTO>"
               + "</BISBndSrtPrcTrmListDTO></root>")
        self.assertEqual(kofia.parse(xml), {"2026-12-18": 3.89, "2026-12-17": 3.844})

    def test_join_switches_to_new_average_on_2023_01_09(self):
        old = {"2023-01-06": 4.411, "2023-01-31": 4.527}   # 예전 평균은 1월 9일 뒤 값이 이상하게 남아 있다
        new = {"2023-01-09": 4.257, "2023-01-10": 4.246}
        self.assertEqual(kofia.join(old, new),
                         [("2023-01-06", 4.411), ("2023-01-09", 4.257), ("2023-01-10", 4.246)])

    def test_cofix_parse_keeps_new_loan_column_by_target_month(self):
        html = ("<tr><th>공시일</th></tr><tr> <td>2026/12/15</td> <td>2026/11</td> <td>3.74</td> <td>3.38</td>"
                " <td>3.02</td> </tr><tr><td>2026/11/16</td><td>2026/10</td><td>3.62</td><td>3.30</td><td>2.95</td></tr>")
        self.assertEqual(kfb.parse(html), {"2026-11-01": 3.74, "2026-10-01": 3.62})

    def test_build_adds_cofix(self):
        c = dataset.collect({}, None, today=date(2026, 12, 21))
        c["cofix"] = [["2026-10-01", 3.62], ["2026-11-01", 3.74]]
        s = dataset.build(c, today=date(2026, 12, 21))["series"]
        self.assertEqual(s["kr_cofix"]["points"], [["2026-10-01", 3.62], ["2026-11-01", 3.74]])

    def test_monthly_mean(self):
        self.assertEqual(calc.monthly_mean([("2026-11-02", 4.0), ("2026-11-03", 4.2), ("2026-12-01", 3.9)]),
                         [("2026-11-01", 4.1), ("2026-12-01", 3.9)])

    def test_build_adds_bond_and_spread(self):
        c = dataset.collect({}, None, today=date(2026, 12, 21))
        c["bank_bond"] = [["2026-09-01", 4.0], ["2026-09-02", 4.2], ["2026-10-01", 4.5]]
        s = dataset.build(c, today=date(2026, 12, 21))["series"]
        self.assertEqual(s["kr_bank_bond5"]["points"][-1], ["2026-10-01", 4.5])
        fixed = dict(s["kr_mortgage_fixed"]["points"])
        spread = dict(s["kr_fixed_spread"]["points"])
        self.assertEqual(set(spread), {"2026-09-01", "2026-10-01"} & set(fixed))
        self.assertAlmostEqual(spread["2026-09-01"], fixed["2026-09-01"] - 4.1, places=4)

    def test_fetch_on_github_reads_only_my_pc_file(self):
        pts = [("2026-12-21", 3.878)]
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}), \
                mock.patch.object(kofia, "fetch_bank_bond", side_effect=AssertionError("직접 접속하면 안 됨")), \
                mock.patch.object(kofia, "fetch_mirror", return_value=pts):
            self.assertEqual(kofia.fetch(date(2026, 12, 22)), pts)

    def test_fetch_on_my_pc_falls_back_to_file(self):
        pts = [("2026-12-21", 3.878)]
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(kofia, "fetch_bank_bond", side_effect=kofia.SourceError("막힘")), \
                mock.patch.object(kofia, "fetch_mirror", return_value=pts):
            self.assertEqual(kofia.fetch(date(2026, 12, 22)), pts)

    def test_build_without_bond_has_no_bond_series(self):
        c = dataset.collect({}, None, today=date(2026, 12, 21))
        s = dataset.build(c, today=date(2026, 12, 21))["series"]
        self.assertNotIn("kr_bank_bond5", s)
        self.assertIn("kr_mortgage_fixed", s)


if __name__ == "__main__":
    unittest.main()
