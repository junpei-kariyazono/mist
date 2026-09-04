# 実装計画とプロンプト

`docs/data_structure.md`（設計書）を実装するための、フェーズ分割と
各フェーズで使うプロンプトのテンプレート。

## 作業を始める前に（ローカルで 1 回だけ）

クラウドセッション（GitHub 上での作業）は毎回リポジトリを読み直すため、
**仕様書と注記はリポジトリに入れておく**。添付は使わない。

Windows のターミナルで以下を済ませてから、フェーズ 1 に入る。

1. `docs/data_structure.md` と `docs/implementation_plan.md` をコミット
2. `CLAUDE.md` の先頭に次の注記を追加してコミット（数行なので手で書く）

   ```
   > **注意**: このファイルは「点群の遅延ロード化」アップデートの作業中の
   > 状態を記述している。データモデルと永続化に関する記述は古い可能性がある。
   > **あるべき仕様は必ず `docs/data_structure.md` を見ること。**
   > 本ファイルは「現状のコードがどうなっているか」を知る目的にのみ使う。
   ```

3. push

以降のプロンプトでは仕様書を添付する必要はない。
「`docs/data_structure.md` を読め」で足りる。

なお `git status` を Linux 側（Cowork のデバイスシェル等）から見ると
全ファイルが変更扱いに見えることがあるが、これは `core.autocrlf` の
解釈違いによるもので実体の変更ではない。
**この repo の git 操作は Windows 側で行うこと。**

## クラウドセッションの制約

PyQt5 + Vispy はディスプレイを必要とするため、
**クラウドセッションでは `python main.py` による動作確認ができない。**

| | クラウド | ローカル(Windows) |
|---|---|---|
| コード変更 | ○ | ○ |
| ユニットテスト | ○ | ○ |
| `QT_QPA_PLATFORM=offscreen` での構築確認 | ○ | ○ |
| 実際の描画・選択操作の確認 | **×** | ○ |

したがって**各フェーズの受け入れ判断はローカルで行う**。
クラウドセッションがコードを書いて PR を出し、
手元で `python main.py` を叩いて確認してからマージする。

この制約により、フェーズ 2a で作るユニットテストが
クラウド側の唯一の自動検証手段になる。テストは省略しないこと。

## ブランチ運用

**フェーズごとに 1 ブランチ 1 PR**（既存の `dev_YYYYMMDD` → PR → master の
運用に合わせる）。6 フェーズ = 6 PR。
1 つの PR が大きくなりすぎないように、フェーズをまたいだ作業をさせない。

## 前提

- 設計書 `docs/data_structure.md` が**唯一の正**。
- `CLAUDE.md` は**旧版（本アップデート前）の記述**であり、Remain・
  `tree_assignments`・距離計算・3-way ハイライトなど、廃止される仕様を
  「現在の仕様」として書いている。Claude Code はこれを自動で読み込むため、
  **フェーズ 1 で先頭に注記を入れる**こと。各フェーズの完了時に
  該当箇所を更新していき、全フェーズ完了時に注記を外す。
- 旧形式プロジェクトとの後方互換は**不要**（設計書 §9）。
  互換のためのコードを書かせない。
- テストスイートが無いため、フェーズ 2 以降は最低限の検証コードを同時に作る。

## フェーズ

各フェーズの終わりで `python main.py` が動く状態を保つ。
フェーズをまたいで作業させない（1 プロンプト = 1 フェーズ）。

| # | 内容 | 主な対象 | 規模 |
|---|---|---|---|
| 1 | Remain と距離計算の削除、CLAUDE.md への注記 | 全体（純粋な削除） | 小 |
| 2a | 新しい永続層（`.npy` / `Sources` / `Trees` / json v2）と LAS インポート | `core/project_io.py`（新規書き直し）、`core/las_io.py` | 中 |
| 2b | `TreeStore` を 2 プール構成に置き換え、呼び出し側を追従 | `core/tree_store.py`、`main.py`、`ui/right_panel.py` | **大** |
| 3 | プロジェクトパネルとロード / アンロード UI、height clip の範囲変更 | `ui/right_panel.py`、`main.py`、`ui/left_panel.py` | 中 |
| 4 | 実装の簡略化（clip の bool マスク化、投影経路の統合） | `core/tree_store.py`、`main.py`、`ui/scene.py` | 小 |
| 5 | 検証・リペアと一括コミット | `core/project_io.py` | 中 |

フェーズ 2a は既存経路を壊さず**追加だけ**で完了できるので、
単体で書いて検証してから 2b に進む。
2b はアプリが一時的に動かなくなる区間があるため、
計画を立てさせてから実装させる。

## 共通の前置き（毎回冒頭に置く）

```
このリポジトリの MIST（TLS 点群の個体識別修正ツール）に対して、
点群の遅延ロード化という大型アップデートを行っている。

【最重要】
- 設計書 `docs/data_structure.md` が唯一の正。まず全文を読むこと。
- `CLAUDE.md` は本アップデート**前**の状態を記述している。
  Remain、tree_assignments、距離計算、3-way ハイライトなど、
  廃止が決まっている仕様が「現在の仕様」として書かれている。
  現状のコードを理解する目的でのみ参照し、
  **あるべき仕様の根拠として使ってはならない**。
- 旧形式プロジェクトとの後方互換は不要。互換コードを書かないこと。
- 今回のフェーズの範囲外には手を出さない。
  気づいた点は実装せず、最後に箇条書きで報告すること。
```

## モデルと Effort の目安

| フェーズ | モデル | Effort | 理由 |
|---|---|---|---|
| 1 削除 | Sonnet | 高 | 判断は要らないが、削除漏れを見つける網羅性が要る |
| 2a 永続層 | Sonnet | 高 | 仕様が具体的で、書き起こすだけ |
| 2b TreeStore | **Opus** | **最大** | 設計全体を保持したまま構造を作り直す。ここだけは惜しまない |
| 3 UI | Sonnet | 高 | 仕様が具体的 |
| 4 簡略化 | Sonnet | 高 | 小さいが投影周りが繊細 |
| 5 検証・リペア | Sonnet | 高 | 仕様が具体的 |

フェーズ 1 で Effort を高くするのは 3-way → 2-way のハイライト整理があるため。
`_clear_remain_highlight` の呼び出し元が `RightPanel` と `MistApp` に散っており、
1 箇所でも残ると実行時エラーになる。単純作業に見えて漏れが出やすい。

フェーズ 2b は Opus 一択。部分的な理解で構造を組み直されると後続 4 フェーズが歪む。

## フェーズ 1 のプロンプト（完全版・そのまま貼れる）

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール）に対して、
点群の遅延ロード化という大型アップデートを行っている。

【最重要】
- 設計書 `docs/data_structure.md` が唯一の正。まず全文を読むこと。
- `CLAUDE.md` は本アップデート「前」の状態を記述している。
  Remain、tree_assignments、距離計算、3-way ハイライトなど、
  廃止が決まっている仕様が「現在の仕様」として書かれている。
  現状のコードを理解する目的でのみ参照し、
  あるべき仕様の根拠として使ってはならない。
- 旧形式プロジェクトとの後方互換は不要。互換コードを書かないこと。
- 今回のフェーズの範囲外には手を出さない。
  気づいた点は実装せず、最後に箇条書きで報告すること。

# フェーズ 1: Remain と距離計算の削除

設計書 §8.4 と §8.5 に従って以下を削除する。削除対象は §8.4 の表に列挙されている。

1. Remain 機能一式
   - REMAIN_ID / REMAIN_COLOR
   - TreeStore の set_remain_visible / remain_counts /
     transfer_unclassified_to_remain / revert_remain_to_unclassified /
     view_state["remain_visible"] / load_segmentation の -2 畳み込み
   - RightPanel の Remain セクション一式（_make_remain_section / update_remain /
     _remain_rows / sig_remain_* の 3 シグナル / _show_remain_context_menu /
     _on_remain_row_clicked / _clear_remain_highlight）
   - ソース行の右クリックメニュー「未分類点をRemainへ移動」
   - main.py の _on_remain_* / _on_source_transfer_remain /
     _refresh_remain_panel / _highlighted_remain_source_id /
     _redraw の remain_far:<source_id> レイヤ / _on_identify_pick の remain 分岐
   - export_dialog の remain 一覧と戻り値の第 3 要素、
     _on_export_points の remain/<stem>.las 出力

2. 距離計算機能一式
   - core/distance.py、ui/distance_table_dialog.py を削除
   - main.py の _compute_target_distances / _build_distance_rows /
     _on_show_distance_table_clicked と、_refresh_source_panel が渡している
     _source_distances
   - LeftPanel の起動ボタン
   - requirements.txt の scipy（他に利用箇所が無いことを確認してから）

3. Source / Tree / Remain の 3-way 排他ハイライトを Source / Tree の 2-way に整理する。
   RightPanel と MistApp の両側にミラーがあるので、両方を漏れなく直すこと。

4. tree_store._update_visible_indices の LUT オフセットを外す。
   `lut_idx = ids + 1` → `ids`、LUT サイズ `max_id + 2` → `max_id + 1`。
   index 0 が remain 用に予約されていたのが不要になるため。設計書 §8.4 末尾に理由がある。

5. CLAUDE.md 内の Remain と距離計算に関する記述を削除する。
   （先頭の注記は既にコミット済みなので、そのまま残すこと）

このフェーズはすべて削除であり、新しい機能は追加しない。

【検証】
GUI はこの環境で起動できないため、以下で確認すること。
- `pip install -r requirements.txt`
- 削除漏れ（存在しないメソッドへの connect、未定義シグナルの参照）を
  grep で全ファイル横断的に確認する
- 構築確認:
  QT_QPA_PLATFORM=offscreen python -c "from PyQt5.QtWidgets import QApplication; import main; app=QApplication([]); w=main.MistApp(); print('ok')"
  これが通れば、シグナル接続の切れ残りは無い

【完了後】
ブランチを作って PR を出すこと。マージはしない。
以下を報告すること。
- 変更したファイルと変更の要点
- 設計書のどの節を実装したか
- 設計書と食い違った点、設計書に書かれていなかった判断があれば、何をどう決めたか
- 範囲外で気づいた問題（実装はしない）
````

### フェーズ 1 の帰宅後チェック（ローカル）

一番壊れやすいのはハイライト。3-way → 2-way の整理で呼び出し元が散っているため。

- 起動して既存プロジェクトが開ける
- **ソース名クリック → 個体名クリック → 同じ名前を再クリック** で
  ハイライトが正しく付いて消える
- Identify でのハイライトと、Escape での解除
- ポリゴン選択 → Create Tree → Hide → Undo → Reset の一連
- 右パネルに Remain セクションが無い / ソース行の右クリックに Remain 項目が無い
- エクスポートして `remain/` フォルダが出ない

## フェーズ 2a のプロンプト

```
（共通の前置き）

# フェーズ 2a: 新しい永続層

設計書 §2（ディレクトリ構造）、§3（project.json）、§7（保存）、
§11.3（インポート）に従って、新形式の読み書きを実装する。

このフェーズは**追加のみ**とし、既存の core/project_io.py の
関数は残したまま、新しいモジュールとして並行させる。
main.py はまだ切り替えない（フェーズ 2b で行う）。

実装するもの:

1. 新形式の読み書き
   - project.json（json_version: 2）のロード / セーブ
   - Sources/NNNN/{xyz,assignment}.npy の読み書き
   - Trees/NNNN/{xyz,source_id,local_id}.npy の読み書き
   - すべて「一時ファイル → os.replace」で更新する（§7.3）。
     既存ファイルへの直接上書きと mmap_mode="r+" は使わない（§7.2 に理由）
2. LAS インポート
   - `import_las_to_npy(path, dst_dir, on_progress) -> dict`
   - np.lib.format.open_memmap で空の .npy を確保し、
     laspy の chunk_iterator から直接書き込む（全点を RAM に載せない）
   - 戻り値に n_points と bbox を含める
   - 既存の save_las は変更しない
3. 検証関数
   - 設計書 §5 の不変条件 1〜4, 6, 9, 10 を検査する関数
4. 最低限のテスト（このリポジトリにテストスイートは無いので新設する）
   - 小さな合成データで「書く → 読む → 一致する」ラウンドトリップ
   - 不変条件の検査が、意図的に壊したデータを検出できること

dtype は設計書 §2.3 の表に厳密に従うこと。
```

## フェーズ 2b のプロンプト

```
（共通の前置き）

# フェーズ 2b: TreeStore を 2 プール構成へ置き換え

設計書 §6（メモリモデル）§7（保存）§12.1（描画時のバケツ分けの廃止）に従う。

**まず実装せず、計画を提示すること。** 影響範囲が広いため、
以下を示してから承認を待つ:
- 新しい TreeStore の公開 API 一覧（現行 API との対応表）
- main.py / ui/right_panel.py の変更箇所の一覧
- アプリが動かなくなる区間と、その解消順序

方針:
- 現行 TreeStore（ソース → 全点 xyz + assignment 配列）は**流用しない**。
  設計書 §6.1 の 2 プール構成で作り直す。
- assignment 配列はメモリに持たない。未分類プールは local_id を持つ。
- 編集は「点をプール間で移動し、pending に記録する」形に統一する（§6.4, §6.5）。
- _redraw のソート / np.unique / ソース横断 vstack を削除する（§12.1）。
  レイヤ命名（src:<sid> / tree:<tid> / sel）は現行のまま維持する。
- ロード / アンロードはこのフェーズでは最小限の手段（メニュー等）でよい。
  UI の作り込みはフェーズ 3。
```

## フェーズ 3・4・5 のプロンプト

共通の前置きに続けて、対象の節を指定する。

- フェーズ 3: 「設計書 §11（UI 構成）に従ってプロジェクトパネルと
  ロード / アンロードを実装する。§11.4 の height clip の範囲変更を含む」
- フェーズ 4: 「設計書 §12.2（clip の bool マスク化）と
  §12.3（投影経路の統合）を実装する。§12.1 はフェーズ 2b で完了済み」
- フェーズ 5: 「設計書 §7.4（一括コミット）と §7.6（検証・リペア）を実装する」

## 各フェーズの締めに付ける文

```
完了したら以下を報告すること。
- 変更したファイルと、その変更の要点
- 設計書のどの節を実装したか
- 設計書と食い違った点、設計書に書かれていなかった判断があれば、
  何をどう決めたか
- 範囲外で気づいた問題（実装はしない）

CLAUDE.md のうち、このフェーズで実態が変わった箇所を更新すること。
```
