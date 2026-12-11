#!/usr/bin/env python3
"""Retrieve layout regions from pinned PDFs and render each citation for review."""

import argparse
from collections import Counter
from hashlib import sha256
from importlib.metadata import version
import json
from math import ceil, floor
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

import pymupdf


def extract_regions(pdf):
    regions = []
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        if any(p.rotation or p.cropbox != p.mediabox or p.cropbox.tl != (0, 0) for p in doc):
            raise ValueError("untested PDF coordinate system")
        pages = doc.to_markdown(page_chunks=True, use_ocr=False, show_progress=False)
        if [p["metadata"]["page_number"] for p in pages] != list(range(1, len(doc) + 1)):
            raise ValueError("incomplete or reordered pages")
        for page in pages:
            for box in page["page_boxes"]:
                start, end = box["pos"]
                if not 0 <= start <= end <= len(page["text"]):
                    raise ValueError(f"invalid Markdown offsets: {box}")
                regions.append({
                    "page": page["metadata"]["page_number"], "box": box["index"],
                    "kind": box["class"], "bbox": box["bbox"],
                    "markdown": page["text"][start:end].strip(),
                })
    return regions, len(pages)


def retrieve(regions, cases):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("create virtual table passages using fts5(text)")
        db.executemany("insert into passages(text) values (?)", ((r["markdown"],) for r in regions))
        for case in cases:
            terms = re.findall(r"[A-Za-z0-9]+", case["query"])
            query = " OR ".join(f'"{term}"' for term in terms)
            rows = db.execute(
                "select rowid from passages where passages match ? order by bm25(passages), rowid limit 5",
                (query,),
            )
            yield case, [regions[rowid - 1] for rowid, in rows]
    finally:
        db.close()


def related_visual(query, first, regions):
    """Post-hoc comparison: try one matching object on the first result's page."""
    match = re.search(r"\b(table|figure|equation)\b", query, re.IGNORECASE)
    if not match:
        return None
    kind = {"table": "table", "figure": "picture", "equation": "formula"}[match[0].lower()]
    candidates = [r for r in regions if r["page"] == first["page"] and r["kind"] == kind]
    x0, y0, x1, y1 = first["bbox"]

    def distance(region):
        left, top, right, bottom = region["bbox"]
        # Twice the center-to-center distance, squared. Source order breaks ties.
        return (left + right - x0 - x1) ** 2 + (top + bottom - y0 - y1) ** 2

    return min(candidates, key=distance, default=None)


def render_citation(pdf, region, destination):
    # Poppler takes pixel coordinates. At 144 DPI there are two pixels per PDF point.
    x0, y0, x1, y1 = region["bbox"]
    left, top, right, bottom = floor(2 * x0), floor(2 * y0), ceil(2 * x1), ceil(2 * y1)
    if left < 0 or top < 0 or right <= left or bottom <= top:
        raise ValueError(f"invalid citation rectangle: {region}")
    page = str(region["page"])
    subprocess.run([
        "pdftoppm", "-f", page, "-l", page, "-r", "144", "-x", str(left), "-y", str(top),
        "-W", str(right - left), "-H", str(bottom - top), "-singlefile", "-png", "-", str(destination),
    ], input=pdf, check=True)


def run(paths, manifest, out):
    pending = set(manifest["pdf_sha256"])
    paper_for_hash = {h: paper for paper, h in manifest["pdf_sha256"].items()}
    output = {"pymupdf": version("pymupdf"), "sqlite": sqlite3.sqlite_version, "papers": {}, "cases": {}}
    for path in paths:
        pdf = path.read_bytes()
        digest = sha256(pdf).hexdigest()
        paper = paper_for_hash.get(digest)
        if paper not in pending:
            raise ValueError(f"unexpected version or duplicate input: {path} (sha256 {digest})")
        pending.remove(paper)
        regions, pages = extract_regions(pdf)
        output["papers"][paper] = {
            "sha256": digest, "pages": pages, "regions": len(regions),
            "empty_markdown_by_kind": dict(Counter(r["kind"] for r in regions if not r["markdown"])),
        }
        cases = [case for case in manifest["cases"] if case["paper"] == paper]
        # Reopen and verify the exact bytes handed to the independent renderer.
        pdf = path.read_bytes()
        if sha256(pdf).hexdigest() != digest:
            raise ValueError(f"PDF changed during indexing: {path}")
        for case, candidates in retrieve(regions, cases):
            case_id = case["id"]
            ranked = []
            for rank, region in enumerate(candidates, 1):
                stem = f"{case_id}-{rank}"
                render_citation(pdf, region, out / stem)
                ranked.append({**region, "crop": stem + ".png"})
            entry = {"paper": paper, "sha256": digest, "candidates": ranked, "related_visual": None}
            related = related_visual(case["query"], candidates[0], regions) if candidates else None
            if related is not None:
                stem = f"{case_id}-visual"
                render_citation(pdf, related, out / stem)
                entry["related_visual"] = {**related, "crop": stem + ".png"}
            output["cases"][case_id] = entry
    if pending:
        raise ValueError(f"missing PDF(s): {sorted(pending)}")
    (out / "citations.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new review directory")
    parser.add_argument("pdf", nargs="+", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output directory")
    manifest = json.loads(Path(__file__).with_name("pdf_citation_cases.json").read_text())
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        out = Path(tmp) / "review"
        out.mkdir()
        run(args.pdf, manifest, out)
        out.rename(args.output)


if __name__ == "__main__":
    main()
