"""Settings you can safely change. Private keys do NOT belong here."""

import streamlit as st

APP_NAME = "Next Rung"
TAGLINE = "Find the next step in your career, and get ready to take it."

# To switch models, change this one line. Models with a free tier are listed at:
# https://aistudio.google.com/docs/pricing
GEMINI_MODEL = "gemini-3.5-flash-lite"
# Longer resumes are cut to this many characters to save free quota.
MAX_RESUME_CHARS = 20_000
MAX_JOB_CHARS = 15_000
MIN_JOB_CHARS = 80  # Shorter adverts are refused before using any AI
MAX_PDF_PAGES = 20

# Give up on a Gemini reply after this many seconds.
GEMINI_TIMEOUT_SECONDS = 60

# Job search. Boards listed here are filled in for you; change them freely.
GREENHOUSE_BOARDS = ["duolingo", "figma"]
LEVER_BOARDS = []  # For example: ["palantir"], a big board that loads slowly
JOBS_CACHE_HOURS = 6
JSEARCH_CACHE_HOURS = 24  # Longer, because the free plan is 200 requests a month

# Each AI job check uses one Gemini request.
AI_JOBS_PER_CLICK = 5
AI_JOBS_PER_DAY = 20

# Limits on all AI requests, to protect your free allowance once others can sign in.
AI_PER_PERSON_PER_HOUR = 40
AI_PER_DAY = 200  # Everyone together
JSEARCH_PER_PERSON_PER_DAY = 15  # New searches only. Repeats are free
LINK_CHECKS_PER_HOUR = 30

# Sign-in
MIN_PASSWORD = 8  # Set the same number in Supabase too
WRONG_PASSWORDS = 5  # Then that account waits 15 minutes

# Shown on the Privacy page, for example an email address you are happy to publish.
PRIVACY_CONTACT = ""

# Your public GitHub address. The AGPL licence asks for a link to the code.
SOURCE_URL = "https://github.com/Hemanth20044/next-rung"

AI_WARNING = (
    "This app uses Gemini's free tier. Google may use the resume, job and proof text you send, and "
    "the AI's replies, to improve its products, and people may review them. Remove "
    "your phone number, address, ID numbers and anything confidential first."
)

CATEGORIES = {
    "education": "Education",
    "skills": "Skills",
    "projects": "Projects",
    "experience": "Experience",
}


def get_secret(name: str) -> str:
    """Return a key from .streamlit/secrets.toml, or "" if it is not filled in."""
    try:
        value = str(st.secrets.get(name, "")).strip()
    except FileNotFoundError:
        return ""
    is_placeholder = value.startswith("paste-") or "your-project-id" in value
    return "" if is_placeholder else value
