# Advanceテーブル 操作ボタンのアイコン化 — 依頼プロンプト

以下をそのままコーディング用のプロンプトとして貼り付けてください。

---

`ui/advance_table_dialog.py` の Advance テーブル（Source / Tree 両タブ）の「操作」列にある
ボタンを、文字ラベルから矢印アイコンに置き換えてください。

## 目的の見た目

| ボタン | アイコン | 意味 |
|---|---|---|
| ロード | 右矢印 `→` | 読み込む＝右へ入れる |
| 隣接含む（現「隣接…」） | 二重の右矢印 `→»` | ロードの強調版。まとめて読み込む |
| アンロード | 戻る矢印 `↩` | 読み込みを戻す |

ロード／アンロードは今と同じく**1つのボタンのトグル**のままで、状態に応じて
アイコンを差し替えてください（新しいボタンは増やさない）。

## 実装の指示

### 1. アセットの追加

`assets/` に以下2ファイルを新規作成してください。既存の `ti-*.svg`（Tabler Icons）と
同じ 24x24 / `stroke="currentColor"` / `stroke-width="2"` の書式に揃えてあります。

**`assets/ti-arrow-right.svg`**

```xml
<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"
     fill="none" stroke="currentColor" stroke-width="2"
     stroke-linecap="round" stroke-linejoin="round">
  <path stroke="none" d="M0 0h24v24H0z" fill="none" />
  <path d="M5 12l14 0" />
  <path d="M13 18l6 -6" />
  <path d="M13 6l6 6" />
</svg>
```

**`assets/ti-arrow-right-double.svg`**（ロードの矢印に矢じりを1つ足した強調版）

```xml
<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"
     fill="none" stroke="currentColor" stroke-width="2"
     stroke-linecap="round" stroke-linejoin="round">
  <path stroke="none" d="M0 0h24v24H0z" fill="none" />
  <path d="M3 12l11 0" />
  <path d="M9 18l5 -6" />
  <path d="M9 6l5 6" />
  <path d="M15 18l5 -6" />
  <path d="M15 6l5 6" />
</svg>
```

アンロード用は**既存の `assets/ti-arrow-back-up.svg` をそのまま流用**してください
（新規作成しないこと）。

### 2. アイコンの読み込み

`ui/widgets.py` の既存ヘルパー `_load_svg_icon(filename, color, size)` を使ってください。
自前で QSvgRenderer を書き起こさないこと。

**重要（性能）**: `_make_action_cell` は行数ぶん呼ばれるため、毎回 SVG をレンダリングしないよう
3つの QIcon は `AdvanceTableDialog` のクラス変数（または モジュールレベル）に遅延生成して
キャッシュしてください。`widgets._EyeToggle` / `_LockToggle` の `_ICON_VISIBLE` などと同じ
パターンに揃えます。色は `QColor("#ddd")`（テーブル本文色 `_TABLE_STYLE` と同系統）。

### 3. `_make_action_cell` の変更

- `btn_load` / `btn_adj` とも `setText("")` としてアイコンのみにする
- `setIcon(...)` ＋ `setIconSize(QSize(14, 14))`
- `setFixedHeight(18)` は維持、あわせて `setFixedWidth(24)` を追加して2つの幅を揃える
- ツールチップで意味を出す（文字を消すので必須）
  - ロード時: `"ロード"` / アンロード時: `"アンロード"`
  - 隣接: `"隣接ソース・個体も含めてロード..."`
- `setFocusPolicy(Qt.NoFocus)`、`clicked` の接続、クロージャを `source_id` / `tree_id` で
  束縛している点（計画§3.4）は現状のまま変更しない

### 4. `_refresh_states` の変更

現在 `setText("アンロード" if loaded else "ロード")` としている2箇所を、
`setIcon(...)` ＋ `setToolTip(...)` の差し替えに置き換えてください。
Source ループ・Tree ループの両方です。ドット（●）と未保存列の更新ロジックには触らないこと。

### 5. ドキュメント・コメント

- ファイル冒頭 docstring の「関数一覧」と説明文のうち、「ボタンの**文字**を貼り替える」と
  書かれている箇所を「ボタンの**アイコン**を貼り替える」に直す（§4.4 の記述を含む）
- `docs/advance_table_plan.md` の該当節に、操作列をアイコン化したこと・アイコンは
  ロード=`ti-arrow-right`、隣接=`ti-arrow-right-double`、アンロード=`ti-arrow-back-up` で
  あること・QIcon をキャッシュしている理由（行数ぶんのレンダリング回避）を追記する

## 触らないこと

- `sig_load_requested` / `sig_adjacent_load_requested` のシグネチャと発火タイミング
- `_on_load_clicked` / `_on_adjacent_clicked` のロジック（トグル判定・`_refresh_states` 呼び出し）
- `core/` 配下、`ui/loaded_table_dialog.py`、`ui/left_panel.py`（今回の対象は Advance テーブルのみ）
- 列構成 `_SOURCE_COLUMNS` / `_TREE_COLUMNS` の見出し文字（「操作」のまま）

## 確認

変更後、アプリを起動して Advance を開き、Source / Tree 両タブで
(1) 未ロード行に `→` と `→»` が出る、(2) ロードを押すと同じボタンが `↩` に変わる、
(3) アンロードを押すと `→` に戻る、(4) ソート後も各行のボタンが正しい行の ID に
効いていること、を確認してください。
