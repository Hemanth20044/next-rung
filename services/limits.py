"""Limits that protect accounts and the free allowances.

Counts are kept in memory for the whole app, so refreshing the page changes
nothing, but they start again when the app restarts. Only account ids and
scrambled email addresses are kept, never what anyone wrote.
"""

import hashlib
import threading
import time

import streamlit as st

from settings import (
    AI_PER_DAY,
    AI_PER_PERSON_PER_HOUR,
    JSEARCH_PER_PERSON_PER_DAY,
    LINK_CHECKS_PER_HOUR,
    WRONG_PASSWORDS,
)

MINUTE, HOUR, DAY = 60, 3600, 86400


class LimitError(Exception):
    """A limit was reached, explained in words the user can act on."""


class Limiter:
    def __init__(self, limit: int, seconds: int, message: str):
        self.limit, self.seconds, self.message = limit, seconds, message
        self.lock = threading.RLock()
        self.used = []  # (time, who)

    def check(self, who: str) -> None:
        """Raise LimitError if this person has none left."""
        now = time.time()
        with self.lock:
            self.used = [entry for entry in self.used if entry[0] > now - self.seconds]
            times = [when for when, person in self.used if person == who]
            if len(times) >= self.limit:
                minutes = int((min(times) + self.seconds - now) / 60) + 1
                wait = f"{minutes} min" if minutes < 90 else f"{round(minutes / 60)} hours"
                raise LimitError(f"{self.message} Try again in {wait}.")

    def add(self, who: str) -> None:
        with self.lock:
            self.used.append((time.time(), who))

    def use(self, who: str) -> None:
        with self.lock:
            self.check(who)
            self.add(who)

    def clear(self, who: str) -> None:
        with self.lock:
            self.used = [entry for entry in self.used if entry[1] != who]


@st.cache_resource
def limiters() -> dict[str, Limiter]:
    return {
        "ai": Limiter(AI_PER_PERSON_PER_HOUR, HOUR, "You have made a lot of AI requests."),
        "ai_everyone": Limiter(AI_PER_DAY, DAY, "The app has used its AI allowance."),
        "jsearch": Limiter(
            JSEARCH_PER_PERSON_PER_DAY, DAY, "You have used your popular-site searches."
        ),
        "links": Limiter(LINK_CHECKS_PER_HOUR, HOUR, "You have checked a lot of links."),
        "passwords": Limiter(WRONG_PASSWORDS, 15 * MINUTE, "Too many wrong passwords."),
        "resets": Limiter(3, HOUR, "Too many reset emails were requested."),
    }


def use(name: str, who: str) -> None:
    limiters()[name].use(who)


def use_ai(who: str) -> None:
    limiters()["ai_everyone"].check("all")
    use("ai", who)
    limiters()["ai_everyone"].add("all")


def scrambled(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()
