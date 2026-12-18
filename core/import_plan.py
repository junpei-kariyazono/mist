"""
import_plan.py
===============
Importダイアログ（`ui/import_dialog.py`）の判断ロジックを集めた、Qtに依存しない純関数。

ダイアログは「左＝入力ファイル、右＝インポート後のSource名」を対応させて並べる
（FreeFileSync風）。タイル分割（`core/tiling.py`）するファイルは、1入力に対して
タイルごとの出力行が並ぶ。各出力がインポートできるか（ヘッダが読めるか・名前が空でないか・
目録や他の出力と同名にならないか）と、Importボタンを押せるかをここで決める。
ダイアログ側はこの結果を色・文言に写すだけなので、`QApplication`無しで tests/ から検証できる
（core/format_utils.py と同じ立ち位置）。

同名の規則は`TreeStore.import_las_files`の最後の砦と同じ`find_name_conflicts`
（core/tree_store.py）を使い、二重実装しない。

関数一覧：
──────────────────────────────────────
PointSummary         ：　入力ファイル1件のヘッダ要約（点数・サイズ・XY範囲・読めなかった理由）
read_point_summary   ：　LAS/LAZ・PLYのヘッダだけ読んで要約を返す（全点は読まない）
needs_bbox_scan      ：　タイル分割のためにXY範囲を全点から求める必要があるか（PLY）
with_scanned_bbox    ：　全点を読んでXY範囲を埋めた要約を返す
ImportItem           ：　インポートする入力ファイル1件（パス・元になる名前・タイルの格子）
grid_for             ：　要約とタイル設定から、そのファイルの格子を決める（分割しないならNone）
planned_outputs      ：　入力の並びを出力（分割時はタイルごと）の並びへ平らにする
check_import_names   ：　出力名ごとの問題文（空名・「.」入り・目録と衝突・並びの中で衝突）。問題無しはNone
entry_problem        ：　入力ファイルそのものの問題（ヘッダが読めない・タイルが多すぎる）
plan_outputs         ：　ダイアログに描く出力の並び（入力・タイル・名前・問題文）を組み立てる
can_import           ：　Importボタンを押せるか（1件以上あり、問題が無い）
format_import_count  ：　下部の件数ラベル "3 files → up to 27 sources · 1 problem"
format_file_size     ：　ファイルサイズを "12.3 MB" のように整形する
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from core.point_reader import read_point_header, scan_bbox_xy
from core.tiling import TileGrid, make_tile_grid, tile_name
from core.tree_store import find_name_conflicts, source_display_name

MAX_TILES_PER_FILE = 2500
"""1ファイルを分割できるタイル数の上限。小さすぎるタイルサイズで、表に数万行・
ディスクに数万ディレクトリができるのを防ぐ（50 mの格子で2.5 km四方に相当）。"""


@dataclass(frozen=True)
class PointSummary:
    """入力ファイル1件のヘッダ要約。読めなかった場合は`n_points`がNoneで`error`に理由。

    `bbox_xy` は (xmin, ymin, xmax, ymax)。タイル分割の格子の決定に使う。LASはヘッダの値、
    PLYはヘッダに無いのでNoneのまま始まり、必要になったら`with_scanned_bbox`で埋める。
    """
    n_points: int | None
    size_bytes: int | None
    error: str | None = None
    bbox_xy: tuple[float, float, float, float] | None = None


def read_point_summary(path: str | Path) -> PointSummary:
    """ヘッダだけを読み、点数・ファイルサイズ・（LASなら）XY範囲を返す。

    LASの`laspy.open`もPLYのヘッダ解析もヘッダしか読まないので、巨大なファイルでも一瞬で済む。
    例外は投げず、`error`に理由を入れて返す（ダイアログはその行を赤くするだけ）。
    """
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError as e:
        return PointSummary(None, None, f"Cannot access file ({e.strerror or e})")
    try:
        header = read_point_header(path)
    except Exception as e:   # laspy・PLY解析は壊れたヘッダで様々な例外を投げる
        return PointSummary(None, size, f"Cannot read header ({e})")
    return PointSummary(header.n_points, size, bbox_xy=header.bbox_xy)


def needs_bbox_scan(summary: PointSummary) -> bool:
    """タイル分割の格子を決めるのに、全点を読んでXY範囲を求める必要があるか。"""
    return summary.error is None and bool(summary.n_points) and summary.bbox_xy is None


def with_scanned_bbox(path: str | Path, summary: PointSummary) -> PointSummary:
    """全点を1回読んでXY範囲を埋めた要約を返す。読めなければ`error`を入れて返す。"""
    try:
        bbox = scan_bbox_xy(path)
    except Exception as e:
        return PointSummary(None, summary.size_bytes, f"Cannot read points ({e})")
    return PointSummary(summary.n_points, summary.size_bytes, bbox_xy=bbox)


@dataclass(frozen=True)
class ImportItem:
    """インポートする入力ファイル1件。`grid`がNoneなら分割しない。"""
    path: Path
    name: str
    grid: TileGrid | None = None


def grid_for(summary: PointSummary, tile_size: float | None) -> TileGrid | None:
    """タイル設定（Noneは分割オフ）とヘッダのXY範囲から格子を決める。
    ヘッダが読めない・点が無い・1タイルに収まるファイルは分割しない（None）。"""
    if tile_size is None or summary.bbox_xy is None or not summary.n_points:
        return None
    return make_tile_grid(*summary.bbox_xy, tile_size)


def planned_outputs(items: list[ImportItem]) -> list[tuple[int, int | None, str]]:
    """入力の並びを出力の並びへ平らにする。各要素は (入力の添字, タイル番号k or None, 出力名)。

    分割するファイルは全タイル（空になるかもしれない分も含む）を k 順に並べる。
    名前の前後の空白はここで落とす。
    """
    outputs: list[tuple[int, int | None, str]] = []
    for i, item in enumerate(items):
        base = item.name.strip()
        if item.grid is None:
            outputs.append((i, None, base))
        else:
            outputs.extend((i, k, tile_name(base, k, item.grid))
                           for k in range(item.grid.n_tiles))
    return outputs


def check_import_names(names: list[str], source_names: dict[int, str]) -> list[str | None]:
    """出力名ごとの問題文を返す（問題無しはNone）。前後の空白は落として判定する。

    - 空名 → "Name is empty"
    - 「.」を含む → "Name cannot contain '.'"（新しい名前は拡張子と見間違えられない形にする）
    - 目録と同名（`.las/.laz`・大小文字は無視、`source_name_key`）→ "Already in project (X)"
    - 並びの中で同名 → 先に現れたものを正とし、2つ目以降に "Same name as X"

    X はプロジェクトパネルと同じ表示名（`source_display_name`、拡張子なし）。
    """
    stripped = [n.strip() for n in names]
    problems: list[str | None] = [
        "Name is empty" if not n else "Name cannot contain '.'" if "." in n else None
        for n in stripped]
    rows = [i for i, p in enumerate(problems) if p is None]
    conflicts = find_name_conflicts([stripped[i] for i in rows], source_names)
    for i, c in zip(rows, conflicts):
        if c is not None:
            other = source_display_name(c[0])
            problems[i] = f"Already in project ({other})" if c[1] else f"Same name as {other}"
    return problems


def entry_problem(summary: PointSummary, grid: TileGrid | None) -> str | None:
    """入力ファイルそのものの問題文（無ければNone）。ある場合、そのファイルの出力は作らない。"""
    if summary.error:
        return summary.error
    if grid is not None and grid.n_tiles > MAX_TILES_PER_FILE:
        return (f"Too many tiles ({grid.n_tiles:,} > {MAX_TILES_PER_FILE:,}); "
                "use a larger tile size")
    return None


@dataclass(frozen=True)
class PlannedOutput:
    """ダイアログの出力1件。`tile`がNoneなら分割しないファイルそのもの（またはファイルの問題）。"""
    item: int
    tile: int | None
    name: str
    problem: str | None


def plan_outputs(items: list[ImportItem], summaries: list[PointSummary],
                 source_names: dict[int, str]) -> list[PlannedOutput]:
    """ダイアログに描く出力の並びを組み立てる（入力順、分割するファイルはタイルk順）。

    入力ファイルそのものに問題（`entry_problem`）があれば、そのファイルは問題文付きの1件だけに
    なり、名前は同名判定に加えない（読めないファイルの名前で他の行を赤くしないため）。
    """
    file_problems = [entry_problem(s, it.grid) for it, s in zip(items, summaries)]
    ok_items = [i for i, fp in enumerate(file_problems) if fp is None]
    ok_outputs = planned_outputs([items[i] for i in ok_items])
    name_problems = check_import_names([name for _, _, name in ok_outputs], source_names)

    by_item: dict[int, list[PlannedOutput]] = {}
    for (j, k, name), problem in zip(ok_outputs, name_problems):
        i = ok_items[j]
        by_item.setdefault(i, []).append(PlannedOutput(i, k, name, problem))
    out: list[PlannedOutput] = []
    for i, item in enumerate(items):
        if file_problems[i] is not None:
            out.append(PlannedOutput(i, None, item.name.strip(), file_problems[i]))
        else:
            out.extend(by_item[i])
    return out


def can_import(problems: list[str | None]) -> bool:
    """Importボタンを押せるか。1件以上あり、問題が1つも無いこと。"""
    return bool(problems) and all(p is None for p in problems)


def format_import_count(n_files: int, n_outputs: int, n_problems: int, any_split: bool) -> str:
    """下部の件数ラベル。分割するファイルがあれば空タイルは作らないので "up to" を付ける。"""
    if n_files == 0:
        return ""
    files = f"{n_files} file{'s' if n_files != 1 else ''}"
    sources = f"{'up to ' if any_split else ''}{n_outputs} source{'s' if n_outputs != 1 else ''}"
    text = f"{files} → {sources}"
    if n_problems:
        text += f" · {n_problems} problem{'s' if n_problems != 1 else ''}"
    return text


def format_file_size(n_bytes: int | None) -> str:
    """ファイルサイズを "512 B" / "12.3 KB" / "4.5 MB" / "1.2 GB" に整形する（1024進）。"""
    if n_bytes is None:
        return "—"
    size = float(n_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    raise AssertionError("unreachable")
