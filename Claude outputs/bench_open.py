"""プロジェクトを開いてからパネルに出るまでの内訳を Windows 実機で測る。

使い方（mist フォルダで、アプリと同じ venv から）:
    .venv\Scripts\python.exe "Claude outputs\bench_open.py" C:\path\to\project

出力は「目録の読み込み / check_refs / collect_garbage」と
「プロジェクトパネルの行の作り直し」の実測値（ms）。
既存ファイルには一切書き込まない（collect_garbage だけは実際に削除しうるので、
このスクリプトでは走らせず、同じ回数のディレクトリ走査だけを測る）。
"""
import sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

folder = Path(sys.argv[1])
from core import project_store as ps


def ms(t0):
    return (time.perf_counter() - t0) * 1000


t = time.perf_counter(); rev = ps.load_pointer(folder).rev; t_ptr = ms(t)
t = time.perf_counter(); cat = ps.load_catalog(folder, rev); t_cat = ms(t)
t = time.perf_counter(); missing = ps.check_refs(folder, cat); t_refs = ms(t)

# collect_garbage と同じ走査だけ（削除はしない）
t = time.perf_counter()
n_dirs = 0
for base in (folder / "data" / "Sources", folder / "data" / "Trees", folder / "raw" / "Sources"):
    if base.is_dir():
        for d in base.iterdir():
            if d.is_dir():
                n_dirs += 1
                for _ in d.iterdir():
                    pass
t_gc = ms(t)

print(f"ソース {len(cat.sources)} / 個体 {len(cat.trees)}")
print(f"project.json      : {t_ptr:8.0f} ms")
print(f"目録の読み込み     : {t_cat:8.0f} ms")
print(f"check_refs        : {t_refs:8.0f} ms  ({(len(cat.sources)*2 + len(cat.trees)*3)} 回の exists)")
print(f"ゴミ回収の走査     : {t_gc:8.0f} ms  ({n_dirs} ディレクトリ)")

# ── パネルの行の作り直し ───────────────────────────────
from PyQt5.QtWidgets import QApplication
from main import MistApp

app = QApplication(sys.argv[:1])
win = MistApp()
win.show()
app.processEvents()

from core.tree_store import TreeStore
store = TreeStore.open(folder)
win.store = store
win.project_folder = folder

t = time.perf_counter(); win._refresh_source_panel(); app.processEvents(); t_src = ms(t)
t = time.perf_counter(); win._refresh_tree_panel(); app.processEvents(); t_tree = ms(t)
print(f"Source行の再構築   : {t_src:8.0f} ms")
print(f"Tree行の再構築     : {t_tree:8.0f} ms")
