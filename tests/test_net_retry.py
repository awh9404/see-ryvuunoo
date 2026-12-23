import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hf  # noqa: E402
import kosis  # noqa: E402
from sources import SourceError  # noqa: E402


def flaky(fails: int, body: bytes):
    """처음 fails번은 접속 실패, 그다음은 정상 응답."""
    calls = {"n": 0}

    def fake(*_a, **_k):
        calls["n"] += 1
        if calls["n"] <= fails:
            raise urllib.error.URLError("timed out")
        return io.BytesIO(body)
    return fake, calls


class RetryTest(unittest.TestCase):
    def setUp(self):
        for mod in (kosis, hf):
            p = mock.patch.object(mod.time, "sleep", lambda *_: None)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(kosis, "_down_at", None)
        p.start()
        self.addCleanup(p.stop)

    def test_kosis_retries_then_ok(self):
        fake, calls = flaky(2, json.dumps([{"C1": "11"}]).encode())
        with mock.patch.object(kosis.urllib.request, "urlopen", side_effect=fake):
            self.assertEqual(kosis._get({"tblId": "x"}), [{"C1": "11"}])
        self.assertEqual(calls["n"], 3)

    def test_kosis_gives_up_with_reason(self):
        fake, calls = flaky(9, b"")
        with mock.patch.object(kosis.urllib.request, "urlopen", side_effect=fake):
            with self.assertRaises(SourceError) as cm:
                kosis._get({"tblId": "x"})
        self.assertEqual(calls["n"], 3)
        self.assertIn("timed out", str(cm.exception))   # 'URLError'만이 아니라 실제 이유가 나온다

    def test_kosis_api_error_not_retried(self):
        # 접속은 됐는데 KOSIS가 오류를 돌려준 경우(키 문제 등)는 다시 시도하지 않는다
        fake, calls = flaky(0, json.dumps({"err": "20", "errMsg": "bad key"}).encode())
        with mock.patch.object(kosis.urllib.request, "urlopen", side_effect=fake):
            with self.assertRaises(SourceError):
                kosis._get({"tblId": "x"})
        self.assertEqual(calls["n"], 1)

    def test_kosis_down_asks_short_until_back(self):
        """한 번 끝내 막혔으면 다음 자료는 짧게 한 번만 묻고, 답이 오거나 10분이 지나면 원래대로 (2026-12-23)."""
        waits, ok, now = [], [False], [1000.0]

        def fake(*_a, timeout, **_k):
            waits.append(timeout)
            if not ok[0]:
                raise urllib.error.URLError("timed out")
            return io.BytesIO(b"[]")

        def ask():
            waits.clear()
            try:
                kosis._get({"tblId": "x"})
            except SourceError:
                pass
            return list(waits)
        with mock.patch.object(kosis.urllib.request, "urlopen", side_effect=fake), mock.patch.object(kosis.time, "monotonic", lambda: now[0]):
            self.assertEqual(ask(), [90, 90, 90])
            self.assertEqual(ask(), [15])
            now[0] += 601
            self.assertEqual(ask(), [90, 90, 90])
            ok[0] = True
            self.assertEqual(ask(), [15])
            self.assertEqual(ask(), [90])

    def test_hf_retries_then_ok(self):
        fake, calls = flaky(1, json.dumps({"ok": 1}).encode())
        with mock.patch.object(hf.urllib.request, "urlopen", side_effect=fake):
            self.assertEqual(hf._post([("a", "b")]), {"ok": 1})
        self.assertEqual(calls["n"], 2)

    def test_hf_gives_up_with_reason(self):
        fake, calls = flaky(9, b"")
        with mock.patch.object(hf.urllib.request, "urlopen", side_effect=fake):
            with self.assertRaises(SourceError) as cm:
                hf._post([("a", "b")])
        self.assertEqual(calls["n"], 3)
        self.assertIn("timed out", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
