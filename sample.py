"""An invented person and job, so anyone can try the app without an account.

The results were written by hand. This file uses no AI, no database and no keys.
"""

from services.match import attach_evidence, profile_lines, proof_lines

PERSON = "Maya Example"
JOB_TITLE = "Junior Data Analyst at Example Transport"

ADVERT = """We are looking for a Junior Data Analyst.

You must have:
- Python
- Strong SQL
- Tableau or Power BI
- A degree in a subject that uses numbers

You will also need Excel, clear communication with the public, experience working
with real data and one year in an analyst role.

Nice to have: R."""

PROFILE = [
    {
        "category": "education",
        "title": "BSc Statistics, Example University",
        "details": "2022 to 2025",
    },
    {"category": "skills", "title": "Python", "details": ""},
    {"category": "skills", "title": "Excel", "details": ""},
    {"category": "skills", "title": "Basic SQL", "details": ""},
    {
        "category": "projects",
        "title": "Bus delay study",
        "details": "Cleaned 3,000 bus records with Python and charted late buses",
    },
    {
        "category": "experience",
        "title": "Library assistant, Example Town Library",
        "details": "Answered visitor questions and kept a weekly Excel report",
    },
]

# What each addition proves: the requirement it changes.
EXTRAS = {
    "Tableau project": {
        "item": {
            "kind": "project",
            "title": "Shop sales dashboard",
            "details": "Built a Tableau dashboard from open shop sales data",
            "link_worked_at": None,
        },
        "requirement": "Tableau or Power BI",
    },
    "SQL certificate": {
        "item": {
            "kind": "certificate",
            "title": "Intermediate SQL course",
            "details": "Finished 20 hours on joins, grouping and window functions",
            "link_worked_at": None,
        },
        "requirement": "Strong SQL",
    },
}

# text, group, must-have, result, supporting line number (0 means none)
JUDGED = [
    ("Python", "required_skills", True, "matched", 3),
    ("Strong SQL", "required_skills", True, "partial", 5),
    ("Tableau or Power BI", "required_skills", True, "missing", 0),
    ("Excel", "required_skills", False, "matched", 4),
    ("Clear communication with the public", "required_skills", False, "matched", 9),
    ("Experience working with real data", "experience_projects", False, "matched", 7),
    ("One year in an analyst role", "experience_projects", False, "missing", 0),
    ("R", "preferred", False, "missing", 0),
    ("A degree in a subject that uses numbers", "education", True, "matched", 1),
]

PLANS = [
    {
        "requirement": "Tableau or Power BI",
        "steps": [
            "Install the free public version of one of them (1 hour).",
            "Follow a beginner lesson on bar charts, maps and filters (3 hours).",
            "Rebuild one chart from a news story you like (2 hours).",
        ],
        "search_for": "Tableau Public beginner lesson",
        "project_title": "Late bus dashboard",
        "project_steps": "Reuse the bus records. Show late buses by route and hour, "
        "with one filter and a two-sentence summary.",
    },
    {
        "requirement": "One year in an analyst role",
        "steps": [
            "This takes time in a job, so no course replaces it.",
            "Offer to improve the library's weekly report (2 weeks).",
            "Look for internships and volunteer data roles (ongoing).",
        ],
        "search_for": "data volunteer charity",
        "project_title": "",
        "project_steps": "",
    },
    {
        "requirement": "R",
        "steps": [
            "Install R and RStudio for free (1 hour).",
            "Learn to load, filter and chart a table (4 hours).",
        ],
        "search_for": "R for beginners data frames",
        "project_title": "Same study, new tool",
        "project_steps": "Repeat one bus delay chart in R and compare it with Python.",
    },
]


def compare(added: list[str]) -> list[dict]:
    """Return the sample results, including any extras the visitor switched on."""
    items = [EXTRAS[name]["item"] for name in added]
    base = profile_lines(PROFILE)
    proves = {
        EXTRAS[name]["requirement"]: len(base) + number
        for number, name in enumerate(added, 1)
    }
    judged = []
    for text, group, must_have, status, line in JUDGED:
        if text in proves:
            status, line = "matched", proves[text]
        judged.append(
            {
                "text": text,
                "group": group,
                "must_have": must_have,
                "status": status,
                "resume_line": line,
            }
        )
    return attach_evidence(judged, base + proof_lines(items))
