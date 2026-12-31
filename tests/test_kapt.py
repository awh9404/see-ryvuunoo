import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import kapt
import portal


def ok_body(item):
    return json.dumps({"response": {"header": {"resultCode": "00"}, "body": {"item": item}}})


class ParseTest(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(kapt.parse(ok_body({"kaptCode": "A1"}))["item"]["kaptCode"], "A1")

    def test_server_hiccup_is_transient(self):
        body = json.dumps({"OpenAPI_ServiceResponse": {"cmmMsgHeader": {"errMsg": "HTTP_ERROR", "returnReasonCode": "04"}}})
        with self.assertRaises(kapt.Transient):
            kapt.parse(body)

    def test_daily_limit(self):
        body = "<OpenAPI_ServiceResponse><errMsg>LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR</errMsg></OpenAPI_ServiceResponse>"
        with self.assertRaises(kapt.LimitReached):
            kapt.parse(body)


class CountTest(unittest.TestCase):
    def test_households_uses_ho_only_when_da_empty(self):
        self.assertEqual(kapt.households({"da": 450, "ho": 546}), 450)   # 호수에 상가가 섞인 단지
        self.assertEqual(kapt.households({"da": 0, "ho": 4470}), 4470)   # 세대수 칸이 빈 대단지

    def test_households_counted_twice_in_source(self):
        h = lambda da, ho, *area: kapt.households({"da": da, "ho": ho, "area": list(area)})
        self.assertEqual(h(2240, 1120, 0, 1120, 1120, 0), 1120)    # 전주 효천 우미린: 같은 세대가 두 칸에
        self.assertEqual(h(1216, 608, 608, 540, 68, 0), 608)       # 세운센트럴2단지
        self.assertEqual(h(1665, 829, 836, 829, 0, 0), 836)        # 호수가 제일 큰 칸보다 조금 적으면 그 칸
        self.assertEqual(h(160, 13, 160, 0, 0, 0), 160)            # 호수 칸이 틀린 단지는 세대수 그대로
        self.assertEqual(h(297, 150, 297, 0, 0, 0), 297)           # 한 칸뿐이면 겹칠 수 없다
        self.assertEqual(h(700, 700, 300, 400, 0, 0), 700)
        self.assertEqual(h(0, 0, 47, 72, 4, 0), 123)               # 세대수·호수가 다 비면 평형 합
        self.assertEqual(kapt.households({"da": 1034, "ho": 1030}), 1034)   # 평형을 아직 안 받은 단지

    def test_areas_drops_repeated_bands(self):
        f = lambda da, ho, *area: kapt.areas({"da": da, "ho": ho, "area": list(area)})
        self.assertEqual(f(700, 700, 300, 400, 0, 0), [300, 400, 0, 0])        # 멀쩡한 단지는 그대로
        self.assertEqual(f(2240, 1120, 0, 1120, 1120, 0), [0, 1120, 0, 0])     # 작은 평형부터 세대수만큼만
        self.assertEqual(f(1434, 826, 218, 608, 608, 0), [218, 608, 0, 0])
        self.assertEqual(f(1216, 608, 608, 540, 68, 0), [608, 0, 0, 0])
        self.assertEqual(f(1120, 1120, 0, 1120, 1120, 0), [0, 1120, 0, 0])     # 세대수는 맞고 평형만 겹친 단지
        self.assertIsNone(f(1268, 1121, 913, 355, 0, 0))                       # 어떻게 해도 안 맞으면 쓰지 않는다
        self.assertIsNone(f(500, 500, 200, 0, 0, 0))                           # 평형이 일부만 있는 단지
        self.assertIsNone(f(500, 500, 0, 0, 0, 0))
        self.assertIsNone(kapt.areas({"da": 500, "ho": 500}))

    def test_monthly_rules(self):
        state = {"codes": {}, "info": {
            "A": {"bjd": "2626010800", "use": "20231129", "da": 0, "ho": 4470, "kind": "아파트", "sale": "혼합"},
            "B": {"bjd": "2626010800", "use": "20231105", "da": 100, "ho": 100, "kind": "주상복합", "sale": "임대"},
            "C": {"bjd": "2626010800", "use": "20231101", "da": 260, "ho": 260, "kind": "도시형 생활주택(아파트)", "sale": "임대"},
            "D": {"bjd": "2626010800", "use": "20231101", "da": 30, "ho": 30, "kind": "연립주택", "sale": "분양"},
            "E": {"bjd": "2611010100", "use": "20240102", "da": 50, "ho": 50, "kind": "아파트", "sale": "분양"},
        }}
        self.assertEqual(kapt.monthly(state), {"26260": {"2023-11": 4570}, "26110": {"2024-01": 50}})


class OutputTest(unittest.TestCase):
    NAMES = {"26350": "부산광역시 해운대구", "26290": "부산광역시 남구"}

    def state(self, info, codes=None):
        return {"codes": codes or {c: r["bjd"] for c, r in info.items()}, "info": info}

    def out(self, state, plan, today=date(2026, 12, 7)):
        with mock.patch.object(kapt, "load_names", return_value=self.NAMES):
            return kapt.output(state, plan, today=today)

    def test_sums_by_year_and_sido(self):
        s = self.state({
            "A": {"bjd": "2635010100", "use": "20230510", "da": 100, "ho": 100, "kind": "아파트", "name": "가"},
            "B": {"bjd": "2629010100", "use": "20231229", "da": 0, "ho": 2834, "kind": "아파트", "name": "나"},
        })
        o = self.out(s, [])["series"]
        i = 2023 - kapt.FROM_YEAR
        self.assertEqual(o["부산광역시/해운대구"]["actual"][i], 100)
        self.assertEqual(o["부산광역시"]["actual"][i], 2934)

    def test_hides_sgg_not_fully_downloaded(self):
        s = self.state({"A": {"bjd": "2635010100", "use": "20230510", "da": 100, "kind": "아파트", "name": "가"}},
                       codes={"A": "2635010100", "Z": "2629010100"})   # 남구 단지 Z는 아직 못 받음
        o = self.out(s, [])["series"]
        self.assertIn("부산광역시/해운대구", o)
        self.assertNotIn("부산광역시/남구", o)
        self.assertNotIn("부산광역시", o)    # 시·도 합계도 아직 안 냄

    def test_old_years_census_for_sido_and_fixed_kapt_sum(self):
        # 1986~94년 통계청(시·도만) + 1995~2004년 고정한 단지 합. 시·군·구는 1995년부터
        f = {"census_from": 1986, "census": {"부산광역시": list(range(1, 10))}, "kapt_from": 1995,
             "kapt": {"26350": [100] * 10, "26290": [10] * 10}}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "old.json"
            p.write_text(json.dumps(f), encoding="utf-8")
            o = kapt.load_old(self.NAMES, p)
            self.assertEqual(kapt.load_old(self.NAMES, Path(d) / "없음.json"), {})   # 파일이 없어도 나머지는 그대로
        self.assertEqual(o["부산광역시"], {"from": 1986, "n": list(range(1, 10)) + [110] * 10, "census_until": 1994})
        self.assertEqual(o["부산광역시/해운대구"], {"from": 1995, "n": [100] * 10})

    def test_old_years_split_new_sido_out_of_old_province(self):   # 울산은 1994년까지 경남에 들어 있었다: 떼어 주고 그만큼 뺀다
        names = {"31140": "울산광역시 남구", "48310": "경상남도 거제시"}
        f = {"census_from": 1986, "census": {"경상남도": [50] * 9}, "kapt_from": 1995, "kapt": {"31140": [7] * 10, "48310": [5] * 10},
             "split": {"울산광역시": {"in": "경상남도", "n": [20] * 9}}}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "old.json"
            p.write_text(json.dumps(f), encoding="utf-8")
            o = kapt.load_old(names, p)
        self.assertEqual(o["경상남도"], {"from": 1986, "n": [30] * 9 + [5] * 10, "census_until": 1994})
        self.assertEqual(o["울산광역시"], {"from": 1986, "n": [20] * 9 + [7] * 10})
        self.assertEqual(o["울산광역시/남구"]["from"], 1995)

    def test_old_file_covers_every_region(self):   # 행정구역 코드가 바뀌면 옛날 숫자가 말없이 빠진다
        f = json.loads((kapt.ROOT / "data" / "ipju_old.json").read_text(encoding="utf-8"))
        names = kapt.load_names()
        self.assertEqual(set(f["kapt"]) - set(names), set())
        o = kapt.load_old(names)
        self.assertEqual(set(f["census"]) - set(o), set())
        self.assertEqual({k for k in o if "/" not in k} - set(f["census"]), {"울산광역시", "세종특별자치시"})
        sido = [v for k, v in o.items() if "/" not in k]
        self.assertTrue(all(v["from"] == 1986 and min(v["n"]) >= 0 for v in sido))
        for i in range(9):   # 나눠도 전국 합계는 통계청 그대로
            self.assertEqual(sum(v["n"][i] for v in sido), sum(v[i] for v in f["census"].values()))
        self.assertTrue(all(o[k]["from"] + len(o[k]["n"]) == kapt.FROM_YEAR for k in o))
        self.assertEqual(sum(v[0] for v in f["census"].values()), 129720)   # 통계청 전국 1986년

    def test_ignores_complex_dropped_from_list(self):
        # 목록에서 빠진 옛 단지 코드(코드가 바뀐 단지 등)는 세지 않는다
        info = {"A": {"bjd": "2635010100", "use": "20230510", "da": 100, "kind": "아파트", "name": "가"},
                "OLD": {"bjd": "2635010100", "use": "20230510", "da": 100, "kind": "아파트", "name": "가"}}
        o = self.out(self.state(info, codes={"A": "2635010100"}), [])["series"]
        self.assertEqual(o["부산광역시/해운대구"]["actual"][2023 - kapt.FROM_YEAR], 100)

    def test_plan_address_uses_new_region_names(self):   # 2026 행정구역 개편 전 이름으로 적힌 예정 자료
        for old, new in {"광주광역시 광산구 산월동 산 22-0": "전남광주통합특별시 광산구 ", "전라남도 여수시 웅천동 1": "전남광주통합특별시 여수시 ",
                         "인천광역시 동구 송림동 31-3": "인천광역시 제물포구 ", "인천광역시 중구 사동 1": "인천광역시 제물포구 ",
                         "인천광역시 중구 운서동 1": "인천광역시 영종구 ", "인천광역시 서구 마전동 0-0": "인천광역시 검단구 ",
                         "인천광역시 서구 석남동 1": "인천광역시 서해구 ", "부산광역시 동구 범일동 1": "부산광역시 동구 "}.items():
            self.assertTrue(kapt.now_address(old).startswith(new), old)

    def test_every_planned_complex_finds_its_region(self):   # 하나라도 못 찾으면 예정 물량이 말없이 빠진다
        import csv
        names = [v + " " for v in kapt.load_names().values()]
        with (portal.DATA / "ipju_plan.csv").open(encoding="utf-8-sig") as f:
            lost = [r["주소"] for r in csv.DictReader(f) if not any(kapt.now_address(r["주소"]).startswith(v) for v in names)]
        self.assertEqual(lost, [])

    def test_plan_skips_complex_already_in_kapt(self):
        s = self.state({"A": {"bjd": "2635010100", "use": "20260929", "da": 1067, "ho": 1067, "kind": "아파트",
                              "name": "중흥S클래스 에코델타시티"}})
        plan = [
            {"sgg": "26350", "ym": "2026-11", "n": 1067, "name": "에코델타시티중흥S-클래스(16BL)"},   # 이미 승인 → 빼야 함
            {"sgg": "26350", "ym": "2026-12", "n": 2205, "name": "해링턴 마레"},
            {"sgg": "26350", "ym": "2027-03", "n": 500, "name": "새 단지"},
            {"sgg": "26350", "ym": "2026-05", "n": 300, "name": "오래된 예정"},   # 3달보다 지난 예정은 안 씀
        ]
        o = self.out(s, plan)
        d = o["series"]["부산광역시/해운대구"]
        i = 2026 - kapt.FROM_YEAR
        self.assertEqual((d["actual"][i], d["plan"][i]), (1067, 2205))
        self.assertEqual(d["plan"][i + 1], 500)
        self.assertEqual(o["plan_until"], "2027-03")

    def test_plan_keeps_other_complex_with_same_brand(self):
        # 지역·브랜드 이름만 같은 다른 단지를 '이미 입주'로 잘못 보고 빼면 안 된다 (2026-12-19 점검에서 찾음)
        s = self.state({"A": {"bjd": "2635010100", "use": "20261015", "da": 2451, "ho": 2451, "kind": "아파트",
                              "name": "힐스테이트메디알레아파트"},
                        "B": {"bjd": "2635010100", "use": "20261115", "da": 753, "ho": 753, "kind": "아파트",
                              "name": "평택화양동문디이스트"}})
        plan = [{"sgg": "26350", "ym": "2027-04", "n": 299, "name": "힐스테이트 DMC"},
                {"sgg": "26350", "ym": "2027-04", "n": 999, "name": "신영지웰 평택화양"}]
        d = self.out(s, plan)["series"]["부산광역시/해운대구"]
        self.assertEqual(d["plan"][2027 - kapt.FROM_YEAR], 1298)


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(kapt, "GAP_S", 0)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_resumes_only_missing(self):
        state = kapt.empty_state()
        state.update(list_at="2026-12-07", codes={"A": "1", "B": "2"},
                     info={"A": {"use": "20200101", "area": [0, 0, 0, 0]}})
        asked = []

        def fake_get(url, params, key):
            asked.append(params["kaptCode"])
            return {"item": {"kaptCode": params["kaptCode"], "kaptUsedate": "20210101", "kaptdaCnt": 10}}

        with mock.patch.object(kapt, "_get", fake_get):
            s = kapt.update("k", state, today=date(2026, 12, 8), log=lambda m: None)
        self.assertEqual(asked, ["B"])
        self.assertEqual(s["info"]["B"]["da"], 10)

    def test_stops_at_daily_limit(self):
        state = kapt.empty_state()
        state.update(list_at="2026-12-07", codes={c: "1" for c in "ABC"})
        calls = []

        def fake_get(url, params, key):
            calls.append(1)
            raise kapt.LimitReached("한도")

        with mock.patch.object(kapt, "_get", fake_get):
            kapt.update("k", state, today=date(2026, 12, 8), log=lambda m: None)
        self.assertEqual(len(calls), 1)

    def test_stops_after_failure_streak(self):
        state = kapt.empty_state()
        state.update(list_at="2026-12-07", codes={f"C{i}": "1" for i in range(50)})

        def fake_get(url, params, key):
            raise kapt.Transient("x")

        with mock.patch.object(kapt, "_get", fake_get):
            s = kapt.update("k", state, today=date(2026, 12, 8), log=lambda m: None)
        # 15개에서 멈추고, 서버 탓이므로 단지 실패 횟수는 되돌린다
        self.assertEqual(s["fail"], {})
        self.assertEqual(len(kapt.todo(s)), 50)

    def test_daily_limit_as_429_stops_at_once(self):
        # 하루 한도 초과가 429로 와도 '너무 빠름'으로 알고 기다리며 헛돌지 않고 바로 멈춘다
        import io
        import urllib.error
        body = json.dumps({"OpenAPI_ServiceResponse": {"cmmMsgHeader": {
            "errMsg": "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR", "returnReasonCode": "22"}}}).encode()
        calls = []

        def fake_open(url, timeout):
            calls.append(url)
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, io.BytesIO(body))

        with mock.patch("urllib.request.urlopen", fake_open), mock.patch.object(kapt.time, "sleep") as slept:
            with self.assertRaises(kapt.LimitReached):
                kapt._get(kapt.INFO_URL, {"kaptCode": "A"}, "k")
        self.assertEqual(len(calls), 1)
        slept.assert_not_called()

    def test_rate_429_still_retries(self):
        # 본문에 한도 문구가 없는 429(잠깐 너무 빨리 부름)는 쉬었다가 다시 부른다
        import io
        import urllib.error
        calls = []

        class R:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return ok_body({"kaptCode": "A"}).encode()

        def fake_open(url, timeout):
            calls.append(url)
            if len(calls) == 1:
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, io.BytesIO(b"API rate limit exceeded"))
            return R()

        with mock.patch("urllib.request.urlopen", fake_open), mock.patch.object(kapt.time, "sleep"):
            self.assertEqual(kapt._get(kapt.INFO_URL, {"kaptCode": "A"}, "k")["item"]["kaptCode"], "A")
        self.assertEqual(len(calls), 2)

    def test_gives_up_after_many_days(self):
        # 여러 날 계속 실패한 단지는 포기: 더 부르지 않고, 그 구는 '다 받음'으로 친다
        state = kapt.empty_state()
        state.update(list_at="2026-12-07", codes={"A": "2635010100", "B": "2635010100"},
                     info={"A": {"bjd": "2635010100", "area": [0, 0, 0, 0]}}, fail={"B": kapt.GIVE_UP})
        self.assertEqual(kapt.todo(state), [])
        self.assertIn("26350", kapt.complete_sgg(state))
        self.assertEqual(kapt.progress(state)["포기"], 1)
        self.assertEqual(kapt.progress(state)["남음"], 0)

    def test_list_failure_keeps_old_list(self):
        state = kapt.empty_state()
        state.update(list_at="2026-11-01", codes={"A": "1", "B": "1"}, info={})
        with mock.patch.object(kapt, "fetch_list", side_effect=kapt.LimitReached("한도")), \
                mock.patch.object(kapt, "_get", return_value={"item": {"kaptCode": "x"}}):
            s = kapt.update("k", state, today=date(2026, 12, 8), log=lambda m: None)
        self.assertEqual(set(s["codes"]), {"A", "B"})
        self.assertEqual(s["list_at"], "2026-11-01")   # 다음에 다시 받아 보게 날짜는 그대로
        self.assertEqual(set(s["info"]), {"A", "B"})

    def test_much_shorter_list_is_ignored(self):
        state = kapt.empty_state()
        state.update(list_at="2026-11-01", codes={f"C{i}": "1" for i in range(100)},
                     info={f"C{i}": {} for i in range(100)})
        with mock.patch.object(kapt, "fetch_list", return_value={"C1": "1"}), \
                mock.patch.object(kapt, "_get", side_effect=kapt.LimitReached("한도")):   # 실제 서버에 접속하지 않게
            s = kapt.update("k", state, today=date(2026, 12, 8), log=lambda m: None)
        self.assertEqual(len(s["codes"]), 100)

    def test_refreshes_old_list(self):
        state = kapt.empty_state()
        state.update(list_at="2026-11-01", codes={"A": "1"}, info={"A": {}})
        with mock.patch.object(kapt, "fetch_list", return_value={"A": "1", "N": "2"}), \
                mock.patch.object(kapt, "_get", return_value={"item": {"kaptCode": "N"}}):
            s = kapt.update("k", state, today=date(2026, 12, 8), log=lambda m: None)
        self.assertEqual(s["list_at"], "2026-12-08")
        self.assertIn("N", s["info"])


class AreaTest(unittest.TestCase):
    def state(self):
        return dict(kapt.empty_state(), list_at="2026-12-15",
                    codes={"부산": "2635010100", "대구옛": "2726010100", "대구새": "2726010100", "대구끝": "2726010100", "서울옛": "1111010100"},
                    info={"대구옛": {"name": "옛"}, "대구끝": {"area": [1, 0, 0, 0]}, "서울옛": {}})

    def test_daegu_area_first_then_missing(self):
        self.assertEqual(kapt.todo(self.state()), ["대구옛", "대구새", "부산", "서울옛"])   # 대구 → 입주물량 → 나머지 평형

    def test_area_missing_from_public_price_first(self):
        s = dict(kapt.empty_state(), codes={c: "1111010100" for c in "abcd"},
                 info={"a": {"kind": "아파트"}, "b": {"kind": "아파트"}, "c": {"kind": "연립주택"}})
        with mock.patch("gongsi.load", return_value={"a": [1, 0, 0, 0, 0]}):
            self.assertEqual(kapt.todo(s), ["d", "b", "a", "c"])   # 새 단지 → 공시가격에 없는 아파트 → 나머지

    def test_area_saved_and_old_info_kept_on_failure(self):
        item = {"item": {"kaptName": "새", "kaptMparea60": 3.0, "kaptMparea85": None, "kaptMparea136": "1"}}
        with mock.patch.object(kapt, "GAP_S", 0), \
             mock.patch.object(kapt, "_get", side_effect=[kapt.Transient("x"), item, kapt.LimitReached("한도")]):
            s = kapt.update("k", self.state(), today=date(2026, 12, 15), log=lambda *_: None)
        self.assertEqual(s["info"]["대구옛"], {"name": "옛"})
        self.assertEqual(s["fail"], {})                           # 이미 정보가 있는 단지는 실패로 세지 않음
        self.assertEqual(s["info"]["대구새"]["area"], [3, 0, 0, 1])

    def test_streak_of_area_refetch_does_not_crash(self):
        st = dict(kapt.empty_state(), list_at="2026-12-15", codes={str(i): "2726010100" for i in range(30)}, info={str(i): {} for i in range(30)})
        with mock.patch.object(kapt, "GAP_S", 0), mock.patch.object(kapt, "_get", side_effect=kapt.Transient("x")) as g:
            s = kapt.update("k", st, today=date(2026, 12, 15), log=lambda *_: None)
        self.assertEqual((g.call_count, s["fail"], len(s["info"])), (kapt.MAX_STREAK, {}, 30))


class MirrorTest(unittest.TestCase):
    def st(self, n):
        return {"version": kapt.VERSION, "codes": {}, "info": {str(i): {} for i in range(n)}, "fail": {}}

    def test_newer_only_when_not_behind(self):
        self.assertTrue(kapt.newer(self.st(5), self.st(5)))
        self.assertTrue(kapt.newer(self.st(6), self.st(5)))
        self.assertFalse(kapt.newer(self.st(4), self.st(5)))      # 내 PC가 더 많이 받았으면 그대로
        self.assertTrue(kapt.newer(self.st(1), None))             # 내 PC에 없으면 GitHub 것
        self.assertFalse(kapt.newer(None, self.st(1)))            # 못 받았으면 그대로
        self.assertFalse(kapt.newer({**self.st(9), "version": kapt.VERSION + 1}, self.st(1)))   # 형식이 다르면
        self.assertFalse(kapt.newer({"version": kapt.VERSION, "info": []}, None))


if __name__ == "__main__":
    unittest.main()
