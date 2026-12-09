"""학군: 학업성취 점수 계산.

점수 = 국·영·수 계열 과목의 'A' 비율(학생 수 가중) → 같은 학교급(중/고) 전국 백분위 0~100 정수.
100 = 전국 최상위.

자료 출처: 학교알리미의 학교별 학업성취 화면은 CAPTCHA로 막혀 있어 받지 않는다.
에듀데이터서비스(EDSS) 자료는 학교 이름 대신 익명 번호라 쓸 수 없어서, 공공데이터포털에 '공공데이터 제공신청'을
해 두었다 (2026-12-09). 도착하기 전까지 화면에는 "준비 중"을 보여 준다.
자료가 오면 작은 파서가 학교별 A 비율(`raw`)을 만들어 `apply`를 부른다.
"""
from __future__ import annotations

KEM_PREFIXES = ("국어", "공통국어", "문학", "화법", "독서", "언어와 매체", "영어", "공통영어",
                "수학", "공통수학", "대수", "확률과 통계", "미적분", "기하")
LEVELS = ("03", "04")  # 중, 고


def is_kem(subject: str) -> bool:
    return subject.strip().startswith(KEM_PREFIXES)


def a_ratio(rows: list[dict]) -> float | None:
    total = 0
    acc = 0.0
    for r in rows:
        if not is_kem(r["subject"]):
            continue
        total += r["students"]
        acc += r["students"] * r["a_pct"]
    return acc / total if total > 0 else None


def percentiles(values: dict[str, float]) -> dict[str, int]:
    n = len(values)
    if n == 0:
        return {}
    if n == 1:
        return {k: 100 for k in values}
    ordered = sorted(values.items(), key=lambda kv: kv[1])
    out: dict[str, int] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and ordered[j + 1][1] == ordered[i][1]:
            j += 1
        score = round(100 * ((i + j) / 2) / (n - 1))
        for k in range(i, j + 1):
            out[ordered[k][0]] = score
        i = j + 1
    return out


def apply(state: dict, raw: dict[str, float | None], term: str) -> dict:
    score: dict[str, int] = {}
    for knd in LEVELS:
        group = {k: v for k, v in raw.items() if k.endswith(f"-{knd}") and v is not None}
        score.update(percentiles(group))
    state["achieve"] = {"term": term, "raw": dict(raw), "score": score}
    return state
