"""The single entry point everyone calls.

    python -m backend.pipeline datasets/coco128 --out runs/coco128 [--no-ai]

writes runs/coco128/audit_report.json (shared.schema.AuditReport).
"""
from __future__ import annotations

import argparse
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from backend.dataset import load_yolo_dataset
from backend.rules import PRIORITY, run_rule_checks
from shared.schema import AuditReport, Issue, Summary, save_report

ProgressFn = Callable[[float, str], None]  # (fraction 0-1, message) - the UI shows a progress bar


def _dedupe(issues: list[Issue]) -> list[Issue]:
    seen, out = set(), []
    for i in issues:
        key = (i.image_id, i.type, i.bbox.model_dump_json() if i.bbox else None, i.related_image_id)
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out


def run_audit(
    dataset_dir: str | Path,
    *,
    use_ai: bool = True,
    progress: Optional[ProgressFn] = None,
) -> AuditReport:
    """load -> rules -> AI (optional) -> ids, priorities, summary -> AuditReport."""
    say = progress or (lambda f, m: None)
    t0 = time.time()

    say(0.02, "Loading dataset")
    info, images, issues = load_yolo_dataset(dataset_dir)

    say(0.10, "Running rule checks")
    issues += run_rule_checks(dataset_dir, info, images)

    model = None
    if use_ai:
        try:
            from ai_engine.verify import verify_images  # lazy: works without torch installed

            def ai_progress(f: float, m: str) -> None:
                say(0.20 + 0.75 * f, m)

            ai_issues, model = verify_images(dataset_dir, images, info.class_names, progress=ai_progress)
            issues += ai_issues
        except (ImportError, NotImplementedError) as e:
            print(f"[pipeline] AI checks skipped: {type(e).__name__}: {e}")

    say(0.96, "Building report")
    issues = _dedupe(issues)
    for i in issues:
        if not i.priority_score:
            i.priority_score = PRIORITY[i.severity]
    issues.sort(key=lambda i: (-i.priority_score, i.image_id))
    for n, i in enumerate(issues, 1):
        i.issue_id = f"ISS-{n:04d}"

    flagged = len({i.image_id for i in issues})
    total = len(images)
    summary = Summary(
        total_images=total, flagged_images=flagged, total_issues=len(issues),
        issues_by_type=dict(Counter(i.type.value for i in issues).most_common()),
        issues_by_severity=dict(Counter(i.severity.value for i in issues)),
        quality_score=round(100 * (1 - flagged / total), 1) if total else 0.0,
        processing_seconds=round(time.time() - t0, 2),
    )
    say(1.0, "Done")
    return AuditReport(created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       dataset=info, model=model, summary=summary, images=images, issues=issues)


def main() -> None:
    ap = argparse.ArgumentParser(description="Audit a YOLO dataset")
    ap.add_argument("dataset", help="dataset folder, e.g. datasets/coco128")
    ap.add_argument("--out", required=True, help="output folder; writes audit_report.json there")
    ap.add_argument("--no-ai", action="store_true", help="rule checks only (no detector)")
    a = ap.parse_args()

    last = [-1]

    def progress(f: float, m: str) -> None:
        pct = int(f * 100)
        if pct // 10 != last[0] // 10:
            print(f"  {pct:3d}%  {m}")
            last[0] = pct

    r = run_audit(a.dataset, use_ai=not a.no_ai, progress=progress)
    out = Path(a.out) / "audit_report.json"
    save_report(r, out)
    s = r.summary
    print(f"\n{r.dataset.name}: {s.total_images} images, {s.flagged_images} flagged, "
          f"{s.total_issues} issues, quality score {s.quality_score}%  ({s.processing_seconds}s)")
    for t, n in s.issues_by_type.items():
        print(f"  {t:<22} {n}")
    print(f"AI checks: {'ON (' + r.model.name + ')' if r.model else 'OFF'}")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
