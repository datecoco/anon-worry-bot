"""간단 실행: .venv/bin/python tests/run_tests.py"""
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.exit(subprocess.call([sys.executable, "-m", "pytest", "-v", str(root / "tests")], cwd=root))
