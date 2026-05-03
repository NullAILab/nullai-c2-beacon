"""
conftest.py — Add the server directory to sys.path so tests can import
app.py and store.py without installing the package.
"""

import sys
from pathlib import Path

# Insert server/ so `import app` and `import store` resolve correctly.
sys.path.insert(0, str(Path(__file__).parent.parent / "server"))
