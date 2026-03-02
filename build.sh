#!/bin/bash
set -e

cd "$(dirname "$0")"

echo ">>> 가상환경 활성화..."
source venv/bin/activate

echo ">>> PyInstaller 설치 확인..."
pip install pyinstaller --quiet

echo ">>> 앱 빌드 중... (1~2분 소요)"
pyinstaller \
  --windowed \
  --name "코인자동매매" \
  --noconfirm \
  --clean \
  --hidden-import=ccxt \
  --hidden-import=pandas \
  --hidden-import=PyQt5 \
  main.py

echo ""
echo "✅ 완료! dist/코인자동매매.app 을 Applications 폴더로 복사해서 사용하세요."
