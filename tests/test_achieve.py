import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import achieve  # noqa: E402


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
