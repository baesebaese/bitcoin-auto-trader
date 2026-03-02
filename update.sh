#!/bin/bash
set -e

cd "$(dirname "$0")"

echo ">>> 최신 코드 가져오는 중..."
git pull origin main

echo ">>> 새 버전으로 빌드 중..."
./build.sh

echo ""
echo "✅ 업데이트 완료! dist/코인자동매매.app 을 다시 복사해서 사용하세요."
