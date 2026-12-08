"""행정표준코드관리시스템 법정동코드 전체자료(txt, cp949) → data/bjdong_names.csv (code10,이름).

쓰는 법: python -I tools/make_bjdong_names.py <입력 txt> <출력 csv>
존재 코드 중 읍·면·동 단위(끝 2자리 00, 읍면동 자리 000 아님)만 남기고, 이름은 마지막 단어만 쓴다.
"""
import sys

DATE = "2026-12-08"


def convert(src: str, dst: str) -> int:
    out = []
    with open(src, encoding="cp949") as f:
        for line in f.read().splitlines()[1:]:
            parts = line.split("\t")
            if len(parts) < 3 or parts[2].strip() != "존재":
                continue
            code, name = parts[0].strip(), parts[1].split()[-1]
            if len(code) == 10 and code[8:] == "00" and code[5:8] != "000":
                out.append(f"{code},{name}")
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# 법정동 읍·면·동 이름표 (행정표준코드관리시스템 법정동코드 전체자료, 존재 코드만, {DATE} 받음)\n")
        f.write("code10,name\n")
        f.write("\n".join(out) + "\n")
    return len(out)


if __name__ == "__main__":
    print(convert(sys.argv[1], sys.argv[2]), "rows")
