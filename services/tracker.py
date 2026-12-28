"""Works out what is overdue. No AI and no database in this file."""

from datetime import date

STATUSES = {
    "saved": "Not applied yet",
    "applied": "Applied",
    "interview": "Interview",
    "offer": "Offer",
    "rejected": "Not selected",
    "withdrawn": "Withdrawn",
}
FINISHED = {"rejected", "withdrawn"}
SOON_DAYS = 3


def days_left(application: dict, today: date) -> int | None:
    """Days until the deadline, or None if there is nothing to wait for."""
    if application["status"] in FINISHED or not application["deadline"]:
        return None
    return (date.fromisoformat(application["deadline"]) - today).days


def deadline_label(days: int | None) -> str:
    if days is None:
        return ""
    if days < 0:
        return f"🔴 Overdue by {-days} day{'s' if days != -1 else ''}"
    if days == 0:
        return "🟠 Due today"
    if days <= SOON_DAYS:
        return f"🟠 Due in {days} day{'s' if days != 1 else ''}"
    return f"Due in {days} days"


def in_order(applications: list[dict], today: date) -> list[dict]:
    """Most urgent first, then those without a deadline, then finished ones."""

    def key(application):
        days = days_left(application, today)
        return (application["status"] in FINISHED, days is None, days or 0)

    return sorted(applications, key=key)
