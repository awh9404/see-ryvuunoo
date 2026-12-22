"""옛 엑셀(.xls, BIFF8) 읽기: 칸 값만. kb.Book과 같은 모양(sheets, rows)으로 쓴다. 외부 라이브러리 없음."""
from __future__ import annotations

import struct

MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_END = 0xFFFFFFFA   # 이 이상은 '끝'·'빈 칸' 표시


def _workbook(b: bytes) -> bytes:
    """겉 상자(OLE2)에서 'Workbook' 내용만 꺼낸다."""
    if b[:8] != MAGIC:
        raise ValueError("옛 엑셀 파일이 아님")
    size = 1 << struct.unpack_from("<H", b, 30)[0]
    mini = 1 << struct.unpack_from("<H", b, 32)[0]
    _, dirs, _, cut, mfat, _, dif, _ = struct.unpack_from("<8I", b, 44)
    nums = f"<{size // 4}I"

    def sec(n):
        s = b[(n + 1) * size:(n + 2) * size]
        return s + bytes(size - len(s))

    blocks = list(struct.unpack_from("<109I", b, 76))
    seen = set()
    while dif < _END and dif not in seen:
        seen.add(dif)
        x = struct.unpack(nums, sec(dif))
        blocks += x[:-1]
        dif = x[-1]
    fat = [v for f in blocks if f < _END for v in struct.unpack(nums, sec(f))]

    def chain(n, table, get):
        out, used = [], set()
        while n < len(table) and n not in used:
            used.add(n)
            out.append(get(n))
            n = table[n]
        return b"".join(out)

    entries = {}
    d = chain(dirs, fat, sec)
    for i in range(0, len(d) - 127, 128):
        ln = struct.unpack_from("<H", d, i + 64)[0]
        if 2 <= ln <= 64:
            entries[d[i:i + ln - 2].decode("utf-16le", "replace")] = struct.unpack_from("<IQ", d, i + 116)
    hit = entries.get("Workbook")
    if not hit:
        raise ValueError("옛 엑셀 안에서 Workbook을 찾지 못함")
    start, length = hit[0], hit[1] & 0xFFFFFFFF
    if length >= cut:
        return chain(start, fat, sec)[:length]
    root = chain(entries["Root Entry"][0], fat, sec)
    t = chain(mfat, fat, sec)
    mt = struct.unpack(f"<{len(t) // 4}I", t)
    return chain(start, mt, lambda n: root[n * mini:(n + 1) * mini])[:length]


def _records(wb: bytes, p: int = 0):
    while p + 4 <= len(wb):
        t, ln = struct.unpack_from("<HH", wb, p)
        yield t, wb[p + 4:p + 4 + ln]
        p += 4 + ln


def _strings(parts: list[bytes]) -> list[str]:
    """공용 글자표(SST). 긴 글은 다음 조각(CONTINUE)으로 이어지고, 이어질 때 글자 폭 표시가 새로 붙는다."""
    total = struct.unpack_from("<I", parts[0], 4)[0]
    i, p, out = 0, 8, []

    def take(n):   # n바이트 (조각을 넘어가면 이어서)
        nonlocal i, p
        got = b""
        while len(got) < n:
            if p >= len(parts[i]):
                i, p = i + 1, 0
            x = parts[i][p:p + n - len(got)]
            got += x
            p += len(x)
        return got

    try:
        for _ in range(total):
            n, flag = struct.unpack("<HB", take(3))
            runs = struct.unpack("<H", take(2))[0] if flag & 8 else 0
            ext = struct.unpack("<I", take(4))[0] if flag & 4 else 0
            wide, text = flag & 1, ""
            while n > 0:
                if p >= len(parts[i]):
                    i, p = i + 1, 0
                    wide = parts[i][p] & 1
                    p += 1
                k = min(n, (len(parts[i]) - p) // (2 if wide else 1))
                if k <= 0:
                    raise IndexError
                raw = parts[i][p:p + k * (2 if wide else 1)]
                text += raw.decode("utf-16le" if wide else "latin-1", "replace")
                p += len(raw)
                n -= k
            take(runs * 4 + ext)
            out.append(text)
    except (IndexError, struct.error):
        pass   # 표 끝이 잘린 파일: 읽은 데까지
    return out


def _num(v: float) -> str:
    return str(int(v)) if v == int(v) and abs(v) < 1e15 else repr(round(v, 10))


def _rk(x: int) -> float:
    v = float((x - (1 << 32) if x & 0x80000000 else x) >> 2) if x & 2 else struct.unpack("<d", bytes(4) + struct.pack("<I", x & 0xFFFFFFFC))[0]
    return v / 100 if x & 1 else v


class Xls:
    def __init__(self, data: bytes):
        self.wb = _workbook(data)
        self.sheets: dict[str, int] = {}
        sst: list[bytes] = []
        last = 0
        for t, r in _records(self.wb):
            if t == 0x2F:
                raise ValueError("암호가 걸린 엑셀")
            if t == 0x85:   # 시트 이름과 자리
                n, wide = r[6], r[7] & 1
                self.sheets[r[8:8 + n * (2 if wide else 1)].decode("utf-16le" if wide else "latin-1")] = struct.unpack_from("<I", r)[0]
            elif t == 0xFC or (t == 0x3C and last == 0xFC):
                sst.append(r)
            if t == 0x0A:
                break
            if t != 0x3C:
                last = t
        self.shared = _strings(sst) if sst else []

    def rows(self, name: str):
        """(행번호, {열번호: 문자열}) 를 차례로 (kb.Book과 같음)."""
        cells: dict[int, dict[int, str]] = {}
        want, depth = None, 0

        def put(r, c, v):
            if v != "":
                cells.setdefault(r, {})[c] = v

        for t, r in _records(self.wb, self.sheets[name]):
            if t == 0x809:
                depth += 1
            elif t == 0x0A:
                depth -= 1
                if depth <= 0:
                    break
            elif depth != 1:
                continue   # 시트 안에 든 차트
            elif t == 0xFD:
                y, x, _, k = struct.unpack_from("<HHHI", r)
                put(y, x, self.shared[k] if k < len(self.shared) else "")
            elif t == 0x203:
                y, x, _, v = struct.unpack_from("<HHHd", r)
                put(y, x, _num(v))
            elif t == 0x27E:
                y, x, _, v = struct.unpack_from("<HHHI", r)
                put(y, x, _num(_rk(v)))
            elif t == 0xBD:
                y, x = struct.unpack_from("<HH", r)
                for i in range((len(r) - 6) // 6):
                    put(y, x + i, _num(_rk(struct.unpack_from("<I", r, 6 + i * 6)[0])))
            elif t == 0x06:   # 계산식의 결과값
                y, x = struct.unpack_from("<HH", r)
                if r[12:14] == b"\xff\xff":
                    want = (y, x) if r[6] == 0 else None
                else:
                    put(y, x, _num(struct.unpack_from("<d", r, 6)[0]))
            elif t == 0x207 and want:
                n, wide = struct.unpack_from("<HB", r)
                put(*want, r[3:3 + n * (2 if wide & 1 else 1)].decode("utf-16le" if wide & 1 else "latin-1", "replace"))
                want = None
        for y in sorted(cells):
            yield y + 1, cells[y]
