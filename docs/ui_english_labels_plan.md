# UI 日本語ラベルの英語化 — 実装手順書

対象ブランチ: `dev_20260904` / 作成: 2026-09-21
成果物: 本書（対応表 §4〜§6 ＋ 手順 §9 ＋ 実装プロンプト §12）

---

## 1. 決定事項（ユーザーが決めたこと）

| 論点 | 決定 |
|---|---|
| 対象範囲 | **UI 表示テキスト**（ツールチップ・列見出し・ウィンドウ/グループ見出し・ダイアログ本文・ステータス行・プレースホルダ）**＋ 例外メッセージ**（`core/` の `raise` 文）|
| 対象外 | `ui/scene.py` の `print()` デバッグ出力、コメント・docstring、QSS 内のコメント |
| 用語 | 個体 = **Tree** / 未分類 = **Unassigned** / 世代 = **revision** |
| 実装方式 | **リテラルを直接書き換える**（`ui/strings.py` への集約も Qt `tr()` も行わない）|
| 文面 | **英語 UI として自然に短く**（日本語の直訳はしない）|

### 1.1 たたき台のレビューで決めたこと（2026-09-22）

| 論点 | 決定 | 理由 |
|---|---|---|
| `ロード済み` を `Loading` にするか | **`Loaded` のまま** | `Loading...` を進捗ダイアログで使う（`main.py` 952・980・1021・1026・1034）ので同じ語が 2 つの意味で同時に画面に出る。加えて語彙全体が動詞 `Load` / `Unload` にぶら下がっており、`Loaded` はその過去分詞。代案 `In Memory` は見出しだけなら通るが、行の状態 4 箇所まで揃えると長い |
| `点群間距離` を `C2C` と割り切るか | **値の名前としても `C2C` を使う** | UI には無関係な距離がもう一つある（隣接ダイアログの `Search distance` と行の `2.34 m` ギャップ）。`Distance (m)` だけでは何の距離か判別できない。`C2C 対象:`（`loaded_table_dialog.py:280`）で **すでに日本語 UI に C2C が入っている**ので、導入コストが無い |
| `Hide selected points (H)` | **`Hide selection (H)`** | 兄弟のツールチップ（`Start selection` / `Clear selection` / `Invert selection`）と形が揃う。ボタン本体が `Hide (H)` なので「点を隠す」と読まれる |

`C2C` の決定が及ぶのは 4 箇所: 列見出し（§4.6 の 95・97）、⇅ の指標名（§4.1 の 74）、
進捗ダイアログ（§5.1 の 1203・1206）、`C2C target:`（変更なし）。
**`METRIC_DISTANCE` などの定数名は変えない。**

---

## 2. 前提（コードを読んで分かったこと）

計測ではなく、`main.py` と `ui/*.py`・`core/*.py` を AST で走査して得た事実。

- **日本語を含む文字列リテラルは 234 種・328 箇所**（docstring を除く）。内訳は
  `main.py` 168、`ui/advance_table_dialog.py` 32、`ui/loaded_table_dialog.py` 28、
  `ui/adjacent_load_dialog.py` 17、`core/tree_store.py` 15、`ui/left_panel.py` 13、
  `ui/right_panel.py` 13、`core/panel_metrics.py` 11、`ui/scene.py` 11、
  `ui/new_project_dialog.py` 9、`core/project_store.py` 7、その他 4。
- **ボタン文言は既に英語**（`New Project` / `Create Tree` / `Hide (H)` / `Set Pivot` …、
  `ui/left_panel.py` 140〜455）。ウィンドウタイトルも英語
  （`main.py:658` `f"MIST — {name} ({n} source(s) / {m} tree(s), loaded {p:,} pts)"`）。
  **残っている日本語は、ツールチップ・表の列見出し・ダイアログ・ステータス行に集中している。**
  → 用語を既存の英語ラベルに合わせるのが最も安い（`Create Tree` があるので 個体=Tree）。
- **約 4 割は f-string の断片**である。`ast` が 234 種と数えるのは
  `f"ソース {n} 件 / 個体 {m} 件"` を `'ソース '` `' 件 / 個体 '` `' 件'` の 3 リテラルと
  数えるため。**文字列 → 文字列の一括置換では正しい英語にならない**ので、
  対応表を A（単独リテラル）と B（文単位）に分ける。**これが本書の構成の理由。**
- **列見出しは索引キーにもなっている。**
  `ui/advance_table_dialog.py:104-105` `_SOURCE_COLUMNS.index("操作")`、
  `ui/loaded_table_dialog.py:97-98` `_COLUMNS.index("距離(m)")` / `.index("操作")`。
  片方だけ直すと **import 時に `ValueError` で即死する**（黙って壊れないので安全側）。
- **`core/` の例外文は UI にそのまま出る。** `main.py` は
  `QMessageBox.critical(self, "エラー", str(e))` を 8 箇所で呼ぶ（534・758・860・960・992・
  1642・1810・1847）。→ 例外メッセージを範囲に入れないと、画面の日本語は消えない。
- **表示専用の日本語が 2 つだけ値として往復している。**
  `core/panel_metrics.py:165` の `"対象"`（`DISTANCE_TARGET` 番兵の表示）と、
  `ui/adjacent_load_dialog.py:93` `_row_block_reason` の戻り値 `"ロード済み"` / `"残存0"`。
  どちらも **比較には使われず、そのまま `QLabel` / `_NumItem` に入るだけ**
  （`DISTANCE_TARGET` の利用箇所は `panel_metrics.py` の 71・132・145・165 のみ）。
  → 文字列を変えても挙動は変わらない。ただし**テストが値を直接 assert している**（§8）。
- **`QSettings` は使っていない。** ラベル文字列がディスクに残ることはないので、
  既存プロジェクトとの互換性の問題は一切発生しない。
- **`tests/` で日本語リテラルを assert しているのは 5 箇所だけ**
  （`test_adjacent_row_block.py` 13・17・21、`test_panel_metrics.py` 119・207）。
  `test_project_store.py:809` の日本語は `pytest.skip` の理由文で UI ではない。
- **`CLAUDE.md` が日本語ラベルを引用しているのは 22 行**（91・146・196・263・306・328・333・
  483・487・490・514・540・576・598・612・614・616・619・623・645・651・665）。`README.md` は 0 行。

---

## 3. 用語集（対応表の土台）

| 日本語 | 英語 | 根拠 |
|---|---|---|
| ソース | Source | 既存の英語ラベル・`SourceEntry` |
| 個体 | Tree | `Create Tree` ボタン、`tree_store` / `create_tree` |
| 未分類（点） | unassigned (points) | `n_assigned`（§1 の決定）|
| 点数 | Points | — |
| 世代 | revision | `meta.rev` / `revs/` |
| 目録 | catalog | `commit_catalog` / `_catalog_to_dict` |
| プール | pool | `_pool_dir` |
| ロード / アンロード | Load / Unload | 既存の `Unload All` ボタン |
| ロード済み / 未ロード | Loaded / Not loaded | — |
| 未保存（の変更） | unsaved (changes) | `dirty` |
| 起点 | Origin | `AdjacentItem.reason == "origin"` |
| 所属 | Parent | `reason == "parent"` |
| 由来 / 主な由来 | Sources / Main Source | `n_source_ids` / `main_source_name` |
| 操作 | Actions | 列見出し |
| メモリ | Memory | 列見出し |
| 距離 | C2C | `METRIC_DISTANCE`。値の名前としても C2C を使う（§1.1）|
| 検知距離 | Search distance | §11 で要確認 |
| サーチ | Search | — |
| 残存0 | Empty | §11 で要確認 |
| 対象 | Target | `DISTANCE_TARGET` |
| 高さクリップ | Height clip | 既存の `Height Clip` 見出し |
| 回転中心 | Pivot | 既存の `Set Pivot`（§11 で要確認）|

区切り記号は **`・` → `·`、`、` → `, `、`〜` → `–`、`…`/`...` はそのまま**とする。
`「」` は `"` に置き換える。

---

## 4. 対応表 A — 単独リテラル（1:1 で置換できる）

置換は**その行のその引数だけ**。同じ日本語でも役割が違う箇所があるので、必ず行番号で当たる。

### 4.1 `core/panel_metrics.py`

| 行 | 現在 | 英語 |
|---|---|---|
| 55 | 未分類点の割合。目録の値なので未ロードのソースでも出る | Share of unassigned points. Comes from the catalog, so it shows for sources that are not loaded. |
| 56 | 点数 | Points |
| 57 | 全点数。目録の値なので未ロードのソースでも出る | Total points. Comes from the catalog, so it shows for sources that are not loaded. |
| 58 | 未分類点数 | Unassigned |
| 59 | 未分類点の点数。目録の値なので未ロードのソースでも出る | Number of unassigned points. Comes from the catalog, so it shows for sources that are not loaded. |
| 64 | 未分類点の割合。目録の値のまま（プールの実測ではない） | Share of unassigned points. Still the catalog value, not measured from the pool. |
| 65 | 点数 | Points |
| 66 | いまプールにある点数の実測（未保存の編集が出る） | Points currently in the pool, measured live (includes unsaved edits). |
| 74 | 距離 | C2C |
| 75-76 | ロード済みAdvanceで最後に計算した…消える | Shortest C2C distance (m) from the last calculation in the loaded Advance table. Large clouds are thinned to about 10%, so the value can be an over-estimate. Cleared when the load set changes. |
| 165 | 対象 | Target |

### 4.2 `ui/left_panel.py`

| 行 | 現在 | 英語 |
|---|---|---|
| 165, 170 | プロジェクトを閉じてから使えます | Available after the current project is closed |
| 236 | 選択開始 (Space) | Start selection (Space) |
| 245 | 選択解除 (D) | Clear selection (D) |
| 259 | 選択点を非表示 (H) | Hide selection (H) |
| 266 | 選択範囲を反転 (I) | Invert selection (I) |
| 278 | クリップを1手戻す (Ctrl+Z) | Undo one clip step (Ctrl+Z) |
| 284 | クリップを全て戻す (R) | Reset all clips (R) |
| 319 | Top (−Z → 中心) | Top (−Z → center) |
| 320 | Bottom (+Z → 中心) | Bottom (+Z → center) |
| 325 | Iso（等角） | Iso (isometric) |
| 349 | Zoom to Fit（表示中の点群に合わせる） | Zoom to Fit (fit the visible points) |
| 414 | 高さクリップを編集（上下のレイヤを表示） | Edit the height clip (shows the layers above and below) |

### 4.3 `ui/right_panel.py`

| 行 | 現在 | 英語 |
|---|---|---|
| 328, 451 | 行に表示する値を選ぶ | Choose the value shown on each row |
| 336 | Advance: ソース・個体の詳細を一覧する | Advance: list details for every source and tree |
| 340 | プロジェクト | Project |
| 422 | アンロード / ロード | Unload / Load |
| 423 | 隣接ソース・個体もロード... | Load with adjacent sources and trees... |
| 427 | 名前を変更 | Rename |
| 431 | 未分類に戻す | Return to Unassigned |
| 457 | Advance: ロード済みのソース・個体の実測値を一覧する | Advance: list measured values for loaded sources and trees |
| 461 | ロード済み | Loaded |

### 4.4 `ui/adjacent_load_dialog.py`

| 行 | 現在 | 英語 |
|---|---|---|
| 101 | ロード済み | Loaded |
| 103 | 残存0 | Empty |
| 111 | 隣接ソース・個体のロード | Load Adjacent Sources and Trees |
| 134 | 検知距離 | Search distance |
| 142 | サーチ | Search |
| 163 | 閉じる | Close |
| 170, 200 | サーチを押してください | Press Search. |
| 208 | 隣接するソース・個体はありません | No adjacent sources or trees. |
| 275 | 起点 | Origin |
| 277 | 所属 | Parent |
| 290 | このグループをまとめて選択 / 解除 | Select or clear this whole group |

### 4.5 `ui/advance_table_dialog.py`

| 行 | 現在 | 英語 |
|---|---|---|
| 97-98 | `["", "Name", "点数", "未分類", "Prog.", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "メモリ", "操作"]` | `["", "Name", "Points", "Unassigned", "Prog.", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "Memory", "Actions"]` |
| 99-100 | `["", "未保存", "Name", "点数", "由来", "主な由来", …, "メモリ", "操作"]` | `["", "Unsaved", "Name", "Points", "Sources", "Main Source", …, "Memory", "Actions"]` |
| 104, 105 | `.index("操作")` | `.index("Actions")` |
| 389 | 閉じる | Close |
| 414, 457, 578, 585 | ロード済み / 未ロード | Loaded / Not loaded |
| 463, 592 | 未保存の変更があるためアンロードできません | Has unsaved changes — cannot be unloaded |
| 496 | 検索: | Search: |
| 498 | ソース名・個体名の一部（空白区切りでAND） | Part of a source or tree name (space-separated terms are ANDed) |
| 545 | アンロード / ロード | Unload / Load |
| 549 | 隣接ソース・個体も含めてロード... | Load with adjacent sources and trees... |

### 4.6 `ui/loaded_table_dialog.py`

| 行 | 現在 | 英語 |
|---|---|---|
| 95 | `["", "Name", "点数", …, "距離(m)", "操作"]` | `["", "Name", "Points", …, "C2C (m)", "Actions"]` |
| 97 | `.index("距離(m)")` | `.index("C2C (m)")` |
| 98 | `.index("操作")` | `.index("Actions")` |
| 111 | Advance（ロード済み） | Advance (Loaded) |
| 140 | 閉じる | Close |
| 160 | アンロード | Unload |
| 197 | 表示 / 非表示 | Show / hide |
| 280 | C2C 対象: | C2C target: |
| 284 | 計算 | Compute |
| 286 | 点数が多い点群は自動的に約10%に間引いてから計算します（…安全側の近似値になることがあります） | Clouds with many points are thinned to about 10% before the calculation (the result can be a safe over-estimate of the true shortest distance). |
| 308 | 比較する相手がありません（2 件以上ロードしてください） | Nothing to compare against (load at least 2). |
| 335 | 対象 | Target |

### 4.7 その他の UI ファイル

| ファイル:行 | 現在 | 英語 |
|---|---|---|
| `ui/export_dialog.py:75` | 出力する点群を選択 | Select Clouds to Export |
| `ui/select_pane.py:113` | このグループをまとめて選択 / 解除 | Select or clear this whole group |
| `ui/new_project_dialog.py:37` | プロジェクト名: | Project name: |
| `ui/new_project_dialog.py:39` | 例: forest_plot_01 | e.g. forest_plot_01 |
| `ui/new_project_dialog.py:43` | 作成先: | Location: |
| `ui/new_project_dialog.py:48` | 参照... | Browse... |
| `ui/new_project_dialog.py:69` | 作成先のフォルダを選択 | Select the parent folder |
| `ui/new_project_dialog.py:91` | 使えないプロジェクト名です | Invalid project name |

### 4.8 `main.py` の短い固定文言

| 行 | 現在 | 英語 |
|---|---|---|
| 204 | 処理中 | Working |
| 335 | プロジェクトフォルダを選択 | Select a project folder |
| 341, 2043 | プロジェクトではありません | Not a project |
| 376 | 既にプロジェクトです | Already a project |
| 389 | 空でないフォルダです | Folder is not empty |
| 402 | フォルダを作成できませんでした | Could not create the folder |
| 444 | プロジェクトを閉じる | Close project |
| 453, 1528, 1649 | 保存中... | Saving... |
| 459, 534, 758, 860, 960, 992, 1437, 1534, 1642, 1655, 1810, 1847 | エラー | Error |
| 525 | 対応していないプロジェクト形式 | Unsupported project format |
| 591, 597, 614, 620 | プロジェクトを開けません | Cannot open project |
| 621 | 1つ前の世代でも参照先のファイルが欠けています。 | The previous revision is missing files too. |
| 635 | project.json が見つかりません | project.json not found |
| 648 | 再生成に失敗しました | Rebuild failed |
| 714, 801, 804, 815, 1405, 1739, 1827 | 警告 | Warning |
| 714, 804 | 先にプロジェクトを開いてください | Open a project first. |
| 718 | LASファイルを選択 | Select LAS files |
| 731 | LASファイルを読み込み中... | Reading LAS files... |
| 732 | 読み込み中 | Reading |
| 784 | インポートを中止しました | Import cancelled |
| 801 | 出力可能な点群がありません | No clouds available to export. |
| 815 | 出力対象が選択されていません | Nothing selected to export. |
| 818 | 出力先フォルダを選択 | Select the output folder |
| 823 | LASを書き出し中... | Writing LAS... |
| 952, 980, 1077 | ロード中... / アンロード中... | Loading... / Unloading... |
| 964, 996, 1042, 1088 | 表示を更新中... | Updating view... |
| 988 | 未保存の変更があります | Unsaved changes |
| 1047 | 一部をロードできませんでした | Some items could not be loaded |
| 1093 | 一部をアンロードできませんでした | Some items could not be unloaded |
| 1111, 1152 | 集計中... | Collecting... |
| 1405, 1739, 1827 | 先にソースまたは個体をロードしてください | Load a source or a tree first. |
| 1425 | 選択範囲を計算中... | Computing selection... |
| 1438 | 投影行列がvispyのチェーン変換と一致しません。選択を中止しました。 | The projection matrix does not match vispy's chained transform. Selection cancelled. |
| 1472 | クリップ中... | Clipping... |
| 1484, 1720, 1731 | 処理中... | Working... |
| 1511 | 個体を作成 / 個体名: | Create Tree / Tree name: |
| 1516 | 個体を作成中... | Creating tree... |
| 1547 | 選択を解除しました | Selection cleared |
| 1606 | 名前を変更できません | Cannot rename |
| 1629 | 未分類に戻す | Return to Unassigned |
| 1637 | 未分類に戻しています... | Returning to unassigned... |
| 1703 | 表示中の点群がありません | No points are visible |
| 1725 | Undo しました | Undone |
| 1728 | 履歴がありません | Nothing to undo |
| 1805, 1842 | 検索中... | Searching... |
| 1815 | 回転中心: 近くに点が見つかりませんでした | Pivot: no point found nearby |

---

## 5. 対応表 B — 文を組み立てている箇所（コードごと書き換える）

左が現在のコード、右が置き換え後のコード。**プレースホルダの式は一切変えない。**

### 5.1 `main.py`

| 行 | 置き換え後 |
|---|---|
| 342-343 | `f"{folder.name} has no project.json and no catalog under revs/.\n\n"` `"Use New Project to create one."` |
| 377-378 | `f"{folder.name} is already a MIST project folder.\n\n"` `"Use Open Project to open it."` |
| 390-392 | `f"{folder.name} is not empty.\n"` `"Make this folder a new project?\n\n"` `"project.json and revs/ will be created. Existing files are left alone."` |
| 417 | `f"Closed {name}"` |
| 445-446 | `f"Closing the project will unload {n} loaded item(s). Continue?\n"` `"You will have to load them again next time."` |
| 460 | `f"Not closed — saving failed:\n{e}"` |
| 556-557 | `f"Created project {folder.name}"` `" — use Import LAS to add LAS files"` |
| 561-562 | `f"Opened {len(self.store.meta.sources)} source(s) / "` `f"{len(self.store.meta.trees)} tree(s) (not loaded){self._orphan_raw_note()}"` |
| 575 | `ids = ", ".join(f"{sid:04d}" for sid in orphans)` |
| 576 | `return f" (raw/ still holds source(s) {ids} that the catalog does not reference)"` |
| 587 | `detail += f"\n...and {len(err.missing) - 10} more"` |
| 592 | `f"{err}\n\n{detail}\n\nThere is no previous revision to fall back to."` |
| 598-600 | `f"{err}\n\n{detail}\n\n"` `f"Open the previous revision ({err.prev_rev}) instead?\n"` `"project.json will be rewritten to point at that revision."` |
| 615 | `f"Could not read the previous revision's catalog: {e}"` |
| 636-638 | `"project.json is missing. The current revision can be inferred from the catalog.\n\n"` `f"Revision to use: {latest_rev}\n\n"` `"Rebuild project.json and open?"` |
| 748-749 | `f"Reading: {current_name}\n{done:,} / {total:,} pts  ({pct}%)"` |
| 769-770 | `f"Imported {len(added)} file(s) — not loaded; right-click to load"` `+ self._orphan_raw_note()` |
| 776 | `f"• {d.path.name} — already in the project ({d.conflict})"` |
| 778 | `f"• {d.path.name} — same name as {d.conflict} in this selection"` |
| 783 | `body += f"\n… and {len(lines) - _DUP_PREVIEW} more"` |
| 785-786 | `"No files were imported because some names clash with existing sources.\n"` `"Rename the files and select them again.\n\n" + body` |
| 865 | `f"Exported {n_sources} source(s) and {n_trees} tree(s) to LAS: {out_folder}"` |
| 970 | `f"{'Loaded' if load else 'Unloaded'} source: {name}"` |
| 1002 | `f"{'Loaded' if load else 'Unloaded'} tree: {name}"` |
| 1021 | `self._show_busy(f"Loading... (0/{total})")` |
| 1026, 1034 | `dlg.setLabelText(f"Loading... ({done}/{total}) {…name})` |
| 1048 | `f"Loaded {total - len(failed)} item(s)"` |
| 1064 | `parts.append(f"{len(source_ids)} source(s)")` |
| 1066 | `parts.append(f"{len(tree_ids)} tree(s)")` |
| 1069-1070 | `f"Unload {' and '.join(parts)}?\n"` `"You will have to load them again."` |
| 1096-1097 | `f"Unloaded {done} item(s)"` `+ (f" ({len(failed)} kept — unsaved changes)" if failed else "")` |
| 1203, 1206 | `f"Computing C2C... (0/{total})"` / `f"Computing C2C... ({done}/{tot})"` |
| 1463 | `f"Selected: {n_sel:,} pts — press Hide to hide them"` |
| 1478 | `f"Hidden — {self._visible_point_count():,} pts left"` |
| 1500 | `f"Selection inverted: {n:,} pts"` |
| 1534, 1655 | `f"Auto-save failed:\n{e}"` |
| 1538 | `f"Created {name} ({len(self.store.meta.trees)} tree(s) total / revision {self.store.meta.rev})"` |
| 1607 | `f'A tree named "{new_name}" already exists.\nChoose a different name.'` |
| 1630-1631 | `f"Return {name} ({n_points:,} pts) to unassigned? The tree will be deleted.\n"` `"This can only be undone until the next save."` |
| 1659-1661 | `f"Returned {name} to unassigned ({n_points:,} pts / revision {self.store.meta.rev})"` `+ (f" ({hidden:,} pts are not shown — they come from sources that are not loaded)" if hidden else "")` |
| 1671 | `f"Height clip applied: Z={z_min:.2f}–{z_max:.2f} ({n:,} pts)"` |
| 1680 | `f"Height clip cleared: {n:,} pts"` |
| 1735 | `f"All points shown again: {self._visible_point_count():,} pts"` |
| 1770-1771 | `"The projection matrix does not match vispy's chained transform "` `"(a non-linear transform may have entered the camera chain)."` |
| 1822-1823 | `f"Pivot moved to ({best_xyz[0]:.2f}, {best_xyz[1]:.2f}, {best_xyz[2]:.2f})"` |
| 2044-2045 | `f"{folder} is not a MIST project folder.\n\n"` `"Use New Project to create one."` |

### 5.2 `ui/adjacent_load_dialog.py`

| 行 | 置き換え後 |
|---|---|
| 131 | `layout.addWidget(QLabel(f"Origin: {origin_name} ({origin_kind_label})"))` |
| 367 | `f"{n_selected} selected / {format_point_count(total_points)} to add (~{mb:.0f} MB)"` |

### 5.3 `ui/advance_table_dialog.py`

| 行 | 置き換え後 |
|---|---|
| 606-608 | `f"{n_sources} source(s) / {n_trees} tree(s) · "` `f"{format_point_count(total_points)} total · "` `f"~{format_bytes(total_bytes)} if all loaded"` |

### 5.4 `ui/loaded_table_dialog.py`

| 行 | 置き換え後 |
|---|---|
| 262-265 | `f"{n_sources} source(s) ({n_sources_visible} shown) / "` `f"{n_trees} tree(s) ({n_trees_visible} shown) · "` `f"{format_point_count(total_points)} loaded · "` `f"~{format_bytes(total_bytes)} in memory"` |
| 301 | `f"Source / {Path(r.name).stem}"` |
| 303 | `f"Tree / {r.name}"` |
| 322-323 | `f"Source / {Path(target_row.name).stem}"` / `f"Tree / {target_row.name}"` |
| 325-326 | `f"Target: {target_label} ({format_point_count(target_row.n_points)}) · "` `f"{elapsed:.1f} s"` |

### 5.5 `ui/new_project_dialog.py`

| 行 | 置き換え後 |
|---|---|
| 79 | `f"Will create: {self.folder()}" if name else ""` |
| 92-94 | `f'"{name}" cannot be used as a folder name.\n\n'` `"It must not be empty, must not contain "` `'\\ / : * ? " < > | , '` `"and must not end with a space or a period."` |

> 92〜94 は元コードが `'\\ / : * ? " < > | を含まないこと、'` のように
> シングルクォート文字列で `"` を逃がしている。**同じクォートの使い分けを保つこと。**

---

## 6. 対応表 C — 例外メッセージ（`core/`）

`main.py` が `str(e)` をそのまま `QMessageBox` に出すので、これも UI 文言である（§2）。

### 6.1 `core/project_store.py`

| 行 | 置き換え後 |
|---|---|
| 320, 650 | `f"Refusing to overwrite an existing file: {path}"`（650 は `{xyz_path}`）|
| 345-346 | `f"This project has an unsupported format (json_version={version!r}). "` `"Create a new project from the original LAS files."` |
| 595-596 | `f"tree {tree_id}: xyz/source_id/local_id lengths do not match "` `f"({n}, {len(source_id)}, {len(local_id)})"` |

### 6.2 `core/tree_store.py`

| 行 | 置き換え後 |
|---|---|
| 158 | `f"project.json not found. It can be rebuilt from catalog {latest_rev}."` |
| 172 | `f"Revision {rev} references {len(missing)} file(s) that are missing."` |
| 190 | `f"Import cancelled: {len(duplicates)} source name(s) already exist."` |
| 413 | `f"Cannot read the catalog (rev={rev}). No catalog is left under revs/."` |
| 616 | `"There are unsaved changes. Save before importing LAS files."` |
| 659 | `"No project folder is open"` |
| 777-778 | `f"Tree {self.meta.trees[tree_id].name} has unsaved changes. "` `"Save first."` |
| 1249 | `f"Tree {tree_id} has unsaved changes but is not loaded"` |

### 6.3 `ui/scene.py`

| 行 | 置き換え後 |
|---|---|
| 871-872 | `"The projection matrix does not match vispy's chained transform "` `"(a non-linear transform may have entered the camera chain)."`（`main.py:1770` と同文）|

---

## 7. 変更しないもの

- **コメント・docstring**（全ファイル）。`core/project_store.py:96`・`:109` の日本語 docstring、
  各ファイル冒頭の「関数一覧」も含めてそのまま。
- **`ui/loaded_tree.py:138` と `ui/project_tree.py:104` の `_QSS` 内の日本語コメント**。
  CSS コメントであって表示されない。
- **`ui/scene.py` の `print()` 9 箇所**（568・575・587・594・619・620・626・657・661）。
  コンソール出力で、ユーザーの目に触れない。
- **`tests/` のコメント・docstring**、`test_project_store.py:809` の `skip` 理由文。
- **`docs/` の既存の計画書**（過去の記録なので書き換えない）。

---

## 8. 巻き添えで直すもの

### 8.1 テスト（4 箇所）

| ファイル:行 | 現在 | 置き換え後 |
|---|---|---|
| `tests/test_adjacent_row_block.py:13` | `== "ロード済み"` | `== "Loaded"` |
| `tests/test_adjacent_row_block.py:17` | `== "ロード済み"` | `== "Loaded"` |
| `tests/test_adjacent_row_block.py:21` | `== "残存0"` | `== "Empty"` |
| `tests/test_panel_metrics.py:119` | `spec.label == "点数"` | `spec.label == "Points"` |
| `tests/test_panel_metrics.py:207` | `== "対象"` | `== "Target"` |

（`test_adjacent_row_block.py` は 3 箇所なので合計 5 行）

### 8.2 `CLAUDE.md`（22 行）

引用されているラベル文字列を §3〜§6 の英語に合わせる。該当行:
91・146・196・263・306・328・333・483・487・490・514・540・576・598・612・614・616・619・623・645・651・665。

置き換えの対応（`CLAUDE.md` 内での表記）:
`距離(m)` → `C2C (m)` / `距離` → `C2C` / `操作` → `Actions` /
`"プロジェクト"` → `"Project"` / `"ロード済み"` → `"Loaded"` / `ロード済みパネル` → `Loaded panel` /
`集計中...` → `Collecting...` / `閉じる` → `Close` / `点数` → `Points` / `未分類` → `Unassigned` /
`サーチ` → `Search` / `残存0` → `Empty` / `アンロード（ボタン）` → `Unload (button)`。

`README.md` は該当なし（0 行）。

---

## 9. 作業手順

1. **`core/panel_metrics.py`** を §4.1 のとおり直す。`METRIC_*` の定数名は触らない。
2. **`ui/` の 8 ファイル**を §4.2〜§4.7・§5.2〜§5.5・§6.3 のとおり直す。
   `_SOURCE_COLUMNS` / `_TREE_COLUMNS` / `_COLUMNS` を直したら、**同じコミットで
   `.index(...)` の引数も直す**（`advance_table_dialog.py` 104-105、
   `loaded_table_dialog.py` 97-98）。ここだけは片側を忘れると import が落ちる。
3. **`main.py`** を §4.8・§5.1 のとおり直す。行数が多いので、
   「`QMessageBox` の第2引数＝タイトル」「`_show_busy` / `setLabelText` ＝進捗」
   「`self.panel.set_status` ＝ステータス行」の 3 系統に分けて順に潰すとよい。
4. **`core/tree_store.py` / `core/project_store.py`** を §6 のとおり直す。
5. **テスト 5 行**（§8.1）を直す。
6. **`CLAUDE.md` 22 行**（§8.2）を直す。
7. §10 の検証を行う。

---

## 10. 検証

### 10.1 機械的な確認（必須）

```bash
python -m pytest tests/ -q
python -c "import ui.advance_table_dialog, ui.loaded_table_dialog"   # .index() の即死確認
```

残った日本語リテラルの棚卸し（**docstring とコメントは除外して数える**）:

```bash
python - <<'PY'
import ast, re, os
CJK = re.compile(r'[\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff]')
for root, _, fs in os.walk('.'):
    if '.venv' in root or '__pycache__' in root: continue
    for f in sorted(fs):
        if not f.endswith('.py'): continue
        p = os.path.join(root, f)
        t = ast.parse(open(p, encoding='utf-8').read())
        doc = set()
        for n in ast.walk(t):
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                b = n.body
                if b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant) \
                   and isinstance(b[0].value.value, str):
                    doc.add(id(b[0].value))
        for n in ast.walk(t):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) \
               and id(n) not in doc and CJK.search(n.value):
                print(f"{p}:{n.lineno}  {n.value[:60]!r}")
PY
```

**期待される残り**: `ui/scene.py` の `print()` 9 箇所、`ui/loaded_tree.py:138` と
`ui/project_tree.py:104` の `_QSS`、`tests/test_project_store.py:809` の skip 理由。
**それ以外が 1 件でも出たら、対応表に漏れがある。**

### 10.2 実機での手動確認

1. **Advance（プロジェクト）** — 列見出しが `Points / Unassigned / Prog. / … / Memory / Actions`。
   `Actions` 列のアイコンにホバーして `Load` / `Unload` / `Load with adjacent sources and trees...`。
2. **Advance（ロード済み）** — 列見出しに `C2C (m)` と `Actions`。
   `Compute` を押して、対象行が `Target`、要約行が `Target: Source / … (…) · 1.2 s`。
3. **隣接ロードダイアログ** — タイトル `Load Adjacent Sources and Trees`、
   起点行 `Origin`、所属行 `Parent`、ロード済み行 `Loaded`、残存 0 の行 `Empty`。
   未サーチのプレースホルダ `Press Search.`。
4. **右パネル** — グループ見出しが `Project` / `Loaded`、`⇅` のツールチップが
   `Choose the value shown on each row (now: Points)`。
   右クリックメニューが `Load` / `Unload` / `Rename` / `Return to Unassigned`。
5. **個体の作成** — `Create Tree` ダイアログのラベルが `Tree name:`、
   ステータスが `Created … (N tree(s) total / revision …)`。
6. **未分類に戻す** — 確認ダイアログとステータス行の英語。
   未ロードのソース由来の点があるときの括弧書きも見る。
7. **例外系**（最低 1 つ）— 存在しないフォルダを Open して
   `Not a project` ダイアログが英語で出ること。
8. **New Project** — 名前欄に `a/b` を入れて `Invalid project name` が英語で出ること。
   バックスラッシュや `"` が化けていないこと。

---

## 11. 要確認（たたき台として残した判断）

実装前にユーザーに確認したい。決まらなければ表のまま進めてよい。

| 箇所 | たたき台 | 迷った理由 |
|---|---|---|
| `残存0`（隣接ダイアログ） | `Empty` | 原語は「未分類点の残存が 0」。`Empty` は短いが「空のソース」とも読める。代案 `0 left` / `No points left`（列幅が要る）|
| `検知距離` | `Search distance` | `find_adjacent` に渡す bbox 間の許容ギャップ。代案 `Max gap` / `Search radius` |
| `回転中心` | `Pivot` | **既存の英語が割れている**。`ui/left_panel.py:369` は `Set Center`、`:629` は `Set Pivot`。今回のステータス行は `Pivot` に寄せたが、369 行も `Set Pivot` に揃えるか要判断（表には入れていない）|
| `由来` / `主な由来` | `Sources` / `Main Source` | `Sources` はソース一覧と紛れる。代案 `From` / `Main source`（`n_source_ids` の意味は「寄与したソースの数」）|
| `集計中...` | `Collecting...` | Advance ダイアログ構築時の待ち。代案 `Building table...` |
| `件` の英訳 | `item(s)` / `source(s)` / `tree(s)` | 単複の `(s)` を使うか、`1 source` / `2 sources` と分岐するか。**表は全部 `(s)` で統一している** |

---

## 12. 実装プロンプト

> 以下をそのまま別セッション（Sonnet / Effort 高 / ローカル）に貼る。

```
リポジトリ C:\Users\kariyazono\Desktop\mist（ブランチ dev_20260904）で、
docs/ui_english_labels_plan.md に従って UI の日本語ラベルを英語化してください。

■ 進め方
1. まず docs/ui_english_labels_plan.md を全文読む。§4・§5・§6 が対応表、
   §7 が変更しないもの、§8 が巻き添え、§10 が検証。
2. 対応表の行番号は作成時点のもの。編集すると後続の行がずれるので、
   行番号ではなく「そのファイル内の、表に書かれた日本語リテラルそのもの」で
   当てて置換すること。同じ日本語が複数箇所にあるときは、表が列挙している
   全箇所を同じ英語にする（§4.8 の「エラー」「警告」など）。
3. ファイル単位で進め、1 ファイル直すごとに python -c "import <module>" が
   通ることを確認する。

■ 絶対に守ること
- コメント・docstring・QSS 内のコメントは 1 文字も変えない（§7）。
- ui/scene.py の print() 9 箇所は日本語のまま残す（§7）。
- f-string のプレースホルダの式（{name} や {n:,} や {self.store.meta.rev} など）は
  一切変えない。変えるのは日本語の地の文だけ。
- ui/advance_table_dialog.py の _SOURCE_COLUMNS / _TREE_COLUMNS を直したら、
  同じファイルの _SOURCE_COLUMNS.index("操作") / _TREE_COLUMNS.index("操作") も
  "Actions" に直す。ui/loaded_table_dialog.py の _COLUMNS.index("距離(m)") と
  .index("操作") も同様。片方を忘れると import 時に ValueError で落ちる。
- ui/new_project_dialog.py の 90〜94 行は、元コードがシングルクォート文字列で
  " をエスケープせずに書いている。§5.5 のとおりクォートの使い分けを保つこと。
- 定数名・変数名・関数名・METRIC_* のキー文字列は変更しない。変えるのは
  画面に出る文字列と例外メッセージの中身だけ。

■ 巻き添えで直すもの（§8）
- tests/test_adjacent_row_block.py の 3 箇所、tests/test_panel_metrics.py の 2 箇所。
- CLAUDE.md が引用している日本語ラベル 22 行（§8.2 に行番号と対応あり）。
  CLAUDE.md の日本語の説明文そのものは英語化しない。引用されているラベル文字列だけ。

■ 検証（§10）
- python -m pytest tests/ -q が全部通ること。
- §10.1 の棚卸しスクリプトを実行し、残った日本語リテラルが
  「ui/scene.py の print() 9 箇所」「ui/loaded_tree.py:138 と ui/project_tree.py:104 の _QSS」
  「tests/test_project_store.py:809 の skip 理由」だけであることを確認する。
  それ以外が出たら、対応表の漏れとして報告する（勝手に英語を決めない）。
- 終わったら、§10.2 の手動確認 8 項目をユーザーが実機で行えるよう、
  何を直したかの要約（ファイルごとの変更行数）を出す。

■ コミット
コミットとブランチ操作は行わない。変更を作業ツリーに残すところまで。
```

---

## 13. 持ち越し

- **`ui/strings.py` への集約**: 今回は却下（§1）。将来多言語化する場合は、
  本書の §4・§5 がそのままキー表になる。
- **`Set Center` / `Set Pivot` の不統一**（`ui/left_panel.py` 369 / 629）:
  既存の英語ラベル同士の問題なので今回の範囲外。§11 に記録。
- **日付・数値の書式**: `f"{n:,}"`（カンマ区切り）と `{v:.3f} m` はロケール非依存の
  ままにしてある。英語 UI としてはこのままでよい。
