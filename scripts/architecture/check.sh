#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
python -m unittest discover -s scripts/architecture
dart analyze scripts/architecture
dart scripts/architecture/bin/test_check.dart
python scripts/architecture/check.py "$@"
python -m unittest discover -s scripts/independence
python scripts/independence/verify_kits.py
