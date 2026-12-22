"""지하철 노선 자료(static/subway.json)와 만드는 도구 — 인터넷 없이."""
import json
import unittest

import make_subway as ms


class SubwayTest(unittest.TestCase):
    def test_file(self):
        d = json.loads(ms.OUT.read_text(encoding="utf-8"))
        names = [x["n"] for x in d["lines"]]
        for n in ("1호선", "9호선", "신분당선", "부산 1호선", "대구 3호선", "대전 1호선", "광주 1호선", "인천2호선"):
            self.assertIn(n, names)
        self.assertTrue(all(x["c"].startswith("#") and x["p"] for x in d["lines"]))
        for n, x, y, ls in d["stations"]:
            self.assertTrue(n.endswith("역") and 126 < x < 130 and 34.5 < y < 38.5 and all(i < len(names) for i in ls), n)
        self.assertEqual(sum(names.index("대구 3호선") in s[3] for s in d["stations"]), 30)

    def test_line_names(self):
        self.assertEqual(ms.line_name({"ref": "3", "network": "대구도시철도"}), "대구 3호선")
        self.assertEqual(ms.line_name({"ref": "3", "network": "수도권 전철"}), "3호선")
        self.assertEqual(ms.line_name({"ref": "202"}), "")

    def test_join_and_simplify(self):
        self.assertEqual(ms.join([[(0, 0), (1, 0)], [(2, 0), (1, 0)]]), [[(0, 0), (1, 0), (2, 0)]])
        self.assertEqual(ms.simplify([(127, 37), (127.001, 37), (127.002, 37)]), [(127, 37), (127.002, 37)])


class PlacesTest(unittest.TestCase):
    def test_file(self):
        import make_places as mp
        d = json.loads(mp.OUT.read_text(encoding="utf-8"))
        self.assertGreater(len(d["apt"]), 20000)
        self.assertIn("수성구", [x[0] for x in d["gu"]])
        self.assertIn("범어동", [x[0] for x in d["dong"]])

    def test_building_numbers_are_not_names(self):
        import make_places as mp
        def e(n, lon=128.6, use=None):
            return {"tags": {"name": n, **({"landuse": use} if use else {})}, "lon": lon, "lat": 35.86}
        raw = [e("101동"), e("103"), e("A동"), e("한빛마을 102동"), e("한빛마을 107", 128.6015), e("한빛마을아파트", 128.601, "residential"), e("한빛마을아파트", 128.7)]
        self.assertEqual([x[:2] for x in mp.apartments(raw)], [["한빛마을", 128.601], ["한빛마을", 128.7]])
