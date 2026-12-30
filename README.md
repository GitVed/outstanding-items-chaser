# Outstanding Items Chaser

**The problem:** a project manager running several construction projects waits on other people for drawings, reports and sign-offs. Keeping track is slow, and things slip.

**What this does:** it reads the Excel list, finds what's overdue, and uses AI to write one reminder email to each person who's late. The project manager edits, approves or skips every email. Nothing sends by itself.

## Run it

You need Python 3.10 or newer.

```
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
```

Open `.env` and paste in your AI key. The example is set up for Google Gemini, which has a free tier. You can get a key at https://aistudio.google.com/apikey. Any service with an OpenAI-style chat endpoint works, including Ollama on your own computer. Then run:

```
streamlit run app.py
```

Click **Use the sample file**, or upload `data/sample_data.xlsx`.

## Use it

1. **What's overdue** groups late items by project or by person. **Received** takes an item off the list.
2. **Needs you** lists missing or wrong details. You can fix each one there.
3. **Emails** writes one email per person. Edit it, then approve or skip it.
4. **Read a reply** suggests updates from a reply you paste in. You choose which to apply.
5. **Weekly summary** starts with a blocker map: who is late, what to do next about it, and what's stuck because of it. Red dots need escalating. It also lists who to chase first, and AI turns it all into a short update to share. The map uses only the Excel file and plain rules, with no AI.
6. **How good is the AI?** shows the test results.

**Save updated Excel file** keeps the original layout and adds an activity log.

## How it works

| Job | Done by | Why |
|---|---|---|
| Find overdue items, pick the stage, group by person | Plain rules (`rules.py`) | Dates and counts must be exact |
| Write emails that fit the person, items and stage | AI (`ai.py`) | Four items at three stages, with private notes, need real writing |
| Work out what a messy reply means | AI (`ai.py`) | "Sent the plan this morning, no idea on the brief" doesn't fit a rule |
| Work out what each project is stuck on, and who to chase first | Plain rules (`rules.py`) | It's counting and sorting |
| Turn that into a short update | AI (`ai.py`) | It should read like a person wrote it |
| Check the AI's work | Plain rules (`checker.py`) | A check shouldn't make the same mistakes as the AI |
| Final decision | The project manager | |

For each email, the AI only sees the facts about that person's items. The checker then compares the draft with the Excel file. It looks for missing items, wrong or invented dates, made-up deadlines, wrong names, threats, a tone that doesn't fit the stage, and claims such as "as you mentioned" when the file has no note of it. Weekly summaries are checked in a similar way: item names, dates, people and counts. If it finds a problem, the AI gets up to two more tries. Anything still wrong is shown to the project manager. Edits are checked again too.

## With the sample file

| Open and overdue | Friendly | Firm | Escalate | Wait |
|---|---|---|---|---|
| 24 | 9 | 7 | 4 | 4 |

The tricky cases:

- **Four items at three stages, one person (Avery Stone):** one email at the highest stage. Two people asked for the items, so the project manager can pick the sender.
- **Nobody to escalate to (Omar Haddad, Wesley Tan):** flagged. The email is still firm, but doesn't claim anyone is copied.
- **No email address (Felix Arsenault):** the email can't be approved until someone adds one.
- **Due before it was requested (OI-032):** counted as overdue, but left out of emails until someone checks the date.
- **No due date (OI-020):** flagged, with no email.
- **Four late items hold up one thing (Project Alder's site plan resubmission):** the blocker map in the weekly summary puts this first. It isn't easy to see in the list.

## Tests

```
python -m pytest              # rules, checker and saving. No AI needed
python -m evals.run_evals     # how well the AI does. About 35 AI calls
```

The AI tests use 15 made-up replies with answers written beforehand, one email for everyone who needs one, and one summary per project. Results are saved in `evals/results.json` and shown in the app, including anything the AI got wrong.

The latest run, with `gemini-3.5-flash-lite`:

| Test | Result |
|---|---|
| Checker makes the right call on test emails (no AI) | 18 of 18 |
| Replies read correctly | 15 of 15 |
| Emails that passed the checker the first time | 14 of 14 |
| Weekly summaries that passed the checker the first time | 5 of 5 |

These scores look better than the AI really is:

- **The first run got 13 of 15 replies.** One failed because our code couldn't read an answer sent as a plain list. In the other, the AI mixed up "waiting on someone else" with "needs something from us". We fixed the code and made the instructions clearer, then tested on the same 15 replies. New replies will probably score lower.
- **Passing the checker doesn't mean an email is perfect.** The emails were also read one by one. In early versions the AI wrote things like "as you mentioned, your review was almost complete" when nobody had said that, and the checker missed it. It now catches that wording.
- **Results change from run to run.** The AI words things differently each time.

## What doesn't work yet

- It can't send email. You save each draft and open it in your own mail app, then click **I sent this**.
- Work is kept only while the page is open. Save the Excel file before you close or refresh it.
- The checker compares facts and wording. It can miss a made-up claim that has no date, name or number in it, so a person still has to read each email. In the last test, one email said an item "might be a quick one to pull together", which was a guess.
- It can flag wording that's fine. The project manager can approve anyway, and the log records it.
- A promised date is saved in the notes, but doesn't pause reminders.
- The free Gemini tier allows about 15 calls a minute. If the limit is reached, the tool waits and tries again.
- One person at a time, in English, with `.xlsx` files laid out like the sample.

## What's made up

- All people, companies, projects and replies are made up. Claude helped write the test replies and their right answers. A different AI, the one named in `.env`, takes the test.
- One test in `tests/` uses a stand-in for the AI, so it runs without a key. The app itself always calls the real model. No emails, replies or summaries are written ahead of time or hard-coded. Only the test scores are saved.

## Tools used

- Claude (Anthropic) helped plan, write and test the code.
- The model named in `.env` writes the emails and summaries, and reads the replies. The default is Google Gemini.
- Open source: Streamlit, openpyxl, Requests, python-dotenv, pytest.
