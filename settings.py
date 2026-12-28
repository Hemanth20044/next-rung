"""Settings you can safely change. Private keys do NOT belong here."""

import os

import streamlit as st

APP_NAME = "Next Rung"
TAGLINE = "Find the next step in your career, and get ready to take it."

# The app uses the first model, and moves down the list by itself when one is busy.
# Fastest first. Models with a free tier are listed at:
# https://aistudio.google.com/docs/pricing
GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
]
# Longer resumes are cut to this many characters to save free quota.
MAX_RESUME_CHARS = 20_000
MAX_JOB_CHARS = 15_000
MIN_JOB_CHARS = 80  # Shorter adverts are refused before using any AI
MAX_PDF_PAGES = 20

# Give up on one model after this many seconds, and on all of them after the second.
GEMINI_TIMEOUT_SECONDS = 45
GEMINI_TOTAL_SECONDS = 100
BUSY_MODEL_REST_SECONDS = 60  # How long a busy model is skipped

# Job search. Boards listed here are filled in for you; change them freely.
GREENHOUSE_BOARDS = ["duolingo", "figma"]
LEVER_BOARDS = []  # For example: ["palantir"], a big board that loads slowly
JOBS_CACHE_HOURS = 6
JSEARCH_CACHE_HOURS = 24  # Longer, because the free plan is 200 requests a month

# Each AI job check uses one Gemini request.
AI_JOBS_PER_CLICK = 5
AI_JOBS_PER_DAY = 20

# Startup search. Each search uses one Gemini request, and each email uses two.
STARTUPS_CACHE_HOURS = 24
STARTUPS_SHORTLIST = 30  # How many the AI chooses from
STARTUPS_PER_SEARCH = 5

# Limits on all AI requests, to protect your free allowance once others can sign in.
AI_PER_PERSON_PER_HOUR = 40
AI_PER_DAY = 200  # Everyone together
JSEARCH_PER_PERSON_PER_DAY = 15  # New searches only. Repeats are free
LINK_CHECKS_PER_HOUR = 30

# Sign-in
MIN_PASSWORD = 8  # Set the same number in Supabase too
STAY_SIGNED_IN_DAYS = 30  # For people who tick "Keep me signed in"
WRONG_PASSWORDS = 5  # Then that account waits 15 minutes

# Shown on the Privacy page, for example an email address you are happy to publish.
PRIVACY_CONTACT = "kuretihemanth@gmail.com"

# Your public GitHub address. The AGPL licence asks for a link to the code.
SOURCE_URL = "https://github.com/Hemanth20044/next-rung"

# Shown in small print wherever text is sent to Gemini.
AI_NOTE = (
    "Uses Google Gemini's free tier. Google may use the text you send to improve its "
    "products, so leave out private details."
)

CATEGORIES = {
    "education": "Education",
    "skills": "Skills",
    "projects": "Projects",
    "experience": "Experience",
}


def get_secret(name: str) -> str:
    """Return a private key, or "" if it is not filled in.

    On your computer keys come from .streamlit/secrets.toml. Hosts such as Render
    pass them in as environment variables instead.
    """
    try:
        value = str(st.secrets.get(name, "")).strip()
    except FileNotFoundError:
        value = ""
    value = value or os.environ.get(name, "").strip()
    is_placeholder = value.startswith("paste-") or "your-project-id" in value
    return "" if is_placeholder else value
