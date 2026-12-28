"""Scores a resume match. Plain arithmetic: no AI is used in this file."""

from services.details import extra_lines

# Points for each group. They add up to 100.
WEIGHTS = {
    "required_skills": 50,
    "experience_projects": 30,
    "preferred": 10,
    "education": 10,
}

GROUP_NAMES = {
    "required_skills": "Required skills",
    "experience_projects": "Experience and projects",
    "preferred": "Preferred extras",
    "education": "Education",
}

# How much of a requirement each result earns.
CREDIT = {"matched": 1.0, "partial": 0.5, "missing": 0.0}


def split_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def profile_lines(items: list[dict]) -> list[str]:
    """Turn saved profile items into resume lines."""
    lines = []
    for item in items:
        lines.append(f"{item['category'].capitalize()}: {item['title']}")
        lines += extra_lines(item)
        lines += split_lines(item["details"])
    return lines


def proof_label(item: dict) -> str:
    """The only two labels there are. Neither means anyone confirmed the claim."""
    return "Link works" if item["link_worked_at"] else "My claim"


def proof_lines(items: list[dict]) -> list[str]:
    """Turn added proof into resume lines that carry their label with them."""
    lines = []
    for item in items:
        words = " ".join(f"{item['title']}. {item['details']}".split())
        lines.append(f"Added {item['kind']} ({proof_label(item)}): {words}")
    return lines


def changes(before: list[dict], after: list[dict]) -> list[dict]:
    """List requirements whose result changed. Both lists share one order."""
    return [
        {
            "text": new["text"],
            "before": old["status"],
            "after": new["status"],
            "evidence": new["evidence"],
        }
        for old, new in zip(before, after, strict=True)
        if old["status"] != new["status"]
    ]


def attach_evidence(requirements: list[dict], lines: list[str]) -> list[dict]:
    """Swap line numbers for real resume lines. No real line means no credit."""
    checked = []
    for requirement in requirements:
        number = requirement["resume_line"]
        status = requirement["status"]
        has_line = status != "missing" and 1 <= number <= len(lines)
        checked.append(
            {
                "text": requirement["text"],
                "group": requirement["group"],
                "status": status if has_line else "missing",
                "evidence": lines[number - 1] if has_line else "",
                # Something merely preferred can never be a must-have.
                "must_have": requirement["must_have"]
                and requirement["group"] != "preferred",
            }
        )
    return checked


def score_match(requirements: list[dict]) -> dict:
    """Return the total out of 100 and the points for each group.

    If the job lists nothing for a group, its points are shared among the other
    groups in proportion, so nobody gains or loses for something not asked for.
    """
    credits = {group: [] for group in WEIGHTS}
    for requirement in requirements:
        credits[requirement["group"]].append(CREDIT[requirement["status"]])

    used = {group: values for group, values in credits.items() if values}
    if not used:
        raise ValueError("There are no requirements to score.")
    scale = 100 / sum(WEIGHTS[group] for group in used)

    groups = {}
    for group, values in used.items():
        available = WEIGHTS[group] * scale
        earned = available * sum(values) / len(values)
        groups[group] = {"earned": earned, "available": available}

    total = sum(group["earned"] for group in groups.values())
    return {"total": int(total + 0.5 + 1e-9), "groups": groups}
