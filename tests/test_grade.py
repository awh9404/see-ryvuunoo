import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import grade  # noqa: E402
import molit  # noqa: E402

TODAY = date(2026, 12, 15)


def xml(rows):
    items = "".join("<item>" + "".join(f"<{k}>{v}</{k}>" for k, v in r.items()) + "</item>" for r in rows)
    return (f"<response><header><resultCode>000</resultCode></header><body><items>{items}</items>"
            f"<totalCount>{len(rows)}</totalCount></body></response>").encode("utf-8")


class AdjustTest(unittest.TestCase):
    def test_user_examples(self):
        self.assertAlmostEqual(grade.adjust(4000, 3), 3125)
        self.assertAlmostEqual(grade.adjust(2000, 20), 2800)
        self.assertEqual(grade.adjust(3000, 10), 3000)

    def test_over_30_counts_as_30(self):
        self.assertEqual(grade.adjust(2000, 45), grade.adjust(2000, 30))


class FetchTest(unittest.TestCase):
    def test_prices_skip_cancelled_and_broken(self):
        ok = {"umdNm": "범어동", "dealAmount": "102,000", "excluUseAr": "84.5", "buildYear": "2016", "dealYear": "2026", "cdealType": " "}
        rows = [ok, {**ok, "cdealType": "O"}, {**ok, "buildYear": ""}, {**ok, "umdNm": ""}]
        with mock.patch.object(molit, "_open", return_value=xml(rows)):
            got = grade.fetch_prices("k", "27260", "202611")
        self.assertEqual(got, {"범어동": [[3000, 10]]})   # 102,000만 원 ÷ 34.0평

    def test_eup_myeon_not_split_by_ri(self):
        row = {"umdNm": "다사읍 세천리", "dealAmount": "102,000", "excluUseAr": "84.5", "buildYear": "2016", "dealYear": "2026"}
        with mock.patch.object(molit, "_open", return_value=xml([row])):
            self.assertEqual(list(grade.fetch_prices("k", "27710", "202611")), ["다사읍"])


class DongTest(unittest.TestCase):
    def test_median_then_24_months_then_short(self):
        months = {
            "202611": {"가동": [[3000, 10]] * 4 + [[9000, 10]], "나동": [[2000, 10]] * 3, "다동": [[1000, 10]]},
            "202503": {"가동": [[100, 10]] * 9, "나동": [[2200, 10]] * 3},   # 12개월 밖, 24개월 안
            "202401": {"다동": [[1000, 10]] * 9},                            # 24개월 밖
        }
        self.assertEqual(grade.dong_values(months, TODAY),
                         {"가동": [3000, 5, 12], "나동": [2100, 6, 24], "다동": [None, 1, 24]})

    def test_new_build_not_inflated(self):
        months = {"202611": {"신축동": [[4200, 0]] * 5, "구축동": [[3100, 15]] * 5}}
        v = grade.dong_values(months, TODAY)
        self.assertGreater(v["구축동"][0], v["신축동"][0])


class UpdateTest(unittest.TestCase):
    def test_fill_refresh_and_drop(self):
        calls, fail_once = [], [("27260", "202505")]

        def fake(key, code, ym):
            calls.append((code, ym))
            if (code, ym) in fail_once:
                fail_once.clear()
                raise ValueError("일시 오류")
            return {"범어동": [[3000, 10]]}
        with mock.patch.object(grade, "fetch_prices", side_effect=fake):
            st = grade.update("k", None, ["27260"], today=TODAY, log=lambda *_: None)
            self.assertEqual(len(calls), 25)                      # 24칸 + 실패한 칸만 한 번 더
            self.assertEqual(calls[-1], ("27260", "202505"))
            calls.clear()
            del st["prices"]["27260"]["202505"]
            self.assertIn("대구광역시/수성구", grade.output(st, TODAY)["pending"])   # 한 달이 비면 아직 안 보여준다
            st["prices"]["27260"]["202301"] = {}
            st = grade.update("k", st, ["27260"], today=TODAY, log=lambda *_: None)
        self.assertEqual(calls, [("27260", "202505")])            # 빠진 칸만 다시
        self.assertNotIn("202301", st["prices"]["27260"])
        self.assertEqual(grade.output(st, TODAY)["regions"], {"대구광역시/수성구": {"범어동": [3000, 12, 12]}})

    def test_scattered_failures_do_not_stop(self):
        n = [0]

        def flaky(key, code, ym):
            n[0] += 1
            if n[0] % 3:
                raise ValueError("끊김")
            return {}
        with mock.patch.object(grade, "fetch_prices", side_effect=flaky), mock.patch.object(grade, "PASSES", 20), \
             mock.patch.object(molit, "FAIL_STREAK", 5):
            st = grade.update("k", None, ["27260", "27110"], workers=1, today=TODAY, log=lambda *_: None)
        self.assertEqual([len(m) for m in st["prices"].values()], [24, 24])

    def test_limit_keeps_what_was_received(self):
        with mock.patch.object(grade, "fetch_prices", side_effect=[{"범어동": [[3000, 10]]}, molit.LimitReached("한도")]):
            st = grade.update("k", None, ["27260"], workers=1, today=TODAY, log=lambda *_: None)
        self.assertEqual(len(st["prices"]["27260"]), 1)


class MirrorTest(unittest.TestCase):
    def test_bad_remote_is_ignored(self):
        import io
        for body in (b"404: Not Found", b'{"version": 0, "prices": {"a": {}}}', b'{"version": 1, "prices": {}}'):
            with mock.patch.object(grade.urllib.request, "urlopen", return_value=io.BytesIO(body)):
                self.assertIsNone(grade.mirror())


if __name__ == "__main__":
    unittest.main()
