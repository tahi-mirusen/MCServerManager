#!/bin/bash
cd "$(dirname "$0")"

if command -v python3 >/dev/null 2>&1; then
    python3 MCServerManager.py
elif command -v python >/dev/null 2>&1; then
    python MCServerManager.py
else
    echo "エラー: Python 3が見つかりません。インストールしてから再実行してください。"
    read -p "Enterキーを押すと終了します..."
fi
