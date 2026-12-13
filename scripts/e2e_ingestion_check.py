"""Phase 2 live end-to-end check against the running stack.

Usage: python scripts/e2e_ingestion_check.py
Assumes: docker compose up (all services) + app package deployed.
"""

from __future__ import annotations

import json
import time
import urllib.request
import urllib.error
import uuid

BASE = "http://localhost:8000/api/v1"


def request(path: str, data=None, method=None, headers=None):
    url = f"{BASE}{path}"
    body = None
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    if data is not None:
        body = json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def make_pdf(title: str) -> bytes:
    """Minimal valid single-page PDF containing a text line."""
    text = f"({title} benchmark document for search ingestion.)"
    content = (
        "BT /F1 12 Tf 72 720 Td "
        + text.encode("ascii", "ignore").decode() + " Tj ET"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n"
        + content.encode() + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects)+1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    ).encode()
    return out


def multipart(files: list[tuple[str, bytes]]) -> tuple[str, bytes]:
    boundary = "----searchlab" + uuid.uuid4().hex
    body = b""
    for name, data in files:
        filename = name
        body += (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="files"; '
            f'filename="{filename}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n"
        ).encode() + data + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return boundary, body


def upload(files: list[tuple[str, bytes]]):
    boundary, body = multipart(files)
    req = urllib.request.Request(
        f"{BASE}/documents/upload",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def wait_for_jobs(job_ids: list[str], timeout_s: float = 120.0) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        _, jobs = request("/documents/jobs?limit=50")
        by_id = {j["id"]: j for j in jobs}
        if all(by_id.get(j, {}).get("status") in
               ("indexed", "failed", "duplicate") for j in job_ids):
            return {j: by_id[j]["status"] for j in job_ids}
        time.sleep(1)
    return {j: "timeout" for j in job_ids}


def main() -> int:
    # 1. system status — Vespa + embedding model must be up
    _, status = request("/system/status")
    print("status: vespa =", status["vespa"]["status"],
          "| embedding =", status["embedding_model"]["status"])
    assert status["vespa"]["status"] == "up", "Vespa must be up"
    assert status["embedding_model"]["status"] == "up", \
        "embedding model must be available in the container"

    # 2. upload four real files
    files = [
        ("distributed-systems.txt",
         b"Distributed systems coordinate multiple nodes to provide scalable "
         b"and fault-tolerant services. Consensus protocols like Raft and "
         b"Paxos ensure consistency across replicas.\n"),
        ("vector-search.md",
         b"# Vector Search\n\nDense embeddings capture semantic similarity "
         b"for nearest neighbor retrieval using HNSW indexes.\n"),
        ("services.csv",
         b"service,team\nsearch-core,platform\nranking,ml\n"),
        ("benchmark.pdf", make_pdf("SearchLab ingestion")),
    ]
    code, body = upload(files)
    assert code == 202, f"upload failed: {code} {body}"
    job_ids = [j["id"] for j in body["jobs"]]
    print("upload accepted:", len(job_ids), "jobs")

    # 3. wait for ingestion
    statuses = wait_for_jobs(job_ids)
    print("job statuses:", statuses)
    assert all(s == "indexed" for s in statuses.values()), statuses

    # 4. duplicate detection — re-upload the same txt content
    code, body = upload([("copy.txt", files[0][1])])
    dup_job = body["jobs"][0]["id"]
    statuses = wait_for_jobs([dup_job])
    print("duplicate upload status:", statuses[dup_job])
    assert statuses[dup_job] == "duplicate"

    # 5. invalid file → failed job with a meaningful error
    code, body = upload([("payload.exe", b"MZ\x90\x00")])
    exe_job = body["jobs"][0]
    print("invalid upload status:", exe_job["status"], "|", exe_job["error"])
    assert exe_job["status"] == "failed" and "Unsupported" in exe_job["error"]

    # 6. list
    _, listing = request("/documents?limit=100")
    print("listed:", listing["total"], "documents")
    assert listing["total"] >= 4
    sample = listing["documents"][0]
    assert "embedding" not in sample, "short summary must not include the tensor"
    assert sample["title"], "short summary should include title"

    # 7. detail
    doc_id = listing["documents"][0]["id"]
    code, detail = request(f"/documents/{doc_id}")
    print("detail:", detail["title"], "| content head:", detail["content"][:40])
    assert code == 200 and detail["content"]

    # 8. delete + 404 semantics
    code, _ = request(f"/documents/{doc_id}", method="DELETE")
    assert code == 200
    code, _ = request(f"/documents/{doc_id}")
    assert code == 404, f"deleted doc should 404, got {code}"

    # 9. stats
    _, stats = request("/documents/stats")
    print("stats: total =", stats["total_documents"],
          "| categories =", {c["category"]: c["count"] for c in stats["categories"]},
          "| jobs =", stats["jobs"])
    assert stats["total_documents"] >= 3

    print("\nE2E OK — ingestion, dedupe, listing, detail, delete, stats all verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
