# Next Rung

[![Tests](https://github.com/Hemanth20044/next-rung/actions/workflows/tests.yml/badge.svg)](https://github.com/Hemanth20044/next-rung/actions/workflows/tests.yml)

**Live app: https://next-rung-mhlu.onrender.com** (choose **Try a sample**, no account needed)

A free career helper. It compares your resume with a job, shows the line that supports
each match, plans what to learn, finds jobs and tracks your applications.

Built with Python, Streamlit, Supabase, Gemini and PyMuPDF. To put it online, see
[Deploy](#deploy-to-render).

## How it works

- **Scores come from code, not AI.** Gemini labels each job requirement and points to a
  resume line by number. The app looks that line up itself, gives no credit if it does
  not exist, and does the arithmetic in `services/match.py`.
- **Each person's data is separate.** Row level security in the database decides who can
  read a row, so a mistake in the app's pages cannot show it to another user.
- **Drafts cannot invent facts unnoticed.** A second AI request checks every claim, code
  flags unknown numbers, and flagged text cannot be approved (`services/drafts.py`).
- **A busy AI model is skipped.** The app moves to the next one in `settings.py` by itself.
- **Free limits are protected.** Real AI needs sign-in, results are reused, and there are
  limits per person and per day (`services/limits.py`).
- **Tests try to break it.** They check the scoring rules, and act as a second user trying
  to reach someone else's data (`tests/`).

## Set up (once)

You need Python 3.11 or newer. Open PowerShell in this folder and run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .streamlit\secrets.toml.example .streamlit\secrets.toml
```

Then open `.streamlit/secrets.toml` and paste in your keys:

| Setting | Where to get it |
| --- | --- |
| `GEMINI_API_KEY` | https://aistudio.google.com : sign in and create an API key |
| `SUPABASE_URL` | https://supabase.com : create a free project, then click **Connect** |
| `SUPABASE_KEY` | Supabase **Settings > API Keys** : the *publishable* key |

Next, create the database tables. In Supabase open **SQL Editor**, then paste in and
**Run** each of these once, in this order:

1. `database/setup.sql`
2. `database/02_proof_and_matches.sql`
3. `database/03_applications.sql`
4. `database/04_job_checks.sql`
5. `database/05_account_safety.sql`
6. `database/06_links_and_dates.sql`

To stay free, do not turn on billing in either service.

## Run

```powershell
.\.venv\Scripts\python.exe -m streamlit run server.py
```

Your browser opens http://localhost:8501.
Press `Ctrl+C` in PowerShell to stop.

## Sign-in emails

New accounts must confirm their email. Supabase's built-in email service only
sends to members of your own Supabase project team, about 2 emails an hour.

- Under **Authentication > URL Configuration**, set **Site URL** to
  `http://localhost:8501` so the confirmation link opens this app.
- To test with other addresses, turn off email confirmation for the Email
  provider under **Authentication**. Turn it back on before sharing the app.
- To share the app with other people, connect your own email (SMTP) service.

For **Forgot password** to work, add these under **Authentication > URL Configuration >
Redirect URLs** (use your own app address in the second):

- `http://localhost:8501/**`
- `https://your-app.onrender.com/**`

Reset links last an hour and stop working if the app restarts.

## Staying signed in

Refreshing the page keeps you signed in until you close the browser, or for 30 days if
you tick **Keep me signed in on this device**. The login is kept in a cookie that page
scripts cannot read, and signing out cancels it (`services/stay.py`). This needs the
app to be started with `server.py`, as shown above. Text you have not saved is still
lost on a refresh.

## Project links and experience dates

**Build my profile** also picks up each project's live link and GitHub link, including
links hidden behind words in the PDF, and the start and end of each job. The app drops
any link or year that is not in the resume. Add or correct them there, or later on
**My profile**. The app works out how long each job lasted, counting the first and last
month. If you give only years, it shows them without a length.

## Resume match

Paste a job advert to see each requirement marked matched, partial or missing.
Gemini labels the requirements and points to a resume line; the score is worked
out in `services/match.py`: required skills 50, experience and projects 30,
preferred extras 10, education 10. Partial earns half. If an advert asks for
nothing in a group, its points are shared among the others in proportion.

The score describes how well the resume covers the advert. It is not a prediction
about being hired. The advert is never saved. If you click **Save this match**, its
requirements, results and supporting lines are.

**My progress** checks the same saved requirements again and compares the scores.
AI can judge a line slightly differently each time, so ignore very small changes.

## My proof

Add projects, links and certificates. Each has one of two labels:

- **My claim** : you told the app about it
- **Link works** : the app opened the link on the date shown

Neither shows that the work is yours or the claim is true. Some sites, such as
LinkedIn, block automatic checks, so their links may stay **My claim**.

## Find jobs

Searches three places, with internship, remote and date filters:

- **Popular sites** such as LinkedIn, Indeed and Glassdoor, through JSearch, which
  reads Google for Jobs. JSearch is an independent service, not run by those sites.
  1. Sign up at https://rapidapi.com and search for **JSearch** by OpenWeb Ninja.
  2. Subscribe to its free **Basic** plan (200 requests a month, no card).
  3. Copy your `X-RapidAPI-Key` into `.streamlit/secrets.toml`:

     ```toml
     JSEARCH_API_KEY = "your key"
     ```

  Each new search uses one request for about 10 jobs. Repeating a search within 24
  hours is free until the app restarts. You need to be signed in.
- **Greenhouse** and **Lever** : public boards of companies you choose, no key needed.
  The company name is in the careers link, such as `jobs.lever.co/company`. For very
  large Lever boards, only the first 300 jobs are read.

Jobs are ranked by how many of your saved skills the advert mentions, which uses no
AI. You can then have the top few checked by AI. `settings.py` holds the limits (5
per click, 20 per day) and how long searches are remembered (6 hours).

## Find startups

Suggests startups to write to, even if they have not advertised a job. They come from
[a free daily copy](https://github.com/yc-oss/api) of Y Combinator's public directory,
from last year's batches onwards, so no key is needed.

Code ranks the list by the words it shares with your profile. AI then chooses up to 5
of the best 30 and names the profile line behind each choice. It can only choose from
the list, so it cannot invent a startup. **Write an email** makes a short cold email
that goes through the same claim check as the other drafts.

The app never looks up or guesses email addresses, and never sends anything. Most
startups in the directory are in the United States, so other places have few.

## Tailored drafts

Pick a saved job to draft resume bullets and an email from your profile and proof.
A second AI request checks every claim, and the app flags numbers that are not in
your profile. Flagged text cannot be approved, and edited text is checked again.
Only approved text can be copied or saved. The app never sends email. AI checks can
miss things, so read every line yourself.

## Application tracker

Each application has a status, a next step and a deadline. Past deadlines are shown
as overdue unless the application is finished. **Step done** clears the deadline.

## When something goes wrong

| Message | What to do |
| --- | --- |
| Part of the database is missing | Run the database script you have not run yet |
| The AI is very busy right now | Every model in `GEMINI_MODELS` was busy or over its limit. Wait a minute. If it continues, try tomorrow |
| You have made a lot of AI requests | The app's own limit. Change it in `settings.py` |
| No text found in a PDF | It is a scanned picture. Export it again from Word or Docs |
| Could not reach your project | Free Supabase projects pause after 7 quiet days. Resume it in the dashboard |

## Folders

- `server.py` : starts the app
- `app.py` : lists the pages
- `settings.py` : app name, Gemini models, limits, privacy contact
- `sample.py` : the invented person and job
- `views/` : what each page shows
- `components.py` : pieces of screen that several pages share
- `services/` : code for PDFs, Gemini, Supabase, jobs, scoring and limits
- `database/` : the tables and their privacy rules (row level security)
- `.streamlit/` : colours, and your private keys
- `static/` : the logo
- `render.yaml` : how Render runs the app
- `tests/` : automatic checks

## Tests

GitHub runs all of these after every upload (`.github/workflows/tests.yml`). They need
no keys or internet:

```powershell
.\.venv\Scripts\python.exe -m unittest discover tests
```

`test_scoring.py` checks the arithmetic, `test_startups.py` checks links, dates and startups, `test_privacy.py` checks that data stays
private, and `test_app.py` checks the pages.

An optional test, which needs Node.js, runs the database scripts on a temporary
database and tries to break in as another user:

```powershell
cd tests\database
npm install
npm test
```

## Deploy to Render

[Render](https://render.com) runs the app free. After 15 quiet minutes it sleeps, then
wakes by itself in about a minute when someone opens the link.

1. **Put the code on GitHub.** Before uploading, check that
   `git status --ignored` lists `.streamlit/secrets.toml` under ignored files.
2. Sign in at https://dashboard.render.com with GitHub. Choose **New > Blueprint** and
   pick this repository. Render reads the settings from `render.yaml`.
3. Paste your own keys when asked. They are the same ones as in
   `.streamlit/secrets.toml`, without the quotation marks. Leave `JSEARCH_API_KEY`
   empty if you do not use it.
4. When it is live, copy your `https://....onrender.com` address. In Supabase, under
   **Authentication > URL Configuration**, make it the **Site URL**, and add the same
   address followed by `/**` to **Redirect URLs**.
5. Open the app and try **Try a sample**, then sign in.

**To stop it sleeping,** make a free monitor at a site such as https://uptimerobot.com
that opens `https://your-app.onrender.com/_stcore/health` every 10 minutes. Render gives
750 free hours a month and a full month is at most 744, so this covers one app only.
Render can still restart free apps at any time.

**Supabase pauses too,** after about 7 days with little use, and the monitor above does
not prevent that. It emails you a week before. Open the app and sign in, or resume the
project in its dashboard.

Before inviting other people:

- Set `PRIVACY_CONTACT` and `SOURCE_URL` in `settings.py`.
- In Supabase, set the minimum password length to match `MIN_PASSWORD`.
- Turn on two-step login for GitHub, Google, Supabase and RapidAPI.
- Connect your own email (SMTP) service in Supabase, or new people cannot sign up.
- Keep email confirmation on.

To update the app, push to GitHub. It redeploys by itself. To change keys, use
**Environment** in Render, not GitHub.

## Privacy

The app's **Privacy** page explains this to users. If you change what the app saves or
where it sends data, update `views/privacy.py` too. It is a plain description, not
legal advice.

- Never share or upload `.streamlit/secrets.toml`.
- Row level security lets each person reach only their own rows. You, as the owner,
  can see the whole database.
- **Account > Delete my data** removes everything someone saved. **Delete my account**
  also removes their login and email.
- Five wrong passwords pause sign-in for that email for 15 minutes.
- Real AI needs sign-in and has limits per person and per day, in `settings.py`.

## Licence

AGPL-3.0, see `LICENSE`. PyMuPDF, which reads the PDFs, uses the same licence. If you
run a changed version for other people, you must offer them its source code.
