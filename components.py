"""Pieces of screen that more than one page uses."""

import streamlit as st

from services.ai import AIError, make_learning_plan
from services.database import MissingTableError, current_user, list_items, list_proof
from services.details import EXTRAS, HINTS, MAX_URL
from services.match import (
    GROUP_NAMES,
    WEIGHTS,
    profile_lines,
    proof_lines,
    score_match,
    split_lines,
)
from services.pdf import read_pdf

STATUS_LABELS = {
    "matched": "✅ Matched",
    "partial": "🟡 Partial",
    "missing": "❌ Missing",
}
SOURCES = {"profile": "My saved profile", "pdf": "A PDF resume"}


def require_sign_in() -> None:
    """Stop the page here for visitors, and show them where to go instead."""
    if current_user():
        return
    st.info("Sign in to use this with your own resume. The sample needs no account.")
    st.page_link("views/account.py", label="Sign in or create an account", icon=":material/key:")
    st.page_link("views/demo.py", label="Try a sample", icon=":material/science:")
    st.stop()


def extra_boxes(category: str, current: dict, key: str) -> dict:
    """Draw the link or date boxes for one item and return what was typed."""
    boxes = EXTRAS.get(category, {})
    if not boxes:
        return {}
    typed = {}
    for column, (field, label) in zip(st.columns(len(boxes)), boxes.items(), strict=True):
        typed[field] = column.text_input(
            f"{label} (optional)",
            current.get(field) or "",
            max_chars=MAX_URL,
            placeholder=HINTS[field],
            key=f"{field}-{key}",
            autocomplete="off",
        )
    return typed


def pick_source() -> str:
    return st.segmented_control(
        "Compare the job with",
        list(SOURCES),
        format_func=SOURCES.get,
        default="profile",
        required=True,
        help="Anything you added on the My proof page is included too.",
    )


def load_lines(source: str, upload) -> list[str]:
    """Return the lines to compare, starting with anything added as proof."""
    if source == "pdf":
        lines = split_lines(read_pdf(upload.getvalue()))
    else:
        lines = profile_lines(list_items())
    try:
        # First, so a very long resume cannot push them past the size limit.
        lines = proof_lines(list_proof()) + lines
    except MissingTableError:
        pass  # The second database script has not been run yet.
    return lines


def show_match(requirements: list[dict]) -> None:
    result = score_match(requirements)
    st.metric("Resume match", f"{result['total']} / 100")
    st.caption(
        "This shows how much of the advert your resume covers. It does not predict "
        "whether you will be hired. AI sorted the requirements, so check them yourself."
    )

    must_haves = [r for r in requirements if r["must_have"]]
    failed = [r for r in must_haves if r["status"] == "missing"]
    partial = [r for r in must_haves if r["status"] == "partial"]
    if failed:
        st.error(
            "Your resume does not show these. If you have them, add them to it.",
            title=f"Failed must-haves: {len(failed)}",
        )
        for requirement in failed:
            st.text(f"• {requirement['text']}")
    if partial:
        st.warning(
            "Your resume shows only part of these.",
            title=f"Partly met must-haves: {len(partial)}",
        )
        for requirement in partial:
            st.text(f"• {requirement['text']}")
    if must_haves and not failed and not partial:
        st.success("Your resume shows every must-have.")

    for group, name in GROUP_NAMES.items():
        if group not in result["groups"]:
            continue
        points = result["groups"][group]
        st.header(name)
        st.caption(f"{points['earned']:.1f} of {points['available']:.1f} points")
        for requirement in requirements:
            if requirement["group"] != group:
                continue
            with st.container(border=True):
                label = STATUS_LABELS[requirement["status"]]
                must = " · Must-have" if requirement["must_have"] else ""
                st.markdown(f"**{label}**{must}")
                # st.text shows words exactly, without treating them as formatting.
                st.text(requirement["text"])
                if requirement["evidence"]:
                    st.caption("Supporting resume line")
                    st.text(requirement["evidence"])

    with st.expander("How the score works"):
        st.write(
            "Matched earns full credit, partial earns half, and missing earns none. "
            "Each group's points are shared equally among its requirements."
        )
        for group, weight in WEIGHTS.items():
            st.write(f"- {GROUP_NAMES[group]}: {weight} points")
        st.write(
            "If the advert asks for nothing in a group, its points are shared among "
            "the other groups. Failed must-haves are flagged but take off no extra "
            "points."
        )


def show_learning_plan(requirements: list[dict], match_id: str) -> None:
    """Offer a plan for what is missing. Kept until the session ends."""
    missing = [r["text"] for r in requirements if r["status"] == "missing"]
    if not missing:
        return
    st.header("Learning plan")
    plans = st.session_state.setdefault("plans", {})

    if match_id not in plans:
        st.write(f"Get steps and a small project for what is missing ({len(missing)}).")
        if not st.button("Make my learning plan", key=f"plan-{match_id}"):
            return
        try:
            with st.spinner("Planning..."):
                plans[match_id] = make_learning_plan(missing)
        except AIError as error:
            st.error(str(error))
            return

    show_plans(plans[match_id])
    st.caption("AI wrote this plan, so check it. It is not saved when you sign out.")
    st.page_link("views/proof.py", label="Finished something? Add it", icon=":material/attach_file:")


def show_plans(plans: list[dict]) -> None:
    for plan in plans:
        with st.expander(plan["requirement"]):
            for number, step in enumerate(plan["steps"], 1):
                st.text(f"{number}. {step}")
            if plan["search_for"]:
                st.caption("Search for free lessons using")
                st.text(plan["search_for"])
            if plan["project_title"]:
                st.caption("Small project")
                st.text(plan["project_title"])
                st.text(plan["project_steps"])
