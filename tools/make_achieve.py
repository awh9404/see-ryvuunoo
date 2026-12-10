"""중학교 학업성취 CSV(학교명·시도·시군구·국영수 평균) → data/achieve.csv (학교코드로 맞춘 것).

쓰는 법: python -I tools/make_achieve.py <받은 csv> <cache/school.json> <data/lawd_sgg.csv> <출력 csv>
받은 CSV 열: year,주소1(시도 약칭),주소2(시군구),주소3,학교명,분류,국어,영어,수학,평균,특목고계
학교 맞추기: 이름 + 시도는 항상 맞아야 하고, 그래도 여럿이면 시군구(주소2) → 주소3 순으로 좁힌다.
못 맞춘 학교·두 줄이 한 학교로 맞은 경우는 화면에 밝힌다.
"""
import csv
import json
import sys

HEADER = "# 중학교 학업성취 {year} (국어·영어·수학 평균점수, 학교알리미 공시 기준 자료) — tools/make_achieve.py로 만든 것"
SIDO = {"서울": ("서울",), "부산": ("부산",), "대구": ("대구",), "인천": ("인천",), "광주": ("광주", "전남광주"),
        "대전": ("대전",), "울산": ("울산",), "세종": ("세종",), "경기": ("경기",), "강원": ("강원",),
        "충북": ("충청북도",), "충남": ("충청남도",), "전북": ("전라북도", "전북"), "전남": ("전라남도", "전남광주"),
        "경북": ("경상북도",), "경남": ("경상남도",), "제주": ("제주",)}


def _num(v):
    v = (v or "").strip()
    return float(v) if v else None


def match(rows, schools, sgg_names):
    """rows: 받은 CSV 줄들, schools: {키: {code, name, knd, sgg}}, sgg_names: {시군구코드: '대구광역시 수성구'}
    → ({학교코드: 줄}, [못 맞춘 '시도 시군구 학교명'])"""
    by_name = {}
    for s in schools.values():
        if s.get("knd") == "중":
            by_name.setdefault(s["name"], []).append(s)
    same = {}   # (학교명, 시도) → 받은 CSV에 몇 줄
    for r in rows:
        k = (r["학교명"].strip(), r["주소1"].strip())
        same[k] = same.get(k, 0) + 1

    def in_sgg(v, s):
        t = sgg_names.get(s["sgg"], "").split()[1:]
        return v in t or any(x in v for x in t)   # '용인시기흥구'처럼 붙여 쓴 것도

    got, miss, seen = {}, [], {}
    for r in rows:
        if _num(r.get("평균")) is None:
            continue
        name, sido = r["학교명"].strip(), r["주소1"].strip()
        cand = by_name.get(name, [])
        pre = SIDO.get(sido, (sido,))   # 이름이 하나뿐이어도 시도는 꼭 확인 (남원 수지중 ≠ 용인 수지중)
        cand = [s for s in cand if sgg_names.get(s["sgg"], "").startswith(pre)]
        v = r.get("주소2", "").strip()
        if v and sido != "세종":
            by_sgg = [s for s in cand if in_sgg(v, s)]
            # 시군구가 안 맞아도, 같은 시도에 그 이름이 CSV·우리 목록 모두 하나뿐이면 옛 지명(인천 서구→서해구, 당진군 등)으로 보고 받는다.
            # 같은 시도에 같은 이름이 둘 이상이면 받지 않는다 (김해 구산중 ≠ 창원 구산중).
            cand = by_sgg if by_sgg or same[(name, sido)] > 1 else cand
        v3 = r.get("주소3", "").strip()
        if len(cand) > 1 and v3:
            cand = [s for s in cand if in_sgg(v3, s)]
        label = f"{r['주소1']} {r['주소2']} {r['학교명']}"
        if len(cand) != 1:
            miss.append(label)
            continue
        code = cand[0]["code"]
        if code in seen:
            miss.append(f"{label} (이미 {seen[code]}와 맞춤)")
            continue
        seen[code] = label
        got[code] = r
    return got, miss


def main(src, school_json, lawd_csv, out):
    rows = list(csv.DictReader(open(src, encoding="utf-8-sig")))
    schools = json.load(open(school_json, encoding="utf-8"))["schools"]
    sgg_names = {}
    for line in open(lawd_csv, encoding="utf-8-sig"):
        code, _, name = line.strip().partition(",")
        if code.isdigit():
            sgg_names[code] = name
    got, miss = match(rows, schools, sgg_names)
    year = max(r["year"] for r in got.values())
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER.format(year=year) + "\n" + "code,year,kor,eng,math,avg\n")
        for code in sorted(got):
            r = got[code]
            f.write(",".join([code, r["year"]] + [r[k].strip() for k in ("국어", "영어", "수학", "평균")]) + "\n")
    print(f"맞춤 {len(got)}곳, 못 맞춤 {len(miss)}곳")
    for m in miss:
        print("  못 맞춤:", m)


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
