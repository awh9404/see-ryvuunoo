import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import school  # noqa: E402

INDEX = ({("11680", "대치동"): "1168010600"}, {"1168010600": "대치동"})


def aca(kind, status, realm, rdnda, rdnma="서울특별시 강남구 개포로82길 7"):
    return {"ACA_INSTI_SC_NM": kind, "REG_STTUS_NM": status, "REALM_SC_NM": realm,
            "FA_RDNMA": rdnma, "FA_RDNDA": rdnda}


class DongTest(unittest.TestCase):
    def test_dong_code_rounds_ri(self):
        self.assertEqual(school.dong_code("4136025021"), "4136025000")   # 리 → 읍·면
        self.assertEqual(school.dong_code("2726010100"), "2726010100")

    def test_academy_dong(self):
        f = school.dong_of_academy
        self.assertEqual(f("서울특별시 강남구 개포로82길 7", ", 5층 (대치동, 대아빌딩)"), "대치동")
        self.assertEqual(f("서울특별시 강남구 도산대로 1", "5층(신사동)"), "신사동")
        self.assertEqual(f("경기도 남양주시 화도읍 경춘로 1", "2층"), "화도읍")
        self.assertIsNone(f("서울특별시 강남구 테헤란로 1", "3층"))

    def test_academy_counts_filters(self):
        r = "입시.검정 및 보습"
        rows = [aca("학원", "개원", r, "(대치동)"), aca("교습소", "개원", r, "(대치동)"),
                aca("학원", "휴원", r, "(대치동)"), aca("학원", "개원", "예능(대)", "(대치동)"),
                aca("학원", "개원", r, "3층"), aca("학원", "개원", r, "(대치2동)")]
        self.assertEqual(school.academy_counts(rows, INDEX), {"11680": {"1168010600": 2, "?": 1}})

    def test_old_sido_name_and_si_gu(self):
        r = "입시.검정 및 보습"
        idx = ({("51110", "중앙동"): "5111010100", ("41111", "정자동"): "4111110100"}, {})
        rows = [aca("학원", "개원", r, "(중앙동)", "강원도 춘천시 중앙로 1"),
                aca("학원", "개원", r, "(정자동)", "경기도 수원시 장안구 정자로 1"),
                aca("학원", "개원", r, "(중앙동)", "없는도 어딘가시 로 1")]   # 시군구 못 찾음 → 건너뜀
        out = school.academy_counts(rows, idx)
        self.assertEqual(out, {"51110": {"5111010100": 1}, "41111": {"4111110100": 1}})

    def test_building_name_does_not_block(self):
        r = "입시.검정 및 보습"
        idx = ({("41360", "화도읍"): "4136025000", ("11680", "대치동"): "1168010600"}, {})
        rows = [aca("학원", "개원", r, "(상가)", "경기도 남양주시 화도읍 경춘로 1"),
                aca("학원", "개원", r, "(101동, 대치동)")]
        out = school.academy_counts(rows, idx)
        self.assertEqual(out["11680"], {"1168010600": 1})
        self.assertEqual(sum(out["41360"].values()), 1)
        self.assertEqual(list(out["41360"]), ["4136025000"])

    def test_sgg_name_only_fallback(self):
        r = "입시.검정 및 보습"
        idx = ({("27720", "군위읍"): "2772025000"}, {})
        rows = [aca("학원", "개원", r, "(군위읍)", "경상북도 군위군 군위읍 중앙로 1"),
                aca("학원", "개원", r, "(중앙동)", "없는도 중구 중앙로 1")]   # 중구는 여럿 → 건너뜀
        self.assertEqual(school.academy_counts(rows, idx), {"27720": {"2772025000": 1}})


if __name__ == "__main__":
    unittest.main()
