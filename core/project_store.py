"""
project_store.py
=================
新しいプロジェクト永続層（`docs/data_structure.md` json_version: 2）。

**このモジュールはまだアプリに接続されていない（フェーズ 2a: 追加のみ）。**
`core/project_io.py`（旧形式・`.npz`）はフェーズ 2b で削除されるまで残る。
`main.py` / `core/tree_store.py` / `ui/` はこのモジュールを参照しない。

ディレクトリ構造（docs/data_structure.md §2）:
──────────────────────────────────────
<project_folder>/
├── project.json                     - json_version: 2 のプロジェクトメタデータ
├── Sources/
│   └── 0001/                        - ゼロ埋め4桁のsource_id（表示名はproject.jsonのみが持つ）
│       ├── xyz.npy                  - (N,3) float64  不変（インポート時に確定）
│       └── assignment.npy           - (N,)  int32    0=未分類, n>0=個体n
└── Trees/
    └── 0001/                        - ゼロ埋め4桁のtree_id
        ├── xyz.npy                  - (M,3) float64  Sourcesからのコピー（キャッシュ）
        ├── source_id.npy            - (M,)  uint16   各点の由来ソースID（1以上）
        └── local_id.npy             - (M,)  int32    由来ソース内でのインデックス

すべての書き込みは「一時ファイル → os.fsync → os.replace」で行う（§7.3）。
既存ファイルへの直接上書き・mmap_mode="r+"での部分書き込みは行わない（§7.2 に理由がある）。
複数ファイルにまたがる一括コミット（§7.4 マニフェスト方式）はこのフェーズのスコープ外。

関数一覧：
──────────────────────────────────────
[project.json]
load_project_json      ：　project.jsonを読み込みProjectMetaを返す。json_versionが無い/
                          未知の場合はUnsupportedProjectVersionErrorを送出する（§9）
save_project_json      ：　ProjectMetaをproject.jsonへアトミックに書き出す（§7.3）

[Sources npy]
source_dir              ：　Sources/<source_id 0埋め>/ のパスを返す
load_source_xyz         ：　Sources/<id>/xyz.npyを読み込む
load_source_assignment  ：　Sources/<id>/assignment.npyを読み込む
save_source_arrays      ：　xyz.npy/assignment.npyを両方アトミックに書き出す（インポート後の初回書き込み用）
save_source_assignment  ：　assignment.npyのみをアトミックに書き換える（§7.2の書き戻しに使う実体）

[Trees npy]
tree_dir                ：　Trees/<tree_id 0埋め>/ のパスを返す
load_tree_arrays        ：　Trees/<id>/{xyz,source_id,local_id}.npyを読み込む
save_tree_arrays        ：　3ファイルをアトミックに全書き換えする（source_id昇順にソートしてから書く、§5末尾/§7.1）

[LASインポート]
import_las_to_npy       ：　LASファイルをdst_dir直下にxyz.npy(open_memmapで直接書き込み、
                          全点をRAMに載せない)+assignment.npy(ゼロ配列)として書き出す（§11.3）

[検証]
ValidationIssue         ：　1件の不整合を表すdataclass（invariant番号・メッセージ・関連id）
ValidationResult         ：　ValidationIssueのリスト+ok(bool)
validate_light           ：　不変条件1〜4, 6, 9, 10を検査する（json要約とnpyの長さ/小さい配列の
                          全走査のみ。Sources/Trees双方のxyz.npyは読まない、軽量）
validate_deep            ：　不変条件5, 8を検査する（全点の相互照合、重い。明示的に呼んだ時のみ）
validate_project         ：　validate_lightのラッパー。deep=Trueでvalidate_deepも合わせて実行する
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import laspy
import numpy as np


PROJECT_JSON_VERSION = 2
PROJECT_JSON_NAME = "project.json"
SOURCES_DIRNAME = "Sources"
TREES_DIRNAME = "Trees"
ID_DIR_WIDTH = 4  # ゼロ埋め幅（表示上の都合。IDがこれを超えれば自然に桁が増える。§2.1）

CHUNK_SIZE = 500_000  # LASインポートのチャンクサイズ（core/las_io.pyのCHUNK_SIZEと同じ値）

BBox = tuple[tuple[float, float, float], tuple[float, float, float]]  # (min, max)


class UnsupportedProjectVersionError(Exception):
    """project.jsonにjson_versionが無い、または未知のバージョンの場合に送出する（§9）。

    旧形式（`.npz`ベース、json_versionキー無し）との互換コードは持たない。
    黙って部分的に読み込んではならず、常にこの例外で読み込みを中止する。
    """


# ──────────────────────────────────────
# project.json のデータモデル
# ──────────────────────────────────────

@dataclass
class SourceMeta:
    name: str
    n_points: int
    n_assigned: int
    bbox: BBox


@dataclass
class TreeMeta:
    name: str
    n_points: int
    sources: dict[int, int]  # source_id -> そのソース由来の点数
    bbox: BBox


@dataclass
class ProjectMeta:
    json_version: int = PROJECT_JSON_VERSION
    next_source_id: int = 1
    next_tree_id: int = 1
    sources: dict[int, SourceMeta] = field(default_factory=dict)
    trees: dict[int, TreeMeta] = field(default_factory=dict)


# ──────────────────────────────────────
# アトミック書き込み（§7.3）
# ──────────────────────────────────────

def _atomic_write_bytes(path: Path, data: bytes):
    """一時ファイルへ書いてfsyncし、os.replaceで置き換える。既存ファイルの直接上書きはしない。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + f".tmp{os.getpid()}")
    with open(tmp_path, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, path)


def _atomic_save_npy(path: Path, array: np.ndarray):
    """np.saveの結果を一時ファイルへ書いてfsyncし、os.replaceで置き換える。

    np.save(path_str, arr)は拡張子が".npy"でないと自動で".npy"を付け足してしまうため、
    tmp用のファイル名をそのまま渡すと意図しないパスに書かれる。ファイルオブジェクトを
    渡せばその補完は起きないため、openしたファイルハンドルへ書き込む。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + f".tmp{os.getpid()}")
    with open(tmp_path, "wb") as f:
        np.save(f, array)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, path)


# ──────────────────────────────────────
# project.json
# ──────────────────────────────────────

def _bbox_to_json(bbox: BBox) -> list[list[float]]:
    return [list(bbox[0]), list(bbox[1])]


def _bbox_from_json(raw) -> BBox:
    lo, hi = raw
    return (tuple(float(v) for v in lo), tuple(float(v) for v in hi))


def load_project_json(folder: str | Path) -> ProjectMeta:
    """project.jsonを読み込みProjectMetaを返す。

    json_versionキーが無い場合（旧形式）、または既知でないバージョンの場合は
    UnsupportedProjectVersionErrorを送出し、部分的な読み込みは行わない（§9）。
    """
    path = Path(folder) / PROJECT_JSON_NAME
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    version = data.get("json_version")
    if version != PROJECT_JSON_VERSION:
        raise UnsupportedProjectVersionError(
            f"このプロジェクトは対応していない形式です（json_version={version!r}）。"
            "元のLASファイルから新規プロジェクトを作成してください。"
        )

    sources = {
        int(sid): SourceMeta(
            name=s["name"],
            n_points=int(s["n_points"]),
            n_assigned=int(s["n_assigned"]),
            bbox=_bbox_from_json(s["bbox"]),
        )
        for sid, s in data.get("sources", {}).items()
    }
    trees = {
        int(tid): TreeMeta(
            name=t["name"],
            n_points=int(t["n_points"]),
            sources={int(sid): int(n) for sid, n in t["sources"].items()},
            bbox=_bbox_from_json(t["bbox"]),
        )
        for tid, t in data.get("trees", {}).items()
    }
    return ProjectMeta(
        json_version=version,
        next_source_id=int(data["next_source_id"]),
        next_tree_id=int(data["next_tree_id"]),
        sources=sources,
        trees=trees,
    )


def save_project_json(folder: str | Path, meta: ProjectMeta):
    """ProjectMetaをproject.jsonへアトミックに書き出す。

    色（source_colors/tree_colors）とview_state（表示/非表示・ロック・クリップ）は
    このスキーマに含まれない＝保存しない（§3.2、現行project_io.pyと同じ方針）。
    """
    data = {
        "json_version": meta.json_version,
        "next_source_id": meta.next_source_id,
        "next_tree_id": meta.next_tree_id,
        "sources": {
            str(sid): {
                "name": s.name,
                "n_points": s.n_points,
                "n_assigned": s.n_assigned,
                "bbox": _bbox_to_json(s.bbox),
            }
            for sid, s in meta.sources.items()
        },
        "trees": {
            str(tid): {
                "name": t.name,
                "n_points": t.n_points,
                "sources": {str(sid): n for sid, n in t.sources.items()},
                "bbox": _bbox_to_json(t.bbox),
            }
            for tid, t in meta.trees.items()
        },
    }
    text = json.dumps(data, ensure_ascii=False, indent=2)
    _atomic_write_bytes(Path(folder) / PROJECT_JSON_NAME, text.encode("utf-8"))


# ──────────────────────────────────────
# Sources npy
# ──────────────────────────────────────

def source_dir(folder: str | Path, source_id: int) -> Path:
    return Path(folder) / SOURCES_DIRNAME / f"{source_id:0{ID_DIR_WIDTH}d}"


def load_source_xyz(folder: str | Path, source_id: int, mmap: bool = False) -> np.ndarray:
    """Sources/<id>/xyz.npy を読み込む。mmap=Trueならmmap_mode="r"で読む（読み取り専用のみ許可、§7.2）。"""
    path = source_dir(folder, source_id) / "xyz.npy"
    return np.load(path, mmap_mode="r" if mmap else None)


def load_source_assignment(folder: str | Path, source_id: int, mmap: bool = False) -> np.ndarray:
    """Sources/<id>/assignment.npy を読み込む。"""
    path = source_dir(folder, source_id) / "assignment.npy"
    return np.load(path, mmap_mode="r" if mmap else None)


def save_source_arrays(folder: str | Path, source_id: int, xyz: np.ndarray, assignment: np.ndarray):
    """xyz.npy/assignment.npyを両方アトミックに書き出す（dtypeは§2.3の表に従う）。

    xyzは不変の真値（§4）のため、通常はソース新規作成時（インポート直後）にのみ呼ぶ。
    assignmentだけを更新したい場合はsave_source_assignmentを使う（xyz.npyに触れない）。
    """
    d = source_dir(folder, source_id)
    _atomic_save_npy(d / "xyz.npy", np.ascontiguousarray(xyz, dtype=np.float64))
    _atomic_save_npy(d / "assignment.npy", np.ascontiguousarray(assignment, dtype=np.int32))


def save_source_assignment(folder: str | Path, source_id: int, assignment: np.ndarray):
    """assignment.npyのみをアトミックに書き換える（xyz.npyには一切触れない、§7.2）。

    mmap_mode="r+"による部分書き込みは使わない。呼び出し側で全量のassignment配列を
    組み立てて渡すこと（読み込み→変更→アトミック置換、という§7.2の方式そのもの）。
    """
    path = source_dir(folder, source_id) / "assignment.npy"
    _atomic_save_npy(path, np.ascontiguousarray(assignment, dtype=np.int32))


# ──────────────────────────────────────
# Trees npy
# ──────────────────────────────────────

def tree_dir(folder: str | Path, tree_id: int) -> Path:
    return Path(folder) / TREES_DIRNAME / f"{tree_id:0{ID_DIR_WIDTH}d}"


def load_tree_arrays(folder: str | Path, tree_id: int, mmap: bool = False
                      ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Trees/<id>/{xyz,source_id,local_id}.npy を読み込む。戻り値は(xyz, source_id, local_id)。"""
    d = tree_dir(folder, tree_id)
    mode = "r" if mmap else None
    xyz = np.load(d / "xyz.npy", mmap_mode=mode)
    source_id_arr = np.load(d / "source_id.npy", mmap_mode=mode)
    local_id_arr = np.load(d / "local_id.npy", mmap_mode=mode)
    return xyz, source_id_arr, local_id_arr


def save_tree_arrays(folder: str | Path, tree_id: int,
                      xyz: np.ndarray, source_id_arr: np.ndarray, local_id_arr: np.ndarray):
    """3ファイルをアトミックに全書き換えする（§7.1: 個体は差分更新せず毎回全書き換え）。

    書き出す前にsource_id昇順（stable）に並べ替える。これは局所性のための実装上の
    約束であり、読み込み側はこの順序に依存してはならない（§5末尾）。
    """
    n = len(xyz)
    if len(source_id_arr) != n or len(local_id_arr) != n:
        raise ValueError(
            f"tree {tree_id}: xyz/source_id/local_id の長さが揃っていない "
            f"({n}, {len(source_id_arr)}, {len(local_id_arr)})"
        )
    order = np.argsort(np.asarray(source_id_arr), kind="stable")
    d = tree_dir(folder, tree_id)
    _atomic_save_npy(d / "xyz.npy", np.ascontiguousarray(xyz, dtype=np.float64)[order])
    _atomic_save_npy(d / "source_id.npy", np.ascontiguousarray(source_id_arr, dtype=np.uint16)[order])
    _atomic_save_npy(d / "local_id.npy", np.ascontiguousarray(local_id_arr, dtype=np.int32)[order])


# ──────────────────────────────────────
# LASインポート（§11.3）
# ──────────────────────────────────────

def import_las_to_npy(path: str | Path, dst_dir: str | Path,
                       on_progress: Optional[Callable[[int, int], None]] = None) -> dict:
    """LASファイルをdst_dir直下にxyz.npy/assignment.npyとして書き出す。

    現行core.las_io.load_lasはチャンクをPythonリストに溜めてからnp.vstackするため、
    書き込み直前に全点分のメモリが一瞬2倍になる。ここではnp.lib.format.open_memmapで
    最終形状のxyz.npyを先に確保し、チャンクをそこへ直接書き込むことでピークメモリを
    1チャンク分まで下げる（全点をRAMに載せない）。

    assignment.npyはゼロ配列（全点未分類）として同時に作成する。source_id/tree_idの
    採番やproject.jsonの更新はこの関数の責務ではない（呼び出し側が行う）。

    Parameters
    ----------
    path : インポート元のLAS/LAZファイル
    dst_dir : 書き出し先ディレクトリ（例: Sources/0003/）。無ければ作成する
    on_progress : callable(points_done, points_total), optional

    Returns
    -------
    dict with keys:
        "n_points" : int
        "bbox"     : ((x_min,y_min,z_min), (x_max,y_max,z_max))
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Not found: {path}")
    dst_dir = Path(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)

    xyz_path = dst_dir / "xyz.npy"
    tmp_xyz_path = xyz_path.with_name(xyz_path.name + f".tmp{os.getpid()}")

    with open(path, "rb") as f, laspy.LasReader(f) as reader:
        total = reader.header.point_count
        mm = np.lib.format.open_memmap(
            str(tmp_xyz_path), mode="w+", dtype=np.float64, shape=(total, 3)
        )
        try:
            mins = np.full(3, np.inf)
            maxs = np.full(3, -np.inf)
            done = 0
            for chunk in reader.chunk_iterator(CHUNK_SIZE):
                n = len(chunk)
                chunk_xyz = np.empty((n, 3), dtype=np.float64)
                chunk_xyz[:, 0] = chunk.x
                chunk_xyz[:, 1] = chunk.y
                chunk_xyz[:, 2] = chunk.z
                mm[done:done + n] = chunk_xyz
                if n > 0:
                    mins = np.minimum(mins, chunk_xyz.min(axis=0))
                    maxs = np.maximum(maxs, chunk_xyz.max(axis=0))
                done += n
                if on_progress:
                    on_progress(done, total)
            mm.flush()
        finally:
            del mm  # ファイルハンドルを明示的に解放してからreplaceする（Windowsでの掴み残し対策）

    os.replace(tmp_xyz_path, xyz_path)

    _atomic_save_npy(dst_dir / "assignment.npy", np.zeros(total, dtype=np.int32))

    if total == 0:
        bbox: BBox = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    else:
        bbox = (tuple(float(v) for v in mins), tuple(float(v) for v in maxs))
    return {"n_points": int(total), "bbox": bbox}


# ──────────────────────────────────────
# 検証（§5, §7.6）
# ──────────────────────────────────────

@dataclass
class ValidationIssue:
    """1件の不整合。invariantはdocs/data_structure.md §5の番号（1〜11）。
    構造的な問題（ファイル欠損等、番号を持たない）はNoneとする。"""
    invariant: Optional[int]
    message: str
    source_id: Optional[int] = None
    tree_id: Optional[int] = None


@dataclass
class ValidationResult:
    ok: bool
    issues: list[ValidationIssue] = field(default_factory=list)


def _missing_files(paths: list[Path]) -> list[Path]:
    return [p for p in paths if not p.exists()]


def validate_light(folder: str | Path, meta: ProjectMeta) -> ValidationResult:
    """不変条件 1〜4, 6, 9, 10 を検査する（§5, §7.6）。

    project.jsonのサマリと、npyの長さ・小さい配列（assignment/source_id/local_id）の
    全走査のみで判定する。Sources/Trees双方のxyz.npy（大きいfloat64配列）は読まない
    ため軽量。不変条件5, 8（全点の相互照合）はvalidate_deepで別途行う。
    """
    folder = Path(folder)
    issues: list[ValidationIssue] = []

    for source_id, smeta in meta.sources.items():
        d = source_dir(folder, source_id)
        xyz_path, assign_path = d / "xyz.npy", d / "assignment.npy"
        missing = _missing_files([xyz_path, assign_path])
        if missing:
            issues.append(ValidationIssue(
                None, f"ファイルが見つかりません: {[str(p) for p in missing]}",
                source_id=source_id,
            ))
            continue

        xyz_len = np.load(xyz_path, mmap_mode="r").shape[0]
        assignment = np.load(assign_path, mmap_mode="r")
        assign_len = assignment.shape[0]
        # 不変条件1: len(xyz) == len(assignment) == sources[sid].n_points
        if not (xyz_len == assign_len == smeta.n_points):
            issues.append(ValidationIssue(
                1,
                f"点数が一致しません: xyz={xyz_len}, assignment={assign_len}, "
                f"project.json.n_points={smeta.n_points}",
                source_id=source_id,
            ))
        # 不変条件9: assignment >= 0 が常に成り立つ（Remain廃止済み、負値は存在しない）
        if assign_len and not bool((assignment >= 0).all()):
            issues.append(ValidationIssue(
                9, "assignment.npyに負の値が含まれています", source_id=source_id,
            ))

    for tree_id, tmeta in meta.trees.items():
        d = tree_dir(folder, tree_id)
        xyz_path = d / "xyz.npy"
        sid_path = d / "source_id.npy"
        lid_path = d / "local_id.npy"
        missing = _missing_files([xyz_path, sid_path, lid_path])
        if missing:
            issues.append(ValidationIssue(
                None, f"ファイルが見つかりません: {[str(p) for p in missing]}",
                tree_id=tree_id,
            ))
            continue

        xyz_len = np.load(xyz_path, mmap_mode="r").shape[0]
        source_id_arr = np.load(sid_path, mmap_mode="r")
        local_id_arr = np.load(lid_path, mmap_mode="r")
        sid_len, lid_len = source_id_arr.shape[0], local_id_arr.shape[0]
        # 不変条件2: xyz/source_id/local_idが同じ長さM、かつM == trees[tid].n_points
        if not (xyz_len == sid_len == lid_len == tmeta.n_points):
            issues.append(ValidationIssue(
                2,
                f"点数が一致しません: xyz={xyz_len}, source_id={sid_len}, "
                f"local_id={lid_len}, project.json.n_points={tmeta.n_points}",
                tree_id=tree_id,
            ))
        # 不変条件3: sum(trees[tid].sources.values()) == trees[tid].n_points
        if sum(tmeta.sources.values()) != tmeta.n_points:
            issues.append(ValidationIssue(
                3,
                f"project.json内でsourcesの点数合計({sum(tmeta.sources.values())})と"
                f"n_points({tmeta.n_points})が一致しません",
                tree_id=tree_id,
            ))

        if sid_len == 0:
            continue

        # 不変条件10: source_id >= 1（0は無効値センチネル）
        if not bool((source_id_arr >= 1).all()):
            issues.append(ValidationIssue(
                10, "source_id.npyに0以下の値が含まれています", tree_id=tree_id,
            ))

        unique_sids = np.unique(np.asarray(source_id_arr)).tolist()
        # 不変条件4: np.unique(source_id)の集合 == trees[tid].sourcesのキー集合
        if set(unique_sids) != set(tmeta.sources.keys()):
            issues.append(ValidationIssue(
                4,
                f"source_id.npyに出現するソース集合{sorted(unique_sids)}と"
                f"project.jsonのsourcesキー集合{sorted(tmeta.sources.keys())}が一致しません",
                tree_id=tree_id,
            ))

        # 不変条件6: 各local_id[i] < sources[source_id[i]].n_points
        source_id_np = np.asarray(source_id_arr)
        local_id_np = np.asarray(local_id_arr)
        for sid in unique_sids:
            group_max = int(local_id_np[source_id_np == sid].max())
            n_points = meta.sources[sid].n_points if sid in meta.sources else None
            if n_points is None:
                # 不変条件6はsource_id[i]がproject.json.sourcesに実在する前提の条件のため、
                # 参照先ソース自体が存在しないのは番号を持たない構造的な不整合として扱う。
                issues.append(ValidationIssue(
                    None, f"source_id={sid} はproject.json.sourcesに存在しません",
                    tree_id=tree_id, source_id=sid,
                ))
            elif group_max >= n_points:
                issues.append(ValidationIssue(
                    6,
                    f"local_idがソース点数を超えています: max local_id={group_max} >= "
                    f"source {sid} の n_points={n_points}",
                    tree_id=tree_id, source_id=sid,
                ))

    return ValidationResult(ok=not issues, issues=issues)


def validate_deep(folder: str | Path, meta: ProjectMeta) -> ValidationResult:
    """不変条件 5, 8 を検査する（全点の相互照合、重い。明示的に呼んだ時のみ実行すること）。

    5: 各(source_id[i], local_id[i])についてSources/<source_id[i]>/assignment.npy[local_id[i]] == tid
    8: Trees/<tid>/xyz.npy[i] == Sources/<source_id[i]>/xyz.npy[local_id[i]]

    参照されるSourceのxyz.npy/assignment.npyはmmap_mode="r"で読み、同じsource_idが
    複数の個体から参照される場合に備えてプロセス内でキャッシュする。
    """
    folder = Path(folder)
    issues: list[ValidationIssue] = []
    source_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def _get_source(sid: int) -> Optional[tuple[np.ndarray, np.ndarray]]:
        if sid not in source_cache:
            d = source_dir(folder, sid)
            xyz_path, assign_path = d / "xyz.npy", d / "assignment.npy"
            if not xyz_path.exists() or not assign_path.exists():
                source_cache[sid] = None
            else:
                source_cache[sid] = (
                    np.load(xyz_path, mmap_mode="r"),
                    np.load(assign_path, mmap_mode="r"),
                )
        return source_cache[sid]

    for tree_id in meta.trees:
        d = tree_dir(folder, tree_id)
        xyz_path, sid_path, lid_path = d / "xyz.npy", d / "source_id.npy", d / "local_id.npy"
        if _missing_files([xyz_path, sid_path, lid_path]):
            continue  # validate_lightで既に報告済み

        tree_xyz = np.load(xyz_path, mmap_mode="r")
        source_id_arr = np.asarray(np.load(sid_path, mmap_mode="r"))
        local_id_arr = np.asarray(np.load(lid_path, mmap_mode="r"))

        for sid in np.unique(source_id_arr).tolist():
            group_mask = source_id_arr == sid
            group_local_ids = local_id_arr[group_mask]

            src = _get_source(sid)
            if src is None:
                issues.append(ValidationIssue(
                    5, f"参照先ソース {sid} のnpyが見つかりません",
                    tree_id=tree_id, source_id=sid,
                ))
                continue
            src_xyz, src_assignment = src

            out_of_range = group_local_ids >= len(src_assignment)
            if out_of_range.any():
                issues.append(ValidationIssue(
                    5, f"local_idがソース {sid} の点数範囲外です",
                    tree_id=tree_id, source_id=sid,
                ))
                in_range_mask = ~out_of_range
                group_local_ids = group_local_ids[in_range_mask]
                group_indices = np.flatnonzero(group_mask)[in_range_mask]
            else:
                group_indices = np.flatnonzero(group_mask)

            if len(group_local_ids) == 0:
                continue

            # 不変条件5: assignment.npy[local_id] == tid
            assigned = np.asarray(src_assignment[group_local_ids])
            if not bool((assigned == tree_id).all()):
                issues.append(ValidationIssue(
                    5,
                    f"ソース {sid} 側のassignmentがtree_id={tree_id}と一致しない点があります",
                    tree_id=tree_id, source_id=sid,
                ))

            # 不変条件8: Trees側xyz == Sources側xyz（由来ソースからのコピーが真値と一致）
            tree_side_xyz = np.asarray(tree_xyz[group_indices])
            source_side_xyz = np.asarray(src_xyz[group_local_ids])
            if not np.array_equal(tree_side_xyz, source_side_xyz):
                issues.append(ValidationIssue(
                    8,
                    f"ソース {sid} 由来の点でTrees側xyzとSources側xyzが一致しません",
                    tree_id=tree_id, source_id=sid,
                ))

    return ValidationResult(ok=not issues, issues=issues)


def validate_project(folder: str | Path, meta: ProjectMeta, deep: bool = False) -> ValidationResult:
    """validate_lightを実行する。deep=Trueの場合はvalidate_deep（重い全点照合）も合わせて実行する。"""
    result = validate_light(folder, meta)
    if not deep:
        return result
    deep_result = validate_deep(folder, meta)
    return ValidationResult(
        ok=result.ok and deep_result.ok,
        issues=result.issues + deep_result.issues,
    )
