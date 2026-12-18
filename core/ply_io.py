"""
ply_io.py
==========
PLY点群ファイルからXYZだけをチャンク単位で読む、numpyだけの小さな読み取り器。

MISTが取り込むのは座標だけ（LASと同じ、developer_guide.md §8.1）なので、`vertex`要素の
`x`/`y`/`z`だけを float64 の (n, 3) で返す。色・法線などの他のプロパティは読み飛ばし、
`face`など`vertex`より後ろの要素は読まない。外部ライブラリ（plyfile等）を足さないのは、
必要なのがこの範囲だけで、配布用exe（packaging/mist.spec）の依存を増やさないため。

対応する形式:
- `format ascii 1.0` / `binary_little_endian 1.0` / `binary_big_endian 1.0`
- プロパティの型: char/uchar/short/ushort/int/uint/float/double と int8〜float64 の別名
- `vertex`より前に別の要素があってもよい（バイナリでは、その要素にlistプロパティが無いこと）

対応しないもの（`PlyFormatError`）: `vertex`要素の無いファイル、`x`/`y`/`z`の欠けた
`vertex`、`vertex`要素自体のlistプロパティ、途中で切れたファイル。

全点をメモリに載せないよう、`iter_ply_xyz`はチャンクごとにファイルから読む
（バイナリは`np.fromfile`、ASCIIは行を区切って`np.loadtxt`）。

関数一覧：
──────────────────────────────────────
PlyFormatError    ：　読めないPLY（ValueErrorの派生）
PlyHeader         ：　ヘッダの解析結果（形式・要素・データ開始位置）
read_ply_header   ：　ヘッダだけを読んで解析する
ply_vertex_count  ：　頂点数（＝点数）
iter_ply_xyz      ：　頂点のXYZを (n, 3) float64 のチャンクで順に返す
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from typing import Iterator

import numpy as np

_MAX_HEADER_BYTES = 1 << 20   # 壊れたファイル・PLYでないファイルを延々読まないための上限

_TYPES = {
    "char": "i1", "int8": "i1",
    "uchar": "u1", "uint8": "u1",
    "short": "i2", "int16": "i2",
    "ushort": "u2", "uint16": "u2",
    "int": "i4", "int32": "i4",
    "uint": "u4", "uint32": "u4",
    "float": "f4", "float32": "f4",
    "double": "f8", "float64": "f8",
}
_FORMATS = {"ascii": None, "binary_little_endian": "<", "binary_big_endian": ">"}


class PlyFormatError(ValueError):
    """PLYとして読めない、またはMISTが対応しない形のPLY。"""


@dataclass
class _Element:
    name: str
    count: int
    props: list[tuple[str, str | None]] = field(default_factory=list)  # (名前, 型) / listは型None

    @property
    def has_list(self) -> bool:
        return any(t is None for _, t in self.props)


@dataclass(frozen=True)
class PlyHeader:
    fmt: str                     # "ascii" / "binary_little_endian" / "binary_big_endian"
    elements: tuple[_Element, ...]
    data_offset: int             # end_header行の直後のバイト位置
    header_lines: int            # end_header行までの行数（ASCIIの読み飛ばし用）

    @property
    def vertex_index(self) -> int:
        for i, e in enumerate(self.elements):
            if e.name == "vertex":
                return i
        raise PlyFormatError("PLY file has no 'vertex' element")

    @property
    def vertex(self) -> _Element:
        return self.elements[self.vertex_index]


def read_ply_header(path: str | Path) -> PlyHeader:
    """ヘッダだけを読んで解析する。`vertex`要素とその`x`/`y`/`z`があることまで確かめる。"""
    with open(path, "rb") as f:
        magic = f.readline()
        if magic.rstrip(b"\r\n") != b"ply":
            raise PlyFormatError("Not a PLY file (missing 'ply' signature)")
        fmt = None
        elements: list[_Element] = []
        n_lines = 1
        while True:
            raw = f.readline()
            n_lines += 1
            if not raw or f.tell() > _MAX_HEADER_BYTES:
                raise PlyFormatError("PLY header has no 'end_header'")
            words = raw.decode("ascii", errors="replace").split()
            if not words or words[0] in ("comment", "obj_info"):
                continue
            key = words[0]
            if key == "end_header":
                break
            if key == "format":
                if len(words) < 2 or words[1] not in _FORMATS:
                    raise PlyFormatError(f"Unsupported PLY format: {' '.join(words[1:])}")
                fmt = words[1]
            elif key == "element":
                if len(words) != 3 or not words[2].isdigit():
                    raise PlyFormatError(f"Bad PLY element line: {raw!r}")
                elements.append(_Element(words[1], int(words[2])))
            elif key == "property":
                if not elements:
                    raise PlyFormatError("PLY property before any element")
                if len(words) >= 2 and words[1] == "list":
                    if len(words) != 5:
                        raise PlyFormatError(f"Bad PLY property line: {raw!r}")
                    elements[-1].props.append((words[4], None))
                else:
                    if len(words) != 3 or words[1] not in _TYPES:
                        raise PlyFormatError(f"Unsupported PLY property: {' '.join(words[1:])}")
                    elements[-1].props.append((words[2], _TYPES[words[1]]))
            else:
                raise PlyFormatError(f"Unknown PLY header line: {raw!r}")
        data_offset = f.tell()

    if fmt is None:
        raise PlyFormatError("PLY header has no 'format' line")
    header = PlyHeader(fmt, tuple(elements), data_offset, n_lines)
    vertex = header.vertex
    names = [n for n, _ in vertex.props]
    missing = [c for c in ("x", "y", "z") if c not in names]
    if missing:
        raise PlyFormatError(f"PLY vertex has no {'/'.join(missing)} property")
    if vertex.has_list:
        raise PlyFormatError("PLY vertex element with list properties is not supported")
    if fmt != "ascii":
        for e in header.elements[:header.vertex_index]:
            if e.has_list:
                raise PlyFormatError(
                    f"Binary PLY with a list property in '{e.name}' before 'vertex' is not supported")
    return header


def ply_vertex_count(path: str | Path) -> int:
    return read_ply_header(path).vertex.count


def _binary_dtype(element: _Element, endian: str) -> np.dtype:
    # プロパティ名が重複しても壊れないよう、フィールド名は位置で付ける
    return np.dtype([(f"p{i}", endian + t) for i, (_, t) in enumerate(element.props)])


def iter_ply_xyz(path: str | Path, chunk_size: int) -> Iterator[np.ndarray]:
    """頂点のXYZを、最大`chunk_size`点ずつの (n, 3) float64 で順に返す。"""
    header = read_ply_header(path)
    vertex = header.vertex
    names = [n for n, _ in vertex.props]
    cols = [names.index(c) for c in ("x", "y", "z")]
    total = vertex.count
    if total == 0:
        return

    if header.fmt == "ascii":
        with open(path, "r", encoding="ascii", errors="replace", newline=None) as f:
            for _ in islice(f, header.header_lines):
                pass
            for e in header.elements[:header.vertex_index]:
                for _ in islice(f, e.count):
                    pass
            remaining = total
            while remaining:
                n = min(chunk_size, remaining)
                lines = list(islice(f, n))
                if len(lines) < n:
                    raise PlyFormatError("PLY file ends before all vertices were read")
                try:
                    xyz = np.loadtxt(lines, usecols=cols, dtype=np.float64, ndmin=2)
                except ValueError as e:
                    raise PlyFormatError(f"Bad PLY vertex data ({e})") from e
                if len(xyz) != n:
                    raise PlyFormatError("Bad PLY vertex data (blank or short lines)")
                remaining -= n
                yield xyz
        return

    endian = _FORMATS[header.fmt]
    offset = header.data_offset
    for e in header.elements[:header.vertex_index]:
        offset += e.count * _binary_dtype(e, endian).itemsize
    dtype = _binary_dtype(vertex, endian)
    fields = [f"p{c}" for c in cols]
    with open(path, "rb") as f:
        f.seek(offset)
        remaining = total
        while remaining:
            n = min(chunk_size, remaining)
            rec = np.fromfile(f, dtype=dtype, count=n)
            if len(rec) < n:
                raise PlyFormatError("PLY file ends before all vertices were read")
            xyz = np.empty((n, 3), dtype=np.float64)
            for j, name in enumerate(fields):
                xyz[:, j] = rec[name]
            remaining -= n
            yield xyz
