"""Decides which draft text may be approved.

A piece is one resume bullet, or the whole email:
    {"kind", "text", "problems", "support", "approved"}
"""

import re

from services.ai import check_claims

NOT_CHECKED = "This text has not been checked yet."


def new_piece(kind: str, text: str) -> dict:
    return {
        "kind": kind,
        "text": text.strip(),
        "problems": [NOT_CHECKED],
        "support": [],
        "approved": False,
    }


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)*", text))


def check_pieces(pieces: list[dict], facts: list[str], job: str) -> None:
    """Check pieces against the facts and record any problems on them."""
    results = check_claims([piece["text"] for piece in pieces], facts, job)
    known = _numbers("\n".join(facts))
    for piece, result in zip(pieces, results, strict=True):
        problems = [f"Not in your profile: {claim}" for claim in result["unsupported"]]
        allowed = known | _numbers(job) if piece["kind"] == "email" else known
        problems += [
            f"This number is not in your profile: {number}"
            for number in sorted(_numbers(piece["text"]) - allowed)
        ]
        lines = dict.fromkeys(n for n in result["fact_lines"] if 1 <= n <= len(facts))
        if piece["kind"] == "bullet" and not lines:
            problems.append("No line in your profile supports this.")
        piece["problems"] = problems
        piece["support"] = [facts[n - 1] for n in lines]
        piece["approved"] = False


def apply_edits(pieces: list[dict], texts: list[str]) -> list[dict]:
    """Return the pieces with new text. Changed ones lose approval and need a check."""
    updated = []
    for piece, text in zip(pieces, texts, strict=True):
        if not text.strip():
            continue  # Emptying a box removes that piece.
        if text.strip() == piece["text"]:
            updated.append(piece)
        else:
            updated.append(new_piece(piece["kind"], text))
    return updated


def approve(piece: dict, wanted: bool) -> None:
    piece["approved"] = wanted and not piece["problems"]


def approved_text(pieces: list[dict]) -> str:
    """Return only text that is both approved and free of problems."""
    ready = [p for p in pieces if p["approved"] and not p["problems"]]
    parts = []
    bullets = [f"- {p['text']}" for p in ready if p["kind"] == "bullet"]
    if bullets:
        parts.append("RESUME BULLETS\n" + "\n".join(bullets))
    parts += ["EMAIL\n" + p["text"] for p in ready if p["kind"] == "email"]
    return "\n\n".join(parts)
