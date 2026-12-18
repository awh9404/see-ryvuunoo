"""정부 발표 원문 읽기: 매주 '부동산 정책' 내용을 고칠 때 쓴다 (사이트에는 쓰이지 않음).

  python tools/policy_read.py              지난 확인 뒤에 나온 발표 목록
  python tools/policy_read.py 156793168    그 발표의 본문과 PDF 첨부 내용 (PDF는 임시 폴더에 받고 바로 지운다)
"""
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import policy  # noqa: E402

PDFTOTEXT = shutil.which("pdftotext") or r"C:\Program Files\Git\ucrt64\bin\pdftotext.exe"


def text(s: str) -> str:
    s = re.sub(r"<script.*?</script>|<style.*?</style>|<!--.*?-->|<[^>]+>", " ", s, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def read(news_id: str) -> None:
    page = policy._get(policy.VIEW_URL + news_id)
    m = re.search(r'<div class="view_cont">(.*?)<div class="(?:article_footer|share|view_etc|file_down|original)', page, re.S)
    print(f"##### {policy.VIEW_URL}{news_id}\n{text(m[1] if m else page)[:6000]}")
    files = re.findall(r'(/common/download\.do\?[^"\']+)"[^>]*>(.*?)</a>', page, re.S)
    done = set()
    with tempfile.TemporaryDirectory() as tmp:
        for link, name in ((html.unescape(a), text(b)) for a, b in files):
            if not name.lower().endswith(".pdf") or link in done:
                continue
            done.add(link)
            req = urllib.request.Request("https://www.korea.kr" + link, headers={"User-Agent": policy.UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
            if raw[:4] != b"%PDF":
                print(f"[첨부 읽지 못함] {name}")
                continue
            pdf, out = Path(tmp) / "a.pdf", Path(tmp) / "a.txt"
            pdf.write_bytes(raw)
            subprocess.run([PDFTOTEXT, "-layout", "-enc", "UTF-8", str(pdf), str(out)], check=True)
            body = re.sub(r" {3,}", "  ", out.read_text(encoding="utf-8", errors="replace").replace("\f", ""))
            print(f"\n===== 첨부 {name}")
            print("\n".join(x for x in body.split("\n") if x.strip()))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 1:
        for i in sys.argv[1:]:
            if i.isdigit():
                read(i)
    else:
        checked = json.loads((ROOT / "static" / "policy.json").read_text(encoding="utf-8"))["checked"]
        since = (date.fromisoformat(checked) - timedelta(days=1)).isoformat()
        rows = [x for x in policy.fetch_news(date.today()) if x["date"] >= since]
        print(f"지난 확인 {checked}, 그 뒤 발표 {len(rows)}건")
        for x in rows:
            print(x["id"], x["date"], x["dept"], x["title"])
