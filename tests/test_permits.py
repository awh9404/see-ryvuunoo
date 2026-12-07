import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import permits  # noqa: E402


def hs(day, hhld, block=" ", purps="공동주택"):
    return {"apprvDay": day, "totHhldCnt": hhld, "block": block, "purpsCdNm": purps}


def ap(day, hhld, bun="0001", ji="0000", purps="공동주택", gb="신축"):
    return {"archPmsDay": day, "hhldCnt": hhld, "platGbCd": "0", "bun": bun, "ji": ji,
            "mainPurpsCdNm": purps, "archGbCdNm": gb}


class PickYearlyTest(unittest.TestCase):
    def test_rules(self):
        recs = {
            "10100": {
                # 같은 날·같은 동 = 한 단지 (변경으로 두 번 잡힌 것, 세대 수는 큰 값), 30세대 미만·공동주택 아님은 뺌
                "h": permits.pick_hs([hs("20190911", 953), hs("20190911", 803), hs("20190531", 29),
                                      hs("20200101", 500, purps="단독주택"), hs(" ", 400)]),
                # 주택인허가와 같은 날·같은 동이면 뺌(중복), 같은 날·같은 대지는 한 건, 신축만
                "a": permits.pick_ap([ap("20190911", 953), ap("20191014", 200, bun="0166"), ap("20191014", 200, bun="0166"),
                                      ap("20191015", 24), ap("20200214", 142, gb="용도변경"), ap("20200811", 298, purps="업무시설")]),
            },
            "10200": {"h": permits.pick_hs([hs("20190911", 100)]), "a": []},   # 다른 동이면 같은 날이어도 따로
        }
        self.assertEqual(permits.yearly(recs), {2019: 953 + 200 + 100})

    def test_block_kept_apart(self):
        recs = {"10100": {"h": permits.pick_hs([hs("20210301", 700, "A1"), hs("20210301", 600, "A2")]), "a": []}}
        self.assertEqual(permits.yearly(recs), {2021: 1300})


CODES = {"41111": ["10100"], "41113": ["10100", "10200"], "27110": ["10100"]}
NAMES = {"41111": "경기도 수원시 장안구", "41113": "경기도 수원시 권선구", "27110": "대구광역시 중구"}


def ok(items, total=None):
    return json.dumps({"response": {"header": {"resultCode": "00"}, "body": {
        "items": {"item": items}, "totalCount": str(len(items) if total is None else total)}}}).encode()


class UpdateOutputTest(unittest.TestCase):
    def setUp(self):
        p1 = mock.patch.object(permits, "load_codes", return_value=CODES)
        p2 = mock.patch.object(permits, "load_names", return_value=NAMES)
        p3 = mock.patch.object(permits, "_throttle", lambda: None)
        for p in (p1, p2, p3):
            p.start()
            self.addCleanup(p.stop)

    def run_update(self, fake, state=None):
        with mock.patch.object(permits, "_open", side_effect=fake):
            return permits.update("k", state, max_calls=100, deadline_s=60, workers=1, log=lambda *_: None)

    def test_limit_stops(self):
        def fake(url):
            if "ArchPms" in url:
                return b"<OpenAPI_ServiceResponse><cmmMsgHeader><returnReasonCode>22</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>"
            return ok([])
        st = self.run_update(fake)
        self.assertEqual(len(st["done"]["h"]), 4)
        self.assertEqual(st["done"]["a"], {})
        self.assertTrue(any("22" in e for e in st["errors"]))

    def test_429_stops_only_that_api(self):
        # 건축인허가가 429(호출 한도 초과)로 거절하면 건축인허가만 멈추고, 주택인허가는 계속 받는다
        import io
        import urllib.error
        calls = {"a": 0}

        def fake_urlopen(url, timeout=None):
            if "ArchPms" in url:
                calls["a"] += 1
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, io.BytesIO(
                    b'{"OpenAPI_ServiceResponse":{"cmmMsgHeader":{"errMsg":"LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR"}}}'))
            return io.BytesIO(ok([]))

        with mock.patch.object(permits.urllib.request, "urlopen", side_effect=fake_urlopen), \
                mock.patch.object(permits.time, "sleep", lambda *_: None):
            st = permits.update("k", None, max_calls=100, deadline_s=60, workers=1, log=lambda *_: None)
        self.assertEqual(len(st["done"]["h"]), 4)
        self.assertEqual(st["done"]["a"], {})
        self.assertTrue(any("한도" in e for e in st["errors"]))
        self.assertEqual(calls["a"], 1)   # 하루 한도 초과는 본문을 보고 한 번에 멈춤

    def test_outage_stops_instead_of_spinning(self):
        # 서버 점검으로 응답이 없으면 연달아 FAIL_STREAK동 실패한 뒤 그 실행은 그만 (25분 내내 헛돌지 않게)
        import urllib.error
        calls = [0]

        def fake_urlopen(url, timeout=None):
            calls[0] += 1
            raise urllib.error.URLError("timed out")

        codes = {f"27{i:03d}": ["10100"] for i in range(60)}
        with mock.patch.object(permits, "load_codes", return_value=codes),                 mock.patch.object(permits.urllib.request, "urlopen", side_effect=fake_urlopen),                 mock.patch.object(permits.time, "sleep", lambda *_: None):
            st = permits.update("k", None, max_calls=1000, deadline_s=60, workers=1, log=lambda *_: None)
        self.assertEqual(st["done"], {"h": {}, "a": {}})
        self.assertEqual(sum("연달아 실패" in e for e in st["errors"]), 2)   # 두 API 모두 멈춤
        self.assertLessEqual(calls[0], 2 * permits.FAIL_STREAK * 3)        # 동마다 3번까지만

    def test_transient_skip(self):
        def fake(url):
            return b"" if "sigunguCd=27110" in url else ok([])
        st = self.run_update(fake)
        self.assertNotIn("27110-10100", st["done"]["h"])
        self.assertIn("41111-10100", st["done"]["h"])

    def test_paging(self):
        calls = []

        def fake(url):
            calls.append(url)
            if "HsPms" in url and "sigunguCd=27110" in url:
                return ok([hs("20220101", 300)] * 100, total=150) if "pageNo=1&" in url else ok([hs("20220102", 50)] * 50, total=150)
            return ok([])
        st = self.run_update(fake)
        self.assertEqual(permits.yearly({"10100": st["recs"]["27110-10100"]}), {2022: 350})

    def test_empty_middle_page_not_saved(self):
        # 150건이라는데 2쪽이 빈 채로 오면, 1쪽(100건)만 저장하지 않고 그 동을 다음에 다시 받는다
        def fake(url):
            if "HsPms" in url and "sigunguCd=27110" in url:
                return ok([hs("20220101", 300)] * 100, total=150) if "pageNo=1&" in url else ok([], total=150)
            return ok([])
        with mock.patch.object(permits.time, "sleep", lambda *_: None):
            st = self.run_update(fake)
        self.assertNotIn("27110-10100", st["done"]["h"])
        self.assertNotIn("27110-10100", st["recs"])
        self.assertIn("41111-10100", st["done"]["h"])   # 다른 동은 그대로

    def test_incomplete_sgg_hidden_and_city_sum(self):
        def fake(url):
            if "HsPms" in url and "sigunguCd=41111" in url:
                return ok([hs("20230105", 400)])
            if "HsPms" in url and "sigunguCd=41113" in url and "bjdongCd=10200" in url:
                return ok([hs("20230105", 100)])
            if "sigunguCd=27110" in url and "ArchPms" in url:
                return b""   # 대구 중구는 건축인허가를 아직 못 받음
            return ok([])
        st = self.run_update(fake)
        out = permits.output(st, year=2024)
        s = out["series"]
        self.assertEqual(s["경기도/수원시/장안구"], [2013, [0] * 10 + [400, 0]])
        self.assertEqual(s["경기도/수원시"], [2013, [0] * 10 + [500, 0]])
        self.assertNotIn("대구광역시/중구", s)
        self.assertNotIn("경기도", s)       # 시·도는 국토부 공식 통계를 쓴다
        self.assertEqual(out["progress"]["sgg_done"], 2)


if __name__ == "__main__":
    unittest.main()
