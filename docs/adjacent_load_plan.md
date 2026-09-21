# 隣接ソース・個体の一括ロード

プロジェクトパネルの行を右クリックして、**その対象と XY 平面で隣り合うソース・個体を
まとめてロードする**機能を追加するための計画とプロンプト。
`docs/autosave_plan.md` の次にあたる単独フェーズ。

## 前提

- 永続層の仕様は `docs/data_structure_v3.md`（json_version: 3）。
  **本改修でデータ構造も保存手順も一切変わらない。** 追加するのは読み取り専用の
  検索と、既存の `load_source` / `load_tree` を複数回呼ぶ UI だけである
- メモリモデル・UI 構成は `docs/data_structure.md`（v2）の §6・§11 が現在も正
- `dev_20260904` の作業ツリーで直接編集する。ブランチ・コミット・PR は人間が行う

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 隣接の判定 | **目録の bbox のみ。** 実点群（`xyz.npy`）は読まない |
| 距離の軸 | **XY 水平距離のみ。Z は完全に無視する** |
| 距離の定義 | 2 つの bbox の**水平方向の隙間のユークリッド距離**（重なっていれば 0） |
| 起点が個体のとき | **隣接個体 ＋ その個体が属するソース**（`TreeEntry.sources` のキー）を対象にする |
| 起点がソースのとき | 隣接ソース ＋ 隣接個体 |
| Apply の挙動 | **追加ロード。** 既存のロードは維持し、アンロードは一切しない |
| 検索の実行 | **同期・即時**（bbox 比較のみなのでミリ秒で終わる） |
| 再帰展開 | しない（隣の隣は追わない） |

---

## 2. この改修の要点

### 2.1 なぜ bbox のみなのか（§8.5 との関係）

`docs/data_structure.md` §8.5 は、旧 `core/distance.py`（最近傍距離テーブル）を
廃止した理由をこう書いている。未ロードのソースの点は**メモリに無い**ので、
ロード済みだけを対象にすると **結果が「今なにをロードしているか」で変わってしまい、
機能として成立しない**。

今回の隣接検索はこの罠を構造的に避ける。

- 判定材料は `revs/<rev>.json` の `bbox` だけ。**全オブジェクトについて常に存在する**
- したがって結果は**ロード状態に依存しない**。同じプロジェクト・同じ距離なら常に同じ
- `npy` を 1 バイトも読まないので、数千オブジェクトでも一瞬で終わる

代わりに **bbox は AABB なので過検出する**。斜めに伸びた個体や L 字に分布したソースでは、
実際には離れているものが隣接として出る。これは仕様として受け入れる。
一覧にチェックボックスを出して人間が外せるようにするのが、この機能の設計上の答えである。

**実点群を読んで最近傍距離を詰める処理は実装しない。** やるなら §8.5 が捨てた複雑さを
そのまま引き受けることになる（候補ソースの `xyz.npy` を都度読む）。

### 2.2 距離の定義

`d` を検知距離として、起点 A と対象 B が隣接である条件は次のとおり。

```
gap_x = max(0, B.x_min - A.x_max, A.x_min - B.x_max)
gap_y = max(0, B.y_min - A.y_max, A.y_min - B.y_max)
隣接 ⇔ hypot(gap_x, gap_y) <= d
```

- **Z は式に出てこない。** 高さがまったく違っても XY が重なれば隣接である
- `d = 0` は「bbox が接触または重なっている」に一致する
- 軸ごとに `gap <= d` を見る実装（チェビシェフ距離）に**しない**。それだと斜め方向で
  最大 `√2·d` まで拾ってしまい、UI に出す「検知距離 d m」と意味がずれる
- 膨張させるのは**起点の bbox だけ**。両方を膨張させると実効距離が `2d` になる

一覧の並び順はこの `hypot(gap_x, gap_y)` の昇順、同値は名前順とする。
QGIS の「距離で選択」と同じ感覚になり、遠いものから順に外していける。

### 2.3 個体が属するソースは距離に関係なく出す

起点が個体のとき、`TreeEntry.sources`（source_id -> そのソース由来の点数）の
キーは**距離判定を通さず必ず一覧に入れ、既定でチェック済みにする**。

境界の切り直しが目的なら、隣の木だけロードしても未分類点が見えないので作業できない。
その木が乗っている未分類プールが要る。これは幾何ではなく**所属**なので、
bbox を見る必要がない。

一覧上は「所属ソース」として距離欄に `—` を出し、隣接判定で出たものと区別する。

### 2.4 起点自身も一覧に入れる

右クリックした対象が未ロードなら、それも一覧の先頭に「起点」として出し、
既定でチェック済みにする。「隣も一緒にロード」なのだから本体が載らないのは不自然である。
既にロード済みなら他のロード済み行と同じ扱い（チェック不可・グレー表示）。

---

## 3. 影響範囲

### 3.1 `core/adjacency.py`（新規）

**GUI 非依存の純関数だけを置く。** `TreeStore` にも `ProjectStore` にも手を入れない。
`core/tree_store.py` は既に 971 行あり、これ以上太らせない。
純関数なのでヘッドレス・クラウドでもテストできる。

```python
BBox = ps.BBox  # ((x_min,y_min,z_min), (x_max,y_max,z_max))

def bbox_gap_xy(a: BBox, b: BBox) -> float:
    """2つのbboxの水平方向の隙間（ユークリッド距離）。重なっていれば0.0。Zは無視する。"""

@dataclass(frozen=True)
class AdjacentItem:
    kind: str          # "source" | "tree"
    ident: int
    gap: float | None  # 水平距離。所属ソース・起点自身はNone
    reason: str        # "origin" | "parent" | "adjacent"

def find_adjacent(meta: ps.Catalog, kind: str, ident: int,
                  distance: float) -> list[AdjacentItem]:
    """起点(kind, ident)から水平距離 distance 以内にあるソース・個体を返す（§2.2）。

    - 起点自身は reason="origin" で先頭に入る
    - 起点が個体なら、その個体が属するソースは距離に関係なく reason="parent" で入る
    - 残りは reason="adjacent"。gap昇順・同値は名前順
    - 目録のbboxのみを見る。npyは読まない（§2.1）
    """
```

`find_adjacent` は `Catalog` を受け取り `TreeStore` を受け取らない。
テストで目録を手組みできるようにするため。

### 3.2 `ui/adjacent_load_dialog.py`（新規）

`ui/export_dialog.py` と同じ作り（`QDialog` ＋ `QScrollArea` ＋ `QCheckBox` の行、
`static` な `get_selection` で結果を返す）にそろえる。見出しは
`ui.right_panel._section_label` を流用する（`export_dialog.py` が既にそうしている）。

```
┌ 隣接ソース・個体のロード ──────────────────┐
│ 起点: S0003.las (Source)                   │
│                                            │
│ 検知距離 [  5.00 ] m        [ サーチ ]     │
│ ─────────────────────────────────────────  │
│ ┌────────────────────────────────────────┐ │
│ │ ☑ Source (3)                           │ │
│ │ ☑ ● S0003.las  4.2M pt 31.0%   起点    │ │
│ │ ☑ ● S0004.las  3.8M pt 12.4%   0.00 m  │ │
│ │ ☐ ● S0007.las  5.1M pt  Done  ロード済み│ │
│ │ ■ Tree (12)                            │ │
│ │ ☑ ● tree_014   0.3M pt         1.42 m  │ │
│ │ …                                      │ │
│ └────────────────────────────────────────┘ │
│ 選択 9 件 / 追加 18.4M pt（約 520 MB）      │
│                      [ Apply ] [ 閉じる ]  │
└────────────────────────────────────────────┘
```

仕様。

- **検知距離** は `QDoubleSpinBox`（`0.00`〜`1000.00`、`decimals=2`、`suffix=" m"`）。
  初期値は `MistApp` が持つ `self._adjacent_distance`（既定 `5.0`）。Apply / 閉じるの
  どちらでも、最後に入力された値を `MistApp` へ返してセッション中は覚える。
  **プロジェクトには保存しない**（色や `view_state` と同じ扱い、§3.2）
- **サーチ** を押すまで一覧は空で、`Apply` は無効。距離を変えたら一覧を作り直す
  （`QDoubleSpinBox.valueChanged` で一覧をクリアし `Apply` を無効に戻す）。
  「古い距離で出た一覧を、新しい距離の結果だと思って Apply する」事故を防ぐ
- サーチは同期。`_show_busy` は**出さない**。bbox 比較だけなので一瞬で終わり、
  モーダルが点滅するだけで害になる
- 行の表示は **プロジェクトパネルと同じ情報**（色見本・名前・点数・ソースは未分類%）を
  `format_point_count` で整形して出す。ソース名は `Path(name).stem`
- **既にロード済みの行**はチェックボックスを `setEnabled(False)` ＋既定オフにし、
  距離欄の代わりに「ロード済み」と出す。追加ロードなので何もすることがない
- **未分類点が1点も残っていないソース**（`n_points - n_assigned == 0`）も同じくチェック
  不可（`setEnabled(False)` ＋既定オフ、距離欄の代わりに「残存0」）。一覧には出す。
  判定は `core.adjacency.source_remaining_points`、個体は対象外（`docs/adjacent_skip_empty_plan.md`）
- 起点は「起点」、所属ソースは「所属」と距離欄に出す（§2.3、§2.4）
- 結果が 0 件なら一覧の代わりに「隣接するソース・個体はありません」を出し、`Apply` は無効
- **最下行にメモリ見積もり**を常時更新して出す。しきい値 2 GB を超えたら文字を赤くする。
  ブロックはしない（判断は人間がする）
  - ソース: 未分類点数 `n_points - n_assigned` × **28 byte**（xyz float64 = 24 ＋ local_id int32 = 4）
  - 個体: `n_points` × **30 byte**（xyz 24 ＋ source_id uint16 = 2 ＋ local_id int32 = 4）
  - この数字の根拠は `docs/data_structure.md` §10「メモリ」と `TreeStore` の
    `SourcePool` / `TreePool` の dtype。**推測で書かないこと**
- 戻り値は `(source_ids, tree_ids, distance)` か、キャンセル時 `None`
- 一括選択は見出し左端のチェックボックス（グループ単位）。
  `docs/adjacent_select_header_plan.md` で置き換え済み

### 3.3 `ui/right_panel.py`

`_show_load_menu` に 2 つ目の項目を足す。

```python
def _show_load_menu(self, row, pos, loaded: bool, on_chosen, on_adjacent):
    menu = QMenu(self)
    act_load = menu.addAction("アンロード" if loaded else "ロード")
    act_adj  = menu.addAction("隣接ソース・個体もロード...")
    chosen = menu.exec_(row.mapToGlobal(pos))
    if chosen is act_load:
        on_chosen(not loaded)
    elif chosen is act_adj:
        on_adjacent()
```

- 「隣接ソース・個体もロード...」は**ロード済みでも出す**（追加ロードだから意味がある）
- 新しいシグナル 1 本を足す。
  `sig_adjacent_load_requested = pyqtSignal(str, int)  # (kind, ident)`
  `kind` は `"source"` / `"tree"`。既存の 2 本（`sig_source_load_requested` /
  `sig_tree_load_requested`）は**そのまま残す**
- `update_project_sources` / `_render_project_trees` の `lambda` に
  `on_adjacent` を渡す。**既存のクロージャの束縛（`sid=source_id`, `r=row`）の
  書き方を崩さないこと**
- 先頭の関数一覧コメントに `sig_adjacent_load_requested` の行を足す

### 3.4 `main.py`

**追加するもの**

- `__init__` に `self._adjacent_distance = 5.0`
- `rp.sig_adjacent_load_requested.connect(self._on_adjacent_load_requested)`
- `MistApp._on_adjacent_load_requested(self, kind: str, ident: int)`
- 先頭の関数一覧コメントに 1 行

```python
def _on_adjacent_load_requested(self, kind: str, ident: int):
    """プロジェクトパネルの行の右クリック「隣接ソース・個体もロード...」から呼ばれる。

    隣接の検出は目録のbboxのみで行う（docs/adjacent_load_plan.md §2.1）。
    ロードは加算なので、途中で失敗しても既にロードできたものはそのまま残す。
    """
    result = AdjacentLoadDialog.get_selection(
        self, self.store, kind, ident, self._adjacent_distance)
    if result is None:
        return
    source_ids, tree_ids, self._adjacent_distance = result
    if not source_ids and not tree_ids:
        return

    was_empty = not self.store.has_loaded_pools()
    total = len(source_ids) + len(tree_ids)
    dlg = self._show_busy(f"ロード中... (0/{total})")
    failed: list[str] = []
    done = 0
    for sid in source_ids:
        done += 1
        dlg.setLabelText(f"ロード中... ({done}/{total}) {self.store.meta.sources[sid].name}")
        QApplication.processEvents()
        try:
            self.store.load_source(sid)
        except Exception as e:
            failed.append(f"{self.store.meta.sources[sid].name}: {e}")
    for tid in tree_ids:
        done += 1
        dlg.setLabelText(f"ロード中... ({done}/{total}) {self.store.meta.trees[tid].name}")
        QApplication.processEvents()
        try:
            self.store.load_tree(tid)
        except Exception as e:
            failed.append(f"{self.store.meta.trees[tid].name}: {e}")
    dlg.close()

    self._after_load_change(was_empty)
    if failed:
        QMessageBox.warning(self, "一部をロードできませんでした", "\n".join(failed))
    self.panel.set_status(f"{total - len(failed)} 件をロードしました")
```

**この形にする理由**

- **1 件の失敗で全部止めない。** ロードは加算で、部分的に成功しても不整合にならない。
  失敗を溜めて最後に 1 回だけ `QMessageBox` を出す
- **`_after_load_change` を流用する。** 選択のクリア・両パネルの再構築・カメラ・再描画の
  順序は既に決まっている（`_on_source_load_requested` と同じ）。ここで書き直さない
- `was_empty` の判定は**ループの前**に取る。1 件目をロードした後に取ると
  カメラが合わなくなる

**変更しないもの**

- `_on_source_load_requested` / `_on_tree_load_requested` はそのまま。
  単体ロードの経路は今回の変更の影響を受けない

### 3.5 `core/` の既存ファイル（変更なし）

`core/tree_store.py` と `core/project_store.py` には**手を入れない**。
新しい `core/adjacency.py` は `project_store` の型（`BBox` / `Catalog`）を読むだけで、
どちらにも依存を足さない。**既存のテスト 104 件は 1 件も変更しない。**

### 3.6 既知の性能上の割り切り

`TreeStore.load_source` / `load_tree` は**毎回**末尾で
`_update_visible_indices()`（全ロード済みプールの可視インデックス再構築）と
`clip_history.clear()` を呼ぶ。N 件を続けてロードすると再構築が N 回走る。

**今回は許容する。** 1 件のロードは `assignment.npy` 全量の読み込みと
`xyz.npy` からの gather（500 万点で数百 ms〜秒）が支配的で、
インデックス再構築はその陰に隠れる。20〜30 件を超えて体感が出るようなら、
そのときに初めて `core` 側へ一括ロード API を置くことを検討する
（**今回は置かない**）。§5 の手動確認で実測すること。

### 3.7 ドキュメント

- `docs/data_structure.md`
  - §11.2（各パネルの責務）に 1 行。プロジェクトパネルの行の右クリックに
    「隣接ソース・個体もロード」が加わる旨
  - §8.5（なぜ距離計算機能を廃止するか）の末尾に 1 段落。
    **今回の隣接検索は bbox のみを見るのでロード状態に依存せず、§8.5 が問題にした
    「結果が今なにをロードしているかで変わる」性質を持たない**旨。
    §8.5 の削除の判断自体は覆さない（実点群での距離計算は引き続き持たない）
  - **それ以外は触らない**
- `CLAUDE.md`
  - `## Architecture` のファイル一覧に `core/adjacency.py` と
    `ui/adjacent_load_dialog.py` を追加
  - `### Lazy loading (two pools)` に、右クリックからの一括ロード経路を数行で追加
- `README.md`
  - 「ディレクトリ構造」に新規 2 ファイルを追加。それ以外は触らない
- **新規ファイルの先頭には、既存ファイルと同じ形式の docstring（概要＋関数一覧）を
  必ず書く。** これはこのリポジトリの規約である

---

## 4. 実装手順

1. `core/adjacency.py` を書く（§3.1）
2. `tests/test_adjacency.py` を書く（§6）。**この時点で `python -m pytest` が
   104 ＋ 新規で全件通ること**
3. `ui/adjacent_load_dialog.py` を書く（§3.2）
4. `ui/right_panel.py` にメニュー項目とシグナルを足す（§3.3）
5. `main.py` にハンドラを足す（§3.4）
6. `python -m pytest` … **既存 104 件が変更なしで通ること**
7. ヘッドレスで `MistApp` が構築できること
8. `CLAUDE.md` / `README.md` / `docs/data_structure.md` を更新する（§3.7）
9. 手動確認（§5）

---

## 5. 手動確認

GUI が要るのでローカルで行う。

- **ソース行を右クリック → メニューに 2 項目が出る。** ロード済みの行でも
  「隣接ソース・個体もロード...」が出ること
- **サーチ前に Apply が押せないこと。** 距離を変えたら一覧が消えて Apply が
  無効に戻ること
- **`d = 0` で、bbox が重なっているものだけが出ること**
- **距離を広げると件数が単調に増えること**（減る／入れ替わるならソートか判定が壊れている）
- **一覧が距離の昇順に並んでいること**
- **個体行を右クリック → その個体が属するソースが距離欄「所属」で、
  チェック済みで出ること**
- **起点自身が未ロードなら「起点」でチェック済み、ロード済みならグレーで出ること**
- **Apply → 既にロードしていたものがアンロードされていないこと**（追加ロードの確認）
- **Apply 後、ロード済みパネルに選んだものが全部並び、3D ビューに出ること**
- **Apply 後にカメラが飛ばないこと。** 何もロードしていない状態から Apply したときだけ
  カメラが合うこと
- **メモリ見積もりの行が、実際の増加（タスクマネージャ）とおおむね合っていること**
- **10 件以上をまとめて Apply したときの体感と、モーダルの進捗が進むこと**（§3.6）。
  待たされるなら件数と秒数を記録する
- **Z が大きく離れた（地物と樹冠など）ソース同士でも XY が重なれば出ること**（Z 無視の確認）
- **未分類点が 0%（Done）のソースをロードしても空プールで落ちないこと**

---

## 6. テスト（`tests/test_adjacency.py`）

`ps.Catalog` / `ps.SourceEntry` / `ps.TreeEntry` を**手で組んで**純関数を叩く。
`TreeStore` もディスクも使わない。

1. `bbox_gap_xy`: 重なる 2 つ → `0.0`
2. `bbox_gap_xy`: X に 3・Y に 4 離れた 2 つ → `5.0`（ユークリッドであることの証明。
   軸ごとの判定なら `4.0` になる）
3. `d = 4.99` で上の組が出ない、`d = 5.01` で出る（境界）
4. **Z がまったく離れていても XY が重なれば出る**（Z 無視の証明）
5. 起点自身が `reason="origin"` で必ず先頭にいる
6. 起点が個体のとき、`TreeEntry.sources` のソースが、距離判定では届かない位置に
   あっても `reason="parent"` で出る
7. 結果が `gap` 昇順・同値は名前順に並んでいる
8. `d = 0` で接触（辺を共有）している bbox が出る
9. ソースが 1 つだけの目録 → 起点のみが返る
10. 空の目録 → 例外ではなく空リスト（起点が無い場合の扱いも決めて 1 件書く）

---

## 7. やらないこと

- **実点群（`xyz.npy`）を読んで最近傍距離を詰める判定**（§2.1、§8.5）
- 再帰的な隣接展開（隣の隣、連結成分の一括ロード）
- 隣接関係の事前計算・キャッシュ・目録への保存
- 置き換えロード（他をアンロードしてから載せる）・一括アンロード
- バックグラウンドスレッドでのロード
- 3D ビューでの隣接候補のプレビュー表示（bbox のワイヤフレームなど）
- 検知距離のプロジェクトへの保存
- `core/tree_store.py` / `core/project_store.py` の変更
- 既存テスト 104 件の変更

---

## 8. プロンプト（そのまま貼れる）

**モデル: Sonnet / Effort: 高 / ローカル実行（GUI 確認が要る）**

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール）に、プロジェクトパネルの行から
「隣接ソース・個体も一緒にロード」する機能を追加する。
計画は `docs/adjacent_load_plan.md` にある。まず全文を読むこと。

【最重要】
- `docs/adjacent_load_plan.md` が今回の作業の唯一の正。
- 永続層の仕様は `docs/data_structure_v3.md`（json_version: 3）。
  **本改修でデータ構造も保存手順も変わらない。** 追加するのは読み取り専用の検索と、
  既存の `load_source` / `load_tree` を複数回呼ぶ UI だけである。
- **`core/tree_store.py` と `core/project_store.py` には一切手を入れないこと。**
  隣接検索は新規の `core/adjacency.py` に純関数として置く。
- **既存のテスト 104 件を 1 件も変更しないこと。** 変更せずに全件通るのが正解であり、
  テストを直さないと通らない状況になったら、それは設計を踏み外している合図である。
  その場合は実装を止めて報告すること。
- **隣接の判定に実点群（`xyz.npy`）を読んではならない。** 目録の `bbox` だけを見る。
  理由は計画 §2.1 と `docs/data_structure.md` §8.5 にある。これは性能の話ではなく、
  「結果がロード状態に依存してはならない」という機能の成立条件である。
- **距離は XY 水平のみ。Z は式に出てこない。** 定義は計画 §2.2 のとおり、
  bbox の水平方向の隙間のユークリッド距離（`hypot(gap_x, gap_y)`）。
  軸ごとに `gap <= d` を見るチェビシェフ判定にしないこと。
- `docs/data_structure.md`（v2）は、メモリモデル（§6）・UI 構成（§11）・
  実装の簡略化（§12）・判断の根拠（§8）についてのみ現在も正。永続層の節（§2〜§5、
  §7、§9）は v3 に置き換わっているため、あるべき仕様の根拠として使ってはならない。
- `dev_20260904` ブランチの作業ツリーで直接編集すること。
  **ブランチを切らない。コミットしない。PR も作らない。**
  変更は作業ツリーに残したまま報告で終えること（レビューは人間が行う）。
- master ブランチには絶対に触らない。
- 計画の範囲外には手を出さない。気づいた点は実装せず、最後に箇条書きで報告すること。
  特に計画 §7「やらないこと」に挙がっているものは実装しない。

# 作業

計画の §3（影響範囲）と §4（実装手順）に従う。要点だけ再掲する。

1. `core/adjacency.py`（新規）… `bbox_gap_xy` / `AdjacentItem` / `find_adjacent`。
   `ps.Catalog` を受け取り `TreeStore` は受け取らない。GUI 非依存の純関数だけ。
   起点自身を `reason="origin"` で先頭に、起点が個体ならその `TreeEntry.sources` の
   ソースを距離判定に関係なく `reason="parent"` で含める。残りは `gap` 昇順・
   同値は名前順。シグネチャは計画 §3.1 のとおり。
2. `tests/test_adjacency.py`（新規）… 計画 §6 の 10 項目。目録を手組みして叩く。
3. `ui/adjacent_load_dialog.py`（新規）… 計画 §3.2。`ui/export_dialog.py` と
   同じ作り（`QDialog` ＋ `QScrollArea` ＋ `QCheckBox` の行、static な取得メソッド）に
   そろえ、見出しは `ui.right_panel._section_label` を流用する。
   **サーチを押すまで一覧は空で Apply は無効。距離を変えたら一覧を捨てて
   Apply を無効に戻すこと**（古い一覧を新しい距離の結果と誤認する事故を防ぐ）。
   サーチに `_show_busy` は使わない（一瞬で終わるのでモーダルが点滅するだけ）。
   最下行のメモリ見積もりの係数（ソース 28 byte/点・個体 30 byte/点）は
   計画 §3.2 の根拠のとおりにし、推測で別の数字を書かないこと。
4. `ui/right_panel.py` … `_show_load_menu` に「隣接ソース・個体もロード...」を足し、
   `sig_adjacent_load_requested = pyqtSignal(str, int)` を 1 本足す。
   **既存の 2 本のシグナルと単体ロードの経路はそのまま残す。**
   `update_project_sources` / `_render_project_trees` の `lambda` の
   既存の束縛（`sid=source_id`, `r=row`）の書き方を崩さないこと。
5. `main.py` … `self._adjacent_distance = 5.0` と
   `_on_adjacent_load_requested(kind, ident)` を足す。実装例は計画 §3.4 にある。
   **`was_empty` はループの前に取る。1 件の失敗で全部止めず、失敗を溜めて最後に
   1 回だけ `QMessageBox.warning` を出す。後処理は既存の `_after_load_change` を
   流用し、選択クリア・パネル再構築・カメラ・再描画の順序を書き直さないこと。**
6. ドキュメントを実態に合わせる（計画 §3.7）。
   - `docs/data_structure.md` … §11.2 に 1 行、§8.5 の末尾に 1 段落だけ。
     §8.5 の判断自体は覆さない
   - `CLAUDE.md` … ファイル一覧に新規 2 ファイル、`Lazy loading` に一括ロード経路
   - `README.md` … ディレクトリ構造に新規 2 ファイル
   - **新規ファイルの先頭には、既存ファイルと同じ形式の docstring（概要＋関数一覧）を
     必ず書くこと。** これはこのリポジトリの規約である

# 確認

- `python -m pytest` で **既存 104 件が変更なしで通り**、新規テストも全件通ること
- ヘッドレスで `MistApp` が構築できること
- `grep -rn "xyz.npy\|load_source_xyz\|load_tree_arrays" core/adjacency.py ui/adjacent_load_dialog.py`
  が 0 件（隣接判定が実点群を読んでいないことの確認）
- `git diff --stat core/tree_store.py core/project_store.py tests/` で、
  既存ファイルに変更が無いこと（`tests/` は新規追加のみ）

# 報告

最後に次を報告すること。
- 追加・変更したファイルと、それぞれの内容の要約
- テストの結果（既存 104 件＋新規の件数）
- `find_adjacent` の最終シグネチャと戻り値の形
- 気づいたが実装しなかった点
````
