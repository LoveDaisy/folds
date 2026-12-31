"""Keep the documented pytest entry point usable for this namespace experiment."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
