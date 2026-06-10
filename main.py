"""
main.py
=======
MISTのエントリポイント。

使い方:
    python main.py                        # GUIのみ起動
    python main.py <LASフォルダパス>       # フォルダを直接開いて起動
"""

import sys
from ui.app import main

if __name__ == "__main__":
    main()