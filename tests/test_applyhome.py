import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import applyhome  # noqa: E402
import kapt  # noqa: E402

NAMES = {"41597": "경기도 화성시 동탄구", "41591": "경기도 화성시 만세구", "41570": "경기도 김포시",
         "52113": "전북특별자치도 전주시 완산구", "26350": "부산광역시 해운대구", "26290": "부산광역시 남구"}


def row(name, addr, ym, n, d="2026-01-01", kind="APT"):
    return {"name": name, "addr": addr, "ym": ym, "n": n, "date": d, "kind": kind}


class SlimTest(unittest.TestCase):
    def test_keeps_needed_fields(self):
        r = applyhome.slim({"HOUSE_NM": "가", "HSSPLY_ADRES": "부산광역시 남구 대연동", "MVN_PREARNGE_YM": "202907",
                            "TOT_SUPLY_HSHLDCO": 394, "RCRIT_PBLANC_DE": "2026-12-18", "HOUSE_SECD_NM": "APT"})
        self.assertEqual(r, {"name": "가", "addr": "부산광역시 남구 대연동", "ym": "2029-07", "n": 394,
                             "date": "2026-12-18", "kind": "APT"})

    def test_drops_rows_without_month_or_size(self):
        self.assertIsNone(applyhome.slim({"MVN_PREARNGE_YM": "", "TOT_SUPLY_HSHLDCO": 10}))
        self.assertIsNone(applyhome.slim({"MVN_PREARNGE_YM": "202907", "TOT_SUPLY_HSHLDCO": 0}))


class LocateTest(unittest.TestCase):
    def find(self, addr):
        with mock.patch.object(applyhome, "dong_sgg", return_value={"반송동": {"41597", "26350"}, "향남읍": {"41591"}}):
            return applyhome.locate(addr, NAMES, kapt.now_address)

    def test_plain_address(self):
        self.assertEqual(self.find("부산광역시 해운대구 우동 1"), "26350")

    def test_old_province_name(self):
        self.assertEqual(self.find("전라북도 전주시 완산구 효자동 1"), "52113")

    def test_address_inside_brackets(self):
        self.assertEqual(self.find("김포 풍무역세권 B4블록 (경기도 김포시 사우동 458)"), "41570")

    def test_gu_from_dong_name(self):
        # 구가 빠진 화성 주소: 읍·면·동 이름으로 구를 찾는다 (다른 시의 같은 동 이름은 무시)
        self.assertEqual(self.find("경기도 화성시 반송동 99번지"), "41597")
        self.assertEqual(self.find("경기도 화성특례시 향남읍 하길리 404"), "41591")

    def test_unknown_is_none(self):
        self.assertIsNone(self.find("경기도 화성시 화성비봉 공공택지지구 B-1블록"))


class PickTest(unittest.TestCase):
    def pick(self, rows):
        with mock.patch.object(applyhome, "dong_sgg", return_value={}):
            return applyhome.pick(rows, NAMES, kapt.now_address)

    def test_resale_and_pre_subscription_are_skipped(self):
        rows = [row("가 아파트", "부산광역시 남구 대연동", "2029-04", 1355, "2025-08-22"),
                row("가 아파트 잔여세대 추가입주자모집공고", "부산광역시 남구 대연동", "2029-04", 32),
                row("가 아파트 무순위", "부산광역시 남구 대연동", "2029-04", 19),
                row("다 공가세대 일반공급", "부산광역시 남구 대연동", "2029-01", 22),
                row("라", "부산광역시 남구 대연동", "2030-01", 500, kind="민간사전청약")]
        self.assertEqual(self.pick(rows), [{"sgg": "26290", "ym": "2029-04", "n": 1355, "name": "가 아파트"}])

    def test_split_sale_rounds_and_member_units_count(self):
        # 나눠 파는 1·2회차는 다른 세대 (대전 하늘채 루시에르 657 + 341 = 998), 조합원 취소분은 처음 공고에 없던 세대
        rows = [row("마(1회차)", "부산광역시 남구 대연동", "2029-07", 657),
                row("마(2회차)", "부산광역시 남구 대연동", "2029-07", 341),
                row("바(조합원 취소분)", "부산광역시 남구 대연동", "2029-01", 24)]
        self.assertEqual(sum(p["n"] for p in self.pick(rows)), 1022)

    def test_same_name_keeps_first_notice(self):
        rows = [row("연수 마을", "부산광역시 남구 대연동", "2026-04", 133, "2026-03-03"),
                row("연수 마을", "부산광역시 남구 대연동", "2024-05", 134, "2022-10-18")]
        self.assertEqual([p["ym"] for p in self.pick(rows)], ["2024-05"])

    def test_different_blocks_both_count(self):
        rows = [row("검단 AA21(1단지)", "부산광역시 남구 대연동", "2029-01", 100),
                row("검단 AA21(2단지)", "부산광역시 남구 대연동", "2029-01", 200)]
        self.assertEqual(sum(p["n"] for p in self.pick(rows)), 300)


class OutputSaleTest(unittest.TestCase):
    NAMES = {"26350": "부산광역시 해운대구", "26290": "부산광역시 남구"}

    def out(self, plan, sale_rows):
        s = {"codes": {"A": "2635010100"}, "info": {"A": {"bjd": "2635010100", "use": "20230510", "da": 100, "kind": "아파트", "name": "가"}}}
        with mock.patch.object(kapt, "load_names", return_value=self.NAMES), \
                mock.patch.object(applyhome, "dong_sgg", return_value={}):
            return kapt.output(s, plan, today=date(2026, 12, 19), sale_rows=sale_rows)

    def test_sale_only_after_plan_file_ends(self):
        plan = [{"sgg": "26350", "ym": "2028-06", "n": 300, "name": "예정"}]
        sale = [row("앞", "부산광역시 해운대구 우동", "2028-06", 50),     # 예정 파일 기간 안: 세지 않음 (두 번 안 셈)
                row("뒤", "부산광역시 해운대구 우동", "2028-07", 70),
                row("먼", "부산광역시 해운대구 우동", "2030-02", 90)]
        o = self.out(plan, sale)
        d = o["series"]["부산광역시/해운대구"]
        at = lambda y: y - d["from"]   # noqa: E731
        self.assertEqual((d["plan"][at(2028)], d["sale"][at(2028)]), (300, 70))
        self.assertEqual(d["sale"][at(2030)], 90)
        self.assertEqual(o["sale_after"], "2028-06")
        self.assertEqual(o["series"]["부산광역시"]["sale"][at(2030)], 90)   # 시·도 합계에도

    def test_same_complex_in_plan_file_is_not_counted_twice(self):
        # 입주가 밀려 공고의 입주월(2028-07)이 예정 파일 끝(2028-06)을 넘은 같은 단지
        plan = [{"sgg": "26350", "ym": "2028-06", "n": 842, "name": "양산 자이파크팰리체"},
                {"sgg": "26350", "ym": "2028-05", "n": 310, "name": "호수공원 에일린의 뜰 1단지"}]
        sale = [row("양산자이 파크팰리체", "부산광역시 해운대구 우동", "2028-07", 842),
                row("호수공원 에일린의 뜰 2단지", "부산광역시 해운대구 우동", "2028-09", 210)]   # 다른 단지: 센다
        d = self.out(plan, sale)["series"]["부산광역시/해운대구"]
        self.assertEqual(d["sale"][2028 - d["from"]], 210)

    def test_no_sale_rows_keeps_old_shape(self):
        o = self.out([], None)
        self.assertIsNone(o["sale_after"])
        self.assertFalse(any(o["series"]["부산광역시/해운대구"]["sale"]))


if __name__ == "__main__":
    unittest.main()
