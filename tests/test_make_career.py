import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import make_career  # noqa: E402

COMMON1 = ["시도교육청", "정보공시 \n 학교코드", "학교명", "제외여부"]
COMMON2 = ["시도교육청", "정보공시 \n 학교코드", "학교명", "제외여부"]
H1_MID = COMMON1 + ["졸업자"] * 3 + ["(특수목적고)과학고 진학자"] * 4 + ["(특수목적고)외고ㆍ국제고 진학자"] * 4 + \
    ["(자율고)자율형사립고 진학자"] * 4
H2_MID = COMMON2 + ["남", "여", "합계"] + ["남", "여", "합계", "비율"] * 3
H1_HIGH = COMMON1 + ["졸업자"] * 3 + ["진학자 계"] * 4
H2_HIGH = COMMON2 + ["남", "여", "합계"] + ["남", "여", "합계", "비율"]


def mid(code, grad, sci, fl, au, excl="N"):
    return ["서울", code, "학교", excl, "1", "2", str(grad), "0", "0", str(sci), "0.0", "0", "0", str(fl), "0.0",
            "0", "0", str(au), "0.0"]


class MapRowsTest(unittest.TestCase):
    def test_middle(self):
        r = make_career.map_rows(H1_MID, H2_MID, [mid("S1", 293, 0, 8, 19)], "03")
        self.assertEqual(r, [{"code": "S1", "grad": 293, "sci": 0, "flang": 8, "auto": 19}])

    def test_high_only_grad(self):
        row = ["서울", "S2", "고", "N", "22", "121", "143", "15", "85", "100", "69.9"]
        r = make_career.map_rows(H1_HIGH, H2_HIGH, [row], "04")
        self.assertEqual(r, [{"code": "S2", "grad": 143, "sci": None, "flang": None, "auto": None}])

    def test_excluded_skipped_blank_is_zero_and_zero_grad_kept(self):
        blank = ["서울", "S3", "학교", "N", None, None, None, None, None, None]
        rows = [mid("S1", 10, 0, 0, 0, excl="Y"), blank]
        r = make_career.map_rows(H1_MID, H2_MID, rows, "03")
        self.assertEqual(r, [{"code": "S3", "grad": 0, "sci": 0, "flang": 0, "auto": 0}])

    def test_missing_header_is_clear_error(self):
        h1 = [("기타 진학자" if "자율형사립고" in h else h) for h in H1_MID]
        with self.assertRaises(ValueError) as cm:
            make_career.map_rows(h1, H2_MID, [], "03")
        self.assertIn("자율형사립고", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
