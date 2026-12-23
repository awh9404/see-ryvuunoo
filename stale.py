"""경제지표 밖의 자료(KB·거래량·인허가·입주물량·급지·학군·미분양 목록)가 조용히 멈췄는지 본다 (사용자 요청 2026-12-23).

경제지표와 data.json 안의 부동산 자료는 dataset.stopped()가 본다. 결과는 같은 경고 칸(화면 맨 아래)에 나온다.
두 가지를 본다:
  1) 받기가 멈춤 — 작업이 안 돌았거나, 돌기는 하는데(updated_at은 바뀜) 키 만료 등으로 실제로 받은 것이 없음
  2) 받기는 되는데 새 달 자료가 안 나옴 (KB 시세, 시·도청 미분양 목록)
대전·충북·경북·제주 미분양은 "받아줘" 할 때만 받는 곳이라 뺀다 (매달 경고가 뜨지 않게).
"""
from __future__ import annotations

import calendar
import time
from datetime import datetime

import recent
import unsold

DAY = 86400
# 경고할 때까지의 날 수 (사용자와 정함 2026-12-23)
JOB = {"molit": 3, "permits": 3, "kapt": 3, "grade": 3, "school": 21}   # 자동 작업이 마지막으로 돈 뒤
UNSOLD_GOT = 7    # 미분양 목록을 시·도마다 마지막으로 받은 뒤 (한두 번 접속 실패는 알리지 않음)
KB_MONTH = 70     # KB: 기준월 말일부터. 보통 다음 달 자료가 40일쯤에 나오므로 거기서 한 달 더
UNSOLD_MONTH = 92 # 시·도청 미분양 목록: 기준월 말일부터 석 달
UNSOLD_SLOW = {"전북": 123}   # 전북은 원래 두 달 뒤에 올려서(9월 말 자료가 11월 30일) 넉 달 (사용자와 정함 2026-12-23)
# 작업은 도는데 실제로 받은 것이 없는 날 수 (다시 받는 간격 + 여유)
GOT = {"molit": 3, "kapt": 10, "grade": 10, "academy": 21}
OLD_PART = {"permits": 40, "school": 50}   # 30일마다 다시 받는 것: 이만큼 묵은 곳이 열에 하나를 넘으면
BACKUP = 10   # 주간 백업: 마지막 백업 뒤 (일주일 + 여유)
BACKUP_NAMES = {"molit-data": "거래량", "permits-data": "인허가", "kapt-data": "입주물량", "grade-data": "급지", "school-data": "학군",
                "files-data": "입주예정·공시가격", "bond-data": "은행채", "unsold-data": "미분양"}
NAMES = {"molit": "아파트 거래량", "permits": "구별 인허가", "kapt": "입주물량", "grade": "급지", "school": "학군"}


def _ts(text) -> float | None:
    """'2026-12-23 06:06' 또는 '2026-12-21' → 초."""
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(text), f).timestamp()
        except ValueError:
            pass
    return None


def _day(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    return f"{d.year}년 {d.month}월 {d.day}일"


def _month_end(ym: str) -> float:
    y, m = int(ym[:4]), int(ym[5:7])
    return datetime(y, m, calendar.monthrange(y, m)[1]).timestamp()


def _newest(times) -> float | None:
    return max((t for t in times if t), default=None)


def _old_part(times, now: float, days: int) -> bool:
    ts = list(times)
    return bool(ts) and sum(now - t > days * DAY for t in ts) > len(ts) / 10


def check(states: dict, now: float | None = None, local: bool = False) -> list[dict]:
    """states: {'molit': 저장된 상태, ..., 'unsold': ..., 'kb': 화면용 KB} → [{id, name, message}].

    local: 내 컴퓨터는 깃허브에서 복사해 온 자료를 보므로, 며칠 꺼 두었다 켜면 복사본이 옛것일 뿐이다.
    그래서 '지금'이 아니라 복사한 때(checked_at)를 기준으로 재서 헛경고를 막는다."""
    out: list[dict] = []

    def at(st: dict) -> float:
        return (st.get("checked_at") if local else None) or now or time.time()

    def warn(key: str, name: str, message: str) -> None:
        out.append({"id": f"stale_{key}", "name": name, "message": message})

    def not_got(key: str, name: str, ts: float) -> None:
        warn(key, name, f"{_day(ts)} 뒤로 새로 받지 못했습니다. 자동 작업이나 API 키를 확인해야 합니다")

    for key, name in NAMES.items():
        st = states.get(key)
        if not st:
            warn(key, name, "저장된 자료를 읽지 못했습니다")
            continue
        t = at(st)
        ran = _ts(st.get("updated_at"))
        if ran and t - ran > JOB[key] * DAY:
            not_got(key, name, ran)
            continue
        if key == "molit":
            for svc, label in (("trade", "매매"), ("rent", "전월세")):
                got = _newest(((st.get("recent_cells") or {}).get(svc) or {}).values())
                if got and t - got > GOT["molit"] * DAY:
                    not_got(f"molit_{svc}", f"{name}({label})", got)
        elif key == "kapt":
            got = _ts(st.get("list_at"))
            if got and t - got > GOT["kapt"] * DAY:
                not_got(key, name, got)
        elif key == "grade":
            got = _newest((st.get("got") or {}).values())
            if got and t - got > GOT["grade"] * DAY:
                not_got(key, name, got)
        elif key == "permits":
            for done in (st.get("done") or {}).values():
                if _old_part(done.values(), t, OLD_PART["permits"]):
                    not_got(key, name, _newest(done.values()))
                    break
        elif key == "school":
            got = (st.get("academy") or {}).get("at")
            if got and t - got > GOT["academy"] * DAY:
                not_got("academy", f"{name}(학원)", got)
            done = (st.get("sgg_done") or {}).values()
            if _old_part(done, t, OLD_PART["school"]):
                not_got(key, f"{name}(학교)", _newest(done))

    un = states.get("unsold")
    sido = (un or {}).get("sido") or {}
    if not sido:
        warn("unsold", "미분양 단지 목록", "저장된 자료를 읽지 못했습니다")
    else:
        t = at(un)
        late = {k: d.get("fetched_at") for k, d in sido.items() if k not in unsold.BY_HAND}
        late = {k: v for k, v in late.items() if v and t - v > UNSOLD_GOT * DAY}
        pc = [k for k in unsold.VIA_PC if k in late]
        if pc:
            warn("unsold_pc", f"미분양({'·'.join(pc)})",
                 f"{_day(min(late[k] for k in pc))} 뒤로 새로 받지 못했습니다. 컴퓨터가 꺼져 있었는지 확인해 주세요")
        days: dict[str, list[str]] = {}
        for k, v in sorted(late.items(), key=lambda x: x[1]):
            if k not in pc:
                days.setdefault(_day(v), []).append(k)
        for day, ks in days.items():
            warn(f"unsold_got_{ks[0]}", f"미분양({'·'.join(ks)})",
                 f"{day} 뒤로 새로 받지 못했습니다. 시·도청 사이트가 막혔거나 바뀌었는지 확인이 필요합니다")
        old: dict[str, list[str]] = {}
        for k, d in sido.items():
            if k not in unsold.BY_HAND and k not in late and d.get("month") and t - _month_end(d["month"]) > UNSOLD_SLOW.get(k, UNSOLD_MONTH) * DAY:
                old.setdefault(d["month"], []).append(k)
        for month, ks in sorted(old.items()):
            warn(f"unsold_{month}", f"미분양({'·'.join(ks)})",
                 f"{month.replace('-', '.')} 뒤로 새 자료가 안 나옵니다. 시·도청 사이트가 바뀌었는지 확인이 필요합니다")

    if states.get("backup"):   # 깃허브에서 사이트를 만들 때만 본다: {브랜치: 마지막 백업 날짜}
        t = now or time.time()
        late = [b for b, d in states["backup"].items() if t - (_ts(d) or 0) > BACKUP * DAY]
        if late:
            warn("backup", f"자료 백업({'·'.join(BACKUP_NAMES.get(b, b) for b in late)})",
                 f"{BACKUP}일 넘게 새 백업이 없습니다. 깃허브의 '자료 주간 백업' 작업을 확인해야 합니다")

    k = states.get("kb")
    month = recent.latest_periods(None, {**k, "error": None}).get("kb_month") if k else None
    if not month:
        warn("kb", "KB 시세", "저장된 자료를 읽지 못했습니다")
    elif at(k) - _month_end(month) > KB_MONTH * DAY:
        warn("kb", "KB 시세", f"{month.replace('-', '.')} 뒤로 새 자료가 안 나옵니다. KB 자료실이 바뀌었는지 확인이 필요합니다")
    return out
