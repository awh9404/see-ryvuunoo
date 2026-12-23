"""미분양 단지(시·도청 업체별 현황 엑셀) 읽기 검사 — 인터넷 없이."""
import io
import unittest
import zipfile
from unittest import mock

import unsold

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _xlsx(sheets: dict[str, list[list[str]]]) -> bytes:
    """글자만 든 아주 작은 엑셀 (inlineStr)."""
    buf = io.BytesIO()
    z = zipfile.ZipFile(buf, "w")
    wb = "".join(f'<sheet name="{n}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(sheets))
    z.writestr("xl/workbook.xml", f'<workbook xmlns="{NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                                  f"<sheets>{wb}</sheets></workbook>")
    rels = "".join(f'<Relationship Id="rId{i + 1}" Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(sheets)))
    z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>')
    for i, rows in enumerate(sheets.values()):
        body = ""
        for r, row in enumerate(rows, 1):
            cells = "".join(f'<c r="{chr(65 + c)}{r}" t="inlineStr"><is><t>{v}</t></is></c>' for c, v in enumerate(row) if v != "")
            body += f'<row r="{r}">{cells}</row>'
        z.writestr(f"xl/worksheets/sheet{i + 1}.xml", f'<worksheet xmlns="{NS}"><sheetData>{body}</sheetData></worksheet>')
    z.close()
    return buf.getvalue()


# 국토부 양식(대구형): 시도|시군구|읍면동|소재지|..|..|시공사|시행사|민간|분양|규모|총분양|전월|당월|승인일|마감일|입주|준공여부
HEAD = [
    ["□ 2026년 10월말 단지별 미분양 현황"],
    ["지역", "", "", "소재지", "", "", "사업자", "", "유형", "", "분양내용", "분양결과", "", "", "분양 승인일", "계약 마감일", "입주예정 (준공)월", "준공여부"],
    ["시도", "시군구", "읍면동", "", "", "", "시공사", "시행사", "(민간 /공공)", "(임대 /분양)", "규모별 (전용 ㎡)", "총분양 가구수", "미분양가구수"],
    ["", "", "", "", "", "", "", "", "", "", "", "", "전월 ('26.9월)", "당해월 ('26.10월)"],
]


def _row(sgg="", dong="", addr="", b="", d="", area="", total="", prev="", cur="", mv="", done=""):
    return ["", sgg, dong, addr, "", "", b, d, "민간" if b else "", "분양" if b else "", area, total, prev, cur, "", "", mv, done]


class ParseTest(unittest.TestCase):
    def setUp(self):
        rows = HEAD + [
            _row("남구", "대명동", "대명동 1623-60 (나나바루아)", "금화종합건설㈜", "㈜나나주택", "54.09", "12", "2", "2", "2022-02", "준공"),
            _row(area="84.16", total="24", prev="14", cur="14"),
            _row(area="84.95", total="24", prev="12", cur="12"),
            _row("", "봉덕동", "봉덕동 1-1 (힐스테이트 앞산 센트럴)", "㈜현대건설", "신탁", "84A", "300", "건설사 요청으로 비공개", "", "2024-05", "준공"),
            _row(area="", total="360", prev="28", cur="28"),   # 합계 줄 (면적 없음)
            _row("수성구", "범어동", "범어동 1 일원", "A건설", "B시행", "84", "100", "5", "3", "2027-02", "미준공"),
        ]
        self.d = unsold.parse(_xlsx({"총괄표": [["x"]], "업체별현황": rows}), "대구")

    def test_month_and_count(self):
        self.assertEqual(self.d["month"], "2026-10")
        self.assertEqual(len(self.d["items"]), 3)   # 합계 줄은 단지가 아님

    def test_areas_are_summed(self):
        a = self.d["items"][0]
        self.assertEqual((a["name"], a["total"], a["unsold"], a["prev"]), ("나나바루아", 60, 28, 28))
        self.assertEqual(a["movein"], "2022-02")
        self.assertTrue(a["done"])
        self.assertEqual(len(a["areas"]), 3)

    def test_hidden(self):
        h = self.d["items"][1]
        self.assertTrue(h["hidden"])
        self.assertIsNone(h["unsold"])
        self.assertEqual(h["sgg"], "남구")          # 시군구 칸이 비면 위 줄 것을 이어 씀
        self.assertEqual(h["name"], "힐스테이트 앞산 센트럴")

    def test_current_month_column(self):
        s = self.d["items"][2]
        self.assertEqual((s["prev"], s["unsold"]), (5, 3))   # 당해월 칸을 고름
        self.assertFalse(s["done"])
        self.assertEqual(s["sgg"], "수성구")

    def test_current_column_first(self):
        # 강원처럼 당월 칸이 먼저 오는 파일
        head = [r[:] for r in HEAD]
        head[3][12], head[3][13] = "당월('26. 10월)", "전월('26. 9월)"
        rows = head + [_row("춘천시", "효자동", "효자동 1 (가)", "A", "B", "84", "50", "7", "9", "2024-01", "준공")]
        it = unsold.parse(_xlsx({"업체별": rows}), "강원")["items"][0]
        self.assertEqual((it["unsold"], it["prev"]), (7, 9))

    def test_busan_hidden_line(self):
        rows = HEAD + [_row("해운대구", "", "※ 사업주체 비공개 요청에 의해 비공개 조치", mv="2025-08", done="준공")]
        it = unsold.parse(_xlsx({"업체별현황": rows}), "부산")["items"][0]
        self.assertTrue(it["hidden"] and it["group"])
        self.assertIsNone(it["unsold"])


class NameTest(unittest.TestCase):
    def test_paren(self):
        self.assertEqual(unsold.name_from_addr("1160-11번지 (장원하이드파크)"), "장원하이드파크")
        self.assertEqual(unsold.name_from_addr("황학동 1756 일대 [청계노르웨이숲]"), "청계노르웨이숲")

    def test_address_paren_is_not_name(self):
        self.assertEqual(unsold.name_from_addr("새창로 136 (원효로2가 90-1번지)"), "")
        self.assertEqual(unsold.name_from_addr("학동 74 외 4필지 (비공개 요청)"), "")

    def test_after_lot_number(self):
        self.assertEqual(unsold.name_from_addr("가좌동 1964 신진주 역세권 파밀리에 피아체 1단지"), "신진주 역세권 파밀리에 피아체 1단지")
        self.assertEqual(unsold.name_from_addr("117번지 일원"), "")

    def test_title_month(self):
        self.assertEqual(unsold.title_month([["□ 업체별 현황 ('26. 10. 31.)"]]), (2026, 10))
        self.assertEqual(unsold.title_month([["2026년 9월말 기준"]]), (2026, 9))


class LocateTest(unittest.TestCase):
    def test_city_district(self):
        code, name, bjd = unsold.locate("충남", "천안시서북구", "신당동")
        self.assertEqual((code, name), ("44133", "천안시 서북구"))
        self.assertTrue(bjd.startswith("44133"))

    def test_missing_district_found_by_dong(self):
        # 광주 파일: 남구 이름이 빠져 서구로 이어 붙은 줄 → 봉선동은 남구
        code, name, _ = unsold.locate("광주", "서구", "봉선동")
        self.assertEqual(name, "남구")


class KaptNameTest(unittest.TestCase):
    def test_fill(self):
        idx = {"27110102": [("다른단지", 900, 2015 * 12 + 1), ("맞는단지", 210, 2022 * 12 + 9)]}
        items = [{"name": "", "bjd": "2711010200", "movein": "2022-09", "total": 200}]
        self.assertEqual(unsold.fill_names(items, idx), 1)
        self.assertEqual((items[0]["name"], items[0]["name_src"]), ("맞는단지", "kapt"))

    def test_no_guess_when_far(self):
        idx = {"27110102": [("먼단지", 200, 2010 * 12 + 1)]}
        items = [{"name": "", "bjd": "2711010200", "movein": "2022-09", "total": 200}]
        self.assertEqual(unsold.fill_names(items, idx), 0)


class FetchTest(unittest.TestCase):
    def setUp(self):   # 깃허브에서 검사해도 내 PC처럼 직접 받는 길을 본다 (깃허브의 길은 ViaPcTest)
        env = mock.patch.dict("os.environ", {"GITHUB_ACTIONS": ""})
        env.start()
        self.addCleanup(env.stop)

    def test_failure_keeps_previous(self):
        prev = {"version": unsold.VERSION, "sido": {"대구": {"month": "2026-09", "items": [{"name": "옛"}]}}}
        with mock.patch.dict(unsold.SITES, {"대구": mock.Mock(side_effect=unsold.SourceError("막힘"))}, clear=True):
            out = unsold.fetch(prev)
        self.assertEqual(out["sido"]["대구"]["month"], "2026-09")
        self.assertIn("막힘", out["errors"]["대구"])

    def test_not_excel_is_error(self):
        with mock.patch.dict(unsold.SITES, {"대구": lambda w: (b"<html>", "u", "t")}, clear=True):
            out = unsold.fetch(None)
        self.assertIn("대구", out["errors"])


class NewSidoTest(unittest.TestCase):
    """경기(표), 인천(구별 합계), 대전·충북(직접 받아 둔 PDF)."""

    def _gg(self, **k):
        base = {"sigun_nm": "양주시", "jurisd_signgu_nm": "", "jurisd_emd_nm": "옥정동", "cnstrct_locplc_addr": "",
                "cnstrct_biznes_info": "00건설", "implcmpy_info": "00건설", "scale_accto_ar": "84", "tot_lotout_hshld_noc": "10",
                "tmon_non_lotout_hshld_noc": "3", "move_prearnge_ymd": "", "cmcn_yn_div_nm": "", "rm": ""}
        return {**base, **k}

    def test_gyeonggi_groups_shuffled_rows(self):
        a = {"cnstrct_locplc_addr": "경기도 양주시 옥정동 100-1번지", "cnstrct_biznes_info": "㈜현대건설", "cmcn_yn_div_nm": "준공", "move_prearnge_ymd": "202406"}
        d = unsold.parse_gyeonggi([self._gg(**a), self._gg(rm="단지요청에의한 미공개(D)"), self._gg(**a, scale_accto_ar="59", tmon_non_lotout_hshld_noc="1"),
                                   self._gg(rm="단지요청에 의힌 미공개(E)"), self._gg(rm="단지요청에의한 미공개(D)")], "2026-10")
        self.assertEqual([(x["label"], x["total"], x["unsold"]) for x in d["items"]],
                         [("", 20, 4), ("비공개 단지 D", 20, 6), ("비공개 단지 E", 10, 3)])
        one = d["items"][0]
        self.assertEqual((one["movein"], one["done"], [x[0] for x in one["areas"]]), ("2024-06", True, ["59", "84"]))
        self.assertIsNone(one["prev"])

    def test_gyeonggi_stays_in_its_city(self):
        d = unsold.parse_gyeonggi([self._gg(sigun_nm="화성시", jurisd_emd_nm="오산동", cnstrct_biznes_info="A건설",
                                            cnstrct_locplc_addr="경기도 화성시 오산동 동탄2택지개발지구 16BL")], "2026-10")
        self.assertEqual(d["items"][0]["sgg"], "화성시")   # 오산시 오산동이 아님

    def test_incheon_totals(self):
        head = ["시군별", "증감", "이번 달", "", "", "", "", "지난달"]
        total = [["□ 인천광역시 현황(총괄)"], head, ["인천시", "0", "30", "", "", "", "", "28"], ["남동구", "0", "20", "", "", "", "", "20"],
                 ["연수구", "0", "10", "", "", "", "", "8"], ["□ (준공후)"], head, ["인천시", "0", "5", "", "", "", "", "5"], ["남동구", "0", "5", "", "", "", "", "5"]]
        rows = HEAD + [["인천광역시", "", "", "37개 단지", "", "", "사업주체가 비공개 요청", "", "", "", "", "100", "28", "30"]]
        data = _xlsx({"총괄표": total, "업체별현황": rows})
        d = unsold.add_totals(unsold.parse(data, "인천"), data)
        self.assertEqual([(x["sgg"], x["done"], x["unsold"], x["prev"]) for x in d["items"]],
                         [("남동구", True, 5, 5), ("남동구", False, 15, 15), ("연수구", False, 10, 8)])
        self.assertIn("37개 단지", d["note"])
        total[3][2] = "19"   # 구별 합이 전체와 다르면 쓰지 않는다
        with self.assertRaises(unsold.SourceError):
            unsold.add_totals({"sido": "인천", "items": []}, _xlsx({"총괄표": total}))

    def test_daejeon_pdf(self):
        d = unsold.fetch_one("대전")
        shown = [x for x in d["items"] if not x["hidden"]]
        self.assertTrue(shown and all(x["sgg_code"].startswith("30") and x["bjd"] for x in d["items"]))
        self.assertTrue(any(x["label"].startswith("비공개 단지 (") for x in d["items"] if x["hidden"]))

    def test_chungbuk_pdf(self):
        d = unsold.parse((unsold.FILES / "충북_2026-11.pdf").read_bytes(), "충북")
        self.assertEqual([(x["sgg"], x["total"], x["unsold"]) for x in d["items"]],
                         [("청주시 상당구", 1211, 12), ("청주시 청원구", 644, 13), ("보은군", 59, 59)])
        self.assertEqual(d["items"][1]["name"], "더샵 오창프레스티지")

    def test_blocked_sites_are_never_contacted(self):
        """자동 수집을 막은 네 곳은 폴더의 파일만 읽고 인터넷에 접속하지 않는다."""
        with mock.patch.object(unsold._Web, "get", side_effect=AssertionError("접속하면 안 됨")):
            for s in ("대전", "충북", "경북", "제주"):
                d = unsold.fetch_one(s)
                self.assertTrue(d["items"] and d["month"] and d["post"].startswith("https://"), s)

    def test_pdf_wrong_subtotal_is_refused(self):
        with mock.patch("unsold._int", side_effect=lambda s: 7 if s == "59" else _INT(s)):
            with self.assertRaises(unsold.SourceError):
                unsold.parse((unsold.FILES / "충북_2026-11.pdf").read_bytes(), "충북")

    def test_address_from_kapt_and_notice(self):
        """지도용 주소: K-apt 단지는 이름과 입주 시기가 맞는 하나뿐일 때만, 없으면 분양 공고의 주소."""
        items = [{"name": "더샵 가온", "bjd": "2711010100", "sgg": "중구", "addr": "1", "movein": "2024-05"},
                 {"name": "자이 나루 2단지", "bjd": "2711010100", "sgg": "중구", "addr": "2", "movein": "2027-05"}]
        info = {"A1": {"name": "더샵가온아파트", "bjd": "2711010100", "use": "20240401"},
                "A2": {"name": "자이나루1단지", "bjd": "2711010100", "use": "20270401"},
                "A3": {"name": "더샵 가온", "bjd": "2711010100", "use": "20050401"}}
        self.assertEqual(unsold.kapt_codes(items, {"info": info}), ["A1", ""])
        rows = [{"name": "자이 나루 1단지", "addr": "대구광역시 중구 사일동 1"}, {"name": "자이 나루 2단지", "addr": "대구광역시 중구 사일동 2"},
                {"name": "자이 나루 2단지", "addr": "서울특별시 강남구 역삼동 2"}]
        self.assertEqual(unsold.notice_address(items[1], rows), "대구광역시 중구 사일동 2")

    def test_addresses_stop_in_time(self):
        """K-apt가 느려도 정한 시간이 지나면 멈추고, 못 물은 단지는 다음에 묻는다 (2026-12-23 사이트 만들기가 늦어짐)."""
        from unittest import mock
        import kapt
        names = ["더샵 가온", "자이 나루", "푸르지오 다산"]
        items = [{"name": n, "bjd": f"271101{i}100", "sgg": "중구", "addr": "1", "movein": "2024-05"} for i, n in enumerate(names, 101)]
        info = {f"A{i}": {"name": n, "bjd": f"271101{i}100", "use": "20240401"} for i, n in enumerate(names, 101)}
        state, now = {"sido": {"대구": {"items": items}}}, [0.0]

        def slow(*_):
            now[0] += 70
            return {"item": {"doroJuso": "대구광역시 중구 가나로 1", "kaptAddr": ""}}
        with mock.patch.object(kapt, "_get", slow), mock.patch.object(unsold.time, "sleep"), mock.patch.object(unsold.time, "time", lambda: now[0]):
            self.assertEqual(unsold.add_addresses(state, {"info": info}, "KEY", 150, [], 120), 2)
            self.assertEqual(sum("now" in x for x in items), 2)
            self.assertEqual(unsold.add_addresses(state, {"info": info}, "KEY", 150, [], 120), 1)
        self.assertEqual(sum("now" in x for x in items), 3)

    def test_kapt_name_must_fit(self):
        def it(b, total, addr=""):
            return {"name": "", "bjd": "4115010100", "movein": "2024-05", "total": total, "builder": b, "addr": addr}
        items = [it("진흥기업(주)", 150), it("대우산업개발", 150), it("대우산업개발", 152)]
        unsold.fill_names(items, {"41150101": [("이안더센트로", 154, 2024 * 12 + 5)]})
        self.assertEqual([x["name"] for x in items], ["", "", "이안더센트로"])   # 시공사가 다르면 안 붙이고, 한 이름은 한 곳에만
        self.assertFalse(unsold._name_fits("브레인시티 2bl 로제비앙", it("대광건영", 1, "브레인시티 공동5BL")))


_INT = unsold._int


class ViaPcTest(unittest.TestCase):
    """깃허브에서 접속이 안 되는 세 곳은 내 PC가 올린 파일로."""

    def test_github_reads_only_my_pc_file(self):
        got = {"경기": {"month": "2026-10", "items": [{"name": "가"}]}, "부산": {"month": "2026-10", "items": []}}
        with mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}), mock.patch.object(unsold, "fetch_mirror", return_value=got), \
                mock.patch.object(unsold, "fetch_one", side_effect=AssertionError("직접 접속하면 안 됨")):
            st = unsold.fetch({"version": unsold.VERSION, "sido": {"대구": {"month": "2026-09", "items": [1]}}}, None, list(unsold.VIA_PC))
        self.assertEqual(st["sido"]["경기"], got["경기"])
        self.assertEqual(st["sido"]["대구"]["month"], "2026-09")   # 파일에 없으면 지난번 것
        self.assertEqual(list(st["errors"]), ["대구"])

    def test_push_keeps_old_when_one_fails(self):
        import kofia
        old = {k: {"month": "2026-09", "items": []} for k in unsold.VIA_PC}

        def one(sido, _kidx):
            if sido == "대구":
                raise unsold.SourceError("점검 중")
            return {"month": "2026-10", "items": [{"name": "가", "now": ["주소"]}]}
        with mock.patch.dict("os.environ", {"GITHUB_ACTIONS": ""}), mock.patch.object(unsold, "fetch_mirror", return_value=old), \
                mock.patch.object(unsold, "fetch_one", side_effect=one), mock.patch("kapt.load_cache", return_value=None), \
                mock.patch.object(kofia, "push_file", return_value="abcdefg123") as p, mock.patch("builtins.print"):
            unsold.main(["--push"])
        branch, name, data, _ = p.call_args[0]
        self.assertEqual((branch, name), ("unsold-data", "unsold_pc.json"))
        self.assertEqual({k: d["month"] for k, d in data["sido"].items()}, {"경기": "2026-10", "부산": "2026-10", "대구": "2026-09"})
        self.assertEqual(data["sido"]["경기"]["items"], [{"name": "가"}])

    def test_push_that_really_arrived_is_not_a_failure(self):
        import kofia

        def git(*a, data=None):
            if a[0] == "push":
                raise RuntimeError("git push 실패: ")
            return {"commit-tree": "c0ffee", "ls-remote": arrived}.get(a[0], "x")
        with mock.patch.object(kofia, "_git", side_effect=git):
            arrived = "c0ffee\trefs/heads/b"
            self.assertEqual(kofia.push_file("b", "f", {}, "m"), "c0ffee")
            arrived = "0000\trefs/heads/b"
            with self.assertRaises(RuntimeError):
                kofia.push_file("b", "f", {}, "m")


class XlsTest(unittest.TestCase):
    def test_not_xls(self):
        import xls
        with self.assertRaises(ValueError):
            xls.Xls(b"PK" + bytes(600))

    def test_strings_continue_across_records(self):
        import struct
        import xls
        a = "가나다라".encode("utf-16le")
        first = struct.pack("<II", 2, 2) + struct.pack("<HB", 4, 1) + a[:4]
        second = b"\x01" + a[4:] + struct.pack("<HB", 2, 0) + b"AB"
        self.assertEqual(xls._strings([first, second]), ["가나다라", "AB"])

    def test_rk_numbers(self):
        import xls
        self.assertEqual((xls._rk((3393 << 2) | 2), xls._rk((12345 << 2) | 3)), (3393, 123.45))


if __name__ == "__main__":
    unittest.main()
