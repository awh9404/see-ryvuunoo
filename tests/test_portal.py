import csv
import hashlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gongsi  # noqa: E402
import kapt  # noqa: E402
import portal  # noqa: E402

TODAY = date(2026, 12, 17)
PLAN = portal.DATA / "ipju_plan.csv"
V1 = {"date": "20260630", "file": "FILE_1"}
V2 = {"date": "20261231", "file": "FILE_2"}


def reply(body, **head):
    r = mock.MagicMock()
    r.__enter__.return_value = r
    r.read.side_effect = io.BytesIO(body).read
    r.headers = head
    return r


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.data, self.got = Path(d.name) / "data", Path(d.name) / "got"
        self.data.mkdir()
        (self.data / "files.json").write_text(json.dumps({"plan": V1, "area": V1}), encoding="utf-8")
        for _, name in portal.SETS.values():
            (self.data / name).write_bytes(b"old")
        for k, v in (("DATA", self.data), ("GOT", self.got), ("WAIT_S", 0)):
            p = mock.patch.object(portal, k, v)
            p.start()
            self.addCleanup(p.stop)


class PickTest(Base):
    def test_uses_newer_only(self):
        self.assertEqual(portal.path("plan"), self.data / "ipju_plan.csv")
        portal._put("plan", b"new", V2)
        self.assertEqual(portal.path("plan").read_bytes(), b"new")
        self.assertEqual(portal.path("area").read_bytes(), b"old")
        portal._put("plan", b"older", {"date": "20251231", "file": "FILE_9"})   # 예전 판으로는 돌아가지 않는다
        self.assertEqual(portal.path("plan").read_bytes(), b"old")

    def test_broken_record_falls_back(self):
        self.got.mkdir()
        (self.got / "files.json").write_text("{", encoding="utf-8")
        self.assertEqual(portal.path("plan").read_bytes(), b"old")

    def test_mirror(self):
        def serve(sha):
            j = json.dumps({"plan": {**V2, "sha256": sha}, "area": V1}).encode()
            return mock.patch("urllib.request.urlopen", side_effect=lambda u, timeout: reply(j if u.endswith(".json") else b"new"))
        with serve("다름"):                                   # 파일과 기록이 어긋나면 안 쓴다
            portal.mirror()
        self.assertEqual(portal.path("plan").read_bytes(), b"old")
        with serve(hashlib.sha256(b"new").hexdigest()):
            self.assertTrue(portal.mirror())
        self.assertEqual((portal.path("plan").read_bytes(), portal.path("area").read_bytes()), (b"new", b"old"))
        with mock.patch("urllib.request.urlopen", side_effect=OSError):
            self.assertFalse(portal.mirror())
        self.assertEqual(portal.path("plan").read_bytes(), b"new")


class UpdateTest(Base):
    def run_update(self, seen, plan=b"new", **kw):
        with mock.patch.object(portal, "latest", side_effect=lambda pk: {**(seen if pk == "15111714" else V1), "sn": "1"}), \
             mock.patch.object(portal, "download", side_effect=lambda pk, v, to: to.write_bytes(b"x")) as dl, \
             mock.patch.object(portal, "check_plan", side_effect=plan if isinstance(plan, Exception) else lambda *a: plan), \
             mock.patch("builtins.print"):
            return portal.update(TODAY, **kw), dl.call_count

    def test_same_version_is_not_downloaded(self):
        self.assertEqual(self.run_update(V1), ([], 0))
        self.assertEqual(json.loads((self.got / "files.json").read_text(encoding="utf-8")), {"checked": "2026-12-17", "errors": []})

    def test_new_version(self):
        self.assertEqual(self.run_update(V2), ([], 1))
        self.assertEqual(portal.path("plan").read_bytes(), b"new")
        self.assertEqual(self.run_update(V2), ([], 0))          # 다음 주에는 다시 안 받는다

    def test_bad_file_keeps_old(self):
        errors, n = self.run_update(V2, portal.Bad("이상함"))
        self.assertEqual((errors, n), (["ipju_plan.csv: 이상함"], 1))
        self.assertEqual(portal.path("plan").read_bytes(), b"old")

    def test_network_error_retries(self):
        with mock.patch.object(portal, "latest", side_effect=OSError("끊김")) as m, mock.patch("builtins.print"):
            self.assertEqual(len(portal.update(TODAY)), 2)
        self.assertEqual(m.call_count, portal.TRIES * 2)

    def test_latest_reads_portal(self):
        page = "fn_fileDataDown('15111714', 'uddi:0b25-ac', '','1', '17')".encode()
        info = {"atchFileId": "FILE_7", "fileDetailSn": "1", "fileDataRegistVO": {"dataNm": "한국부동산원_입주예정_20261231"}}
        with mock.patch.object(portal, "_open", side_effect=[reply(page), reply(json.dumps(info).encode())]):
            self.assertEqual(portal.latest("15111714"), {"date": "20261231", "file": "FILE_7", "sn": "1"})
        with mock.patch.object(portal, "_open", return_value=reply(b"<html>")), self.assertRaises(portal.Bad):
            portal.latest("15111714")

    def test_cut_download(self):
        with mock.patch.object(portal, "_open", return_value=reply(b"abc", **{"Content-Length": "9"})), self.assertRaises(OSError):
            portal.download("1", {"file": "FILE_1", "sn": "1"}, self.data / "x")


class PlanCheckTest(unittest.TestCase):
    def check(self, change=lambda rows: rows, cols=None, enc="utf-8-sig", today=TODAY):
        with PLAN.open(encoding="utf-8-sig") as f:
            rd = csv.DictReader(f)
            rows, head = change(list(rd)), rd.fieldnames
        s = io.StringIO(newline="")
        w = csv.DictWriter(s, cols or head, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
        with tempfile.TemporaryDirectory() as d, mock.patch("builtins.print"):
            p = Path(d) / "new"
            p.write_bytes(s.getvalue().encode(enc, "replace"))
            return portal.check_plan(p, PLAN, today)

    def test_good(self):
        self.assertTrue(self.check().startswith(b"\xef\xbb\xbf"))
        self.assertTrue(self.check(enc="cp949").startswith(b"\xef\xbb\xbf"))      # 다른 글자 방식이면 바꿔서 저장

    def test_bad(self):
        for why, kw in {"칸이 없음": {"cols": ["입주예정월", "주소", "아파트명", "세대수"]},
                        "너무 다름": {"change": lambda r: r[:len(r) // 4]},
                        "지역을 못 찾은": {"change": lambda r: [{**x, "주소": x["주소"].replace("경기도", "새경기도")} for x in r]},
                        "줄만 읽힘": {"change": lambda r: [{**x, "입주예정월": x["입주예정월"].replace("-", "")} for x in r]},
                        "'분양'이": {"change": lambda r: [{**x, "사업유형": "1"} for x in r]},
                        "앞으로 입주할": {"today": date(2030, 1, 1)}}.items():
            with self.subTest(why), self.assertRaisesRegex(portal.Bad, why):
                self.check(**kw)


class AreaCheckTest(unittest.TestCase):
    def check(self, found):
        old = {f"{s}-{i}": [0, i, 0, 0, 0] for s, n in (("11110", 200), ("26350", 15)) for i in range(n)}
        state = {"codes": {c: c[:5] + "10100" for c in old}, "info": {c: {} for c in old}}
        with mock.patch.object(gongsi, "load", return_value=old), mock.patch.object(gongsi, "read"), mock.patch("builtins.print"), \
             mock.patch.object(gongsi, "match", return_value=found(old)):
            return portal.check_area(Path("x"), state)

    def test_good(self):
        self.assertTrue(self.check(dict).decode().startswith("단지코드,40이하"))

    def test_bad(self):
        for why, f in {"너무 적음": lambda o: dict(list(o.items())[:80]),
                       "그대로인": lambda o: {c: [9, 9, 9, 9, 9] for c in o},
                       "사라진 시군구": lambda o: {c: v for c, v in o.items() if c[0] == "1"}}.items():
            with self.subTest(why), self.assertRaisesRegex(portal.Bad, why):
                self.check(f)


class RecordTest(unittest.TestCase):
    def test_repo_versions(self):
        for kind, (_, name) in portal.SETS.items():
            self.assertRegex(portal._versions(portal.DATA)[kind]["date"], r"^\d{8}$")
            self.assertTrue((portal.DATA / name).exists())

    def test_rules_stay(self):     # 사용자가 정한 기준: 임대 포함, 도시형 제외
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "p.csv"
            p.write_text("입주예정월,지역,사업유형,주소,아파트명,세대수\n2027-01,부산,임대,부산광역시 해운대구 우동 1,행복주택,40\n"
                         "2027-01,부산,분양,부산광역시 해운대구 우동 2,가 도시형생활주택,300\n", encoding="utf-8")
            self.assertEqual([x["name"] for x in kapt.load_plan(kapt.load_names(), p)], ["행복주택"])


if __name__ == "__main__":
    unittest.main()
