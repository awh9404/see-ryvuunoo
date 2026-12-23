"""경제지표 대시보드 로컬 서버. 실행: python server.py  →  http://localhost:8765"""
from __future__ import annotations

import json
import mimetypes
import shutil
import sys
import traceback
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import applyhome
import dataset
import grade
import kapt
import kb
import molit
import permits
import recent
import school
import stale
import unsold
import vworld
import stock

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
CONFIG = ROOT / "config.json"
EXAMPLE = ROOT / "config.example.json"


def vworld_key() -> str:
    return str(load_config().get("vworld_api_key") or "").strip()


def load_config() -> dict:
    if not CONFIG.exists():
        shutil.copy(EXAMPLE, CONFIG)
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        print(f"[경고] config.json 형식 오류: {e}", file=sys.stderr)
        return {}


_stale_memo: dict = {}


def stale_errors() -> list[dict]:
    """멈춘 자료 경고. 파일이 커서 바뀐 때만 다시 읽는다. 아직 한 번도 안 받은 자료는 뒤에서 받는 중이라 경고하지 않는다."""
    mods = {"molit": molit, "permits": permits, "kapt": kapt, "grade": grade, "school": school, "unsold": unsold, "kb": kb}
    tag = tuple(m.CACHE.stat().st_mtime if m.CACHE.exists() else 0 for m in mods.values())
    if _stale_memo.get("tag") != tag:
        try:
            found = stale.check({k: m.load_cache() for k, m in mods.items()}, local=True)
        except Exception:  # noqa: BLE001 — 경고를 못 만들어도 화면은 그대로
            traceback.print_exc()
            found = []
        missing = {f"stale_{k}" for k, m in mods.items() if not m.CACHE.exists()}
        _stale_memo.update(tag=tag, errors=[e for e in found if e["id"] not in missing])
    return _stale_memo["errors"]


_grade_memo: dict = {}


def grade_data() -> dict:
    """급지 화면 자료. 전국이면 계산이 몇 초 걸려서, 받아 둔 파일이나 날짜가 바뀌었을 때만 다시 계산한다."""
    stamp = lambda p: p.stat().st_mtime if p.exists() else 0  # noqa: E731
    tag = (stamp(grade.CACHE), stamp(kapt.CACHE), date.today())
    if _grade_memo.get("tag") != tag:
        data = grade.output(grade.load_cache())
        data["stock"] = stock.output(kapt.load_cache())   # 아파트 구성 표
        _grade_memo.update(tag=tag, data=data)
    return _grade_memo["data"]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # 요청 로그 간소화
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/data":
            force = parse_qs(url.query).get("refresh") == ["1"]
            try:
                data = dataset.get(load_config(), force=force)
                data["errors"] = [*data["errors"], *stale_errors()]
                self._send(200, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                           "application/json; charset=utf-8")
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                self._send(500, json.dumps({"error": "데이터를 만드는 중 오류가 났습니다. 서버 창을 확인하세요."},
                                           ensure_ascii=False).encode("utf-8"),
                           "application/json; charset=utf-8")
            return

        if url.path == "/api/kb":
            force = parse_qs(url.query).get("refresh") == ["1"]
            data = kb.get(float(load_config().get("cache_hours", 6)), force=force)
            self._send(200, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                       "application/json; charset=utf-8")
            return

        if url.path == "/api/molit":
            cfg = load_config()
            molit.refresh_in_background(cfg, float(cfg.get("cache_hours", 6)))
            st = molit.load_cache()
            data = molit.output(st) if st else {"series": {}, "errors": ["아직 받은 거래량 자료가 없습니다 (받는 중)"]}
            self._send(200, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                       "application/json; charset=utf-8")
            return

        if url.path == "/api/grade":
            # 급지표: 가격 받기는 GitHub(grade.yml)가 하고, 여기서는 복사해 온 것으로 계산만 한다
            grade.refresh_in_background(float(load_config().get("cache_hours", 6)))
            kapt.refresh_in_background(float(load_config().get("cache_hours", 6)))
            data = grade_data()
            self._send(200, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                       "application/json; charset=utf-8")
            return

        if url.path == "/api/permits":
            permits.refresh_in_background(float(load_config().get("cache_hours", 6)))
            st = permits.load_cache()
            data = permits.output(st) if st else {"series": {}, "errors": ["아직 받은 인허가 자료가 없습니다 (받는 중)"]}
            self._send(200, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                       "application/json; charset=utf-8")
            return

        if url.path == "/api/school":
            school.refresh_in_background(float(load_config().get("cache_hours", 6)))
            st = school.load_cache()
            data = school.output(st) if st else {"schools": [], "academy": {}, "meta": {}, "pending": [],
                                                 "errors": ["아직 받은 학교 자료가 없습니다 (받는 중)"]}
            self._send(200, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                       "application/json; charset=utf-8")
            return

        if url.path == "/api/recent":
            # 최근 통계: 저장된 자료(경제지표 캐시·KB 캐시)의 기준월을 cache/recent.json과 비교해 받은 시각을 기록
            try:
                data = recent.refresh_local(dataset.get(load_config()), kb.load_cache(),
                                            recent.others((school.output(school.load_cache()) if school.load_cache() else {}).get("meta"), unsold.load_cache()))
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                data = recent.load_cache() or {"items": {}}
            self._send(200, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return

        if url.path == "/api/unsold":
            # 미분양 단지: 시·도청 파일을 하루 한 번 뒤에서 다시 본다 (처음엔 받을 때까지 빈 목록)
            unsold.refresh_in_background(24, kapt.load_cache(), str(load_config().get("datagokr_trade_key") or "") if vworld_key() else "")
            data = unsold.output(unsold.load_cache())
            data["map"] = bool(vworld_key())   # 내 컴퓨터 지도는 브이월드 키가 있을 때만 (공개 사이트는 worker/unsold-map.js)
            self._send(200, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                       "application/json; charset=utf-8")
            return

        if url.path == "/api/unsold-geo":
            # 미분양 지도: 고른 시·도 단지들의 위치를 그때그때 브이월드에 물어본다 (약관상 저장하지 않음)
            sido = (parse_qs(url.query).get("sido") or [""])[0]
            items = (((unsold.load_cache() or {}).get("sido") or {}).get(sido) or {}).get("items")
            key = vworld_key()
            data = vworld.locate_all(sido, items, key) if items and key else {"points": [], "error": "자료나 지도 키가 없습니다"}
            self._send(200, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return

        if url.path == "/api/ipju":
            # 입주물량: K-apt 단지 받기는 GitHub(kapt.yml)가 하고, 여기서는 복사해 온 것을 화면용으로만 바꾼다
            kapt.refresh_in_background(float(load_config().get("cache_hours", 6)))
            applyhome.refresh_in_background()   # 청약홈 분양 공고 (먼 미래 입주물량), 하루 한 번
            st = kapt.load_cache()
            sale = (applyhome.load_cache() or {}).get("rows")
            data = kapt.output(st, sale_rows=sale) if st else {"series": {}, "errors": ["아직 받은 K-apt 단지 자료가 없습니다"]}
            self._send(200, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                       "application/json; charset=utf-8")
            return

        rel = "index.html" if url.path in ("/", "") else url.path.lstrip("/")
        target = (STATIC / rel).resolve()
        if not target.is_relative_to(STATIC) or not target.is_file():
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)


def main():
    cfg = load_config()
    port = int(cfg.get("port", 8765))
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        # 이미 켜져 있으면 브라우저만 연다
        print(f"서버가 이미 실행 중인 것 같습니다. 브라우저를 엽니다: http://localhost:{port}")
        webbrowser.open(f"http://localhost:{port}")
        return
    url = f"http://localhost:{port}"
    print(f"경제지표 대시보드: {url}\n(이 창을 닫으면 서버가 꺼집니다)")
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
