# v3 実装計画とプロンプト

`docs/data_structure_v3.md`（設計書）を実装するための、フェーズ分割と
各フェーズで使うプロンプト。v2 の `docs/implementation_plan.md` の続きにあたる。

## 前提

- 設計書 `docs/data_structure_v3.md` が**唯一の正**
- `docs/data_structure.md`（v2）は、メモリモデル（§6）・UI 構成（§11）・
  実装の簡略化（§12）についてのみ現在も正。永続層の節（§2〜§5、§7、§9）は
  v3 に置き換わっている
- `CLAUDE.md` は v3 改修**前**のコードの実態を記述している。
  現状のコードを理解する目的では正確だが、永続層はこれから変わる
- 旧形式（json_version 1 / 2）との後方互換は不要。変換スクリプトも作らない
- v2 のテストスイート（106 件）は現在すべて通っている。壊さないこと

## 作業を始める前に（ローカルで 1 回だけ）

1. `docs/data_structure_v3.md` と `docs/implementation_plan_v3.md` をコミット
2. `CLAUDE.md` の先頭に次の注記を追加してコミット

   ```
   > **注意**: このファイルは「永続層の世代つき参照方式への置き換え」
   > （`docs/data_structure_v3.md`, json_version: 3）の作業前の状態を記述している。
   > 「Project persistence」「Multi-file commit (manifest)」「Validation and repair」
   > の 3 節は、これから置き換えられる。
   > **あるべき仕様は必ず `docs/data_structure_v3.md` を見ること。**
   > 本ファイルは「現状のコードがどうなっているか」を知る目的にのみ使う。
   ```

3. `docs/data_structure.md`（v2）の先頭にも次を追加してコミット

   ```
   > **注意**: 本書の永続層に関する節（§2〜§5、§7、§9）は
   > `docs/data_structure_v3.md`（json_version: 3）に置き換えられた。
   > 現在も有効なのはメモリモデル（§6）、UI 構成（§11）、
   > 実装の簡略化（§12）、および §8 の決定事項の根拠である。
   ```

4. push

なお `git status` を Linux 側（Cowork のデバイスシェル等）から見ると全ファイルが
変更扱いに見えることがあるが、これは `core.autocrlf` の解釈違いによるもので
実体の変更ではない。**この repo の git 操作は Windows 側で行うこと。**

## ブランチ運用

**`dev_20260904` の作業ツリーで直接編集する。**
ブランチ作成・コミット・PR は、いずれも Claude には行わせない。
**master は全フェーズ完了まで触らない。**

```
master                    ← 全フェーズ完了まで触らない
  └ dev_20260904          ← ここで直接編集する（コミットは人間が行う）
```

各フェーズが終わったら `git diff` と動作確認で内容を確認し、
**コミットするかどうかは自分で判断する。** 次のフェーズに進む前にコミットして
おくと、そのフェーズの差分だけを後から切り分けられる。
`dev_20260904` → `master` のマージは全フェーズ完了後に 1 回だけ行う。

## フェーズとモデル

| # | 内容 | 主な対象 | 規模 | モデル | Effort | 実行場所 |
|---|---|---|---|---|---|---|
| 1 | 新永続層（`project_store_v3.py`）とテスト | 新規モジュール＋`tests/` | 中 | Sonnet | 高 | **クラウド可** |
| 2 | TreeStore / main.py の接続、旧モジュールと Verify・Repair の削除 | `tree_store.py`、`main.py`、`ui/left_panel.py` | **大** | **Opus** | **高** | ローカル |
| 3 | ドキュメント更新と通し確認 | `CLAUDE.md`、`README.md` | 小 | Sonnet | 高 | ローカル |

**フェーズ 1 をクラウドで実行できる理由**: 追加のみで GUI に触れず、
検証手段が pytest だけで完結するため。PyQt5 + Vispy はディスプレイを必要とするので、
フェーズ 2 以降の動作確認はローカルで行う。

**フェーズ 2 を Opus にする理由**: `TreeStore.save` と `TreeStore.open` は
間違えるとデータを失う経路であり、`ProjectMeta` → `Catalog` の置き換えは
`main.py` と `ui/right_panel.py` まで波及する。加えて Verify / Repair 経路の
削除漏れは実行時エラーになる。ここは惜しまない。

---

## 共通の前置き（毎回冒頭に置く）

```
このリポジトリの MIST（TLS 点群の個体識別修正ツール）に対して、
永続層を「世代つきの参照方式」へ置き換える改修を行っている。

【最重要】
- 設計書 `docs/data_structure_v3.md` が唯一の正。まず全文を読むこと。
- `docs/data_structure.md`（v2 の設計書）は、メモリモデル（§6）、UI 構成（§11）、
  実装の簡略化（§12）についてのみ現在も正。永続層に関する節（§2〜§5、§7、§9）は
  v3 に置き換わっているため、あるべき仕様の根拠として使ってはならない。
- `CLAUDE.md` は本改修「前」のコードの実態を記述している。現状のコードを理解する
  目的では正確だが、永続層はこれから変わる。あるべき仕様の根拠は必ず
  `docs/data_structure_v3.md` とすること。
- 設計書が「現状のコードのどこに何がある」と書いている箇所は、実際とズレている
  ことがある。設計書の「あるべき仕様」は正だが、現状コードの位置は必ず grep で
  確認すること。
- 旧形式（json_version 1 / 2）との後方互換は不要。互換コードも変換スクリプトも
  書かないこと。
- `dev_20260904` ブランチの作業ツリーで直接編集すること。
  **ブランチを切らない。コミットしない。PR も作らない。**
  変更は作業ツリーに残したまま報告で終えること（レビューは人間が行う）。
- master ブランチには絶対に触らない。
- 今回のフェーズの範囲外には手を出さない。
  気づいた点は実装せず、最後に箇条書きで報告すること。
```

---

## フェーズ 1 のプロンプト（完全版・そのまま貼れる）

**モデル: Sonnet / Effort: 高 / クラウドセッション可**

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール）に対して、
永続層を「世代つきの参照方式」へ置き換える改修を行っている。

【最重要】
- 設計書 `docs/data_structure_v3.md` が唯一の正。まず全文を読むこと。
- `docs/data_structure.md`（v2 の設計書）は、メモリモデル（§6）、UI 構成（§11）、
  実装の簡略化（§12）についてのみ現在も正。永続層に関する節（§2〜§5、§7、§9）は
  v3 に置き換わっているため、あるべき仕様の根拠として使ってはならない。
- `CLAUDE.md` は本改修「前」のコードの実態を記述している。現状のコードを理解する
  目的では正確だが、永続層はこれから変わる。あるべき仕様の根拠は必ず
  `docs/data_structure_v3.md` とすること。
- 旧形式（json_version 1 / 2）との後方互換は不要。互換コードも変換スクリプトも
  書かないこと。
- `dev_20260904` ブランチの作業ツリーで直接編集すること。
  **ブランチを切らない。コミットしない。PR も作らない。**
  変更は作業ツリーに残したまま報告で終えること（レビューは人間が行う）。
- master ブランチには絶対に触らない。
- 今回のフェーズの範囲外には手を出さない。
  気づいた点は実装せず、最後に箇条書きで報告すること。

# フェーズ 1: 新しい永続層

設計書 `docs/data_structure_v3.md` の §2（ディレクトリ構造）、§3（rev ID）、
§4（project.json と目録）、§5（保存）、§6（起動）、§10.1（インポート）に従って、
v3 形式の読み書きを実装する。

## このフェーズは「追加のみ」

**既存の `core/project_store.py` には一切触れないこと。**
新しいモジュール `core/project_store_v3.py` として並行させる。
`core/tree_store.py` と `main.py` も変更しない。切り替えと旧モジュールの削除は
フェーズ 2 で行う（設計書 §12）。

このフェーズの終了時点で `python main.py` は従来どおり動き、
既存の 106 件のテストもすべて通る状態を保つこと。

## 実装するもの

1. **データクラス**
   - `ProjectPointer` … `json_version` / `rev` / `prev_rev`（§4.1）
   - `Catalog` … `rev` / `parent` / `created_at` / `next_source_id` /
     `next_tree_id` / `sources` / `trees`（§4.2）
   - `SourceEntry` … `name` / `ref` / `n_points` / `n_assigned` / `bbox`
   - `TreeEntry` … `name` / `ref` / `n_points` / `sources` / `bbox`
   - JSON のオブジェクトキーは文字列。読み込み時に `int()` へ変換する

2. **rev ID の採番**（§3.1）
   - `new_rev_id(parent_rev: str | None) -> str`
   - 形式は `<連番 6 桁ゼロ埋め>-<ランダム 16 進 4 桁>`
   - 連番は親の連番 + 1。親が `None` なら `000001`
   - **名前を再利用してはならない**（§3.2 に理由）

3. **パス解決**（§4.3）
   - `raw_xyz_path(folder, sid)`
   - `assignment_path(folder, cat, sid)`
   - `tree_dir(folder, cat, tid)`
   - **目録を経由しないファイルアクセスをモジュール外に露出させないこと**

4. **読み込み**
   - `load_pointer(folder) -> ProjectPointer` … `json_version` が 3 以外、
     またはキーが無い場合は `UnsupportedProjectVersionError`（§8）
   - `load_catalog(folder, rev) -> Catalog`
   - `load_source_assignment(folder, cat, sid, mmap=False)`
   - `load_source_xyz(folder, sid, mmap=False)`
   - `load_tree_arrays(folder, cat, tid, mmap=False)`

5. **書き込み**（§5.2、§5.3）
   - `write_tree_arrays(folder, tid, rev, xyz, source_id, local_id)`
   - `write_source_assignment(folder, sid, rev, assignment)`
   - `commit_catalog(folder, cat, prev_rev) -> None` …
     目録を `revs/<rev>.json` へ書き、`project.json` を置換する（★コミット点）
   - **書き込みの規律を厳守すること（§5.3）**
     - `data/` と `raw/` の npy は**最終パスへ直接書いて `fsync`** する
       （新しい名前なので誰にも参照されていない。一時ファイルは経由しない）
     - `revs/<rev>.json` と `project.json` は
       「一時ファイル → `fsync` → `os.replace`」で書く
     - **既存のファイルを上書きしてはならない。**
       `mmap_mode="r+"` での書き込みも禁止（`mmap_mode="r"` の読み出しは可）
     - `fsync` の順序は データ → 目録 → ポインタ

6. **LAS インポート**（§10.1）
   - `import_las_to_npy(path, folder, sid, rev, on_progress) -> dict`
   - `np.lib.format.open_memmap` で `raw/Sources/<sid>/xyz.npy` を確保し、
     laspy の `chunk_iterator` から直接書き込む（全点を RAM に載せない）
   - ゼロで埋めた `data/Sources/<sid>/<rev>/assignment.npy` も書く
   - 戻り値に `n_points` と `bbox` を含める

7. **検証**（§6.2）
   - `check_refs(folder, cat) -> list[str]` …
     目録が参照するファイルの**存在確認のみ**。欠けているパスの一覧を返す
   - 配列の中身は読まない。不変条件 4〜10 の照合は**実装しない**（§7.2）

8. **ゴミ回収**（§5.4）
   - `collect_garbage(folder, cat, prev_cat) -> None`
   - 2 つの目録から参照されない `revs/*.json` と `data/` 配下の版を削除する
   - **`raw/` の孤児は削除しない。** 返り値または戻り値の一部として報告する
   - **削除の失敗は無視する**（例外を外に出さない）

## 実装しないもの

- `CommitContext` / マニフェスト / ロールフォワード・ロールバック（設計書 §9.1）
- `validate_light` / `validate_deep` / `recompute_summary` / `repair_*`（§9.2）
- 旧形式の読み込み・変換

## テスト

`tests/test_project_store_v3.py` を新設する。既存の `tests/conftest.py` は
v2 のプロジェクトを組み立てているので、**触らずに** v3 用のフィクスチャを
新しいファイル内に用意すること（既存 106 件を壊さない）。

最低限、以下を確認すること。

- ラウンドトリップ … 小さな合成データで「書く → 目録をコミット → 読む → 一致する」
- **dirty でないオブジェクトが書かれないこと** …
  2 回目の保存で、変更していないソース・個体のファイルが
  新しく作られていないこと（`data/` 配下のファイル一覧で確認）
- **コミット点の原子性** … 目録を書いたあと `project.json` の置換の直前で
  例外を発生させると、`project.json` も現在の目録も変わらないこと
- **ゴミ回収** … 3 世代作ったあと、1 世代目の版だけが消え、
  現在と 1 つ前の版が残ること
- **ゴミ回収が `raw/` の孤児を消さないこと**
- **rev ID が再利用されないこと** … 同じ親から 2 回採番して異なる ID になること
- `json_version` が無い / 2 / 未知の値のとき `UnsupportedProjectVersionError`
- `check_refs` が、削除したファイルを検出すること
- `import_las_to_npy` が `raw/` と `data/` の両方に正しく書くこと
  （laspy で小さな LAS を合成して使う）
- 目録のオブジェクトキーが文字列で保存され、読み込み時に int になること

dtype は設計書 §2.4 の表に厳密に従うこと。

## 検証

GUI はクラウド環境では起動できないため、以下で確認すること。

- `pip install -r requirements-dev.txt`
- `python -m pytest tests/ -q` … **新規テストと既存 106 件の両方が通ること**
- 既存の `core/project_store.py` に差分が無いことを `git diff` で確認する
- 構築確認:
  `QT_QPA_PLATFORM=offscreen python -c "from PyQt5.QtWidgets import QApplication; import main; app=QApplication([]); w=main.MistApp(); print('ok')"`

## 完了後

`dev_20260904` の作業ツリーに変更を残したまま終えること。
**コミット・ブランチ作成・PR のいずれも行わない。**
以下を報告すること。

- 変更したファイルと変更の要点
- 設計書のどの節を実装したか
- 設計書と食い違った点、設計書に書かれていなかった判断があれば、何をどう決めたか
- テストの実行結果
- 範囲外で気づいた問題（実装はしない）
````

---

## フェーズ 2 のプロンプト（完全版・ローカル code モード用）

**モデル: Opus / Effort: 高**

GUI が動くローカル環境で実行する。実装前に計画を出させ、承認してから進める。

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール）に対して、
永続層を「世代つきの参照方式」へ置き換える改修を行っている。
フェーズ 1（新永続層 `core/project_store_v3.py` の追加）は完了済み。

【最重要】
- 設計書 `docs/data_structure_v3.md` が唯一の正。まず全文を読むこと。
- `docs/data_structure.md`（v2 の設計書）は、メモリモデル（§6）、UI 構成（§11）、
  実装の簡略化（§12）についてのみ現在も正。永続層に関する節（§2〜§5、§7、§9）は
  v3 に置き換わっているため、あるべき仕様の根拠として使ってはならない。
- `CLAUDE.md` は本改修「前」のコードの実態を記述している。現状のコードを理解する
  目的では正確だが、永続層はこれから変わる。あるべき仕様の根拠は必ず
  `docs/data_structure_v3.md` とすること。
- 設計書が「現状のコードのどこに何がある」と書いている箇所は、実際とズレている
  ことがある。設計書の「あるべき仕様」は正だが、現状コードの位置は必ず grep で
  確認すること。
- 旧形式（json_version 1 / 2）との後方互換は不要。互換コードも変換スクリプトも
  書かないこと。
- `dev_20260904` ブランチの作業ツリーで直接編集すること。
  **ブランチを切らない。コミットしない。PR も作らない。**
  変更は作業ツリーに残したまま報告で終えること（レビューは人間が行う）。
- master ブランチには絶対に触らない。
- 今回のフェーズの範囲外には手を出さない。
  気づいた点は実装せず、最後に箇条書きで報告すること。

# フェーズ 2: TreeStore と UI の接続、旧永続層の削除

設計書 §5（保存）、§6（起動）、§9（v2 から削除されるもの）、§10（各操作の扱い）に従う。

## まず計画を出すこと。実装はまだしない

影響範囲が広いため、以下を提示して承認を待つこと。

1. `ProjectMeta` → `Catalog` の置き換えで影響を受ける箇所の一覧
   （`tree_store.py` / `main.py` / `ui/right_panel.py` / `ui/export_dialog.py` を
   grep で洗い出す。`meta.sources` / `meta.trees` / `source_names` / `tree_names` /
   `unclassified_percent` / `project_bbox` / `loaded_bbox` の参照元）
2. `TreeStore` の公開 API のうち、シグネチャが変わるものと変わらないものの一覧
3. 削除する関数・シグナル・ボタンの一覧（設計書 §9.1 / §9.2）
4. 実装の順序と、その途中でアプリが動かなくなる区間

## 変更方針

### メモリモデルは変えない

**`docs/data_structure.md` §6 のメモリモデル（2 プール構成、ロード / アンロード、
編集操作、pending）は一切変更しない。** 変わるのはディスクとの入出力だけである。

特に次を維持すること。

- `pending: dict[int, list[tuple[np.ndarray, int]]]` の形と、
  `create_tree` がそこへ記録するロジック
- `load_source` が「ディスクの assignment を読む → `pending` を適用する →
  `== 0` を取る」の順で処理すること。これを省くと、既に個体へ移した点が
  未分類プールに再出現し、不変条件 11 を破る
- `dirty_trees` の扱い（Create Tree で点を奪われた側も dirty になる）
- `clip_mask` / `clip_history` / `visible_indices` / `selectable_indices` の実装

### `core/project_store_v3.py`（フェーズ 1 からの持ち越し 2 件）

リネームより前に、この 2 件を先に直すこと。どちらもフェーズ 1 の実装漏れではなく、
フェーズ 1 のスコープに含めていなかったものである。

1. **`import_las_to_npy` を、中断したインポートのやり直しに対応させる**（設計書 §10.1）。
   現状は `raw/Sources/<sid>/xyz.npy` が残っていると `FileExistsError` で失敗し、
   目録が変わっていない以上 `next_source_id` も同じ `sid` を返すため、
   **ユーザーが手で消すまでインポートをやり直せない**。
   これから書く `sid` が現在の目録に存在しない場合に限り、
   `raw/Sources/<sid>/` が残っていれば削除してから書くこと。
   目録に載っている `sid` の `raw/` は絶対に削除しないこと。

2. **`find_latest_rev(folder) -> str | None` を追加する**（設計書 §6.3）。
   `revs/*.json` を走査し、連番（rev ID の `-` より前）が最大のものを返す。
   `project.json` を失った際の再構成に使う。

### `core/tree_store.py`

- `TreeStore.meta` の型を `Catalog` に置き換える。
  `source_names` / `tree_names` / `unclassified_percent` / `project_bbox` /
  `loaded_bbox` / `add_source` / `rename_tree` の**外から見た振る舞いは変えない**
- `TreeStore.open` … `recover_commit` の呼び出しを削除し、
  ポインタ読み込み → 目録読み込み → `check_refs` の流れにする（§6.1）
- `TreeStore.save` … 設計書 §5.2 の手順に置き換える。
  `pending` の適用ロジック（scatter write と `n_assigned` の再計算）は変えない
- `rename_tree` … 設計書 §5.6 の規則にする。未保存の変更が無ければ
  その場で新しい世代を作り、あれば次の保存に相乗りさせる

### `main.py`

- `_verify_project_on_open` を `check_refs` による存在確認へ縮小する
- **検証に失敗したときの「1 つ前の世代で開く / 中止」ダイアログを新設する**（§6.1 手順 4）。
  「1 つ前の世代で開く」を選んだら `prev_rev` の目録で開き直す。
  `prev_rev` が `null` の場合、またはそれも失敗した場合は中止する
- **`project.json` が読めない場合の再生成を実装する**（§6.3）。
  `find_latest_rev` で連番が最大の目録を現在の世代とみなし、その `parent` を
  1 つ前として扱う。**自動では書き込まず、再生成の可否をユーザーに確認すること**
- `_on_repair_requested` と `_format_validation_issues` を削除する
- `_on_import_las` … `CommitContext` を使わない形にする。
  複数ファイルの一括インポートは**まとめて 1 つの世代**にすること（§10.1）
- `_on_export_points` … パス解決を目録経由にする。
  ロード状態から独立した純粋なファイル操作である性質は変えない（§10.2）
- 旧形式を開いたときのエラーダイアログは残す。メッセージが
  「json_version が 3 以外」に対応していることを確認する（§8）

### `ui/left_panel.py`

- 「Verify / Repair」ボタンと `sig_repair_requested` を削除する

### 旧モジュールの削除とリネーム

- `core/project_store.py`（旧）を削除する
- `core/project_store_v3.py` を `core/project_store.py` にリネームする
- `tree_store.py` の `import` は `as ps` のまま維持する

### テスト

- `tests/test_commit.py` / `test_repair.py` / `test_validate.py` を削除する
- `tests/test_atomic_write.py` を v3 の書き込み規律（§5.3）に合わせて書き直す
- `tests/conftest.py` を v3 のプロジェクトを組み立てる形に書き直す
- `tests/test_tree_store.py` を v3 に追従させる。
  **2 プールの振る舞いを検証しているテストの中身は変えないこと。**
  変わるのは永続化に関わる部分だけであるべき
- `tests/test_project_store_v3.py` を `tests/test_project_store.py` にリネームする
- 追加すること:
  - `TreeStore.save` が 1 世代を作り、dirty でないオブジェクトのファイルを
    書かないこと
  - 未ロードのソースに属する個体を編集 → 保存 → 読み直し →
    そのソースをロードすると、移した点が未分類プールに現れないこと
  - `check_refs` が失敗する状態を作り、`prev_rev` で開き直せること
  - **中断したインポートのやり直しが成功すること**（上記の持ち越し 1）。
    目録をコミットせずにインポートした直後、同じ `sid` で再インポートできること
  - **`find_latest_rev` が連番最大の目録を返すこと**（上記の持ち越し 2）

## スコープ外（今回やらない）

- 検証コマンド・再生成コマンド（設計書 §11。今後の課題）
- ロールバックの UI（§11）
- `CLAUDE.md` と `README.md` の更新（フェーズ 3）

## 検証

この環境では GUI が起動できる。以下を確認すること。

- `python -m pytest tests/ -q` がすべて通ること
- `python main.py` が起動すること
- **手動で確認すべき項目のチェックリストを提示すること**（実際の操作は人間が行う）。
  最低限、次を含めること。
  - 新規プロジェクト作成 → LAS インポート → 保存 → 再起動
  - 分類 → 保存を 3 回繰り返し、`data/` 配下に版が 2 世代しか残らないこと
  - 未ロードのソースに属する個体の編集 → 保存 → 再起動 → そのソースをロード
  - 保存の途中で強制終了 → 起動して前の状態で開けること
  - `project.json` の `rev` を手で `prev_rev` の値に書き換えて起動できること
  - エクスポートが未ロードのソース・個体に対しても動くこと

## 完了後

`dev_20260904` の作業ツリーに変更を残したまま終えること。
**コミット・ブランチ作成・PR のいずれも行わない。**
以下を報告すること。

- 変更したファイルと変更の要点
- 設計書のどの節を実装したか
- 設計書と食い違った点、設計書に書かれていなかった判断があれば、何をどう決めたか
- テストの実行結果
- 手動確認用のチェックリスト
- 範囲外で気づいた問題（実装はしない）
````

---

## フェーズ 3 のプロンプト（完全版・最終フェーズ）

**モデル: Sonnet / Effort: 高**

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール）に対して、
永続層を「世代つきの参照方式」へ置き換える改修を行っている。
フェーズ 1（新永続層）、フェーズ 2（TreeStore / UI の接続と旧永続層の削除）は
完了済み。**今回が最終フェーズ。**

【最重要】
- 設計書 `docs/data_structure_v3.md` が唯一の正。
- `docs/data_structure.md`（v2）は、メモリモデル（§6）、UI 構成（§11）、
  実装の簡略化（§12）についてのみ現在も正。
- `dev_20260904` ブランチの作業ツリーで直接編集すること。
  **ブランチを切らない。コミットしない。PR も作らない。**
  変更は作業ツリーに残したまま報告で終えること（レビューは人間が行う）。
- master ブランチには絶対に触らない。
- コードの挙動を変えないこと。今回はドキュメントのみの変更である。
  実装の不備に気づいた場合は直さず、最後に箇条書きで報告すること。

# フェーズ 3: ドキュメントの更新

**`CLAUDE.md` と `README.md` には「作業中」の注記が入っていない。** 両ファイルは
v3 改修前の実態をそのまま記述しており、永続層に関する記述は**全面的に古い**。
削るべき注記は無いので、中身を書き換えること。

## 1. `CLAUDE.md`

### 書き換える節

- **「Project persistence」** … v3 の構造に全面的に書き換える。
  `project.json` は `{json_version, rev, prev_rev}` だけを持つポインタで
  **プロジェクト内で唯一の可変ファイル**であること、`raw/`（不変）・`revs/`（目録）・
  `data/`（オブジェクト単位の版）の 3 領域、目録経由のパス解決、2 世代保持
- **「Multi-file commit (manifest)」** … 節ごと**削除**し、
  「Generational commit」に置き換える。コミット点は `project.json` の置換 1 回だけ、
  保存は既存ファイルに一切触れない、中断しても参照されない孤児が残るだけ、
  ゴミ回収の失敗は無害
- **「Validation and repair」** … 節ごと**削除**し、「Validation」に置き換える。
  `check_refs` による存在確認のみ、失敗時は `prev_rev` へのフォールバックを
  ユーザーに尋ねる、検証・リペアコマンドは実装しない（今後の課題）
- **「Architecture」** … `core/project_store.py` と `core/tree_store.py` の説明、
  および `tests/` のファイル一覧を実態に合わせる
  （`test_commit.py` / `test_repair.py` / `test_validate.py` / `test_project_json.py`
  は削除済み、`test_project_store.py` が新設されている）
- **`LeftPanel` の説明** … 「Verify / Repair」ボタンと `sig_repair_requested` を削除する
- **「Data model」** … `TreeStore.meta` の型が `ProjectMeta` から `Catalog` に
  変わっている。`sources[sid]` / `trees[tid]` のエントリが `ref`（版 ID）を
  持つようになった点を反映する

### 新しく書き足すもの（フェーズ 2 で生えた公開面）

grep で実際のシグネチャを確認してから書くこと。

| 対象 | 要点 |
|---|---|
| `TreeStore.open(folder, rev=None)` | `rev` を指定すると、その世代で開く（`prev_rev` へのフォールバックに使う） |
| `TreeStore.import_las_files(paths, on_file, on_progress)` | 複数 LAS のインポートを 1 世代にまとめる。以前 `main.py` にあったループが `TreeStore` へ移っている |
| `TreeStore.save() -> bool` | 変更が無ければ何も書かず `False` を返す（新しい世代を作らない） |
| `TreeStore.rename_tree() -> bool` | 未保存の変更が無ければその場で世代を作る（§5.6） |
| `TreeStore.orphan_raw_source_ids` | ゴミ回収が見つけた `raw/` の孤児。自動削除せず報告のみ |
| `ProjectRefsMissingError`（`core/tree_store.py`） | `check_refs` が欠損を検出したときに送出される |
| `MistApp._open_with_prev_generation` | 「1 つ前の世代で開く / 中止」ダイアログ（§6.1 手順 4） |
| `MistApp._regenerate_pointer` | `project.json` を失ったときの再生成を尋ねる（§6.3） |
| `project_store.find_latest_rev` / `write_pointer` / `empty_catalog` / `utc_now_iso` | 上記を支えるヘルパー |
| `import_las_to_npy` の孤児回収 | これから使う `sid` が現在の目録に無い場合に限り、残っている `raw/Sources/<sid>/` を削除してから書く（§10.1） |

**全体を通読し、フェーズ 1〜2 の実態と食い違う記述が残っていないか確認すること。**

## 2. `README.md`

- 「プロジェクトフォルダ構造」を v3 に全面的に書き換える
  （`project.json` のポインタ、`raw/` / `revs/` / `data/`、世代つきの参照、2 世代保持）
- 「ディレクトリ構造」の `core/project_store.py` の説明を更新する
  （マニフェスト方式の一括コミット・整合性検証・リペアは無くなった）

## 3. `docs/data_structure.md`（v2）

先頭に次の注記を**追加する**（現在は入っていない）。

```
> **注意**: 本書の永続層に関する節（§2〜§5、§7、§9）は
> `docs/data_structure_v3.md`（json_version: 3）に置き換えられた。
> 現在も有効なのはメモリモデル（§6）、UI 構成（§11）、
> 実装の簡略化（§12）、および §8 の決定事項の根拠である。
```

## 検証

- `python -m pytest tests/ -q` がすべて通ること（コードを変えていないので件数も変わらないこと）
- `python main.py` が起動すること
- **削除済みの名前が `CLAUDE.md` / `README.md` に残っていないか grep で確認する**

  ```
  CommitContext  begin_commit  recover_commit  manifest  .commit
  validate_light  validate_deep  validate_project  ValidationIssue  ValidationResult
  repair_trees_from_assignment  repair_assignment_from_trees  RepairConflictError
  recompute_summary  sig_repair_requested  _on_repair_requested  _verify_project_on_open
  _format_validation_issues  ProjectMeta  project_store_v3  save_project_json
  load_project_meta  save_source_arrays  Sources/  Trees/  .npz
  ```

  `Sources/` と `Trees/` は v3 でも `raw/` と `data/` の下に現れるので、
  ヒットした箇所が新しいパスを指しているかを個別に確認すること
- **逆方向の確認**: `raw/`、`revs/`、`rev`、`prev_rev`、`Catalog`、`check_refs`、
  `collect_garbage`、`find_latest_rev` が `CLAUDE.md` に登場することを確認する

## 完了後

`dev_20260904` の作業ツリーに変更を残したまま終えること。
**コミット・ブランチ作成・PR のいずれも行わない。**
以下を報告すること。

- 変更したファイルと変更の要点
- CLAUDE.md / README.md のどの記述をどう直したか
- 実態と食い違っていた記述で、直したもの
- 範囲外で気づいた問題（実装はしない）
````

---

## フェーズ 3 完了後（master へのマージ）

1. 全フェーズの通し確認
   - 新規プロジェクト作成 → LAS インポート → 分類 → 保存 → 再起動 → エクスポート
   - 保存を数回繰り返し、`data/` の各オブジェクトに版が 2 つまでしか溜まらないこと
   - 保存中の強制終了からの復帰
   - `project.json` の手動編集による 1 世代前への切り戻し
2. `dev_20260904` → `master` へマージする（ここで初めて master に触れる）
3. master のブランチ保護はそのまま残す

## 各フェーズの手動確認で特に見るところ

**フェーズ 2 でいちばん壊れやすいのは `load_source` の pending 適用**。
未ロードのソースに属する個体を編集して保存したあと、そのソースをロードしたときに
「既に個体へ移した点が未分類プールに再出現する」のが典型的な症状。
2 プールが交わるため、同じ点が二重に描画・選択される。

次に壊れやすいのは**ゴミ回収の参照集合**。`rev` と `prev_rev` の**両方**の目録から
参照を集めないと、1 つ前の世代がまだ使っている版を消してしまい、
切り戻しができなくなる。保存を 3 回繰り返して `data/` を目視するのが確実。

## 持ち越しメモ（フェーズ横断で拾った指摘）

各フェーズのレビューで見つかったが、そのフェーズのスコープ外だったもの。
該当フェーズに着手する際に拾う。

| 内容 | 拾うフェーズ | 状態 |
|---|---|---|
| 中断したインポートをやり直すと `FileExistsError` で失敗する。`raw/Sources/<sid>/` の書きかけが残り、目録が変わっていないので同じ `sid` が再発行されるため。設計書 §10.1 に対処を追記済み | フェーズ 2 | **対応済み** |
| 設計書 §6.3（`project.json` を失った場合の再生成）のヘルパーが未実装。`find_latest_rev` が必要 | フェーズ 2 | **対応済み** |
| `CLAUDE.md` / `README.md` に「作業中」の注記を入れないまま進めた。両ファイルは v3 改修前の実態を記述したままなので、フェーズ 3 では注記の削除ではなく中身の書き換えを行う | フェーズ 3 | 未対応 |
| `docs/data_structure.md`（v2）の先頭注記も未追加。フェーズ 3 で追加する | フェーズ 3 | 未対応 |

**フェーズ 2 のレビューで確認済み（問題なし）** — コミット `b9d8d62`

- 旧永続層の名前が 1 つも残っていない（`CommitContext` / `manifest` / `recover_commit` /
  `validate_*` / `repair_*` / `RepairConflictError` / `recompute_summary` /
  `sig_repair_requested` / `project_store_v3` を全ファイル横断で grep して 0 件）
- `project_store_v3.py` → `project_store.py` のリネーム、旧テスト 4 本の削除が完了
- テスト 104 件が通る。`QT_QPA_PLATFORM=offscreen` での `MistApp` 構築 OK
- `load_source` の pending 適用順（読む → pending 適用 → `== 0`）が維持されている
- `collect_garbage` が `open` / `import` / `rename` / `save` の 4 箇所から
  `prev_cat` つきで呼ばれている
- 持ち越し 2 件とも対応済み
- 通しの動作確認（合成 LAS 5000 点、インポート → 個体作成 → 保存 ×3）:
  目録は 2 世代のみ、ソースの版は 2 つ、個体の版は各 1 つ、
  再オープンで未分類 4700 / 個体 100 が一致、`check_refs` は空、
  `prev_rev` への手動切り戻しで個体が 1 つ減ることを確認

**フェーズ 1 のレビューで確認済み（問題なし）**

- 追加のみが守られている（`core/project_store.py`・`main.py`・`ui/` 配下・既存テストは無変更）
- テスト 124 件（既存 106 ＋ 新規 18）が通る
- `QT_QPA_PLATFORM=offscreen` での `MistApp` 構築が通る
- `_write_new_npy` が既存パスへの書き込みを `FileExistsError` で拒否している
  （設計書に無い追加だが、v3 でもっとも危険な「既存ファイルの上書き」を
  型で防ぐ実装として維持してよい）

## 今後の課題（設計書 §11）

リリース後に個別に判断する。

- 検証コマンド（不変条件 4〜10 の照合）
- 再生成コマンド（assignment を個体から作り直す / 個体の xyz を local_id から作り直す）
- ロールバックの UI
- 3 世代以上の保持、個体単位のロールバック
- 多重起動の排他制御
- `assignment.npy` の廃止（Trees を唯一の真値にする案。二重帳簿が消えて保存も軽くなるが、
  ソースのロードが参照個体数に依存するようになる）
- エクスポート時のファイル名衝突
- 派生インデックスの遅延再計算
