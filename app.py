"""Start here. Run with: python -m streamlit run app.py

Runs menu.py, plus one extra address that sets the login cookie.
"""

import streamlit as st
from starlette.routing import Route

from services.stay import PATH, set_cookie

app = st.App("menu.py", routes=[Route(PATH, set_cookie, methods=["POST"])])
