"""
object_properties.py
====================
右クリック「Properties...」ダイアログ（`ui/properties_dialog.py`）が並べる、ソース・個体
1件ぶんの (項目名, 値の文字列) を目録から組み立てるGUI非依存の純関数。

`core/object_table.py` と同じく目録（`Catalog`）のキャッシュだけを見て、`.npy` は開かない。
任意フィールド（`origin_path` / `imported_at` / `created_at` / `modified_at`）を持たない
古い目録の値は `MISSING` で表示する。

関数一覧：
──────────────────────────────────────
format_timestamp   ：　目録のUTC時刻（RFC 3339）をローカル時刻の "YYYY-MM-DD HH:MM:SS" にする
source_properties  ：　ソース1件の (項目名, 値) の一覧
tree_properties    ：　個体1件の (項目名, 値) の一覧。Sourcesは点数降順で1行ずつ（改行区切り）
"""

from __future__ import annotations

from datetime import datetime, timezone

from core.object_table import (
    estimate_source_bytes, estimate_tree_bytes, format_bytes,
)
from core.project_store import BBox, Catalog
from core.tree_store import source_display_name

MISSING = "—"


def format_timestamp(value: str | None, tz=None) -> str:
    """目録のUTC時刻をローカル時刻（`tz`省略時はOSの時刻帯）の秒精度の文字列にする。

    Noneは`MISSING`。読めない文字列は落とさずそのまま返す。
    """
    if not value:
        return MISSING
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S")


def _fmt_xyz(values) -> str:
    return ", ".join(f"{v:.2f}" for v in values)


def _geometry_rows(bbox: BBox) -> list[tuple[str, str]]:
    (x0, y0, z0), (x1, y1, z1) = bbox
    return [
        ("Size X / Y / Z (m)", _fmt_xyz((x1 - x0, y1 - y0, z1 - z0))),
        ("Center X / Y (m)", _fmt_xyz(((x0 + x1) / 2, (y0 + y1) / 2))),
        ("BBox min", _fmt_xyz((x0, y0, z0))),
        ("BBox max", _fmt_xyz((x1, y1, z1))),
    ]


def _pct(part: int, total: int) -> str:
    return "0.0%" if total == 0 else f"{part / total * 100:.1f}%"


def source_properties(cat: Catalog, source_id: int) -> list[tuple[str, str]]:
    """ソース1件の (項目名, 値) の一覧。`source_id`が目録に無ければKeyError。"""
    entry = cat.sources[source_id]
    n_unassigned = entry.n_points - entry.n_assigned
    n_trees = sum(1 for t in cat.trees.values() if source_id in t.sources)
    return [
        ("Name", source_display_name(entry.name)),
        ("ID", str(source_id)),
        ("Original file", entry.origin_path or MISSING),
        ("Imported", format_timestamp(entry.imported_at)),
        ("Points", f"{entry.n_points:,}"),
        ("Unassigned", f"{n_unassigned:,} ({_pct(n_unassigned, entry.n_points)})"),
        ("Trees", str(n_trees)),
        *_geometry_rows(entry.bbox),
        ("Est. memory", format_bytes(estimate_source_bytes(n_unassigned))),
        ("Ref", entry.ref or MISSING),
    ]


def tree_properties(cat: Catalog, tree_id: int) -> list[tuple[str, str]]:
    """個体1件の (項目名, 値) の一覧。`tree_id`が目録に無ければKeyError。

    Sourcesは寄与の多い順（同数はsource_id昇順）に `名前: n pts (pct%)` を改行でつなぐ。
    目録に無いsource_idは `#sid` で表す（落とさない）。
    """
    entry = cat.trees[tree_id]
    total = sum(entry.sources.values())
    lines = []
    for sid in sorted(entry.sources, key=lambda s: (-entry.sources[s], s)):
        n = entry.sources[sid]
        name = source_display_name(cat.sources[sid].name) if sid in cat.sources else f"#{sid}"
        lines.append(f"{name}: {n:,} pts ({_pct(n, total)})")
    return [
        ("Name", entry.name),
        ("ID", str(tree_id)),
        ("Created", format_timestamp(entry.created_at)),
        ("Modified", format_timestamp(entry.modified_at)),
        ("Points", f"{entry.n_points:,}"),
        (f"Sources ({len(entry.sources)})", "\n".join(lines) if lines else MISSING),
        *_geometry_rows(entry.bbox),
        ("Est. memory", format_bytes(estimate_tree_bytes(entry.n_points))),
        ("Ref", entry.ref or "(unsaved)"),
    ]
