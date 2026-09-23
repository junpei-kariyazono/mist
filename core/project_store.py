"""
project_store.py
================
プロジェクト永続層（`docs/data_structure_v3.md` json_version: 3）。

世代（rev）つきの参照方式。**プロジェクトフォルダを読み書きする唯一のモジュール**であり、
パス解決（§4.3）もここに集約する。旧 v2 の永続層（マニフェスト方式の一括コミット、
検証とリペア）は §9 のとおり削除済みで、互換コードも移行スクリプトも持たない（§8）。

ディレクトリ構造（docs/data_structure_v3.md §2）:
──────────────────────────────────────
<project_folder>/
├── project.json              - {json_version:3, rev, prev_rev} だけを持つポインタ。唯一の可変ファイル
├── raw/
│   └── sources/<sid>/xyz.npy         - (N,3) float64  不変・版を持たない
├── revs/
│   └── <rev>.json                    - 世代の目録。書いたら不変
└── data/
    ├── sources/<sid>/<ref>/assignment.npy          - (N,) int32
    └── trees/<tid>/<ref>/{xyz,source_id,local_id}.npy

`raw/` と `revs/<rev>.json`・`data/` 配下のオブジェクト版は書いたら不変。
`project.json` の置換 1 回だけがコミット点（§5.2 手順5）。

ディレクトリ名は小文字（`raw/sources`・`data/sources`・`data/trees`）。それ以前に
作られたプロジェクトは大文字（`Sources` / `Trees`）で、そちらは改名せずそのまま
読み書きを続ける（`_pool_dir`）。新しく作るのは常に小文字。

関数一覧：
──────────────────────────────────────
[rev ID・目録の生成]
new_rev_id              ：　親revから次のrev IDを採番する（§3.1）。連番+ランダム4桁で名前の再利用を防ぐ
utc_now_iso             ：　目録のcreated_at用のUTCタイムスタンプ（RFC 3339）
empty_catalog           ：　ソースも個体も無い最初の世代の目録を作る

[パス解決（§4.3）]
raw_xyz_path            ：　raw/sources/<sid>/xyz.npy
assignment_path         ：　目録cat経由でdata/sources/<sid>/<ref>/assignment.npyを解決する
tree_dir                ：　目録cat経由でdata/trees/<tid>/<ref>/を解決する

[読み込み]
load_pointer            ：　project.jsonを読みProjectPointerを返す。json_versionが3以外ならエラー（§8）
find_latest_rev         ：　revs/*.jsonの連番が最大のrev IDを返す。project.jsonを失った際の再構成用（§6.3）
looks_like_project      ：　フォルダがMISTプロジェクトに見えるか（project.jsonか目録があるか）。
                          Open/Newの振り分け用（docs/project_open_close_plan.md）
is_valid_project_name   ：　New Projectダイアログのフォルダ名入力の検証。空・"."/".."・
                          禁止文字・末尾の空白/ピリオドを拒否する（docs/project_open_close_plan.md §11）
load_catalog            ：　revs/<rev>.jsonを読みCatalogを返す
load_source_xyz         ：　raw/Sources/<sid>/xyz.npyを読む
load_source_assignment  ：　目録cat経由でassignment.npyを読む
load_tree_arrays        ：　目録cat経由でTrees/<tid>/<ref>/の3ファイルを読む

[書き込み（§5.2, §5.3）]
write_tree_arrays       ：　data/Trees/<tid>/<rev>/へ3ファイルを新規に書く（最終パス直書き+fsync）
write_source_assignment ：　data/Sources/<sid>/<rev>/へassignment.npyを新規に書く（同上）
write_pointer           ：　project.jsonを{rev, prev_rev}で置換する（★コミット点、§5.2手順5）
commit_catalog          ：　revs/<rev>.jsonを書き、write_pointerでコミットする（§5.2手順4-5）

[LASインポート（§10.1）]
import_las_to_npy       ：　raw/Sources/<sid>/xyz.npy（open_memmapで直接書き込み、全点を
                          RAMに載せない）と、ゼロ配列のdata/Sources/<sid>/<rev>/assignment.npy
                          を書く

[検証（§6.2）]
check_refs              ：　目録が参照するファイルが実在するかだけを確認する。存在しないパスの一覧を返す

[ゴミ回収（§5.4）]
collect_garbage         ：　rev/prev_revの2世代から参照されないrevs/*.json・data/配下の版を削除する。
                          raw/の孤児は削除済みソース（sid < next_source_id、§5.8）だけ削除し、
                          中断したインポートの残骸は報告のみ（戻り値のsid一覧）。削除の失敗は無視する
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import laspy
import numpy as np


PROJECT_JSON_VERSION = 3
PROJECT_JSON_NAME = "project.json"
RAW_DIRNAME = "raw"
DATA_DIRNAME = "data"
REVS_DIRNAME = "revs"
SOURCES_DIRNAME = "sources"
TREES_DIRNAME = "trees"
LEGACY_SOURCES_DIRNAME = "Sources"
LEGACY_TREES_DIRNAME = "Trees"
"""json_version:3 の途中まで使っていた大文字の綴り。既存プロジェクトを読むためだけに残す。

新しく作るディレクトリは必ず小文字。大文字のディレクトリを小文字へ改名することは
**しない**（既存プロジェクトのディスク上の中身はこの変更で1バイトも変わらない）。
綴りの解決は`_pool_dir`に閉じている。
"""
ID_DIR_WIDTH = 4  # ゼロ埋め幅（表示上の都合。IDがこれを超えれば自然に桁が増える。§2.3）

CHUNK_SIZE = 500_000  # LASインポートのチャンクサイズ

BBox = tuple[tuple[float, float, float], tuple[float, float, float]]  # (min, max)

UNWRITTEN_REF = ""
"""まだディスクに書かれていないオブジェクト・世代を表すrefのセンチネル。

新しく作られた個体（`create_tree`）は、保存されるまでどの版も持たない。その状態を
`ref=UNWRITTEN_REF`で表す。保存時に必ずその世代のrev IDへ差し替えられるため、
**この値が`revs/<rev>.json`に書かれることはない**。
"""


class UnsupportedProjectVersionError(Exception):
    """project.jsonにjson_versionが無い、または3以外の場合に送出する（§8）。

    v2（json_version:2）・v1（キー無し）との互換コードは持たない。黙って部分的に
    読み込んではならず、常にこの例外で読み込みを中止する。
    """


# ──────────────────────────────────────
# データモデル（§4.1, §4.2）
# ──────────────────────────────────────

@dataclass
class ProjectPointer:
    """project.jsonの内容（§4.1）。プロジェクト内で唯一の可変ファイル。"""
    json_version: int
    rev: str
    prev_rev: Optional[str]


@dataclass
class SourceEntry:
    name: str
    ref: str  # このソースのassignment.npyを持つrev ID（§4.3）
    n_points: int
    n_assigned: int
    bbox: BBox


@dataclass
class TreeEntry:
    name: str
    ref: str  # この個体のTrees/<tid>/<ref>/を指すrev ID（§4.3）
    n_points: int
    sources: dict[int, int]  # source_id -> そのソース由来の点数
    bbox: BBox


@dataclass
class Catalog:
    """revs/<rev>.jsonの内容（§4.2）。世代1つの完全な状態（差分ではない、§4.4）。"""
    rev: str
    parent: Optional[str]
    created_at: str
    next_source_id: int
    next_tree_id: int
    sources: dict[int, SourceEntry] = field(default_factory=dict)
    trees: dict[int, TreeEntry] = field(default_factory=dict)


# ──────────────────────────────────────
# rev ID（§3.1）
# ──────────────────────────────────────

def new_rev_id(parent_rev: Optional[str]) -> str:
    """親世代のrev IDから次のrev IDを採番する。

    形式は `<連番6桁ゼロ埋め>-<ランダム16進4桁>`。連番は親の連番+1（親がNoneなら
    000001）。ランダムサフィックスは名前の再利用を防ぐためのもので、作成時刻に
    依存しない（§3.2: 中断した保存の残骸が新しい保存と同じディレクトリを共有しないため）。
    """
    if parent_rev is None:
        seq = 1
    else:
        seq = int(parent_rev.split("-", 1)[0]) + 1
    suffix = secrets.token_hex(2)  # 4桁の16進文字列
    return f"{seq:06d}-{suffix}"


def utc_now_iso() -> str:
    """目録の`created_at`に入れる現在時刻（UTC、RFC 3339、秒精度）。

    rev IDには作成時刻を入れない（§3.1）ため、時刻を持つのは目録のこのフィールドだけ。
    """
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def empty_catalog(rev: str) -> Catalog:
    """ソースも個体も持たない目録を作る（新規プロジェクトの最初の世代用）。"""
    return Catalog(rev=rev, parent=None, created_at=utc_now_iso(),
                   next_source_id=1, next_tree_id=1)


# ──────────────────────────────────────
# パス解決（§4.3）— モジュール外はここを経由すること
# ──────────────────────────────────────

def _source_id_dirname(source_id: int) -> str:
    return f"{source_id:0{ID_DIR_WIDTH}d}"


def _tree_id_dirname(tree_id: int) -> str:
    return f"{tree_id:0{ID_DIR_WIDTH}d}"


def _pool_dir(parent: Path, name: str, legacy: str) -> Path:
    """`parent/name` を返す。ただしそれが無く `parent/legacy` があればそちらを返す。

    ディレクトリ名は小文字（`sources` / `trees`）が正だが、それ以前に作られた
    プロジェクトは大文字（`Sources` / `Trees`）で作られている。既存プロジェクトを
    改名せずに読み書きし続けるための唯一の分岐点であり、**読み・書き・ゴミ回収が
    同じ答えを得る**ことがこの関数を1つにしてある理由である。
    読みだけ大文字を見ると、保存した瞬間に1つのプロジェクトが2つの綴りへ
    分裂し、目録の`ref`が指す版をゴミ回収が見落とす。

    判定はこのディレクトリ自身の存在だけで閉じており、プロジェクト全体で
    綴りを1つに揃えることはしない（個体をまだ保存していない既存プロジェクトでは
    `data/Sources`と`data/trees`が並び得る。どちらも正しく解決される）。

    大小を区別しないFS（Windowsの既定のNTFS）では、既存プロジェクトでも
    `parent/name`の`exists()`がTrueになるため小文字の綴りが返るが、
    その`Path`は既存の大文字ディレクトリを指す。動作は同じで、
    表示上の綴りだけが実体と食い違う。

    `legacy`側だけ`is_dir()`なのは、`Sources`という名前のファイルを
    ディレクトリとして掴まないため。`name`側を`exists()`にしてあるのは、
    `sources`がファイルだった場合に現行どおり`mkdir`で失敗させるため
    （壊れたフォルダを静かに別の場所へ迂回させない）。
    """
    path = parent / name
    if not path.exists():
        legacy_path = parent / legacy
        if legacy_path.is_dir():
            return legacy_path
    return path


def _raw_sources_dir(folder: str | Path) -> Path:
    """raw/sources/（無ければraw/Sources/）。"""
    return _pool_dir(Path(folder) / RAW_DIRNAME, SOURCES_DIRNAME, LEGACY_SOURCES_DIRNAME)


def _data_sources_dir(folder: str | Path) -> Path:
    """data/sources/（無ければdata/Sources/）。"""
    return _pool_dir(Path(folder) / DATA_DIRNAME, SOURCES_DIRNAME, LEGACY_SOURCES_DIRNAME)


def _data_trees_dir(folder: str | Path) -> Path:
    """data/trees/（無ければdata/Trees/）。"""
    return _pool_dir(Path(folder) / DATA_DIRNAME, TREES_DIRNAME, LEGACY_TREES_DIRNAME)


def raw_xyz_path(folder: str | Path, source_id: int) -> Path:
    """raw/sources/<sid>/xyz.npy （不変・版を持たない）。既存プロジェクトではraw/Sources/。"""
    return _raw_sources_dir(folder) / _source_id_dirname(source_id) / "xyz.npy"


def _source_data_dir(folder: str | Path, source_id: int, rev: str) -> Path:
    return _data_sources_dir(folder) / _source_id_dirname(source_id) / rev


def _tree_data_dir(folder: str | Path, tree_id: int, rev: str) -> Path:
    return _data_trees_dir(folder) / _tree_id_dirname(tree_id) / rev


def assignment_path(folder: str | Path, cat: Catalog, source_id: int) -> Path:
    """data/sources/<sid>/<cat.sources[sid].ref>/assignment.npy。"""
    ref = cat.sources[source_id].ref
    return _source_data_dir(folder, source_id, ref) / "assignment.npy"


def tree_dir(folder: str | Path, cat: Catalog, tree_id: int) -> Path:
    """data/trees/<tid>/<cat.trees[tid].ref>/。"""
    ref = cat.trees[tree_id].ref
    return _tree_data_dir(folder, tree_id, ref)


def _revs_path(folder: str | Path, rev: str) -> Path:
    return Path(folder) / REVS_DIRNAME / f"{rev}.json"


def _pointer_path(folder: str | Path) -> Path:
    return Path(folder) / PROJECT_JSON_NAME


# ──────────────────────────────────────
# アトミック書き込み（§5.3）
# ──────────────────────────────────────

def _atomic_write_json(path: Path, data: dict):
    """一時ファイルへ書いてfsyncし、os.replaceで置き換える（revs/<rev>.json・project.json用）。

    どちらも「置換する」対象になり得るファイル（project.jsonは常に、revs/<rev>.jsonは
    project.jsonを失った際の再構成で読まれる、§6.3）なので、半端な内容が最終パスに
    現れてはならない（§5.3）。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + f".tmp{os.getpid()}")
    text = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    with open(tmp_path, "wb") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, path)


def _write_new_npy(path: Path, array: np.ndarray):
    """新しい名前のパスへ直接npyを書いてfsyncする（tmp経由しない、§5.3）。

    `data/`・`raw/`は新しいrev名で書かれるため誰にも参照されておらず、中断しても
    目録に載らないゴミが残るだけ。既存ファイルへの上書きは不変条件違反として拒否する。
    """
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite an existing file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        np.save(f, array)
        f.flush()
        os.fsync(f.fileno())


# ──────────────────────────────────────
# project.json（ポインタ）
# ──────────────────────────────────────

def load_pointer(folder: str | Path) -> ProjectPointer:
    """project.jsonを読みProjectPointerを返す。

    `json_version`キーが無い（v1形式）、`2`（v2形式）、またはその他未知の値の場合は
    UnsupportedProjectVersionErrorを送出し、部分的な読み込みは行わない（§8）。
    """
    path = _pointer_path(folder)
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    version = data.get("json_version")
    if version != PROJECT_JSON_VERSION:
        raise UnsupportedProjectVersionError(
            f"This project has an unsupported format (json_version={version!r}). "
            "Create a new project from the original LAS files."
        )
    return ProjectPointer(
        json_version=version,
        rev=data["rev"],
        prev_rev=data.get("prev_rev"),
    )


def write_pointer(folder: str | Path, rev: str, prev_rev: Optional[str]) -> None:
    """project.jsonを`{rev, prev_rev}`で置換する（§5.2 手順5）。

    **プロジェクト内で唯一置換されるファイルであり、唯一のコミット点**。数百バイトなので
    「一時ファイル → fsync → os.replace」で完全にアトミックに更新できる（§4.1）。
    保存・インポートの確定（`commit_catalog`）のほか、§6.1手順4の「1つ前の世代で開く」と
    §6.3のポインタ再生成からも呼ばれる。どちらも目録は既にディスクにあるため、
    ポインタだけを差し替えれば足りる。
    """
    _atomic_write_json(_pointer_path(folder), {
        "json_version": PROJECT_JSON_VERSION,
        "rev": rev,
        "prev_rev": prev_rev,
    })


def find_latest_rev(folder: str | Path) -> Optional[str]:
    """`revs/*.json`を走査し、連番（rev IDの`-`より前）が最大のrev IDを返す（§6.3）。

    `project.json`を失った際に「現在の世代」を推定するために使う。その目録の`parent`が
    1つ前の世代になる。目録が1つも無ければNone。連番として解釈できない名前は無視する
    （`revs/`に手で置かれた無関係なjsonを現在の世代に採用しないため）。

    半端な内容の目録が最終パスに現れない（`revs/<rev>.json`は必ず一時ファイル経由で
    置換される、§5.3）ことが、この経路が成り立つ前提である。
    """
    revs_dir = Path(folder) / REVS_DIRNAME
    if not revs_dir.is_dir():
        return None
    best: Optional[tuple[int, str]] = None
    for entry in revs_dir.iterdir():
        if entry.suffix != ".json" or not entry.is_file():
            continue
        seq_text = entry.stem.split("-", 1)[0]
        try:
            seq = int(seq_text)
        except ValueError:
            continue
        if best is None or seq > best[0]:
            best = (seq, entry.stem)
    return None if best is None else best[1]


def looks_like_project(folder: str | Path) -> bool:
    """`folder` が MIST のプロジェクトフォルダに見えるかを返す
    （docs/project_open_close_plan.md §4.1）。

    `project.json` があるか、`revs/` に連番として解釈できる目録が1つでもあれば True。
    これは `TreeStore.open` が「目録も無い＝新しいフォルダなので最初の世代を作る」の
    枝に入る条件のちょうど否定であり、`Open Project`（既存を開く）と
    `New Project`（新規に作る）の振り分けを `TreeStore.open` の挙動と
    一致させるためにここに置く。

    `json_version` は**見ない**。旧形式（v1/v2）のフォルダも「プロジェクトである」と
    答える。そうしないと `New Project` が旧形式のプロジェクトを新規扱いで
    踏み潰せてしまう（§3.5）。形式の判定は従来どおり `load_pointer` の仕事で、
    `Open Project` が `UnsupportedProjectVersionError` で止める（§8）。
    """
    folder = Path(folder)
    return _pointer_path(folder).exists() or find_latest_rev(folder) is not None


_INVALID_NAME_CHARS = '\\/:*?"<>|'


def is_valid_project_name(name: str) -> bool:
    """`name` をそのままフォルダ名として使えるかを返す
    （New Projectダイアログの入力検証用、docs/project_open_close_plan.md §11）。

    空文字列・空白のみ、`.`/`..`、Windowsで使えない文字（`\\/:*?"<>|`）、
    制御文字を含む場合はFalse。末尾が空白またはピリオドの名前もFalseにする —
    Windowsはフォルダ作成時にこれらを暗黙に取り除くため、そのまま作ると実際の
    フォルダ名が入力値からずれてしまい、`folder.name`をプロジェクト名の唯一の
    正としている以降の表示（タイトルバー等）と食い違う。

    Windows予約デバイス名（CON/PRN/AUX/NUL/COM1-9/LPT1-9）は見ない —
    このツールの用途では起きにくい上、チェックする価値に見合わないため。
    """
    if not name or name in (".", ".."):
        return False
    if any(c in _INVALID_NAME_CHARS for c in name):
        return False
    if any(ord(c) < 0x20 for c in name):
        return False
    if name != name.rstrip(" ."):
        return False
    return True


# ──────────────────────────────────────
# 目録（revs/<rev>.json）
# ──────────────────────────────────────

def _bbox_to_json(bbox: BBox) -> list[list[float]]:
    return [list(bbox[0]), list(bbox[1])]


def _bbox_from_json(raw) -> BBox:
    lo, hi = raw
    return (tuple(float(v) for v in lo), tuple(float(v) for v in hi))


def _catalog_to_dict(cat: Catalog) -> dict:
    return {
        "json_version": PROJECT_JSON_VERSION,
        "rev": cat.rev,
        "parent": cat.parent,
        "created_at": cat.created_at,
        "next_source_id": cat.next_source_id,
        "next_tree_id": cat.next_tree_id,
        "sources": {
            str(sid): {
                "name": s.name,
                "ref": s.ref,
                "n_points": s.n_points,
                "n_assigned": s.n_assigned,
                "bbox": _bbox_to_json(s.bbox),
            }
            for sid, s in cat.sources.items()
        },
        "trees": {
            str(tid): {
                "name": t.name,
                "ref": t.ref,
                "n_points": t.n_points,
                "sources": {str(sid): n for sid, n in t.sources.items()},
                "bbox": _bbox_to_json(t.bbox),
            }
            for tid, t in cat.trees.items()
        },
    }


def _catalog_from_dict(data: dict) -> Catalog:
    sources = {
        int(sid): SourceEntry(
            name=s["name"],
            ref=s["ref"],
            n_points=int(s["n_points"]),
            n_assigned=int(s["n_assigned"]),
            bbox=_bbox_from_json(s["bbox"]),
        )
        for sid, s in data.get("sources", {}).items()
    }
    trees = {
        int(tid): TreeEntry(
            name=t["name"],
            ref=t["ref"],
            n_points=int(t["n_points"]),
            sources={int(sid): int(n) for sid, n in t["sources"].items()},
            bbox=_bbox_from_json(t["bbox"]),
        )
        for tid, t in data.get("trees", {}).items()
    }
    return Catalog(
        rev=data["rev"],
        parent=data.get("parent"),
        created_at=data["created_at"],
        next_source_id=int(data["next_source_id"]),
        next_tree_id=int(data["next_tree_id"]),
        sources=sources,
        trees=trees,
    )


def load_catalog(folder: str | Path, rev: str) -> Catalog:
    """revs/<rev>.jsonを読みCatalogを返す。"""
    path = _revs_path(folder, rev)
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return _catalog_from_dict(data)


def commit_catalog(folder: str | Path, cat: Catalog, prev_rev: Optional[str]) -> None:
    """目録を`revs/<cat.rev>.json`へ書き、`project.json`を置換する（§5.2 手順4-5）。

    `fsync`の順序は データ→目録→ポインタ（§5.3）。この関数が呼ばれる時点で
    dirtyなオブジェクトのnpyは既に`write_tree_arrays`/`write_source_assignment`で
    書かれ、fsync済みであることが前提。目録の書き出し→`project.json`の置換の順で行い、
    **`project.json`の置換だけがコミット点**（★）。ここで例外が起きても、その前後の
    どちらかの状態にしかなり得ない。
    """
    folder = Path(folder)
    _atomic_write_json(_revs_path(folder, cat.rev), _catalog_to_dict(cat))
    write_pointer(folder, cat.rev, prev_rev)  # ★ コミット点


# ──────────────────────────────────────
# Sources
# ──────────────────────────────────────

def load_source_xyz(folder: str | Path, source_id: int, mmap: bool = False) -> np.ndarray:
    """raw/Sources/<sid>/xyz.npyを読む。mmap=Trueならmmap_mode="r"（読み取り専用のみ許可）。"""
    path = raw_xyz_path(folder, source_id)
    return np.load(path, mmap_mode="r" if mmap else None)


def load_source_assignment(folder: str | Path, cat: Catalog, source_id: int,
                            mmap: bool = False) -> np.ndarray:
    """目録cat経由でdata/Sources/<sid>/<ref>/assignment.npyを読む。"""
    path = assignment_path(folder, cat, source_id)
    return np.load(path, mmap_mode="r" if mmap else None)


def write_source_assignment(folder: str | Path, source_id: int, rev: str,
                             assignment: np.ndarray) -> None:
    """data/Sources/<sid>/<rev>/assignment.npyを新規に書く（最終パス直書き+fsync、§5.3）。

    既存の版には一切触れない。呼び出し側が全量のassignment配列を組み立てて渡すこと。
    """
    path = _source_data_dir(folder, source_id, rev) / "assignment.npy"
    _write_new_npy(path, np.ascontiguousarray(assignment, dtype=np.int32))


# ──────────────────────────────────────
# Trees
# ──────────────────────────────────────

def load_tree_arrays(folder: str | Path, cat: Catalog, tree_id: int, mmap: bool = False
                      ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """目録cat経由でTrees/<tid>/<ref>/の3ファイルを読む。戻り値は(xyz, source_id, local_id)。"""
    d = tree_dir(folder, cat, tree_id)
    mode = "r" if mmap else None
    xyz = np.load(d / "xyz.npy", mmap_mode=mode)
    source_id_arr = np.load(d / "source_id.npy", mmap_mode=mode)
    local_id_arr = np.load(d / "local_id.npy", mmap_mode=mode)
    return xyz, source_id_arr, local_id_arr


def write_tree_arrays(folder: str | Path, tree_id: int, rev: str,
                       xyz: np.ndarray, source_id: np.ndarray, local_id: np.ndarray) -> None:
    """data/Trees/<tid>/<rev>/へ3ファイルを新規に書く（最終パス直書き+fsync、§5.3）。

    個体はロード中にしか変更されず、ロード中は全点がメモリにあるため全量書き換えでよい
    （§5.2手順2）。書き出し前にsource_id昇順（stable）へ並べ替える。これは局所性のための
    実装上の約束であり、目録はこの並び順に依存してはならない（§7.1）。
    """
    n = len(xyz)
    if len(source_id) != n or len(local_id) != n:
        raise ValueError(
            f"tree {tree_id}: xyz/source_id/local_id lengths do not match "
            f"({n}, {len(source_id)}, {len(local_id)})"
        )
    order = np.argsort(np.asarray(source_id), kind="stable")
    d = _tree_data_dir(folder, tree_id, rev)
    _write_new_npy(d / "xyz.npy", np.ascontiguousarray(xyz, dtype=np.float64)[order])
    _write_new_npy(d / "source_id.npy", np.ascontiguousarray(source_id, dtype=np.uint16)[order])
    _write_new_npy(d / "local_id.npy", np.ascontiguousarray(local_id, dtype=np.int32)[order])


# ──────────────────────────────────────
# LASインポート（§10.1）
# ──────────────────────────────────────

def import_las_to_npy(path: str | Path, folder: str | Path, cat: Catalog,
                       source_id: int, rev: str,
                       on_progress: Optional[Callable[[int, int], None]] = None) -> dict:
    """LASファイルを`raw/Sources/<sid>/xyz.npy`と`data/Sources/<sid>/<rev>/assignment.npy`
    として書き出す（§10.1）。

    `np.lib.format.open_memmap`で最終形状のxyz.npyを直接確保し、laspyの
    `chunk_iterator`から直接書き込むことでピークメモリを1チャンク分に抑える
    （全点をRAMに載せない）。assignment.npyはゼロ配列（全点未分類）として同時に書く。
    `source_id`の採番と目録の更新はこの関数の責務ではない（呼び出し側が行う）。

    中断したインポートのやり直し（§10.1）:
    インポートが中断すると`raw/Sources/<sid>/`に書きかけのファイルが残る。目録は
    コミットされていないため`next_source_id`も変わっておらず、やり直すと同じ`sid`が
    再発行される。既存ファイルへの書き込みは禁止（§5.3）なので、そのままでは
    ユーザーが手で消すまでやり直しが必ず失敗する。したがって
    **`source_id`が現在の目録`cat`に存在しない場合に限り**、残っている
    `raw/Sources/<sid>/`を削除してから書く。目録に載っている`sid`の`raw/`を
    削除することはいかなる場合もない（一括の掃除ではなく、これから使うIDの明示的な回収）。

    Parameters
    ----------
    path : インポート元のLAS/LAZファイル
    folder : プロジェクトフォルダ
    cat : 現在の目録。`source_id`が既存かどうかの判定にのみ使う（§10.1）
    source_id : このインポートに割り当てるソースID（呼び出し側が発行済み）
    rev : このインポートが属する世代のrev ID（assignment.npyの版に使う）
    on_progress : callable(points_done, points_total), optional

    Returns
    -------
    dict with keys: "n_points" (int), "bbox" ((x_min,y_min,z_min),(x_max,y_max,z_max))
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Not found: {path}")

    xyz_path = raw_xyz_path(folder, source_id)
    if source_id in cat.sources:
        # 目録に載っているソースのraw/は、いかなる場合も触らない（§10.1）
        if xyz_path.exists():
            raise FileExistsError(f"Refusing to overwrite an existing file: {xyz_path}")
    elif xyz_path.parent.exists():
        # 目録に無いsid＝中断したインポートの残骸。これから使うIDとして明示的に回収する
        shutil.rmtree(xyz_path.parent)
    xyz_path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "rb") as f, laspy.LasReader(f) as reader:
        total = reader.header.point_count
        mm = np.lib.format.open_memmap(
            str(xyz_path), mode="w+", dtype=np.float64, shape=(total, 3)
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
            del mm  # ファイルハンドルを明示的に解放してから読み直す（Windowsでの掴み残し対策）

    # mm.flush()はOSのページキャッシュへ渡すだけの場合があるため、明示的にfsyncして
    # ディスクへの到達を保証する
    with open(xyz_path, "rb+") as f:
        os.fsync(f.fileno())

    write_source_assignment(folder, source_id, rev, np.zeros(total, dtype=np.int32))

    if total == 0:
        bbox: BBox = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    else:
        bbox = (tuple(float(v) for v in mins), tuple(float(v) for v in maxs))
    return {"n_points": int(total), "bbox": bbox}


# ──────────────────────────────────────
# 検証（§6.2）
# ──────────────────────────────────────

def check_refs(folder: str | Path, cat: Catalog) -> list[str]:
    """目録catが参照するファイルが実在するかだけを確認する（不変条件12、§6.2）。

    配列の中身は読まない。存在しないパスの一覧（文字列）を返す（空なら全て実在する）。
    """
    folder = Path(folder)
    missing: list[str] = []

    for source_id in cat.sources:
        for p in (raw_xyz_path(folder, source_id), assignment_path(folder, cat, source_id)):
            if not p.exists():
                missing.append(str(p))

    for tree_id in cat.trees:
        d = tree_dir(folder, cat, tree_id)
        for fname in ("xyz.npy", "source_id.npy", "local_id.npy"):
            p = d / fname
            if not p.exists():
                missing.append(str(p))

    return missing


# ──────────────────────────────────────
# ゴミ回収（§5.4）
# ──────────────────────────────────────

def _rmtree_ignore_errors(path: Path):
    """ディレクトリを削除する。失敗しても例外を外に出さない（§5.4: 削除の失敗は無視する）。"""
    try:
        shutil.rmtree(path)
    except OSError:
        pass


def _unlink_ignore_errors(path: Path):
    try:
        path.unlink()
    except OSError:
        pass


def collect_garbage(folder: str | Path, cat: Catalog, prev_cat: Optional[Catalog]) -> list[int]:
    """`cat`（現在の世代）と`prev_cat`（1つ前、無ければNone）から参照されない
    `revs/*.json`・`data/`配下の版を削除する（§5.4）。

    `raw/`の孤児（どちらの目録にも現れないsource_id）は、`sid < cat.next_source_id`
    なら一度コミットされた後に削除されたソース（§5.8）なので削除する。
    `sid >= next_source_id`は中断したインポートの残骸で、元LASからの再インポートが
    必要な唯一失うと復旧できないデータのため自動削除しない。削除せずに、その
    source_idの一覧を返す（報告のみ）。

    削除の失敗はすべて無視する。呼び出し側から見て、この関数は例外を送出しない。
    """
    folder = Path(folder)

    referenced_revs = {cat.rev}
    if prev_cat is not None:
        referenced_revs.add(prev_cat.rev)

    referenced_source_ids = set(cat.sources)
    referenced_tree_ids = set(cat.trees)
    source_versions: dict[int, set[str]] = {}
    tree_versions: dict[int, set[str]] = {}
    for sid, s in cat.sources.items():
        source_versions.setdefault(sid, set()).add(s.ref)
    for tid, t in cat.trees.items():
        tree_versions.setdefault(tid, set()).add(t.ref)
    if prev_cat is not None:
        referenced_source_ids |= set(prev_cat.sources)
        referenced_tree_ids |= set(prev_cat.trees)
        for sid, s in prev_cat.sources.items():
            source_versions.setdefault(sid, set()).add(s.ref)
        for tid, t in prev_cat.trees.items():
            tree_versions.setdefault(tid, set()).add(t.ref)

    # revs/*.json のうち、現在とprev_revのどちらでもないものを削除
    revs_dir = folder / REVS_DIRNAME
    if revs_dir.is_dir():
        for entry in revs_dir.iterdir():
            if entry.suffix == ".json" and entry.stem not in referenced_revs:
                _unlink_ignore_errors(entry)

    # data/sources/<sid>/ ： 対象外のsidはディレクトリごと、対象内でも未参照の版だけ削除
    sources_data_dir = _data_sources_dir(folder)
    if sources_data_dir.is_dir():
        for sid_dir in sources_data_dir.iterdir():
            if not sid_dir.is_dir():
                continue
            try:
                sid = int(sid_dir.name)
            except ValueError:
                continue
            if sid not in referenced_source_ids:
                _rmtree_ignore_errors(sid_dir)
                continue
            keep = source_versions.get(sid, set())
            for ver_dir in sid_dir.iterdir():
                if ver_dir.is_dir() and ver_dir.name not in keep:
                    _rmtree_ignore_errors(ver_dir)

    # data/trees/<tid>/ ： 同様
    trees_data_dir = _data_trees_dir(folder)
    if trees_data_dir.is_dir():
        for tid_dir in trees_data_dir.iterdir():
            if not tid_dir.is_dir():
                continue
            try:
                tid = int(tid_dir.name)
            except ValueError:
                continue
            if tid not in referenced_tree_ids:
                _rmtree_ignore_errors(tid_dir)
                continue
            keep = tree_versions.get(tid, set())
            for ver_dir in tid_dir.iterdir():
                if ver_dir.is_dir() and ver_dir.name not in keep:
                    _rmtree_ignore_errors(ver_dir)

    # raw/sources/<sid>/ ： 削除済みソース（sid < next_source_id）だけ削除し、
    # 中断したインポートの残骸（sid >= next_source_id）は報告のみ（§5.4, §5.8）
    orphan_raw_source_ids: list[int] = []
    raw_sources_dir = _raw_sources_dir(folder)
    if raw_sources_dir.is_dir():
        for sid_dir in raw_sources_dir.iterdir():
            if not sid_dir.is_dir():
                continue
            try:
                sid = int(sid_dir.name)
            except ValueError:
                continue
            if sid in referenced_source_ids:
                continue
            if sid < cat.next_source_id:
                _rmtree_ignore_errors(sid_dir)
            else:
                orphan_raw_source_ids.append(sid)

    return sorted(orphan_raw_source_ids)
