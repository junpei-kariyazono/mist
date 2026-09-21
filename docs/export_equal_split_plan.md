# Export ダイアログ: Source/Tree ペインの縦幅を揃える

## 経緯

`ExportSelectionDialog`（`ui/export_dialog.py`、ペインの中身は `ui/select_pane.py:
_GroupPane`）の初期分割は `_split_sizes`（`docs/export_select_header_plan_v02.md` §4.7）が
決めていた。旧ルールは中身の件数（`_GroupPane.ideal_height()` = 見出し＋全行ぶんの高さ）に
比例した配分で、「全部入りきるなら必要なだけ渡し、余りは大きい方へ」「入りきらなければ
`ideal_height` の比で割る」という規則だった。これは「件数比で機械的に割ると件数の少ない方が
1行しか見えなくなる」問題を避ける狙いだったが、副作用として Source が数件・Tree が数百件の
ような（あるいはその逆の）プロジェクトでは、件数の少ない側のペインが極端に小さく開く
初期表示になっていた。

ユーザーから「Tree と Source の縦幅は同じにしたい」という要望があり、常に 1:1 で開いてほしい
という明確な意図だったため、配分ルールそのものを等分に変更した。

## 変更後のルール

`_split_sizes(floors: list[int], total: int) -> list[int]`（`ui/select_pane.py`）：

- 中身の量（`ideal_height`）は見ない。**常にペイン数で等分**する。
- 端数は最後のペインへ足し、floor に掛からない限り合計は `total` と一致する。
- ただし各ペインの `floor_height()`（見出し＋最大3行ぶん）は下回らせない。下回る場面では
  floor まで引き上げ、合計が `total` を超えることを許容する（`QSplitter` 側の調整に任せる—
  —この部分は旧ルールの方針をそのまま踏襲）。

副産物として、「件数の少ない側が1行しか見えない」という旧ルールが元々避けようとしていた問題も
解消される（等分なので、そのペインは常に画面の半分を得る）。

`_GroupPane.ideal_height()` はこの変更で唯一の呼び出し元を失ったため削除した
（`floor_height()` は下限としてそのまま使う）。

## 影響範囲

- `ui/select_pane.py`: `_split_sizes` のシグネチャが `(ideals, floors, total)` から
  `(floors, total)` に変わった。`ideal_height()` メソッドを削除。
- `ui/export_dialog.py`: `showEvent` 内の呼び出しを新シグネチャに追随。
- `tests/test_export_group_check.py`: `_split_sizes` のテストを等分ルールに合わせて書き換え。

`ExportSelectionDialog._split_sizes_memo`（ユーザーがドラッグした分割位置をセッション内だけ
覚える仕組み）はこの変更の対象外——等分はあくまで**初期表示**のときだけのルールで、
ユーザーが一度でも分割線を動かせばそちらが優先される（既存の挙動のまま）。
