from datetime import UTC, datetime

import streamlit as st

from components import STATUS_LABELS, load_lines
from services.ai import AIError
from services.database import (
    DatabaseError,
    MissingTableError,
    current_user,
    list_items,
    list_job_checks,
)
from services.job_checks import allowed_now, check_job, fingerprint, saved_results
from services.jobs import (
    COUNTRIES,
    JobsError,
    board_names,
    fetch_greenhouse,
    fetch_jsearch,
    fetch_lever,
    jsearch_query,
    jsearch_ready,
    keep,
    newest_first,
    skills_mentioned,
    without_repeats,
)
from services.match import score_match
from settings import (
    AI_JOBS_PER_DAY,
    AI_NOTE,
    GREENHOUSE_BOARDS,
    JOBS_CACHE_HOURS,
    JSEARCH_CACHE_HOURS,
    LEVER_BOARDS,
)

MAX_BOARDS, PAGE_SIZE = 10, 20
DATES = {None: "Any date", 1: "1 day", 3: "3 days", 7: "7 days", 14: "14 days", 30: "30 days"}

st.title("Find jobs")
st.write(
    "Search popular sites such as LinkedIn, Indeed and Glassdoor through Google for "
    "Jobs, plus the public job boards of companies you choose."
)

# Signed-in people only, so visitors cannot use up the small monthly allowance.
ready = jsearch_ready() and current_user() is not None
if not jsearch_ready():
    st.info(
        "Popular sites are off until you add a free JSearch key. README.md explains "
        "how. Company boards work without a key."
    )
elif not ready:
    st.info("Sign in to search popular sites. Company boards work without signing in.")

with st.form("search"):
    keywords = st.text_input("Keywords", placeholder="data analyst", max_chars=100, autocomplete="off")
    where = st.text_input("Place (optional)", placeholder="London", max_chars=100, autocomplete="off")
    with st.container(horizontal=True):
        internship = st.checkbox("Internships only")
        remote = st.checkbox("Remote only")
    days = st.segmented_control(
        "Posted within", list(DATES), format_func=DATES.get, default=None
    )
    country = None
    if ready:
        country = st.selectbox(
            "Country for popular sites",
            list(COUNTRIES),
            index=None,
            format_func=COUNTRIES.get,
            placeholder="Choose a country, or leave empty for company boards only",
        )
    with st.expander("Company boards"):
        st.write(
            "Paste a careers link such as jobs.lever.co/company, or just the company "
            f"part. Up to {MAX_BOARDS} of each, separated by commas."
        )
        greenhouse = st.text_input("Greenhouse boards", ", ".join(GREENHOUSE_BOARDS), autocomplete="off")
        lever = st.text_input("Lever boards", ", ".join(LEVER_BOARDS), autocomplete="off")
    if st.form_submit_button("Search", type="primary"):
        st.session_state.job_search = {
            "keywords": keywords,
            "where": where,
            "internship": internship,
            "remote": remote,
            "days": days,
            "country": country,
            "greenhouse": board_names(greenhouse)[:MAX_BOARDS],
            "lever": board_names(lever)[:MAX_BOARDS],
            "pages": 1,
        }
        st.session_state.jobs_shown = PAGE_SIZE

search = st.session_state.get("job_search")
if not search:
    st.stop()

tasks = [(fetch_greenhouse, (board,)) for board in search["greenhouse"]]
tasks += [(fetch_lever, (board,)) for board in search["lever"]]
if search["country"]:
    if not search["keywords"].strip():
        st.warning("Type a keyword to search popular sites.")
        search["country"] = None
if not tasks and not search["country"]:
    st.warning("Add a company board, or type a keyword and choose a country.")
    st.stop()

found, left, more_pages = [], None, False
with st.spinner("Searching..."):
    for fetch, arguments in tasks:
        try:
            found += fetch(*arguments)
        except JobsError as error:
            st.warning(str(error))
    if search["country"] and ready:
        options = (search["internship"], search["remote"])
        query = jsearch_query(search["keywords"], search["where"], *options)
        try:
            cursor = ""
            for _ in range(search["pages"]):
                answer = fetch_jsearch(
                    query, search["country"], search["days"], *options, cursor, current_user()["id"]
                )
                found += answer["jobs"]
                left, cursor = answer["left"], answer["cursor"]
                more_pages = bool(answer["jobs"] and cursor)
                if not more_pages:
                    break
        except JobsError as error:
            st.warning(str(error))

now = datetime.now(UTC)
jobs = [job for job in without_repeats(found) if keep(job, search, now)]

# Ranking needs a profile.
skills, lines, checks, checks_ready = [], [], [], False
if current_user():
    try:
        skills = [i["title"] for i in list_items() if i["category"] == "skills"]
        lines = load_lines("profile", None)
        checks = list_job_checks()
        checks_ready = True
    except MissingTableError:
        st.warning("Run database/04_job_checks.sql in Supabase to turn on AI checks.")
    except DatabaseError as error:
        st.error(str(error))

results = saved_results(checks)
for job in jobs:
    job["skills"] = skills_mentioned(skills, job)
    job["requirements"] = results.get((job["key"], fingerprint(job, lines)))
    job["match"] = score_match(job["requirements"])["total"] if job["requirements"] else None

checked = sorted(
    (j for j in jobs if j["match"] is not None), key=lambda j: (-j["match"], newest_first(j))
)
others = sorted(
    (j for j in jobs if j["match"] is None), key=lambda j: (-len(j["skills"]), newest_first(j))
)

st.header(f"Jobs found: {len(jobs)}")
st.caption(
    f"Results are remembered for {JSEARCH_CACHE_HOURS} hours for popular sites and "
    f"{JOBS_CACHE_HOURS} hours for company boards, so a job may have closed since. "
    "Remote and internship labels can be wrong, so check the advert."
)
if more_pages:
    with st.container(horizontal=True, vertical_alignment="center"):
        if st.button("Get about 10 more from popular sites"):
            search["pages"] += 1
            st.rerun()
        note = "Uses 1 free JSearch request."
        if left:
            note += f" At your last new search, {left} were left this month."
        st.caption(note)
if not jobs:
    st.write("Nothing matched. Try fewer keywords, a longer date range or more boards.")
    st.stop()

if not current_user():
    st.write("Newest first. To rank jobs by your skills, sign in and build a profile.")
elif not lines:
    st.write("Newest first. To rank jobs by your skills, build your profile.")
else:
    st.write("Ranked by resume match for AI-checked jobs, then by your skills mentioned.")

if checks_ready and lines:
    waiting = [job for job in others if job["text"]]
    allowed = allowed_now(checks)
    batch = waiting[:allowed]
    with st.container(border=True):
        st.subheader("AI resume match")
        if batch:
            st.caption(AI_NOTE)
            many = "s" if len(batch) != 1 else ""
            if st.button(f"Check the top {len(batch)} job{many} with AI"):
                bar = st.progress(0.0, "Checking...")
                try:
                    for number, job in enumerate(batch, 1):
                        check_job(job, lines)
                        bar.progress(number / len(batch), f"Checked {number} of {len(batch)}")
                except (AIError, DatabaseError) as error:
                    # Finished checks are already saved. Stop instead of retrying.
                    st.session_state.jobs_error = str(error)
                st.rerun()
        elif not allowed:
            st.write(f"You have used today's {AI_JOBS_PER_DAY} checks. More tomorrow.")
        else:
            st.write("There is nothing left to check in these results.")
        st.caption(
            f"Limit: {AI_JOBS_PER_DAY} jobs a day. Saved checks are reused for free."
        )
if problem := st.session_state.pop("jobs_error", None):
    st.error(problem)

shown = st.session_state.setdefault("jobs_shown", PAGE_SIZE)
for job in (checked + others)[:shown]:
    with st.container(border=True):
        # st.text shows advert words exactly, without treating them as formatting.
        st.text(job["title"])
        st.text(" · ".join(part for part in (job["company"], job["location"]) if part))
        date = f"{job['date_kind']} {job['date'][:10]}" if job["date"] else "No date given"
        tags = [date, job["site"]]
        tags += ["Internship"] * job["internship"] + ["Remote"] * job["remote"]
        st.caption(" · ".join(tags))

        if job["match"] is not None:
            st.markdown(f"**Resume match: {job['match']} / 100**")
            failed = [
                r
                for r in job["requirements"]
                if r["must_have"] and r["status"] == "missing"
            ]
            if failed:
                st.markdown(f":red[**❌ Failed must-haves: {len(failed)}**]")
            with st.expander("See each requirement"):
                for requirement in job["requirements"]:
                    must = " (must-have)" if requirement["must_have"] else ""
                    st.text(f"{STATUS_LABELS[requirement['status']]}{must}: {requirement['text']}")
                    if requirement["evidence"]:
                        st.caption("Supporting resume line")
                        st.text(requirement["evidence"])
                st.caption("This does not predict whether you will be hired.")
        elif skills:
            st.text(
                f"Mentions {len(job['skills'])} of your {len(skills)} skills"
                + (f": {', '.join(job['skills'])}" if job["skills"] else "")
            )

        with st.container(horizontal=True):
            for site, url in job["links"]:
                st.link_button(f"Open on {site}", url)

if len(jobs) > shown and st.button("Show more"):
    st.session_state.jobs_shown = shown + PAGE_SIZE
    st.rerun()
