"""Check the contents and dependencies of a standalone skill installation."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "nextpaper"


class InstallTests(unittest.TestCase):
    def test_benchmark_stays_in_repository(self):
        tools = {p.name for p in (ROOT / "benchmark/scripts").glob("*.py")}
        self.assertTrue(tools.isdisjoint(p.name for p in SKILL.rglob("*.py")))
        self.assertFalse((SKILL / "references/benchmark.md").exists())
        self.assertFalse(list((ROOT / "benchmark").rglob("SKILL.md")))

    def test_search_cli_loads_without_repository(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            installed = Path(folder) / ".agents/skills/nextpaper"
            shutil.copytree(SKILL, installed, ignore=shutil.ignore_patterns("__pycache__"))
            # Ignore PYTHONPATH and site packages, as on a clean Python installation.
            subprocess.run([sys.executable, "-E", "-S", "-B", installed / "scripts/search.py", "--help"],
                           cwd=folder, capture_output=True, check=True)
