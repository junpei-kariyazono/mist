# 高さクリップと選択操作を排他にする — 実装手順書

対象ブランチ: `dev_20260904` / 作成: 2026-09-22
関連: `docs/height_clip_bottom_bar_plan.md`（下部バーとダークアウト）、
`docs/height_clip_edit_plan.md`（Edit モードの導入）、
`docs/height_clip_slider_perf_plan.md`（操作中 LOD）、
`docs/height_clip_keep_selection_plan.md`（未実装。§9・§10 で扱いを決める）、
`docs/ui_english_labels_plan.md`（未実装。新規文言は英語）

---

## 0. 何を変えるか

いまの MIST は、**選択と高さクリップが互いを知らない**。その結果、次の 3 つが起きる。

1. **点を選んだまま Height Clip の `Edit` を押せる。** Apply すると
   `main.py:1782` の `self._selected = {}` が黙って選択を捨てる。**警告は無い。**
   同じことが `Reset`（`main.py:1792`）でも起きる。Reset は Edit の外からも押せる。
2. **Edit 中でもポリゴン選択ができる。** しかも選べるのは**帯の中の点だけ**である
   （`selectable_indices` は `height_range` 適用後、§2.8）。Edit 中は帯の外の点が
   暗い色で見えているのに、囲んでも選べない。**見えているのに選べない**＝壊れて見える。
3. **ポリゴンを描いている途中でも `Edit` を押せる。** ポリゴンモードは畳まれないので、
   Edit 中の 3D ビューの左クリックが頂点追加になり、右クリックで選択が確定してしまう（§2.10）。

本書では次の 2 つを行う。

- **入口で聞く**: 選択があるまま `Edit` / `Reset` を押したら英語の確認ダイアログを出し、
  進むと答えたときだけ選択を解除して進む。ピックモードが動いていれば併せて畳む
- **Edit 中は止める**: Selection グループ（Start / Deselect / Hide / Invert / Undo /
  Reset / Create Tree の 7 ボタン）をグループごと無効化し、
  対応するショートカット（Space / H / I / D / R / Ctrl+Z）も弾く

- 対象: `main.py` / `ui/left_panel.py` / `tests/` / `CLAUDE.md`
- **データ構造・永続層・描画は一切変わらない。** `core/` は 1 行も触らない。
  `ui/scene.py` も `ui/height_clip_bar.py` も触らない。変わるのは
  **どのボタンが押せるか**と、**入口で 1 回聞くかどうか**だけである

---

## 1. 決定事項

### 1.1 ユーザーが決めたこと

| 論点 | 決定 | 示した選択肢 |
|---|---|---|
| Edit 中に止める範囲 | **Selection グループ全部**（Start / Deselect / Hide / Invert / Undo / Reset(クリップ) / Create Tree ＋ Space/H/I/D/R/Ctrl+Z） | ①グループ全部（推奨） ②選択系だけ（Undo/Reset は残す） ③グループ全部＋ Set Pivot / Identify |
| 弾いたショートカットの反応 | **ステータス行に英語で 1 行出す** | ①ステータス行（推奨） ②完全に無音 |
| 選択中に Edit を押したときの警告 | **Yes / No の確認ダイアログ** | ①Yes/No（推奨） ②OK/Cancel |
| 警告を出す場所 | **`LeftPanel` が先に `main` へ聞く**（バーは一切出ない） | ①main の `_on_height_edit_toggled` で出す（推奨） ②LeftPanel 側で先に聞く |
| `Reset`（Edit の外）の扱い | **Edit と同じ警告を出す**（Yes なら解除して実行） | ①同じ警告（推奨） ②Reset は選択を解除しない ③今までどおり |

`Set Pivot` / `Identify` を止めないのはユーザーの選択である（①を選択）。
この 2 つは Edit 中も押せるが、拾えるのは**帯の中の点だけ**になる（§2.8 と同じ理由）。
**これは本書では直さない**（§10 に持ち越す）。

警告の出し場所は推奨（①）ではなく②が選ばれた。バーが一瞬見えないぶん素直だが、
Edit の開始経路を「ボタン → シグナル → main が可否を決める → 公開 API で開始」に
組み替えることになる（§4.2）。

### 1.2 上に付随して本書で決めたこと（根拠は §2・§4・§8）

| 項目 | 決定 | 根拠 |
|---|---|---|
| ボタンの止め方 | **`Selection` グループのコンテナを `setEnabled(False)`** にする（ボタン 1 つずつではない） | `Undo` / `Reset` はローカル変数で属性を持っていない（`left_panel.py:291`/`:297`）。個別に止めるには属性を 2 つ足して無効化の判断を 7 か所へ散らすことになる。グループごとなら 1 行で、既存の「唯一の反映点」（`_apply_height_edit_state`）に乗る |
| ショートカットの止め方 | **`MistApp.keyPressEvent` の 1 か所**で弾く | H/I/D/R/Ctrl+Z は**ボタンを経由せずスロットを直接呼ぶ**（`main.py:2080-2095`）。ボタンを無効化しても素通りする。ここが唯一の関所（§2.6） |
| Space の扱い | **追加の手当てをしない** | `Space` だけは `_btn_polygon.click()`（`main.py:2077`）でボタンを経由する。**無効なボタンの `click()` は発火しない**（§2.11 の実測）ので、グループ無効化で自動的に塞がる。それでも `keyPressEvent` の関所には含める（ステータス行を出すため） |
| Edit 開始時のピックモード | **畳む**（Esc と同じ後始末） | ポリゴン描画中に Edit へ入ると、Edit 中の左クリックで頂点が増え、右クリックで `_on_polygon_selected` が走る（§2.10）。Start ボタンを無効化しても**すでに入っているモード**は止まらない |
| ピックモードの後始末 | `MistApp._cancel_pick_modes()` に**共通化**し、Esc・Close Project・Edit 開始の 3 か所で使う | 同じ 6〜7 行が既に 2 か所（`main.py:2046-2051`、`:492-500`）にあり、3 か所目を足すことになる |
| 選択を捨てる場所 | Edit 側は `_on_height_edit_requested` が捨てる。**Reset 側は捨てない**（下流の `_on_height_range_reset` が従来どおり捨てる） | Reset 経路には既に `self._selected = {}`（`main.py:1792`）がある。二重に書くと「どちらが本物か」が分からなくなる |
| 警告のあとの再描画 | **呼ばない** | `begin_height_edit()` は成功時 `toggled(True)` → `_redraw()`、表示中 0 点で入れなかったときも `cancel` → `toggled(False)` → `_redraw()` を**必ず**通る（§4.5） |
| `Apply` 側の警告 | **要らない** | Edit 中は選択が必ず空（§3.4 の不変条件）。`main.py:1782` の `_selected = {}` は到達しても何も捨てない |
| `_redraw_height_edit` の `sel` / `sel:dim` | **残す**（消さない） | 不変条件が将来破れたときに、「間違った絵」ではなく「何も出ない」になるほうが発見が遅れる（§8） |
| 新規 UI 文言 | **英語**（`docs/ui_english_labels_plan.md` §1 の決定に合わせる） | 既存の日本語ダイアログはそのまま |

### 1.3 覆す過去の決定（リポジトリの約束に従い明記する）

`docs/height_clip_bottom_bar_plan.md` §1.1 の「**Edit 中の選択表示**: 選択点も範囲内 /
範囲外で 2 レイヤに分ける。`_selected` 自体は触らない」と、
`docs/height_clip_keep_selection_plan.md` §1 の「**Edit は選択に触れない**」を、
本書は覆す（Edit に入る瞬間に選択を捨てる）。覆せる根拠は 3 つ。

1. **ユーザーの明示的な決定**（§1.1）。
2. 「触れない」は**もともと Apply までの話でしかなかった**。`main.py:1782` が Apply の
   瞬間に黙って全部捨てている。Edit 中だけ丁寧に 2 レイヤで描いても、出口で消える。
3. Edit 中の選択は**そもそもかみ合っていない**。`selectable_indices` は `height_range`
   適用後（§2.8）なので、暗く描かれている帯の外の点はポリゴンで囲んでも選べない。
   「Edit 中も選択を保つ」は、保っても使い道が無い状態を保つことだった。

---

## 2. 前提（コードを読んで分かったこと）

推測ではなく `dev_20260904` の現物を読んで確かめた事実。行番号は本書作成時点のもの。

### 2.1 選択の在処と「選択なし」の判定

`MistApp._selected`（`main.py:189`）は `PoolKey -> プール全長の bool マスク`。
**True が 1 つ以上あるマスクだけを入れる**ので、`if not self._selected:` が
「選択なし」の判定になる（同 `:186-188` のコメント）。点数は `_selection_count()`
（`:210`）。この 2 つが本書のガードの入力である。

### 2.2 選択を作る経路は 2 つだけ

| 経路 | 入口 |
|---|---|
| ポリゴン確定 | `MistApp._on_polygon_selected`（`main.py:1526`）。`PointCloudScene` からのコールバックで、`start_polygon_selection()`（`ui/scene.py:726`）でモードに入っていないと発火しない |
| 反転 | `MistApp._on_invert_selection`（`main.py:1596`）。`selectable_indices` から現在の選択を引く。**選択が空でも動く**（＝全部が選択される） |

`Invert` は「選択が無いと押せない」ボタン（`set_hide_button_enabled`、`left_panel.py:569`）
だが、**`I` キーはボタンを見ずにスロットを直接呼ぶ**（`main.py:2084`）。
`_on_invert_selection` には `if not self._selected: return` のガードが無い
（`_on_hide_selected`（`:1586`）と `_on_clear_selection`（`:1658`）には有る）。
→ **Edit 中に `I` を押すと、いまでも全点が選択される。**

### 2.3 選択を黙って捨てている箇所（`self._selected = {}` は 11 か所）

`main.py` の 487（`_close_current_project`）・558（`_open_project`）・
1364（`_after_load_change`）・1380（ソースの eye）・1401（全体の eye）・
1590（Hide）・1635（Create Tree）・1660（Deselect）・1668（個体の eye）・
**1782（高さクリップの適用）**・**1792（高さクリップの解除）**。

前 9 つは「プールの構成が変わる」「選択そのものの操作」なので捨てて当然である。
本書の対象は**後ろの 2 つ**——高さクリップの操作が、選択に何も言わずに手を出している。

### 2.4 Edit の状態機械は `LeftPanel` が 1 人で持っている

`_height_edit` / `_applied_range` / `_z_bounds`（`left_panel.py:422-424`）が状態のすべて。

- 唯一の反映点: `_apply_height_edit_state()`（`:470`）
- 唯一の出口: `_end_height_edit(restore)`（`:501`）。必ず `sig_height_edit_toggled(False)` を出す
- 外から畳む口: `cancel_height_edit()`（`:511`）
- **入口**: `_begin_height_edit()`（`:493`）。**private なので外から呼べない**。
  いま呼んでいるのは `_on_height_edit_clicked()`（`:487`）だけ

`CLAUDE.md:1418-1423` に「プレビュー平面 ⇔ 下部バー ⇔ 範囲外の描画 ⇔ `_height_edit`」
の 4 つ組が不変条件として明記されている。**本書もこれを壊さない。**

### 2.5 Selection グループは「入れ物」が 1 つある

`_make_clip_group()`（`left_panel.py:229-331`）が `QWidget` を 1 つ作って
7 個のボタンを入れ、`return group` している（`:331`）。
**返した `group` はどこにも保持していない**（`_setup_ui` が `layout.addWidget()` に
渡すだけ、`:212`）。

| ボタン | 属性 | 行 |
|---|---|---|
| Start (Space) | `self._btn_polygon` | 250 |
| Deselect (D) | `self._btn_clear_selection` | 258 |
| Hide (H) | `self._btn_hide` | 271 |
| Invert (I) | `self._btn_invert` | 278 |
| Undo (Ctrl+Z) | **ローカル変数 `btn_undo`** | 291 |
| Reset (R) | **ローカル変数 `btn_reset`** | 297 |
| Create Tree | `self._btn_create_tree` | 308 |

Undo / Reset に属性が無いことが、「グループごと無効化する」決定（§1.2）の直接の理由である。

グループの QSS（`:315-329`）には `QToolButton:disabled { color: #555; border-color: #444; }`
が既にある。3 つのモード開始ボタン（Start / Set Center / Identify）は、祖先の `:disabled`
では背景色を上書きできないため自前で `_DISABLED_QSS`（`:93`）を持っている。
→ **見た目の手当ては要らない。** 既に無効状態の絵は定義済みである。

### 2.6 ショートカットはボタンを経由しない（本書の肝）

`MistApp.keyPressEvent`（`main.py:2044`）の構造:

| 行 | 内容 |
|---|---|
| 2045-2060 | `Esc`（ピックモードと Edit を畳む）。ここで `return` |
| 2063-2065 | オートリピートは無視 |
| 2068-2071 | `Ctrl+Z` → `_on_clip_undo()` を**直接呼ぶ** |
| 2074-2095 | 修飾キー無しのとき `Space` → `_btn_polygon.click()`、`H` → `_on_hide_selected()`、`I` → `_on_invert_selection()`、`D` → `_on_clear_selection()`、`R` → `_on_clip_reset()` |

**`Space` だけがボタン経由**で、残りの 5 つはスロット直呼びである。
`CLAUDE.md:1926-1930` も「`H`/`D` は対象スロット自身の `if not self._selected: return`
に依存しており、`keyPressEvent` に追加のチェックは不要」と書いている——
**その前提が Edit モードで崩れる**（`I` と `R` にはそのガードが無い）。

### 2.7 下部バーにフォーカスがあっても、キーは上まで届く

`RangeSlider.keyPressEvent`（`ui/height_clip_bar.py:164-186`）は、
`Esc` と知らないキーを `event.ignore()` で上へ流す（`:167`・`:184`）。
バーは `Qt.StrongFocus` なので、Edit 中はハンドルを掴んだ時点でフォーカスが乗る。
→ **Edit 中に `H` を押すと `MistApp.keyPressEvent` にちゃんと届く。**
「バーが食べているから大丈夫」ではない。

### 2.8 Edit 中に選べるのは帯の中だけ

`selectable_indices` は `_update_visible_indices`（`core/tree_store.py:863-905`）で
`clip_mask` → `height_range` の順に絞ってから作られる（`:885-887`・`:893`）。
Edit は `height_range` を触らない（`main.py:1831` のコメント「store は触らない」）。

→ **Apply 済みの帯がある状態で Edit に入ると、暗く見えている帯の外の点は
ポリゴンで囲んでも 1 点も選択されない。** 選択が「見えたとおり」にならない。

### 2.9 プール構成が変わる操作は、もう手当て済み

`_refresh_view_bounds`（`main.py:683`）の先頭が `panel.cancel_height_edit()`（`:694`）。
ロード・アンロード・インポート・プロジェクトを開く / 閉じる、
および「未分類に戻す」（`_on_tree_unassign_requested:1730` → `_after_load_change:1356`）は
すべてここを通る。→ **本書が足すべきなのは選択・クリップ操作の側だけ**である。

### 2.10 ピックモードと Edit は排他になっていない

`PointCloudScene.is_pick_mode_active`（`ui/scene.py:665`）は
ポリゴン / 中心ピック / 所属ピックの 3 つを見る読み取り専用プロパティで、
`_on_view_preset` と `_on_zoom_fit`（`main.py:2030`・`:2036`）だけが使っている。
**Height Clip の Edit は、開始時も終了時もこれを見ていない。**

3 つのモード開始ボタンは互いに排他（`_set_mode_buttons`、`left_panel.py:579`）だが、
`Edit` ボタンはその輪の外にある。

### 2.11 Qt の実測（コンテナ、PyQt5 5.15.11 / Qt 5.15.14、`QT_QPA_PLATFORM=offscreen`）

**実機ではない。** PyQt のバージョンは `requirements.txt` の固定と一致するが、
Qt ランタイムの patch は異なりうる。挙動の有無だけを判断に使う。

| 試したこと | 結果 | 効いた判断 |
|---|---|---|
| 無効なボタンに `click()` | **発火しない** | `Space`（`_btn_polygon.click()`）はグループ無効化だけで塞がる |
| 親を `setEnabled(False)` → 子に `click()` | **発火しない** | グループ無効化はプログラム経由のクリックにも効く |
| 子を無効 → 親を無効 → 親を有効 | **子は無効のまま** | `set_hide_button_enabled(False)` の状態が Edit をまたいで保たれる。Edit を抜けても Hide が勝手に押せるようにならない |
| 親が無効な間に子へ `setEnabled(True)` | **親を戻した瞬間に有効になる** | 落とし穴。§5.5 で全経路を数える |

検証スクリプトは `claude/height_clip_selection_guard_decisions.md` §3 に置いた。

### 2.12 確認ダイアログの既存の作法

`main.py` の `QMessageBox.question` は `_on_tree_unassign_requested`（`:1743`）の 1 か所で、
`QMessageBox.Yes | QMessageBox.Cancel` ＋ 既定 `Cancel`。
本書は**ユーザーの決定に従い `Yes | No` ＋ 既定 `No`** にする（文言は英語）。
既存の日本語ダイアログは触らない。

---

## 3. UI 仕様

### 3.1 選択があるまま `Edit` / `Reset` を押したとき

```
┌─ Height Clip ────────────────────────────────┐
│  Editing the height clip will clear the      │
│  current selection (12,345 pts).             │
│                                              │
│  Continue?                                   │
│                        [ Yes ]  [ No ]       │
└──────────────────────────────────────────────┘
```

| 項目 | 仕様 |
|---|---|
| タイトル | `Height Clip` |
| 本文 | `{Editing\|Resetting} the height clip will clear the current selection ({n:,} pts).\n\nContinue?` |
| ボタン | `Yes` / `No`、既定は **`No`** |
| `Yes` | 選択を解除して進む（Edit へ入る / クリップを解除する） |
| `No` | **何も起きない。** 選択もクリップもそのまま、Edit にも入らない |
| 選択が無いとき | **ダイアログは出ない**（そのまま進む） |

- `Edit` 中の `Reset` では**出ない**——Edit 中は選択が必ず空だから（§3.4）
- `Apply` でも出ない（同じ理由）

### 3.2 Edit 中の Selection グループ

| 要素 | Edit 中 |
|---|---|
| Start / Deselect / Hide / Invert / Undo / Reset / Create Tree | **全部グレー**（グループごと無効）。見た目は既存の無効状態と同じ（§2.5） |
| `Space` / `H` / `I` / `D` / `R` / `Ctrl+Z` | **無視**。ステータス行に `Finish the height clip edit first (Apply / Cancel / Esc)` |
| `Esc` | 従来どおり（Edit を畳む）。**弾かない** |
| `←` / `→` / `Home` / `End` | 従来どおりバーのハンドルが動く。**弾かない** |
| 右パネルの eye・色・ロック・ハイライト | 従来どおり（止めない） |
| `Set Pivot` / `Identify` | 従来どおり押せる（ユーザー決定、§1.1）。拾えるのは帯の中の点だけ（§10） |
| ロード / アンロード / 未分類に戻す | 従来どおり Edit が畳まれる（§2.9） |

Edit を抜けると、グループは元の状態へ戻る——`Hide` / `Invert` / `Deselect` /
`Create Tree` は**選択が無いので無効のまま**、`Start` / `Undo` / `Reset` は押せる（§2.11 の 3 行目）。

### 3.3 状態遷移（本書で足す行だけ）

| いまの状態 | 操作 | 次の状態 | 起きること |
|---|---|---|---|
| 非 Edit・選択あり | `Edit` | 非 Edit | 警告 → `No` なら何も起きない |
| 非 Edit・選択あり | `Edit` | Edit | 警告 → `Yes` なら選択を解除、ピックモードを畳み、従来どおり Edit 開始 |
| 非 Edit・選択あり | `Reset` | 非 Edit | 警告 → `Yes` ならクリップ解除（選択は下流で解除） |
| 非 Edit・ポリゴン描画中 | `Edit` | Edit | 描きかけの頂点を捨て、Start を緑へ戻してから Edit 開始 |
| Edit | Selection の 7 ボタン | Edit | **押せない**（グレー） |
| Edit | `Space`/`H`/`I`/`D`/`R`/`Ctrl+Z` | Edit | 何も起きない。ステータス行に 1 行 |
| Edit | `Apply` / `Cancel` / `Esc` / `Reset` | 非 Edit | 従来どおり。Selection グループが戻る |

### 3.4 不変条件（新規。§4.1 で担保する）

> **Height Clip の Edit 中は、`MistApp._selected` が必ず空であり、
> `PointCloudScene.is_pick_mode_active` も必ず `False` である。**

成り立つ理由は 4 つで、1 つでも欠けると破れる。

1. 入口で選択を捨て、ピックモードを畳む（§4.2・§4.4）
2. 選択を作る 2 経路（§2.2）が両方止まる——`Invert` はボタンとキーの両方で、
   ポリゴンは「モードに入れない（Start が無効）」＋「入っているモードを畳んである」で
3. Edit 中も動く操作（eye・ロード / アンロード）は、選択を**捨てる**ことはあっても**作らない**（§2.3）
4. Edit を抜ける唯一の出口（`_end_height_edit`）は選択に触らない

この不変条件から、`Apply` の警告が不要であること（§3.1）と、
`_redraw_height_edit` の `sel` / `sel:dim` レイヤが Edit 中に空になること（§8）が出る。

---

## 4. 設計

### 4.1 ガードは 2 層。層ごとに仕事は 1 つ

| 層 | 対象 | 置き場所 |
|---|---|---|
| ウィジェット | Selection の 7 ボタン | `LeftPanel._apply_height_edit_state()` が `self._clip_group.setEnabled(not on)` する。**唯一の反映点を増やさない** |
| キーボード | `Space`/`H`/`I`/`D`/`R`/`Ctrl+Z` | `MistApp.keyPressEvent` の 1 か所。ボタンを経由しないから（§2.6） |

この 2 層で現在の入口（ボタン 7・キー 6）を全部覆う。**スロット側には足さない**——
呼び出し元はボタンとキーだけで、両方塞いだ上に 7 個の `if` を散らす理由が無い（§8）。

### 4.2 「LeftPanel が先に聞く」形（決定 4）

いまは `Edit` ボタン → `_on_height_edit_clicked()` → `_begin_height_edit()` と
**`LeftPanel` の中で完結**している。main は `sig_height_edit_toggled(True)` を
受け取るだけで、そのときには既にバーが見えている。

可否を main に決めさせるため、**シグナルで聞き、公開 API で始めてもらう**形にする。

```
[Edit ボタン] → sig_height_edit_requested  ──→ MistApp._on_height_edit_requested
                                                   ├ 選択あり → 警告 → No なら return
                                                   ├ 選択を解除 / ピックモードを畳む
                                                   └→ panel.begin_height_edit()  ← 従来の _begin_height_edit
[Reset ボタン] → sig_height_reset_requested ──→ MistApp._on_height_reset_requested
                                                   ├ 選択あり → 警告 → No なら return
                                                   └→ panel.reset_height_clip()  ← 従来の _on_height_reset_clicked
```

- **Edit の入口も出口も 1 本のまま**である。`_begin_height_edit` が
  `begin_height_edit`（公開）に、`_on_height_reset_clicked` が `reset_height_clip`（公開）に
  名前を変えるだけで、中身は変わらない。`cancel_height_edit()` と対になって読める
- 押した瞬間にバーは出ない。`_apply_height_edit_state()` は `begin_height_edit()` の
  中でしか走らないので、`No` のときは**何も起きない**
- `main` 側に `panel` が繋がっていない状態（テスト）では Edit が始まらない。
  `tests/` は `LeftPanel` を組み立てない（QApplication を立てない方針）ので実害は無い

**警告本体は `_confirm_discard_selection(action) -> bool` に分ける。**
理由は 2 つ: (1) Edit と Reset で 1 つの実装を共有する、
(2) `QMessageBox` を出さない偽物に差し替えて `tests/` から呼べるようにする（§5.4）。

### 4.3 キーボードは純粋関数 1 つ＋関所 1 つ

```python
# Height ClipのEdit中に弾くキー（修飾キー無し）。Escは入れない——Editを畳む唯一のキー操作
_HEIGHT_EDIT_BLOCKED_KEYS = frozenset({Qt.Key_Space, Qt.Key_H, Qt.Key_I, Qt.Key_D, Qt.Key_R})
_HEIGHT_EDIT_BLOCKED_MSG = "Finish the height clip edit first (Apply / Cancel / Esc)"


def _is_blocked_during_height_edit(key: int, modifiers) -> bool:
    """Height ClipのEdit中に無視すべきキーか（keyPressEventから呼ぶ純粋関数、§4.3）。

    Escは対象外（Editを畳む）。←/→/Home/Endも対象外（下部バーのハンドル操作）。
    """
    if modifiers == Qt.NoModifier:
        return key in _HEIGHT_EDIT_BLOCKED_KEYS
    if modifiers == Qt.ControlModifier:
        return key == Qt.Key_Z
    return False
```

関所は `keyPressEvent` の**オートリピート判定の直後**（`main.py:2065` の次）に置く。
`Esc` より後、`Ctrl+Z` より前——この位置でないと `Esc` が弾かれるか、`Ctrl+Z` が漏れる。

```python
        # Height ClipのEdit中はSelectionグループのショートカットを弾く（§4.3）。
        # ボタンはグループごと無効化してあるが、H/I/D/Rはボタンを経由しないのでここが唯一の関所
        if self.panel.is_height_editing and _is_blocked_during_height_edit(
                event.key(), event.modifiers()):
            self.panel.set_status(_HEIGHT_EDIT_BLOCKED_MSG)
            event.accept()
            return
```

`LeftPanel.is_height_editing`（読み取り専用プロパティ）を新設する。
`main` から `panel._height_edit` を直接読まないのは、`scene.is_pick_mode_active`
（`ui/scene.py:665`）と同じ作法である。

### 4.4 ピックモードの後始末を共通化する

同じ並びが既に 2 か所ある（`main.py:2046-2051` の Esc、`:492-500` の Close Project）。
Edit 開始で 3 か所目になるので、先に 1 つへまとめる。

```python
    def _cancel_pick_modes(self):
        """進行中のピックモード（ポリゴン/回転中心/所属）を畳む。何も動いていなくても安全（冪等）。

        Esc・Close Project・Height ClipのEdit開始で共有する後始末（§4.4）。
        Identifyのハイライト解除（_identify_active）はEsc固有なのでここには入れない。
        """
        self.scene.cancel_polygon_selection()
        self.scene.cancel_center_pick_mode()
        self.scene.cancel_identify_mode()
        self.scene.hide_pick_label()
        self.panel.reset_polygon_button()
        self.panel.reset_center_pick_button()
        self.panel.reset_identify_button()
```

- `cancel_polygon_selection()` はモード中だけ `on_selection_cancelled` →
  `panel.reset_polygon_button()` を呼ぶ（`ui/scene.py:735-741`）。
  ここで明示的にもう一度呼ぶのは**モードに入っていなかったとき**のためで、
  二重に呼んでも見た目が緑へ戻るだけ（`left_panel.py:597`）
- Esc 側はこの 1 行に置き換える。`reset_polygon_button()` が増えるが、上記のとおり無害
- Close Project 側もこの 1 行に置き換える。`hide_height_clip_preview()`（`:497`）と
  `cancel_height_edit()`（`:502`）は**ピックモードではない**ので残す

### 4.5 `Yes` のあと再描画しない理由

選択を捨てたら赤い点を消さないといけないが、`_on_height_edit_requested` では
`_redraw()` を呼ばない。直後の `begin_height_edit()` が**必ず**再描画を通るからである。

| 分岐 | 通る道 |
|---|---|
| 正常に Edit へ入る | `toggled(True)` → `_on_height_edit_toggled` → `self._redraw()`（`main.py:1840`） |
| 表示中 0 点で入れない | `panel.cancel_height_edit()`（`:1824`）→ `_end_height_edit(restore=True)` → `toggled(False)` → `self._redraw()`（`:1819`） |

2 本しか無く、両方が `_redraw()` を通る。**ここで先に描くと、大きい点群で
2 回描くことになる**（Edit 入場は `_draw_cache.clear()` 済みで、全プールの
gather と GPU アップロードが走る）。手動確認 §7-4 がこの判断の受け入れ条件である。

---

## 5. ファイル別の変更

### 5.1 `ui/left_panel.py`

1. **シグナルを 2 つ足す**（`:142` の隣）:
   ```python
   sig_height_edit_requested  = pyqtSignal()   # Editボタンが押された（可否はmainが決める、§4.2）
   sig_height_reset_requested = pyqtSignal()   # Resetボタンが押された（同上）
   ```
2. `_make_clip_group()`（`:229`）: `group = QWidget()` の直後に
   `self._clip_group = group` を足す。**他は 1 行も変えない**
3. `_make_height_clip_group()`（`:409`）: `_btn_height_reset.clicked` の接続先（`:446`）を
   `self._on_height_reset_clicked` から `self.sig_height_reset_requested.emit` に変える。
   `_btn_height_edit.clicked`（`:440`）は `_on_height_edit_clicked` のまま
4. `_apply_height_edit_state()`（`:470`）に **1 行足す**（唯一の反映点を増やさない）:
   ```python
       self._clip_group.setEnabled(not on)   # Edit中はSelectionグループごと無効（§4.1）
   ```
   ※ `_make_clip_group()` は `_make_height_clip_group()` より先に呼ばれる
   （`_setup_ui`、`:212` と `:217`）ので、この時点で `_clip_group` は存在する。
   順番を入れ替えると `AttributeError` で**起動時に落ちる**（黙って壊れない）
5. `_on_height_edit_clicked()`（`:487`）を、可否を聞く形に変える:
   ```python
   def _on_height_edit_clicked(self):
       """Editボタン押下。始めてよいかはmainが決める（選択中の警告、§4.2）。"""
       if self._height_edit:
           self.cancel_height_edit()   # Edit中はボタンが無効なので到達しないが、従来の分岐を残す
           return
       self.sig_height_edit_requested.emit()
   ```
6. `_begin_height_edit()`（`:493`）を **`begin_height_edit()` へ改名**（公開 API）。
   中身は変えない。docstring に「Editモードを開始する唯一の入口。
   `MistApp._on_height_edit_requested` が呼ぶ」を書く
7. `_on_height_reset_clicked()`（`:521`）を **`reset_height_clip()` へ改名**（公開 API）。
   中身は変えない。docstring に「高さクリップを解除する唯一の入口。
   `MistApp._on_height_reset_requested` が呼ぶ」を書く
8. **読み取り専用プロパティを足す**（`height_clip_bar` プロパティの隣）:
   ```python
   @property
   def is_height_editing(self) -> bool:
       """Height ClipのEditモード中か（main.keyPressEventが見る、§4.3）。"""
       return self._height_edit
   ```
9. ファイル冒頭の docstring: `関数一覧` に `begin_height_edit` / `reset_height_clip` /
   `is_height_editing` を足し、`_on_height_reset_clicked` の行を消す。
   `[シグナル]` に 2 つ足す。先頭の要約（`:4-9`）に
   「Edit 中は Selection グループごと無効になる」を 1 行足す

### 5.2 `main.py`

1. **モジュール定数と純粋関数**を足す（`:175` の `_EMPTY_XYZ` の下）: §4.3 の
   `_HEIGHT_EDIT_BLOCKED_KEYS` / `_HEIGHT_EDIT_BLOCKED_MSG` / `_is_blocked_during_height_edit`
2. `_setup_ui`（`:238`）の配線に 2 本足す（`:316` の隣）:
   ```python
   p.sig_height_edit_requested.connect(self._on_height_edit_requested)
   p.sig_height_reset_requested.connect(self._on_height_reset_requested)
   ```
3. **`_cancel_pick_modes()` を足す**（§4.4）。`_close_current_project`（`:438`）の
   `:492-500` と `keyPressEvent` の `:2046-2051` を、この呼び出し 1 行に置き換える
   （`hide_height_clip_preview()` / `cancel_height_edit()` / `_identify_active` の
   後始末は**残す**）
4. **`_confirm_discard_selection(action)` を足す**（`_selection_count` の隣、`:210` 付近）:
   ```python
   def _confirm_discard_selection(self, action: str) -> bool:
       """選択中なら「解除して続けてよいか」を尋ねる。選択が無ければ何も聞かずにTrue（§3.1）。

       `action` は文面に入る動詞句（"Editing" / "Resetting"）。**解除そのものはしない**——
       Edit側は呼び出し元が、Reset側は下流の`_on_height_range_reset`が捨てる（§1.2）。
       テストから差し替えられるよう、ダイアログはこのメソッドに閉じ込めてある（§4.2）。
       """
       if not self._selected:
           return True
       n = self._selection_count()
       answer = QMessageBox.question(
           self, "Height Clip",
           f"{action} the height clip will clear the current selection "
           f"({n:,} pts).\n\nContinue?",
           QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
       )
       return answer == QMessageBox.Yes
   ```
5. **スロットを 2 つ足す**（`_on_height_edit_toggled`（`:1800`）の直前）:
   ```python
   def _on_height_edit_requested(self):
       """Editボタンが押された。進めてよければpanel.begin_height_edit()を呼ぶ（§4.2）。"""
       if not self._confirm_discard_selection("Editing"):
           return
       self._cancel_pick_modes()          # 描きかけのポリゴンごとEditに入らせない（§4.4）
       self._selected = {}
       self.panel.set_hide_button_enabled(False)
       # ここでは再描画しない。begin_height_editが、成功時はtoggled(True)→_redraw()、
       # 表示中0点で入れなかったときもcancel→toggled(False)→_redraw()を必ず通る（§4.5）
       self.panel.begin_height_edit()

   def _on_height_reset_requested(self):
       """Resetボタンが押された。選択の解除は下流の_on_height_range_resetが行う（§1.2）。"""
       if not self._confirm_discard_selection("Resetting"):
           return
       self.panel.reset_height_clip()
   ```
6. `keyPressEvent`（`:2044`）: §4.3 の関所を `:2065` の直後に入れる
7. ファイル冒頭の docstring の関数一覧を更新する
   （`_cancel_pick_modes` / `_confirm_discard_selection` / `_on_height_edit_requested` /
   `_on_height_reset_requested` の 4 つを追加、`keyPressEvent` の説明に
   「Edit 中は Selection のショートカットを弾く」を 1 行）

**触らないもの**: `_redraw` / `_redraw_height_edit` / `_on_height_edit_toggled` /
`_on_height_range_changed` / `_on_height_range_reset` / `_on_height_range_preview` /
`_on_height_range_committed` / `_on_height_interaction_toggled`。
描画も store も、本書では 1 行も変わらない。

### 5.3 巻き添えの確認（変更は無いが、読んで確かめること）

| 箇所 | 確かめること |
|---|---|
| `_on_height_range_reset`（`:1790`） | `self._selected = {}` を**残す**（Reset 側の解除はここが本体、§1.2） |
| `_on_height_range_changed`（`:1780`） | 同上。Edit 中は空なので実質 no-op になるが消さない |
| `_on_invert_selection`（`:1596`） | `if not self._selected: return` を**足さない**（Invert は空からでも使う正当な操作。Edit 中だけ止めたいので §4.3 の関所で止める） |

### 5.4 `tests/`

QApplication を立てない既存方針を守る。`tests/test_scene_flush.py` の
「偽 self に `MistApp` のメソッドを束ねて呼ぶ」手口をそのまま使う。

**`tests/test_height_edit_guard.py`（新規）**

| # | ケース |
|---|---|
| 1 | `_is_blocked_during_height_edit` の真理値表: `Space`/`H`/`I`/`D`/`R` ＋ `NoModifier` → `True`。`Ctrl+Z` → `True`。修飾なしの `Z` → `False`。`Esc` → `False`。`Left`/`Right`/`Home`/`End` → `False`。`Shift+H` → `False`。`Ctrl+R` → `False` |
| 2 | `MistApp.keyPressEvent` を偽 self に束ねて `H`: `is_height_editing=True` なら `_on_hide_selected` が**呼ばれず**、`set_status` に `_HEIGHT_EDIT_BLOCKED_MSG` が入り、`event.accept()` が呼ばれる。`False` なら `_on_hide_selected` が 1 回呼ばれる。`I`/`D`/`R`/`Ctrl+Z` も同様 |
| 3 | `_on_height_edit_requested`（偽 self、`_confirm_discard_selection` を差し替え）: (a) 選択なし → 確認を呼ばず `begin_height_edit` が 1 回 (b) 選択あり＋`False` → `begin_height_edit` が呼ばれず `_selected` が**残る** (c) 選択あり＋`True` → `_selected == {}`、`set_hide_button_enabled(False)`、`_cancel_pick_modes` が呼ばれ、`begin_height_edit` が 1 回 |
| 4 | `_on_height_reset_requested`: `False` なら `reset_height_clip` が呼ばれない。`True` なら 1 回呼ばれ、`_selected` は**このメソッドでは触られない**（下流が捨てる） |

- ケース 2 で試すのは**弾かれるキーだけ**にする。弾かれないキーは
  `super().keyPressEvent(event)` へ落ち、偽 self では `super()` が `TypeError` になる
  （`Esc` も同じ理由で単体テストしない。§7-9 の手動確認で見る）
- 偽イベントは `key()` / `modifiers()` / `isAutoRepeat()` / `accept()` を持つだけの
  ダミークラスでよい（`QKeyEvent` を作らない）

### 5.5 落とし穴（実装時に必ず確認すること）

1. **`_clip_group` の生成順。** `_make_clip_group()` が `_make_height_clip_group()` より
   先に呼ばれていること（§5.1-4）。逆にすると起動時に `AttributeError`。
2. **グループが無効な間の `setEnabled(True)`。** §2.11 の 4 行目のとおり、
   Edit 中に子へ `True` を書くと **Edit を抜けた瞬間に有効になる**。
   Edit 中に走りうる経路を数えると:
   - `True` を渡しうる呼び出し元は 2 つだけ——`_on_polygon_selected`（`main.py:1580`）と
     `_on_invert_selection`（`:1613`。どちらも `len(self._selected) > 0`）。
     前者は §3.4 の不変条件で発火せず、後者はボタンとキーの両方で止めてある。
     残る 11 か所は全部 `False` を渡している
   - `_set_mode_buttons(None)`（`left_panel.py:579`）は `_btn_polygon.setEnabled(True)` を
     書く。`reset_center_pick_button` / `reset_identify_button` 経由で Edit 中にも走りうるが、
     ピックが終わった後の `Start` は**本来有効であるべき**なので結果は正しい
   → **現状のどの組み合わせでも破れない。** ただし将来 `set_hide_button_enabled(True)` の
   呼び出し元が増えたら、ここが最初に壊れる。
3. **`Esc` を弾かないこと。** `_HEIGHT_EDIT_BLOCKED_KEYS` に `Key_Escape` を入れると
   Edit から出られなくなる（バーの Cancel は残るが、`CLAUDE.md:1512` の
   「Esc で必ず抜けられる」が壊れる）。
4. **`Ctrl+Z` の判定を `NoModifier` の枝に入れない。** `Z` 単独は弾かない（§5.4 ケース 1）。
5. **改名の取りこぼし。** `_begin_height_edit` / `_on_height_reset_clicked` は
   `ui/left_panel.py` の中からしか呼ばれていない（`main.py` からの参照は無い。要確認）。
   改名後に `python -c "import ui.left_panel"` と `grep -rn "_begin_height_edit\|_on_height_reset_clicked"` で 0 件を確かめる。

### 5.6 `CLAUDE.md`

| 箇所 | 直すこと |
|---|---|
| `:149-158`（`left_panel.py` の "Selection & Clip" グループ） | 「Height Clip の Edit 中はグループごと `setEnabled(False)` になる（`_apply_height_edit_state` が `self._clip_group` を切る）」を追記 |
| `:159-173`（同・"Height Clip" グループ） | `Edit` / `Reset` は押されたら `sig_height_edit_requested` / `sig_height_reset_requested` を出すだけで、可否は `MistApp` が決める。開始 / 解除の実体は公開 API `begin_height_edit()` / `reset_height_clip()` になったことを追記 |
| `### Selection flow (polygon clip)`（`:1151-`） | 手順 1 のガード（`has_loaded_pools()`）の隣に「Height Clip の Edit 中は Start ボタンも `Space` も塞がっているので、Edit 中にポリゴン選択は始まらない。Edit に入る時点で進行中のピックモードは畳まれる（`MistApp._cancel_pick_modes`）」を追記 |
| `### Height clip`（`:1396-`） | (1) 入口が `sig_height_edit_requested` → `MistApp._on_height_edit_requested` → `panel.begin_height_edit()` の 3 段になったこと (2) 選択中は英語の Yes/No で確認し、Yes なら選択を捨ててから入ること (3) §3.4 の不変条件（Edit 中は `_selected` が空・ピックモードが非アクティブ） (4) Edit 中は Selection グループが丸ごと無効なこと (5) `Reset` も Edit の外で同じ確認を出すこと。**`docs/height_clip_keep_selection_plan.md` の「Edit は選択に触れない」を覆した旨と根拠（§1.3）も 1 文**で |
| `### Keyboard`（`:1903-1934`） | 表の下の「`H`/`D` は対象スロット自身の `if not self._selected: return` に依存しており、`keyPressEvent` に追加のチェックは不要」を書き換える。**Height Clip の Edit 中だけは `keyPressEvent` が関所になる**（`Space`/`H`/`I`/`D`/`R`/`Ctrl+Z` を弾いてステータス行に出す。`Esc` と矢印キーは通す）ことと、`I`/`R` にはもともと `_selected` のガードが無いことを明記 |
| `### Camera`（`:1850` 付近、`is_pick_mode_active` の段落） | 「Height Clip の Edit 開始もピックモードを畳む」を 1 行 |

---

## 6. 実装手順

1. `ui/left_panel.py` を §5.1 の 9 項目のとおり直す。
   `python -c "import ui.left_panel"` が通り、
   `grep -rn "_begin_height_edit\|_on_height_reset_clicked"` が 0 件になること
2. `main.py` に §5.2 の 1〜4（定数・純粋関数・`_cancel_pick_modes`・
   `_confirm_discard_selection`）を足す。`_cancel_pick_modes` への置き換えを
   Esc と Close Project の 2 か所で行う。`python -c "import main"` が通ること
3. `main.py` に §5.2 の 5〜6（2 つのスロットと配線、`keyPressEvent` の関所）を入れる
4. `tests/test_height_edit_guard.py` を書く（§5.4 の 4 群）。
   `python -m pytest` が全件通ること
5. `QT_QPA_PLATFORM=offscreen` で `MistApp` が構築できること
6. §7 の手動確認
7. `CLAUDE.md` を §5.6 のとおり更新し、各ファイル冒頭の関数一覧 docstring も直す

---

## 7. 手動確認

1. **選択なしで Edit** — 警告は出ない。従来どおりバーが出る
2. **選択あり → Edit** — ダイアログの点数が、ステータス行に出ていた選択点数と**一致する**
3. **`No`** — Edit に入らない。**バーが一瞬も見えない**。赤い選択点はそのまま。
   Start も Hide も押せるまま
4. **`Yes`** — 赤い点が消え、バーが出て、Selection の 7 ボタンが全部グレーになる。
   **大きい点群（5M 点以上）で、押してからバーが出るまでが `No` 経由のときより
   目立って長くないこと**（§4.5 の判断の受け入れ条件。長いなら再描画が二重になっていないか疑う）
5. **Edit 中のボタン** — Start / Deselect / Hide / Invert / Undo / Reset / Create Tree が
   全部グレーで、クリックしても何も起きない
6. **Edit 中のショートカット** — `Space` `H` `I` `D` `R` `Ctrl+Z` を順に押す。
   何も起きず、ステータス行に `Finish the height clip edit first (Apply / Cancel / Esc)`。
   **とくに `I`（Invert）で全点が選択されないこと**（§2.2 の穴）
7. **バーにフォーカスを乗せてから `H`** — ハンドルを 1 度掴んでから押す。項目 6 と同じ結果
   （バーがキーを食べていないこと、§2.7）
8. **Edit 中の矢印キー** — `←` `→` `Home` `End` でハンドルが動く（弾かれていない）
9. **`Esc`** — Edit が畳まれ、Selection グループが戻る。
   `Hide`/`Invert`/`Deselect`/`Create Tree` は**無効のまま**（選択が無いので）、
   `Start`/`Undo`/`Reset` は押せる
10. **`Apply`** — 項目 9 と同じようにグループが戻る。クリップは適用される
11. **ポリゴン描画中に Edit** — 頂点を 2〜3 打った状態で `Edit`。黄色い線が消え、
    Start が緑に戻り、Edit に入る。**Edit 中に 3D ビューを左クリックしてもカメラが回るだけ**
    （頂点が増えない）
12. **Set Pivot / Identify 中に Edit** — ボタンの文字が `Pick point...` から戻り、Edit に入る
13. **Edit の外から Reset（選択あり）** — 同じ警告。`No` でクリップも選択もそのまま。
    `Yes` でクリップが解除され、`Range: off` になり、選択も消える
14. **Edit 中に Reset** — 警告は出ない（選択が 0）。従来どおり解除されて Edit も畳まれる
15. **Edit 中の eye** — 右パネルの eye を切る。従来どおり描画が追従する（止めていない）
16. **Edit 中にロード / アンロード** — 従来どおり Edit が畳まれ、Selection グループが戻る
17. **Close Project** — Edit 中・ポリゴン描画中のどちらから閉じても、バー・板・
    描きかけの線が残らない（`_cancel_pick_modes` への置き換えで壊れていないこと）
18. **Edit → Apply → 選択** — Apply 後に `Start`（または `Space`）でポリゴン選択ができ、
    Hide まで通る（グループの再有効化が効いていること）

---

## 8. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| ボタンを 1 つずつ `setEnabled(False)` する | `Undo` / `Reset` は属性が無い（`left_panel.py:291`/`:297`）ので属性を 2 つ足すことになり、無効化の判断が 7 か所へ散る。グループごとなら 1 行で、既存の唯一の反映点に乗る |
| Edit 中も選択操作を許し、押したら警告を出す | ユーザーの決定（「できないようにしたい」）に反する。出口と分岐が増えるだけで、できることは変わらない |
| Edit 中も選択させ、帯の外も選べるようにする | `selectable_indices` を Edit 用に作り直す＝ `TreeStore` の意味を変えることになる。「Apply の瞬間に、帯の外で選んだ点をどうするか」が決まらない。`height_clip_bottom_bar_plan.md` §8 の「Edit は描画だけの状態」という決定を壊す |
| 黙って選択を解除する（警告なし） | いまの挙動そのもので、報告された問題そのもの |
| 警告に「次回から表示しない」を付ける | `QSettings` を 1 か所も使っていない（`claude/ui_english_labels_decisions.md` §2）ので保存先が無い。セッション内だけのフラグは「なぜ出なくなったのか」が分からなくなる |
| 各スロット（`_on_hide_selected` など 7 個）にガードを置く | 同じ条件が 7 か所へ散る。呼び出し元はボタンとキーだけで、ボタンは無効化済み＝キーの関所 1 つで覆える（§4.1） |
| `QShortcut` / `QAction` に移して `setEnabled` で管理する | `keyPressEvent` が全キーを持つ現構造（`CLAUDE.md:1905`）を壊す。`Space` がフォーカスされたボタンに吸われる問題（`left_panel.py:244-246` のコメント）も再燃する |
| Edit 開始でピックモードを畳まず、Edit 中はピックを無視する | `ui/scene.py` に「Edit 中か」を知らせる必要が出る。シーンは Height Clip の状態を知らないまま保つ（`scene.py` は板の描画しか知らない） |
| `_redraw_height_edit` の `sel` / `sel:dim` の分岐を消す | 不変条件（§3.4）が将来破れたとき、「間違った絵」ではなく「何も出ない」になる。20 行の節約のために検出可能性を下げない |
| `Reset` で選択を解除しないようにする | ユーザーの決定で却下（`docs/height_clip_keep_selection_plan.md` の領域）。帯が広がるだけなので選択は生きたままでよい、という理屈は成り立つ。§10 に残す |
| `Set Pivot` / `Identify` も Edit 中は止める | ユーザーの決定で却下。ただし帯の外の点を拾えない問題は残る（§10） |
| 警告を `_on_height_edit_toggled(True)` の先頭で出す（推奨案だった） | ユーザーの決定で却下。変更は小さいが、ダイアログの後ろに下部バーが一瞬見える |
| `LeftPanel` に「可否を返すコールバック」を持たせる（`panel.set_edit_guard(fn)`） | シグナル＋公開 API のほうが、パネル→main はシグナル・main→パネルは公開 API という既存の向きに揃う |

---

## 9. やらないこと

- **描画の変更**。`_redraw_height_edit` も `dim_color` も板も一切触らない
- **`core/` の変更**。`selectable_indices` / `visible_indices` の意味は変えない
- **`Set Pivot` / `Identify` の Edit 中の挙動**（§1.1 の決定。§10 に残す）
- **`docs/height_clip_keep_selection_plan.md` の実装**。本書を入れると、
  Apply の時点で選択は必ず空になるため、**あちらは事実上不要になる**
  （残るのは Reset 経路だけで、そこは本書の警告で塞がる）。
  それでも実装するなら本書の**後**に、対象を Reset 経路に絞って書き直すこと
- **`docs/ui_english_labels_plan.md` の実装**。本書は新規文言だけ英語で書く。
  既存の日本語ダイアログ（`QMessageBox.warning(self, "警告", ...)` など）はそのまま

---

## 10. 持ち越し

- **Edit 中の `Identify` / `Set Pivot` は帯の中の点しか拾えない。**
  `_pick_nearest_visible`（`main.py:1894`）が `view_state["visible_indices"]` を見ているため
  （`:1912`）。暗く出ている点をクリックしても「近くに点が見つかりません」になる。
  直すなら Edit 中だけ `visible_indices_ignoring_height()` を候補にする経路を足すことになるが、
  拾った点が帯の外だったときに Identify が何を言うべきか（「帯の外」と出すのか）を先に決める必要がある
- **無効化されたボタンの見た目。** グループ QSS の `:disabled`（`left_panel.py:328`）は
  文字色と枠色だけを変え、背景（`#2d2d2d`）は変わらない。Edit 中だと分かりにくいようなら、
  `_DISABLED_QSS` 相当の背景指定をグループ QSS に足す
- **`Reset` が選択を捨てること自体の是非**（§8 の該当行）。帯が広がるだけなので、
  本当は捨てなくてよい可能性がある
- **`_on_invert_selection` に `if not self._selected:` のガードが無いこと。**
  Edit 中は本書で塞がるが、Edit の外では「選択 0 で `I` → 全点選択」が今後も起きる。
  仕様として正しいかは別途
- **`Set Center` / `Set Pivot` の表示名の不統一**（`left_panel.py:384` / `:617`）。
  `docs/ui_english_labels_plan.md` §13 の持ち越しのまま

---

## 11. 実装プロンプト（そのまま貼れる）

**モデル: Sonnet / Effort: 高 / ローカル実行（GUI 確認が要る）**

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール、dev_20260904）で、
Height Clip と選択操作を排他にする。仕様は docs/height_clip_selection_guard_plan.md。
§番号を根拠として引くこと。

# 目的（3つの穴を塞ぐ）
1. 選択したまま Height Clip の Edit / Reset を押すと、黙って選択が捨てられる
   （main.py:1782 / :1792）。警告を出し、進むときだけ解除する
2. Edit 中にポリゴン選択ができてしまう。しかも selectable_indices は height_range
   適用後なので、暗く見えている帯の外の点は囲んでも選べない（§2.8）
3. ポリゴン描画の途中でも Edit を押せて、モードが畳まれない（§2.10）

# 決定事項（動かさない）
- Edit 中は Selection グループ（Start/Deselect/Hide/Invert/Undo/Reset/Create Tree）を
  **グループごと** setEnabled(False) にする。ボタン1つずつ無効化しない（§1.2、§8）
- ショートカット Space/H/I/D/R/Ctrl+Z は MistApp.keyPressEvent の1か所だけで弾き、
  ステータス行に "Finish the height clip edit first (Apply / Cancel / Esc)" を出す。
  各スロット側にガードを足さない（§4.1、§4.3、§8）
- Esc は弾かない（Edit を畳む唯一のキー）。←/→/Home/End も弾かない（バーの操作）（§5.5）
- 警告は LeftPanel が main に聞く形にする。Edit ボタン → sig_height_edit_requested、
  Reset ボタン → sig_height_reset_requested。main が可否を決めて、公開API
  panel.begin_height_edit() / panel.reset_height_clip() を呼ぶ。
  _begin_height_edit と _on_height_reset_clicked は改名するだけで中身は変えない（§4.2、§5.1）
- ダイアログは英語、QMessageBox.Yes | QMessageBox.No、既定は No。文面は §3.1 のとおり
- 選択の解除は Edit 側だけ呼び出し元で行う。Reset 側は下流の _on_height_range_reset
  （main.py:1792）に任せ、二重に書かない（§1.2）
- Yes のあとに _redraw() を呼ばない。begin_height_edit が成功時も失敗時も必ず
  _redraw() を通る（§4.5）。ここで描くと大きい点群で2回描くことになる
- Edit 開始時に進行中のピックモードを畳む。Esc と Close Project にある同じ並びを
  MistApp._cancel_pick_modes() へ共通化し、3か所で使う（§4.4）。
  hide_height_clip_preview / cancel_height_edit / _identify_active の後始末はそこへ入れない
- 描画は1行も変えない。_redraw / _redraw_height_edit / _on_height_edit_toggled /
  core/ / ui/scene.py / ui/height_clip_bar.py は触らない（§9）
- _redraw_height_edit の sel / sel:dim の分岐は消さない（§8）
- _on_invert_selection に `if not self._selected: return` を足さない（§5.3）

# 作業（§6 の順に）
1. ui/left_panel.py を §5.1 の9項目のとおり直す。python -c "import ui.left_panel" が通り、
   grep -rn "_begin_height_edit\|_on_height_reset_clicked" が0件になること
2. main.py に §5.2 の 1〜4（定数・純粋関数 _is_blocked_during_height_edit・
   _cancel_pick_modes・_confirm_discard_selection）を足し、Esc（:2046-2051）と
   _close_current_project（:492-500）を _cancel_pick_modes() 1行に置き換える
3. main.py に §5.2 の 5〜6（_on_height_edit_requested / _on_height_reset_requested と
   配線、keyPressEvent の関所）を入れる。関所はオートリピート判定の直後、Ctrl+Z の前
4. tests/test_height_edit_guard.py を新規に書く（§5.4 の4群）。
   偽 self に MistApp のメソッドを束ねる手口は tests/test_scene_flush.py:45-60 と同じ。
   弾かれないキーは super() に落ちてテストできないので、弾かれるキーだけ試す
5. python -m pytest が全件通ること。QT_QPA_PLATFORM=offscreen で MistApp が構築できること
6. CLAUDE.md を §5.6 の表のとおり更新する（6か所）。各ファイル冒頭の関数一覧 docstring も

# 確認
- §7 の手動確認18項目を順に。とくに
  項目4（Yes の直後、5M点以上でバーが出るまでが二重描画になっていないか）、
  項目6（I を押しても全点選択にならない）、
  項目7（バーにフォーカスがあっても H が弾かれる）、
  項目11（描きかけのポリゴンが Edit で畳まれる）、
  項目17（Close Project で何も残らない）

# 報告
- 変えたファイルと行番号、追加したテスト名
- 手動確認の結果。項目4は点数と体感の秒数を添えて
- 手順書と違う判断をした箇所とその理由
````
