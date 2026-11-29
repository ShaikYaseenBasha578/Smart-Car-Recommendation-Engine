import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0] / "analysis"))  # paper_demo/analysis (imports _common, which sets up the repo path)
