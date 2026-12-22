import json
import sys
import tempfile
import time
import unittest
import urllib.parse
from unittest import mock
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
        rows = [aca("학원", "개원", r, "(대치동)"), aca("교습소", "개원", r, "(대치동)"),   # 국영수 교습소도 센다 (2026-12-09)
                aca("학원", "휴원", r, "(대치동)"), aca("학원", "개원", "예능(대)", "(대치동)"),
                aca("교습소", "개원", "예능(대)", "(대치동)"), aca("학원", "개원", "국제화", "(대치동)"),
                aca("독서실", "개원", r, "(대치동)"),
                aca("학원", "개원", r, "3층"), aca("학원", "개원", r, "(대치2동)")]
        self.assertEqual(school.academy_counts(rows, INDEX), {"11680": {"1168010600": 3, "?": 1}})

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


# 2026-12-08에 받은 강남 서울개원초 응답 모양 (필요한 칸만)
SCHOOL_GN = {"SCHUL_CODE": "S010000737", "SCHUL_NM": "서울개원초등학교", "ADRCD_CD": "1168010300",
             "SCHUL_RDNMA": "서울특별시 강남구 개포로 1", "SCHUL_RDNDA": "(개포동)", "FOND_SC_CODE": "공립",
             "COEDU_SC_CODE": "남여공학", "LTTUD": 37.47, "LGTUD": 127.05, "CLOSE_YN": "N"}
GRADE_GN = {"SCHUL_CODE": "S010000737", "COL_S1": 120, "COL_S2": 140, "COL_S3": 188, "COL_S4": 154,
            "COL_S5": 170, "COL_S6": 150, "COL_SUM": 21.4}
NO_DATA = {"resultCode": "fail", "resultMsg": "해당 시도 및 시군구에 데이터가 존재하지 않습니다."}
KEYS = {"schoolinfo_api_key": "SI-SECRET", "neis_api_key": "NEIS-SECRET"}


def si_ok(rows):
    return {"resultCode": "success", "resultMsg": "성공", "list": rows}


def neis_page(rows, total=None):
    return {"acaInsTiInfo": [{"head": [{"list_total_count": total or len(rows)}, {"RESULT": {"CODE": "INFO-000"}}]},
                             {"row": rows}]}


NEIS_NONE = {"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}}


class Fake:
    """_open 대신: URL을 모아 두고, 학교알리미는 (apiType, 종류, 연도) → 없으면 (apiType, 종류), 나이스는 교육청 코드로 응답을 고른다."""

    def __init__(self, si=None, neis=None):
        self.si, self.neis, self.urls = si or {}, neis or {}, []

    def __call__(self, url):
        self.urls.append(url)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        if "schoolinfo" in url:
            r = self.si.get((q["apiType"], q["schulKndCode"], q["pbanYr"]),
                            self.si.get((q["apiType"], q["schulKndCode"]), NO_DATA))
        else:
            r = self.neis.get((q["ATPT_OFCDC_SC_CODE"], q["pIndex"]), NEIS_NONE)
        if isinstance(r, Exception):
            raise r
        return json.dumps(r).encode("utf-8")


def run_update(si=None, neis=None, only=("11680",), state=None, **kw):
    fake = Fake(si, neis)
    with mock.patch.object(school, "_open", fake):
        st = school.update(KEYS, state, only=list(only), **kw)
    return st, fake


class SiCallTest(unittest.TestCase):
    def test_url_codes_and_key(self):
        fake = Fake({("0", "02"): si_ok([SCHOOL_GN])})
        with mock.patch.object(school, "_open", fake):
            self.assertEqual(school.si_call("K", "0", "11680", "02", 2026), [SCHOOL_GN])
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(fake.urls[0]).query))
        self.assertEqual((q["sidoCode"], q["sggCode"], q["schulKndCode"], q["pbanYr"], q["apiType"], q["apiKey"]),
                         ("11", "11680", "02", "2026", "0", "K"))

    def test_gwangju_uses_merged_prefix(self):
        fake = Fake({("0", "02"): si_ok([])})
        with mock.patch.object(school, "_open", fake):
            school.si_call("K", "0", "12210", "02", 2026)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(fake.urls[0]).query))
        self.assertEqual((q["sidoCode"], q["sggCode"]), ("12", "12210"))

    def test_year_falls_back_when_not_published(self):
        not_yet = {"resultCode": "fail", "resultMsg": "선택하신 항목은 해당 연도에 공시되지 않은 항목으로 제공이 불가합니다."}
        years = []

        def fake(url):
            y = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))["pbanYr"]
            years.append(y)
            return json.dumps(not_yet if y == str(time.localtime().tm_year) else si_ok([GRADE_GN])).encode()
        with mock.patch.object(school, "_open", fake):
            self.assertEqual(school.si_call("K", "09", "11680", "02"), [GRADE_GN])
        self.assertEqual(years, [str(time.localtime().tm_year), str(time.localtime().tm_year - 1)])

    def test_other_failure_is_transient(self):
        fake = Fake({("0", "02"): {"resultCode": "fail", "resultMsg": "인증키 오류"}})
        with mock.patch.object(school, "_open", fake):
            with self.assertRaises(school.Transient):
                school.si_call("K", "0", "11680", "02", 2026)

    def test_key_scrubbed_from_api_message(self):      # 응답이 키를 되돌려 줘도 오류 메시지에 남지 않게
        fake = Fake({("0", "02"): {"resultCode": "fail", "resultMsg": "인증키 SI-SECRET 오류"}})
        with mock.patch.object(school, "_open", fake):
            with self.assertRaises(school.Transient) as cm:
                school.si_call("SI-SECRET", "0", "11680", "02", 2026)
        self.assertNotIn("SI-SECRET", str(cm.exception))
        self.assertIn("인증키", str(cm.exception))
        with mock.patch.object(school, "_open", lambda url: json.dumps({"RESULT": {"CODE": "ERR NEIS-SECRET"}}).encode()):
            with self.assertRaises(school.Transient) as cm:
                school.neis_call("NEIS-SECRET", "B10")
        self.assertNotIn("NEIS-SECRET", str(cm.exception))


class OpenTest(unittest.TestCase):
    URL = "https://x.test/api?apiKey=SECRET&KEY=SECRET"

    def _boom(self, exc, n=None):
        calls = []

        def fake(url, timeout=None):
            calls.append(url)
            raise exc
        with mock.patch.object(school.urllib.request, "urlopen", fake), mock.patch.object(school.time, "sleep"):
            with self.assertRaises(school.Transient) as cm:
                school._open(self.URL)
        e = cm.exception
        for text in (str(e), repr(e), repr(e.__cause__), repr(e.__context__)):
            self.assertNotIn("SECRET", text)
        return e, calls

    def test_urlerror_retried_three_times_without_url(self):
        e, calls = self._boom(school.urllib.error.URLError("fail " + self.URL))
        self.assertEqual(len(calls), 3)

    def test_http_5xx_retried_4xx_not(self):
        err = lambda c: school.urllib.error.HTTPError(self.URL, c, "msg " + self.URL, {}, None)  # noqa: E731
        e, calls = self._boom(err(503))
        self.assertEqual(len(calls), 3)
        e, calls = self._boom(err(403))
        self.assertEqual((len(calls), str(e)), (1, "HTTP 403"))

    def test_http_client_errors_retried_like_5xx(self):   # IncompleteRead·BadStatusLine은 OSError가 아님
        import http.client
        e, calls = self._boom(http.client.IncompleteRead(b"partial " + self.URL.encode()))
        self.assertEqual((len(calls), str(e)), (3, "응답 없음 (IncompleteRead)"))
        self.assertIsNone(e.__context__)
        e, calls = self._boom(http.client.BadStatusLine("bad " + self.URL))
        self.assertEqual((len(calls), str(e)), (3, "응답 없음 (BadStatusLine)"))

    def test_incomplete_read_while_reading_body(self):
        import http.client

        class R:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): raise http.client.IncompleteRead(b"SECRET")
        with mock.patch.object(school.urllib.request, "urlopen", lambda url, timeout=None: R()), \
             mock.patch.object(school.time, "sleep"):
            with self.assertRaises(school.Transient) as cm:
                school._open(self.URL)
        self.assertIsNone(cm.exception.__context__)
        self.assertNotIn("SECRET", repr(cm.exception))

    def test_success_returns_bytes(self):
        class R:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"ok"
        with mock.patch.object(school.urllib.request, "urlopen", lambda url, timeout=None: R()):
            self.assertEqual(school._open(self.URL), b"ok")


class DeadlineTest(unittest.TestCase):
    def test_out_of_time_mid_sgg_leaves_old_data(self):
        st, _ = run_update(si={("0", "02"): si_ok([SCHOOL_GN])})
        st["sgg_done"]["11680"] = 0
        before = json.dumps(st["schools"], sort_keys=True)
        clock = iter([0, 0, 0, 0, 0, 1e9, 1e9, 1e9, 1e9, 1e9])   # 처음 몇 번만 시간이 있고 이후 끝
        fake = Fake({("0", "02"): si_ok([dict(SCHOOL_GN, SCHUL_CODE="S9")])})
        with mock.patch.object(school, "_open", fake), mock.patch.object(school.time, "time", lambda: next(clock, 1e9)):
            st = school.update(KEYS, st, only=["11680"], deadline_s=100)
        self.assertEqual(json.dumps(st["schools"], sort_keys=True), before)
        self.assertEqual(st["sgg_done"]["11680"], 0)

    def test_out_of_time_mid_academy_paging_keeps_old(self):
        old = {"at": 1, "by_sgg": {"11680": {"1168010600": 5}}}
        row = aca("학원", "개원", "입시.검정 및 보습", "(대치동)")
        calls = []

        def fake(url):
            calls.append(url)
            return json.dumps(neis_page([row], total=3)).encode()
        clock = iter([0, 0, 0])   # update: stop_at, 학원 확인, 첫 쪽 / 그다음 쪽은 시간 끝
        st = dict(school.empty_state(), academy=old)
        with mock.patch.object(school, "_open", fake), mock.patch.object(school.time, "time", lambda: next(clock, 1e9)):
            st = school.update(KEYS, st, only=["11680"], deadline_s=100)
        self.assertEqual(st["academy"], old)
        self.assertEqual(len(calls), 1)


TOO_OLD = {"resultCode": "fail", "resultMsg": "공개API는 최근 3년동안의 데이터를 제공합니다."}


class CohortTest(unittest.TestCase):
    """증감수 = 올해 6학년 − 3년 전 3학년 (같은 아이들). API는 최근 3년만 줘서 가장 옛 해(올해−2)의 3학년을 쌓아 둔다."""

    def setUp(self):
        self.y = school.date.today().year
        self.old = str(self.y - 2)

    def test_oldest_api_year_third_grade_saved(self):
        old_row = dict(GRADE_GN, COL_S3=201)
        st, fake = run_update(si={("0", "02"): si_ok([SCHOOL_GN]), ("09", "02"): si_ok([GRADE_GN]),
                                  ("09", "02", self.old): si_ok([old_row, dict(old_row, SCHUL_CODE="GONE")])})
        self.assertEqual(st["g3"], {self.old: {"S010000737-02": [201, 935]}})   # [3학년, 1~6학년 합], 지금 없는 학교(GONE)는 빼고
        self.assertEqual(st["grades"]["S010000737-02"]["s"][2], 188)      # 올해 자료는 그대로
        years = [dict(urllib.parse.parse_qsl(urllib.parse.urlparse(u).query))["pbanYr"]
                 for u in fake.urls if "apiType=09" in u]
        self.assertEqual(years, [str(self.y), self.old])

    def test_too_old_answer_is_not_an_error(self):   # 1월 등 올해 공시 전이면 '올해−2'가 API 범위 밖일 수 있다
        st, _ = run_update(si={("0", "02"): si_ok([SCHOOL_GN]), ("09", "02"): si_ok([GRADE_GN]),
                               ("09", "02", self.old): TOO_OLD})
        self.assertIn("11680", st["sgg_done"])
        self.assertEqual(st["errors"], [])
        self.assertEqual(st["g3"], {})
        self.assertIn("S010000737-02", st["grades"])

    def test_old_year_failure_fails_sgg(self):        # 일시 오류는 그 시군구 전체를 다음에 다시 (일부만 저장 안 함)
        st, _ = run_update(si={("0", "02"): si_ok([SCHOOL_GN]), ("09", "02"): si_ok([GRADE_GN]),
                               ("09", "02", self.old): school.Transient("HTTP 500")})
        self.assertNotIn("11680", st["sgg_done"])
        self.assertEqual(st["schools"], {})
        self.assertEqual(st["g3"], {})

    def test_keeps_four_years_and_drops_older(self):
        st = school.empty_state()
        st["g3"] = {"2019": {"X-02": 1}, str(self.y - 4): {"X-02": 2}, str(self.y - 3): {"X-02": 3}}
        st, _ = run_update(si={("0", "02"): si_ok([SCHOOL_GN]), ("09", "02"): si_ok([GRADE_GN])}, state=st)
        self.assertEqual(sorted(st["g3"]), [str(self.y - 4), str(self.y - 3), self.old])

    def test_old_state_without_g3_still_updates(self):   # g3가 없던 옛 상태 파일
        st = school.empty_state()
        st.pop("g3")
        st, _ = run_update(si={("0", "02"): si_ok([SCHOOL_GN]), ("09", "02"): si_ok([GRADE_GN])}, state=st)
        self.assertEqual(st["g3"], {self.old: {"S010000737-02": [188, 922]}})

    def test_output_cohort_growth(self):
        st = out_state()                                  # A 초: 2026년 6학년 150
        st["g3"] = {"2023": {"A-02": [120, 900]}}
        o = run_output(st)
        a = {(s["code"], s["knd"]): s for s in o["schools"]}[("A", "초")]
        self.assertEqual(a["grow"], 30)                   # 150 − 120
        self.assertEqual(o["meta"]["grow_from"], 2023)

    def test_output_cohort_from_file_and_zero(self):
        o = run_output(out_state(), grade3={2023: {"A-02": [0, 500]}})   # 3년 전 3학년 0명도 숫자 (6학년 150 − 0)
        a = {(s["code"], s["knd"]): s for s in o["schools"]}[("A", "초")]
        self.assertEqual(a["grow"], 150)
        self.assertEqual(o["meta"]["grow_from"], 2023)

    def test_output_no_cohort(self):
        o = run_output(out_state(), grade3={2022: {"A-02": [99, 800]}})   # 다른 해 자료는 안 씀
        a = {(s["code"], s["knd"]): s for s in o["schools"]}[("A", "초")]
        self.assertIsNone(a["grow"])
        self.assertIsNone(o["meta"]["grow_from"])

    def test_opening_date_saved(self):   # 개교기념일(FOAS_MEMRD) → 없거나 이상하면 설립일(FOND_YMD) → 둘 다 이상하면 None
        a = dict(SCHOOL_GN, SCHUL_CODE="S1", FOAS_MEMRD="20230301", FOND_YMD="20210101")
        b = dict(SCHOOL_GN, SCHUL_CODE="S2", FOAS_MEMRD=" ", FOND_YMD="19830126")
        c = dict(SCHOOL_GN, SCHUL_CODE="S3", FOAS_MEMRD="0", FOND_YMD=None)
        st, _ = run_update(si={("0", "02"): si_ok([a, b, c])})
        self.assertEqual({k: v["opened"] for k, v in st["schools"].items()},
                         {"S1-02": "20230301", "S2-02": "19830126", "S3-02": None})

    def test_new_school_has_no_growth(self):   # 3년 전 기준 해(2023)에 개교 3년 안 된 학교는 학생이 차는 중 → 증감수 없음
        st = out_state()
        st["g3"] = {"2023": {"A-02": 120}}
        for opened, want in (("20210301", None), ("20230301", None), ("20200901", 30), (None, 30)):
            st["schools"]["A-02"]["opened"] = opened
            o = run_output(st)
            a = {(s["code"], s["knd"]): s for s in o["schools"]}[("A", "초")]
            self.assertEqual(a["grow"], want, opened)
            self.assertEqual(o["meta"]["grow_new_from"], 2021)

    def test_whole_school_doubled_has_no_growth(self):   # 전교생(1~6학년)이 기준 해의 2배 이상 → 새 아파트 입주 등 → 증감수 없음
        st = out_state()                                     # A 초: 2026년 전교생 878
        for base, want in (([120, 439], None), ([120, 440], 30), (120, 30)):   # 878 ≥ 2×439 / 878 < 2×440 / 옛 모양(숫자만)
            st["g3"] = {"2023": {"A-02": base}}
            a = {(s["code"], s["knd"]): s for s in run_output(st)["schools"]}[("A", "초")]
            self.assertEqual(a["grow"], want, base)

    def test_load_grade3(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "grade3.csv"
            p.write_text("# 주석\nyear,code,n3,total\n2023,S1,120,700\n2023,S2,0,0\n2022,S1,99,650\n\n"
                         "2021,S9,5\n이상한 줄\n2021,S8,x,1\n", encoding="utf-8")   # 옛 모양(합 없음)·이상한 줄
            self.assertEqual(school.load_grade3(p), {2023: {"S1-02": [120, 700], "S2-02": [0, 0]}, 2022: {"S1-02": [99, 650]},
                                                     2021: {"S9-02": [5, None]}})
            self.assertEqual(school.load_grade3(Path(d) / "없음.csv"), {})


class StateTest(unittest.TestCase):
    def test_grades_and_growth_kept(self):          # 6학년 150, 3학년 188 → 증감은 output에서 계산 (여기선 저장만)
        st, _ = run_update(si={("0", "02"): si_ok([SCHOOL_GN]), ("09", "02"): si_ok([GRADE_GN])})
        self.assertEqual(st["grades"]["S010000737-02"]["s"], [120, 140, 188, 154, 170, 150])
        self.assertEqual(st["grades"]["S010000737-02"]["per_class"], 21.4)
        self.assertEqual(st["schools"]["S010000737-02"]["dong"], "1168010300")
        self.assertEqual(st["schools"]["S010000737-02"]["knd"], "초")
        self.assertEqual(st["schools"]["S010000737-02"]["sgg"], "11680")
        self.assertIn("11680", st["sgg_done"])
        self.assertIsInstance(st["career"], dict)    # 진로는 data/career.csv에서 (CareerTest)

    def test_no_data_is_empty_not_error(self):
        st, _ = run_update(si={})
        self.assertEqual(st["errors"], [])
        self.assertEqual(st["schools"], {})
        self.assertIn("11680", st["sgg_done"])

    def test_failed_sgg_not_marked_done(self):
        st, _ = run_update(si={("0", "03"): school.Transient("HTTP 500"), ("0", "02"): si_ok([SCHOOL_GN])})
        self.assertNotIn("11680", st["sgg_done"])
        self.assertEqual(st["schools"], {})          # 일부만 받은 것은 저장하지 않는다
        self.assertEqual(len(st["errors"]), 1)

    def test_closed_school_skipped_and_zero_students_kept(self):
        closed = dict(SCHOOL_GN, SCHUL_CODE="S1", CLOSE_YN="Y")
        new = dict(SCHOOL_GN, SCHUL_CODE="S2")
        zero = {"SCHUL_CODE": "S2", "COL_S1": 0, "COL_S2": 0, "COL_S3": 0, "COL_S4": 0, "COL_S5": 0, "COL_S6": 0, "COL_SUM": 0}
        st, _ = run_update(si={("0", "02"): si_ok([closed, new]), ("09", "02"): si_ok([zero])})
        self.assertEqual(list(st["schools"]), ["S2-02"])
        self.assertEqual(st["grades"]["S2-02"]["s"], [0] * 6)

    def test_abolished_school_skipped(self):        # 은혜초(폐교) 모양: CLOSE_YN은 N, 폐교 표시는 ABSCH_YN=Y
        gone = dict(SCHOOL_GN, SCHUL_CODE="S010002022", SCHUL_NM="은혜초등학교", CLOSE_YN="N", ABSCH_YN="Y",
                    ABSCH_YMD="20200731")
        open_ = dict(SCHOOL_GN, ABSCH_YN="N", ABSCH_YMD=None)
        gone_mid = dict(gone, SCHUL_CODE="M1")
        st, _ = run_update(si={("0", "02"): si_ok([gone, open_]), ("0", "03"): si_ok([gone_mid]),
                               ("09", "02"): si_ok([GRADE_GN])})
        self.assertEqual(list(st["schools"]), ["S010000737-02"])
        self.assertEqual(list(st["grades"]), ["S010000737-02"])

    def test_all_zero_answer_keeps_old_schools(self):     # 있던 시군구가 갑자기 0곳 → 일시 오류, 옛 자료 그대로
        st, _ = run_update(si={("0", "02"): si_ok([SCHOOL_GN]), ("09", "02"): si_ok([GRADE_GN])})
        st["sgg_done"]["11680"] = 5
        st, _ = run_update(si={}, state=st)
        self.assertEqual(list(st["schools"]), ["S010000737-02"])
        self.assertEqual(list(st["grades"]), ["S010000737-02"])
        self.assertEqual(st["sgg_done"]["11680"], 5)
        self.assertEqual(len(st["errors"]), 1)
        self.assertIn("11680", st["errors"][0])
        self.assertEqual((st["last_run"]["sgg_tried"], st["last_run"]["sgg_ok"]), (1, 0))

    def test_malformed_school_reply_is_error_and_others_continue(self):
        def fake(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
            if "schoolinfo" not in url:
                return json.dumps(NEIS_NONE).encode()
            if q["sggCode"] == "11680" and q["apiType"] == "0" and q["schulKndCode"] == "02":
                return json.dumps(si_ok([{"SCHUL_CODE": "S1"}, "글자"])).encode()   # 목록 안에 사전이 아닌 것
            if q["sggCode"] == "27260" and q["apiType"] == "0" and q["schulKndCode"] == "02":
                return json.dumps(si_ok([dict(SCHOOL_GN, SCHUL_CODE="T1")])).encode()
            return json.dumps(NO_DATA).encode()
        with mock.patch.object(school, "_open", fake):
            st = school.update(KEYS, None, only=["11680", "27260"])
        self.assertEqual(list(st["schools"]), ["T1-02"])
        self.assertEqual(list(st["sgg_done"]), ["27260"])
        self.assertEqual(st["errors"], ["11680: 학교알리미 응답 모양 이상 (AttributeError)"])
        self.assertEqual(st["last_run"], {"sgg_tried": 2, "sgg_ok": 1, "academy_tried": True, "academy_ok": True})

    def test_malformed_neis_reply_is_error_and_schools_continue(self):
        broken = {"acaInsTiInfo": [{"head": [{"list_total_count": "많음"}]}]}   # 숫자가 아님
        st, _ = run_update(si={("0", "02"): si_ok([SCHOOL_GN])}, neis={("B10", "1"): broken})
        self.assertEqual(st["errors"], ["학원 B10: 나이스 B10: 응답 모양 이상 (ValueError)"])
        self.assertEqual(list(st["schools"]), ["S010000737-02"])
        self.assertIn("11680", st["sgg_done"])
        for reply in ({"acaInsTiInfo": []}, {"acaInsTiInfo": [{"head": []}]}, {"acaInsTiInfo": "x"},
                      {"acaInsTiInfo": [{"head": [{"list_total_count": 1}]}, {"row": ["x"]}]}, {"RESULT": "x"}):
            with mock.patch.object(school, "_open", lambda url, r=reply: json.dumps(r).encode()):
                with self.assertRaises(school.Transient) as cm:
                    school.neis_call("NEIS-SECRET", "B10")
            self.assertIn("응답 모양 이상", str(cm.exception))
            self.assertIsNone(cm.exception.__context__)

    def test_academy_days_is_six(self):              # at은 받기가 끝날 때 찍힘 → 7이면 매주 실행이 한 주씩 건너뜀
        self.assertEqual(school.ACADEMY_DAYS, 6)
        st = dict(school.empty_state(), academy={"at": time.time() - 6.5 * 86400, "by_sgg": {}})
        with mock.patch.object(school, "_open", Fake()) as f, mock.patch.object(school, "_sgg_codes", return_value=[]):
            school.update(KEYS, st)
        self.assertTrue([u for u in f.urls if "neis" in u])

    def test_same_code_in_middle_and_high_both_kept(self):
        mid = dict(SCHOOL_GN, SCHUL_CODE="X")
        st, _ = run_update(si={("0", "03"): si_ok([mid]), ("0", "04"): si_ok([mid])})
        self.assertEqual(sorted(st["schools"]), ["X-03", "X-04"])
        self.assertEqual(st["schools"]["X-03"]["code"], "X")
        self.assertEqual(st["schools"]["X-04"]["knd"], "고")

    def test_refetch_drops_gone_schools(self):
        st, _ = run_update(si={("0", "02"): si_ok([SCHOOL_GN])})
        st["sgg_done"]["11680"] = 0
        st, _ = run_update(si={("0", "02"): si_ok([dict(SCHOOL_GN, SCHUL_CODE="S9")])}, state=st)
        self.assertEqual(list(st["schools"]), ["S9-02"])

    def test_fresh_sgg_skipped(self):
        st, _ = run_update(si={("0", "02"): si_ok([SCHOOL_GN])})
        st, fake = run_update(si={}, state=st)
        self.assertFalse([u for u in fake.urls if "schoolinfo" in u])

    def test_only_limits_sgg_and_academy(self):
        _, fake = run_update(only=["11680"])
        sgg = {dict(urllib.parse.parse_qsl(urllib.parse.urlparse(u).query))["sggCode"] for u in fake.urls if "schoolinfo" in u}
        atpt = {dict(urllib.parse.parse_qsl(urllib.parse.urlparse(u).query))["ATPT_OFCDC_SC_CODE"] for u in fake.urls if "neis" in u}
        self.assertEqual(sgg, {"11680"})
        self.assertEqual(atpt, {"B10"})

    def test_academy_counted_with_paging(self):
        r = "입시.검정 및 보습"
        row = aca("학원", "개원", r, "(대치동)")
        neis = {("B10", "1"): neis_page([row], total=2), ("B10", "2"): neis_page([row], total=2)}
        st, fake = run_update(neis=neis, **{})
        self.assertEqual(st["academy"]["by_sgg"], {"11680": {"1168010600": 2}})
        self.assertEqual([u for u in fake.urls if "neis" in u].__len__(), 2)

    def test_academy_failure_keeps_old(self):
        old = {"at": 1, "by_sgg": {"11680": {"1168010600": 5}}}
        st = {"version": school.VERSION, "schools": {}, "grades": {}, "career": {}, "academy": old,
              "achieve": {}, "sgg_done": {}, "errors": [], "updated_at": None}
        st, _ = run_update(neis={("B10", "1"): school.Transient("HTTP 500")}, state=st)
        self.assertEqual(st["academy"]["by_sgg"], {"11680": {"1168010600": 5}})
        self.assertTrue(st["errors"])

    def test_gwangju_jeonnam_covers_both_offices(self):
        _, fake = run_update(only=["12210"])
        atpt = {dict(urllib.parse.parse_qsl(urllib.parse.urlparse(u).query))["ATPT_OFCDC_SC_CODE"] for u in fake.urls if "neis" in u}
        self.assertEqual(atpt, {"F10", "Q10"})

    def test_fresh_academy_skipped_without_only(self):
        st = {"version": school.VERSION, "schools": {}, "grades": {}, "career": {}, "achieve": {}, "sgg_done": {},
              "errors": [], "updated_at": None, "academy": {"at": time.time(), "by_sgg": {}}}
        with mock.patch.object(school, "_open", Fake()) as f, mock.patch.object(school, "_sgg_codes", return_value=[]):
            school.update(KEYS, st)
        self.assertEqual(f.urls, [])

    def test_keys_never_in_state(self):
        st, _ = run_update(si={("0", "03"): school.Transient("HTTP 500")}, neis={("B10", "1"): school.Transient("x")})
        blob = json.dumps(st, ensure_ascii=False)
        self.assertNotIn("SECRET", blob)

    def test_real_open_failure_does_not_leak_key_into_errors(self):
        url_err = school.urllib.error.URLError("boom")
        with mock.patch.object(school.urllib.request, "urlopen", side_effect=url_err),                 mock.patch.object(school.time, "sleep"):
            st = school.update(KEYS, None, only=["11680"])
        self.assertTrue(st["errors"])
        self.assertNotIn("SECRET", json.dumps(st, ensure_ascii=False))

    def test_cache_roundtrip(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d, mock.patch.object(school, "CACHE", Path(d) / "c" / "school.json"):
            self.assertIsNone(school.load_cache())
            school.save_cache({"version": 1, "x": "한"})
            self.assertEqual(school.load_cache()["x"], "한")


CAREER_CSV = ("# 주석 줄\n"
              "code,year,knd,grad,sci,flang,auto\n"
              "S010000698,2026,03,293,0,8,19\n"
              "S000003540,2026,04,143,,,\n"
              "S000000001,2026,03,0,0,0,0\n")


class CareerTest(unittest.TestCase):
    def _file(self, d, text=CAREER_CSV):
        p = Path(d) / "career.csv"
        p.write_text(text, encoding="utf-8", newline="\n")
        return p

    def test_career_from_file(self):
        with tempfile.TemporaryDirectory() as d:
            c = school.load_career(self._file(d))
        self.assertEqual(c["S010000698-03"], {"code": "S010000698", "y": 2026, "grad": 293, "sci": 0, "flang": 8, "auto": 19})
        self.assertEqual(c["S000003540-04"], {"code": "S000003540", "y": 2026, "grad": 143, "sci": None, "flang": None, "auto": None})

    def test_zero_graduates_kept(self):
        with tempfile.TemporaryDirectory() as d:
            c = school.load_career(self._file(d))
        self.assertEqual(c["S000000001-03"]["grad"], 0)

    def test_shared_code_kept_per_kind(self):          # 중·고 병설: 학교코드가 같아도 종류별로 둘 다
        text = CAREER_CSV + "S010000698,2026,04,100,,,\n"
        with tempfile.TemporaryDirectory() as d:
            c = school.load_career(self._file(d, text))
        self.assertEqual(c["S010000698-03"]["flang"], 8)
        self.assertEqual(c["S010000698-04"]["grad"], 100)
        self.assertIsNone(c["S010000698-04"]["sci"])

    def test_update_fills_career(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._file(d)
            with mock.patch.object(school, "CAREER", p):
                st, _ = run_update()
        self.assertEqual(st["career"]["S010000698-03"]["flang"], 8)
        self.assertNotIn("진로 파일 없음", st["errors"])

    def test_update_missing_file_keeps_career(self):
        old = {"S1": {"y": 2025, "grad": 1, "sci": 0, "flang": 0, "auto": 0}}
        st0 = school.empty_state()
        st0["career"] = old
        with tempfile.TemporaryDirectory() as d, mock.patch.object(school, "CAREER", Path(d) / "none.csv"):
            st, _ = run_update(state=st0)
        self.assertEqual(st["career"], old)
        self.assertEqual(st["errors"].count("진로 파일 없음"), 1)


CODES = {"11680": "서울특별시 강남구", "27260": "대구광역시 수성구", "27110": "대구광역시 중구",
         "12300": "전남광주통합특별시 북구", "12710": "전남광주통합특별시 담양군",
         "41111": "경기도 수원시 장안구"}
DONG = {"2726010100": "범어동"}


def srec(code, name, knd, sgg, dong="2726010100"):
    return {"code": code, "name": name, "knd": knd, "sgg": sgg, "dong": dong, "fond": "공립", "coedu": "남여공학",
            "lat": 1.0, "lng": 2.0}


def out_state():
    st = school.empty_state()
    st["sgg_done"] = {"27260": 1, "11680": 1, "27110": 1, "12300": 1, "12710": 1}
    st["schools"] = {
        "A-02": srec("A", "범어초등학교", "초", "27260"),
        "B-03": srec("B", "병설중", "중", "27260"),
        "B-04": srec("B", "병설고", "고", "27260"),
        "C-04": srec("C", "중앙고등학교", "고", "11680", "1168010600"),
        "D-04": srec("D", "중앙고등학교", "고", "27110", "9999999999"),
        "E-04": srec("E", "광주고", "고", "12300"),
        "F-04": srec("F", "담양고", "고", "12710"),
        "P-04": srec("P", "수원고", "고", "41111"),
    }
    st["grades"] = {"A-02": {"y": 2026, "code": "A", "s": [100, 110, 188, 160, 170, 150], "per_class": 21.4}}
    st["career"] = {"B-03": {"code": "B", "y": 2025, "grad": 0, "sci": 0, "flang": 0, "auto": 0},
                    "B-04": {"code": "B", "y": 2025, "grad": 200, "sci": None, "flang": None, "auto": None},
                    "E-04": {"code": "E", "y": 2024, "grad": 50, "sci": None, "flang": None, "auto": None}}
    st["academy"] = {"at": 5, "by_sgg": {"27260": {"2726010100": 5, "2726099999": 2, "?": 1},
                                         "41111": {"4111110100": 9}}}
    return st


def run_output(st, snu_rows=(), grade3=None, achieve=None):
    with mock.patch.object(school.molit, "load_codes", return_value=CODES), \
         mock.patch.object(school, "load_achieve", return_value=dict(achieve or {})), \
         mock.patch.object(school, "load_dong_index", return_value=({}, DONG)), \
         mock.patch.object(school, "load_snu_med", return_value=list(snu_rows)), \
         mock.patch.object(school, "load_grade3", return_value=dict(grade3 or {})):
        return school.output(st)


def srow(year, sido, name, snu, med, code=""):
    return {"year": year, "sido": sido, "school": name, "school_code": code, "snu": snu, "med": med}


class OutputTest(unittest.TestCase):
    def by_key(self, o):
        return {(s["code"], s["knd"]): s for s in o["schools"]}

    def test_output_growth_and_rate(self):
        o = run_output(out_state())
        a = self.by_key(o)[("A", "초")]
        self.assertIsNone(a["grow"])              # 3년 전(2023) 3학년 자료가 없으면 증감수 없음 (같은 해 6학년−3학년은 안 씀)
        self.assertEqual(a["students"], 878)
        self.assertEqual(a["g"], [100, 110, 188, 160, 170, 150])
        self.assertEqual(a["per_class"], 21.4)
        self.assertEqual(a["path"], "대구광역시/수성구")
        self.assertEqual(a["dong"], "범어동")
        self.assertIsNone(a["grad"])
        self.assertIsNone(a["tm"])
        b = self.by_key(o)[("B", "중")]
        self.assertEqual(b["tm"], 0)
        self.assertIsNone(b["tm_rate"])           # grad 0
        self.assertIsNone(b["g"])
        self.assertIsNone(b["grow"])
        self.assertIsNone(b["students"])
        self.assertEqual(o["meta"]["grade_year"], 2026)
        self.assertEqual(o["meta"]["career_year"], 2025)
        self.assertIsNone(o["meta"]["achieve_term"])
        self.assertEqual(o["meta"]["academy_at"], 5)

    def test_tm_rate_and_unknown_dong(self):
        st = out_state()
        st["career"]["B-03"] = {"code": "B", "y": 2025, "grad": 200, "sci": 3, "flang": 4, "auto": 2}
        o = run_output(st)
        self.assertEqual(self.by_key(o)[("B", "중")]["tm_rate"], 4.5)
        self.assertEqual(self.by_key(o)[("D", "고")]["dong"], "?")
        self.assertIsNone(self.by_key(o)[("B", "고")]["tm"])   # 고는 tm 없음

    def test_achieve_by_composite_key(self):
        st = out_state()
        st["achieve"] = {"term": "2025", "raw": {}, "score": {"B-04": 77}}
        o = run_output(st)
        self.assertEqual(self.by_key(o)[("B", "고")]["achieve"], 77)
        self.assertIsNone(self.by_key(o)[("B", "중")]["achieve"])
        self.assertEqual(o["meta"]["achieve_term"], "2025")

    def test_achieve_avg_from_file(self):
        st = out_state()
        st["schools"]["S-03"] = srec("S", "작은중", "중", "27260")
        st["schools"]["G-03"] = srec("G", "큰중", "중", "27260")
        st["grades"]["S-03"] = {"y": 2026, "code": "S", "s": [30, 30, 29], "per_class": 10}   # 89명 < 90
        st["grades"]["G-03"] = {"y": 2026, "code": "G", "s": [30, 30, 30], "per_class": 10}   # 90명
        st["schools"]["T-03"] = srec("T", "졸업생적은중", "중", "27260")
        st["schools"]["U-03"] = srec("U", "모르는중", "중", "27260")
        st["career"]["T-03"] = {"code": "T", "y": 2025, "grad": 29, "sci": 0, "flang": 0, "auto": 0}   # 학년당 30명 미만
        st["career"]["B-03"] = {"code": "B", "y": 2025, "grad": 30, "sci": 0, "flang": 0, "auto": 0}
        o = run_output(st, achieve={"B-03": {"y": 2025, "avg": 78.5}, "S-03": {"y": 2025, "avg": 94.7},
                                    "G-03": {"y": 2025, "avg": 70.1}, "T-03": {"y": 2025, "avg": 90.0},
                                    "U-03": {"y": 2025, "avg": 71.0}})
        k = self.by_key(o)
        self.assertEqual(k[("B", "중")]["achieve"], 78.5)    # 졸업생 30명
        self.assertIsNone(k[("T", "중")]["achieve"])         # 졸업생 29명 → '-'
        self.assertEqual(k[("U", "중")]["achieve"], 71.0)    # 학생 수를 모르면 그대로
        self.assertIsNone(k[("S", "중")]["achieve"])         # 작은 학교는 '-'
        self.assertEqual(k[("G", "중")]["achieve"], 70.1)
        self.assertIsNone(k[("B", "고")]["achieve"])         # 고등학교는 자료 없음
        self.assertEqual(o["meta"]["achieve_term"], "2025")
        self.assertTrue(o["meta"]["achieve_avg"])

    def test_load_achieve(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.csv"
            f.write_text("# 주석\ncode,year,kor,eng,math,avg\nS1,2025,80.7,80.6,84.6,82.0\n깨진줄\n", encoding="utf-8")
            self.assertEqual(school.load_achieve(f), {"S1-03": {"y": 2025, "avg": 82.0}})
            self.assertEqual(school.load_achieve(Path(d) / "없음.csv"), {})

    def test_pending_sgg_excluded(self):
        o = run_output(out_state())
        self.assertNotIn("P", {s["code"] for s in o["schools"]})
        self.assertEqual(o["pending"], ["경기도/수원시/장안구"])
        self.assertNotIn("경기도/수원시/장안구", o["academy"])

    def test_snu_same_name_other_sido(self):
        o = run_output(out_state(), [srow(2026, "대구", "중앙고등학교", 12, 30)])
        m = self.by_key(o)
        self.assertEqual((m[("D", "고")]["snu"], m[("D", "고")]["med"]), (12, 30))
        self.assertIsNone(m[("C", "고")]["snu"])
        self.assertEqual(o["meta"]["unmatched"], [])
        self.assertEqual(o["meta"]["snu_year"], 2026)

    def test_snu_unmatched_listed(self):
        o = run_output(out_state(), [srow(2026, "대구", "없는고등학교", 1, 2)])
        self.assertEqual(o["meta"]["unmatched"], ["대구 없는고등학교"])

    def test_snu_matched_by_code(self):
        rows = [srow(2026, "대구", "중앙고등학교", 5, 6), srow(2026, "", "아무이름", 9, 9, code="C")]
        o = run_output(out_state(), rows)
        m = self.by_key(o)
        self.assertEqual(m[("D", "고")]["snu"], 5)
        self.assertEqual(m[("C", "고")]["snu"], 9)      # school_code로 맞춤

    def test_snu_only_newest_year_rows(self):           # R20: 여러 해가 섞이지 않게 가장 최근 연도 줄만
        rows = [srow(2024, "대구광역시", "중앙고등학교", 1, 1), srow(2026, "대구", "중앙고등학교", 5, 6),
                srow(2025, "", "아무이름", 9, 9, code="C"),          # 옛 연도에만 있는 학교 → 숫자 없음
                srow(2025, "광주", "광주고", None, 4),                 # 옛 연도 줄은 못 맞춘 목록에도 안 나옴
                srow(2025, "대구", "없는고등학교", 1, 1),
                srow(2026, "광주", "광주고", 2, 3)]
        o = run_output(out_state(), rows)
        m = self.by_key(o)
        self.assertEqual((m[("D", "고")]["snu"], m[("D", "고")]["med"]), (5, 6))
        self.assertEqual((m[("E", "고")]["snu"], m[("E", "고")]["med"]), (2, 3))
        self.assertEqual((m[("C", "고")]["snu"], m[("C", "고")]["med"]), (None, None))
        self.assertEqual(sum((s["snu"] or 0) + (s["med"] or 0) for s in o["schools"]), 5 + 6 + 2 + 3)
        self.assertEqual(o["meta"]["snu_year"], 2026)
        self.assertEqual(o["meta"]["unmatched"], [])

    def test_shared_code_two_schools_snu_only_high(self):
        o = run_output(out_state(), [srow(2026, "대구", "병설중", 3, 3, code="B")])
        m = self.by_key(o)
        self.assertEqual(m[("B", "고")]["snu"], 3)
        self.assertIsNone(m[("B", "중")]["snu"])
        self.assertIsNone(m[("B", "중")]["med"])
        self.assertEqual(sum(1 for s in o["schools"] if s["code"] == "B"), 2)
        self.assertIsNone(m[("A", "초")]["snu"])

    def test_sido_short_full_and_gwangju_merger(self):
        rows = [srow(2026, "광주", "광주고", 1, 2), srow(2026, "전라남도", "담양고", 3, 4),
                srow(2026, "서울특별시", "중앙고등학교", 7, 8), srow(2026, "경기", "수원고", 5, 5),
                srow(2026, "전남", "광주고", 1, 1)]
        o = run_output(out_state(), rows)
        m = self.by_key(o)
        self.assertEqual(m[("E", "고")]["snu"], 1)
        self.assertEqual(m[("F", "고")]["snu"], 3)
        self.assertEqual(m[("C", "고")]["snu"], 7)
        self.assertEqual(o["meta"]["unmatched"], ["전남 광주고"])   # 광주고는 광주, 전남엔 없음

    def test_snu_year_is_newest_year_in_file(self):     # R20: 최근 연도 줄이 하나도 안 맞아도 연도는 그 해, 옛 해는 안 씀
        rows = [srow(2025, "대구", "중앙고등학교", 1, 1), srow(2027, "대구", "없는고등학교", 1, 1)]
        o = run_output(out_state(), rows)
        self.assertEqual(o["meta"]["snu_year"], 2027)
        self.assertTrue(all(s["snu"] is None for s in o["schools"]))
        self.assertEqual(o["meta"]["unmatched"], ["대구 없는고등학교"])

    def test_snu_year_ignores_bad_lines(self):
        rows = [srow(2026, "대구", "중앙고등학교", 1, 1), {"bad": "경북고"}]
        o = run_output(out_state(), rows)
        self.assertEqual(o["meta"]["snu_year"], 2026)
        self.assertEqual(o["meta"]["unmatched"], ["경북고 (줄 형식 오류)"])

    def test_snu_ambiguous_same_name_same_sido(self):
        st = out_state()
        st["schools"]["G-04"] = srec("G", "중앙고등학교", "고", "27260")   # 대구에 중앙고 2곳 (중구·수성구)
        o = run_output(st, [srow(2026, "대구", "중앙고등학교", 5, 6)])
        self.assertTrue(all(s["snu"] is None for s in o["schools"]))
        self.assertEqual(o["meta"]["unmatched"], ["대구 중앙고등학교 (같은 이름 2곳, school_code 필요)"])

    def test_load_snu_med_bad_line_reported(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.csv"
            p.write_text("year,sido,school,school_code,snu,med,source\n20x6,대구,경북고,,10,20,기사\n2026,대구,대구고,,열,2,\n",
                         encoding="utf-8")
            rows = school.load_snu_med(p)
        with mock.patch.object(school.molit, "load_codes", return_value=CODES):
            _, un = school.match_snu_med(rows, {})
        self.assertEqual(un, ["경북고 (줄 형식 오류)", "대구고 (줄 형식 오류)"])

    def test_academy_by_path(self):
        o = run_output(out_state())
        self.assertEqual(o["academy"], {"대구광역시/수성구": {"범어동": 5, "?": 3}})

    def test_load_snu_med_skips_comments(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.csv"
            p.write_text("year,sido,school,school_code,snu,med,source\n# 주석\n2026,대구,경북고,,10,20,기사\n",
                         encoding="utf-8")
            rows = school.load_snu_med(p)
        self.assertEqual(rows, [{"year": 2026, "sido": "대구", "school": "경북고", "school_code": "", "snu": 10, "med": 20}])
        self.assertEqual(run_output(school.empty_state())["meta"]["snu_year"], None)

    def test_load_snu_med_excel_cp949(self):            # 엑셀에서 저장하면 cp949
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.csv"
            p.write_bytes("year,sido,school,school_code,snu,med,source\r\n2026,대구,경북고,,10,20,기사\r\n".encode("cp949"))
            rows = school.load_snu_med(p)
        self.assertEqual(rows, [{"year": 2026, "sido": "대구", "school": "경북고", "school_code": "", "snu": 10, "med": 20}])

    def test_snu_med_unreadable_bytes_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.csv"
            p.write_bytes(b"year,sido,school\n2026,\xff\xfe\xff,\x80\x80\n")
            self.assertEqual(school.load_snu_med(p), [{"error": school.SNU_FORMAT_ERROR}])
            with mock.patch.object(school, "SNU_MED", p), \
                 mock.patch.object(school.molit, "load_codes", return_value=CODES), \
                 mock.patch.object(school, "load_dong_index", return_value=({}, DONG)):
                o = school.output(out_state())
        self.assertEqual(o["meta"]["unmatched"], ["snu_med.csv 글자 형식 오류 (UTF-8로 저장해 주세요)"])
        self.assertIsNone(o["meta"]["snu_year"])
        self.assertTrue(all(s["snu"] is None for s in o["schools"]))


class MainTest(unittest.TestCase):
    ENV = {"SCHOOLINFO_API_KEY": "SECRET-SI-1", "NEIS_API_KEY": "SECRET-NE-2"}

    def run_main(self, env, cfg=None, update=None, cache=None, fake=None):
        """fake를 주면 update는 진짜로 돌고 _open만 가짜 (시군구는 11680·27260 두 곳, 학원은 17개 교육청)."""
        import io
        from contextlib import ExitStack, redirect_stderr, redirect_stdout
        out, err = io.StringIO(), io.StringIO()
        with ExitStack() as stack:
            stack.enter_context(mock.patch.dict("os.environ", env, clear=True))
            stack.enter_context(mock.patch.object(school, "load_config_keys", return_value=cfg or {}))
            stack.enter_context(mock.patch.object(school, "load_cache", return_value=cache))
            sv = stack.enter_context(mock.patch.object(school, "save_cache"))
            stack.enter_context(mock.patch.object(school, "_sgg_codes", return_value=["11680", "27260"]))
            if fake:
                stack.enter_context(mock.patch.object(school, "_open", fake))
                up = None
            else:
                up_kw = {"side_effect": update} if update else {"return_value": school.empty_state()}
                up = stack.enter_context(mock.patch.object(school, "update", **up_kw))
            stack.enter_context(redirect_stdout(out))
            stack.enter_context(redirect_stderr(err))
            code = school.main()
        return code, up, sv, out.getvalue() + err.getvalue()

    @staticmethod
    def per_sgg(bad_sgg):
        """학교알리미: bad_sgg만 HTTP 403, 나머지 시군구는 학교 1곳. 나이스: 모두 학원 없음."""
        def fake(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
            if "schoolinfo" not in url:
                return json.dumps(NEIS_NONE).encode()
            if q["sggCode"] == bad_sgg:
                raise school.Transient("HTTP 403")
            if q["apiType"] == "0" and q["schulKndCode"] == "02":
                return json.dumps(si_ok([dict(SCHOOL_GN, SCHUL_CODE="T" + q["sggCode"])])).encode()
            return json.dumps(NO_DATA).encode()
        return fake

    def test_main_saves_partial_state_when_update_crashes(self):
        def crash(keys, state, **kw):     # 시군구 하나를 받은 뒤 예상 못 한 예외 (메시지에 키·주소)
            state["schools"]["S1-02"] = {"sgg": "11680"}
            state["sgg_done"]["11680"] = 1
            raise RuntimeError("boom https://x.test/?apiKey=SECRET-SI-1")
        old = dict(school.empty_state(), sgg_done={"27260": 1})
        code, up, sv, text = self.run_main(self.ENV, update=crash, cache=old)
        self.assertEqual(code, 1)
        sv.assert_called_once()
        saved = sv.call_args.args[0]
        self.assertEqual(saved["sgg_done"], {"27260": 1, "11680": 1})
        self.assertIn("S1-02", saved["schools"])
        self.assertIn("받기가 중간에 멈춤 (RuntimeError)", saved["errors"])
        self.assertNotIn("SECRET", text)
        self.assertNotIn("SECRET", json.dumps(saved))

    def test_main_prints_first_20_errors(self):
        def all_fail(keys, state, **kw):
            state["errors"] = [f"{s}: HTTP 403" for s in range(25)]
            state["last_run"] = {"sgg_tried": 25, "sgg_ok": 0, "academy_tried": False, "academy_ok": False}
            return state
        code, _, sv, text = self.run_main(self.ENV, update=all_fail)
        self.assertEqual(code, 1)
        sv.assert_called_once()
        self.assertIn("오류 25건", text)
        self.assertIn("19: HTTP 403", text)
        self.assertNotIn("20: HTTP 403", text)     # 처음 20건만

    def test_main_fails_when_schoolinfo_all_fail_even_if_academies_ok(self):   # R22: 한쪽만 막혀도 알림
        code, _, sv, text = self.run_main(self.ENV, fake=Fake(si={("0", "02"): school.Transient("HTTP 403")}))
        self.assertEqual(code, 1)
        saved = sv.call_args.args[0]
        self.assertEqual(saved["sgg_done"], {})
        self.assertTrue(saved["last_run"]["academy_ok"])
        self.assertIn("11680: HTTP 403", text)
        self.assertIn("학교알리미에서 시군구를 하나도 받지 못했습니다", text)
        self.assertNotIn("SECRET", text)

    def test_main_fails_when_academies_fail_even_if_schools_ok(self):
        code, _, sv, text = self.run_main(self.ENV, fake=Fake(neis={("B10", "1"): school.Transient("HTTP 500")}))
        self.assertEqual(code, 1)
        saved = sv.call_args.args[0]
        self.assertEqual(sorted(saved["sgg_done"]), ["11680", "27260"])
        self.assertIn("학원 B10: HTTP 500", text)
        self.assertIn("나이스 학원을 다 받지 못했습니다", text)
        self.assertNotIn("학교알리미에서", text)

    def test_main_ok_when_some_sgg_fail(self):
        code, _, sv, text = self.run_main(self.ENV, fake=self.per_sgg("11680"))
        self.assertEqual(code, 0)
        self.assertEqual(list(sv.call_args.args[0]["sgg_done"]), ["27260"])
        self.assertIn("오류 1건", text)
        self.assertIn("11680: HTTP 403", text)
        self.assertNotIn("실패", text)

    def test_main_ok_when_nothing_due(self):
        now = int(time.time())
        fresh = dict(school.empty_state(), sgg_done={"11680": now, "27260": now}, academy={"at": now, "by_sgg": {}})
        fake = Fake()
        code, _, _, text = self.run_main(self.ENV, fake=fake, cache=fresh)
        self.assertEqual(code, 0)
        self.assertEqual(fake.urls, [])
        self.assertNotIn("오류", text)

    def test_main_uses_env_keys(self):
        code, up, sv, text = self.run_main({"SCHOOLINFO_API_KEY": "SECRET-SI-1", "NEIS_API_KEY": "SECRET-NE-2",
                                            "SCHOOL_ONLY": "27260, 12330"})
        self.assertEqual(code, 0)
        keys = up.call_args.args[0]
        self.assertEqual(keys, {"schoolinfo_api_key": "SECRET-SI-1", "neis_api_key": "SECRET-NE-2"})
        self.assertEqual(up.call_args.kwargs["only"], ["27260", "12330"])
        sv.assert_called_once()
        self.assertNotIn("SECRET-SI-1", text)
        self.assertNotIn("SECRET-NE-2", text)
        self.assertIn("시군구", text)

    def test_main_falls_back_to_config(self):
        code, up, _, _ = self.run_main({}, {"schoolinfo_api_key": "a", "neis_api_key": "b"})
        self.assertEqual(code, 0)
        self.assertEqual(up.call_args.args[0], {"schoolinfo_api_key": "a", "neis_api_key": "b"})
        self.assertIsNone(up.call_args.kwargs["only"])

    def test_main_missing_key_fails_without_update(self):
        code, up, sv, text = self.run_main({"NEIS_API_KEY": "SECRET-NE-2"})
        self.assertNotEqual(code, 0)
        up.assert_not_called()
        sv.assert_not_called()
        self.assertNotIn("SECRET-NE-2", text)
        self.assertIn("SCHOOLINFO_API_KEY", text)


class BuildTest(unittest.TestCase):
    def test_school_failure_does_not_block_build(self):   # 학군이 실패해도 다른 탭 배포는 그대로
        import io
        import os
        from contextlib import redirect_stdout
        import build
        live = {"errors": [], "mode": "live", "series": {}, "updated_at": "t"}
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, mock.patch.dict("os.environ"), \
             mock.patch.object(build, "OUT", Path(d) / "site"), \
             mock.patch.object(build, "load_keys", return_value={"ecos_api_key": "e", "fred_api_key": "f", "kosis_api_key": ""}), \
             mock.patch.object(build.dataset, "load_cache", return_value=None), \
             mock.patch.object(build.dataset, "collect", return_value={}), \
             mock.patch.object(build.dataset, "build", return_value=live), \
             mock.patch.object(build.kb, "load_cache", return_value=None), \
             mock.patch.object(build.kb, "fetch", return_value={"source_file": "x", "regions": {}}), \
             mock.patch.object(build.molit, "load_cache", return_value=None), \
             mock.patch.object(build.permits, "load_cache", return_value=None), \
             mock.patch.object(build.school, "load_cache", return_value={"version": 2}), \
             mock.patch.object(build.unsold, "fetch", return_value={"sido": {}, "errors": {}}), \
             mock.patch.object(build.school, "output", side_effect=UnicodeDecodeError("cp949", b"\xff", 0, 1, "x")), \
             redirect_stdout(out):
            for k in ("GITHUB_ACTIONS", "PREV_CACHE_URL", "PREV_KB_URL"):
                os.environ.pop(k, None)
            code = build.main()
            site = Path(d) / "site"
            files = {p.name for p in site.iterdir()}
        self.assertEqual(code, 0)
        self.assertIn("kb.json", files)
        self.assertIn("data.json", files)
        self.assertNotIn("school.json", files)
        self.assertIn("[학군 실패]", out.getvalue())
        self.assertIn("완료", out.getvalue())


class ProgressTest(unittest.TestCase):
    def test_progress_line(self):
        st = school.empty_state()
        st["sgg_done"] = {"27260": 1, "12330": 1}
        st["schools"] = {"a-02": {}, "b-03": {}, "c-04": {}}
        st["academy"] = {"by_sgg": {"27260": {"2726010100": 5, "?": 2}}}
        with mock.patch.object(school, "_sgg_codes", return_value=["27260", "12330", "11680"]):
            line = school.progress(st)
        self.assertIn("시군구 2/3", line)
        self.assertIn("학교 3곳", line)
        self.assertIn("학원 7곳", line)


if __name__ == "__main__":
    unittest.main()
