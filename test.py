"""
test_real_data.py
=================
実際のTLSデータでcore/の動作確認をするスクリプト。

使い方:
    python test_real_data.py <LASファイルのフォルダパス>

例:
    python test_real_data.py C:/data/plot01/
"""

import sys
import time
import traceback
from pathlib import Path
import numpy as np

# core/と同じフォルダに置いて実行する場合
sys.path.insert(0, str(Path(__file__).parent))

from core.las_io import load_folder, export_tree
from core.tree_store import TreeStore
from core.project import save_project, load_project


def hr():
    print("─" * 55)


def main(folder: str):
    hr()
    print(f"MIST core/ 実データテスト")
    print(f"フォルダ: {folder}")
    hr()

    # ══════════════════════════════════════════
    # Step 1: LAS読み込み
    # ══════════════════════════════════════════
    print("\n[Step 1] LASファイル読み込み")
    t0 = time.perf_counter()

    try:
        data = load_folder(folder)
    except FileNotFoundError as e:
        print(f"  ERROR: {e}")
        return

    t1 = time.perf_counter()
    total_pts = sum(len(xyz) for xyz, *_ in data.values())
    print(f"  ファイル数  : {len(data)}")
    print(f"  総点数      : {total_pts:,} pts")
    print(f"  読み込み時間: {t1 - t0:.2f} s")

    # メモリ概算（float64 × 3列 × 総点数）
    mem_mb = total_pts * 3 * 8 / 1024 ** 2
    print(f"  メモリ概算  : {mem_mb:.1f} MB")

    # ══════════════════════════════════════════
    # Step 2: TreeStoreに追加
    # ══════════════════════════════════════════
    print("\n[Step 2] TreeStoreに登録")
    store = TreeStore()
    sources_attrs = {}
    sources_meta = {}

    for name, (xyz, attrs, header, fmt) in data.items():
        store.add_source(name, xyz)
        sources_attrs[name] = attrs
        sources_meta[name] = (header, fmt)
        zmin, zmax = xyz[:, 2].min(), xyz[:, 2].max()
        print(f"  {name}: {len(xyz):,} pts  Z={zmin:.1f}~{zmax:.1f} m")

    # ══════════════════════════════════════════
    # Step 3: 個体作成（最初の2ファイルから点を取る）
    # ══════════════════════════════════════════
    print("\n[Step 3] 個体作成テスト")
    src_names = list(data.keys())

    store.create_tree("tree_001")
    # 最初のソースから先頭100点
    store.add_points("tree_001", src_names[0], np.arange(100))

    if len(src_names) >= 2:
        # 2番目のソースから50点
        store.add_points("tree_001", src_names[1], np.arange(50))

    xyz_tree = store.get_tree_xyz("tree_001")
    print(f"  tree_001 作成: {len(xyz_tree):,} pts")

    # ══════════════════════════════════════════
    # Step 4: ポリゴンクリップ
    # ══════════════════════════════════════════
    print("\n[Step 4] ポリゴンクリップテスト")
    first_xyz = store.get_source_xyz(src_names[0])
    cx = float(first_xyz[:, 0].mean())
    cy = float(first_xyz[:, 1].mean())
    r = 2.0  # 半径2mの正方形

    polygon = np.array([
        [cx - r, cy - r],
        [cx + r, cy - r],
        [cx + r, cy + r],
        [cx - r, cy + r],
    ])

    before = sum(len(v) for v in store.view_state["visible_indices"].values())
    t0 = time.perf_counter()
    store.clip_by_polygon(polygon)
    t1 = time.perf_counter()
    after = sum(len(v) for v in store.view_state["visible_indices"].values())

    print(f"  クリップ前  : {before:,} pts")
    print(f"  クリップ後  : {after:,} pts")
    print(f"  処理時間    : {t1 - t0:.3f} s")

    # アンドゥ確認
    store.undo_clip()
    restored = sum(len(v) for v in store.view_state["visible_indices"].values())
    print(f"  アンドゥ後  : {restored:,} pts  {'OK' if restored == before else 'NG!'}")

    # ══════════════════════════════════════════
    # Step 5: 高さフィルター
    # ══════════════════════════════════════════
    print("\n[Step 5] 高さフィルターテスト")
    all_z = np.concatenate([xyz[:, 2] for xyz, *_ in data.values()])
    z_lo = float(np.percentile(all_z, 25))
    z_hi = float(np.percentile(all_z, 75))
    store.set_z_filter(z_lo, z_hi)
    visible = store.get_visible_xyz()
    visible_pts = sum(len(v) for v in visible.values())
    print(f"  Z範囲       : {z_lo:.1f} ~ {z_hi:.1f} m")
    print(f"  フィルター後: {visible_pts:,} pts")
    store.clear_z_filter()

    # ══════════════════════════════════════════
    # Step 6: プロジェクト保存
    # ══════════════════════════════════════════
    print("\n[Step 6] プロジェクト保存テスト")
    out_dir = Path(folder) / "_mist_test_project"
    t0 = time.perf_counter()
    save_project(store, sources_meta, out_dir, project_name="real_data_test")
    t1 = time.perf_counter()
    print(f"  保存先      : {out_dir}")
    print(f"  保存時間    : {t1 - t0:.3f} s")

    # ══════════════════════════════════════════
    # Step 7: プロジェクト読み込み
    # ══════════════════════════════════════════
    print("\n[Step 7] プロジェクト読み込みテスト")
    new_store = TreeStore()
    for name, (xyz, attrs, header, fmt) in data.items():
        new_store.add_source(name, xyz)

    t0 = time.perf_counter()
    load_project(out_dir, new_store)
    t1 = time.perf_counter()

    ok = "tree_001" in new_store.trees
    pts_restored = new_store.get_tree_point_count("tree_001")
    print(f"  復元        : {'OK' if ok else 'NG!'}")
    print(f"  tree_001 点数: {pts_restored:,} pts")
    print(f"  読み込み時間: {t1 - t0:.3f} s")

    # ══════════════════════════════════════════
    # Step 8: エクスポート
    # ══════════════════════════════════════════
    print("\n[Step 8] エクスポートテスト")
    out_las = Path(folder) / "_mist_test_output" / "tree_001_cor.las"
    t0 = time.perf_counter()
    export_tree(
        "tree_001", store.trees,
        store.sources, sources_attrs, sources_meta,
        out_las
    )
    t1 = time.perf_counter()
    print(f"  出力先      : {out_las}")
    print(f"  エクスポート時間: {t1 - t0:.3f} s")

    # ══════════════════════════════════════════
    # 結果サマリー
    # ══════════════════════════════════════════
    hr()
    print("全ステップ完了！問題なければUI開発に進めます。")
    print("速度やメモリに問題があればその数値を教えてください。")
    hr()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("使い方: python test_real_data.py <フォルダパス>")
        print("例:     python test_real_data.py C:/data/plot01/")
        sys.exit(1)

    main(sys.argv[1])