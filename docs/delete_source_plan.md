# インポートしたソースの削除 — 実装手順書

対象ブランチ: `dev_20260904` / 作成: 2026-09-22
成果物: 本書（設計 §3 ＋ 差分仕様 §4 ＋ 手順 §5 ＋ 実装プロンプト §11）

---

## 1. 決定事項（ユーザーが決めたこと）

| 論点 | 決定 |
|---|---|
| 個体が点を持っているソース | **削除を拒否する。** どの個体が使っているかを挙げて中止する |
| `raw/` の実体を消すタイミング | **1世代あと。** 削除の世代では残し、次の世代のゴミ回収で消す（個体の削除 v3 §5.7 と同じ境界） |
| 入口 | **行の右クリックメニュー**（プロジェクト／ロード済みの両パネル）＋ **Advance（プロジェクト）の操作列** |
| ロード済みのソース | **内部で自動アンロードしてから削除する** |
| 未保存の変更があるとき | **拒否する。**「先に保存してください」で中止（`import_las_files` と同じ規律） |
| `docs/data_structure_v3.md` | **実装と同じコミットで改訂する**（§4.8 に入れる文言をそのまま用意した）。オンディスク形式が変わるため、設計書を古いままにしない |

対象は**ソースのみ**。個体の削除は既存の「未分類に戻す」（`unassign_tree`）であり、本書では触らない。

---

## 2. 前提（コードを読んで分かったこと）

推測ではなく、`core/` と `ui/` と `main.py` を読んで確かめた事実。行番号は作成時点のもの。

### 2.1 削除で壊れうるもの

- **個体は由来ソースの `xyz` のコピーを持っている**（`data/trees/<tid>/<ref>/xyz.npy`、v3 §2.4）。
  つまりソースを消しても個体の表示・エクスポートは成立する。壊れるのは
  **不変条件 5・6・8**（`assignment[local_id] == tid` / `local_id < n_points` /
  `tree.xyz[i] == raw.xyz[local_id[i]]`）で、これらは v3 §7.2 で「検査しない。実装によって維持する」
  と決めたものである。→ **黙って壊れる**ので、入口で弾くしかない（§1 の決定の根拠）。
- **放置すると実際に落ちる経路が1つある。** 個体が消えたソースの `sid` を持ったまま
  `unassign_tree` されると `_record_pending(sid, ...)` が積まれ（`core/tree_store.py:1141`）、
  次の `save()` が `ps.load_source_assignment(folder, self.meta, source_id)`
  （`tree_store.py:1257`、`project_store.assignment_path:272` が `cat.sources[source_id]`）で
  **KeyError** になる。§1 の「拒否する」を採ると、この経路は発生しない。
- **一方、表示側は既に欠けた `sid` に耐えている。**
  `core/object_table.py:131-145` `_main_source` は目録に無い `sid` を `f"#{sid}"` で描き、
  `core/adjacency.py:80` は `if sid in meta.sources` で飛ばす。
  → **「拒否する」を選んでも、これらのガードは外さない**（他の経路の保険として残す）。

### 2.2 目録と世代

- 目録（`revs/<rev>.json`）は**その世代の完全な状態**であり、差分ではない（v3 §4.4）。
  ソースを1件消すのは **`sources` から1行落とした目録を1つ書くだけ**で、npy の書き込みはゼロ。
  `rename_tree`（`tree_store.py:1176`）と同じ「目録だけの世代」になる。
- コミット点は `project.json` の置換1回（`project_store.commit_catalog:528` → `write_pointer:355`）。
- `_commit_generation`（`tree_store.py:1281`）は `sources=` / `trees=` を渡すと
  **`self.meta` を書き換えずに**新しい目録を組める。戻り値は「1つ前の目録」で、
  ゴミ回収の参照集合に要る。

### 2.3 ゴミ回収と `raw/`

- `collect_garbage`（`project_store.py:742`）は現在と1つ前の2つの目録から参照集合を作り、
  `revs/*.json`（775-780）・`data/sources/<sid>/<ver>/`（782-798）・
  `data/trees/<tid>/<ver>/`（800-816）を消す。**`raw/` だけは消さず**、
  どちらの目録にも無い `sid` を `orphan_raw_source_ids` として返すだけ（818-831）。
- 消さない理由は v3 §5.4 のとおり「`raw/` はプロジェクト内で唯一、失うと
  元 LAS からの再インポートが必要になるデータ」。孤児の典型は**中断したインポートの残骸**であり、
  ユーザーの判断に委ねている（`main.py:565` `_orphan_raw_note`）。
- → **「消してよい孤児」と「消してはいけない孤児」を区別する情報が、いまの目録には無い。**
  これが §3.1 でキーを1つ足す理由である。
- 削除の世代 `R` の時点では、1つ前 `R-1` がまだその `sid` を参照しているので
  `data/sources/<sid>/` も `raw/sources/<sid>/` も参照集合に入り、**何も消えない**。
  `R+1` で初めて両方の目録から外れる。→ **`raw/` を消す正しいタイミングは `R+1`**であり、
  個体の削除（v3 §5.7）と同じ「戻せるのは1世代のあいだだけ」になる。

### 2.4 メモリ側

- `unload_source`（`tree_store.py:731`）は冪等で、プール・`clip_mask`・`_vis_cache`・
  `_xyz_cache`・`source_visible`・`source_locked` を落とす。**ディスクには触らない。**
- 色（`source_colors`）は目録に紐づくので、アンロードでは消えない（`tree_store.py:451`）。
  削除では明示的に `pop` する。
- `unassign_tree` は `self.meta.trees` を直接 `del` するため、`prev_cat`（＝同じ `Catalog`
  オブジェクト）まで削除済みになる問題を `_unassigned_tree_snapshot` で回避している
  （`tree_store.py:317-326`、`1161-1163`）。
  **ソースの削除では同じ轍を踏まない**。`self.meta.sources` を書き換えず、
  `_commit_generation(sources=...)` に新しい dict を渡せば `prev_cat` は自然に正しい（§3.2）。

### 2.5 UI

- 行の右クリックメニューは `RightPanel._show_load_menu`（`ui/right_panel.py:409-441`）に
  集約されており、プロジェクト側（`_on_project_context_menu:391`）と
  ロード済み側（`_on_loaded_context_menu:660`）の両方が呼ぶ。
  個体行だけに出す「名前を変更」「未分類に戻す」は `on_rename` / `on_unassign` を
  渡すかどうかで出し分けている。**同じ形でソース行だけに出せる。**
- 両パネルとも `QTreeView.SingleSelection`（`ui/project_tree.py:181`、`ui/loaded_tree.py:239`）。
  **複数選択の削除は考えなくてよい。**
- Advance の操作列は `_ActionDelegate`（`ui/advance_table_dialog.py:215`）が描く。
  ボタン本数は可変で、`_button_rects`（244-249）と `sizeHint`（255-258）が
  `len(self._actions)` から計算する。**3本目を足しても寸法は自動で追従する。**
  ただし `_make_action_delegate`（`:532`）は**ソース表と個体表で共有**されているので、
  ソース表だけ3本にするには引数で出し分ける必要がある。
- Advance は目録が変わらない前提で作られており、`_refresh_states`（`:567`）は
  **行を作り直さない**。削除は行が消えるので、その1行だけを取り除く道を足す（§4.6）。
- `main.py:1240` `_after_load_change` が「選択を捨てる → 両パネル再構築 → 範囲再計算 →
  再描画 → タイトル更新」を1つにまとめている。削除後もこれを呼べばよい。
- `assets/` に**ゴミ箱アイコンが無い**（`ti-*.svg` は 20 本あるが trash は無い）。§4.7 で足す。

---

## 3. 設計

### 3.1 目録に「明示的に削除した `sid`」を1つ持たせる

`raw/` を1世代あとに消すには、ゴミ回収が
「これは中断したインポートの残骸か、ユーザーが消したソースか」を判別できなければならない（§2.3）。
目録に**墓標**を置く。

```json
{
  "json_version": 3,
  "rev": "000013-9a2c",
  "parent": "000012-a3f1",
  "next_source_id": 5,
  "next_tree_id": 13,
  "sources": { ... },
  "trees": { ... },
  "deleted_sources": [2]
}
```

| 性質 | 内容 |
|---|---|
| 意味 | 「この `sid` の `raw/` は、参照されなくなったら消してよい」 |
| 寿命 | `raw/sources/<sid>/` が実在するあいだだけ。次の世代を組むときに刈り込む |
| `json_version` | **3 のまま**。読み出しは `data.get("deleted_sources", [])` なので、このキーが無い既存の目録もそのまま読める。逆に、このキーを知らない版で読んでも `raw/` が消えないだけで壊れない |
| 再利用 | `next_source_id` は戻さないので、墓標の `sid` が別のソースに再発行されることはない |

**自己修復する。** 墓標は「`raw/` が残っているあいだ持ち越す」ので、削除が
ファイルロック等で失敗しても次の世代で再試行される。成功すればディレクトリが消え、
次の世代で墓標も自然に落ちる。

### 3.2 `TreeStore.delete_source(source_id)`

`rename_tree` と同じ「目録だけの世代」。未保存の変更を先に弾くので、
**常にその場で世代を作る**（`rename_tree` のような「次の保存に相乗り」の分岐は無い）。

```
1. 目録に無い sid → KeyError
2. has_unsaved_changes() → ValueError（「先に保存してください」）
3. trees_using_source(sid) が空でない → SourceInUseError（個体名つき）
4. unload_source(sid)                     … 冪等。プールとview_stateを落とす
5. new_sources = meta.sources から sid を除いた dict   ← self.meta は書き換えない
6. _commit_generation(new_rev, sources=new_sources, deleted_sources=[sid])  ★コミット点
7. source_colors.pop(sid)
8. _collect_garbage(prev_cat)              … この世代では何も消えない（§2.3）
```

**手順 5 が肝。** `self.meta.sources` を直接 `del` すると、`_commit_generation` が返す
`prev_cat`（＝同じ `Catalog` オブジェクト）からも消えてしまい、ゴミ回収が
「1つ前の世代もこのソースを参照していた」ことを見失って `data/` を1世代早く消す。
`unassign_tree` が `_unassigned_tree_snapshot` で後から埋め合わせている問題そのもの
（`tree_store.py:317-326`）。新しい dict を渡せば、そもそも起きない。
**この非対称は意図的**であり、`unassign_tree` 側を今回書き換えることはしない（§9）。

コミット（手順 6）が例外で落ちた場合、`self.meta` は無傷なので、
メモリもディスクも呼び出し前のままになる。巻き戻し処理は要らない。

### 3.3 ゴミ回収の変更（`collect_garbage`）

`raw/` の走査（`project_store.py:818-831`）だけを変える。

```
tombstoned = set(cat.deleted_sources) | set(prev_cat.deleted_sources if prev_cat else [])

raw/sources/<sid>/ について:
    sid が参照集合にある            → 触らない（従来どおり）
    sid が tombstoned にある        → 削除する（★新規。失敗は無視）
    どちらでもない                  → orphan_raw_source_ids に載せる（従来どおり＝報告のみ）
```

世代ごとの挙動:

| 世代 | 参照集合に `sid` | 墓標 | `data/sources/<sid>/` | `raw/sources/<sid>/` |
|---|---|---|---|---|
| `R`（削除） | **有**（`R-1` が持つ） | 有 | 残る | 残る ← **ここまで切り戻せる** |
| `R+1` | 無 | 有（`R` が持つ） | **消える**（既存規則） | **消える**（新規則） |
| `R+2` | 無 | 無（`raw/` が消えたので刈られた） | — | — |

アプリを閉じて開き直しても同じ。`TreeStore.open`（`tree_store.py:366`）の末尾で
`_collect_garbage(self._load_parent_catalog())` が走るが、`R` で開いている限り
1つ前は `R-1` なので参照集合に入り、何も消えない。

**切り戻しの手順は個体の削除と同じ**: `project.json` の `rev` を `prev_rev` の値に書き換えて開き直す
（v3 §7.2）。効くのは `R+1` が作られるまで。

### 3.4 「使っている個体」の判定

```python
def trees_using_source(self, source_id: int) -> list[int]:
    return sorted(tid for tid, t in self.meta.trees.items()
                  if t.sources.get(source_id, 0) > 0)
```

`TreeEntry.sources` は `{source_id: 点数}`（v3 §4.2）で、
`_refresh_tree_meta`（`tree_store.py:1010`）が `np.unique` から組み直すため
**0 件のキーは生えない**。`.get(..., 0) > 0` にしてあるのは、古い世代の目録に
0 のキーが載っていた場合でも「使っていない」と読むため。

**目録だけで答えられる**ので、個体を1つもロードせずに判定できる。

---

## 4. 差分仕様（ファイルごと）

### 4.1 `core/project_store.py`

**(a) `Catalog` にフィールドを1つ足す**（`:156`）

```python
@dataclass
class Catalog:
    ...
    trees: dict[int, TreeEntry] = field(default_factory=dict)
    # ユーザーが明示的に削除したソース。raw/ を消してよい印（docs/delete_source_plan.md §3.1）。
    # raw/sources/<sid>/ が実在するあいだだけ世代をまたいで持ち越す
    deleted_sources: list[int] = field(default_factory=list)
```

**(b) JSON の入出力**（`_catalog_to_dict:457` / `_catalog_from_dict:488`）

```python
# _catalog_to_dict の返す dict に追加（"trees" の後）
"deleted_sources": sorted(cat.deleted_sources),

# _catalog_from_dict の Catalog(...) に追加
deleted_sources=[int(s) for s in data.get("deleted_sources", [])],
```

`.get` なので、このキーを持たない既存の目録もそのまま読める（§3.1）。

**(c) 墓標の刈り込みヘルパーを足す**（`raw_xyz_path:259` の近く）

```python
def surviving_deleted_sources(folder: str | Path, sids: Iterable[int]) -> list[int]:
    """raw/sources/<sid>/ がまだ残っている sid だけを返す（墓標の刈り込み、§3.1）。

    削除に成功すればディレクトリが消え、次の世代で墓標も落ちる。失敗すれば残るので
    次の世代で再試行される（自己修復）。
    """
    raw_dir = _raw_sources_dir(folder)
    return sorted({int(sid) for sid in sids
                   if (raw_dir / _source_id_dirname(int(sid))).is_dir()})
```

`Iterable` を `typing` から import すること（現在は `Callable` / `Optional` のみ）。

**(d) `collect_garbage`**（`:742`）

参照集合を組むところ（`:754-773`）の末尾に:

```python
    tombstoned = set(cat.deleted_sources)
    if prev_cat is not None:
        tombstoned |= set(prev_cat.deleted_sources)
```

`raw/` の走査（`:828-829`）を差し替える:

```python
            if sid in referenced_source_ids:
                continue
            if sid in tombstoned:
                # ユーザーが明示的に削除したソース。両方の目録から外れたので実体を消す
                # （docs/delete_source_plan.md §3.3）
                _rmtree_ignore_errors(sid_dir)
                continue
            orphan_raw_source_ids.append(sid)
```

docstring の「`raw/`の孤児だけは自動削除しない」の段落に、墓標だけは例外である旨を1文足す。

### 4.2 `core/tree_store.py`

**(a) 例外を1つ足す**（`DuplicateSourceNameError:179` の後ろ）

```python
class SourceInUseError(ValueError):
    """個体が点を持っているソースは削除できない（docs/delete_source_plan.md §3.4）。

    個体は由来ソースのxyzのコピーを持つので消しても表示はできるが、assignmentとの
    対応（不変条件5・6・8）が黙って壊れる。入口で弾く。
    """

    def __init__(self, source_name: str, tree_names: list[str]):
        self.source_name = source_name
        self.tree_names = list(tree_names)
        shown = "、".join(self.tree_names[:5])
        more = f" ほか {len(self.tree_names) - 5} 件" if len(self.tree_names) > 5 else ""
        super().__init__(
            f"{source_name} の点を使っている個体があるため削除できません"
            f"（{len(self.tree_names)} 件）: {shown}{more}"
        )
```

**(b) `trees_using_source` と `delete_source`**（`import_las_files` の後、
`_require_folder:657` の手前に置く）

```python
    def trees_using_source(self, source_id: int) -> list[int]:
        """そのソース由来の点を1点でも持つ個体のID（昇順）。目録だけで答える（§3.4）。"""
        return sorted(tid for tid, t in self.meta.trees.items()
                      if t.sources.get(source_id, 0) > 0)

    def delete_source(self, source_id: int) -> None:
        """ソースを1つプロジェクトから削除する（docs/delete_source_plan.md）。

        目録から`sources[sid]`の行を落とした新しい世代を1つ作るだけで、npyの書き込みは
        ゼロである（`rename_tree`と同じ「目録だけの世代」、v3 §5.6）。実体（raw/ と
        data/）はこの世代ではまだ消えない。1つ前の世代がまだ参照しているためで、
        次の世代のゴミ回収で消える（§3.3）。**戻せるのはその1世代のあいだだけ**で、
        手順は個体の削除と同じく`project.json`の`rev`を`prev_rev`へ書き換えて開き直す。

        拒否する条件は2つ:
          - **未保存の変更がある** … 目録のサマリがnpyより先に進むのを防ぐ
            （`import_las_files`と同じ規律、`tree_store.py:618`）
          - **そのソースの点を持つ個体がある** … 消すと不変条件5・6・8が黙って壊れる。
            個体はxyzのコピーを持つので表示は続くが、assignmentとの対応が失われ、
            その個体を`unassign_tree`すると次の`save()`が目録に無いsidで落ちる

        ロード済みなら内部で`unload_source`する（冪等）。`next_source_id`は戻さない
        ―― 1つ前の世代の目録が同じIDで実データを指しているため、再利用すると
        切り戻しが壊れる（v3 §5.7の個体と同じ理由）。

        `self.meta.sources`は**書き換えない**。新しいdictを`_commit_generation`へ渡して
        差し替える。直接`del`すると`_commit_generation`が返す`prev_cat`（＝同じ
        Catalogオブジェクト）からも消え、ゴミ回収が実データを1世代早く消してしまう
        （`unassign_tree`が`_unassigned_tree_snapshot`で埋め合わせている問題、§3.2）。
        """
        folder = self._require_folder()
        entry = self.meta.sources.get(source_id)
        if entry is None:
            raise KeyError(source_id)
        if self.has_unsaved_changes():
            raise ValueError(
                "未保存の変更があります。ソースの削除の前に保存してください。"
            )
        users = self.trees_using_source(source_id)
        if users:
            raise SourceInUseError(entry.name,
                                   [self.meta.trees[tid].name for tid in users])

        self.unload_source(source_id)

        new_sources = {sid: e for sid, e in self.meta.sources.items() if sid != source_id}
        prev_cat = self._commit_generation(
            ps.new_rev_id(self.meta.rev),
            sources=new_sources,
            deleted_sources=[source_id],
        )
        self.source_colors.pop(source_id, None)
        self._collect_garbage(prev_cat)
```

**(c) `_commit_generation` に引数を1つ足す**（`:1281`）

```python
    def _commit_generation(self, rev: str,
                           sources: dict[int, SourceEntry] | None = None,
                           trees: dict[int, TreeEntry] | None = None,
                           deleted_sources: list[int] | None = None) -> Catalog | None:
```

`Catalog(...)` の組み立てに:

```python
        # 墓標は raw/ が残っているあいだだけ持ち越す（§3.1）。消えていれば自然に落ちる
        tombstones = sorted(
            set(ps.surviving_deleted_sources(folder, self.meta.deleted_sources))
            | set(deleted_sources or [])
        )
        new_cat = Catalog(
            ...,
            trees=dict(self.meta.trees) if trees is None else trees,
            deleted_sources=tombstones,
        )
```

docstring に「`deleted_sources` は `raw/` を消してよい `sid` の印。`raw/` が
実在するあいだだけ持ち越す」の1文を足す。

**(d) モジュール docstring の関数一覧**（`:74-146`）

- `[カタログ]` の `import_las_files` の下に:
  `TreeStore.trees_using_source ：　そのソース由来の点を持つ個体のID（目録だけで答える）`
  `TreeStore.delete_source      ：　ソースを削除し目録だけの世代を作る（実体は次の世代で回収、docs/delete_source_plan.md）`
- `TreeStore._commit_generation` の説明に `deleted_sources`（墓標）の持ち越しを1行足す。

### 4.3 `main.py`

**(a) 接続**（`:310` `sig_tree_unassign_requested` の次の行）

```python
        rp.sig_source_delete_requested.connect(self._on_source_delete_requested)
```

**(b) ハンドラ**（`_on_tree_unassign_requested:1614` の直後に置く）

```python
    def _on_source_delete_requested(self, source_id: int):
        """ソース行の右クリック「ソースを削除」とAdvanceの操作列から呼ばれる
        （docs/delete_source_plan.md §4.3）。

        点数は目録から出るので、**ロードしていないソースでも確認ダイアログを出せる**。
        拒否の判定は `TreeStore.delete_source` 側にもあるが（他の呼び出し元・テストの
        ための最後の砦）、進捗ダイアログを出す前に伝えたいのでここでも先に見る
        （`_on_import_las` と同じ形、`main.py:726`）。
        """
        entry = self.store.meta.sources.get(source_id)
        if entry is None:
            return
        stem = Path(entry.name).stem

        if self.store.has_unsaved_changes():
            QMessageBox.warning(
                self._dialog_parent(), "未保存の変更があります",
                "先に保存してからソースを削除してください。")
            return

        users = self.store.trees_using_source(source_id)
        if users:
            names = "\n".join(
                f"・{self.store.meta.trees[tid].name}" for tid in users[:_DELETE_PREVIEW])
            if len(users) > _DELETE_PREVIEW:
                names += f"\n… ほか {len(users) - _DELETE_PREVIEW} 件"
            QMessageBox.warning(
                self._dialog_parent(), "ソースを削除できません",
                f"{stem} の点を使っている個体が {len(users)} 件あります。\n"
                f"先にその個体を未分類に戻してください。\n\n{names}")
            return

        answer = QMessageBox.question(
            self._dialog_parent(), "ソースを削除",
            f"{stem}（{entry.n_points:,} pts）をプロジェクトから削除します。\n"
            "元の LAS からインポートし直さないと戻せません。\n"
            "（次の世代が作られるまでは project.json の切り戻しで復旧できます）\n"
            "よろしいですか？",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
        )
        if answer != QMessageBox.Yes:
            return

        dlg = self._show_busy("ソースを削除しています...")
        try:
            self.store.delete_source(source_id)
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self._dialog_parent(), "エラー", str(e))
            return
        dlg.close()

        if self._highlighted_source_id == source_id:
            self._highlighted_source_id = None  # 消えたソースをハイライト対象にしない
        self._after_load_change(was_empty=False)
        self.panel.set_status(
            f"{stem} を削除しました（世代 {self.store.meta.rev}）" + self._orphan_raw_note()
        )
```

`_DELETE_PREVIEW = 10` をモジュール定数に足す（`_DUP_PREVIEW` の隣）。

`_after_load_change(was_empty=False)` を使う理由: 選択の破棄・両パネルの再構築・
表示範囲の再計算・再描画・タイトル更新・直近のC2C結果の破棄が全部要り、
それらは全部そこに入っている（`main.py:1240`）。カメラは合わせ直さない
（アンロードと同じ扱い）。

**(c) Advance ダイアログの接続**（`_on_advance_requested:1100`、`dlg.exec_()` の手前）

```python
        dlg.sig_source_delete_requested.connect(self._on_source_delete_requested)
```

### 4.4 `ui/right_panel.py`

**(a) シグナル**（`:279` の次）

```python
    sig_source_delete_requested = pyqtSignal(int)   # source_id をプロジェクトから削除する要求
```

docstring のシグナル一覧（`:118-121`）にも1行足す:

```
sig_source_delete_requested：　ソースをプロジェクトから削除する要求 (source_id)。ソース行の
                          右クリックメニュー「ソースを削除」から（docs/delete_source_plan.md §4.4）
```

**(b) `_show_load_menu`**（`:409`）に `on_delete=None` を足し、
「未分類に戻す」の後ろに置く:

```python
        act_delete = None
        if on_delete is not None:
            menu.addSeparator()
            act_delete = menu.addAction("ソースを削除")
        chosen = menu.exec_(row.mapToGlobal(pos))
        ...
        elif act_delete is not None and chosen is act_delete:
            on_delete()
```

ソース行では `on_rename` / `on_unassign` が `None` なので、
区切り線は「隣接...」と「ソースを削除」のあいだの1本だけになる。
個体行に「ソースを削除」は**絶対に出さない**（`on_delete` を渡さない）。

**(c) 両方の受け皿**（`_on_project_context_menu:391` / `_on_loaded_context_menu:660`）

```python
        on_delete = (lambda i=obj_id: self.sig_source_delete_requested.emit(i)) if is_source else None
```

を作り、`_show_load_menu(..., on_rename, on_unassign, on_delete)` へ渡す。

### 4.5 `ui/project_tree.py` / `ui/loaded_tree.py`

**変更なし。** どちらも `sig_context_menu_requested` を出すだけで、
メニューの組み立ては `RightPanel` 側にある（`project_tree.py:425-440`、
`loaded_tree.py:730-740`）。ビュー側に手を入れる理由は無い。

### 4.6 `ui/advance_table_dialog.py`

**(a) シグナル**（`:350` の隣）

```python
    sig_source_delete_requested = pyqtSignal(int)   # source_id
```

**(b) `_make_action_delegate` をソース表だけ3本にする**（`:532`）

```python
    def _make_action_delegate(self, table: QTableWidget,
                              with_delete: bool = False) -> _ActionDelegate:
        actions = [
            _ActionSpec(... ロード/アンロード ...),
            _ActionSpec(... 隣接 ...),
        ]
        if with_delete:
            actions.append(_ActionSpec(
                icon=lambda index: _action_icon("ti-trash.svg"),
                tooltip=lambda index: "このソースをプロジェクトから削除...",
                on_click=self._on_delete_clicked))
        return _ActionDelegate(table, actions)
```

呼び出し側（`_build_source_tab:408`）を `self._make_action_delegate(table, with_delete=True)` に。
個体表（`_build_tree_tab:449`）は**そのまま**。
`_button_rects` / `sizeHint` は `len(self._actions)` で計算しているので寸法は自動で追従する
（`tests/test_action_delegate.py` が本数可変を確認済み）。

**(c) 押されたときの処理**（`_on_adjacent_clicked:563` の後ろ）

```python
    def _on_delete_clicked(self, kind: str, ident: int):
        """操作列のゴミ箱。削除が通ればその行を取り除く（docs/delete_source_plan.md §4.6）。

        シグナルは直結（同期）なので、戻った時点で削除は済んでいる。拒否・キャンセルの
        ときは目録に残っているので、それを見て分岐する（戻り値を増やさない）。
        """
        if kind != "source":
            return
        self.sig_source_delete_requested.emit(ident)
        if ident in self._store.meta.sources:
            return                       # 拒否された / キャンセルされた
        self._remove_source_row(ident)

    def _remove_source_row(self, source_id: int):
        """ソース表からその行だけを取り除き、タブ名・要約・操作列の状態を合わせ直す。

        行番号ではなく操作列のアイテムから現在の行を引くので、並べ替え後でも当たる
        （`_IdentItem`はソートでアイテムごと動く、docs/advance_open_speed_plan.md §5.7）。
        削除でhoverしていた(row, i)の行番号の意味が変わるため、デリゲートのhoverを落とす。
        """
        item = self._source_action_items.pop(source_id, None)
        self._source_dot_items.pop(source_id, None)
        if item is not None:
            delegate = self._source_table.itemDelegateForColumn(_SOURCE_ACTION_COL)
            if isinstance(delegate, _ActionDelegate):
                delegate.clear_hover()
            self._source_table.removeRow(self._source_table.row(item))
        self._source_rows = [r for r in self._source_rows if r.source_id != source_id]
        self._update_tab_labels()
        self._refresh_states()      # ●列・操作列・要約を貼り直す
```

`_ActionDelegate.editorEvent`（`:305-319`）は `index.data(_IDENT_ROLE)` を
`on_click` の**前**に取り出してから呼び、戻ったあとは `index` も `option.rect` も
触らない（`return True` するだけ）。**`on_click` の中で行を消しても安全**である。

### 4.7 `assets/ti-trash.svg`（新規）

既存の `ti-*.svg` と同じ Tabler Icons（MIT）の outline 24px。書式も揃える。

```svg
<svg
  xmlns="http://www.w3.org/2000/svg"
  width="24"
  height="24"
  viewBox="0 0 24 24"
  fill="none"
  stroke="currentColor"
  stroke-width="2"
  stroke-linecap="round"
  stroke-linejoin="round"
  class="icon icon-tabler icons-tabler-outline icon-tabler-trash"
>
  <path stroke="none" d="M0 0h24v24H0z" fill="none" />
  <path d="M4 7l16 0" />
  <path d="M10 11l0 6" />
  <path d="M14 11l0 6" />
  <path d="M5 7l1 12a2 2 0 0 0 2 2h8a2 2 0 0 0 2 -2l1 -12" />
  <path d="M9 7v-3a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v3" />
</svg>
```

`_load_svg_icon`（`ui/widgets.py:177`）が `QSvgRenderer` で読んで単色に塗るので、
`stroke="currentColor"` のままで問題ない（既存アイコンと同じ）。

### 4.8 `docs/data_structure_v3.md`（**実装と同じコミットで改訂する**）

オンディスクの形式が変わるので、設計書を古いままにしない。
`data_structure_v3.md` は過去の記録ではなく**形式の唯一の根拠**であり、
ここが古いと次の実装が誤る。以下 4 か所に、**この節に書いた文言をそのまま入れる**。

#### (a) §4.2 の目録の JSON 例（現 `docs/data_structure_v3.md:209-210`）

`"next_tree_id": 13,` の直後に 1 行足す。

```json
  "next_source_id": 3,
  "next_tree_id": 13,
  "deleted_sources": [],
```

#### (b) §4.2 のキー表（現 `:239` の行の直後）

`next_source_id / next_tree_id` の行と `sources[sid].name` の行のあいだに入れる。

```
| `deleted_sources` | list[int] | ユーザーが明示的に削除したソースの sid。`raw/sources/<sid>/` を消してよいという印（§5.8）。キーが無い目録は空リストとして読む |
```

#### (c) §5.4 のゴミ回収（現 `:358-359` と、その下の段落 `:362-364`）

擬似コードの「削除しない（報告のみ）」の行を差し替える。

```
削除する:
  ...（既存のまま）
  - raw/sources/<sid>/ のうち、どちらの目録にも存在せず、かつ
    どちらかの目録の deleted_sources に載っている sid（＝ユーザーが削除したソース、§5.8）

削除しない（報告のみ）:
  - raw/sources/<sid>/ のうち、どちらの目録にも存在せず、deleted_sources にも無い sid
```

続く段落（「`raw/` だけは自動削除しない。…削除はユーザーの判断に委ねる。」）の末尾に
1 文を足す。

> ただし、ユーザーが明示的に削除したソース（目録の `deleted_sources` に載っている `sid`）
> だけは例外で、参照されなくなった時点で削除する（§5.8）。中断したインポートの残骸と
> 区別するための印がこのキーである。

#### (d) §5.8 を新設（現 `:404-426` の §5.7 の直後、`## 6. 起動` の手前）

以下をそのまま入れる。

```markdown
### 5.8 ソースの削除

インポート済みのソースを 1 つ、プロジェクトから取り除く
（docs/delete_source_plan.md）。`sources[sid]` の行が目録から消えるため、
リネーム・個体の削除と同じく**新しい世代の作成が必要**である。

- 書くのは目録だけで、npy の書き込みはゼロ（§5.6 と同じ「目録だけの世代」）
- **未保存の変更があるときは実行しない。** 目録のサマリが npy より先に進むのを
  防ぐため（`import_las_files` と同じ規律）
- **そのソース由来の点を持つ個体が 1 つでもあれば実行しない。** 個体は
  `xyz` のコピーを持つので表示は続くが、不変条件 5・6・8 が黙って壊れる。
  §7.2 でこれらを「検査しない。実装によって維持する」と決めた以上、入口で弾く
- `next_source_id` は戻さない。削除した `sid` は再利用しない（§5.7 と同じ理由）

**実体の回収は 1 世代あと。** 削除の世代 `R` の時点では 1 つ前（`R-1`）が
まだその `sid` を参照しているので、`data/sources/<sid>/` も `raw/sources/<sid>/` も
残る。つまり `project.json` を `R-1` に書き換えれば復活する。次の世代（`R+1`）で
両方の目録から外れ、ゴミ回収が両方を消す。**戻せるのは 1 世代のあいだだけ**である
（§5.7 と同じ境界）。

**墓標（`deleted_sources`）。** `raw/` は本設計で唯一、参照されなくなっても
自動削除しない領域である（§5.4）。孤児の典型が中断したインポートの残骸であり、
削除してよいものと区別がつかないためである。ユーザーが削除したソースの `sid` を
目録の `deleted_sources` に載せることで、ゴミ回収が区別できるようにする。

- 墓標は `raw/sources/<sid>/` が実在するあいだだけ世代をまたいで持ち越す。
  削除に成功すればディレクトリが消え、次の世代で墓標も落ちる。
  削除に失敗すれば残るので、次の世代で再試行される（§5.4 の「削除の失敗は無視する」
  を保ったまま自己修復する）
- `next_source_id` が戻らないので、墓標の `sid` が別のソースへ再発行されることはない
- `json_version` は **3 のまま**。キーを持たない既存の目録は空リストとして読み、
  このキーを知らない版で読んでも `raw/` が消えないだけで壊れない

実装上の注意: 削除は `TreeStore.meta.sources` を**書き換えずに**行う。新しい dict を
`_commit_generation(sources=...)` へ渡す。直接キーを取り除くと、§5.7 の個体の削除と
同じ理由で「1 つ前の世代」のスナップショットまで削除後の状態になり、ゴミ回収が
実データを 1 世代早く消してしまう（§5.7 が退避で埋め合わせている問題を、
こちらは起こさない形で書く）。
```

---

## 5. 作業手順

1. **`core/project_store.py`** … §4.1 (a)〜(d)。`Iterable` の import を忘れない。
2. **`core/tree_store.py`** … §4.2 (a)〜(d)。
   ここまでで `python -m pytest tests/ -q` が**従来どおり全部通る**ことを確認する
   （まだ UI を触っていないので、既存テストは1つも落ちないはず）。
3. **§6 のテストを足す** … `tests/test_project_store.py` と `tests/test_tree_store.py`。
   UI 無しで削除の全経路が確認できる状態にしてから UI に進む。
4. **`assets/ti-trash.svg`** … §4.7。
5. **`ui/right_panel.py`** … §4.4。`python -c "import ui.right_panel"` が通ること。
6. **`ui/advance_table_dialog.py`** … §4.6。`python -c "import ui.advance_table_dialog"` が通ること。
7. **`main.py`** … §4.3。
8. **`docs/data_structure_v3.md`** … §4.8 (a)〜(d)。**飛ばさない。**
   §4.8 に入れる文言をそのまま用意してあるので、貼って前後の空行を整えるだけでよい。
   オンディスク形式が変わるので、設計書が古いまま残ると次の実装が誤る。
9. **`CLAUDE.md`** … §8。
10. §7 の手動確認。

---

## 6. テスト（`tests/`、QApplication は立てない）

### 6.1 前提: 削除できるソースを作る

`tests/conftest.py` の `built_project` は**2ソースとも両方の個体に使われている**ので、
そのままでは削除できない。どちらかで用意する。

```python
def _free_all_sources(store):
    """2つの個体を未分類に戻して、どちらのソースも個体から参照されない状態にする。"""
    store.unassign_tree(1)
    store.unassign_tree(2)
    store.save()
```

### 6.2 `tests/test_project_store.py`

| テスト | 確認すること |
|---|---|
| `test_catalog_roundtrip_keeps_deleted_sources` | `deleted_sources=[2]` の目録を `commit_catalog` → `load_catalog` で往復しても保たれる |
| `test_catalog_without_deleted_sources_key_still_loads` | キーを持たない JSON を直接書いて `load_catalog` し、`deleted_sources == []` になる（既存プロジェクトの互換） |
| `test_collect_garbage_removes_tombstoned_raw` | 参照集合から外れ、かつ墓標に載っている `raw/sources/<sid>/` が消える |
| `test_collect_garbage_keeps_tombstoned_raw_while_referenced` | 墓標に載っていても、`prev_cat` が参照しているうちは消えない |
| `test_collect_garbage_still_reports_unknown_raw_orphans` | 墓標に載っていない孤児は**消えず** `orphan_raw_source_ids` に載る（中断インポートの残骸） |
| `test_surviving_deleted_sources_drops_missing_dirs` | `raw/` が消えた `sid` は刈られ、残っている `sid` は残る |

### 6.3 `tests/test_tree_store.py`（「ソースの削除」の節を新設）

| テスト | 確認すること |
|---|---|
| `test_delete_source_commits_a_catalog_only_generation` | `meta.rev` が進み `parent` が旧 rev、`sid` が `meta.sources` から消え、`_data_file_set(folder)` が**増えていない**。開き直しても消えたまま |
| `test_delete_source_is_rejected_while_a_tree_uses_it` | `built_project` のまま `delete_source(1)` が `SourceInUseError`。`meta.sources` も `meta.rev` も変わらない。例外文に個体名が入る |
| `test_delete_source_is_rejected_with_unsaved_changes` | `create_tree` 直後に `delete_source` が `ValueError`。世代は増えない |
| `test_delete_source_unloads_the_pool_first` | `load_source(1)` 後に削除すると `is_source_loaded(1)` が False、`view_state["clip_mask"]` / `source_visible` / `_vis_cache` からキーが消える |
| `test_delete_source_keeps_data_and_raw_for_one_generation` | 削除直後は `raw/sources/0001/` も `data/sources/0001/` も**残っている**（1世代の切り戻し） |
| `test_delete_source_collects_raw_on_the_next_generation` | 削除のあと `rename_tree` 等でもう1世代作ると、両方**消えている** |
| `test_delete_source_tombstone_survives_a_reopen` | 削除後に `TreeStore.open` し直しても `meta.deleted_sources == [sid]` で、まだ `raw/` は残る。そのあと世代を1つ作ると消える |
| `test_delete_source_tombstone_is_dropped_once_raw_is_gone` | `raw/` が消えた次の世代で `meta.deleted_sources == []` |
| `test_delete_source_keeps_next_source_id` | `next_source_id` が戻らない。開き直しても同じ |
| `test_delete_source_does_not_corrupt_the_previous_catalog` | 削除の世代を作ったあと `project.json` の `rev` を `prev_rev` に書き換えて `TreeStore.open` すると、そのソースが復活し `check_refs` が空（＝**切り戻しが本当に効く**） |

最後の1本が §3.2 の「`self.meta.sources` を書き換えない」の回帰テストである。**必ず入れる。**

### 6.4 `tests/test_action_delegate.py`

既にボタン数可変（`_make_delegate(n)`）で書かれているので、
`n=3` のケースが含まれているか確認し、無ければパラメータに足すだけでよい。

---

## 7. 手動確認（実機）

1. **右クリック（プロジェクトパネル・未ロードのソース）** — メニュー最下段に
   「ソースを削除」。個体行には**出ない**こと。
2. 確認ダイアログで Cancel → 何も起きない。Yes → 行が消え、ステータスに
   「〜 を削除しました（世代 000013-…）」。
3. **ロード済みのソース**を右クリックして削除 → 3Dビューからその点群が消え、
   ロード済みパネルからも行が消える。カメラは動かない。
4. **個体が使っているソース** → 「ソースを削除できません」に個体名が並び、中止される。
5. **未保存の変更があるとき**（個体を作った直後・自動保存が走る前）に削除 →
   「未保存の変更があります」。※自動保存下では出にくいので、再現できなければ飛ばしてよい。
6. **Advance（プロジェクト）** — Source タブの操作列に3本目のゴミ箱。
   ホバーでツールチップ。押して削除すると**その行だけ**が消え、
   タブ名が `Source (N-1)` に、下の要約の件数と容量も減ること。
   並べ替えた状態・検索で絞った状態でも、消えるのが正しい行であること。
   Tree タブの操作列は**2本のまま**であること。
7. **ディスク** — 削除直後に `raw/sources/<sid>/` と `data/sources/<sid>/` が
   **まだ残っている**こと。`revs/<新rev>.json` に `"deleted_sources": [<sid>]` があること。
   そのあと個体名を変える等で1世代進めると、**両方消えている**こと。
8. **切り戻し** — 7 の「まだ残っている」状態で `project.json` の `rev` を
   `prev_rev` の値に書き換えて開き直すと、削除したソースが元どおり出ること。
9. **開き直し** — 削除後にアプリを再起動しても、そのソースが出ないこと。
   起動時のゴミ回収で `raw/` が消えていないこと（まだ1世代しか進んでいないため）。

---

## 8. `CLAUDE.md` の更新

| 行 | 変更 |
|---|---|
| 53 | `project_store.py` の説明に `surviving_deleted_sources`（墓標の刈り込み）を足す |
| 158 | `ProjectTreeView` が素通しするシグナル一覧に `sig_source_delete_requested` を足す |
| 757-760 | 「個体行の右クリックには 未分類に戻す が付く」の段落の後に、**ソース行には「ソースを削除」が付く**旨と `docs/delete_source_plan.md` への参照を足す |
| 801-803 | 「`raw/` は孤児でも自動削除しない」に、**目録の `deleted_sources` に載っている `sid` だけは例外**である旨を足す |
| 914-921 | Garbage collection の段落に、墓標の規則（1世代あと・自己修復）を2文で足す |
| 1025-1035 | `TreeStore` の公開 API 一覧に `delete_source(source_id) -> None` と `trees_using_source(source_id) -> list[int]` を足す |
| 1140 付近 | "Individual (tree) creation flow" の un-assign の説明の後ろに **"Source deletion"** の小節を作り、拒否条件2つ・目録だけの世代・1世代あとの回収・`_commit_generation(sources=...)` を使う理由（`_unassigned_tree_snapshot` との非対称）を書く |
| 779-790 付近（ディレクトリ図の直後） | 目録のキーの説明に `deleted_sources` を足す |

`README.md` は該当なし。

---

## 9. 変更しないもの

- **`unassign_tree` と `_unassigned_tree_snapshot`**（`tree_store.py:317-326`、`1160-1163`）。
  §3.2 の書き方の方が素直だが、今回の範囲ではない。§12 に持ち越す。
- **`core/object_table.py:131-145` `_main_source` の `f"#{sid}"` フォールバックと
  `core/adjacency.py:80` の `if sid in meta.sources`。** 「使っている個体があれば拒否」を
  採ったので原理的には通らなくなるが、保険として残す。
- **`import_las_to_npy`（`project_store.py:609`）の「目録に無い `sid` の `raw/` を回収する」規則。**
  対象は「これから使う ID」だけで、墓標の `sid` は `next_source_id` が戻らない以上
  二度と発行されない。干渉しない。
- **`_pool_dir`（`project_store.py:212`）の大文字フォールバック。** 削除も同じ解決を通る。
- **複数選択での一括削除。** 両パネルとも `SingleSelection`（§2.5）。
- **個体（Tree）の削除**。既存の「未分類に戻す」がそれにあたる。

---

## 10. 要確認（たたき台として残した判断）

| 箇所 | たたき台 | 迷った理由 |
|---|---|---|
| メニューの文言 | 「ソースを削除」 | 並行して `docs/ui_english_labels_plan.md`（UI の英語化）が控えている。**実装時にそのファイルが既に英語なら `Delete Source` を使う**こと。ツールチップも同様（`Delete this source from the project...`） |
| `"deleted_sources"` を常に書くか | **常に書く**（空なら `[]`） | 空のとき省く方が目録は小さいが、キーの有無で分岐が増える。目録は個体300件でも50KB程度（v3 §5.5）なので、数バイトのために分岐を作らない |
| 確認ダイアログの文面 | 「元の LAS からインポートし直さないと戻せません」＋切り戻しの但し書き | 「1世代なら戻せる」は正確だが、`project.json` を手で書き換える操作であり一般ユーザー向けではない。括弧で添えるに留めた。不要なら1行消してよい |
| 削除できないときの文面 | 個体名を最大10件（`_DELETE_PREVIEW`）並べる | `_warn_duplicate_sources`（`main.py:772`）は `setDetailedText` で全件を畳んでいる。個体数は多くなりうるので、同じく `setDetailedText` を足してもよい |
| Advance から削除したあとの `_source_rows` | 行を取り除く（§4.6） | 「削除済み」として薄く残す案もあるが、`_update_summary` と `_apply_filter` の両方に例外が要る。取り除く方が状態が1つ減る |

---

## 11. 実装プロンプト

> 以下をそのまま別セッション（Sonnet / Effort 高 / ローカル）に貼る。

```
リポジトリ C:\Users\kariyazono\Desktop\mist（ブランチ dev_20260904）で、
docs/delete_source_plan.md に従って「インポートしたソースの削除」を実装してください。

■ 進め方
1. まず docs/delete_source_plan.md を全文読む。§3 が設計、§4 がファイルごとの差分仕様、
   §5 が作業順、§6 がテスト、§8 が CLAUDE.md、§9 が変更しないもの。
2. 行番号は手順書の作成時点のもの。編集すると後続がずれるので、行番号ではなく
   関数名・クラス名で当たること。
3. §5 の順（project_store → tree_store → テスト → assets → right_panel →
   advance_table_dialog → main.py → docs → CLAUDE.md）で進める。
   core/ を直し終えた時点で python -m pytest tests/ -q が従来どおり全部通ること、
   ui/ を1ファイル直すごとに python -c "import <module>" が通ることを確認する。

■ 絶対に守ること
- TreeStore.delete_source は self.meta.sources を書き換えない。新しい dict を作って
  _commit_generation(sources=...) に渡す。直接 del すると _commit_generation が返す
  prev_cat も同じ Catalog オブジェクトなので削除済みになり、ゴミ回収が data/ を
  1世代早く消す（切り戻しが壊れる）。手順書 §3.2 と、回帰テスト
  test_delete_source_does_not_corrupt_the_previous_catalog を必ず入れること。
- unassign_tree と _unassigned_tree_snapshot には一切手を入れない（§9）。
  delete_source の方が素直な書き方だが、今回は揃えない。
- json_version は 3 のまま。deleted_sources は _catalog_from_dict で
  data.get("deleted_sources", []) として読む。既存プロジェクトの目録には
  このキーが無いので、KeyError にしてはいけない。
- collect_garbage は例外を外に出さない（削除の失敗は無視する）。raw/ の削除も
  _rmtree_ignore_errors を使うこと。
- 墓標に載っていない raw/ の孤児は今までどおり「消さずに orphan_raw_source_ids へ
  載せるだけ」。中断したインポートの残骸を消してはいけない。
- next_source_id は戻さない。削除した sid を再利用しない。
- 「ソースを削除」は個体行には絶対に出さない（on_delete を渡さない）。
- ui/advance_table_dialog.py の _make_action_delegate はソース表と個体表で共有されて
  いる。with_delete フラグでソース表だけ3本にすること。個体表は2本のまま。
- 定数名・シグナル名・METRIC_* などのキー文字列は勝手に変えない。

■ メニューの文言
手順書は「ソースを削除」で書いてある。もし ui/right_panel.py の周囲のメニュー項目が
既に英語（Load / Unload / Rename …）になっていたら、"Delete Source" を使うこと
（UI 英語化 docs/ui_english_labels_plan.md が先に入っている場合）。
どちらの言語かは、そのファイルの既存のメニュー文字列に合わせる。

■ テスト（§6）
- tests/conftest.py の built_project は2ソースとも個体に使われているので、
  そのままでは削除できない。§6.1 のヘルパーで先に個体を未分類に戻すこと。
- §6.2（project_store 6本）と §6.3（tree_store 10本）を入れる。
- テストは core/ のみ。QApplication は立てない。

■ ドキュメント（コードと同じ作業ツリーに含める。省略しない）
- docs/data_structure_v3.md を §4.8 の (a)(b)(c)(d) のとおり改訂する。
  (a) §4.2 の JSON 例に "deleted_sources": [] を 1 行、
  (b) §4.2 のキー表に 1 行、
  (c) §5.4 のゴミ回収の擬似コードと、その下の段落に但し書き、
  (d) §5.8「ソースの削除」を新設（§5.7 の直後、"## 6. 起動" の手前）。
  §4.8 に入れる文言がそのまま書いてあるので、自分で言い換えずに貼ること。
  data_structure_v3.md はオンディスク形式の唯一の根拠なので、ここを古いまま
  残してはいけない。
- CLAUDE.md を §8 の表のとおり更新する。

■ 終わったら
- python -m pytest tests/ -q が全部通ること。
- §7 の手動確認9項目をユーザーが実機で行えるよう、何を直したかの要約
  （ファイルごとの変更行数）を出す。
- コミットとブランチ操作は行わない。変更を作業ツリーに残すところまで。
```

---

## 12. 持ち越し

- **`unassign_tree` の `_unassigned_tree_snapshot` を `_commit_generation(trees=...)` へ
  作り直す。** `delete_source` と同じ形にできれば、`TreeStore` から状態が1つ減る。
  ただし `unassign_tree` は「その場でコミットする経路」と「次の `save()` に相乗りする経路」の
  両方を持つため、後者では `self.meta.trees` を先に更新しないと右パネルが古いままになる。
  単純な置き換えにはならない。別途 1 本の手順書に値する。
- **ソースの一括削除。** 両パネルを `ExtendedSelection` にする話とセットになる。
  Advance のチェックボックス列（`ui/export_dialog.py` の選択と同じ形）を使う案もある。
- **削除の取り消し（1世代の切り戻し）を UI から行えるようにする。**
  いまは `project.json` を手で書き換えるしかない。個体の削除（v3 §5.7）も同じ状況なので、
  「1つ前の世代で開く」を復旧ダイアログ（`main.py:579` `_open_with_prev_generation`）以外からも
  呼べるようにする話として、まとめて扱うのが筋が良い。
- **`raw/` の孤児の掃除をユーザーに提供する。** 墓標の仕組みが入ると、
  「報告のみ」の孤児（中断インポートの残骸）だけが残る。
  ステータスの一言（`_orphan_raw_note`）から削除へ進める導線は、今回は作っていない。
