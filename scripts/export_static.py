"""Snapshot the demo reports for a static host (no Python server, e.g. Vercel).

    python scripts/export_static.py

Writes read-only copies of what the UI reads, with no review decisions or fixes:
  frontend/public/static-api/reports.json                  GET /api/reports (demo reports only)
  frontend/public/static-api/profile-default.json          GET /api/profile/default
  frontend/public/static-api/reports/<id>.json             GET /api/reports/<id>
  frontend/public/static-api/reports/<id>/gallery.json     GET .../gallery (every image; the UI filters)
  frontend/public/static-api/reports/<id>/fix/<issue>.json GET .../issues/<issue>/fix
  frontend/public/static-api/reports/<id>/{acceptance,verification,changes}.json
  frontend/public/static-api/reports/<id>/export.{json,csv}
  frontend/public/demo-images/<id>/<image path>            the photos each report shows

Run it after regenerating demo/*.json. The numbers come from those real runs.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

import server.app as s  # noqa: E402

REPORTS = ["demo", "demo-injected"]
PUBLIC = ROOT / "frontend" / "public"
OUT, IMAGES = PUBLIC / "static-api", PUBLIC / "demo-images"


def main() -> None:
    s.RUNS = Path(tempfile.mkdtemp())  # empty: no local review decisions leak into the snapshot
    c = TestClient(s.app)

    def get(url: str, **params):
        r = c.get(url, params=params)
        r.raise_for_status()
        return r

    def put(rel: str, data) -> None:
        f = OUT / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(data if isinstance(data, str) else json.dumps(data, separators=(",", ":")), encoding="utf-8")

    shutil.rmtree(OUT, ignore_errors=True)
    shutil.rmtree(IMAGES, ignore_errors=True)
    put("reports.json", [r for r in get("/api/reports").json() if r["id"] in REPORTS])
    put("profile-default.json", get("/api/profile/default").json())
    for rid in REPORTS:
        report = get(f"/api/reports/{rid}").json()
        put(f"reports/{rid}.json", report)
        put(f"reports/{rid}/gallery.json", get(f"/api/reports/{rid}/gallery", limit=500).json())
        for name in ("acceptance", "verification", "changes"):
            put(f"reports/{rid}/{name}.json", get(f"/api/reports/{rid}/{name}").json())
        put(f"reports/{rid}/export.json", get(f"/api/reports/{rid}/export.json").text)
        put(f"reports/{rid}/export.csv", get(f"/api/reports/{rid}/export.csv").text)
        for issue in report["issues"]:
            put(f"reports/{rid}/fix/{issue['issue_id']}.json",
                get(f"/api/reports/{rid}/issues/{issue['issue_id']}/fix").json())
        for im in report["images"]:
            dst = IMAGES / rid / im["path"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(get(f"/api/reports/{rid}/image", path=im["path"]).content)
        print(f"{rid}: {len(report['images'])} images, {len(report['issues'])} issues")
    shutil.rmtree(s.RUNS, ignore_errors=True)
    print(f"wrote {OUT.relative_to(ROOT)} and {IMAGES.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
