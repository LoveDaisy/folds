"""Expose the repository's namespace experiments for the pytest console entry."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
