# 配布（Windows 向け setup.exe / zip）

Python の入っていない Windows 10/11 64bit PC に、管理者権限なしで MIST を入れて使えるようにする。
配布物は GitHub Releases（https://github.com/junpei-kariyazono/mist/releases）で公開する。

## 1. 配布物

| ファイル | 中身 |
|---|---|
| `MIST-<ver>-setup.exe` | インストーラー（主）。ユーザー単位で `%LOCALAPPDATA%\Programs\MIST` に入る。スタートメニュー登録・任意でデスクトップのショートカット・アンインストーラー付き |
| `MIST-<ver>-win64.zip` | 同じ中身の zip。展開して `MIST\MIST.exe` を実行するだけで動く |
| `SHA256SUMS.txt` | 上の2つの SHA-256 |

setup.exe と zip は**同じ PyInstaller の出力（`dist\MIST`）**から作るので、中身は必ず一致する。

## 2. 仕組み

```
version.py ─┐
            ├─ build.bat ─┬─ .venv-build（毎回作り直す。開発用 .venv は触らない）
            │             ├─ pytest
            │             ├─ packaging/make_icon.py        fig/icon.png → build/packaging/mist.ico
            │             ├─ packaging/collect_licenses.py → build/packaging/THIRD_PARTY_LICENSES.txt
            │             ├─ PyInstaller packaging/mist.spec → dist/MIST/（onedir）
            │             ├─ Inno Setup  packaging/mist.iss  → release/MIST-<ver>-setup.exe
            │             ├─ tar                              → release/MIST-<ver>-win64.zip
            │             └─ Get-FileHash                     → release/SHA256SUMS.txt
```

- **onedir を選んだ理由**：onefile は起動のたびに一時フォルダへ全展開するため遅く、ウイルス対策
  ソフトの誤検知も増える。インストーラーで配るなら onedir で困らない。
- **UPX は使わない**：誤検知が増えるため。
- **インストール先はユーザー単位**（`PrivilegesRequired=lowest`）。アルバイトさんの PC で管理者
  権限を求めない。上書きインストール時は古い `_internal\` を消してから入れる（`[InstallDelete]`）。
- `packaging/mist.iss` の `AppId` は、上書き・アンインストールの識別子。**変えないこと**。
- vispy のシェーダ（`vispy/glsl/*.glsl`）は PyInstaller のフックが無いので `mist.spec` で
  `collect_data_files("vispy")` を明示している。lazrs は laspy が try-import するだけなので
  `hiddenimports` に入れている。
- `assets/` と `fig/icon.png` は `_internal/` 直下に開発時と同じ並びで置くので、コードは
  `Path(__file__)` 基準のまま変更不要。

## 3. ログ（落ちたときの原因）

exe にはコンソールが無いので、`crash_log.py` が起動ごとにログファイルを作る。

- 場所：`%LOCALAPPDATA%\MIST\logs\mist-YYYYmmdd-HHMMSS.log`（新しい10個だけ残る）
- 中身：バージョン・OS・OpenGL の種類と版、`print` の出力、Qt の警告、未処理例外の
  トレースバック、ネイティブクラッシュ時の Python スタック（faulthandler）
- 未処理例外が起きると「Open Log Folder」ボタン付きのダイアログが出て、作業は続けられる。
  メイン窓が出る前の失敗（起動中スプラッシュの表示中。`crash_log.mark_started()` 前）は
  スプラッシュを隠して「MIST could not start.」とログの場所を出し、終了する。
- `crash_log.install()` は `main.py` の先頭（vispy 等の import より前）で呼ぶ。import の失敗も残すため。

不具合報告を受けたら、このログファイルを送ってもらう。

## 4. ビルド手順

### 前提（ビルドする PC に一度だけ）

- Python 3.12（`py -3.12` で起動できること。別の Python を使うなら環境変数 `MIST_PYTHON`）
- Inno Setup 7（6 でも可。https://jrsoftware.org/isdl.php 。標準の場所に無ければ環境変数 `MIST_ISCC` に
  `ISCC.exe` のフルパス）
- インターネット接続（ビルド用 venv にパッケージを入れるため）

### 実行

1. `version.py` の `__version__` を上げる。リポジトリ直下の `CITATION.cff` の `version` と
   `date-released` も同じ版・リリース日に合わせる（GitHub の「Cite this repository」が読む）
2. `build.bat` をダブルクリック（またはターミナルで実行。`MIST_NO_PAUSE=1` で最後の一時停止を省く）
3. `release\` に3つのファイルができる。所要は 5〜10 分程度

テストが1つでも落ちたら、そこで止まる。

## 5. リリース手順（GitHub Releases）

1. ビルドしたものを手元で確認（§6）
2. コミットし、`v<ver>`（例 `v0.1.0`）のタグを付けて push
3. GitHub の Releases でそのタグから新しいリリースを作り、`release\` の3ファイルを添付する
4. リリースノートに、主な変更と「初回起動時に SmartScreen の警告が出たら『詳細情報』→『実行』」を書く

**GPLv3 のソース提供**：同じタグのソースコード（GitHub が自動で付ける Source code zip）が
対応するソースになる。必ず「ビルドしたコミット＝タグを付けたコミット」にすること。

## 6. リリース前の確認

- [ ] Python を PATH から外した状態で zip を展開し `MIST.exe` が起動する
- [ ] 新規プロジェクト作成、LAS と LAZ のインポート、ロード、ポリゴン選択、Create Tree、Export
- [ ] setup.exe が管理者昇格なしで入り、スタートメニューから起動でき、アンインストールで消える
- [ ] `%LOCALAPPDATA%\MIST\logs` にログができ、`[GL]` 行に GPU 名が出ている

可能なら Windows サンドボックス等、Python の入っていない環境でも確認する。

## 7. ライセンス

- MIST は GPLv3（`LICENSE`）。PyQt5 が GPLv3 のため。
- 同梱する他のソフトウェアのライセンスは、ビルド時に `THIRD_PARTY_LICENSES.txt` へまとめて
  exe と同じフォルダ（`_internal\`）に入れる。対象は `requirements.txt` から依存をたどった
  パッケージ、Python 本体、Qt（LGPLv3 本文は `packaging/licenses/LGPL-3.0.txt`）、
  Tabler Icons（`assets/ti-*.svg`、`packaging/licenses/tabler-icons.txt`）。
- 新しい依存やアイコン素材を足したら、`collect_licenses.py` の出力に入っているか確認する。

## 8. 既知の制約

- **コード署名なし**：初回起動時に SmartScreen の警告が出る。署名証明書は今回はスコープ外。
- **OpenGL 2.1 以上が必要**（vispy）。リモートデスクトップ・仮想マシン・GPU ドライバ未導入の
  PC では 3D ビューが描けない可能性がある。ログの `[GL]` 行で切り分ける。
- 展開後のサイズは約 200MB（zip は約 80MB）。
- インストール・展開直後の初回起動は、ウイルス対策ソフトの検査で 20〜30 秒かかることがある
  （2回目以降は数秒）。
