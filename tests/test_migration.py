"""인구이동(통계청 시·군·구끼리 오간 사람 수) 받기 — 인터넷 없이 가짜 응답으로 검사."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import kosis  # noqa: E402
from sources import SourceError  # noqa: E402


def row(o, on, d, dn, v, prd="2025"):
    return {"C1": o, "C1_NM": on, "C2": d, "C2_NM": dn, "DT": str(v), "PRD_DE": prd}


HEAD = [row("00", "전국", "00", "전국", 1),
        row("11", "서울특별시", "00", "전국", 1), row("11110", "종로구", "00", "전국", 5),
        row("11680", "강남구", "00", "전국", 5),
        row("41", "경기도", "00", "전국", 1), row("41280", "고양시", "00", "전국", 5),
        row("41710", "양주군", "00", "전국", 0),   # 없어진 옛 군: 전출 0 → 빼기
        row("12", "전남광주통합특별시", "00", "전국", 1), row("12210", "동  구", "00", "전국", 5),
        row("12110", "목포시", "00", "전국", 5)]


def fake(params, *_):
    if params["objL2"] == "00":
        return HEAD
    o = params["objL1"].split("+")
    rows = [row("11110", "종로구", "41280", "고양시", 30), row("11110", "종로구", "11110", "종로구", 99),   # 같은 곳 안: 빼기
            row("11110", "종로구", "11", "서울특별시", 7), row("11680", "강남구", "41280", "고양시", 0),
            row("41280", "고양시", "11110", "종로구", 20), row("41280", "고양시", "11680", "강남구", 4),
            row("12210", "동  구", "12110", "목포시", 3), row("12110", "목포시", "41280", "고양시", 2)]
    return [r for r in rows if r["C1"] in o]


class TestMigration(unittest.TestCase):
    def get(self, prev=None):
        with mock.patch.object(kosis, "_get", side_effect=fake) as g:
            return kosis.fetch_migration("k", prev), g

    def test_flows_by_name(self):
        m, _ = self.get()
        self.assertEqual(m["year"], 2025)
        f = {(m["names"][a], m["names"][b]): n for a, b, n in m["flows"]}
        self.assertEqual(f[("서울특별시/종로구", "경기도/고양시")], 30)
        self.assertEqual(f[("경기도/고양시", "서울특별시/강남구")], 4)
        self.assertNotIn(("서울특별시/종로구", "서울특별시/종로구"), f)   # 같은 곳 안의 이동은 뺌
        self.assertFalse(any(n == 0 for n in f.values()))
        self.assertFalse(any("/" not in k[1] for k in f))                # 시·도 합계 줄은 뺌

    def test_gwangju_jeonnam_split(self):
        m, _ = self.get()
        f = {(m["names"][a], m["names"][b]): n for a, b, n in m["flows"]}
        self.assertEqual(f[("광주광역시/동구", "전라남도/목포시")], 3)   # 이름 공백도 지움
        self.assertEqual(f[("전라남도/목포시", "경기도/고양시")], 2)

    def test_old_county_not_asked(self):
        _, g = self.get()
        asked = "+".join(c.args[0]["objL1"] for c in g.call_args_list[1:])
        self.assertNotIn("41710", asked)
        self.assertTrue(all(len(c.args[0]["objL1"]) < 2000 for c in g.call_args_list))

    def test_same_year_keeps_prev(self):
        prev = {"year": 2025, "names": ["a/b", "c/d"], "flows": [[0, 1, 5]]}
        m, g = self.get(prev)
        self.assertIs(m, prev)
        self.assertEqual(g.call_count, 1)   # 최신 연도 확인 한 번만

    def test_new_year_refetches(self):
        m, g = self.get({"year": 2024, "names": ["a/b"], "flows": [[0, 0, 1]]})
        self.assertEqual(m["year"], 2025)
        self.assertGreater(g.call_count, 1)

    def test_too_slow_gives_up(self):
        # 깃허브에서 통계청이 느리면 중간까지만 받은 표를 쓰지 않고 실패 → 이전 값 유지
        with mock.patch.object(kosis, "_get", side_effect=fake) as g:
            with self.assertRaises(SourceError):
                kosis.fetch_migration("k", None, budget=-1)
        self.assertEqual(g.call_count, 1)

    def test_empty_raises(self):
        with mock.patch.object(kosis, "_get", return_value=[]):
            with self.assertRaises(SourceError):
                kosis.fetch_migration("k")


if __name__ == "__main__":
    unittest.main()
