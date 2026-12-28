import streamlit as st

from settings import APP_NAME, PRIVACY_CONTACT, SOURCE_URL

st.title("Privacy")
st.write(f"What {APP_NAME} does with your information, in plain words.")

st.header("What is saved")
st.markdown(
    """
- **Your account:** your email address and a scrambled form of your password, kept by
  Supabase, the database service.
- **What you choose to save:** profile items you tick, with their links
  and dates, proof you add, matches you save,
  applications you track and drafts you approve.
- **AI job checks:** the requirements found in a job and the resume lines that support
  them. These are saved by themselves when you ask for a check, so it is not repeated,
  and removed after about 30 days if you keep using checks.

- **One login cookie in your browser,** which only keeps you signed in when the page
  reloads. It goes when you sign out or close the browser, or after 30 days if you
  ticked **Keep me signed in**. It is not used for tracking.

Your PDF is never saved. The app reads it in memory and sends its text to Gemini.
"""
)

st.header("Who can see it")
st.markdown(
    """
- **Other users cannot.** Database rules let each account reach only its own rows.
- **The person who runs this app can,** because they manage the database. Only save
  what you are comfortable with them seeing.
"""
)

st.header("Who receives it")
st.markdown(
    """
- **Google Gemini** gets the resume, job and proof text when you press an AI button. On
  the free tier, Google may use that text and the replies to improve its products, and
  people may review them. This includes the links and dates on your profile.
- **JSearch** gets your search words, place and country when you search popular sites.
- **Greenhouse and Lever** are only asked for a company's job list.
- **The startup directory** is only asked for its public lists, never about you.
- **Websites you link to** are opened by the app to check that they work.
- **The hosting company** runs the app and keeps its own technical logs. Render,
  if used, runs it in the United States unless another region was chosen.

The app has no adverts and does not sell your information.
"""
)

st.header("Your choices")
st.markdown(
    """
- **Remove one thing** with the button beside it, or everything with **Delete my data**
  on the Account page.
- **Delete my account,** on the same page, also removes your login and email address.
- Text already sent to Gemini cannot be called back.
- Leave out ID numbers, health details, your full address and anything confidential.
"""
)

st.header("Questions")
if PRIVACY_CONTACT:
    st.text(f"Contact: {PRIVACY_CONTACT}")
else:
    st.write("Ask the person who shared this app with you.")

if SOURCE_URL:
    st.link_button("Read the source code", SOURCE_URL)
st.page_link("views/account.py", label="Go to Account", icon=":material/key:")
