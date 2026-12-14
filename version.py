"""
version.py
==========
MISTのバージョン番号の唯一の出どころ。

ログの先頭（crash_log.py）、exeのファイルバージョン情報（packaging/mist.spec）、
インストーラー（packaging/mist.iss へ build.bat が渡す）、配布ファイル名がこれを読む。
リリースのたびにここだけを書き換える（docs/distribution.md）。
"""

__version__ = "0.2.1"
