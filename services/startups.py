"""Finds real, recently funded startups in Y Combinator's public directory.

The list comes from https://github.com/yc-oss/api, an independent daily copy that
needs no key. AI only chooses from this list, so it cannot make a startup up.
"""

import math
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from uuid import NAMESPACE_URL, uuid5

import httpx
import streamlit as st

from services.ai import pick_startups
from settings import STARTUPS_CACHE_HOURS, STARTUPS_PER_SEARCH, STARTUPS_SHORTLIST

META = "https://yc-oss.github.io/api/meta.json"
BATCHES = "https://yc-oss.github.io/api/batches/"
DIRECTORY = "https://www.ycombinator.com/companies/"

# The directory's own names for places, and what people see.
PLACES = {
    "": "Anywhere",
    "Remote": "Remote",
    "India": "India",
    "United States of America": "United States",
    "Canada": "Canada",
    "United Kingdom": "United Kingdom",
    "Europe": "Europe",
    "Southeast Asia": "Southeast Asia",
    "Middle East and North Africa": "Middle East and North Africa",
    "Latin America": "Latin America",
    "Africa": "Africa",
    "Oceania": "Australia and New Zealand",
}
COMMON = set(
    "a an and are as at be by for from in into is it its of on or our that the their "
    "this to we with you your using used use built build skills projects experience "
    "education live link github https http www com".split()
)


class StartupsError(Exception):
    """A startup search problem, explained in words the user can act on."""


def _get(url: str):
    try:
        response = httpx.get(url, timeout=30)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise StartupsError("The startup directory did not respond. Try again later.") from None


def from_directory(item: dict) -> dict | None:
    """Return our fields for one startup, or None if it is closed or incomplete."""
    page, website = item.get("url") or "", item.get("website") or ""
    name = " ".join((item.get("name") or "").split())[:100]
    about = " ".join((item.get("one_liner") or "").split())[:300]
    if item.get("status") != "Active" or not name or not about:
        return None
    if not page.startswith(DIRECTORY):
        return None
    return {
        # The tracker needs an id. The same startup always gets the same one.
        "id": str(uuid5(NAMESPACE_URL, page)),
        "name": name,
        "about": about,
        "more": " ".join((item.get("long_description") or "").split())[:600],
        "website": website if re.match(r"https?://", website) else "",
        "page": page,
        "place": item.get("all_locations") or "",
        "regions": item.get("regions") or [],
        "tags": item.get("tags") or [],
        "team": item.get("team_size"),
        "batch": item.get("batch") or "",
        "hiring": bool(item.get("isHiring")),
    }


@st.cache_data(ttl=STARTUPS_CACHE_HOURS * 3600, max_entries=2, show_spinner=False)
def fetch_startups(since: int) -> list[dict]:
    """Return active startups from batches of this year or later."""
    urls = []
    for batch in (_get(META).get("batches") or {}).values():
        year = re.search(r"\b(20\d\d)$", batch.get("name") or "")
        url = batch.get("api") or ""
        if year and int(year.group(1)) >= since and url.startswith(BATCHES):
            urls.append(url)
    with ThreadPoolExecutor(4) as pool:
        items = [item for batch in pool.map(_get, urls) for item in batch]
    startups = [startup for item in items if (startup := from_directory(item))]
    if not startups:
        raise StartupsError("The startup directory was empty. Try again later.")
    return startups


def keep(startup: dict, place: str, hiring: bool) -> bool:
    return (not place or place in startup["regions"]) and (startup["hiring"] or not hiring)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9][a-z0-9+#]+", text.lower())) - COMMON


def shortlist(startups: list[dict], lines: list[str], wanted: str) -> list[dict]:
    """Put the startups sharing the most telling words with the person first. No AI."""
    texts = [
        _words(" ".join([s["name"], s["about"], s["more"], *s["tags"]])) for s in startups
    ]
    seen_in = Counter(word for words in texts for word in words)
    mine, goal = _words(" ".join(lines)), _words(wanted)

    def points(words: set[str]) -> float:
        # A word few startups use says more. What the person asked for counts triple.
        def worth(shared):
            return sum(math.log(1 + len(startups) / seen_in[word]) for word in shared)

        return (worth(words & mine) + 3 * worth(words & goal)) / math.sqrt(len(words) or 1)

    order = sorted(range(len(startups)), key=lambda n: -points(texts[n]))
    return [startups[n] for n in order[:STARTUPS_SHORTLIST]]


def describe(startup: dict) -> str:
    tags = ", ".join(startup["tags"])
    return " ".join(f"{startup['name']}: {startup['about']} [{tags}] {startup['more']}".split())


def find_startups(startups: list[dict], lines: list[str], wanted: str) -> list[dict]:
    """Use one AI request. Keep only picks that name a real startup and a real line."""
    listed = shortlist(startups, lines, wanted)
    if not listed:
        return []
    picks, used = [], set()
    for pick in pick_startups(lines, [describe(s) for s in listed], wanted, STARTUPS_PER_SEARCH):
        number, line = pick["number"], pick["fact_line"]
        if number in used or not 1 <= number <= len(listed) or not 1 <= line <= len(lines):
            continue
        used.add(number)
        picks.append(listed[number - 1] | {"why": pick["why"].strip(), "fact": lines[line - 1]})
    return picks[:STARTUPS_PER_SEARCH]


def purpose(startup: dict) -> str:
    """What the email is for. The claim check allows nothing else about the startup."""
    return f"possible work at {startup['name']}, a startup described as: {startup['about']}"
