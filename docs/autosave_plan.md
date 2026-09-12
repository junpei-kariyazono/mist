# 自動保存への移行（Save ボタンの撤去）

`docs/data_structure_v3.md`（json_version: 3）の永続層を前提に、**手動保存をやめて
変更のたびに自動で世代を作る**ための計画とプロンプト。
`docs/implementation_plan_v3.md`（フェーズ 1〜3）の続きにあたる単独フェーズ。

## 前提

- 永続層の仕様は `docs/data_structure_v3.md` が唯一の正。**本改修でデータ構造は変わらない。**
  保存の手順（§5.2）・書き込みの規律（§5.3）・ゴミ回収（§5.4）はそのまま
- 変わるのは「**いつ** `TreeStore.save()` を呼ぶか」だけ
- `dev_20260904` の作業ツリーで直接編集する。ブランチ・コミット・PR は人間が行う

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 保存の契機 | **永続化を伴う編集の直後に同期で保存**（デバウンスなし） |
| Save ボタン | **完全に撤去**（`sig_save_project` / `_on_save_project` ごと） |
| 保存中の UI | **現状のモーダル「保存中...」を流用**する |
| 取り消し手段 | **追加しない。** `prev_rev` が常に「直前の 1 操作前」になる。復旧は `project.json` の手動編集のまま（§11 のまま） |
| 保存の粒度 | 変更のあったオブジェクトのみ（§5.2 のまま。変更なしなら 1 バイトも書かない） |

---

## 2. この改修の要点

### 2.1 `core/` は一切変更しない

自動保存は「いつ保存するか」という**ポリシー**であり、永続層の仕様ではない。
したがって `core/tree_store.py` と `core/project_store.py` には手を入れない。

- `TreeStore.save() -> bool` / `has_unsaved_changes()` / `rename_tree() -> bool` の
  シグネチャと挙動は据え置く
- **既存のテスト 104 件を 1 件も変更しない。** テストは `TreeStore` を直接叩いており、
  そこは何も変わらないため
- `TreeStore` を単体で使う側（テスト・将来のバッチ処理）から見て、
  「編集しても保存するまでディスクは変わらない」という性質は維持される

### 2.2 自動保存が要るのは `_on_create_tree` の 1 箇所だけ

永続化される変更は次の 3 つしかない。

| 操作 | 現状 | 自動保存で必要な対応 |
|---|---|---|
| `create_tree`（個体作成・点の奪取） | `pending` / `dirty_trees` に積むだけ。ディスクは変わらない | **保存呼び出しを追加する（本改修の実体）** |
| `rename_tree`（個体名の変更） | 未保存の変更が無ければ**その場で目録だけの世代を作る**（§5.6） | **不要。** 自動保存下では `has_unsaved_changes()` が常に偽なので、常に即コミットされる |
| `import_las_files`（LAS インポート） | 自前で 1 つの世代をコミットする（§10.1） | **不要** |

色（`set_source_color` / `set_tree_color`）・表示・ロック・Hide・高さクリップは
**保存対象外**（README「色と view_state は保存しない」）。ここには何も足さない。

### 2.3 保存に失敗したときの挙動

`TreeStore.save()` は成功時にのみ `pending` / `dirty_trees` をクリアする。
例外が出た場合は変更がメモリに残るので、

- その場でエラーダイアログを出す
- **次の編集操作の自動保存で、たまった変更ごと再試行される**

「保存に失敗したことに気づかないまま作業を続ける」状態にはならない（次の操作でまた出る）。
リトライ機構もキューも実装しない。

---

## 3. 影響範囲

### 3.1 `ui/left_panel.py`

- `btn_save`（"Save Project"）の生成〜`addWidget` を削除。
  ボタンの並びは Open Project → Import LAS → Export LAS になる
- シグナル `sig_save_project` の宣言を削除
- 先頭の関数一覧コメントから `sig_save_project` の行を削除

### 3.2 `main.py`

**削除するもの**

- `p.sig_save_project.connect(self._on_save_project)`
- `MistApp._on_save_project` 本体
- `_on_export_points` の冒頭にある「未保存の変更があります（エクスポートはディスクの
  内容を出力する）」確認ダイアログ。**自動保存下ではディスクが常に最新なので意味を失う**
- `_on_source_load_requested` の「このソースには未保存の変更があります」確認ダイアログ
  （`source_id in self.store.pending` の分岐ごと）
- 先頭の関数一覧コメントの `MistApp._on_save_project` の行

**追加するもの**

- `_on_create_tree` の末尾で `TreeStore.save()` を呼ぶ。
  **既に出ているモーダル（`_show_busy("個体を作成中...")`）のラベルを差し替えて使う**
  こと。ダイアログを閉じてから別のダイアログを出すと、個体を作るたびに
  2 回点滅して見える

  ```python
  dlg = self._show_busy("個体を作成中...")
  self.store.create_tree(name, self._selected_as_indices())
  ...（既存のメモリ側・表示側の更新）...

  dlg.setLabelText("保存中...")
  QApplication.processEvents()
  try:
      self.store.save()
  except Exception as e:
      dlg.close()
      QMessageBox.critical(self, "エラー", f"自動保存に失敗しました:\n{e}")
      return
  dlg.close()
  self.panel.set_status(
      f"{name} を作成しました（計{len(self.store.meta.trees)}個体 / 世代 {self.store.meta.rev}）"
  )
  ```

  ステータス文言は既存のものに世代を足す程度でよい。`_refresh_*` / `_redraw` /
  `_update_window_title` の呼び出し順は変えないこと

**残すもの（消さない）**

- `_on_tree_load_requested` の `except ValueError`（dirty な個体のアンロード拒否）。
  自動保存下では到達しなくなるが、**個体プールはメモリが唯一の真値**という事実は
  変わらないので、防御としてそのまま残す
- `_on_import_las` のエラーハンドリング一式

### 3.3 `core/`（変更なし。ただし到達しなくなるガードがある）

次の 2 つは自動保存下では成立しなくなるが、**削除しない**。
不変条件を守るための防御であり、`TreeStore` 単体利用時には依然として意味がある。

- `TreeStore.import_las_files` の「未保存の変更があります。LAS のインポートの前に
  保存してください。」（不変条件 12 を守るためのガード）
- `TreeStore.unload_tree` の dirty 拒否（§11.5）

### 3.4 ドキュメント

- `CLAUDE.md`
  - UI の説明（左パネルのボタン列）から "Save Project" を落とす
  - 「"Save Project" → `MistApp._on_save_project` → `TreeStore.save()`」の節を
    「個体作成の直後に `MistApp` が `TreeStore.save()` を呼ぶ」に書き換える
  - アンロード／エクスポートの確認ダイアログに関する記述を、削除した実態に合わせる
  - リネームが「未保存の変更が無いときだけ即コミットされる」の記述は、
    **自動保存下では常に即コミットになる**旨を 1 行足す
- `README.md`
  - 保存の説明を「変更のたびに自動保存」に更新する。
    データ構造・世代の説明（§154 付近の「既存ファイルは一切書き換えない」等）は**そのまま**
- `docs/data_structure_v3.md`
  - §5 の手順・規律・コストは変更なし。§5.2 の冒頭に
    「保存は UI から明示的に呼ばれるのではなく、個体作成の直後に自動で呼ばれる」旨を
    1 行だけ足す。**それ以外は触らない**
  - §11（スコープ外）の「多重起動の排他制御」に一言足す。自動保存では
    2 インスタンスが交互に世代を作るため、後勝ちで作業が失われる頻度が上がる。
    **対策は引き続き実装しない**

---

## 4. 実装手順

1. `ui/left_panel.py` から Save ボタンとシグナルを削除する
2. `main.py` の接続・`_on_save_project`・2 つの確認ダイアログを削除する
3. `_on_create_tree` に保存を組み込む
4. `python -m pytest` … **104 件が変更なしで通ること**
5. ヘッドレスで `MistApp` が構築できること（既存の確認手順に同じ）
6. `CLAUDE.md` / `README.md` / `docs/data_structure_v3.md` を更新する
7. 手動確認（§5）

## 5. 手動確認

GUI が要るのでローカルで行う。

- **個体を作る → アプリを強制終了 → 起動。** 作った個体が残っていること
- **個体を 3 つ続けて作る。** `data/Sources/<sid>/` と `data/Trees/<tid>/` に版が
  3 つ以上溜まっていないこと（ゴミ回収が毎回効いているか）
- **個体作成のたびに出るモーダルが 1 回だけで、点滅しないこと**
- **500 万点級のソースで個体を作ったときの体感。** 1 回の自動保存で
  assignment.npy 全量（20 MB）＋個体の 3 ファイルを書く（§5.5）。
  待たされる感覚があるなら、そのときに初めてデバウンスを検討する（今回は入れない）
- **未ロードのソースに属する個体を編集 → 再起動 → そのソースをロード。**
  移した点が未分類プールに現れないこと
- **個体名を変更 → 再起動。** 名前が残っていること（リネームが常に即コミットされるか）
- **エクスポートに未保存確認が出ないこと。** 出力内容が直前の編集を反映していること
- **ソースのアンロードに確認が出ないこと**

## 6. やらないこと

- デバウンス／アイドル保存、バックグラウンドスレッドでの保存
- Undo・ロールバック UI・「1 つ前の世代に戻す」メニュー
- 多重起動の排他制御
- `core/tree_store.py` と `core/project_store.py` の変更
- 既存テストの変更

---

## 7. プロンプト（そのまま貼れる）

**モデル: Sonnet / Effort: 高 / ローカル実行（GUI 確認が要る）**

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール）で、手動保存をやめて
自動保存に切り替える。計画は `docs/autosave_plan.md` にある。まず全文を読むこと。

【最重要】
- `docs/autosave_plan.md` が今回の作業の唯一の正。
- 永続層の仕様は `docs/data_structure_v3.md`（json_version: 3）。
  **本改修でデータ構造も保存手順も変わらない。** 変わるのは
  「いつ `TreeStore.save()` を呼ぶか」だけである。
- **`core/tree_store.py` と `core/project_store.py` には一切手を入れないこと。**
  自動保存はポリシーであり、UI 層（`main.py`）に置く。
- **既存のテスト 104 件を 1 件も変更しないこと。** 変更せずに全件通るのが正解であり、
  テストを直さないと通らない状況になったら、それは設計を踏み外している合図である。
  その場合は実装を止めて報告すること。
- `docs/data_structure.md`（v2）は、メモリモデル（§6）・UI 構成（§11）・
  実装の簡略化（§12）についてのみ現在も正。永続層の節（§2〜§5、§7、§9）は
  v3 に置き換わっているため、あるべき仕様の根拠として使ってはならない。
- `dev_20260904` ブランチの作業ツリーで直接編集すること。
  **ブランチを切らない。コミットしない。PR も作らない。**
  変更は作業ツリーに残したまま報告で終えること（レビューは人間が行う）。
- master ブランチには絶対に触らない。
- 計画の範囲外には手を出さない。気づいた点は実装せず、最後に箇条書きで報告すること。

# 作業

`docs/autosave_plan.md` の §3（影響範囲）と §4（実装手順）に従う。要点だけ再掲する。

1. `ui/left_panel.py` … "Save Project" ボタン（`btn_save`）と `sig_save_project`、
   先頭の関数一覧コメントの該当行を削除する。
2. `main.py` … 次を削除する。
   - `p.sig_save_project.connect(self._on_save_project)`
   - `MistApp._on_save_project` 本体と、関数一覧コメントの該当行
   - `_on_export_points` 冒頭の「未保存の変更があります」確認ダイアログ
   - `_on_source_load_requested` の「このソースには未保存の変更があります」確認分岐
3. `main.py` の `_on_create_tree` に自動保存を組み込む。
   **既に出ている `_show_busy("個体を作成中...")` のダイアログのラベルを
   `setLabelText("保存中...")` に差し替えて再利用すること。**
   一度閉じて別のモーダルを出すと、個体を作るたびに 2 回点滅して見える。
   保存に失敗したら `QMessageBox.critical` でエラーを出して戻る。
   `pending` / `dirty_trees` はメモリに残り次の操作で再試行されるので、
   リトライ機構は書かないこと。実装例は計画の §3.2 にある。
4. **消してはならないもの**（自動保存下では到達しなくなるが、防御として残す）:
   - `TreeStore.import_las_files` の未保存ガード
   - `TreeStore.unload_tree` の dirty 拒否
   - `main.py` `_on_tree_load_requested` の `except ValueError`
5. ドキュメントを実態に合わせる（計画 §3.4）。
   - `CLAUDE.md` … 左パネルのボタン列、"Save Project" の節、アンロード／
     エクスポートの確認ダイアログ、リネームの節
   - `README.md` … 保存の説明を「変更のたびに自動保存」に。
     データ構造・世代の説明は変更しない
   - `docs/data_structure_v3.md` … §5.2 の冒頭に自動で呼ばれる旨を 1 行、
     §11 の多重起動の行に「自動保存では後勝ちの頻度が上がるが対策はしない」旨を
     1 行足すだけ。**それ以外は触らない**

# 確認

- `python -m pytest` で 104 件が**変更なしで**通ること
- ヘッドレスで `MistApp` が構築できること
- `grep -rn "sig_save_project\|_on_save_project\|btn_save" --include=*.py .` が 0 件
- `grep -rn "has_unsaved_changes" --include=*.py main.py ui` が 0 件
  （`core/` とテストには残っていてよい）

# 報告

最後に次を報告すること。
- 変更したファイルと、それぞれの変更内容の要約
- テストの結果
- 削除した確認ダイアログの一覧
- 気づいたが実装しなかった点
````
