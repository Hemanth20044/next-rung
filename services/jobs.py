"""Finds jobs on popular sites (through JSearch) and on public company boards.

JSearch reads Google for Jobs, which lists adverts from sites such as LinkedIn,
Indeed and Glassdoor. Greenhouse and Lever boards are read directly.

Every job becomes one dictionary with the same fields. Results are cached and
shared between visitors, which is safe because they are public adverts.
"""

import html
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser

import httpx
import streamlit as st

from services.limits import LimitError, use
from settings import JOBS_CACHE_HOURS, JSEARCH_CACHE_HOURS, get_secret

LEVER_PAGE, LEVER_PAGES = 100, 3

JSEARCH_HOST = "jsearch.p.rapidapi.com"

COUNTRIES = {
    "au": "Australia",
    "at": "Austria",
    "bd": "Bangladesh",
    "be": "Belgium",
    "br": "Brazil",
    "ca": "Canada",
    "fr": "France",
    "de": "Germany",
    "in": "India",
    "id": "Indonesia",
    "ie": "Ireland",
    "it": "Italy",
    "jp": "Japan",
    "ke": "Kenya",
    "my": "Malaysia",
    "mx": "Mexico",
    "nl": "Netherlands",
    "nz": "New Zealand",
    "ng": "Nigeria",
    "pk": "Pakistan",
    "ph": "Philippines",
    "pl": "Poland",
    "sa": "Saudi Arabia",
    "sg": "Singapore",
    "za": "South Africa",
    "es": "Spain",
    "ch": "Switzerland",
    "ae": "United Arab Emirates",
    "gb": "United Kingdom",
    "us": "United States",
}

# JSearch only knows these date ranges. keep() narrows 14 days down afterwards.
DATE_RANGES = {None: "all", 1: "today", 3: "3days", 7: "week", 14: "month", 30: "month"}

INTERNSHIP = re.compile(r"\b(interns?|internships?|co-?op|working student)\b", re.I)
REMOTE = re.compile(r"\b(remote|work from home|wfh)\b", re.I)
NOT_REMOTE = re.compile(r"\b(not|no|non|isn't)[ -](a )?(fully )?remote\b", re.I)


class JobsError(Exception):
    """A job search problem, explained in words the user can act on."""


class _Text(HTMLParser):
    BLOCKS = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "ul", "ol", "tr"}

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def plain_text(markup: str) -> str:
    parser = _Text()
    parser.feed(markup)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def is_remote(text: str) -> bool:
    return bool(REMOTE.search(text)) and not NOT_REMOTE.search(text)


def _utc(value: str | None) -> str | None:
    """Return a date in one standard form, or None if it is missing or odd."""
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).isoformat()


def _get(
    url: str, params: dict, name: str, headers: dict | None = None
) -> httpx.Response:
    try:
        return httpx.get(url, params=params, headers=headers, timeout=30)
    except httpx.HTTPError:
        raise JobsError(f"{name} did not respond. Try again later.") from None


def _json(response: httpx.Response, name: str):
    if response.status_code == 429:
        raise JobsError(f"{name} says too many requests were made. Try again later.")
    if response.status_code != 200:
        raise JobsError(f"{name} returned an error. (code {response.status_code})")
    try:
        return response.json()
    except ValueError:
        raise JobsError(f"{name} sent an answer that could not be read.") from None


# --- Turning each source's fields into ours ----------------------------------


def from_jsearch(item: dict) -> dict:
    title = item.get("job_title") or ""
    parts = [item.get(f"job_{name}") for name in ("city", "state", "country")]
    location = item.get("job_location") or ", ".join(part for part in parts if part)
    text = item.get("job_description") or ""
    main = (item.get("job_publisher") or "advert", item.get("job_apply_link") or "")
    options = [
        (option.get("publisher") or "advert", option.get("apply_link") or "")
        for option in item.get("apply_options") or []
    ]
    # One link per site, with the main one first.
    links = {}
    for site, url in [main, *options]:
        if url.startswith("https://"):
            links.setdefault(site, url)
    links = list(links.items())[:3]
    kinds = f"{item.get('job_employment_type')} {item.get('job_employment_types')}"
    return {
        "key": f"jsearch:{item.get('job_uid') or item.get('job_id')}"[:300],
        "source": "JSearch",
        "site": f"{main[0]}, through Google for Jobs",
        "title": title,
        "company": item.get("employer_name") or "",
        "location": location,
        "links": links,
        "date": _utc(item.get("job_posted_at_datetime_utc")),
        "date_kind": "Posted",
        "text": text,
        "internship": "intern" in kinds.lower() or bool(INTERNSHIP.search(title)),
        "remote": bool(item.get("job_is_remote")) or is_remote(f"{title}\n{location}"),
    }


def from_greenhouse(item: dict, board: str) -> dict:
    title = item.get("title") or ""
    location = (item.get("location") or {}).get("name") or ""
    posted = _utc(item.get("first_published"))
    return {
        "key": f"greenhouse:{board}:{item.get('id')}",
        "source": "Greenhouse",
        "site": "Greenhouse",
        "title": title,
        "company": item.get("company_name") or board,
        "location": location,
        "links": _link("Greenhouse", item.get("absolute_url")),
        "date": posted or _utc(item.get("updated_at")),
        "date_kind": "Posted" if posted else "Updated",
        # Greenhouse sends its HTML escaped, so it is unescaped once first.
        "text": plain_text(html.unescape(item.get("content") or "")),
        "internship": bool(INTERNSHIP.search(title)),
        "remote": is_remote(f"{title}\n{location}"),
    }


def from_lever(item: dict, board: str) -> dict:
    title = item.get("text") or ""
    groups = item.get("categories") or {}
    places = groups.get("allLocations") or [groups.get("location") or ""]
    location = ", ".join(place for place in places if place)
    parts = [item.get("descriptionPlain") or ""]
    for section in item.get("lists") or []:
        parts += [section.get("text") or "", plain_text(section.get("content") or "")]
    parts.append(item.get("additionalPlain") or "")
    created = item.get("createdAt")
    date = None
    if isinstance(created, (int, float)):
        date = datetime.fromtimestamp(created / 1000, UTC).isoformat()
    kind = f"{title}\n{groups.get('commitment') or ''}"
    return {
        "key": f"lever:{board}:{item.get('id')}",
        "source": "Lever",
        "site": "Lever",
        "title": title,
        "company": board,
        "location": location,
        "links": _link("Lever", item.get("hostedUrl")),
        "date": date,
        "date_kind": "Posted",
        "text": "\n".join(part.strip() for part in parts if part.strip()),
        "internship": bool(INTERNSHIP.search(kind)),
        "remote": item.get("workplaceType") == "remote" or is_remote(f"{title}\n{location}"),
    }


def _link(site: str, url: str | None) -> list[tuple[str, str]]:
    return [(site, url)] if (url or "").startswith("https://") else []


def _usable(jobs: list[dict]) -> list[dict]:
    return [job for job in jobs if job["title"] and job["links"]]


# --- Fetching, with caching --------------------------------------------------


def jsearch_ready() -> bool:
    return bool(get_secret("JSEARCH_API_KEY"))


@st.cache_data(ttl=JSEARCH_CACHE_HOURS * 3600, max_entries=200, show_spinner=False)
def fetch_jsearch(
    query: str, country: str, days: int | None, internship: bool, remote: bool, cursor: str, _person: str
) -> dict:
    """Use one request for about 10 jobs.

    An empty cursor gets the first jobs. Each answer holds the cursor for the next
    ones, and how many requests are left this month. The underscore in _person
    means people share results: only a new search counts towards someone's limit.
    """
    if country not in COUNTRIES:
        raise JobsError("Choose a country for popular sites.")
    try:
        use("jsearch", _person)
    except LimitError as error:
        raise JobsError(str(error)) from error
    params = {
        "query": query,
        "country": country,
        "num_pages": 1,
        "date_posted": DATE_RANGES.get(days, "all"),
    }
    if cursor:
        params["cursor"] = cursor
    if internship:
        params["employment_types"] = "INTERN"
    if remote:
        params["work_from_home"] = "true"
    headers = {"X-RapidAPI-Key": get_secret("JSEARCH_API_KEY"), "X-RapidAPI-Host": JSEARCH_HOST}
    response = _get(f"https://{JSEARCH_HOST}/search-v2", params, "JSearch", headers)
    if response.status_code in (401, 403):
        raise JobsError(
            "JSearch rejected your key. Check JSEARCH_API_KEY, and that you subscribed "
            "to its free Basic plan on RapidAPI."
        )
    if response.status_code == 429:
        raise JobsError(
            "JSearch's limit was reached. Wait a minute. If it still fails, this "
            "month's free requests are used up. Company boards still work."
        )
    data = _json(response, "JSearch").get("data") or {}
    return {
        "jobs": _usable([from_jsearch(item) for item in data.get("jobs") or []]),
        "cursor": data.get("cursor") or "",
        "left": response.headers.get("x-ratelimit-requests-remaining"),
    }


@st.cache_data(ttl=JOBS_CACHE_HOURS * 3600, max_entries=50, show_spinner=False)
def fetch_greenhouse(board: str) -> list[dict]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
    response = _get(url, {"content": "true"}, "Greenhouse")
    if response.status_code == 404:
        raise JobsError(f"Greenhouse has no board called '{board}'.")
    items = _json(response, "Greenhouse").get("jobs") or []
    return _usable([from_greenhouse(item, board) for item in items])


@st.cache_data(ttl=JOBS_CACHE_HOURS * 3600, max_entries=50, show_spinner=False)
def fetch_lever(board: str) -> list[dict]:
    """Fetch up to 300 postings, in pages because big boards are slow to send."""

    def page(host: str, number: int) -> httpx.Response:
        params = {"mode": "json", "limit": LEVER_PAGE, "skip": number * LEVER_PAGE}
        return _get(f"https://{host}/v0/postings/{board}", params, "Lever")

    for host in ("api.lever.co", "api.eu.lever.co"):
        first = page(host, 0)
        if first.status_code != 404:
            break
    else:
        raise JobsError(f"Lever has no board called '{board}'.")

    items = _json(first, "Lever")
    if len(items) == LEVER_PAGE:
        with ThreadPoolExecutor(LEVER_PAGES) as pool:
            for more in pool.map(lambda n: page(host, n), range(1, LEVER_PAGES)):
                items += _json(more, "Lever")
    return _usable([from_lever(item, board) for item in items])


def board_names(typed: str) -> list[str]:
    """Accept board names or pasted board links, separated by commas or spaces."""
    names = []
    for part in re.split(r"[,\s]+", typed.strip()):
        found = re.search(r"(?:greenhouse\.io|lever\.co)/([^/?#]+)", part)
        name = found.group(1) if found else part
        if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name) and name.lower() not in names:
            names.append(name.lower())
    return names


def jsearch_query(keywords: str, where: str, internship: bool, remote: bool) -> str:
    """Write the search as a sentence, the way Google for Jobs expects it."""
    words = " ".join(keywords.lower().split())
    if internship and not INTERNSHIP.search(words):
        words += " internship"
    if remote and not REMOTE.search(words):
        words += " remote"
    place = " ".join(where.lower().split())
    return f"{words} in {place}".strip() if place else words.strip()


# --- Filtering and ranking, without AI ---------------------------------------


def keep(job: dict, search: dict, now: datetime) -> bool:
    if search["internship"] and not job["internship"]:
        return False
    if search["remote"] and not job["remote"]:
        return False
    if search["days"]:
        # Whole days, because many adverts give a date without a time.
        oldest = (now - timedelta(days=search["days"])).date()
        if job["date"]:
            if datetime.fromisoformat(job["date"]).date() < oldest:
                return False
        elif job["source"] != "JSearch" or search["days"] == 14:
            return False  # JSearch already applied the other date ranges itself.
    if job["source"] == "JSearch":
        return True  # Already searched by keyword and place.
    words = search["keywords"].lower().split()
    everything = f"{job['title']}\n{job['text']}".lower()
    return (
        all(word in everything for word in words)
        and search["where"].strip().lower() in job["location"].lower()
    )


def without_repeats(jobs: list[dict]) -> list[dict]:
    """Drop repeated adverts, preferring the copy on a company's own board."""

    def name(job):
        return job["title"].casefold(), job["company"].casefold()

    own = {name(job) for job in jobs if job["source"] != "JSearch"}
    kept, seen = [], set()
    for job in jobs:
        marks = {job["key"]}
        if job["source"] == "JSearch":
            if name(job) in own:
                continue
            marks.add((*name(job), job["location"].casefold()))
        if not marks & seen:
            seen |= marks
            kept.append(job)
    return kept


def skills_mentioned(skills: list[str], job: dict) -> list[str]:
    text = f"{job['title']}\n{job['text']}"
    found = []
    for skill in skills:
        core = re.sub(r"\b(basic|intermediate|advanced)\b", "", skill, flags=re.I).strip()
        if not core:
            continue
        # Very short names such as R or Go must match capitals exactly.
        flags = 0 if len(core) <= 2 else re.I
        edge = r"[A-Za-z0-9+#&]"
        if re.search(rf"(?<!{edge}){re.escape(core)}(?!{edge})", text, flags):
            found.append(skill)
    return found


def newest_first(job: dict) -> float:
    return -datetime.fromisoformat(job["date"]).timestamp() if job["date"] else 0
