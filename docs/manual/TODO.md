# マニュアル修正リスト（Import の変更に伴うもの）

2026-12-10 の Import まわりの変更に、マニュアルの画像と説明がまだ追いついていない箇所の一覧。
本文（03-workflow Step 2・02-interface・05-glossary・README）の文言はすでに更新済みで、残りは主に画像。
片付いた項目はチェックを入れ、全部終わったらこのファイルを削除する。

## 変更の内容（おさらい）

- 左パネルのボタン名: **Import LAS → Import**、**Export LAS → Export**
- Import を押すと、まず **Import Point Clouds** ダイアログが開く
  （左: 入力ファイル／右: プロジェクト内の名前と Status／右端: Import options／下: 横長の Import ボタン）
- 名前をダイアログ内で変更できる。同名・読めないファイルは赤い行になり、Import を押せない
- **Split into tiles** + **Tile size**（既定 20 m）でタイル分割。`name_01`, `name_02`, …（空タイルは欠番）
- **PLY**（ascii / binary）も取り込める。ファイル選択のフィルタは「Point clouds (*.las *.laz *.ply)」
- ソース名は**拡張子なし**で保存・表示（`plot_a`、`.` は使えない）。古いプロジェクトの `a.las` も
  すべての画面で `a` と表示されるようになった（Identify Point のラベル、Export の Source 一覧、ステータス表示も）

## 撮り直す画像

- [ ] `interface-overview.png`（02）— 左パネルのボタンが「Import LAS」のまま
- [ ] `select-las-files.png`（03 Step 2）— ファイル選択の種類欄が「Point clouds (*.las *.laz *.ply)」に変わった。
      ファイル名を `select-point-files.png` に変えるなら、03-workflow の参照と alt 文も直す
- [ ] `quick-start-btn-import-las.png` — ボタン名が変わった。`quick-start-btn-import.png` に改名して撮り直す
      （`images/README.md` の説明も合わせる）
- [ ] `identify-point.png`（03）— 3D ビューのラベルが `source / 3036.las` → `source / 3036` に変わった。
      alt 文（03-workflow）の `source / 3036.las` も直す
- [ ] `export-select-tree.png`（03）— Export の Source 一覧が `3036.las` → `3036` に変わった
- [ ] 左パネルが写っているその他の画像を確認し、「Import LAS」が写っていれば撮り直す
      （候補: `workflow-session.png`（README と 03 で使用）、`open-project.png`、`resume-previous-work.png`、
      `polygon-*.png`、`create-tree-*.png`、`height-clip-*.png`、`identify-point.png`、`load-neighbors*.png`、
      `export-open.png`、`c2c-*.png`、`quick-start-btn-*.png`）

## 新しく撮る画像

- [ ] Import Point Clouds ダイアログ（ファイルを追加した直後、全行 Ready）— 03 Step 2 の手順 3 に入れる
- [ ] 同名の行が赤くなっている状態（Status に理由、Import が無効）— 03 Step 2「Source names must be unique」の近く
- [ ] Split into tiles をオンにした状態（Options パネルと、タイルごとの子行 `name_01…`）— 03 Step 2 の手順 4
- [ ] （任意）タイル分割で取り込んだ後の Project リスト（`name_01`, `name_02`, … が並ぶ）

## 文章で足すもの

- [ ] 03-workflow Step 2: 上の新しい画像の `<img>` を入れる
- [ ] 02-interface: Import Point Clouds ダイアログの各部（列・Options・Import ボタン）の短い説明を足すか検討
- [ ] 05-glossary: **Tile**（タイル分割でできるソース、名前の付き方と欠番）を追加
- [ ] `images/README.md`: 新しい画像の行を追加、改名した画像の行を更新
- [ ] マニュアル更新が終わったら、README・manual.md・03-workflow の「v0.2.0 準拠」の注意書き（`[!NOTE]`）を削除する
- [ ] すべて済んだら、このファイルを削除する
