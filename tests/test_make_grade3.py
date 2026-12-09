import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import make_grade3  # noqa: E402

# 공개용데이터 화면의 칸 이름 (2026-12-09 확인) — 한 줄 머리글
HEAD1 = ["시도교육청", "교육지원청", "지역", "정보공시 학교코드", "학교명", "학교급코드", "설립구분", "제외여부", "제외사유",
         "1학년 학급수", "1학년 학생수", "1학년 학급당 학생수", "2학년 학급수", "2학년 학생수", "2학년 학급당 학생수",
         "3학년 학급수", "3학년 학생수", "3학년 학급당 학생수", "4학년 학급수", "4학년 학생수", "4학년 학급당 학생수",
         "5학년 학급수", "5학년 학생수", "5학년 학급당 학생수", "6학년 학급수", "6학년 학생수", "6학년 학급당 학생수",
         "특수학급 학급수", "특수학급 학생수", "학생수(계)"]


def row1(code, n3, excl="N"):   # 1~6학년 = 80, 81, n3, 331, 300, 290 (특수학급 4명은 전교생 합에 안 넣음)
    return ["대구", "동부", "대구 수성구", code, "학교", "02", "공립", excl, "", "4", "80", "20", "4", "81", "20.3",
            "10", n3, "29.1", "11", "331", "30", "10", "300", "30", "10", "290", "29", "1", "4", "999"]


def tot(n3):
    return 80 + 81 + n3 + 331 + 300 + 290


class MapRowsTest(unittest.TestCase):
    def test_one_line_header(self):
        rows = [["학년별·학급별 학생수"], HEAD1, row1("S030000659", "291"), row1("S1", "0"), row1("S2", "12.0")]
        self.assertEqual(make_grade3.map_rows(rows),
                         [("S030000659", 291, tot(291)), ("S1", 0, tot(0)), ("S2", 12, tot(12))])

    def test_two_line_merged_header(self):   # 묶음 칸(3학년)이 첫 칸에만 있고 나머지는 빈 칸
        h1 = ["시도교육청", "정보공시 \n 학교코드", "학교명", "제외여부"]
        h2 = list(h1)
        row = ["서울", "S9", "학교", "N"]
        for g in range(1, 7):
            h1 += [f"{g}학년", None, None]
            h2 += ["학급수", "학생수", "학급당 학생수"]
            row += ["4", str(100 + g), "25"]
        self.assertEqual(make_grade3.map_rows([h1, h2, row]), [("S9", 103, sum(100 + g for g in range(1, 7)))])

    def test_skips_excluded_blank_code_and_blank_count(self):
        rows = [HEAD1, row1("S1", "50", excl="Y"), row1("", "50"), row1("S2", ""), row1(" S3 ", "7")]
        self.assertEqual(make_grade3.map_rows(rows), [("S3", 7, tot(7))])

    def test_missing_column_says_which(self):
        with self.assertRaises(ValueError) as cm:
            make_grade3.map_rows([[c for c in HEAD1 if c != "3학년 학생수"], row1("S1", "1")])
        self.assertIn("3학년 학생수", str(cm.exception))


class ConvertTest(unittest.TestCase):
    def test_csv_in_and_merge_keeps_other_years(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "a.csv", Path(d) / "grade3.csv"
            src.write_text("\n".join(",".join(r) for r in [HEAD1, row1("S1", "120"), row1("S2", "30")]) + "\n",
                           encoding="cp949")
            dst.write_text("# 옛 주석\nyear,code,n3,total\n2022,S1,99,650\n2023,S1,1,9\n", encoding="utf-8")
            self.assertEqual(make_grade3.convert(2023, str(src), str(dst)), 2)
            lines = dst.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith("#"))
            self.assertEqual(lines[1], "year,code,n3,total")
            self.assertEqual(sorted(lines[2:]), ["2022,S1,99,650", f"2023,S1,120,{tot(120)}", f"2023,S2,30,{tot(30)}"])


if __name__ == "__main__":
    unittest.main()
