"""Round 2 API (docs/API_CONTRACT_V1.md) on a 5-photo fixture: tests/fixtures/mini.

AI issues are added by hand (the detector finds nothing in noise pictures), so these
tests check the fix / export / gallery machinery, not the detector.
"""
import hashlib
import io
import shutil
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import server.app as s
from backend.dataset import load_yolo_dataset
from backend.fixes import annotate_static
from backend.pipeline import apply_profile_to_ai, run_audit
from shared.schema import (AuditProfile, BBox, ImageRecord, Issue, IssueType, Severity, Source,
                           save_report)

FIXTURE = Path(__file__).parent / "fixtures" / "mini"
client = TestClient(s.app)
A, B = "images/train/a.jpg", "images/train/b.jpg"


def _hashes(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.md5(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def _ai(image_id, type_, conf, **kw) -> Issue:
    return Issue(issue_id="", image_id=image_id, type=type_, source=Source.AI, severity=Severity.HIGH,
                 priority_score=conf, confidence=conf, message="test", **kw)


def make_report(dataset: Path, runs: Path, rid: str = "t1") -> str:
    """Rule audit of the fixture + three hand-made AI issues, saved as runs/<rid>."""
    r = run_audit(dataset, use_ai=False)
    a = next(im for im in r.images if im.image_id == A)
    cat, car = a.annotations  # line 1 cat, line 2 car
    extra = [
        _ai(A, IssueType.WRONG_CLASS, 0.9, class_name="cat", suggested_class="dog", bbox=cat.bbox),
        _ai(A, IssueType.BAD_BOX_POSITION, 0.75, class_name="car", bbox=car.bbox,
            suggested_bbox=BBox(x1=0.6, y1=0.6, x2=0.9, y2=0.9)),
        _ai(B, IssueType.MISSING_ANNOTATION, 0.85, class_name="cat", bbox=BBox(x1=0.05, y1=0.05, x2=0.4, y2=0.4)),
    ]
    issues = extra + r.issues
    for n, i in enumerate(issues, 1):
        i.issue_id = f"ISS-{n:04d}"
        annotate_static(i)
    r.issues = issues
    save_report(r, runs / rid / "audit_report.json")
    return rid


def ids(report: dict) -> dict[str, str]:
    return {i["type"]: i["issue_id"] for i in report["issues"]}


@pytest.fixture
def env(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    monkeypatch.setattr(s, "RUNS", runs)
    data = tmp_path / "datasets"
    shutil.copytree(FIXTURE, data / "mini")
    monkeypatch.setattr(s, "DATASETS", data)
    rid = make_report(data / "mini", runs)
    return {"rid": rid, "data": data / "mini", "runs": runs, "tmp": tmp_path}


def test_report_has_round2_fields(env):
    r = client.get(f"/api/reports/{env['rid']}").json()
    by = {i["type"]: i for i in r["issues"]}
    assert by["wrong_class"]["confidence_tier"] == "high"
    assert by["bad_box_position"]["confidence_tier"] == "review"
    assert by["empty_label"]["confidence_tier"] is None
    assert by["wrong_class"]["fixable"] and by["wrong_class"]["fix_action"] == "change_class"
    assert by["corrupt_image"]["fix_action"] == "quarantine_image"
    assert not by["empty_label"]["fixable"] and by["empty_label"]["fix_action"] is None
    assert all(i["fix_status"] == "none" for i in r["issues"])
    assert r["profile"]["name"] == "Default" and r["parent_report_id"] is None


def test_preview(env):
    rid, i = env["rid"], ids(client.get(f"/api/reports/{env['rid']}").json())
    p = client.get(f"/api/reports/{rid}/issues/{i['wrong_class']}/fix").json()
    assert p["fixable"] and p["action"] == "change_class"
    assert p["original"]["class_name"] == "cat" and p["original"]["line_no"] == 1
    assert p["suggested"]["class_name"] == "dog" and p["suggested"]["bbox"] == p["original"]["bbox"]
    add = client.get(f"/api/reports/{rid}/issues/{i['missing_annotation']}/fix").json()
    assert add["original"] is None and add["suggested"]["class_name"] == "cat"
    q = client.get(f"/api/reports/{rid}/issues/{i['corrupt_image']}/fix").json()
    assert q["action"] == "quarantine_image" and q["original"] is None and q["suggested"] is None
    no = client.get(f"/api/reports/{rid}/issues/{i['empty_label']}/fix").json()
    assert not no["fixable"] and no["action"] is None and no["reason_if_not_fixable"]


def test_apply_is_idempotent_and_undo_keeps_approved(env):
    rid, i = env["rid"], ids(client.get(f"/api/reports/{env['rid']}").json())
    url = f"/api/reports/{rid}/issues/{i['wrong_class']}"
    first = client.post(url + "/apply").json()
    assert first["fix_status"] == "applied" and first["review_status"] == "approved"
    assert first["already_applied"] is False and first["change_id"] == "CHG-0001"
    second = client.post(url + "/apply").json()
    assert second["already_applied"] is True and second["change_id"] == "CHG-0001"
    assert len(client.get(f"/api/reports/{rid}/changes").json()["items"]) == 1
    assert first["image_status"] == "pending"  # the bad box on the same photo is still pending
    undo = client.post(url + "/undo").json()
    assert undo["fix_status"] == "none" and undo["review_status"] == "approved"
    log = client.get(f"/api/reports/{rid}/changes").json()["items"]
    assert log[0]["undone_at"] is not None
    again = client.post(url + "/undo")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "nothing_to_undo"
    issue = next(x for x in client.get(f"/api/reports/{rid}").json()["issues"] if x["issue_id"] == i["wrong_class"])
    assert issue["review_status"] == "approved" and issue["fix_status"] == "none"


def test_error_codes(env):
    rid, i = env["rid"], ids(client.get(f"/api/reports/{env['rid']}").json())
    r = client.post(f"/api/reports/{rid}/issues/{i['empty_label']}/apply")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_fixable"
    r = client.post("/api/reports/mock/issues/ISS-0001/apply")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "mock_report_readonly"
    for path in ("/issues/ISS-0001/undo", "/export", "/reaudit"):
        assert client.post("/api/reports/mock" + path).json()["detail"]["code"] == "mock_report_readonly"
    r = client.post(f"/api/reports/{rid}/issues/ISS-9999/apply")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_found"
    r = client.get("/api/reports/nope")
    assert r.status_code == 404 and r.json()["detail"] == {"code": "not_found", "message": "report 'nope' not found"}
    r = client.post("/api/audit", json={"dataset_path": "datasets/mini", "profile": {"ai_confidence": 2}})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_request"
    r = client.post("/api/audit", json={"dataset_path": "datasets/mini", "profile": {"allowed_classes": ["zebra"]}})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_request"
    r = client.get(f"/api/reports/{rid}/compare")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "no_reaudit_yet"
    r = client.get(f"/api/reports/{rid}/compare?if_exists=1")
    assert r.status_code == 200 and r.json() is None


def test_source_changed(env):
    rid, i = env["rid"], ids(client.get(f"/api/reports/{env['rid']}").json())
    (env["data"] / "labels/train/a.txt").write_text("1 0.3 0.3 0.4 0.4\n")
    r = client.post(f"/api/reports/{rid}/issues/{i['wrong_class']}/apply")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "source_changed"


def test_gallery_and_image_detail(env):
    rid, i = env["rid"], ids(client.get(f"/api/reports/{env['rid']}").json())
    client.post(f"/api/reports/{rid}/issues/{i['missing_annotation']}/apply")
    client.post(f"/api/reports/{rid}/issues/{i['corrupt_image']}/apply")
    g = client.get(f"/api/reports/{rid}/gallery").json()
    assert g["total"] == 5
    assert g["counts_by_status"] == {"no_issues_flagged": 1, "pending": 2, "confirmed": 0,
                                     "corrected": 1, "quarantined": 1}
    assert g["items"][0]["top_priority"] >= g["items"][-1]["top_priority"]
    p = client.get(f"/api/reports/{rid}/gallery?status=pending,corrected&sort=name").json()
    assert p["total"] == 3 and [x["path"] for x in p["items"]] == sorted(x["path"] for x in p["items"])
    assert p["counts_by_status"] == g["counts_by_status"]  # filters never change the tab badges
    assert client.get(f"/api/reports/{rid}/gallery?type=wrong_class").json()["total"] == 1
    assert client.get(f"/api/reports/{rid}/gallery?q=e.jpg").json()["items"][0]["status"] == "no_issues_flagged"
    bad = client.get(f"/api/reports/{rid}/gallery?status=good")
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "bad_request"
    d = client.get(f"/api/reports/{rid}/image-detail", params={"image_id": B}).json()
    assert d["image"]["status"] == "corrected" and d["image"]["counts"]["applied"] == 1
    assert len(d["original_annotations"]) == 1 and len(d["current_annotations"]) == 2
    assert client.get(f"/api/reports/{rid}/image-detail", params={"image_id": "x.jpg"}).status_code == 404


def test_export_zip_reloads_with_fix_and_originals_untouched(env):
    rid, data = env["rid"], env["data"]
    before = _hashes(data)
    i = ids(client.get(f"/api/reports/{rid}").json())
    for t in ("wrong_class", "missing_annotation", "corrupt_image"):
        assert client.post(f"/api/reports/{rid}/issues/{i[t]}/apply").status_code == 200
    meta = client.post(f"/api/reports/{rid}/export", json={"mode": "corrected"}).json()
    assert meta["export_id"] == "EXP-0001" and meta["filename"] == "mini_corrected.zip"
    assert meta["counts"] == {"images_in_zip": 4, "labels_changed": 2, "quarantined_images": 1,
                              "unresolved_issues": 2, "images_excluded": 0}
    resp = client.get(meta["download_url"])
    assert resp.status_code == 200 and resp.headers["content-type"] == "application/zip"
    assert "attachment" in resp.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(resp.content))
    names = set(z.namelist())
    for must in ("data.yaml", "corrections_manifest.json", "unresolved_issues.csv", "README.txt",
                 "quarantine/images/train/d.jpg", "quarantine/labels/train/d.txt"):
        assert must in names, must
    assert "images/train/d.jpg" not in names
    out = env["tmp"] / "unzipped"
    z.extractall(out)
    info, images, _ = load_yolo_dataset(out)
    a = next(im for im in images if im.image_id == A)
    assert [x.class_name for x in a.annotations] == ["dog", "car"]  # the class fix is in the ZIP
    b = next(im for im in images if im.image_id == B)
    assert {x.class_name for x in b.annotations} == {"dog", "cat"}  # the added label is in the ZIP
    assert z.read("labels/train/e.txt") == (data / "labels/train/e.txt").read_bytes()  # untouched = identical
    assert z.read("images/train/a.jpg") == (data / "images/train/a.jpg").read_bytes()
    assert _hashes(data) == before  # the original dataset was never modified
    assert "wrong_class" not in z.read("unresolved_issues.csv").decode()


def test_export_clean_only(env):
    rid = env["rid"]
    meta = client.post(f"/api/reports/{rid}/export", json={"mode": "clean_only"}).json()
    assert meta["counts"]["images_in_zip"] == 1 and meta["counts"]["images_excluded"] == 4
    names = zipfile.ZipFile(io.BytesIO(client.get(meta["download_url"]).content)).namelist()
    assert "images/train/e.jpg" in names and "images/train/a.jpg" not in names
    assert client.get(f"/api/reports/{rid}/exports/EXP-0009/download").status_code == 404


def test_same_image_different_profiles():
    strict = AuditProfile(name="Strict", min_box_pixels=40, empty_label_policy="flag")
    relaxed = AuditProfile(name="Relaxed", min_box_pixels=4, empty_label_policy="allow")
    r1 = run_audit(FIXTURE, use_ai=False, profile=strict)
    r2 = run_audit(FIXTURE, use_ai=False, profile=relaxed)
    on_b = lambda r: [i for i in r.issues if i.image_id == B]  # noqa: E731
    assert [i.type.value for i in on_b(r1)] == ["invalid_annotation"] and on_b(r2) == []
    assert on_b(r1)[0].rule_applied == "min_box_pixels=40: box is 10 px"
    assert any(i.type.value == "empty_label" for i in r1.issues)
    assert not any(i.type.value == "empty_label" for i in r2.issues)
    assert r1.profile.name == "Strict" and r2.profile.name == "Relaxed"


def test_profile_rules_on_ai_flags():
    im = ImageRecord(image_id="x", path="x", width=100, height=100)
    small = _ai("x", IssueType.MISSING_ANNOTATION, 0.9, class_name="car", bbox=BBox(x1=0, y1=0, x2=0.1, y2=0.1))
    big = _ai("x", IssueType.MISSING_ANNOTATION, 0.9, class_name="dog", bbox=BBox(x1=0, y1=0, x2=0.5, y2=0.5))
    swap = _ai("x", IssueType.WRONG_CLASS, 0.9, class_name="car", suggested_class="dog")
    kept = apply_profile_to_ai([small.model_copy(), big.model_copy(), swap.model_copy()], [im],
                               AuditProfile(min_box_pixels=20))
    assert [k.class_name for k in kept] == ["dog", "car"]  # the 10 px car needs no label at min 20 px
    assert kept[0].rule_applied == "min_box_pixels=20: object is 50 px"
    kept = apply_profile_to_ai([small.model_copy(), big.model_copy(), swap.model_copy()], [im],
                               AuditProfile(allowed_classes=["car"]))
    assert [k.class_name for k in kept] == ["car"]  # dog is out of scope, so is the car->dog swap
    assert apply_profile_to_ai([big.model_copy()], [im], AuditProfile())[0].rule_applied is None


def test_datasets_and_default_profile(env):
    ds = client.get("/api/datasets").json()
    assert ds[0]["name"] == "mini" and ds[0]["class_names"] == ["cat", "dog", "car"]
    assert client.get("/api/profile/default").json() == {
        "name": "Default", "allowed_classes": None, "min_box_pixels": 4,
        "empty_label_policy": "flag", "ai_confidence": 0.7}


def _wait(job_id: str) -> dict:
    for _ in range(200):
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("done", "error"):
            return j
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_profile_audit_job(env):
    prof = {"name": "Project B", "allowed_classes": ["car"], "min_box_pixels": 40,
            "empty_label_policy": "allow", "ai_confidence": 0.7}
    j = _wait(client.post("/api/audit", json={"dataset_path": "datasets/mini", "use_ai": False,
                                              "profile": prof}).json()["job_id"])
    assert j["status"] == "done", j
    r = client.get(f"/api/reports/{j['report_id']}").json()
    assert r["profile"] == prof
    assert {i["type"] for i in r["issues"]} == {"corrupt_image", "invalid_annotation"}


def test_reaudit_compare_acceptance(env):
    rid = env["rid"]
    i = ids(client.get(f"/api/reports/{rid}").json())
    client.post(f"/api/reports/{rid}/issues/{i['corrupt_image']}/apply")
    client.patch(f"/api/reports/{rid}/issues/{i['empty_label']}", json={"review_status": "rejected"})
    j = _wait(client.post(f"/api/reports/{rid}/reaudit").json()["job_id"])
    assert j["status"] == "done", j
    after = client.get(f"/api/reports/{j['report_id']}").json()
    assert after["parent_report_id"] == rid and after["dataset"]["name"] == "mini"
    c = client.get(f"/api/reports/{rid}/compare").json()
    assert c["before"]["total_images"] == 5 and c["after"]["total_images"] == 4  # d.jpg quarantined
    assert c["issue_changes"]["resolved"] == 4  # corrupt photo gone; hand-made AI flags not re-raised (no AI)
    assert c["issue_changes"]["remaining"] == 1 and c["issue_changes"]["newly_introduced"] == 0
    acc = client.get(f"/api/reports/{rid}/acceptance").json()
    assert acc["review"] == {"total_issues": 5, "approved": 1, "rejected": 1, "pending": 3, "coverage_pct": 40.0}
    assert acc["corrections"] == {"applied": 1, "undone": 0, "by_action": {"quarantine_image": 1}}
    assert acc["unresolved"]["count"] == 3 and acc["compare"]["after"]["report_id"] == j["report_id"]
    assert acc["verification"] is None and acc["model"] is None and len(acc["limits"]) == 3
    assert client.get(f"/api/reports/{rid}/verification").json() == {
        "available": False, "reason": "This dataset has no ground truth."}
