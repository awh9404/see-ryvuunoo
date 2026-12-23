import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import backup  # noqa: E402
import stale  # noqa: E402


class BackupTest(unittest.TestCase):
    """인터넷 없이, 임시 폴더에 만든 연습용 저장소로 본다."""

    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.remote = str(Path(t.name) / "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", self.remote], check=True)
        p = mock.patch.object(backup, "BRANCHES", ("molit-data", "kapt-data"))   # 두 개로도 같은 길을 다 지난다 (윈도우에서 git이 느려서)
        p.start()
        self.addCleanup(p.stop)
        for b in backup.BRANCHES:
            self.put(b, "처음 " * 200)

    def git(self, *args, data=None):
        ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        r = subprocess.run(["git", *ident, *args], cwd=self.remote, input=data, capture_output=True, check=True)
        return r.stdout.decode().strip()

    def put(self, branch, text):
        """자동 작업처럼 커밋 하나로 덮어 올린다."""
        blob = self.git("hash-object", "-w", "--stdin", data=text.encode())
        tree = self.git("mktree", data=f"100644 blob {blob}\tdata.json\n".encode())
        sha = self.git("commit-tree", tree, "-m", "x")
        self.git("update-ref", f"refs/heads/{branch}", sha)

    def read(self, ref):
        return subprocess.run(["git", "show", f"{ref}:data.json"], cwd=self.remote, capture_output=True, check=True).stdout.decode()

    def run_backup(self, day):
        with contextlib.redirect_stdout(io.StringIO()):
            return backup.run(self.remote, day)

    def kept(self, branch="molit-data"):
        return sorted(backup._remote(self.remote)[1].get(branch, {}))

    def test_backup_survives_overwrite_and_restores(self):
        self.assertEqual(self.run_backup("2026-12-28"), [])
        self.assertEqual(set(backup.days(self.remote).values()), {"2026-12-28"})
        self.put("molit-data", "망가짐")
        subprocess.run(["git", "gc", "-q", "--prune=now"], cwd=self.remote, check=True)
        self.assertEqual(self.read("refs/heads/molit-data"), "망가짐")
        with contextlib.redirect_stdout(io.StringIO()):
            backup.restore("2026-12-28", "molit-data", self.remote)
        self.assertEqual(self.read("refs/heads/molit-data"), "처음 " * 200)

    def test_keeps_last_four(self):
        ds = ["2026-12-28", "2027-01-04", "2027-01-11", "2027-01-18", "2027-01-25"]
        for i, d in enumerate(ds):
            self.put("molit-data", f"{i}번째 " * 200)
            self.assertEqual(self.run_backup(d), [])
        self.assertEqual(self.kept(), ds[1:])
        self.assertEqual(self.run_backup(ds[-1]), [])   # 같은 날 두 번 돌려도 그대로
        self.assertEqual(self.kept(), ds[1:])

    def test_shrunk_data_never_pushes_out_good_backup(self):
        good = "2026-12-28"
        self.run_backup(good)
        self.put("molit-data", "거의 빔")
        for d in ("2027-01-04", "2027-01-11", "2027-01-18", "2027-01-25"):
            got = self.run_backup(d)
            self.assertEqual(len(got), 1, d)
            self.assertIn("molit-data", got[0])
        self.assertIn(good, self.kept())
        self.assertNotIn(good, self.kept("kapt-data"))   # 멀쩡한 자료는 평소처럼 정리

    def test_missing_branch_is_reported(self):
        self.run_backup("2026-12-28")
        self.git("update-ref", "-d", "refs/heads/kapt-data")
        got = self.run_backup("2027-01-04")
        self.assertEqual(len(got), 1)
        self.assertIn("kapt-data", got[0])
        self.assertEqual(self.kept("kapt-data"), ["2026-12-28"])
        self.assertEqual(self.kept("molit-data"), ["2026-12-28", "2027-01-04"])

    def test_restore_unknown_day(self):
        with self.assertRaises(SystemExit):
            backup.restore("2020-01-01", "molit-data", self.remote)


class BackupRulesTest(unittest.TestCase):
    def test_every_data_branch_is_backed_up(self):
        """새 자료 브랜치를 만들면 백업에도 넣어야 한다."""
        import re
        root = Path(backup.__file__).parent
        text = "".join(p.read_text(encoding="utf-8") for p in [*root.glob("*.py"), *(root / ".github/workflows").glob("*.yml")])
        self.assertEqual(set(re.findall(r"\b[a-z]+-data\b", text)) - {"form-data"}, set(backup.BRANCHES))
        self.assertEqual(set(stale.BACKUP_NAMES), set(backup.BRANCHES))

    def test_stale_backup_warns(self):
        now = datetime(2027, 1, 20).timestamp()
        def names(d):
            return [e["name"] for e in stale.check({"backup": d}, now) if e["id"] == "stale_backup"]
        self.assertEqual(names({"molit-data": "2027-01-11"}), [])
        self.assertEqual(names({"molit-data": "2027-01-04", "kapt-data": "2027-01-18", "bond-data": ""}), ["자료 백업(거래량·은행채)"])
        self.assertEqual(names(None), [])


if __name__ == "__main__":
    unittest.main()
