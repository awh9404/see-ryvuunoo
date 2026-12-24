"""국제결제은행 신용갭: 파일 읽기, 화면 자료, 멈춤 알림 (인터넷 없이)."""
import io
import unittest
import zipfile
from datetime import date
from unittest import mock

import bis
import dataset
from sources import SourceError

HEAD = "FREQ:Frequency,BORROWERS_CTY:Borrowers' country,TC_BORROWERS:x,TC_LENDERS:y,CG_DTYPE:z,TIME_PERIOD:t,OBS_VALUE:v\n"


def packed(text: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("a.csv", "\ufeff" + text)
    return b.getvalue()


class BisTest(unittest.TestCase):
    def test_parse_picks_korea_gap_only(self):
        row = "Q: Quarterly,{c},P: Private,A: All sectors,{d},{t},{v}\n"
        text = HEAD + row.format(c="KR: Korea", d="C: gaps", t="2026-Q2", v="-22.6033") \
            + row.format(c="KR: Korea", d="A: ratios", t="2026-Q2", v="183.4") \
            + row.format(c="US: United States", d="C: gaps", t="2026-Q2", v="-5") \
            + row.format(c="KR: Korea", d="C: gaps", t="2025-Q4", v="-8.6642") \
            + row.format(c="KR: Korea", d="C: gaps", t="1970-Q1", v="NaN")
        self.assertEqual(bis.parse(packed(text)), [("2025-10-01", -8.6642), ("2026-04-01", -22.6033)])

    def test_changed_file_is_error(self):
        for body in (b"<html>", packed("a,b\n1,2\n")):
            with self.assertRaises(SourceError):
                bis.parse(body)
        with mock.patch.object(bis, "_get", return_value=packed(HEAD)), self.assertRaises(SourceError):
            bis.fetch_gap()   # 한국 줄이 없으면 빈 자료로 덮어쓰지 않는다

    def test_failure_keeps_previous_and_build(self):
        gap = [["2026-01-01", -15.1257], ["2026-04-01", -22.6033]]
        no = SourceError("x")
        with mock.patch.object(dataset, "_fetch_one", side_effect=no), mock.patch("hf.fetch_khai", side_effect=no), \
                mock.patch("policy.fetch_news", side_effect=no), mock.patch("kofia.fetch_bank_bond", side_effect=no), \
                mock.patch("kfb.fetch_cofix", side_effect=no), mock.patch("bis.fetch_gap", side_effect=no):
            c = dataset.collect({"fred_api_key": "x"}, {"credit_gap": gap}, today=date(2026, 12, 24))
        self.assertIn("bis_gap", [e["id"] for e in c["errors"]])
        s = dataset.build(c, today=date(2026, 12, 24))["series"]["kr_credit_gap"]
        self.assertEqual((s["points"], s["freq"]), (gap, "Q"))

    def test_stopped_only_after_next_release(self):
        s = {"kr_credit_gap": {"name": "신용갭", "freq": "Q", "points": [["2026-04-01", -22.6]]}}
        self.assertEqual(dataset.stopped(s, {}, date(2027, 3, 16)), [])      # 다음 발표(2027-03-15) 무렵까지는 정상
        self.assertEqual(len(dataset.stopped(s, {}, date(2027, 5, 1))), 1)


if __name__ == "__main__":
    unittest.main()
