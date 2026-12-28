"""Start here. Run with: python -m streamlit run server.py

Runs app.py, plus one extra address that sets the login cookie.
"""

import streamlit as st
from starlette.routing import Route

from services.stay import PATH, set_cookie

app = st.App("app.py", routes=[Route(PATH, set_cookie, methods=["POST"])])
