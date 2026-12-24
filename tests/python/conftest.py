import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# The HUD is drawn without a display in tests.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
FIXTURES = ROOT / "wire" / "scene" / "v1" / "fixtures"
