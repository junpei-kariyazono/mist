# 右パネルのグループ見出しに折り畳みトグルを付ける

「プロジェクト」「ロード済み」の見出しの左に三角マークを置き、クリックでその
グループの中身を展開・折り畳みできるようにするための計画。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **データ構造・永続層・`main.py` には一切触らない。** 変更は `ui/right_panel.py` 1 本と
  ドキュメント 2 本だけ。シグナルの増減も無いので配線の変更も無い

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 対象 | `_group_label` が作る 2 つのグループ見出し（「プロジェクト」「ロード済み」）のみ |
| セクション見出し（Source / Tree） | **今回は対象外**（§8 に将来案のみ記す） |
| 三角の表現 | **文字** `▾`（展開）/ `▸`（折り畳み）。SVG アイコンは足さない |
| クリック領域 | **見出し全体**。三角だけではない |
| 折り畳む範囲 | 見出しより下の全て。「ロード済み」では **「すべてアンロード」ボタンも含む** |
| 遷移 | **即時**。アニメーションしない |
| 初期状態 | 両方とも**展開** |
| 状態の永続化 | **しない**（アプリ再起動で両方展開に戻る） |
| 折り畳み中の更新 | `update_*` は**従来どおり呼ばれ、隠れたまま行を作り直す**。スキップしない |

---

## 2. 現状の構造（コードで確認した事実）

`ui/right_panel.py` の組み立ては次のようになっている。

```
RightPanel._setup_ui
└ outer = QSplitter(Qt.Vertical)          setSizes([400, 400])
  ├ _make_project_group()  → QWidget
  │   └ QVBoxLayout(margins 0, spacing 0)
  │      ├ _group_label("プロジェクト")           ← 見出し（高さ約 31px）
  │      └ inner = QSplitter(Qt.Vertical)  stretch=1
  │         ├ _make_project_source_section()
  │         └ _make_project_tree_section()
  └ _make_loaded_group()   → QWidget
      └ QVBoxLayout(margins 0, spacing 0)
         ├ _group_label("ロード済み")
         ├ inner = QSplitter(Qt.Vertical)  stretch=1
         │  ├ _make_loaded_source_section()
         │  └ _make_loaded_tree_section()
         └ btn_row（「すべてアンロード」）        ← ここも折り畳み対象
```

- `_group_label(text)` は**プレーンな `QWidget` を返すモジュール関数**で、
  `background-color: #16324a; border-top: 1px solid #4a9eff;` を stylesheet で当て、
  中に太字の `QLabel` を 1 枚と `addStretch()` を置いているだけ。
  呼ばれているのは上の 2 箇所のみ（他ファイルからは参照されていない）
- グループ見出しの外側コンテナは `contentsMargins(0,0,0,0)` / `spacing(0)` なので、
  **本体を隠せばコンテナの高さ＝見出しの高さ**になる
- 「プロジェクト」グループの Source セクションのヘッダは既に `▴` / `▾`（U+25B4 / U+25BE）
  を**文字で**ソート方向に使っている（`_update_project_source_header_labels`）。
  三角を文字で出すのはこのパネルの既存の作法である
- `ui/widgets.py` の `_ClickableRow` は「左クリックで `clicked` を発火する `QWidget`」で、
  コンストラクタで `WA_StyledBackground` を立てている。**stylesheet の背景色を描くための
  属性なので、見出しをこれの派生にしても現行の配色・上罫線はそのまま出る**
- このリポジトリは `QSettings` を一切使っていない（`grep` で 0 件）。
  ウィンドウ位置も QSplitter の配分も保存していない

---

## 3. 折り畳みの仕組み（オフスクリーンで実測して確かめた挙動）

QSplitter は子ウィジェットを「隠しただけ」では**縮まない**。子に割り当てた高さは
QSplitter 側が保持しているので、本体を `setVisible(False)` しても見出しの下に
元の高さぶんの空白が残る。子の `maximumHeight` は QSplitter が尊重するので、
**「本体を隠す」＋「コンテナの `maximumHeight` を見出しの高さに固定する」の 2 手**で
はじめて意図どおりに縮む。

`QT_QPA_PLATFORM=offscreen` の PyQt5 で、上の構造を再現して測った結果:

| 操作 | `outer.sizes()` |
|---|---|
| 初期（`setSizes([300, 500])`、パネル高 800） | `[299, 497]` |
| 「プロジェクト」だけ折り畳み | `[21, 775]` |
| そのまま展開（`setSizes` を呼ばない） | `[299, 497]` ← **自力で戻る** |
| 続けて両方を折り畳み | `[31, 60]` |
| 両方を展開（`setSizes` を呼ばない） | `[45, 45]` ← **戻らない** |
| そこで `setSizes(折り畳む前の値)` | `[398, 398]` |

分かったこと 2 つ:

1. **片方だけ**の折り畳み・展開なら QSplitter が元の配分を覚えている。復元は不要
2. **両方を折り畳むと**その記憶が壊れる。したがって
   「全展開 → どれかを折り畳む」瞬間に `outer.sizes()` を控えておき、
   「全展開に戻る」瞬間に `setSizes()` で書き戻す、という保険が要る

内側の QSplitter（Source / Tree の配分）は本体を隠しても比率が保たれる（実測で確認）。

もう 1 つの実測結果: **両方を折り畳むと、見出し 2 本ぶん（約 60px）を除いた残りが
空白として下に残る**。QSplitter は `maximumHeight` を超えて子を広げられないためで、
これは回避しない（§6）。

---

## 4. ファイル別の変更

### 4.1 `ui/right_panel.py` — `_group_label` を `_GroupHeader` クラスに置き換える

モジュール関数 `_group_label` を削除し、同じ位置に次のクラスを置く。
`_ClickableRow` は既に import 済みなので import 行の変更は不要。
`QWIDGETSIZE_MAX` は `PyQt5.QtWidgets` から追加で import する。

```python
class _GroupHeader(_ClickableRow):
    """グループ見出し（「プロジェクト」「ロード済み」）。セクション見出しより一段強調する。
    左端の三角は展開状態を表し、見出しのどこをクリックしても `clicked` が飛ぶ（§4.3）。"""

    def __init__(self, text: str, expanded: bool = True):
        super().__init__()          # _ClickableRow が WA_StyledBackground を立てる
        self.setStyleSheet("background-color: #16324a; border-top: 1px solid #4a9eff;")
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 5, 6, 5)
        h.setSpacing(4)
        self._arrow = QLabel()
        self._arrow.setFixedWidth(12)          # ▾ と ▸ で字幅が違うのでタイトルが動かないよう固定
        self._arrow.setAlignment(Qt.AlignCenter)
        self._arrow.setStyleSheet("color: #4a9eff;")
        h.addWidget(self._arrow)
        text_lbl = QLabel(text)
        text_lbl.setStyleSheet("font-weight: bold; color: #4a9eff;")
        h.addWidget(text_lbl)
        h.addStretch()
        self.set_expanded(expanded)

    def set_expanded(self, expanded: bool):
        self._arrow.setText("▾" if expanded else "▸")
```

`contentsMargins` / `spacing` / 配色は現行の `_group_label` と同一にする
（見た目を変えるのは三角 1 文字ぶんだけ）。

### 4.2 グループの中身を「body」1 枚にまとめる

`_make_project_group` / `_make_loaded_group` を、見出しと本体の 2 枚構成に組み替える。
セクションを作る 4 メソッド（`_make_project_source_section` など）は**一切変更しない**。

```python
    def _make_project_group(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self._project_header = _GroupHeader("プロジェクト")
        self._project_header.clicked.connect(self._toggle_project_group)
        v.addWidget(self._project_header)

        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.setSpacing(0)
        inner = QSplitter(Qt.Vertical)
        inner.addWidget(self._make_project_source_section())
        inner.addWidget(self._make_project_tree_section())
        inner.setSizes([200, 200])
        bv.addWidget(inner, stretch=1)
        v.addWidget(body, stretch=1)

        self._project_group = container
        self._project_body = body
        return container
```

`_make_loaded_group` も同じ形にする。違いは **`btn_row` を `body` の中に入れる**点だけ:

```python
        bv.addWidget(inner, stretch=1)
        btn_row = QWidget()
        btn_layout = QHBoxLayout(btn_row)
        btn_layout.setContentsMargins(4, 4, 4, 4)
        self._btn_unload_all = QPushButton("すべてアンロード")
        ...
        bv.addWidget(btn_row)          # 現行は v.addWidget(btn_row)
        v.addWidget(body, stretch=1)
        self._loaded_group = container
        self._loaded_body = body
```

`_setup_ui` では `outer` を属性に持たせる（トグルから `setSizes` を呼ぶため）。

```python
        self._outer_splitter = outer
```

`__init__` に状態を 1 つ足す。

```python
        self._outer_sizes_before_collapse: list[int] | None = None
```

### 4.3 トグルの処理

```python
    def _toggle_project_group(self):
        self._set_group_expanded("project", not self._project_body.isVisible())

    def _toggle_loaded_group(self):
        self._set_group_expanded("loaded", not self._loaded_body.isVisible())

    def _set_group_expanded(self, which: str, expanded: bool):
        """グループの本体を出し入れする。QSplitterは子を隠しただけでは縮まないので、
        コンテナのmaximumHeightを見出しの高さに固定するのがセット（§3）。"""
        if which == "project":
            container, body, header = (self._project_group, self._project_body,
                                       self._project_header)
        else:
            container, body, header = (self._loaded_group, self._loaded_body,
                                       self._loaded_header)
        if body.isVisible() == expanded:
            return

        # 全展開から崩れる瞬間の配分を控える（両方折り畳むとQSplitterが忘れるため、§3）
        if self._project_body.isVisible() and self._loaded_body.isVisible():
            self._outer_sizes_before_collapse = self._outer_splitter.sizes()

        body.setVisible(expanded)
        header.set_expanded(expanded)
        container.setMaximumHeight(
            QWIDGETSIZE_MAX if expanded else header.sizeHint().height())

        if (self._project_body.isVisible() and self._loaded_body.isVisible()
                and self._outer_sizes_before_collapse is not None):
            self._outer_splitter.setSizes(self._outer_sizes_before_collapse)
            self._outer_sizes_before_collapse = None
```

- 上限は `container.sizeHint()` ではなく **`header.sizeHint().height()`** を使う。
  コンテナの余白が 0 なので値は同じだが、`setVisible(False)` 直後のレイアウト無効化の
  タイミングに依存しない
- `main.py` 側の変更は無い。公開 API もシグナルも増えない

### 4.4 ファイル冒頭のコメント

このリポジトリの慣習に従い、`ui/right_panel.py` 冒頭の構成図と関数一覧を更新する。

- 構成図の 2 グループの見出し行に三角を書き足す（例: `┌─ ▾ プロジェクト ──…`）
- 「関数一覧 / [内部処理：UI構築]」に 3 本を追記
  - `RightPanel._toggle_project_group`：「プロジェクト」グループの展開/折り畳み
  - `RightPanel._toggle_loaded_group`：「ロード済み」グループの展開/折り畳み
  - `RightPanel._set_group_expanded`：グループ本体の表示切替と外側QSplitterの配分復元
- 図の下の説明に 1 行足す: 見出しクリックで折り畳めること、状態は保存されないこと

### 4.5 ドキュメント

- `CLAUDE.md` の `right_panel.py` の項に 1〜2 文足す。書く内容は
  「両グループの見出し（`_GroupHeader`）は左端の `▾`/`▸` をもつクリック可能な行で、
  クリックでそのグループの body（内側の QSplitter と、ロード済みでは
  すべてアンロードボタン）を出し入れする。折り畳み時はコンテナの `maximumHeight` を
  見出しの高さに固定して外側 QSplitter を縮める。状態は保存しない」
- `docs/data_structure.md` §11.1 の枠図の見出しに三角を書き足し、
  「各グループは見出しクリックで折り畳める（`docs/panel_collapse_plan.md`）」を 1 行添える。
  §11.2 の責務の記述は変えない
- `README.md` は触らない

### 4.6 テスト

`tests/` は `core/` のみを対象にしており（`CLAUDE.md` の "Running"）、GUI のテストは無い。
**pytest への追加は行わない。** 代わりに §7 の手動確認と、下のオフスクリーン描画確認を行う。

```
QT_QPA_PLATFORM=offscreen python -c "from PyQt5.QtWidgets import QApplication; \
from ui.right_panel import RightPanel; a=QApplication([]); p=RightPanel(); \
p.resize(220,800); p.show(); a.processEvents(); \
p._toggle_project_group(); a.processEvents(); \
print(p._outer_splitter.sizes()); p.grab().save('collapse.png')"
```

既存の 104 件が 1 件も壊れていないことは `pytest tests/ -q` で確認する
（このファイルは import されないので落ちないはずだが、念のため）。

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| QSplitter 自身の折り畳み（`setCollapsible` ＋ ハンドルのダブルクリック） | 見出しごと消えるので、折り畳んだ後に戻す取っ掛かりが無くなる |
| `QToolButton.setArrowType(Qt.DownArrow)` を見出しに置く | ホバー枠・パディング・disabled 配色の打ち消しが要る割に、得るのは三角 1 個。文字で足りる |
| `assets/ti-chevron-down.svg` を足して `_load_svg_icon` で描く | 同じパネル内のソート矢印が既に `▴`/`▾` の文字なので、表現が割れる。文字なら色も stylesheet 1 行で済む |
| `QPropertyAnimation` で高さをアニメーションさせる | 補間中の再レイアウトが 3D ビューの描画と競合する。即時でよい（`view_preset_plan.md` と同じ判断） |
| 折り畳み状態を `QSettings` に保存 | このリポジトリは `QSettings` を使っておらず、ウィンドウ位置も QSplitter の配分も保存していない。ここだけ保存すると一貫しない |
| 折り畳み中は `update_project_*` / `update_loaded_*` をスキップする | 「展開した瞬間に作り直す」経路が増え、ハイライト状態（`_highlighted_*`）の同期先が 2 つになる。数百行の QWidget 生成は今も毎回やっており、隠れていても同じコストで済ませるほうが状態が 1 本で済む |
| 三角のラベルだけをクリック領域にする | 12px の当たり判定は小さい。`_ClickableRow` を使えば見出し全体をそのまま領域にできる |
| `maximumHeight` ではなく `setFixedHeight` で固定 | 展開時に戻す値が `QWIDGETSIZE_MAX` だけで済まなくなる（最小高も同時に縛られる） |
| 本体を隠さず `maximumHeight(0)` だけで潰す | 実測ではこれでも見た目は同じに潰れる（body 高 0）。ただし body は `isVisible() == True` のままなので、トグルの現在状態を持つ変数を別に増やすことになる。`setVisible(False)` なら `body.isVisible()` がそのまま状態になる |
| 見出しを 1 本にして 2 グループをタブ化 | 「プロジェクト」と「ロード済み」を並べて見比べる使い方（未ロードの行を見ながらロードする）が壊れる |

---

## 6. 意図的な妥協

- **両方を折り畳むと、下に空白が残る。** QSplitter は `maximumHeight` を超えて子を
  広げられないため（§3 の実測で 800px 中 約 740px が空白）。右パネルは幅 180〜500px の
  固定ドックで、両方折り畳むのは「3D ビューを広く見たいとき」なので実害は小さい。
  空白を消すには外側を QSplitter から QVBoxLayout に替える（＝グループ間のドラッグ配分を
  捨てる）ことになり、割に合わない
- **折り畳み状態はアプリ再起動で失われる。** §5 のとおり永続層を足さない判断
- 折り畳み中も行の再構築は走るので、**折り畳んでも描画・更新は速くならない**。
  この変更は画面の場所を空けるためのものであって、性能のためではない

---

## 7. 手動確認

1. 起動直後、両グループとも展開されており、見出しの左に `▾` が出ている
2. 「プロジェクト」の見出しをクリック → 本体が消えて `▸` になり、
   「ロード済み」が空いた領域を全部取る
3. もう一度クリック → 元の配分に戻り、**内側の Source / Tree の比率も維持されている**
4. 外側のハンドルをドラッグして配分を大きく変えてから、折り畳み → 展開
   → ドラッグ後の配分に戻る
5. 両方を折り畳む → 見出し 2 本だけが残り、その下は空白（§6 の想定どおり）
6. 両方折り畳んだ状態から、片方 → もう片方の順に展開
   → 手順 4 で作った配分に戻る（`setSizes` による復元が効いているのはこのケース）
7. 「ロード済み」を折り畳むと **「すべてアンロード」ボタンも一緒に隠れる**
8. 折り畳んだ状態でソースをロード / アンロード → 例外が出ず、展開すると行が正しい
9. 折り畳んだ状態で個体をリネーム、ヘッダの eye で全非表示 → 展開後に反映されている
10. 折り畳んだ状態で行を右クリック…（隠れているので不可）→ 展開してメニューが従来どおり出る
11. パネル幅を最小（180px）まで狭める → 三角とタイトルが重ならない
12. 見出しの配色・上罫線が従来と同じ。オフスクリーンで新旧の見出しを並べて描画し、
    背景 `#16324a`・上罫線・`sizeHint().height()`（どちらも 34px）が一致することは
    計画時点で確認済み。実機でも §4.6 の PNG で見る
13. 三角の文字がフォント欠けで豆腐（□）にならない。なる場合は `▾`/`▸`（U+25BE / U+25B8）を
    `▼`/`▶`（U+25BC / U+25B6）に替える

---

## 8. 将来の余地（今回はやらない）

- セクション見出し（`_section_label` の Source / Tree）にも同じトグルを付ける。
  内側 QSplitter に対して §4.3 と同じことをするだけなので、同じ形で入る
- 折り畳み状態の永続化（`QSettings` を入れるなら、ウィンドウ位置と QSplitter の
  配分もまとめて保存するのが筋。単独では入れない）
- 見出しへのホバー時の背景色変化
- 折り畳み中の見出しに件数を出す（例: 「ロード済み ▸ (Source 3 / Tree 12)」）

---

## 9. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/panel_collapse_plan.md` に沿って
> 右パネルのグループ見出しに折り畳みトグルを実装してください。
>
> 1. `ui/right_panel.py` のモジュール関数 `_group_label` を削除し、
>    `_GroupHeader(_ClickableRow)` クラスに置き換える（§4.1）。配色・余白は現行と同一にし、
>    増やすのは左端の三角ラベル 1 枚だけ。
> 2. `_make_project_group` / `_make_loaded_group` を「見出し＋body」の 2 枚構成に組み替える
>    （§4.2）。「ロード済み」の `btn_row` は body の中に入れること。
>    `_make_*_section` の 4 メソッドは変更しないこと。
> 3. `_setup_ui` で外側 QSplitter を `self._outer_splitter` に保持し、
>    `__init__` に `_outer_sizes_before_collapse` を足す（§4.2）。
> 4. `_toggle_project_group` / `_toggle_loaded_group` / `_set_group_expanded` を追加する
>    （§4.3）。**本体を隠すだけでは QSplitter が縮まない**ので、`maximumHeight` の
>    固定と解除を必ずセットで行うこと。全展開に戻るときの `setSizes` による復元も忘れないこと。
> 5. `main.py` は触らないこと。シグナルも公開 API も増やさないこと。
> 6. `ui/right_panel.py` 冒頭の構成図と関数一覧を更新する（§4.4）。
> 7. `CLAUDE.md` の `right_panel.py` の項と `docs/data_structure.md` §11.1 を更新する
>    （§4.5）。`README.md` は触らないこと。
> 8. テストは追加しない（§4.6）。`pytest tests/ -q` が従来どおり通ることだけ確認し、
>    さらに `QT_QPA_PLATFORM=offscreen` で `RightPanel` を描画して、
>    折り畳み前後の `_outer_splitter.sizes()` と見出しの見た目を報告すること。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、
> 追加・削除したメソッドを必ず反映すること。コミットはしないこと。

---

## 10. 追記：両方折り畳み時に見出しが中央に寄る不具合と修正（20260913）

§6 で「両方を折り畳むと見出し2本を除いた残りが**下に**空白として残る」としていたが、
実機で確認したところ実際には**2本の見出しがパネル中央付近に寄り、上下両方に空白ができる**
という、想定と異なる症状だった。しかも折り畳む順序に依存する再現条件で、「プロジェクト→
ロード済み」の順に折り畳むと発生せず、「ロード済み→プロジェクト」の順だと発生する
（`QSplitter`内部の配分計算が最後に縮められた側の履歴に引きずられるため）。

オフスクリーンで `outer_splitter.geometry()` を直接調べて原因を特定した。

### 原因

`QSplitter` は子の `maximumHeight` を自身の実効 `maximumHeight` にも自動で伝播する。
両グループのコンテナが見出しの高さまで `maximumHeight` を絞られると、`outer`
（`self._outer_splitter`）自身の実効最大高も**何もしなくても**見出し2本ぶんまで縮む。
ところが `RightPanel._setup_ui` の `QVBoxLayout` には `outer`（`stretch=1`）しか
入っておらず、余白の吸収先が無いため、縮んだ `outer` は Qt のボックスレイアウトの
デフォルト挙動で**パネルの余白の中央に配置**されてしまう
（`outer.sizes()` 自体は `[28, 28]` と正しく、内側の配分は壊れていない。壊れているのは
`outer` というウィジェット全体の、`RightPanel` 内での縦位置）。

### 修正

`_setup_ui` の `layout.addWidget(outer, stretch=1)` の直後に `layout.addStretch()` を
1行足すだけ。`stretch=0` のスペーサーは `outer`（`stretch=1`）が使い切れなかった分だけを
引き受けるため、両方展開／片方だけ折り畳み／ドラッグで比率を変えた状態など、それ以外の
挙動には一切影響しない（オフスクリーンで全パターンを再測定し、`sizes()`/`geometry()` が
1px も変わらないことを確認済み）。`_set_group_expanded` / `_toggle_project_group` /
`_toggle_loaded_group` は変更不要。

### 検討したが採用しなかった案

| 案 | 却下理由 |
|---|---|
| `_set_group_expanded` 内で `self._outer_splitter.setMaximumHeight(...)` を明示的に設定・解除する | `QSplitter` が子の `maximumHeight` から自身の実効最大高をすでに自動導出しているため、二重管理になるだけで得るものが無い。ハンドル幅の計算・両方展開に戻す際のリセット漏れといった保守コストが純増する |
