import time

from fastapi.testclient import TestClient

from server.app import app

client = TestClient(app)


def test_list_and_get_mock_report():
    reports = client.get("/api/reports").json()
    assert any(r["id"] == "mock" and r["is_mock"] for r in reports)
    r = client.get("/api/reports/mock").json()
    assert r["summary"]["total_issues"] == len(r["issues"])


def test_bad_ids_rejected():
    assert client.get("/api/reports/does-not-exist").status_code == 404
    assert client.get("/api/reports/..%2Fsecret").status_code in (400, 404)


def test_review_roundtrip(tmp_path, monkeypatch):
    import server.app as s
    monkeypatch.setattr(s, "RUNS", tmp_path)  # don't touch the real runs/ folder
    r = client.patch("/api/reports/mock/issues/ISS-0001", json={"review_status": "approved"})
    assert r.status_code == 200
    report = client.get("/api/reports/mock").json()
    assert next(i for i in report["issues"] if i["issue_id"] == "ISS-0001")["review_status"] == "approved"
    assert client.patch("/api/reports/mock/issues/NOPE", json={"review_status": "rejected"}).status_code == 404


def test_exports():
    csv_text = client.get("/api/reports/mock/export.csv").text
    assert csv_text.startswith("issue_id,image,type")
    assert client.get("/api/reports/mock/export.json").json()["schema_version"]


def test_image_path_traversal_blocked():
    assert client.get("/api/reports/mock/image", params={"path": "../../etc/passwd"}).status_code == 404


def test_audit_job_reports_unimplemented_pipeline_cleanly():
    # Passes both before (clean error) and after B implements the pipeline.
    r = client.post("/api/audit", json={"dataset_path": "datasets", "use_ai": False})
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    for _ in range(50):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert job["status"] in ("done", "error")
    assert client.post("/api/audit", json={"dataset_path": "../etc", "use_ai": False}).status_code == 400
