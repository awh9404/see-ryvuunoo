"""정적 사이트 만들기 (GitHub Pages용). 실행: python build.py  →  site/ 폴더

- API 키: 환경변수 ECOS_API_KEY / FRED_API_KEY (GitHub Actions에서는 Secrets로 넘김),
  없으면 config.json에서 읽는다.
- 지난번에 만든 사이트의 cache.json(PREV_CACHE_URL)을 받아 두었다가, 이번에 못 받은 지표는 그 값으로 채운다.
- 결과물: site/index.html, app.js, style.css, data.json(화면용), cache.json(다음 실행용 원자료)
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

import applyhome
import backup
import dataset
import grade
import kapt
import kb
import molit
import permits
import portal
import recent
import school
import stale
import stock
import unsold
import vworld

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "site"


def load_keys() -> dict:
    cfg = {}
    cfg_path = ROOT / "config.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    return {
        "ecos_api_key": os.environ.get("ECOS_API_KEY") or cfg.get("ecos_api_key", ""),
        "fred_api_key": os.environ.get("FRED_API_KEY") or cfg.get("fred_api_key", ""),
        "kosis_api_key": os.environ.get("KOSIS_API_KEY") or cfg.get("kosis_api_key", ""),
    }


def load_prev() -> dict | None:
    url = os.environ.get("PREV_CACHE_URL")
    if url:
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                prev = json.loads(r.read().decode("utf-8"))
            print(f"이전 캐시 불러옴: {url}")
            return prev   # 버전이 달라도 넘긴다: collect가 지표 값은 버리고 KOSIS 등만 이어 쓴다
        except Exception as e:  # noqa: BLE001 — 첫 배포 등에는 없을 수 있음
            print(f"이전 캐시 없음({e}), 새로 받습니다.")
            return None
    return dataset.load_cache()


def main() -> int:
    keys = load_keys()
    if not (keys["ecos_api_key"] and keys["fred_api_key"]):
        print("API 키가 없습니다. ECOS_API_KEY / FRED_API_KEY를 설정하세요.", file=sys.stderr)
        return 1

    cache = dataset.collect(keys, load_prev())
    cache["version"] = dataset.CACHE_VERSION
    out = dataset.build(cache)
    for e in out["errors"]:
        print(f"[받기 실패] {e['name']}: {e['message']}")
    if out["mode"] != "live":
        # 이전 값도 없어서 샘플로 채워진 지표가 있으면 배포하지 않는다 (가짜 숫자가 올라가지 않게)
        print("일부 지표가 샘플 데이터라서 배포를 중단합니다.", file=sys.stderr)
        return 1

    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "static", OUT)
    index = (OUT / "index.html").read_text(encoding="utf-8")
    index = index.replace('<script src="app.js" defer></script>',
                          '<script>window.STATIC_DATA_URL = "data.json"; window.STATIC_KB_URL = "kb.json"; window.STATIC_MOLIT_URL = "molit.json"; window.STATIC_PERMITS_URL = "permits.json"; window.STATIC_SCHOOL_URL = "school.json"; window.STATIC_GRADE_URL = "grade.json"; window.STATIC_IPJU_URL = "ipju.json"; window.STATIC_RECENT_URL = "recent.json"; window.STATIC_UNSOLD_URL = "unsold.json"; window.STATIC_GEO_URL = "https://unsold-map.awh9404.workers.dev/";</script>\n'
                          '<script src="app.js" defer></script>', 1)
    (OUT / "index.html").write_text(index, encoding="utf-8")
    (OUT / "data.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    (OUT / "cache.json").write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")

    # KB부동산: 지난번 사이트의 kb.json을 받아 두고, KB 자료실에 새 파일이 있을 때만 새로 받는다.
    # KB 쪽이 실패해도 경제지표 배포는 막지 않는다 (이전 kb.json 유지).
    prev_kb = None
    kb_url = os.environ.get("PREV_KB_URL")
    if kb_url:
        try:
            with urllib.request.urlopen(kb_url, timeout=60) as r:
                prev_kb = json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"이전 kb.json 없음({e})")
    else:
        prev_kb = kb.load_cache()
    try:
        kb_out = kb.fetch(prev_kb)
        print(f"KB부동산: {kb_out['source_file']} (지역 {len(kb_out['regions'])}곳)")
    except Exception as e:  # noqa: BLE001
        print(f"[KB 받기 실패] {e}")
        kb_out = prev_kb or {"error": str(e)}
        if prev_kb:
            kb_out["error"] = str(e)
    (OUT / "kb.json").write_text(json.dumps(kb_out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # 국토부 실거래가 거래량: 받기는 따로 도는 molit.yml(1시간마다)이 맡고, 여기서는 그 결과를 가져와 화면용으로만 바꾼다.
    st = molit.mirror() if os.environ.get("GITHUB_ACTIONS") else molit.load_cache()
    if st:
        (OUT / "molit.json").write_text(json.dumps(molit.output(st), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"실거래가 진행: {molit.progress(st)}")
    else:
        print("실거래가 거래량 자료가 아직 없습니다 (molit.yml이 받는 중)")

    # 세움터 인허가(구별 아파트 인허가): 받기는 permits.yml(1시간마다)이 맡고, 여기서는 화면용으로만 바꾼다.
    pst = permits.mirror() if os.environ.get("GITHUB_ACTIONS") else permits.load_cache()
    if pst:
        (OUT / "permits.json").write_text(json.dumps(permits.output(pst), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"세움터 인허가 진행: {permits.progress(pst)}")
    else:
        print("세움터 인허가 자료가 아직 없습니다 (permits.yml이 받는 중)")

    sst = ust = gst = None   # 아래에서 실패해도 최근 통계 기록은 남기게
    # 학군(학교·학년별·학원): 받기는 school.yml(매주)이 맡고, 여기서는 화면용으로만 바꾼다.
    # 학군 쪽이 실패해도(예: 손으로 고친 snu_med.csv) 다른 탭 배포는 막지 않는다 (school.json만 빠짐).
    try:
        sst = school.mirror() if os.environ.get("GITHUB_ACTIONS") else school.load_cache()
        if sst:
            (OUT / "school.json").write_text(json.dumps(school.output(sst), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"학군 진행: {school.progress(sst)}")
        else:
            print("학군 자료가 아직 없습니다 (school.yml이 받는 중)")
    except Exception as e:  # noqa: BLE001
        print(f"[학군 실패] 학군 화면 자료를 만들지 못했습니다 ({type(e).__name__}). 다른 탭은 그대로 배포합니다.")
    # 청약홈 분양 공고(입주예정 파일이 끝난 뒤의 입주물량): 요청 3번이라 여기서 바로 받는다.
    # 못 받으면 지난번 사이트의 applyhome.json(다음 실행용으로 같이 올려 둠)을 쓰고, 그것도 없으면 이 막대만 빠진다.
    ah = None
    try:
        key = applyhome.get_key()
        if not key:
            raise RuntimeError("data.go.kr 키 없음")
        ah = applyhome.fetch(key)
        print(f"청약홈 분양 공고: {len(ah['rows'])}건")
    except Exception as e:  # noqa: BLE001
        print(f"[청약홈 받기 실패] {type(e).__name__}. 지난번 자료를 씁니다.")
        ah_url = os.environ.get("PREV_APPLYHOME_URL")
        if ah_url:
            try:
                with urllib.request.urlopen(ah_url, timeout=60) as r:
                    ah = json.loads(r.read().decode("utf-8"))
            except Exception as e2:  # noqa: BLE001
                print(f"이전 applyhome.json 없음({e2})")
        else:
            ah = applyhome.load_cache()
    if ah and isinstance(ah.get("rows"), list):
        (OUT / "applyhome.json").write_text(json.dumps(ah, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    else:
        ah = None
    # 입주물량(멀티차트 막대): 단지 받기는 kapt.yml(매일)이 맡고, 여기서는 화면용으로만 바꾼다. 실패해도 다른 화면은 그대로.
    kst = None
    if os.environ.get("GITHUB_ACTIONS"):
        portal.mirror()   # 입주예정·공시가격 파일 새 판 (files.yml이 매주 확인)
    try:
        kst = kapt.mirror() if os.environ.get("GITHUB_ACTIONS") else kapt.load_cache()
        if kst:
            (OUT / "ipju.json").write_text(json.dumps(kapt.output(kst, sale_rows=ah["rows"] if ah else None),
                                                      ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"입주물량 진행: {kapt.progress(kst)}")
        else:
            print("입주물량 자료가 아직 없습니다 (kapt.yml이 받는 중)")
    except Exception as e:  # noqa: BLE001
        print(f"[입주물량 실패] {type(e).__name__}. 다른 화면은 그대로 배포합니다.")
    # 미분양 단지(시·도청 공개 파일): 여기서 바로 받는다. 못 받은 시·도는 지난번 사이트의 unsold.json 값을 그대로 쓴다.
    try:
        prev_un = None
        un_url = os.environ.get("PREV_UNSOLD_URL")
        if un_url:
            try:
                with urllib.request.urlopen(un_url, timeout=60) as r:
                    prev_un = json.loads(r.read().decode("utf-8"))
            except Exception as e:  # noqa: BLE001
                print(f"이전 unsold.json 없음({e})")
        else:
            prev_un = unsold.load_cache()
        ust = unsold.fetch(prev_un, kst)
        # 지도: 단지마다 물어볼 주소만 적어 둔다 (좌표 아님). 실제로 묻는 것은 worker/unsold-map.js. 실패해도 목록은 그대로.
        try:
            key = applyhome.get_key()
            if key and kst:   # K-apt의 지금 주소: 새 단지만 묻고, 처음엔 여러 번에 나눠 채운다
                print(f"미분양 지도용 주소: 새로 물음 {unsold.add_addresses(ust, kst, key, 150, (ah or {}).get('rows') or [], 120)}곳")
            (OUT / "unsold_geo").mkdir(exist_ok=True)
            for name, body in vworld.plans(ust).items():
                (OUT / "unsold_geo" / name).write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            print(f"[미분양 지도 실패] {type(e).__name__}. 목록은 그대로 올립니다.")
        (OUT / "unsold.json").write_text(json.dumps(ust, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"미분양 단지: {len(ust['sido'])}곳" + (f", 못 받음 {list(ust['errors'])}" if ust["errors"] else ""))
    except Exception as e:  # noqa: BLE001
        print(f"[미분양 단지 실패] {type(e).__name__}. 다른 탭은 그대로 배포합니다.")
    # 급지(동별 급지표 + 아파트 구성): 받기는 grade.yml·kapt.yml(매일)이 맡고, 여기서는 화면용으로만 바꾼다. 실패해도 다른 탭은 그대로.
    try:
        on_github = os.environ.get("GITHUB_ACTIONS")
        gst = grade.mirror() if on_github else grade.load_cache()
        if gst:
            gout = grade.output(gst)
            gout["stock"] = stock.output(kst)
            (OUT / "grade.json").write_text(json.dumps(gout, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"급지표: 시군구 {len(gout['regions'])}곳")
        else:
            print("급지표 자료가 아직 없습니다 (grade.yml이 받는 중)")
    except Exception as e:  # noqa: BLE001
        print(f"[급지 실패] {type(e).__name__}. 다른 탭은 그대로 배포합니다.")
    # 조용히 멈춘 자료가 있으면 화면 아래 경고 칸에 같이 띄운다 (data.json의 errors). 실패해도 배포는 그대로.
    try:
        saved = None
        if os.environ.get("GITHUB_ACTIONS"):
            try:
                saved = backup.days()
            except Exception as e:  # noqa: BLE001  (잠깐 접속이 안 된 것: 백업 확인만 건너뜀)
                print(f"[백업 확인 실패] {type(e).__name__}")
        late = stale.check({"molit": st, "permits": pst, "kapt": kst, "grade": gst, "school": sst, "unsold": ust, "kb": kb_out, "backup": saved})
        for e in late:
            print(f"[멈춤 확인] {e['name']}: {e['message']}")
        out["errors"].extend(late)
        (OUT / "data.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print(f"[멈춤 확인 실패] {type(e).__name__}: {e}. 화면은 그대로 배포합니다.")
    # 최근 통계: 지난번 사이트의 recent.json과 기준월을 비교해 '새 자료 받은 시각'을 기록한다. 실패해도 배포는 그대로.
    try:
        prev_recent = None
        recent_url = os.environ.get("PREV_RECENT_URL")
        if recent_url:
            try:
                with urllib.request.urlopen(recent_url, timeout=60) as r:
                    prev_recent = json.loads(r.read().decode("utf-8"))
            except Exception as e:  # noqa: BLE001
                print(f"이전 recent.json 없음({e})")
        else:
            prev_recent = recent.load_cache()
        if recent.missing(out):
            print(f"※ 기록에 안 적힌 자료: {recent.missing(out)} (recent.py GROUPS와 지표일정 표에 넣을 것)")
        extra = recent.others(school.output(sst).get("meta") if sst else None, ust)
        rec = recent.update(prev_recent, {**recent.latest_periods(out, kb_out), **extra}, recent.now_str())
        (OUT / "recent.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        print(f"최근 통계: {len(rec['items'])}개")
    except Exception as e:  # noqa: BLE001
        print(f"[최근 통계 실패] {type(e).__name__}: {e}. 다른 화면은 그대로 배포합니다.")
    print(f"완료: {OUT} (지표 {len(out['series'])}개, 갱신 {out['updated_at']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
