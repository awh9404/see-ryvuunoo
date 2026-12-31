import json
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent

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


if __name__ == "__main__":
    unittest.main()
