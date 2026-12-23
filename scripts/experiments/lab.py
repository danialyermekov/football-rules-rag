"""Fast offline retrieval lab: cached embeddings, rerank scores and token counts.

Gold positions always come from the ORIGINAL cleaned pages, so a new cleaning or
chunking variant cannot improve CER by shrinking the evidence it is scored on.
"""

import hashlib
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

from evaluate import evaluation_records  # noqa: E402

from football_rules.evaluation.evidence import retained_positions  # noqa: E402
from football_rules.io import read_jsonl  # noqa: E402

# LAB_LANG=ru / LAB_LANG=en lets two processes run side by side: each has its own cache.
LANGS = tuple(os.environ.get("LAB_LANG", "ru,en").split(","))
CACHE = ROOT / "tmp/lab"
SUFFIX = "-" + LANGS[0] if len(LANGS) == 1 else ""
CACHE.mkdir(parents=True, exist_ok=True)
PAGES = {
    (p["document_id"], p["pdf_page"]): p
    for p in read_jsonl(ROOT / "data/processed/cleaned-pages.jsonl")
}


def sha(*parts):
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()[:24]


class Cache:
    """Pickle-backed dict; call save() after adding entries."""

    def __init__(self, name):
        self.path = CACHE / f"{name}{SUFFIX}.pkl"
        self.data = pickle.loads(self.path.read_bytes()) if self.path.exists() else {}

    def save(self):
        temporary = self.path.with_suffix(".tmp")
        temporary.write_bytes(pickle.dumps(self.data))
        temporary.replace(self.path)


def load_records(split="dev"):
    records = [r for r in evaluation_records(split) if r["language"] in LANGS]
    for record in records:
        record["gold"] = [
            [
                (
                    (loc["document_id"], loc["pdf_page"]),
                    retained_positions(
                        PAGES[(loc["document_id"], loc["pdf_page"])],
                        loc["char_start"],
                        loc["char_end"],
                    ),
                )
                for loc in unit["locators"]
            ]
            for unit in record["required_evidence"]
        ]
    return records


def positions_of(chunk):
    """{page_key: source offsets}; a chunk may carry several page parts."""
    if "_pos" not in chunk:
        parts = chunk.get("parts") or [
            {"pdf_page": chunk["pdf_page"], "source_spans": chunk["source_spans"]}
        ]
        result = {}
        for part in parts:
            key = (chunk["document_id"], part["pdf_page"])
            for span in part["source_spans"]:
                result.setdefault(key, set()).update(
                    retained_positions(PAGES[key], span["start"], span["end"])
                )
        chunk["_pos"] = result
    return chunk["_pos"]


def score(documents, record, threshold=0.8):
    covered = {}
    for doc in documents:
        for key, positions in positions_of(doc).items():
            covered.setdefault(key, set()).update(positions)
    units = [
        [len(gold & covered.get(key, set())) / len(gold) for key, gold in unit]
        for unit in record["gold"]
    ]
    done = [all(value >= threshold for value in unit) for unit in units]
    return {
        "cer": all(done),
        "recall": sum(done) / len(done),
        "coverage": sum(sum(u) / len(u) for u in units) / len(units),
        "units": units,
    }


_tokenizer = None
_tokens = Cache("tokens")


def count_tokens(text):
    global _tokenizer
    key = sha(text)
    if key not in _tokens.data:
        if _tokenizer is None:
            from tokenizers import Tokenizer

            _tokenizer = Tokenizer.from_file(
                str(ROOT / "data/models/qwen3-embedding-0.6b/tokenizer.json")
            )
        _tokens.data[key] = len(_tokenizer.encode(text, add_special_tokens=False).ids)
    return _tokens.data[key]


def doc_tokens(doc):
    """Rendered cost with provenance label and separator, as in render_context."""
    if "_tok" not in doc:
        label = (
            f"[{doc['document_id']}; pdf_page={doc['pdf_page']}; "
            f"printed_page={doc['printed_page']}]\n"
        )
        doc["_tok"] = count_tokens(label + doc["text"] + "\n\n")
    return doc["_tok"]


def pack(documents, budget=2800):
    chosen, total = [], 0
    for doc in documents:
        cost = doc_tokens(doc)
        if total + cost <= budget:
            chosen.append(doc)
            total += cost
    return chosen


def report(name, rows):
    """rows: {(scenario, lang): score}. Prints CER counts and returns them."""
    line, out = f"{name:46s}", {}
    for lang in LANGS:
        sel = [v for (_, l), v in rows.items() if l == lang]
        if sel:
            hits = sum(v["cer"] for v in sel)
            out[lang] = hits
            line += (
                f" | {lang} {hits}/{len(sel)} {hits / len(sel):6.2%}"
                f" rec {np.mean([v['recall'] for v in sel]):.3f}"
                f" cov {np.mean([v['coverage'] for v in sel]):.3f}"
            )
    print(line, flush=True)
    return out


def dump(name, payload):
    path = ROOT / "docs/experiments/results"
    path.mkdir(parents=True, exist_ok=True)
    (path / f"{name}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), "utf-8", newline="\n"
    )
