import copy
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import stale  # noqa: E402

NOW = datetime(2026, 12, 23, 18, 0).timestamp()
D = 86400


def ago(days):
    return NOW - days * D


def text(days):
    return datetime.fromtimestamp(ago(days)).strftime("%Y-%m-%d %H:%M")


def good():
    """모두 제때 받은 상태."""
    un = {k: {"month": "2026-10", "fetched_at": ago(0.5)} for k in ("서울", "전북", "경기", "부산", "대구", "대전", "충북", "경북", "제주")}
    un["전북"]["month"] = "2026-09"
    return {
        "molit": {"updated_at": text(0), "recent_cells": {"trade": {"a": ago(1.3), "b": ago(0.2)}, "rent": {"a": ago(0.9)}}},
        "permits": {"updated_at": text(0), "done": {"h": {str(i): ago(i) for i in range(33)}, "a": {str(i): ago(i) for i in range(33)}}},
        "kapt": {"updated_at": text(0.8), "list_at": "2026-12-16"},
        "grade": {"updated_at": text(0.5), "got": {"a": ago(0.5), "b": ago(7.9)}},
        "school": {"updated_at": text(6.9), "academy": {"at": ago(6.9)}, "sgg_done": {str(i): ago(36) for i in range(20)}},
        "unsold": {"sido": un},
        "kb": {"base": "1986-01", "series": {"sale": {"data": {"전국": [490, [1.0]]}}}},   # 490 = 2026-11
    }


class StaleTest(unittest.TestCase):
    def ids(self, st, now=NOW, **kw):
        return [e["id"] for e in stale.check(st, now, **kw)]

    def test_all_fresh_is_silent(self):
        self.assertEqual(self.ids(good()), [])

    def test_job_not_running(self):
        for key, days in (("molit", 4), ("permits", 4), ("kapt", 4), ("grade", 4), ("school", 22)):
            st = good()
            st[key]["updated_at"] = text(days)
            self.assertEqual(self.ids(st), [f"stale_{key}"], key)

    def test_job_runs_but_gets_nothing(self):
        """키가 만료되면 작업 시각은 새것인데 받은 자료는 옛것이다."""
        st = good()
        st["molit"]["recent_cells"]["rent"] = {"a": ago(5)}
        got = stale.check(st, NOW)
        self.assertEqual([e["id"] for e in got], ["stale_molit_rent"])
        self.assertIn("전월세", got[0]["name"])
        self.assertIn("2026년 12월 18일", got[0]["message"])
        st = good()
        st["kapt"]["list_at"] = "2026-12-10"
        st["grade"]["got"] = {"a": ago(11)}
        st["school"]["academy"]["at"] = ago(22)
        st["permits"]["done"]["a"] = {str(i): ago(41) for i in range(33)}
        self.assertEqual(self.ids(st), ["stale_permits", "stale_kapt", "stale_grade", "stale_academy"])

    def test_one_failing_place_is_not_a_warning(self):
        st = good()
        st["permits"]["done"]["h"]["0"] = ago(200)
        self.assertEqual(self.ids(st), [])

    def test_pc_was_off(self):
        st = good()
        for k in ("경기", "부산", "대구"):
            st["unsold"]["sido"][k]["fetched_at"] = ago(8)
        got = stale.check(st, NOW)
        self.assertEqual([e["name"] for e in got], ["미분양(경기·부산·대구)"])
        self.assertIn("컴퓨터가 꺼져", got[0]["message"])

    def test_city_hall_not_received(self):
        """자동으로 받는 다른 시·도도 7일 넘게 못 받으면 알린다. 한 번 실패는 조용히."""
        st = good()
        st["unsold"]["sido"]["서울"]["fetched_at"] = ago(6.5)
        self.assertEqual(self.ids(st), [])
        st["unsold"]["sido"]["서울"]["fetched_at"] = ago(8)
        st["unsold"]["sido"]["전북"].update(month="2026-03", fetched_at=ago(9))   # 달도 오래됐지만 경고는 하나만
        st["unsold"]["sido"]["경기"]["fetched_at"] = ago(8)
        for k in ("대전", "충북", "경북", "제주"):
            st["unsold"]["sido"][k]["fetched_at"] = ago(200)
        got = stale.check(st, NOW)
        self.assertEqual([e["name"] for e in got], ["미분양(경기)", "미분양(전북)", "미분양(서울)"])
        self.assertIn("2026년 12월 15일", got[2]["message"])
        self.assertIn("시·도청", got[2]["message"])

    def test_old_month(self):
        st = good()
        st["unsold"]["sido"]["서울"]["month"] = "2026-08"
        for k in ("대전", "충북", "경북", "제주"):   # 말할 때만 받는 곳은 오래돼도 조용히
            st["unsold"]["sido"][k].update(month="2026-03", fetched_at=ago(200))
        got = stale.check(st, NOW)
        self.assertEqual([e["name"] for e in got], ["미분양(서울)"])
        self.assertIn("2026.08", got[0]["message"])

    def test_jeonbuk_posts_late(self):
        """전북은 원래 두 달 뒤에 올리므로 넉 달까지 기다린다."""
        def jeonbuk(day):
            st = good()
            st["unsold"]["sido"] = {"전북": {"month": "2026-09", "fetched_at": day.timestamp()}}
            return [e["name"] for e in stale.check(st, day.timestamp()) if e["id"].startswith("stale_unsold")]
        self.assertEqual(jeonbuk(datetime(2027, 1, 28)), [])
        self.assertEqual(jeonbuk(datetime(2027, 2, 3)), ["미분양(전북)"])

    def test_kb_late(self):
        st = good()
        self.assertEqual(self.ids(st, datetime(2027, 1, 12).timestamp()).count("stale_kb"), 0)   # 평소 늦어도 이쯤
        self.assertIn("stale_kb", self.ids(st, datetime(2027, 2, 10).timestamp()))
        st["kb"]["error"] = "접속 실패"   # 받기에 실패해 이전 자료를 쓰는 중이어도 기준월은 읽는다
        self.assertEqual(self.ids(st), [])

    def test_unreadable_file(self):
        st = good()
        st["molit"] = st["unsold"] = st["kb"] = None
        self.assertEqual(self.ids(st), ["stale_molit", "stale_unsold", "stale_kb"])

    def test_my_pc_measures_from_copy_time(self):
        """내 PC를 열흘 껐다 켜면 복사본이 옛것일 뿐이므로 경고하지 않는다. 복사한 때 이미 멈춰 있었으면 경고한다."""
        st = copy.deepcopy(good())
        for v in st.values():
            v["checked_at"] = NOW
        later = NOW + 10 * D
        self.assertEqual(self.ids(st, later, local=True), [])
        self.assertTrue(self.ids(st, later))
        st["molit"]["checked_at"] = later
        self.assertEqual(self.ids(st, later, local=True), ["stale_molit"])


if __name__ == "__main__":
    unittest.main()
