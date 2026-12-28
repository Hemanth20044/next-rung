import streamlit as st

from services.ai import AIError, check_gemini
from services.database import DatabaseError, check_supabase, current_user
from settings import GEMINI_MODEL

st.title("Setup check")
st.write(f"Gemini model in use: `{GEMINI_MODEL}`")

if st.button("Test my connections", type="primary"):
    checks = [("Supabase", check_supabase, DatabaseError)]
    if current_user():
        checks.append(("Gemini", check_gemini, AIError))
    else:
        st.info("Sign in to test Gemini too, because each test uses one AI request.")
    for name, check, problem in checks:
        try:
            with st.spinner(f"Testing {name}..."):
                check()
            st.success(f"{name} is connected.")
        except problem as error:
            st.error(f"{name}: {error}")
