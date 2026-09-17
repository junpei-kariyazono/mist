# 高さクリップを適用しても選択状態を残す

Height Clip の **Apply / Reset** で `MistApp._selected` が丸ごと捨てられている現状を改め、
**帯（Z区間）の中に残った選択はそのまま保持する**ための計画。

結論から言うと **可能**。高さクリップはプールの行番号を一切動かさないので、選択マスクは
適用後もそのまま有効である。捨てているのは技術的な必要からではなく、
「見えない点が選択されたままになる」のを避けるための安全策（一種のショートカット）である。
本計画はその安全策を **`_selected = {}`（全捨て）から `_selected ∩ visible_indices`（絞り込み）へ**
置き換える。

- 対象: `core/selection_utils.py`（新規） / `main.py` / `tests/` / `CLAUDE.md`
- **データ構造・永続層は一切変わらない。** `core/tree_store.py` / `core/project_store.py` には触れない
- `visible_indices` の意味も、描画の仕組みも変わらない。変わるのは
  「Apply / Reset の直後に `_selected` をどう作り直すか」だけ

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 実現可否 | **可能**。高さクリップは行番号を動かさないので選択マスクは無効化されない（§2.2） |
| 帯の外へ出た選択 | **解除する**（保持しない）。Apply 後の選択は `選択 ∩ visible_indices` |
| 帯の中に残った選択 | **そのまま保持**する。マスクの中身が変わらないプールは**同じ配列オブジェクトを保つ**（§2.4） |
| Reset（クリップ解除） | 同じ絞り込みを通す。範囲が広がるだけなので実質 no-op で、選択は**全部残る** |
| Edit に入る／Cancel／Esc | **選択に触れない**（`store` を変えないので絞り込みも不要）。現状も触っていない |
| eye（表示/非表示トグル） | **今回の対象外**。従来どおり選択をリセットする（§7 に将来の余地として記載） |
| ロード／アンロード／個体作成 | **従来どおり選択を捨てる**。こちらは行番号が本当にずれるので捨てる必要がある（§2.2） |
| 絞り込みの母集合 | `visible_indices`。`selectable_indices` は使わない（ロックの意味を巻き添えで変えないため、§2.3） |
| ロジックの置き場所 | `core/selection_utils.py`（新規）。Qt にも TreeStore にも依存しない純粋関数にして `tests/` から叩く |
| ステータス表示 | 帯の外で解除された点があれば Apply のステータスに「… / 帯の外の選択 N pts を解除」と足す |

---

## 2. 現状の整理（読んで確かめた事実）

### 2.1 リセットの実体はこの 2 行だけ

```python
# main.py:1562
def _on_height_range_changed(self, z_min: float, z_max: float):
    self.store.set_height_range((z_min, z_max))
    self._selected = {}                      # ← これ
    self.panel.set_hide_button_enabled(False)
    ...

# main.py:1571
def _on_height_range_reset(self):
    self.store.set_height_range(None)
    self._selected = {}                      # ← これ
    self.panel.set_hide_button_enabled(False)
    ...
```

`sig_height_range_changed` / `sig_height_range_reset` を出すのは
`LeftPanel._on_height_apply_clicked` / `_on_height_reset_clicked` の 2 つだけなので、
**高さクリップで選択が消える経路はこの 2 本しかない**。
スライダーのドラッグ（`sig_height_range_preview`）も、Edit の開始・Cancel・Esc も
`_selected` には触れていない。

### 2.2 なぜ選択を残せるのか

`_selected` は **PoolKey → プール全長の bool マスク**（`main.py:159`）である。
つまり「プール内の何行目が選択されているか」を持つ。したがって選択が無効になるのは
**プールの行番号がずれるとき**だけで、それは次の操作に限られる:

| 操作 | 行番号がずれるか | 現状の選択の扱い |
|---|---|---|
| `load_source` / `unload_source` / `load_tree` / `unload_tree` | **ずれる**（プールが増減する） | `_after_load_change` で全捨て（`main.py:1205`、§11.5） |
| `create_tree` / `unassign_tree` | **ずれる**（プール間で行が移動し縮む） | 全捨て |
| `clip_by_indices_exclude`（Hide） | ずれない（`clip_mask` を落とすだけ） | 操作の性質上そのまま全捨て |
| **`set_height_range`（高さクリップ）** | **ずれない** | **全捨て（← 今回変える）** |
| eye トグル / ロック | ずれない | eye は全捨て、ロックは触れない |

`TreeStore.set_height_range`（`tree_store.py:790`）がやっているのは
`view_state["height_range"]` の差し替えと `_update_visible_indices()` の呼び直しだけで、
`pool_xyz` にも `clip_mask` にも触れない。`_update_visible_indices` の中の高さ絞りも

```python
idx = np.flatnonzero(mask)
if height_range is not None:
    z = xyz[idx, 2]
    idx = idx[(z >= height_range[0]) & (z <= height_range[1])]
```

と、**`visible_indices` を細らせるだけ**である（`tree_store.py:819-826`）。
選択マスクの添字体系はそのまま生きている。

### 2.3 そのまま全部残すと壊れるもの（＝絞り込みが必要な理由）

いま暗黙に成り立っている不変条件がある。本計画ではこれを **不変条件S** と呼ぶ:

> **不変条件S: 選択されている点は、必ず画面に描かれている。**

ポリゴン選択の母集合が `selectable_indices`（＝可視かつロック解除のみ、`main.py:1327`）であり、
表示状態が変わる操作がすべて選択を捨てているため、いまは自動的に成立している。
`_selected = {}` を単に消すとこれが破れ、次の 3 つが壊れる:

| 箇所 | 壊れ方 |
|---|---|
| `_on_hide_selected`（`main.py:1369`） | `clip_by_indices_exclude(self._selected_as_indices())` が**画面に見えていない点まで** `clip_mask` から落とす。高さクリップを解除した瞬間に「なぜか消えている点」が現れる |
| `_on_create_tree`（`main.py:1408`） | 帯の外の点まで個体に取り込まれる。しかも `create_tree` は保存まで自動で走るので、**気づかないままディスクに書かれる** |
| `_on_invert_selection`（`main.py:1380`） | 母集合が `selectable_indices`（高さ絞り込み済み）なので、帯の外の選択は反転の瞬間に黙って消える。「保持されていたのに Invert を挟むと消えた」という説明できない挙動になる |

一方 `_redraw`（`main.py:851`）は `hit = sel_mask[indices]` と可視行だけを見るので、
帯の外の選択が残っていても**描画は破綻しない**。つまり画面上は何の警告も出ないまま
上の 3 つだけが静かに壊れる。これが「全部残す」を採らない理由である（§5）。

なお絞り込みの母集合に `selectable_indices` ではなく `visible_indices` を使うのは、
**ロックの意味を巻き添えで変えないため**。いまロックは「新しく選択できなくする」だけで、
ロック前からあった選択は消さない（`_on_source_lock_changed` は `_selected` に触れない、
`main.py:1464`）。母集合を `selectable_indices` にすると、高さクリップを 1 回かけるたびに
ロック済みプールの既存選択まで落ちてしまい、今回の変更と無関係な仕様変更が混ざる。

### 2.4 描画キャッシュ（不変条件V）との関係

`MistApp._draw_cache` は `(indices, sel_mask, pts, sel_pts)` を持ち、
`c[0] is indices and c[1] is sel_mask` の **オブジェクト同一性**でヒットを判定する
（`main.py:880`、`CLAUDE.md` の Invariant V）。したがって絞り込み関数は:

- 中身が変わるときは**必ず新しい配列を作る**（`mask[...] = ...` の in-place 書き換えは禁止）
- 中身が変わらないときは**元のオブジェクトをそのまま返す**（無駄な gather コピーを誘発しない）

の両方を守る必要がある。§4.1 の実装はこれを明示的に扱う。

---

## 3. 仕様

### 3.1 不変条件S を保ったまま選択を残す

Apply の直後に、選択マスクを **いま描かれている点**で絞り込む:

```
new_selected[key] = selected[key] ∧ (visible_indices[key] に入っている行)
```

- 結果が空になったプールは辞書から落とす（「Trueが1つ以上あるマスクだけ格納する」既存の不変条件を守る）
- 全プールで空になれば `_selected == {}` となり、従来どおり「選択なし」に戻る
- `set_hide_button_enabled(len(self._selected) > 0)` で非表示／個体作成／選択解除ボタンの
  有効・無効が自動的に追従する

### 3.2 状態遷移

| 操作 | `visible_indices` | 選択の扱い |
|---|---|---|
| Edit を押す | 変わらない | **不変**（`_on_height_edit_toggled` は `store` を触らない） |
| スライダーをドラッグ | 変わらない（プレビュー平面が動くだけ） | **不変** |
| **Apply** | 狭まる | **帯の中の選択だけ残す**。落ちた点数をステータスに出す |
| **Reset** | 広がる | **全部残る**（絞り込みは通すが no-op） |
| Cancel / Esc | 変わらない | **不変** |
| `set_height_clip_enabled(False)`（全アンロード） | — | `_after_load_change` が先に全捨てする（従来どおり） |
| Close Project | — | `_selected = {}`（従来どおり、`main.py:451`） |
| eye トグル | 変わる | **全捨て（従来どおり）**。今回は変えない |

Reset でも絞り込みを通すのは、「表示範囲が動いたら必ず同じ 1 本の関数を通す」という形に
しておくためである。範囲が広がるだけなので落ちる点は無く、コストはプールごとに
`mask[idx]` を 1 回取る程度で無視できる。

### 3.3 ステータス表示

```
高さクリップを適用: Z=12.34〜28.90 (1,234,567 pts)
高さクリップを適用: Z=12.34〜28.90 (1,234,567 pts) / 帯の外の選択 8,901 pts を解除
```

落ちた点が 0 のときは追記しない。「選択が減った」ことを黙って起こさないための表示で、
ダイアログは出さない（Apply のたびに確認が出ると邪魔、§5）。

---

## 4. ファイル別の変更

### 4.1 `core/selection_utils.py`（新規）

```python
"""
selection_utils.py
==================
選択マスク（MistApp._selected）に対するGUI非依存の純粋関数
（docs/height_clip_keep_selection_plan.md）。

選択は PoolKey -> プール全長のboolマスク（True=選択中）で持つ。ここに置く関数は
QtにもTreeStoreにも依存せず、辞書を受け取って新しい辞書を返すだけなので
tests/ からそのままユニットテストできる（core/ のみをユニットテストする既存方針）。

関数一覧：
──────────────────────────────────────
prune_selection_to_visible：　選択マスクをvisible_indicesで絞り、(新しい選択, 落とした点数)を返す
"""

from __future__ import annotations

import numpy as np


def prune_selection_to_visible(
    selected: dict,
    visible: dict,
) -> tuple[dict, int]:
    """選択マスクを「いま描かれている点」だけに絞る（不変条件S）。

    selected : PoolKey -> プール全長のboolマスク（True=選択中）
    visible  : PoolKey -> 表示中の行番号配列（TreeStore.view_state["visible_indices"]）

    戻り値 (new_selected, dropped):
      new_selected : 絞り込み後の選択。Trueが1つも無いマスクは入れない
                     （空マスクを格納しないので `if not selected:` が「選択なし」になる）
      dropped      : 絞り込みで選択から外れた点数（ステータス表示用）

    **中身が変わらなかったプールは元のマスクオブジェクトをそのまま返す。**
    MistApp._draw_cache が sel_mask を `is` で判定するため、内容が同じなのに
    新しい配列を作るとgatherコピーが無駄に走る（不変条件V、
    docs/visibility_toggle_perf_plan.md §4.4(2)）。逆に中身が変わるときは必ず
    新しい配列を作る（呼び出し元のマスクをin-placeで書き換えない）。
    """
    new_selected: dict = {}
    dropped = 0
    for key, mask in selected.items():
        n_sel = int(mask.sum())
        idx = visible.get(key)
        if idx is None or len(idx) == 0:
            dropped += n_sel                 # プールごと見えていない → 全部落ちる
            continue
        hit = mask[idx]                      # 可視行のうち選択中のもの
        n_keep = int(hit.sum())
        if n_keep == 0:
            dropped += n_sel
            continue
        if n_keep == n_sel:
            new_selected[key] = mask         # 変化なし → 同じオブジェクトを保つ
            continue
        keep = np.zeros(len(mask), dtype=bool)
        keep[idx[hit]] = True
        new_selected[key] = keep
        dropped += n_sel - n_keep
    return new_selected, dropped
```

`mask[idx]`（可視行ぶんの gather）と `np.flatnonzero` 相当の scatter しか使わないので、
コストは `_redraw` が毎回やっている `sel_mask[indices]` と同程度。
Apply は人間の操作速度で起きるので体感には出ない。

### 4.2 `tests/test_selection_utils.py`（新規）

| ケース | 入力 | 期待 |
|---|---|---|
| 全部が帯の中 | `selected={k: [T,T,F,F]}`, `visible={k: [0,1,2,3]}` | `dropped == 0`、`result[k] is selected[k]`（**同じオブジェクト**） |
| 一部が帯の外 | `selected={k: [T,T,T,F]}`, `visible={k: [0,1]}` | `result[k]` は `[T,T,F,F]`、`dropped == 1`、**元のマスクは `[T,T,T,F]` のまま**（in-place 書き換えをしていない） |
| 全部が帯の外 | `selected={k: [F,F,T,T]}`, `visible={k: [0,1]}` | `k` は結果の辞書に**入らない**、`dropped == 2` |
| プールごと非表示／アンロード | `visible` に `k` が無い | `k` は入らない、`dropped == 選択数` |
| `visible[k]` が空配列 | `visible={k: np.array([], dtype=int)}` | `k` は入らない、`dropped == 選択数` |
| 複数プール混在 | 片方は無傷、もう片方は一部落ちる | 無傷側は同じオブジェクト、`dropped` は合算値 |
| 選択が空 | `selected={}` | `({}, 0)` |

`main.py` 側（`_prune_selection_to_visible` とステータス文言）は Qt 依存のため
既存方針どおりユニットテストは書かず、§6 の手動確認で担保する。

### 4.3 `main.py`

**import**（`main.py:125` の隣）

```python
from core.selection_utils import prune_selection_to_visible
```

**新しいヘルパー**（`_selected_as_indices` の直後、`main.py:183` あたりに置く）

```python
def _prune_selection_to_visible(self) -> int:
    """選択を「いま描かれている点」だけに絞る（不変条件S）。落とした点数を返す。

    表示範囲が狭まる操作の直後に呼ぶ。母集合に visible_indices を使い
    selectable_indices を使わないのは、ロック済みプールの既存選択の扱い
    （ロックは新規選択を止めるだけで、既存の選択は消さない）を
    この変更の巻き添えで変えないため
    （docs/height_clip_keep_selection_plan.md §2.3）。
    """
    self._selected, dropped = prune_selection_to_visible(
        self._selected, self.store.view_state["visible_indices"])
    self.panel.set_hide_button_enabled(len(self._selected) > 0)
    return dropped
```

**`_on_height_range_changed`**（`main.py:1562`）

```python
def _on_height_range_changed(self, z_min: float, z_max: float):
    self.store.set_height_range((z_min, z_max))
    # 選択は捨てない。帯の外へ出た分だけ落とす（docs/height_clip_keep_selection_plan.md §3.1）
    dropped = self._prune_selection_to_visible()
    self.scene.hide_height_clip_preview()
    self._redraw()
    n = self._visible_point_count()
    msg = f"高さクリップを適用: Z={z_min:.2f}〜{z_max:.2f} ({n:,} pts)"
    if dropped:
        msg += f" / 帯の外の選択 {dropped:,} pts を解除"
    self.panel.set_status(msg)
```

**`_on_height_range_reset`**（`main.py:1571`）

```python
def _on_height_range_reset(self):
    self.store.set_height_range(None)
    # 解除は表示範囲が広がるだけなので実質no-op。経路を1本に揃えるために通す（§3.2）
    self._prune_selection_to_visible()
    self.scene.hide_height_clip_preview()
    self._redraw()
    n = self._visible_point_count()
    self.panel.set_status(f"高さクリップを解除しました: {n:,} pts")
```

どちらも `self.panel.set_hide_button_enabled(False)` の行は**削除**する
（ヘルパーの中で選択の有無に応じて設定されるため）。

**冒頭の関数一覧コメント**（`main.py:60-100` のブロック）に 1 行追記:

```
MistApp._prune_selection_to_visible：　選択を表示中の点だけに絞る（高さクリップ適用後、
                          docs/height_clip_keep_selection_plan.md §3.1）
```

### 4.4 `CLAUDE.md`

2 か所を直す。

1. **`### Height clip`**（`CLAUDE.md:1092`〜、Apply / Reset の説明、`:1162` / `:1166` 付近）
   - Apply が `clears self._selected` ではなく
     **`prunes self._selected down to the points still in `visible_indices``** であること
   - Reset も同じ関数を通るが、範囲が広がるだけなので選択は丸ごと残ること
   - 帯の外で解除された点数が Apply のステータスに出ること

2. **ポリゴン選択フローの説明**（`CLAUDE.md:896` 付近、`self._selected` の不変条件のところ）に
   **Invariant S** を明記する:
   - 「選択されている点は必ず描かれている」こと
   - これを保つ手段が 2 つあること — 選択を作る側は母集合が `selectable_indices`、
     表示範囲が狭まる側は `core.selection_utils.prune_selection_to_visible`
   - ロード／アンロード／個体作成は**行番号がずれる**ので引き続き全捨てであり、
     絞り込みでは代用できないこと（高さクリップ・Hide とは別種の操作）
   - eye トグルは現状まだ全捨てであること（意図的な未統一。§7）

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `_selected = {}` の 2 行を消すだけ（帯の外の選択もそのまま保持） | 実装は最小だが不変条件S が破れる。Hide が見えない点を落とし、個体作成が見えない点を取り込んで**そのまま保存**する。Invert を挟むと帯の外の選択だけ黙って消え、挙動が説明できなくなる（§2.3） |
| 選択は丸ごと保持し、Hide／個体作成／選択数表示の側で `∩ visible` を取る | 帯を広げれば選択が戻るのは魅力だが、「見えないが選択中」という**画面に出ない状態**が生まれる。選択数・Hideボタンの有効判定・Invert の母集合すべてに「見えている分」という概念を足す必要があり、変更範囲も理解コストも大きい。導入するなら §7 のとおり、不可視分をUIに出す設計（例: `選択 1,234 pts（帯の外にさらに 567 pts）`）とセットでなければ成立しない |
| `TreeStore` に選択を持たせ、`set_height_range` の中で一緒に絞る | 選択はビュー層の状態であり、`TreeStore` は「何が存在し何が見えるか」だけを持つという役割分担が崩れる。永続層に触らない方針にも反する |
| 絞り込みの母集合を `selectable_indices` にする | ロック済みプールの既存選択まで落ちる。ロックの意味（新規選択を止めるだけ）を今回の変更の巻き添えで変えることになる（§2.3） |
| Apply 前に「選択が N 点減ります。よろしいですか？」の確認ダイアログ | 高さの微調整は何度も繰り返す操作なので、そのたびにモーダルが出ると使えない。ステータス表示で足りる |
| Apply 時に選択を `clip_history` のようにスタックへ積んで Undo 可能にする | 「選択の Undo」は高さクリップに限らない話で、ここだけに入れると Hide / Invert / Deselect との一貫性が無くなる。やるなら独立した機能として（§7） |

---

## 6. 手動確認

1. **基本** — ソースをロード → ポリゴンで一塊を選択（赤くなる）→ Edit → 帯を選択範囲より
   広めに取って Apply。**赤い点がそのまま残る**。ステータスに「解除」の追記は出ない
2. **帯で切る** — 選択したまま Edit → 帯を選択範囲の上半分だけに絞って Apply。
   **帯の中の赤い点だけ残り**、ステータスに「/ 帯の外の選択 N pts を解除」が出る
3. **選択が全部帯の外** — 選択範囲を完全に外す帯で Apply。赤い点が消え、
   非表示／個体作成／選択解除ボタンが**無効に戻る**
4. **Reset** — 2 の状態から Edit → Reset。クリップが解除され、**2 で残った赤い点はそのまま**
   （帯の外で落ちた分は戻らない。仕様どおり）
5. **★Hide の安全性** — 2 の状態で「非表示」を押す。**画面から消えるのは赤かった点だけ**。
   続けて Reset（クリップ解除）して、帯の外にあった点が勝手に消えていないことを確認する
   （従来は帯の外の点まで巻き込まれる恐れがあった／全捨て時代は選択自体が無かった）
6. **★個体作成の安全性** — 2 の状態で個体を作成。作られた個体の点数が
   **画面の赤い点の数と一致**し、帯の外の点を含んでいないことを Advance テーブルで確認する
7. **Invert** — 2 の状態で「選択反転」。母集合は帯の中だけなので、反転結果も帯の中に収まる。
   反転前後で赤い点が画面外に飛ばない
8. **Edit / Cancel / Esc** — 選択したまま Edit に入り、スライダーを大きく動かしてから Cancel
   （または Esc）。**選択は一切変わらない**（板が出入りするだけ）
9. **Apply の連打** — 帯を少しずつ狭めて Apply を 3 回繰り返す。そのたびに帯の外の選択だけが
   落ち、残りは保持される。選択が 0 になったらボタンが無効になる
10. **eye トグル（現状維持の確認）** — 選択したまま右パネルの eye を切り替える。
    **従来どおり選択がリセットされる**（今回は変えていない）
11. **アンロード（現状維持の確認）** — 選択したままアンロード。従来どおり選択が消える
12. **描画キャッシュ** — 高さクリップを適用していない状態で Reset を押す（＝何も変わらない）。
    画面がちらつかず、選択の赤も保たれる（マスクのオブジェクト同一性が保たれている証拠）
13. **`pytest` が通る** — `tests/test_selection_utils.py` を含め全緑

---

## 7. 将来の余地（今回はやらない）

- **eye トグル・ロック変更にも同じ絞り込みを広げる。** 挙動の一貫性という意味では次の候補。
  eye は `_on_source_visibility` / `_on_tree_visibility` / `_on_all_visible` の 3 か所で、
  いずれも `_selected = {}` を `_prune_selection_to_visible()` に置き換えるだけで済む。
  ただし eye は高さクリップより頻繁に叩かれるので、手動確認の項目は増える
- **帯の外の選択を「休眠」として保持し、帯を広げると復活させる**（§5 の 2 案目）。
  やるなら選択数表示を `1,234 pts（帯の外にさらに 567 pts）` のように二段にして、
  不可視の状態を必ず画面に出すこと
- **選択の Undo。** Hide の `clip_history` と同じ発想で `_selected` の履歴を持つ。
  高さクリップに限らず Deselect / Invert / 誤選択の取り消しに効く
- **帯の外に落ちた選択をプレビュー平面上でハイライトする**（Apply 前に「これだけ落ちます」を
  見せる）。`scene.set_layer` にもう 1 レイヤ足すだけで出せる
- **選択の保存。** いまは選択はセッション中だけの状態で、プロジェクトには残らない

---

## 8. 実装プロンプト

> `docs/height_clip_keep_selection_plan.md` に従って、高さクリップの Apply / Reset で
> 選択状態が全部消える挙動を直してください。
>
> 1. `core/selection_utils.py` を新規作成し、`prune_selection_to_visible(selected, visible)`
>    を §4.1 のとおり実装する。**中身が変わらないプールは元のマスクオブジェクトをそのまま
>    返す**こと（`MistApp._draw_cache` の `is` 判定が生きるように）。呼び出し元のマスクを
>    in-place で書き換えないこと。
> 2. `tests/test_selection_utils.py` に §4.2 の 7 ケースを実装し、`pytest` を通す。
>    「同じオブジェクトが返る」ケースは `is` で、「元のマスクが壊れていない」ケースは
>    絞り込み後に元配列の中身を検証すること。
> 3. `main.py` に `MistApp._prune_selection_to_visible()` を追加し（§4.3）、
>    `_on_height_range_changed` / `_on_height_range_reset` の `self._selected = {}` と
>    `set_hide_button_enabled(False)` をそれと置き換える。Apply のステータスには
>    落ちた点数を追記する。
> 4. `main.py` 冒頭の関数一覧コメントと `CLAUDE.md`（`### Height clip` のApply/Reset の記述、
>    およびポリゴン選択フローの `self._selected` の不変条件のところ）を §4.4 のとおり更新する。
>
> **守ること**:
> - 不変条件S「選択されている点は必ず画面に描かれている」。高さクリップ適用後も
>   `_selected` に `visible_indices` 外の行が残らないこと。
> - 不変条件V「配列は差し替える、in-place で書き換えない」。
> - 「Trueが1つ以上あるマスクだけを `_selected` に格納する」既存の不変条件。
> - `core/tree_store.py` / `core/project_store.py` には一切触れないこと。
> - eye トグル（`_on_source_visibility` / `_on_tree_visibility` / `_on_all_visible`）と
>   ロード系（`_after_load_change`）の選択リセットは**今回は変えない**こと。
