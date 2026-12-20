#!/usr/bin/env bash
# Gets everything the Xcode project embeds, on a Mac (Codemagic, GitHub, or your own):
#   mac/Support/Python.xcframework   Python 3.12 for macOS (BeeWare's App Store-ready build)
#   mac/build/app/todoit             the ToDo It core and its page (from ../todoit)
#   mac/build/app_packages           msal, openpyxl, ... for Apple silicon + Intel (merged with lipo)
set -euo pipefail
cd "$(dirname "$0")/.."
SUPPORT_TAG="3.12-b14"
PYVER="3.12"

if [ ! -d Support/Python.xcframework ]; then
  echo "Downloading Python $SUPPORT_TAG for macOS"
  mkdir -p Support
  curl -fsSL "https://github.com/beeware/Python-Apple-support/releases/download/${SUPPORT_TAG}/Python-${PYVER}-macOS-support.${SUPPORT_TAG#*-}.tar.gz" | tar -xz -C Support
fi
ls Support Support/Python.xcframework

echo "Copying the core"
rm -rf build/app && mkdir -p build/app
rsync -a --exclude "__pycache__" --exclude "*.pyc" ../todoit build/app/

echo "Installing libraries"
rm -rf build/app_packages build/pk-arm64 build/pk-x86_64
for arch in arm64 x86_64; do
  python3 -m pip install --quiet --disable-pip-version-check --no-compile --only-binary=:all: \
    --platform "macosx_11_0_${arch}" --python-version "$PYVER" --implementation cp \
    --target "build/pk-$arch" -r requirements-mac.txt
done
python3 scripts/merge_universal.py build/pk-arm64 build/pk-x86_64 build/app_packages
rm -rf build/pk-arm64 build/pk-x86_64
find build/app_packages -maxdepth 1 | sort
