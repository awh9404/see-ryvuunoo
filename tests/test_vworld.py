"""브이월드 지도: 주소 만들기, 위치 고르기, 키가 새지 않는지 — 인터넷 없이."""
import json
import unittest
from unittest import mock

import unsold
import vworld


def _q(sido, sgg, dong, addr):
    return vworld.queries(sido, {"sgg": sgg, "dong": dong, "addr": addr})


class QueryTest(unittest.TestCase):
    def test_lot(self):
        self.assertEqual(_q("대구", "남구", "대명동", "대명동 1623-60 (나나바루아)"), [("PARCEL", "대구광역시 남구 대명동 1623-60")])
        self.assertEqual(_q("부산", "동구", "범일동", "330-226번지 (블랑써밋74)"), [("PARCEL", "부산광역시 동구 범일동 330-226")])

    def test_mountain_and_ri(self):
        self.assertEqual(_q("경남", "양산시", "물금읍", "물금읍 범어리 산 135-0 양산 더 포레스트 엠")[0][1], "경상남도 양산시 물금읍 범어리 산135-0")
        self.assertEqual(_q("울산", "울주군", "삼남읍 신화리", "1601-2번지 (울산역)")[0][1], "울산광역시 울주군 삼남읍 신화리 1601-2")

    def test_block_is_not_lot(self):
        self.assertEqual(_q("부산", "강서구", "강동동", "EDC 공동16블록 (중흥S클래스)"), [])

    def test_name_in_paren_is_not_eup(self):
        self.assertEqual(_q("부산", "부산진구", "전포동", "668-1 (서면 써밋 더뉴)")[0][1], "부산광역시 부산진구 전포동 668-1")


class AccuracyTest(unittest.TestCase):
    """점이 엉뚱한 곳에 찍히던 원인들 (2026-12-22)."""
    IT = {"sgg": "중구", "sgg_code": "27110", "bjd": "2711010100", "dong": "동인동1가", "addr": "동인동1가 211번지 일원", "name": "힐스테이트 동인"}

    def _run(self, it, answer):
        with mock.patch.object(vworld, "_json", side_effect=lambda url, **kw: answer(kw) or {"status": "NOT_FOUND"}):
            return vworld.locate("대구", it, "KEY")

    @staticmethod
    def _ok(text, x="128.6", y="35.87"):
        w = text.split()
        return {"status": "OK", "refined": {"text": text, "structure": {"level1": w[0], "level2": w[1]}}, "result": {"point": {"x": x, "y": y}}}

    def test_lot_glued_to_dong(self):
        self.assertEqual(_q("대구", "중구", "대봉동", "대봉동590-395번지 일원")[0][1], "대구광역시 중구 대봉동 590-395")
        self.assertEqual(_q("대구", "수성구", "파동", "파동118-119일원")[0][1], "대구광역시 수성구 파동 118-119")
        self.assertEqual(_q("대구", "북구", "칠성동2가", "칠성동2가 302-125번지")[0][1], "대구광역시 북구 칠성동2가 302-125")

    def test_answer_for_another_lot_is_not_trusted(self):
        r = self._run(self.IT, lambda kw: self._ok("대구광역시 중구 동인동3가 211-1") if kw.get("type") == "PARCEL" else None)
        self.assertIsNone(r)

    def test_model_house_and_other_dong_are_skipped(self):
        def place(title, parcel, x):
            return {"title": title, "address": {"parcel": parcel}, "point": {"x": x, "y": "35.87"}}
        items = [place("힐스테이트동인모델하우스", "대구광역시 중구 동인동1가 9", "128.1"), place("힐스테이트 동인", "대구광역시 중구 대봉동 9", "128.2"),
                 place("힐스테이트동인아파트/101동", "대구광역시 중구 동인동1가 200-1", "128.3")]
        r = self._run(self.IT, lambda kw: {"status": "OK", "result": {"items": items}} if kw.get("type") == "place" else None)
        self.assertEqual((r["by"], r["lng"]), ("name", 128.3))

    def test_kapt_address_first_but_not_for_guessed_name(self):
        it = {**self.IT, "now": ["대구광역시 중구 동인동1가 국채보상로 700", ""]}
        def answer(kw):
            if kw.get("type") == "ROAD":
                return self._ok("대구광역시 중구 국채보상로 700 (동인동1가)", "128.7")
            if kw.get("type") == "PARCEL":
                return self._ok("대구광역시 중구 동인동1가 211", "128.8")
        self.assertEqual(self._run(it, answer)["lng"], 128.7)
        self.assertEqual(self._run({**it, "name_src": "kapt"}, answer)["lng"], 128.8)

    def test_gone_lot_uses_nearest_lot(self):
        def f(pnu, x):
            return {"properties": {"pnu": pnu}, "geometry": {"coordinates": [[[[x, 35.8], [x, 35.8]]]]}}
        def answer(kw):
            if kw.get("attrFilter") == "pnu:like:271101010010210":
                return {"status": "OK", "result": {"featureCollection": {"features": [f("2711010100102100009", 128.9), f("2711010100102100001", 128.5)]}}}
        r = self._run(self.IT, answer)
        self.assertEqual((r["by"], r["lng"]), ("near", 128.5))


class LocateTest(unittest.TestCase):
    IT = {"sgg": "중구", "sgg_code": "27110", "dong": "사일동", "addr": "사일동 15-1번지", "name": "더샵 중앙로역센터폴"}

    def _run(self, answers):
        def fake(url, **kw):
            return answers.get(kw.get("type"), {"status": "NOT_FOUND"})
        with mock.patch.object(vworld, "_json", side_effect=fake):
            return vworld.locate("대구", self.IT, "KEY")

    def test_same_name_gu_in_other_city_is_rejected(self):
        ans = {"PARCEL": {"status": "OK", "refined": {"structure": {"level1": "서울특별시", "level2": "중구"}},
                          "result": {"point": {"x": "126.9", "y": "37.5"}}}}
        self.assertIsNone(self._run(ans))

    def test_order_lot_name_dong(self):
        dong = {"status": "OK", "result": {"items": [{"id": "27110115", "title": "대구광역시 중구 사일동", "point": {"x": "128.59", "y": "35.86"}}]}}
        self.assertEqual(self._run({"district": dong})["by"], "dong")
        place = {"status": "OK", "result": {"items": [{"address": {"parcel": "대구광역시 중구 사일동 15"}, "point": {"x": "128.6", "y": "35.87"}}]}}
        self.assertEqual(self._run({"district": dong, "place": place})["by"], "name")

    def test_hidden_rows_keep_order(self):
        with mock.patch.object(vworld, "locate", return_value={"lat": 1, "lng": 2, "by": "lot"}):
            r = vworld.locate_all("부산", [{"group": True}, {"addr": "x"}], "KEY")
        self.assertIsNone(r["points"][0])
        self.assertEqual(r["points"][1]["by"], "lot")

    def test_key_is_not_in_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("https://api/?key=SECRETKEY")):
            r = vworld.locate_all("대구", [self.IT], "SECRETKEY")
        self.assertTrue(r["error"])
        self.assertNotIn("SECRETKEY", json.dumps(r))


class NameFixTest(unittest.TestCase):
    def test_names(self):
        for addr, name in {
            "천안 아이파크 1단지 (성성5구역) (비공개요청)": "천안 아이파크 1단지",
            "양정동 산 117(양정동 1097) (양정문동지구 아이파크(1단지))": "양정문동지구 아이파크(1단지)",
            "302-197 (대구역SD아이프라임)": "대구역SD아이프라임",
            "경일리버뷰 황성동 800-50 외 2필지": "경일리버뷰",
            "기각리 379-10 외5필지": "", "수청2지구 RH-3블럭": "", "영천시 완산동 1436 B-1블럭": "",
        }.items():
            self.assertEqual(unsold.name_from_addr(addr), name, addr)

    def test_written_gu_wins(self):   # 삼덕동은 수성구, 삼덕동2가는 중구
        self.assertEqual(unsold.locate("대구", "중구", "삼덕동", "삼덕동2가 5번지")[1], "중구")

    def test_city_name_in_address(self):
        self.assertEqual(unsold.locate("강원", "원주시", "송정동", "송정동 1048 (강릉 우미 린)")[1], "강릉시")


class PlanTest(unittest.TestCase):
    """공개 사이트용: 물어볼 것을 적은 목록이 locate가 실제로 묻는 것과 같은지."""
    ITEMS = [
        {"sgg": "중구", "sgg_code": "27110", "bjd": "2711010100", "dong": "동인동1가", "addr": "동인동1가 211번지 일원", "name": "힐스테이트 동인"},
        {"sgg": "양산시", "sgg_code": "48330", "bjd": "", "dong": "물금읍 범어리", "addr": "물금읍 범어리 산 135-2", "name": "양산 더 포레스트 2차"},
        {"sgg": "남구", "sgg_code": "27200", "bjd": "2720010700", "dong": "대명동", "addr": "대명동 2-1", "name": "가나다라", "name_src": "kapt",
         "now": ["대구광역시 남구 대명로 11", "대구광역시 남구 대명동 3-"], "pub": "대구광역시 남구 대명동 9-4 일원"},
        {"sgg": "성남시 분당구", "sgg_code": "41135", "bjd": "", "dong": "정자동", "addr": "", "name": ""},
    ]

    def test_same_questions_as_locate(self):
        for it in self.ITEMS:
            asked = []

            def fake(url, **kw):
                kw.pop("key")
                asked.append((kw.get("type"), kw.get("address") or kw.get("query") or kw.get("attrFilter")))
                return {"status": "NOT_FOUND"}
            with mock.patch.object(vworld, "_json", side_effect=fake):
                self.assertIsNone(vworld.locate("대구", it, "KEY"))
            p = vworld.plan("대구", it)
            want = [tuple(a) for a in p["a"]] + [("place", n) for n in p["n"]]
            for near in p["near"]:
                want += [(None, f"pnu:like:{x}") for x, _ in near.get("pnu", [])] + [("PARCEL", a) for a in near.get("addr", [])]
            want += [("district", f"{' '.join(p['s'])} {u}") for u in p["u"]]
            self.assertEqual(list(dict.fromkeys(asked)), list(dict.fromkeys(want)), it["name"])

    def test_plans_file(self):
        hidden = {"sgg": "중구", "group": True, "dong": ""}
        got = vworld.plans({"checked_at": 1766.5, "sido": {"대구": {"items": [hidden, self.ITEMS[0]]}, "광주": {"items": []}}})
        self.assertEqual(set(got), {"대구".encode().hex() + ".json", "광주".encode().hex() + ".json"})
        d = got["대구".encode().hex() + ".json"]
        self.assertEqual((d["stamp"], d["plans"][0], len(d["plans"])), (1766.5, None, 2))
        self.assertNotIn("lat", json.dumps(got))
        self.assertIn("전남광주", got["광주".encode().hex() + ".json"]["alias"])

    def test_worker_has_no_key(self):
        from pathlib import Path
        js = (Path(vworld.__file__).parent / "worker" / "unsold-map.js").read_text(encoding="utf-8")
        self.assertIn("env.VWORLD_KEY", js)
        self.assertNotRegex(js, r"[0-9A-F]{8}-[0-9A-F]{4}-")


if __name__ == "__main__":
    unittest.main()
