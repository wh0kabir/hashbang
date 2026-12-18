"""Round 2 endpoints (owner: C). Spec: docs/API_CONTRACT_V1.md.

Working state lives in runs/<report id>/ and never in the dataset:
    reviews.json   issue_id -> review_status          (Round 1)
    fixes.json     {"changes": [...]}  the correction log; a change is active until undone_at is set
    exports/       EXP-0001.zip ... + exports.json
    reaudit/       the corrected copy a re-audit runs on
    reaudit.json   {"report_id": ...} of the latest finished re-audit
"""
from __future__ import annotations

import csv
import io
import json
import re
import shutil
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

import yaml
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import server.app as core
from backend.fixes import (LABEL_ACTIONS, build_fix, corrected_label_text, current_annotations, image_status,
                           label_line_matches, label_path_for, status_counts)
from shared.schema import AuditProfile, AuditReport, BBox, Issue, ReviewStatus

router = APIRouter(prefix="/api")
err = core.err
IMAGE_STATUSES = ["no_issues_flagged", "pending", "confirmed", "corrected", "quarantined"]
COMPARE_NOTE = "Re-auditing with the same model is not independent proof. See /verification."


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _writable(report_id: str) -> None:
    if report_id == "mock":
        raise err(400, "mock_report_readonly", "The mock report is read-only. Use the demo report or a real run.")


def _issue(report: AuditReport, issue_id: str) -> Issue:
    for i in report.issues:
        if i.issue_id == issue_id:
            return i
    raise err(404, "not_found", f"issue '{issue_id}' not found")


def _by_image(report: AuditReport) -> dict[str, list[Issue]]:
    out: dict[str, list[Issue]] = {im.image_id: [] for im in report.images}
    for i in report.issues:
        out.setdefault(i.image_id, []).append(i)
    return out


def _image_status_of(report: AuditReport, image_id: str) -> str:
    return image_status([i for i in report.issues if i.image_id == image_id])


def _thumb(report_id: str, path: str) -> str:
    return f"/api/reports/{report_id}/image?path={path}"


# ---------- profile ----------
@router.get("/profile/default")
def default_profile():
    return AuditProfile().model_dump()


# ---------- gallery ----------
@router.get("/reports/{report_id}/gallery")
def gallery(report_id: str, status: Optional[str] = None, type: Optional[str] = None, q: Optional[str] = None,
            sort: Literal["priority", "name"] = "priority", limit: int = 60, offset: int = 0):
    report = core._load(report_id)
    wanted = [s for s in (status or "").split(",") if s]
    bad = [s for s in wanted if s not in IMAGE_STATUSES]
    if bad:
        raise err(400, "bad_request", f"unknown status: {', '.join(bad)}")
    if not 1 <= limit <= 500 or offset < 0:
        raise err(400, "bad_request", "limit must be 1-500 and offset >= 0")
    groups = _by_image(report)
    rows = []
    for im in report.images:
        issues = groups.get(im.image_id, [])
        rows.append({
            "image_id": im.image_id, "path": im.path, "thumb_url": _thumb(report_id, im.path),
            "width": im.width, "height": im.height,
            "status": image_status(issues), "counts": status_counts(issues),
            "issue_types": sorted({i.type.value for i in issues}),
            "top_priority": round(max((i.priority_score for i in issues), default=0.0), 4),
        })
    counts = Counter(r["status"] for r in rows)  # ignores the filters, so tab badges stay stable
    if wanted:
        rows = [r for r in rows if r["status"] in wanted]
    if type:
        rows = [r for r in rows if type in r["issue_types"]]
    if q:
        rows = [r for r in rows if q.lower() in r["path"].lower()]
    rows.sort(key=(lambda r: (-r["top_priority"], r["image_id"])) if sort == "priority" else (lambda r: r["image_id"]))
    return {"total": len(rows), "limit": limit, "offset": offset,
            "counts_by_status": {s: counts.get(s, 0) for s in IMAGE_STATUSES},
            "items": rows[offset:offset + limit]}


@router.get("/reports/{report_id}/image-detail")
def image_detail(report_id: str, image_id: str):
    report = core._load(report_id)
    image = next((im for im in report.images if im.image_id == image_id), None)
    if image is None:
        raise err(404, "not_found", f"image '{image_id}' not in this report")
    issues = sorted((i for i in report.issues if i.image_id == image_id), key=lambda i: -i.priority_score)
    current = current_annotations(report, image, core._active_changes(report_id))
    return {
        "image": {"image_id": image.image_id, "path": image.path, "width": image.width, "height": image.height,
                  "status": image_status(issues), "counts": status_counts(issues)},
        "original_annotations": [a.model_dump() for a in image.annotations],
        "current_annotations": [a.model_dump() for a in current],
        "predictions": [p.model_dump() for p in image.predictions],
        "issues": [i.model_dump(mode="json") for i in issues],
    }


# ---------- apply / undo ----------
@router.get("/reports/{report_id}/issues/{issue_id}/fix")
def fix_preview(report_id: str, issue_id: str):
    report = core._load(report_id)
    issue = _issue(report, issue_id)
    original, suggested, reason = build_fix(report, issue)
    fixable = reason is None
    return {"issue_id": issue_id, "fixable": fixable, "action": issue.fix_action if fixable else None,
            "fix_status": issue.fix_status, "original": original, "suggested": suggested,
            "reason_if_not_fixable": reason}


def _check_source(report: AuditReport, issue: Issue, original: Optional[dict]) -> None:
    """409 source_changed if the label line the fix edits is no longer what the audit read."""
    if original is None:
        return
    root = core.dataset_root(report)
    image = next(im for im in report.images if im.image_id == issue.image_id)
    lbl = root / label_path_for(image.path) if root else None
    if lbl is None or not lbl.is_file():
        raise err(409, "source_changed", "The label file is no longer where the audit found it.")
    text = lbl.read_text(encoding="utf-8", errors="replace")
    if not label_line_matches(text, original["line_no"], original["class_name"], BBox(**original["bbox"]),
                              report.dataset.class_names):
        raise err(409, "source_changed", "The label file changed on disk since the audit. Re-run the audit.")


@router.post("/reports/{report_id}/issues/{issue_id}/apply")
def apply_fix(report_id: str, issue_id: str):
    _writable(report_id)
    with core.STATE_LOCK:
        report = core._load(report_id)
        issue = _issue(report, issue_id)
        original, suggested, reason = build_fix(report, issue)
        if reason is not None:
            raise err(409, "not_fixable", reason)
        changes = core._changes(report_id)
        active = next((c for c in changes if c["issue_id"] == issue_id and c["undone_at"] is None), None)
        already = active is not None
        if not already:
            _check_source(report, issue, original)
            active = {"change_id": f"CHG-{len(changes) + 1:04d}", "issue_id": issue_id, "image_id": issue.image_id,
                      "action": issue.fix_action, "original": original, "suggested": suggested,
                      "applied_at": _now(), "undone_at": None}
            changes.append(active)
            core._write_json(core._fixes_path(report_id), {"changes": changes})
        reviews = core._read_json(core._reviews_path(report_id), {})
        reviews[issue_id] = ReviewStatus.APPROVED.value  # applying a fix confirms the issue
        core._write_json(core._reviews_path(report_id), reviews)
        report = core._load(report_id)
    return {"issue_id": issue_id, "fix_status": "applied", "review_status": "approved",
            "already_applied": already, "change_id": active["change_id"], "action": active["action"],
            "original": active["original"], "suggested": active["suggested"],
            "image_status": _image_status_of(report, issue.image_id)}


@router.post("/reports/{report_id}/issues/{issue_id}/undo")
def undo_fix(report_id: str, issue_id: str):
    _writable(report_id)
    with core.STATE_LOCK:
        report = core._load(report_id)
        issue = _issue(report, issue_id)
        changes = core._changes(report_id)
        active = next((c for c in changes if c["issue_id"] == issue_id and c["undone_at"] is None), None)
        if active is None:
            raise err(409, "nothing_to_undo", "This issue has no applied fix.")
        active["undone_at"] = _now()
        core._write_json(core._fixes_path(report_id), {"changes": changes})
        report = core._load(report_id)  # review_status stays approved: confirmed, just not fixed
    return {"issue_id": issue_id, "fix_status": "none", "review_status": _issue(report, issue_id).review_status.value,
            "change_id": active["change_id"], "image_status": _image_status_of(report, issue.image_id)}


@router.get("/reports/{report_id}/changes")
def changes_log(report_id: str):
    core._load(report_id)  # 404 for unknown reports
    return {"items": core._changes(report_id)}


# ---------- corrected dataset (export + re-audit) ----------
def _unresolved(report: AuditReport) -> list[Issue]:
    """Flags not settled: no fix applied and not rejected as a false alarm."""
    return [i for i in report.issues if i.fix_status != "applied" and i.review_status != ReviewStatus.REJECTED]


def _data_yaml(src: Path, class_names: list[str]) -> bytes:
    data: dict = {}
    for name in ("data.yaml", "dataset.yaml"):
        if (src / name).is_file():
            data = yaml.safe_load((src / name).read_text(encoding="utf-8")) or {}
            break
    data = {k: v for k, v in data.items() if k not in ("download",)}
    data["path"] = "."  # relative to wherever the ZIP is unpacked
    data.setdefault("train", "images")
    data["names"] = list(class_names)
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True).encode("utf-8")


def build_corrected(report: AuditReport, active: list[dict], src: Path, mode: str, quarantine: bool = True):
    """List what the corrected dataset holds: [(arcname, Path | bytes)], plus counts.

    Untouched label files are listed as their source Path, so they are copied byte for byte.
    """
    groups = _by_image(report)
    names = report.dataset.class_names
    entries: list[tuple[str, Path | bytes]] = []
    n = Counter()
    for im in report.images:
        st = image_status(groups.get(im.image_id, []))
        if mode == "clean_only" and st not in ("no_issues_flagged", "corrected"):
            n["images_excluded"] += 1
            continue
        img_src, lbl_rel = src / im.path, label_path_for(im.path)
        lbl_src = src / lbl_rel
        if st == "quarantined":
            n["quarantined_images"] += 1
            if quarantine:
                entries.append((f"quarantine/{im.path}", img_src))
                if lbl_src.is_file():
                    entries.append((f"quarantine/{lbl_rel}", lbl_src))
            continue
        if not img_src.is_file():
            n["missing_files"] += 1
            continue
        entries.append((im.path, img_src))
        n["images_in_zip"] += 1
        mine = [c for c in active if c["image_id"] == im.image_id and c["action"] in LABEL_ACTIONS]
        if mine:
            text = lbl_src.read_text(encoding="utf-8", errors="replace") if lbl_src.is_file() else ""
            entries.append((lbl_rel, corrected_label_text(text, mine, names).encode("utf-8")))
            n["labels_changed"] += len(mine)
        elif lbl_src.is_file():
            entries.append((lbl_rel, lbl_src))
    entries.append(("data.yaml", _data_yaml(src, names)))
    counts = {k: n.get(k, 0) for k in ("images_in_zip", "labels_changed", "quarantined_images")}
    counts["unresolved_issues"] = len(_unresolved(report))
    counts["images_excluded"] = n.get("images_excluded", 0)
    return entries, counts


def _unresolved_csv(report: AuditReport) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["issue_id", "image", "type", "source", "severity", "priority", "confidence", "class",
                "suggested_class", "related_image", "review_status", "why_unresolved", "message"])
    for i in sorted(_unresolved(report), key=lambda x: -x.priority_score):
        why = "pending review" if i.review_status == ReviewStatus.PENDING else (
            "approved, no automatic fix" if not i.fixable else "approved, fix not applied")
        w.writerow([i.issue_id, i.image_id, i.type.value, i.source.value, i.severity.value,
                    round(i.priority_score, 3), "" if i.confidence is None else round(i.confidence, 3),
                    i.class_name or "", i.suggested_class or "", i.related_image_id or "",
                    i.review_status.value, why, i.message])
    return buf.getvalue().encode("utf-8")


def _readme(report_id: str, report: AuditReport, mode: str, counts: dict, created: str) -> bytes:
    p = report.profile or AuditProfile()
    lines = [
        "DataLens AI - corrected dataset export",
        "=======================================",
        "",
        f"Report:   {report_id}  (dataset '{report.dataset.name}', audited {report.created_at})",
        f"Exported: {created}   mode: {mode}",
        "",
        "Profile used for the audit:",
        f"  name: {p.name}",
        f"  allowed_classes: {'all' if p.allowed_classes is None else ', '.join(p.allowed_classes)}",
        f"  min_box_pixels: {p.min_box_pixels}",
        f"  empty_label_policy: {p.empty_label_policy}",
        f"  ai_confidence: {p.ai_confidence}",
        "",
        "What is in this ZIP:",
        "  images/, labels/           the dataset; label files with an applied fix are rewritten,",
        "                             every other file is an exact copy of the original",
        "  data.yaml                  class names and splits (path: . = this folder)",
        "  quarantine/                photos moved aside by a quarantine fix, with their labels untouched",
        "  corrections_manifest.json  every fix that is applied in this ZIP (undone fixes are left out)",
        "  unresolved_issues.csv      flags still open: pending review, or approved with no automatic fix",
        "",
        "Counts: " + ", ".join(f"{k}={v}" for k, v in counts.items()),
        "",
        "Limits:",
        "  - Flags are suspected issues from rule checks and a COCO-pretrained detector, reviewed by a person.",
        "  - Images with no issues flagged are not guaranteed correct.",
        "  - Applying a suggestion does not prove it is the right fix; a reviewer approved it.",
        "  - The original dataset was not modified.",
    ]
    if mode == "clean_only":
        lines.insert(lines.index("Limits:") - 1,
                     "clean_only: only photos with no issues flagged or corrected are included.")
    return ("\n".join(lines) + "\n").encode("utf-8")


class ExportBody(BaseModel):
    mode: Literal["corrected", "clean_only"] = "corrected"


@router.post("/reports/{report_id}/export")
def export_dataset(report_id: str, body: Optional[ExportBody] = None):
    _writable(report_id)
    mode = (body or ExportBody()).mode
    report = core._load(report_id)
    src = core.dataset_root(report)
    if src is None:
        raise err(404, "not_found", f"dataset folder for '{report.dataset.name}' is not on this machine")
    active = core._active_changes(report_id)
    entries, counts = build_corrected(report, active, src, mode)
    created = _now()
    entries += [
        ("corrections_manifest.json", json.dumps({
            "report_id": report_id, "dataset": report.dataset.name, "created_at": created,
            "note": "Fixes applied in this export. Undone fixes are listed by GET /api/reports/{id}/changes only.",
            "items": active}, indent=2).encode("utf-8")),
        ("unresolved_issues.csv", _unresolved_csv(report)),
        ("README.txt", _readme(report_id, report, mode, counts, created)),
    ]
    out_dir = core.RUNS / report_id / "exports"
    with core.STATE_LOCK:
        meta_path = out_dir / "exports.json"
        metas = core._read_json(meta_path, {})
        export_id = f"EXP-{len(metas) + 1:04d}"
        out_dir.mkdir(parents=True, exist_ok=True)
        zpath = out_dir / f"{export_id}.zip"
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for arc, data in entries:
                if isinstance(data, Path):
                    z.write(data, arc)
                else:
                    z.writestr(arc, data)
        meta = {"export_id": export_id, "filename": f"{report.dataset.name}_{mode}.zip",
                "size_bytes": zpath.stat().st_size, "created_at": created, "mode": mode, "counts": counts,
                "download_url": f"/api/reports/{report_id}/exports/{export_id}/download"}
        metas[export_id] = meta
        core._write_json(meta_path, metas)
    return meta


@router.get("/reports/{report_id}/exports/{export_id}/download")
def download_export(report_id: str, export_id: str):
    core._report_path(report_id)  # validates the id
    if not re.fullmatch(r"EXP-\d{4}", export_id):
        raise err(404, "not_found", "export not found")
    meta = core._read_json(core.RUNS / report_id / "exports" / "exports.json", {}).get(export_id)
    zpath = core.RUNS / report_id / "exports" / f"{export_id}.zip"
    if meta is None or not zpath.is_file():
        raise err(404, "not_found", "export not found")
    return FileResponse(zpath, media_type="application/zip", filename=meta["filename"])


# ---------- re-audit, compare, verification, acceptance ----------
@router.post("/reports/{report_id}/reaudit")
def reaudit(report_id: str):
    _writable(report_id)
    report = core._load(report_id)
    src = core.dataset_root(report)
    if src is None:
        raise err(404, "not_found", f"dataset folder for '{report.dataset.name}' is not on this machine")
    entries, _ = build_corrected(report, core._active_changes(report_id), src, "corrected", quarantine=False)
    dest = core.RUNS / report_id / "reaudit" / report.dataset.name  # folder name = dataset name in the new report
    shutil.rmtree(dest, ignore_errors=True)
    for arc, data in entries:
        f = dest / arc
        f.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, Path):
            shutil.copyfile(data, f)
        else:
            f.write_bytes(data)
    return core._start(dest, report.model is not None, report.profile, parent_id=report_id)


def _side(rid: str, r: AuditReport) -> dict:
    s = r.summary
    return {"report_id": rid, "total_images": s.total_images, "flagged_images": s.flagged_images,
            "total_issues": s.total_issues, "quality_score": s.quality_score, "issues_by_type": s.issues_by_type}


def _compare(report_id: str) -> dict:
    before = core._load(report_id)
    link = core._read_json(core.RUNS / report_id / "reaudit.json", None)
    if not link or not core._report_path(link["report_id"]).is_file():
        raise err(404, "no_reaudit_yet", "No re-audit has finished for this report yet.")
    after = core._load(link["report_id"])
    key = lambda i: (i.image_id, i.type.value, i.class_name)  # noqa: E731
    b, a = Counter(map(key, before.issues)), Counter(map(key, after.issues))
    remaining = sum((b & a).values())
    return {"before": _side(report_id, before), "after": _side(link["report_id"], after),
            "issue_changes": {"resolved": sum(b.values()) - remaining, "remaining": remaining,
                              "newly_introduced": sum(a.values()) - remaining},
            "note": COMPARE_NOTE}


@router.get("/reports/{report_id}/compare")
def compare(report_id: str, if_exists: bool = False):
    """404 no_reaudit_yet before a re-audit, as in the contract. With ?if_exists=1 that case is a
    200 with null instead, so the page can ask "is there one?" without a red 404 in the console."""
    try:
        return _compare(report_id)
    except HTTPException as e:
        if if_exists and isinstance(e.detail, dict) and e.detail.get("code") == "no_reaudit_yet":
            return None
        raise


GT_PATH = core.ROOT / "benchmarks" / "ground_truth.json"
GT_DATASET, GT_ORIGINAL = "coco128_injected", "coco128"
FIX_FOR_TYPE = {"missing_annotation": "add_label", "wrong_class": "change_class", "bad_box_position": "move_box",
                "corrupt_image": "quarantine_image", "invalid_annotation": "quarantine_image"}


def _read_labels(path: Path) -> list[tuple[int, BBox]]:
    out = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            p = line.split()
            try:
                out.append((int(float(p[0])), BBox.from_yolo(*(float(x) for x in p[1:5]))))
            except (ValueError, IndexError, TypeError):
                continue
    return out


def _verification(report_id: str) -> dict:
    report = core._load(report_id)
    if report.dataset.name != GT_DATASET or not GT_PATH.is_file() or not (core.DATASETS / GT_ORIGINAL).is_dir():
        return {"available": False, "reason": "This dataset has no ground truth."}
    truth = json.loads(GT_PATH.read_text(encoding="utf-8"))
    active = core._active_changes(report_id)
    groups = _by_image(report)
    images = {im.image_id: im for im in report.images}

    def fixed(gt: dict) -> bool:
        iid, t = gt["image_id"], gt["type"]
        if iid not in images:
            return False
        if t in ("corrupt_image", "invalid_annotation", "duplicate_image", "near_duplicate_image"):
            return image_status(groups.get(iid, [])) == "quarantined"
        cur = [(a.class_id, a.bbox) for a in current_annotations(report, images[iid], active)]
        box = BBox(**dict(zip(("x1", "y1", "x2", "y2"), gt["box"])))
        has = lambda cls, b, thr: any(c == cls and bb.iou(b) >= thr for c, bb in cur)  # noqa: E731
        if t == "missing_annotation":
            m = re.search(r"class (\d+)", gt.get("detail", ""))
            return bool(m) and has(int(m.group(1)), box, 0.5)
        if t == "wrong_class":
            m = re.search(r"class (\d+) -> (\d+)", gt.get("detail", ""))
            return bool(m) and has(int(m.group(1)), box, 0.5) and not has(int(m.group(2)), box, 0.5)
        if t == "bad_box_position":
            orig = BBox(**dict(zip(("x1", "y1", "x2", "y2"), gt["original_box"])))
            planted = [a for a in images[iid].annotations if a.bbox.iou(box) >= 0.99]
            if not planted:
                return False
            cls = planted[0].class_id
            return has(cls, orig, 0.5) and not has(cls, box, 0.9)
        return False

    fixed_n = sum(fixed(g) for g in truth)
    planted_for = {(g["image_id"], FIX_FOR_TYPE.get(g["type"])) for g in truth}
    wrongly = sum(1 for c in active if (c["image_id"], c["action"]) not in planted_for)
    return {"available": True,
            "method": ("Compared corrected labels with the original untouched COCO128 labels "
                       "(a box counts as fixed at IoU >= 0.5 with the original; quarantine fixes "
                       "count only for corrupt or invalid files)."),
            "planted_errors": len(truth), "fixed_correctly": fixed_n, "still_wrong": len(truth) - fixed_n,
            "wrongly_changed": wrongly}


@router.get("/reports/{report_id}/verification")
def verification(report_id: str):
    return _verification(report_id)


def _benchmark_sentence() -> str:
    try:
        o = json.loads((core.ROOT / "benchmarks" / "results.json").read_text(encoding="utf-8"))["overall"]
        return (f"Images with no issues flagged are not guaranteed correct: the tool found "
                f"{o['matched']} of {o['injected']} planted errors in our benchmark.")
    except Exception:
        return "Images with no issues flagged are not guaranteed correct."


@router.get("/reports/{report_id}/acceptance")
def acceptance(report_id: str):
    report = core._load(report_id)
    issues = report.issues
    rs = Counter(i.review_status.value for i in issues)
    changes = core._changes(report_id)
    active = [c for c in changes if c["undone_at"] is None]
    unresolved = _unresolved(report)
    try:
        cmp = _compare(report_id)
    except Exception:
        cmp = None
    ver = _verification(report_id)
    m = report.model
    decided = rs.get("approved", 0) + rs.get("rejected", 0)
    return {
        "generated_at": _now(),
        "report_id": report_id,
        "dataset": {"name": report.dataset.name, "num_images": report.dataset.num_images,
                    "num_annotations": report.dataset.num_annotations},
        "profile": (report.profile or AuditProfile()).model_dump(),
        "model": {"name": m.name, "weights": m.weights, "flag_threshold": m.flag_threshold} if m else None,
        "review": {"total_issues": len(issues), "approved": rs.get("approved", 0), "rejected": rs.get("rejected", 0),
                   "pending": rs.get("pending", 0),
                   "coverage_pct": round(100 * decided / len(issues), 1) if issues else 0.0},
        "corrections": {"applied": len(active), "undone": sum(1 for c in changes if c["undone_at"]),
                        "by_action": dict(Counter(c["action"] for c in active))},
        "unresolved": {"count": len(unresolved), "by_type": dict(Counter(i.type.value for i in unresolved))},
        "compare": cmp,
        "verification": ver if ver.get("available") else None,
        "limits": [
            _benchmark_sentence(),
            "The detector was pretrained on COCO, so the benchmark is not proof it works on unseen data.",
            "Applying a suggestion does not prove it is the right fix; a reviewer approved it.",
        ],
    }
