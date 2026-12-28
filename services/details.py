"""Project links and experience dates: tidying them and working out durations."""

import re
from datetime import date, datetime

import httpx

# The extra boxes each kind of profile item has.
EXTRAS = {
    "projects": {"live_url": "Live link", "github_url": "GitHub link"},
    "experience": {"start_date": "Started", "end_date": "Ended"},
}
EXTRA_FIELDS = [field for fields in EXTRAS.values() for field in fields]
HINTS = {
    "live_url": "https://my-project.com",
    "github_url": "https://github.com/me/my-project",
    "start_date": "Jun 2024",
    "end_date": "Aug 2025, or present",
}
MAX_URL = 500
PRESENT = "present"
DATE_STYLES = ("%Y-%m", "%b %Y", "%B %Y", "%m/%Y")


def clean_url(typed: str) -> str:
    """Return a full web link, or "" if empty. Raise ValueError if it is not one."""
    url = typed.strip()
    if not url:
        return ""
    if "://" not in url:
        url = f"https://{url}"
    try:
        parts = httpx.URL(url)
        good = parts.scheme in ("http", "https") and "." in parts.host and not parts.userinfo
    except httpx.InvalidURL:
        good = False
    if not good or re.search(r"\s", url) or len(url) > MAX_URL:
        raise ValueError(f"This is not a complete web link: {typed.strip()[:80]}")
    return url


def clean_date(typed: str, is_end: bool = False) -> str:
    """Return 2024, 2024-06, "present" or "". Raise ValueError for anything else."""
    text = " ".join(typed.split())
    if not text:
        return ""
    if is_end and text.lower() in (PRESENT, "now", "current", "today", "ongoing"):
        return PRESENT
    if re.fullmatch(r"(19|20)\d\d", text):
        return text
    for style in DATE_STYLES:
        try:
            found = datetime.strptime(text, style)
        except ValueError:
            continue
        if 1900 <= found.year <= 2099:
            return found.strftime("%Y-%m")
    raise ValueError(f"Write the date like Jun 2024, or just 2024: {text[:40]}")


def clean_extras(category: str, typed: dict) -> dict:
    """Tidy the extra boxes for one item. Raise ValueError if one cannot be used."""
    values = {}
    for field in EXTRAS.get(category, {}):
        text = typed.get(field) or ""
        if field.endswith("_url"):
            values[field] = clean_url(text)
        else:
            values[field] = clean_date(text, is_end=field == "end_date")
    start, end = values.get("start_date"), values.get("end_date")
    if end and not start:
        raise ValueError("Add the start date too.")
    # Compare only what both dates have, so 2024-06 to 2024 is fine.
    if start and end and end != PRESENT:
        size = min(len(start), len(end))
        if end[:size] < start[:size]:
            raise ValueError("The end date is before the start date.")
    return values


def date_name(value: str) -> str:
    if value != PRESENT and len(value) == 7:
        return datetime.strptime(value, "%Y-%m").strftime("%b %Y")
    return value.capitalize()


def duration(start: str, end: str, today: date) -> str:
    """Count both the first and last month. Years alone are too vague to count."""
    if end == PRESENT:
        end = today.strftime("%Y-%m")
    if len(start) != 7 or len(end) != 7:
        return ""
    months = (int(end[:4]) - int(start[:4])) * 12 + int(end[5:]) - int(start[5:]) + 1
    if months < 1:
        return ""
    years, months = divmod(months, 12)
    parts = [f"{years} yr{'s' * (years > 1)}"] if years else []
    parts += [f"{months} mo{'s' * (months > 1)}"] if months else []
    return " ".join(parts)


def date_line(item: dict, today: date | None = None) -> str:
    """For example: Jun 2024 to Aug 2025 (1 yr 3 mos)"""
    start, end = item.get("start_date") or "", item.get("end_date") or ""
    if not start:
        return ""
    if not end:
        return f"Started {date_name(start)}"
    length = duration(start, end, today or date.today())
    return f"{date_name(start)} to {date_name(end)}" + (f" ({length})" if length else "")


def extra_lines(item: dict) -> list[str]:
    """The links and dates as resume lines."""
    lines = [date_line(item)]
    for field, name in EXTRAS["projects"].items():
        if item.get(field):
            lines.append(f"{name}: {item[field]}")
    return [line for line in lines if line]
