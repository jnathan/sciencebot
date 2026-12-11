#!/usr/bin/env python3
"""Measure local PDF text with Poppler and tiktoken; no network or model calls."""

import hashlib
import json
import pathlib
import re
import subprocess
import sys

import tiktoken


def measure(path, encoding):
    pdf = pathlib.Path(path)
    info = subprocess.run(["pdfinfo", str(pdf)], check=True, capture_output=True, text=True).stdout
    text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True).stdout.decode("utf-8", errors="replace")
    pages = int(re.search(r"^Pages:\s+(\d+)", info, re.MULTILINE).group(1))
    return {"file": pdf.name, "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
            "pages": pages, "characters": len(text), "words": len(text.split()),
            "tokens_o200k_base": len(encoding.encode(text)),
            "replacement_characters": text.count("\ufffd")}


if __name__ == "__main__":
    enc = tiktoken.get_encoding("o200k_base")
    for filename in sys.argv[1:]:
        print(json.dumps(measure(filename, enc), sort_keys=True))
