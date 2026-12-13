"""Build the SearchLab evaluation corpus from permissively-licensed docs.

Sources (sparse clones in a working directory; see DATASET.md):
  - Kubernetes documentation  (CC-BY-4.0)  kubernetes.io
  - Ray documentation        (Apache-2.0)  docs.ray.io
  - FastAPI documentation    (MIT)          fastapi.tiangolo.com

Deterministic selection: files are sorted by path and sampled with a fixed
stride to hit per-source caps, so the corpus is reproducible.

Usage:
    python scripts/build_corpus.py --source-dir /tmp/searchlab-corpus
        [--target-size 600] [--max-chars 10000]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SOURCES = [
    {
        "key": "kubernetes",
        "repo_dir": "k8s",
        "content_root": "content/en/docs",
        "url_base": "https://kubernetes.io/docs/",
        "license": "CC-BY-4.0",
        "license_url": "https://kubernetes.io/docs/contribute/style/",
        "share": 0.58,  # fraction of the target corpus
        "categories": {
            "concepts": "distributed-systems",
            "contribute": "software-engineering",
            "setup": "cloud-infrastructure",
            "tasks": "operations",
            "tutorials": "operations",
            "reference": "reference",
            "samples": "reference",
        },
        "default_category": "distributed-systems",
    },
    {
        "key": "ray",
        "repo_dir": "ray",
        "content_root": "doc/source",
        "url_base": "https://docs.ray.io/en/latest/",
        "license": "Apache-2.0",
        "license_url": "https://www.apache.org/licenses/LICENSE-2.0",
        "share": 0.25,
        "categories": {
            "ray-core": "distributed-computing",
            "data": "data-engineering",
            "train": "machine-learning",
            "tune": "machine-learning",
            "serve": "machine-learning",
            "rllib": "machine-learning",
            "cluster": "distributed-computing",
        },
        "default_category": "distributed-computing",
    },
    {
        "key": "fastapi",
        "repo_dir": "fastapi",
        "content_root": "docs/en/docs",
        "url_base": "https://fastapi.tiangolo.com/",
        "license": "MIT",
        "license_url": "https://github.com/tiangolo/fastapi/blob/master/LICENSE",
        "share": 0.17,
        "categories": {
            "tutorial": "web-engineering",
            "advanced": "web-engineering",
            "how-to": "web-engineering",
            "learn": "web-engineering",
        },
        "default_category": "web-engineering",
    },
]

FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
TITLE_FIELD = re.compile(r"^title:\s*[\"']?(.*?)[\"']?\s*$", re.MULTILINE)
H1 = re.compile(r"^#\s+(.+)$", re.MULTILINE)
HTML_TAG = re.compile(r"<[^>]+>")


def clean_markdown(raw: str) -> tuple[str | None, str]:
    """Return (title, content) with front matter stripped."""
    title: str | None = None
    content = raw
    match = FRONT_MATTER.match(raw)
    if match:
        title_match = TITLE_FIELD.search(match.group(1))
        if title_match:
            title = title_match.group(1).strip()
        content = raw[match.end():]
    if not title:
        h1 = H1.search(content)
        if h1:
            title = h1.group(1).strip().lstrip("#")
    # Drop raw html tags (images, includes) but keep markdown text.
    content = HTML_TAG.sub(" ", content)
    if title:
        # FastAPI pages carry Hugo anchor suffixes in their titles.
        title = re.sub(r"\s*\{[^}]*\}\s*$", "", title).strip()
    return title, content.strip()


def categorize(rel_path: Path, spec: dict) -> str:
    parts = rel_path.parts
    for name, category in spec["categories"].items():
        if name in parts:
            return category
    return spec["default_category"]


def collect_files(source_root: Path) -> list[Path]:
    files = [
        p
        for p in sorted(source_root.rglob("*.md"))
        if p.is_file()
        # API reference stubs / glossary link pages dilute the corpus with
        # non-prose content; the concepts/tasks/tutorials pages are richer.
        and "reference" not in p.parts
        and "samples" not in p.parts
    ]
    return files


def stride_sample(files: list[Path], count: int) -> list[Path]:
    if len(files) <= count:
        return files
    step = len(files) / count
    return [files[int(i * step)] for i in range(count)]


def build(source_dir: Path, out_path: Path, target: int, max_chars: int) -> int:
    documents = []
    for spec in SOURCES:
        root = source_dir / spec["repo_dir"] / spec["content_root"]
        if not root.is_dir():
            print(f"warning: source not found: {root}", file=sys.stderr)
            continue
        files = collect_files(root)
        cap = max(1, int(round(target * spec["share"])))
        chosen = stride_sample(files, cap)
        kept = 0
        for path in chosen:
            rel = path.relative_to(root)
            raw = path.read_text(encoding="utf-8", errors="replace")
            title, content = clean_markdown(raw)
            if not content or len(content) < 200:
                continue
            # Stub pages that add nothing to retrieval quality.
            if title and "page not found" in title.lower():
                continue
            content = content[:max_chars]
            slug = str(rel.with_suffix(""))
            documents.append(
                {
                    "id": f"{spec['key']}-{kept:04d}",
                    "title": (title or rel.stem).replace("-", " ").strip(),
                    "content": content,
                    "category": categorize(rel, spec),
                    "tags": [spec["key"]],
                    "source": f"{spec['key']}:{slug}",
                    "url": spec["url_base"] + slug,
                    "license": spec["license"],
                }
            )
            kept += 1
        print(
            f"{spec['key']}: {len(files)} files found, {kept} documents kept "
            f"(cap {cap})"
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        for doc in documents:
            f.write(json.dumps(doc, ensure_ascii=False) + "\n")
    return len(documents)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--out", default="dataset/corpus/documents.jsonl")
    parser.add_argument("--target-size", type=int, default=600)
    parser.add_argument("--max-chars", type=int, default=10000)
    args = parser.parse_args()

    count = build(
        Path(args.source_dir), Path(args.out), args.target_size, args.max_chars
    )
    print(f"wrote {count} documents to {args.out}")
    if count < 500 or count > 1000:
        print(
            f"note: SRS target is 500-1000 documents (have {count})",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
