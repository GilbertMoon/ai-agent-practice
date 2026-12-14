"""심화(표·그림) 시험용: 아주 작은 PDF를 직접 만든다(선·글자·이미지). 외부 패키지 없음.

글꼴은 PDF 기본 Helvetica(영문·숫자)만 쓴다. 한국어 표 처리는 원문 PDF가 있을 때 실제 쪽으로 따로 검사한다.
좌표는 pdfplumber와 같이 '위에서부터(top)' 기준으로 받는다(쪽 높이 842).
"""
from __future__ import annotations

import zlib

H = 842.0


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def text(x: float, top: float, s: str, size: float = 9) -> str:
    return f"BT /F1 {size} Tf {x:.1f} {H - top - size:.1f} Td ({_esc(s)}) Tj ET"


def line(x0: float, t0: float, x1: float, t1: float) -> str:
    return f"{x0:.1f} {H - t0:.1f} m {x1:.1f} {H - t1:.1f} l S"


def image(name: str, x0: float, top: float, w: float, h: float) -> str:
    return f"q {w:.1f} 0 0 {h:.1f} {x0:.1f} {H - top - h:.1f} cm /{name} Do Q"


def table(x0: float, top: float, widths: list[float], row_h: float, cells: list[list[str | None]],
          merges: list[tuple[int, int, int, int]] = ()) -> list[str]:
    """격자 표. merges = (행, 열, 행 수, 열 수): 그 안쪽 선을 그리지 않는다. None 칸은 글자 없음."""
    xs = [x0]
    for w in widths:
        xs.append(xs[-1] + w)
    ys = [top + i * row_h for i in range(len(cells) + 1)]

    def merged(r: int, c: int) -> tuple | None:
        for m in merges:
            if m[0] <= r < m[0] + m[2] and m[1] <= c < m[1] + m[3]:
                return m
        return None

    ops = ["0.8 w"]
    for r in range(len(cells)):                      # 세로선(각 행 구간)
        for j, x in enumerate(xs):
            if 0 < j < len(xs) - 1:
                a, b = merged(r, j - 1), merged(r, j)
                if a and a is b:
                    continue
            ops.append(line(x, ys[r], x, ys[r + 1]))
    for i, y in enumerate(ys):                       # 가로선(각 열 구간)
        for c in range(len(widths)):
            if 0 < i < len(ys) - 1:
                a, b = merged(i - 1, c), merged(i, c)
                if a and a is b:
                    continue
            ops.append(line(xs[c], y, xs[c + 1], y))
    for r, row in enumerate(cells):
        for c, v in enumerate(row):
            if v:
                ops.append(text(xs[c] + 3, ys[r] + 4, v, 8))
    return ops


def make_pdf(pages: list[list[str]], images: dict[str, bytes] | None = None) -> bytes:
    """pages: 쪽마다 내용 명령 목록. images: 이름 → 8x8 RGB 원시 바이트(192바이트)."""
    images = images or {}
    objs: list[bytes] = []

    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)

    cat = add(b"")
    pages_id = add(b"")
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    img_ids = {}
    for name, raw in images.items():
        data = zlib.compress(raw)
        img_ids[name] = add(b"<< /Type /XObject /Subtype /Image /Width 8 /Height 8 /ColorSpace /DeviceRGB "
                            b"/BitsPerComponent 8 /Filter /FlateDecode /Length " + str(len(data)).encode()
                            + b" >>\nstream\n" + data + b"\nendstream")
    xobj = b" ".join(f"/{n} {i} 0 R".encode() for n, i in img_ids.items())
    kids = []
    for ops in pages:
        content = "\n".join(ops).encode("latin-1")
        cid = add(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream")
        kids.append(add(f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 595 842] "
                        f"/Resources << /Font << /F1 {font} 0 R >> ".encode()
                        + (b"/XObject << " + xobj + b" >> " if xobj else b"")
                        + f">> /Contents {cid} 0 R >>".encode()))
    objs[cat - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
    objs[pages_id - 1] = (f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] "
                          f"/Count {len(kids)} >>").encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, b in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + b + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offsets:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root {cat} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def rgb(seed: int) -> bytes:
    """8x8 RGB 이미지(시드마다 다른 바이트 → 다른 해시)."""
    return bytes((seed * 37 + i * 11) % 256 for i in range(8 * 8 * 3))
