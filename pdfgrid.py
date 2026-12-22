"""엑셀에서 저장한 PDF의 표 읽기: PDF 안에 남아 있는 표 구조(Table > TR > TD)로 원래 엑셀의 줄을,
글자의 가로 위치와 표의 세로선으로 칸을 되살린다 (표 구조 안의 칸 순서는 뒤섞여 있다).
kb.Book과 같은 모양(sheets, rows)으로 쓴다. 표 구조가 없는 PDF(스캔·그림)는 못 읽는다. 외부 라이브러리 없음."""
from __future__ import annotations

import re
import zlib

LIMIT = 50_000_000   # 압축을 풀었을 때의 최대 크기 (이상한 파일 막기)
_TOK = re.compile(rb"<<|>>|\[|\]|/[^\s/<>\[\]()]*|<[0-9A-Fa-f\s]*>|\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\)|[^\s/<>\[\]()]+", re.S)
_ESC = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}


def _stream(obj: bytes) -> bytes:
    head, _, body = obj.partition(b"stream")
    body = re.sub(rb"^\r?\n", b"", body, count=1)
    if b"/FlateDecode" not in head:
        return body
    return zlib.decompressobj().decompress(body, LIMIT)


def _literal(t: bytes) -> bytes:
    def rep(m):
        x = m[1]
        return bytes([int(x, 8) & 255]) if x[:1].isdigit() else _ESC.get(x, x if x not in (b"\n", b"\r", b"\r\n") else b"")
    return re.sub(rb"\\([0-7]{1,3}|\r\n|.)", rep, t[1:-1], flags=re.S)


def _join(t: str) -> str:
    """칸이 좁아 접힌 줄을 잇는다: '814-/2번지' → '814-2번지'. 괄호·지번 다음 줄은 띄운다."""
    lines = [x for x in t.split("\n") if x.strip()]
    out = lines[0] if lines else ""
    for x in lines[1:]:
        apart = out[-1:] == " " or x[:1] in " (" or (re.search(r"(필지|번지|일원|일대|\d-\d+)$", out) and re.match(r"[가-힣㈜]", x)
                                                   and not re.match(r"(번지|필지|일원|구역|단지|블|차)", x))
        out = f"{out.rstrip()} {x.lstrip()}" if apart else out + x
    return out.strip()


class PdfGrid:
    def __init__(self, data: bytes):
        if data[:5] != b"%PDF-":
            raise ValueError("PDF가 아님")
        if b"/Encrypt" in data:
            raise ValueError("암호가 걸린 PDF")
        self.obj = {int(m[1]): m[2] for m in re.finditer(rb"(?<!\d)(\d+)\s+0\s+obj\b(.*?)endobj", data, re.S)}
        for o in list(self.obj.values()):
            if b"/ObjStm" in o[:300]:
                n, first = int(re.search(rb"/N\s+(\d+)", o)[1]), int(re.search(rb"/First\s+(\d+)", o)[1])
                s = _stream(o)
                h = [int(x) for x in s[:first].split()]
                for i in range(n):
                    self.obj.setdefault(h[2 * i], s[first + h[2 * i + 1]:first + h[2 * i + 3] if i < n - 1 else None])
        self.text: dict[tuple[int, int], str] = {}
        self.span: dict[tuple[int, int], tuple[float, float]] = {}   # 글의 왼쪽 끝, 오른쪽 끝(어림)
        lines: dict[float, float] = {}                 # 세로선 자리 → 길이 합
        self._lines = lines
        for n, o in self.obj.items():
            if re.search(rb"/Type\s*/Page\b", o.partition(b"stream")[0]):
                self._page(n, o)
        # 세로선: 충분히 길게 그어진 것만, 거의 같은 자리(쪽마다 조금 다름)는 하나로
        self.cols: list[float] = []
        longest = max(lines.values(), default=0)
        for x in sorted(x for x, ln in lines.items() if ln >= longest * 0.05):
            if not self.cols or x - self.cols[-1] > 2:
                self.cols.append(x)
        self.sheets = {f"표{i + 1}": n for i, n in enumerate(
            sorted(n for n, o in self.obj.items() if re.search(rb"/S\s*/Table\b", o[:300])))}
        if not self.sheets:
            raise ValueError("PDF 안에 표 구조가 없음")

    def _refs(self, o: bytes, key: bytes) -> list[int]:
        m = re.search(key + rb"\s*(\[[^\]]*\]|\d+\s+0\s+R)", o)
        return [int(x) for x in re.findall(rb"(\d+)\s+0\s+R", m[1])] if m else []

    def _font(self, n: int):
        """글꼴 → (한 글자 바이트 수, {코드: 글자})"""
        o = self.obj.get(n, b"")
        uni = self._refs(o, rb"/ToUnicode")
        wide = b"/Type0" in o
        cmap: dict[int, str] = {}
        if uni:
            s = _stream(self.obj[uni[0]])

            def u(h):
                return bytes.fromhex(re.sub(rb"\s", b"", h).decode()).decode("utf-16be", "replace")
            for blk in re.findall(rb"beginbfchar(.*?)endbfchar", s, re.S):
                for a, b in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f\s]+)>", blk):
                    cmap[int(a, 16)] = u(b)
            for blk in re.findall(rb"beginbfrange(.*?)endbfrange", s, re.S):
                for a, b, c in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f\s]+>|\[[^\]]*\])", blk):
                    lo, hi = int(a, 16), min(int(b, 16), int(a, 16) + 65535)
                    if c[:1] == b"[":
                        for i, x in enumerate(re.findall(rb"<([0-9A-Fa-f\s]+)>", c)):
                            cmap[lo + i] = u(x)
                    else:
                        t = u(c[1:-1])
                        for i in range(hi - lo + 1):
                            cmap[lo + i] = t[:-1] + chr(ord(t[-1]) + i)
        return (2 if wide else 1), cmap

    def _page(self, num: int, o: bytes) -> None:
        res = o
        for r in self._refs(o, rb"/Resources"):
            res = self.obj.get(r, b"")
        fm = re.search(rb"/Font\s*<<(.*?)>>", res, re.S)
        fonts = {a: self._font(int(b)) for a, b in re.findall(rb"/(\w+)\s+(\d+)\s+0\s+R", fm[1])} if fm else {}
        code = b"\n".join(_stream(self.obj[r]) for r in self._refs(o, rb"/Contents") if r in self.obj)
        for x, w, h in re.findall(rb"([\d.]+) [\d.]+ ([\d.]+) ([\d.]+) re\s+f", code):
            if float(w) < 1.5 and float(h) > 3:
                k = round(float(x), 1)
                self._lines[k] = self._lines.get(k, 0) + float(h)
        stack: list = []
        font, size = (1, {}), 0.0
        ops: list[bytes] = []
        x = y = None
        seen_y: dict[int, float] = {}
        for t in _TOK.findall(code):
            c = t[:1]
            if c in b"/<>[(" or c == b"]" or c.isdigit() or c in b"-+.":
                ops.append(t)
                continue
            if t == b"BDC":
                m = re.search(rb"/MCID\s+(\d+)", b" ".join(ops))
                stack.append(int(m[1]) if m else None)
            elif t == b"BMC":
                stack.append(None)
            elif t == b"EMC":
                if stack:
                    stack.pop()
            elif t == b"Tf" and len(ops) >= 2:
                font, size = fonts.get(ops[-2][1:], (1, {})), float(ops[-1])
            elif t == b"Tm" and len(ops) >= 2:
                x, y = float(ops[-2]), float(ops[-1])
            elif t in (b"TJ", b"Tj"):
                mc = next((q for q in reversed(stack) if q is not None), None)
                if mc is not None:
                    raw = b"".join(bytes.fromhex(re.sub(rb"\s", b"", q[1:-1]).decode()) if q[:1] == b"<" else _literal(q)
                                   for q in ops if q[:1] in b"<(" and q != b"<<")
                    w, cmap = font
                    if w == 2:
                        s = "".join(cmap.get(int.from_bytes(raw[i:i + 2], "big"), "\ufffd") for i in range(0, len(raw), 2))
                    else:
                        s = "".join(cmap.get(q) or bytes([q]).decode("cp1252", "replace") for q in raw)
                    k = (num, mc)
                    # 같은 칸에서 줄이 바뀌면 줄바꿈 (엑셀 칸 안의 여러 줄)
                    if k in self.text and seen_y.get(mc) is not None and abs(seen_y[mc] - y) > 1.5:
                        self.text[k] += "\n"
                    self.text[k] = self.text.get(k, "") + s
                    seen_y[mc] = y
                    if s.strip():
                        w = sum(1.0 if ord(q) > 0x2000 else 0.55 for q in s.rstrip()) * size
                        a, b = self.span.get(k, (x, x))
                        self.span[k] = (min(a, x), max(b, x + w))
            ops = []

    def _cell(self, n: int, page: int, depth: int = 0) -> list[tuple[int, int]]:
        o = self.obj.get(n, b"")
        pg = self._refs(o, rb"/Pg")
        page = pg[0] if pg else page
        m = re.search(rb"/K\s*(\[.*?\]|\d+(?:\s+0\s+R)?|<<.*?>>)", o, re.S)
        if not m or depth > 6:
            return []
        out = []
        for a, b, c in re.findall(rb"(\d+)\s+0\s+R|/MCID\s+(\d+)|(?<![\d/])(\d+)(?!\s+0\s+R|\d)", m[1]):
            if a:
                if int(a) != page:
                    out += self._cell(int(a), page, depth + 1)
            else:
                k = (page, int(b or c))
                if k in self.span:
                    out.append(k)
        return out

    def rows(self, name: str):
        """(행번호, {열번호: 문자열}) 를 차례로 (kb.Book과 같음)."""
        for i, tr in enumerate(self._refs(self.obj[self.sheets[name]], rb"/K")):
            o = self.obj.get(tr, b"")
            pg = self._refs(o, rb"/Pg")
            vals = {}
            for td in self._refs(o, rb"/K"):
                ks = self._cell(td, pg[0] if pg else 0)
                ks = [k for k in ks if k[0] == ks[0][0]]   # 쪽마다 되풀이되는 머리줄은 첫 쪽 것만
                if ks:
                    a, b = min(self.span[k][0] for k in ks), max(self.span[k][1] for k in ks)
                    j = max(0, sum(c <= a + 0.5 for c in self.cols) - 1)
                    # 글이 칸보다 길어 왼쪽으로 조금 삐져나온 경우: 거의 다 다음 칸에 있으면 다음 칸 것
                    if j + 1 < len(self.cols) and self.cols[j + 1] - a < 0.25 * (b - a):
                        j += 1
                    t = _join("\n".join(self.text[k] for k in ks))
                    vals[j] = f"{vals[j]} {t}" if j in vals else t
            yield i + 1, vals
