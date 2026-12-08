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
    """_open 대신: URL을 모아 두고, 학교알리미는 (apiType, 종류), 나이스는 교육청 코드로 응답을 고른다."""

    def __init__(self, si=None, neis=None):
        self.si, self.neis, self.urls = si or {}, neis or {}, []

    def __call__(self, url):
        self.urls.append(url)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        if "schoolinfo" in url:
            r = self.si.get((q["apiType"], q["schulKndCode"]), NO_DATA)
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


if __name__ == "__main__":
    unittest.main()
