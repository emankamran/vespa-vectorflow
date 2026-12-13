"""Deploy the SearchLab Vespa application package to a local config server.

Zips the ``vespa/`` directory (application package files must sit at the zip
root) and POSTs it to the config server deploy API on port 19071. This is a
dev-time script: the backend never needs config-server credentials.

Usage:
    python scripts/deploy_vespa.py [--url http://localhost:19071] [--package vespa]

Implementation note: on the pinned Vespa version (8.797.12) the working
deploy endpoint is ``/application/v2/tenant/default/prepareandactivate``.
The script tries it first and falls back to the older v4 path; the config
server's response is reported verbatim either way.
"""

from __future__ import annotations

import argparse
import io
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

APP_FILES = ("services.xml", "hosts.xml")


def build_package_zip(package_dir: Path) -> bytes:
    """Zip the application package with services.xml/hosts.xml/schemas at root."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in APP_FILES:
            path = package_dir / name
            if not path.is_file():
                raise FileNotFoundError(f"missing required file: {path}")
            zf.write(path, arcname=name)
        schemas_dir = package_dir / "schemas"
        if not schemas_dir.is_dir():
            raise FileNotFoundError(f"missing schemas directory: {schemas_dir}")
        for sd in sorted(schemas_dir.glob("*.sd")):
            zf.write(sd, arcname=f"schemas/{sd.name}")
    return buffer.getvalue()


def post_deploy(url: str, payload: bytes) -> tuple[int, str]:
    """POST the zip to the deploy API. Returns (status, response_text)."""
    request = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/zip"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:19071", help="config server base URL")
    parser.add_argument("--package", default="vespa", help="application package directory")
    args = parser.parse_args()

    package_dir = Path(args.package)
    if not package_dir.is_dir():
        print(f"error: package directory not found: {package_dir}", file=sys.stderr)
        return 2

    payload = build_package_zip(package_dir)
    print(f"packaged {len(payload)} bytes from {package_dir}/")

    paths = (
        # v2 verified working on Vespa 8.797.12 (v4 returns 404 there;
        # kept as a fallback for older versions).
        "/application/v2/tenant/default/prepareandactivate",
        "/application/v4/tenant/default/application/default/prepareandactivate",
    )
    for path in paths:
        target = args.url.rstrip("/") + path
        status, body = post_deploy(target, payload)
        print(f"POST {target} -> {status}\n{body.strip()}")
        if status < 400:
            return 0
        if status == 404:
            print("endpoint not found, trying next path...")
            continue
        return 1

    print("error: no deploy endpoint accepted the package", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
