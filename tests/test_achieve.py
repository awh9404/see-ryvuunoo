import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import achieve  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import make_achieve  # noqa: E402


def arow(sido, sgg, name, avg="75.0", a3=""):
    return {"year": "2025", "주소1": sido, "주소2": sgg, "주소3": a3, "학교명": name, "평균": avg,
            "국어": "1", "영어": "1", "수학": "1"}


class MakeAchieveTest(unittest.TestCase):
    SGG = {"41465": "경기도 용인시 수지구", "48125": "경상남도 창원시 마산합포구", "28260": "인천광역시 서해구",
           "11650": "서울특별시 서초구", "44150": "충청남도 공주시"}
    SCH = {"1-03": {"code": "1", "name": "수지중학교", "knd": "중", "sgg": "41465"},
           "2-03": {"code": "2", "name": "구산중학교", "knd": "중", "sgg": "48125"},
           "3-03": {"code": "3", "name": "검암중학교", "knd": "중", "sgg": "28260"},
           "4-03": {"code": "4", "name": "반포중학교", "knd": "중", "sgg": "11650"},
           "5-03": {"code": "5", "name": "반포중학교", "knd": "중", "sgg": "44150"}}

    def test_match(self):
        rows = [arow("전북", "남원시", "수지중학교", "90"),   # 이름은 같지만 시도가 다름 → 안 맞춤
                arow("경기", "용인시", "수지중학교", "70"),
                arow("경남", "김해시", "구산중학교", "72.8"),   # 같은 시도에 같은 이름 2줄 → 시군구가 꼭 맞아야
                arow("경남", "창원시", "구산중학교", "69.1"),
                arow("인천", "서구", "검암중학교"),             # 옛 지명(서구 → 서해구)
                arow("서울", "서초구", "반포중학교", "82.0"), arow("충남", "공주시", "반포중학교", "72.5"),
                arow("서울", "강남구", "빈칸중학교", "")]
        got, miss = make_achieve.match(rows, self.SCH, self.SGG)
        self.assertEqual({c: r["평균"] for c, r in got.items()},
                         {"1": "70", "2": "69.1", "3": "75.0", "4": "82.0", "5": "72.5"})
        self.assertEqual(miss, ["전북 남원시 수지중학교", "경남 김해시 구산중학교"])


class AchieveTest(unittest.TestCase):
    def test_kem(self):
        for s in ("수학Ⅰ", "문학", "공통국어1", "영어Ⅱ", "확률과 통계", "언어와 매체", "미적분", "기하"):
            self.assertTrue(achieve.is_kem(s), s)
        for s in ("통합사회", "한국사", "과학", "체육"):
            self.assertFalse(achieve.is_kem(s), s)

    def test_a_ratio_weighted(self):
        rows = [{"subject": "국어", "students": 100, "a_pct": 40.0}, {"subject": "수학", "students": 300, "a_pct": 20.0},
                {"subject": "체육", "students": 400, "a_pct": 90.0}]
        self.assertAlmostEqual(achieve.a_ratio(rows), 25.0)
        self.assertIsNone(achieve.a_ratio([{"subject": "국어", "students": 0, "a_pct": 0}]))

    def test_percentiles(self):
        self.assertEqual(achieve.percentiles({"a": 10.0, "b": 20.0, "c": 20.0, "d": 30.0}),
                         {"a": 0, "b": 50, "c": 50, "d": 100})
        self.assertEqual(achieve.percentiles({"a": 5.0}), {"a": 100})
        self.assertEqual(achieve.percentiles({}), {})

    def test_apply_scores_per_level(self):
        raw = {"S1-03": 10.0, "S2-03": 30.0, "S3-03": None, "S4-04": 5.0, "S5-04": 1.0, "S6-04": 9.0}
        state = {}
        out = achieve.apply(state, raw, "2026-2")
        self.assertIs(out, state)
        a = state["achieve"]
        self.assertEqual(a["term"], "2026-2")
        self.assertEqual(a["raw"], raw)
        self.assertEqual(a["score"], {"S1-03": 0, "S2-03": 100, "S4-04": 50, "S5-04": 0, "S6-04": 100})
        self.assertNotIn("S3-03", a["score"])


if __name__ == "__main__":
    unittest.main()
