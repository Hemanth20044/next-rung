"""Talks to Supabase: sign-in and saved profile items.

Each browser session keeps its own client in st.session_state. Never share clients
between people. services/stay.py is the one place that looks a client up again, and
only for someone who has that login's secret cookie.
"""

import base64
import copy
import functools
import json
import threading
import time
from datetime import UTC, datetime, timedelta
from weakref import WeakKeyDictionary

import httpx
import streamlit as st
from postgrest import APIError
from supabase import Client, ClientOptions, SupabaseException, create_client
from supabase_auth.errors import AuthError, AuthRetryableError

from services import stay
from services.details import EXTRA_FIELDS
from services.limits import LimitError, limiters, scrambled
from settings import get_secret

TABLE = "profile_items"
PROOF = "proof_items"
MATCHES = "job_matches"
APPLICATIONS = "applications"
CHECKS = "job_checks"

READ_SECONDS = 60  # How long saved things are remembered between clicks

AUTH_MESSAGES = {
    "invalid_credentials": "That email and password do not match.",
    "email_not_confirmed": "Click the link in your confirmation email first.",
    "same_password": "Choose a password you have not used here before.",
    "weak_password": "Choose a longer or less common password.",
    "user_already_exists": "That email already has an account. Sign in instead.",
    "email_exists": "That email already has an account. Sign in instead.",
    "email_address_invalid": "That email address was not accepted.",
    "validation_failed": "Check the email address and password.",
    "signup_disabled": "New accounts are turned off in Supabase.",
    "email_address_not_authorized": (
        "Supabase's free email service only sends to your project's own team. "
        "See 'Sign-in emails' in README.md."
    ),
    "over_request_rate_limit": "Too many tries. Wait a few minutes, then try again.",
    "over_email_send_rate_limit": (
        "Supabase's hourly email limit was reached. Try again in an hour, or see "
        "'Sign-in emails' in README.md."
    ),
}


class DatabaseError(Exception):
    """A Supabase problem, explained in words the user can act on."""


class MissingTableError(DatabaseError):
    """A script from the database folder has not been run yet."""


def _is_admin_key(key: str) -> bool:
    """True for keys that skip row level security, in the new or old format."""
    if key.startswith("sb_secret_"):
        return True
    try:
        payload = key.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))["role"] == "service_role"
    except (IndexError, KeyError, TypeError, ValueError):
        return False


def _credentials() -> tuple[str, str]:
    url, key = get_secret("SUPABASE_URL").rstrip("/"), get_secret("SUPABASE_KEY")
    if not url or not key:
        raise DatabaseError(
            "SUPABASE_URL or SUPABASE_KEY is missing from .streamlit/secrets.toml."
        )
    if _is_admin_key(key):
        raise DatabaseError(
            "SUPABASE_KEY is an admin key, which skips your privacy rules. "
            "Use the publishable key instead."
        )
    return url, key


# --- Sign-in -----------------------------------------------------------------


def _new_client() -> Client:
    url, key = _credentials()
    # No background refresh thread: _signed_in_client() refreshes when needed.
    try:
        return create_client(url, key, ClientOptions(auto_refresh_token=False))
    except (SupabaseException, httpx.InvalidURL) as error:
        raise DatabaseError("SUPABASE_URL or SUPABASE_KEY is not valid.") from error


def _auth_problem(error: AuthError) -> DatabaseError:
    if isinstance(error, AuthRetryableError):
        return DatabaseError("Could not reach Supabase. Try again in a moment.")
    code = getattr(error, "code", None)
    return DatabaseError(
        AUTH_MESSAGES.get(code, f"Sign-in did not work. (code {code or 'unknown'})")
    )


def _forget() -> None:
    """Empty this browser session and remove its login cookie."""
    if client := st.session_state.get("db_client"):
        stay.forget(client)
    st.session_state.clear()
    st.session_state.cookie_read = st.session_state.cookie_clear = True


def restore_login() -> None:
    """Sign someone back in after a reload, if their browser has a login cookie."""
    try:
        stay.restore(_new_client)
    except DatabaseError:
        pass  # Keys are missing. The Account page explains that.


def _remember(client: Client, user, keep: bool = False) -> None:
    _forget()
    st.session_state.keep = keep
    st.session_state.db_client = client
    st.session_state.user = {"id": user.id, "email": user.email}


def _check_password(email: str, password: str):
    """Return a signed-in client and user, pausing after repeated wrong passwords."""
    wrong, who = limiters()["passwords"], scrambled(email)
    try:
        wrong.check(who)
    except LimitError as error:
        raise DatabaseError(str(error)) from error
    client = _new_client()
    try:
        result = client.auth.sign_in_with_password(
            {"email": email, "password": password}
        )
    except AuthError as error:
        if getattr(error, "code", None) == "invalid_credentials":
            wrong.add(who)
        raise _auth_problem(error) from error
    wrong.clear(who)
    return client, result.user


def sign_in(email: str, password: str, keep: bool = False) -> None:
    _remember(*_check_password(email, password), keep)


def sign_up(email: str, password: str, keep: bool = False) -> bool:
    """Create an account. Returns True if signed in, False if email is pending."""
    client = _new_client()
    try:
        result = client.auth.sign_up({"email": email, "password": password})
    except AuthError as error:
        raise _auth_problem(error) from error
    if result.session is None:
        return False
    _remember(client, result.user, keep)
    return True


def current_user() -> dict | None:
    return st.session_state.get("user")


def sign_out() -> None:
    """Forget everything held for this browser session."""
    client = st.session_state.get("db_client")
    _forget()
    if client:
        try:
            client.auth.sign_out({"scope": "local"})
        except (AuthError, httpx.HTTPError):
            pass  # The login is already gone from this app.


# --- Saved items -------------------------------------------------------------


def _signed_in_client() -> Client:
    client = st.session_state.get("db_client")
    try:
        session = client.auth.get_session() if client else None
    except AuthRetryableError as error:
        raise _auth_problem(error) from error
    except AuthError:
        session = None
    if session is None:
        raise DatabaseError("Your sign-in has ended. Sign out, then sign in again.")
    return client


def _run(query) -> list[dict]:
    try:
        return query.execute().data
    except APIError as error:
        if error.code == "NR001":
            raise DatabaseError(
                "You have reached the storage limit. Remove something first."
            ) from error
        if error.code in ("PGRST202", "PGRST204", "PGRST205", "42P01", "42703"):
            raise MissingTableError(
                "Part of the database is missing. In Supabase's SQL Editor, run the script from the "
                "database folder that you have not run yet."
            ) from error
        if error.code in ("PGRST301", "PGRST302", "PGRST303"):
            raise DatabaseError(
                "Your sign-in has ended. Sign out, then sign in again."
            ) from error
        if str(error.code) == "429":
            raise DatabaseError("Too many requests. Wait a minute, then try again.") from error
        raise DatabaseError(
            f"Supabase refused the request. (code {error.code})"
        ) from error
    except httpx.HTTPError as error:
        raise DatabaseError("Could not reach Supabase. Try again in a moment.") from error


# How many times each login has changed something. Tabs that share a login share this.
_changes: WeakKeyDictionary = WeakKeyDictionary()
_changes_lock = threading.Lock()


def _change(client: Client, query) -> list[dict]:
    """Run a query that changes something, so older reads are not used again."""
    try:
        return _run(query)
    finally:  # Even after an error, because the change may still have been made.
        with _changes_lock:
            _changes[client] = _changes.get(client, 0) + 1


def _remembered(read):
    """Keep a read for a short time, because Streamlit reruns the page on every click.

    Rows stay in this person's own browser session, never in a shared cache.
    """

    @functools.wraps(read)
    def wrapper() -> list[dict]:
        client = _signed_in_client()
        saved = st.session_state.setdefault("saved_reads", {})
        version = _changes.get(client, 0)
        old = saved.get(read.__name__)
        if old and old["client"] is client and old["version"] == version:
            if time.monotonic() - old["when"] < READ_SECONDS:
                return copy.deepcopy(old["rows"])
        rows = read()
        saved[read.__name__] = {
            "client": client,
            "version": version,
            "when": time.monotonic(),
            "rows": copy.deepcopy(rows),
        }
        return rows

    return wrapper


@_remembered
def list_items() -> list[dict]:
    client = _signed_in_client()
    fields = "id, category, title, details"
    try:
        extended = ", ".join([fields, *EXTRA_FIELDS])
        return _run(client.table(TABLE).select(extended).order("created_at"))
    except MissingTableError:
        # Script 06 has not been run yet, so there are no links or dates to read.
        return _run(client.table(TABLE).select(fields).order("created_at"))


def save_items(items: list[dict]) -> int:
    client = _signed_in_client()
    # Only these fields are sent. The database adds the owner itself.
    extras = [name for name in EXTRA_FIELDS if any(item.get(name) for item in items)]
    rows = [
        {name: item[name] for name in ("category", "title", "details")}
        | {name: item.get(name) or None for name in extras}
        for item in items
    ]
    return len(_change(client, client.table(TABLE).insert(rows)))


def update_extras(item_id: str, values: dict) -> None:
    """Change an item's links or dates. Nothing else about it can be changed."""
    client = _signed_in_client()
    change = {name: values[name] or None for name in EXTRA_FIELDS if name in values}
    _change(client, client.table(TABLE).update(change).eq("id", item_id))


def delete_item(item_id: str) -> None:
    client = _signed_in_client()
    _change(client, client.table(TABLE).delete().eq("id", item_id))


def delete_all_items() -> int:
    """Delete everything this person saved, in every table."""
    client = _signed_in_client()
    user_id = current_user()["id"]
    count = 0
    for table in (TABLE, PROOF, MATCHES, APPLICATIONS, CHECKS):
        try:
            count += len(_change(client, client.table(table).delete().eq("user_id", user_id)))
        except MissingTableError:
            continue  # No table means there is nothing in it to delete.
    return count


def delete_account(password: str) -> None:
    """Delete the login and, through the database rules, everything saved with it."""
    client = _signed_in_client()
    _check_password(current_user()["email"], password)
    _run(client.rpc("delete_my_account"))
    _forget()


# --- Proof: projects, links and certificates ---------------------------------


def _link_time(works: bool) -> str | None:
    return datetime.now(UTC).isoformat() if works else None


@_remembered
def list_proof() -> list[dict]:
    client = _signed_in_client()
    fields = "id, kind, title, details, url, link_worked_at"
    return _run(client.table(PROOF).select(fields).order("created_at"))


def add_proof(kind: str, title: str, details: str, url: str | None, works: bool) -> None:
    client = _signed_in_client()
    row = {
        "kind": kind,
        "title": title,
        "details": details,
        "url": url,
        "link_worked_at": _link_time(works),
    }
    _change(client, client.table(PROOF).insert(row))


def set_link_result(item_id: str, works: bool) -> None:
    client = _signed_in_client()
    change = {"link_worked_at": _link_time(works)}
    _change(client, client.table(PROOF).update(change).eq("id", item_id))


def delete_proof(item_id: str) -> None:
    client = _signed_in_client()
    _change(client, client.table(PROOF).delete().eq("id", item_id))


# --- Saved matches -----------------------------------------------------------


@_remembered
def list_matches() -> list[dict]:
    client = _signed_in_client()
    fields = "id, job_id, job_title, source, requirements, created_at"
    return _run(client.table(MATCHES).select(fields).order("created_at"))


def save_match(job_id: str, job_title: str, source: str, requirements: list[dict]) -> None:
    client = _signed_in_client()
    row = {
        "job_id": job_id,
        "job_title": job_title,
        "source": source,
        "requirements": requirements,
    }
    _change(client, client.table(MATCHES).insert(row))


def delete_job(job_id: str) -> None:
    client = _signed_in_client()
    _change(client, client.table(MATCHES).delete().eq("job_id", job_id))


# --- Application tracker -----------------------------------------------------


@_remembered
def list_applications() -> list[dict]:
    client = _signed_in_client()
    fields = (
        "id, job_id, title, company, status, next_step, deadline, notes, approved_text"
    )
    return _run(client.table(APPLICATIONS).select(fields).order("created_at"))


def add_application(values: dict) -> None:
    client = _signed_in_client()
    _change(client, client.table(APPLICATIONS).insert(values))


def update_application(application_id: str, values: dict) -> None:
    client = _signed_in_client()
    _change(client, client.table(APPLICATIONS).update(values).eq("id", application_id))


def delete_application(application_id: str) -> None:
    client = _signed_in_client()
    _change(client, client.table(APPLICATIONS).delete().eq("id", application_id))


def save_approved_text(job_id: str, title: str, company: str, text: str) -> None:
    """Add approved text to this job's tracker entry, creating it if needed."""
    for application in list_applications.__wrapped__():  # The newest list, so none is added twice
        if application["job_id"] == job_id:
            update_application(application["id"], {"approved_text": text})
            return
    add_application(
        {"job_id": job_id, "title": title, "company": company, "approved_text": text}
    )


# --- AI job checks -----------------------------------------------------------


@_remembered
def list_job_checks() -> list[dict]:
    """Return the last 30 days of checks. Older ones are out of date anyway."""
    client = _signed_in_client()
    since = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    fields = "job_key, fingerprint, requirements, created_at"
    return _run(client.table(CHECKS).select(fields).gte("created_at", since))


def save_job_check(job_key: str, fingerprint: str, requirements: list[dict]) -> None:
    client = _signed_in_client()
    row = {"job_key": job_key, "fingerprint": fingerprint, "requirements": requirements}
    _change(client, client.table(CHECKS).insert(row))
    old = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    _change(client, client.table(CHECKS).delete().lt("created_at", old))
