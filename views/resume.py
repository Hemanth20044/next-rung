import streamlit as st

from components import require_sign_in
from services.ai import AIError, review_resume
from services.pdf import PDFError, read_pdf
from settings import AI_WARNING

st.title("Resume notes")
require_sign_in()
st.warning(AI_WARNING, title="Before you upload")

role = st.text_input("Job you want", placeholder="Junior data analyst", max_chars=100)
upload = st.file_uploader("Your resume (PDF, up to 5 MB)", type="pdf")

if st.button("Get notes", type="primary", disabled=not (role.strip() and upload)):
    try:
        with st.spinner("Reading your resume..."):
            text = read_pdf(upload.getvalue())
            notes = review_resume(text, role.strip())
        # Plain text, so nothing hidden in a PDF can add links or outside images.
        st.text(notes)
        st.caption("AI can make mistakes. Check every suggestion before using it.")
    except (PDFError, AIError) as error:
        st.error(str(error))
