#!/usr/bin/env python3
"""Compare caption-anchored picture and panel citations on pinned PDFs."""

import argparse
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import pymupdf

from pdf_citations import extract_regions, related_visual, render_citation


FIGURE = re.compile(r"^\s*fig(?:ure)?\.?\s*(\d+)\s*[.:|]", re.I)
LETTER = re.compile(r"^\(([a-z])\)$|^([a-z])$", re.I)


def center(box):
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def native_lines(page):
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block.get("lines", []):
            yield "".join(s["text"] for s in line["spans"]).strip(), line["bbox"]


def locate_captions(doc):
    captions = []
    for page in doc:
        for line, box in native_lines(page):
            match = FIGURE.match(line)
            if match:
                captions.append({"figure": int(match[1]), "page": page.number + 1, "bbox": box})
    return captions


def pictures_above(caption, captions, regions):
    left, top, right, _ = caption["bbox"]
    on_page = [r for r in regions if r["page"] == caption["page"]]
    previous = max((c["bbox"][3] for c in captions if c["page"] == caption["page"]
                    and c["bbox"][3] < top and c["bbox"][0] < right and c["bbox"][2] > left),
                   default=0)
    candidates = [r["bbox"] for r in on_page if r["kind"] == "picture"
                  and previous <= center(r["bbox"])[1] < top and r["bbox"][3] <= top + 4
                  and r["bbox"][0] < right + 12 and r["bbox"][2] > left - 12]
    group = []
    edge = top
    for box in sorted(candidates, key=lambda b: -b[3]):
        if edge - box[3] > (28 if group else 120):
            break
        group.append(box)
        edge = min(edge, box[1])
    return group


def letter_panel(page, caption, pictures, cue):
    envelope = tuple(min(b[i] for b in pictures) if i < 2 else max(b[i] for b in pictures)
                     for i in range(4))
    left, top, right, bottom = envelope
    marks = []
    for x0, y0, x1, y1, word, *_ in page.get_text("words"):
        match = LETTER.fullmatch(word)
        x, y = center((x0, y0, x1, y1))
        if match and left - 12 <= x <= right + 12 and top - 12 <= y < min(caption["bbox"][1], bottom + 28):
            marks.append((word.strip("()").lower(), x, y))
    tokens = cue.split()
    matches = [m for m in marks if m[0] == tokens[-1]]
    if len(tokens) > 1:
        group_name = " ".join(tokens[:-1])
        headers = [center(box)[1] for line, box in native_lines(page)
                   if line.strip(".:").lower() == group_name]
        matches = [m for m in matches if any(abs(y - m[2]) <= 20 for y in headers)]
    if len(matches) != 1:
        return None, "missing or ambiguous printed panel label"
    _, x, y = matches[0]
    row = sorted([m for m in marks if abs(m[2] - y) <= 9], key=lambda m: m[1])
    # Require consecutive panel labels to separate a merged picture using label centers.
    run = [m for m in row if row.count(m) == 1]
    idx = run.index(matches[0])
    lo = hi = idx
    while lo and ord(run[lo][0]) == ord(run[lo - 1][0]) + 1:
        lo -= 1
    while hi + 1 < len(run) and ord(run[hi + 1][0]) == ord(run[hi][0]) + 1:
        hi += 1
    siblings = run[lo:hi + 1]
    owned = [b for b in pictures if b[0] <= x <= b[2]
             and b[1] - 12 <= y <= b[3] + 28
             and sum(b[0] <= m[1] <= b[2] for m in siblings) == 1]
    if len(owned) == 1:
        return owned[0], "picture aligned with printed panel label"
    if len(siblings) < 2 or any(abs(m[2] - y) > 9 and m[0] in {s[0] for s in siblings} for m in marks):
        return None, "panel boundaries unresolved"
    broad = [b for b in pictures if b[0] <= x <= b[2] and b[1] - 12 <= y <= b[3] + 28]
    if len(broad) != 1:
        return None, "panel boundaries unresolved"
    left, top, right, bottom = broad[0]
    if idx > lo:
        left = max(left, (run[idx - 1][1] + x) / 2)
    if idx < hi:
        right = min(right, (run[idx + 1][1] + x) / 2)
    return (left, top, right, bottom), "partitioned picture by printed panel labels"


def positional_panel(pictures, cue):
    rows = []
    for box in sorted(pictures, key=lambda b: center(b)[1]):
        for row in rows:
            first = row[0]
            overlap = min(box[3], first[3]) - max(box[1], first[1])
            if overlap >= 0.5 * min(box[3] - box[1], first[3] - first[1]):
                row.append(box)
                break
        else:
            rows.append([box])
    if len(rows) < 2:
        return None, "no distinct picture rows for the requested position"
    vertical, horizontal = cue.split()
    row = rows[0] if vertical == "top" else rows[-1]
    if len(row) < 2:
        return None, "no distinct picture columns in the requested row"
    row = sorted(row, key=lambda b: center(b)[0])
    return row[0 if horizontal == "left" else -1], "picture selected by row and column"


def predict(doc, regions, captions, number, cue):
    found = [c for c in captions if c["figure"] == number]
    result = {"caption": None, "baseline": None, "panel": None, "candidates": []}
    if len(found) != 1:
        return {**result, "reason": "numbered caption missing or ambiguous"}
    caption = result["caption"] = found[0]
    baseline = related_visual("figure", caption, regions)
    result["baseline"] = baseline["bbox"] if baseline else None
    pictures = result["candidates"] = pictures_above(caption, captions, regions)
    if not pictures:
        return {**result, "reason": "no associated picture"}
    if cue in {"top left", "top right", "bottom left", "bottom right"}:
        box, why = positional_panel(pictures, cue)
    else:
        box, why = letter_panel(doc[caption["page"] - 1], caption, pictures, cue)
    return {**result, "panel": box, "reason": why}


def coverage(box, ref):
    width = max(0, min(box[2], ref[2]) - max(box[0], ref[0]))
    height = max(0, min(box[3], ref[3]) - max(box[1], ref[1]))
    return width * height / ((ref[2] - ref[0]) * (ref[3] - ref[1]))


def score(box, ref, target, caption_ok):
    if box is None:
        return {"outcome": "unresolved"}
    if not caption_ok:
        return {"outcome": "wrong caption"}
    hit = coverage(box, ref[target])
    other = max(coverage(box, b) for key, b in ref.items() if key != target)
    return {"outcome": "geometry pass" if hit >= 0.8 and other <= 0.2 else "wrong/broad",
            "target_coverage": round(hit, 3), "max_sibling_coverage": round(other, 3)}


def run(corpus, out, cases):
    results = {}
    for paper, ref in cases.items():
        pdf = (corpus / (paper + ".pdf")).read_bytes()
        digest = hashlib.sha256(pdf).hexdigest()
        if digest != ref["sha256"]:
            raise ValueError(f"PDF version mismatch: {paper}")
        regions, _ = extract_regions(pdf)
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            captions = locate_captions(doc)
            tests = []
            for q in ref["queries"]:
                p = predict(doc, regions, captions, ref["figure"], q["cue"])
                cap = p["caption"]
                x, y = ref["caption_start"]
                ok = bool(cap and cap["page"] == ref["page"] and abs(cap["bbox"][0]-x) <= 14
                          and abs(cap["bbox"][1]-y) <= 14)
                p.update(cue=q["cue"], caption_ok=ok, target=q["target"])
                stem = paper + "-" + q["cue"].replace(" ", "-")
                render_citation(pdf, {"page": ref["page"], "bbox": ref["panels"][q["target"]]}, out / (stem + "-ref"))
                for method in ("baseline", "panel"):
                    p[method + "_score"] = score(p[method], ref["panels"], q["target"], ok)
                    if p[method]:
                        render_citation(pdf, {"page": cap["page"], "bbox": p[method]}, out / (stem + "-" + method))
                tests.append(p)
            controls = {key: predict(doc, regions, captions, number, cue) for key, number, cue in (
                ("missing_figure", 999, "a"), ("missing_panel", ref["figure"], "z"))}
            results[paper] = {"sha256": digest, "tests": tests, "controls": controls}
    (out / "results.json").write_text(json.dumps(results, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path, help="directory of versioned arXiv PDFs")
    parser.add_argument("output", type=Path, help="new directory for results and crops")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output directory")
    cases = json.loads(Path(__file__).with_name("caption_panel_cases.json").read_text())
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        output = Path(tmp) / "review"
        output.mkdir()
        run(args.corpus, output, cases)
        output.rename(args.output)


if __name__ == "__main__":
    main()
