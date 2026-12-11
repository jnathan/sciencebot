#!/usr/bin/env python3
"""Extract PDF pages as Markdown; outputs temporary JSON for comparisons."""
import json
import pathlib
import sys
import time

import pymupdf4llm


out = pathlib.Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
for name in sys.argv[2:]:
    path = pathlib.Path(name)
    paper = path.stem.removeprefix("sciencebot-paper-")
    start = time.perf_counter()
    pages = pymupdf4llm.to_markdown(str(path), page_chunks=True, use_ocr=False, show_progress=False)
    duration = time.perf_counter() - start
    output = [{"page": i + 1, "text": page["text"]} for i, page in enumerate(pages)]
    (out / (paper + ".json")).write_text(json.dumps(output, ensure_ascii=False))
    print(json.dumps({"paper": paper, "pages": len(output), "seconds": duration,
                      "characters": sum(len(page["text"]) for page in output)}), flush=True)
