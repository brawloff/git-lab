import json
from pathlib import Path

from main import app

# JSON is a valid subset of YAML 1.2 and avoids an exporter dependency.
Path("openapi.yaml").write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
