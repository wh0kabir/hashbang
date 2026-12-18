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
from backend.fixes import annotate_static
from backend.rules import PRIORITY, TINY_BOX_PIXELS, run_rule_checks
from shared.schema import AuditProfile, AuditReport, ImageRecord, Issue, Source, Summary, save_report

ProgressFn = Callable[[float, str], None]  # (fraction 0-1, message) - the UI shows a progress bar


def _dedupe(issues: list[Issue]) -> list[Issue]:
    seen, out = set(), []
    for i in issues:
        key = (i.image_id, i.type, i.bbox.model_dump_json() if i.bbox else None, i.related_image_id)
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out


DEFAULT_AI_CONFIDENCE = AuditProfile().ai_confidence


def apply_profile_to_ai(issues: list[Issue], images: list[ImageRecord], profile: AuditProfile) -> list[Issue]:
    """Profile rules that act on AI flags (rule checks take theirs as arguments):

    * allowed_classes: an AI flag is kept only if every class it names is in scope;
      out-of-scope detections are also dropped from the drawn predictions.
    * min_box_pixels: an object whose shorter side is below it does not need a label,
      so no missing-annotation flag is raised for it.
    Sets rule_applied when a non-default rule shaped the flag.
    """
    sizes = {im.image_id: (im.width, im.height) for im in images}
    allowed = set(profile.allowed_classes) if profile.allowed_classes is not None else None
    if allowed is not None:
        for im in images:
            im.predictions = [p for p in im.predictions if p.class_name in allowed]
    out = []
    for i in issues:
        if i.source != Source.AI:
            out.append(i)
            continue
        named = [c for c in (i.class_name, i.suggested_class) if c]
        if allowed is not None and any(c not in allowed for c in named):
            continue
        why = []
        if i.type.value == "missing_annotation" and i.bbox is not None:
            w, h = sizes.get(i.image_id, (None, None))
            if w and h:
                short = min((i.bbox.x2 - i.bbox.x1) * w, (i.bbox.y2 - i.bbox.y1) * h)
                if short < profile.min_box_pixels:
                    continue
                if profile.min_box_pixels != TINY_BOX_PIXELS:
                    why.append(f"min_box_pixels={profile.min_box_pixels}: object is {short:.0f} px")
        if profile.ai_confidence != DEFAULT_AI_CONFIDENCE and i.confidence is not None:
            why.append(f"ai_confidence={profile.ai_confidence}: detector is {i.confidence:.0%} sure")
        if allowed is not None:
            why.append("allowed_classes=" + ", ".join(profile.allowed_classes or []))
        i.rule_applied = "; ".join(why) or None
        out.append(i)
    return out


def run_audit(
    dataset_dir: str | Path,
    *,
    use_ai: bool = True,
    progress: Optional[ProgressFn] = None,
    profile: Optional[AuditProfile] = None,
) -> AuditReport:
    """load -> rules -> AI (optional) -> ids, priorities, summary -> AuditReport.

    profile: the customer's rulebook (shared.schema.AuditProfile); None = default.
    """
    say = progress or (lambda f, m: None)
    profile = profile or AuditProfile()
    t0 = time.time()

    say(0.02, "Loading dataset")
    info, images, issues = load_yolo_dataset(dataset_dir)

    say(0.10, "Running rule checks")
    issues += run_rule_checks(dataset_dir, info, images, tiny_px=profile.min_box_pixels,
                              flag_empty=profile.empty_label_policy == "flag")

    model = None
    if use_ai:
        try:
            from ai_engine.verify import VerifyConfig, verify_images  # lazy: works without torch installed

            def ai_progress(f: float, m: str) -> None:
                say(0.20 + 0.75 * f, m)

            ai_issues, model = verify_images(dataset_dir, images, info.class_names, progress=ai_progress,
                                             config=VerifyConfig(flag_threshold=profile.ai_confidence))
            issues += apply_profile_to_ai(ai_issues, images, profile)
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
        annotate_static(i)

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
                       dataset=info, model=model, summary=summary, images=images, issues=issues,
                       profile=profile)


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
