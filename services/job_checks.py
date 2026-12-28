"""Runs AI job checks sparingly: reuses saved ones and stops at a daily limit."""

import hashlib
import json
from datetime import UTC, datetime

from services.ai import compare_job
from services.database import save_job_check
from services.match import attach_evidence
from settings import AI_JOBS_PER_CLICK, AI_JOBS_PER_DAY, GEMINI_MODELS


def fingerprint(job: dict, lines: list[str]) -> str:
    """The same advert, profile and main model always give the same fingerprint."""
    content = json.dumps([GEMINI_MODELS[0], job["title"], job["location"], job["text"], lines])
    return hashlib.sha256(content.encode()).hexdigest()


def saved_results(checks: list[dict]) -> dict:
    return {(c["job_key"], c["fingerprint"]): c["requirements"] for c in checks}


def used_today(checks: list[dict]) -> int:
    today = datetime.now(UTC).date()
    return sum(
        datetime.fromisoformat(c["created_at"]).astimezone(UTC).date() == today
        for c in checks
    )


def allowed_now(checks: list[dict]) -> int:
    return max(0, min(AI_JOBS_PER_CLICK, AI_JOBS_PER_DAY - used_today(checks)))


def check_job(job: dict, lines: list[str]) -> None:
    """Use one Gemini request, then save the result so it is never repeated."""
    advert = f"{job['title']}\n{job['location']}\n{job['text']}"
    requirements = attach_evidence(compare_job(lines, advert), lines)
    save_job_check(job["key"], fingerprint(job, lines), requirements)
