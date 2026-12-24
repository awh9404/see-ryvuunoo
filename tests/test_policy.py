import json
import sys
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import dataset  # noqa: E402
import policy  # noqa: E402
from sources import SourceError  # noqa: E402

DATA = json.loads((ROOT / "static" / "policy.json").read_text(encoding="utf-8"))
GOV = ("www.korea.kr", "www.seoul.go.kr", "www.fsc.go.kr")
SIDO = {"서울특별시", "경기도", "인천광역시", "세종특별자치시", "대전광역시", "부산광역시", "대구광역시", "울산광역시", "광주광역시",
        "경상북도", "경상남도", "충청북도", "충청남도", "강원도", "전라북도", "전라남도", "제주특별자치도"}


def sgg(sido):
    rows = (ROOT / "data" / "lawd_sgg.csv").read_text(encoding="utf-8-sig").splitlines()
    names = [r.split(",")[1].strip() for r in rows if r[:1].isdigit()]
    return {n.split(" ", 1)[1] for n in names if n.startswith(sido + " ")}


class PolicyFileTest(unittest.TestCase):   # 손으로 고치는 policy.json이 망가지지 않았는지
    def gov(self, url):
        u = urlparse(url)
        self.assertEqual(u.scheme, "https", url)
        self.assertIn(u.hostname, GOV, url)

    def test_list(self):
        days = [x["date"] for x in DATA["list"]]
        self.assertEqual(days, sorted(days, reverse=True))
        self.assertLessEqual(max(days), DATA["checked"])
        for x in DATA["list"]:
            date.fromisoformat(x["date"])
            self.assertTrue(x["tags"] and set(x["tags"]) <= {"대출", "세금", "규제지역"}, x["name"])
            self.assertIn(x["status"], {"시행 중", "시행 예정", "이후 바뀜", "추진 중"})
            self.assertTrue(all(x[k] for k in ("name", "summary", "points", "effective")), x["name"])
            self.assertTrue(all(x["points"]))
            self.gov(x["url"])

    def test_now(self):
        self.assertEqual([g["group"] for g in DATA["now"]], ["대출", "세금"])
        for r in (r for g in DATA["now"] for r in g["rows"]):
            self.assertTrue(r["item"] and r["value"])
            self.assertRegex(r["since"], r"^20\d\d-\d\d(-\d\d)?$")
            self.assertLessEqual(r["since"], DATA["checked"])
            self.gov(r["url"])
        self.assertTrue(all(d["item"] and d["reg"] and d["non"] for d in DATA["diff"]))

    def test_key(self):
        # 맨 위 핵심 숫자 타일: 아래 카드(now)에 적힌 숫자와 어긋나지 않게
        k = DATA["key"]
        self.assertTrue(3 <= len(k) <= 8)
        for x in k:
            self.assertTrue(x["label"] and x["value"] and x["sub"] and x["where"], x)
            if x.get("url"):
                self.gov(x["url"])
            self.assertIn(x["group"], {"대출", "세금"})
            self.assertLessEqual(len(x["value"]), 8, x["value"])
            texts = [r["value"] for g in DATA["now"] if g["group"] == x["group"] for r in g["rows"]]
            self.assertTrue(any(x["value"].lstrip("+") in t for t in texts), x["label"])
            self.assertIsInstance(x.get("next", ""), str)
            if x.get("table"):   # 타일 안 작은 표: 모든 줄이 제목 칸 수와 같아야
                self.assertTrue(all(len(r) == len(x["table"]["head"]) for r in x["table"]["rows"]), x["label"])

    def test_regions(self):
        by = {r["sido"]: r["areas"] for r in DATA["regions"]}
        self.assertEqual(set(by), SIDO)
        self.assertEqual(len(DATA["regions"]), 17)
        for s, n in (("서울특별시", 25), ("경기도", None)):
            names = [a["name"] for a in by[s]]
            self.assertEqual(len(names), len(set(names)))
            self.assertEqual(set(names), sgg(s))
            if n:
                self.assertEqual(len(names), n)
        for a in (a for v in by.values() for a in v):
            for k in ("adj", "hot", "permit", "permit_end"):
                if a[k]:
                    date.fromisoformat(a[k])
            self.assertEqual(bool(a["permit"]), bool(a["permit_end"]), a["name"])


def page(*rows):
    return "<ul>" + "".join(f'<li><a href="/briefing/pressReleaseView.do?newsId={i}&amp;pageIndex=1"><span class="text"><strong>{t}</strong>'
                            f'<span class="lead">설명</span><span class="source"><span>{d}</span>\n<span>{p}</span></span></span></a></li>'
                            for i, d, p, t in rows) + "</ul>"


class NewsTest(unittest.TestCase):
    TODAY = date(2026, 12, 17)

    def run_with(self, html, prev=None):
        self.urls = []
        with mock.patch.object(policy, "_get", side_effect=lambda u, *_: self.urls.append(u) or html):
            return policy.fetch_news(self.TODAY, prev)

    def test_filter_dedupe_sort(self):
        got = self.run_with(page(
            ("1", "2026-12-01", "금융위원회", "가계<span>대출</span> 동향 &amp; 점검"), ("2", "2026.12.10", "국토교통부", "토지거래허가구역 지정"),
            ("3", "2026-12-11", "국토교통부", "주택시장 안정을 위한 공급 확대"), ("4", "2026-12-12", "국토교통부", "공공분양 청약 시작"),
            ("5", "2026-09-01", "금융위원회", "가계부채 점검회의"), ("6", "2026-12-12", "국토교통부", "철도 개통")))
        self.assertEqual([x["id"] for x in got], ["2", "1"])       # 중복 없이 최신순, 60일 전 것과 공급·청약은 빠짐
        self.assertEqual(got[1], {"id": "1", "date": "2026-12-01", "dept": "금융위원회", "title": "가계대출 동향 & 점검"})

    def test_prev_kept_and_expired(self):
        prev = [{"id": "8", "date": "2026-12-05", "dept": "국세청", "title": "종합부동산세 안내"}, {"id": "9", "date": "2026-10-01", "dept": "국세청", "title": "양도세 안내"}]
        got = self.run_with(page(("7", "2026-12-16", "국세청", "양도소득세 신고")), prev)
        self.assertEqual([x["id"] for x in got], ["7", "8"])
        self.assertEqual(parse_qs(urlparse(self.urls[0]).query)["startDate"], ["2026-11-28"])   # 마지막 발표 7일 전부터만

    def test_slow_site_stops_at_budget(self):
        # 깃허브에서 정책브리핑이 느리면: 시간이 다 되면 더 묻지 않고, 하나도 못 받았으면 실패(이전 목록 유지)
        with mock.patch.object(policy, "_get") as g:
            with self.assertRaises(SourceError):
                policy.fetch_news(self.TODAY, None, budget=-1)
        g.assert_not_called()
        # 첫 장을 받은 뒤 시간이 다 되면 거기까지 받은 것만 쓴다
        clock = iter([0, 0, 0, 999, 999, 999, 999])
        with mock.patch.object(policy.time, "monotonic", side_effect=lambda: next(clock, 999)), \
                mock.patch.object(policy, "_get", return_value=page(("7", "2026-12-16", "국세청", "양도소득세 신고"))) as g:
            got = policy.fetch_news(self.TODAY, None, budget=60)
        self.assertEqual(g.call_count, 1)
        self.assertEqual([x["id"] for x in got], ["7"])
        self.assertEqual(g.call_args.args[1:], (policy.REQ_TRIES, policy.REQ_TIMEOUT))   # 한 번 요청도 짧게

    def test_unreadable_page_is_error(self):
        with self.assertRaises(SourceError):
            self.run_with("<html>점검 중</html>")

    def test_failure_keeps_previous(self):
        prev = {"policy_news": [{"id": "8", "date": "2026-12-05", "dept": "국세청", "title": "종합부동산세 안내"}]}
        with mock.patch.object(dataset.policy, "fetch_news", side_effect=SourceError("막힘")), \
                mock.patch.object(dataset, "_fetch_one", side_effect=SourceError("x")), \
                mock.patch.object(dataset, "fetch_loans", side_effect=SourceError("x")), \
                mock.patch.object(dataset.hf, "fetch_khai", side_effect=SourceError("x")), \
                mock.patch.object(dataset.kofia, "fetch_bank_bond", side_effect=SourceError("x")), \
                mock.patch.object(dataset.kfb, "fetch_cofix", side_effect=SourceError("x")), \
                mock.patch.object(dataset.bis, "fetch_gap", side_effect=SourceError("x")):
            cache = dataset.collect({"ecos_api_key": "k"}, prev, today=self.TODAY)
        self.assertEqual(cache["policy_news"], prev["policy_news"])
        self.assertIn("policy_news", [e["id"] for e in cache["errors"]])
        out = dataset.build({**cache, "fetched_at": time.time()}, today=self.TODAY)
        self.assertEqual(out["policy_news"], prev["policy_news"])


if __name__ == "__main__":
    unittest.main()
