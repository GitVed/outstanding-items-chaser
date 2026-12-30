"""Checks the AI's work against the Excel data. No AI in this file."""

import re
from datetime import date, timedelta

import rules

MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}

MONTH_PATTERN = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
WEEKDAY_PATTERN = r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
ORDINAL = r"(?:st|nd|rd|th)?"
DATE_PATTERNS = [
    # December 7, 2026 / Dec 7
    r"\b(?:" + WEEKDAY_PATTERN + r",?\s+)?" + MONTH_PATTERN + r"\s+(\d{1,2})" + ORDINAL + r"\b(?:,?\s+(\d{4}))?",
    # 7 December 2026 / the 7th of Dec
    r"\b(?:" + WEEKDAY_PATTERN + r",?\s+)?(\d{1,2})" + ORDINAL + r"\s+(?:of\s+)?" + MONTH_PATTERN + r"(?:,?\s+(\d{4}))?",
]

# Wording that sets a deadline without naming a date.
DEADLINE_PATTERN = (
    r"\b(?:" + WEEKDAY_PATTERN + r"|tomorrow|tonight|by today|end of (?:the )?(?:day|week|month|year)"
    r"|(?:this|next) (?:week|month)|eod|eow|cob|close of business"
    r"|(?:within|in) (?:the next )?(?:a few|a couple of|\w+) (?:business |working )?(?:hours?|days?|weeks?))\b"
)
THREAT_PATTERN = r"\b(?:penalt\w+|legal action|lawsuit|sue|terminat\w+|breach|withhold\w*|liquidated|damages|back-?charge\w*|final notice)\b"
PRESSURE_PATTERN = r"\b(?:escalat\w+|unacceptable|immediately|urgent\w*|final reminder|failure to)\b"
COPY_PATTERN = r"\b(?:cc|cc'd|cc’d|copied|copying|looped in|looping in)\b"
TOLD_US_PATTERN = (
    r"\b(?:(?:you|you've|you have|you had) (?:already |previously |also )?"
    r"(?:mentioned|said|told|promised|indicated|noted|advised|assured)"
    r"|as (?:we )?(?:discussed|agreed)|our (?:last |recent )?(?:call|conversation|discussion|meeting)|your (?:last )?(?:update|reply|response|email))\b"
)
ASK_DATE_PATTERN = r"\b(?:delivery date|(?:what|which|a|the|firm|specific|confirmed|new|revised|expected) date|date (?:you|when|for|that|by)|when (?:you|we|can|will|it|they|each|this|the))\b"


# ---------- Finding dates ----------

def find_dates(text, today):
    """Find written dates. Returns the dates found and the text with them removed."""
    found = []
    rest = text

    for match in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", rest):
        found.append(safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3)), match.group(0), None))
    rest = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", rest)

    for match in re.finditer(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", rest):
        found.append({"date": None, "text": match.group(0), "weekday": None})  # 5/1 could be May or January
    rest = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", rest)

    for index in range(len(DATE_PATTERNS)):
        pattern = DATE_PATTERNS[index]
        for match in re.finditer(pattern, rest, re.IGNORECASE):
            weekday = match.group(1)
            if index == 0:
                month_text = match.group(2)
                day = int(match.group(3))
            else:
                day = int(match.group(2))
                month_text = match.group(3)
            month = month_number(month_text)
            if match.group(4):
                year = int(match.group(4))
            else:
                year = closest_year(month, day, today)
            found.append(safe_date(year, month, day, match.group(0).strip(), weekday))
        rest = re.sub(pattern, " ", rest, flags=re.IGNORECASE)
    return found, rest


def safe_date(year, month, day, text, weekday):
    try:
        value = date(year, month, day)
    except ValueError:
        value = None
    return {"date": value, "text": text, "weekday": weekday}


def month_number(text):
    for index in range(12):
        if MONTHS[index].startswith(text.lower()[:3]):
            return index + 1
    return 0


def closest_year(month, day, today):
    """With no year written, use the one that puts the date closest to today."""
    best_year = today.year
    best_gap = None
    for year in [today.year - 1, today.year, today.year + 1]:
        try:
            gap = abs((date(year, month, day) - today).days)
        except ValueError:
            continue
        if best_gap is None or gap < best_gap:
            best_gap = gap
            best_year = year
    return best_year


# ---------- Checking emails ----------

def check_email(subject, body, group, settings, known_people):
    """Return a list of problems. An empty list means the email passed."""
    problems = []
    today = settings["today"]
    whole_text = subject + "\n" + body
    lower = whole_text.lower()

    if subject == "" or body == "":
        return ["The subject or body is empty."]

    # 1. Every item is there, on a line with the right due date.
    item_ids = []
    for item in group["items"]:
        item_ids.append(item["id"])
        check_item_line(item, body, settings, problems)
    for item_id in sorted(set(re.findall(r"\bOI-\d+\b", whole_text))):
        if item_id not in item_ids:
            problems.append(item_id + " doesn't belong in this email.")

    # 2. No dates or deadlines that aren't in the file.
    allowed_dates = [today]
    for item in group["items"]:
        for value in [item["due"], item["requested"], item["last_reminder"]]:
            if value is not None:
                allowed_dates.append(value)
        if item["notes"]:
            for note_date in find_dates(item["notes"], today)[0]:
                allowed_dates.append(note_date["date"])
    text_without_dates = check_dates(whole_text, allowed_dates, today, problems)
    for match in re.finditer(DEADLINE_PATTERN, text_without_dates, re.IGNORECASE):
        problems.append("'" + match.group(0) + "' reads like a deadline that isn't in the file.")

    # 3. Numbers match the file.
    reminder_counts = []
    for item in group["items"]:
        reminder_counts.append(item["reminders"])
    for match in re.finditer(r"\b(\d+|one|two|three|four|five|six) (?:previous |earlier |prior |past )?reminders\b", lower):
        number = to_number(match.group(1))
        if number not in reminder_counts:
            problems.append("It says '" + match.group(0) + "', but the file doesn't.")
    for match in re.finditer(r"\$\s?\d[\d,.]*|\b\d+(?:\.\d+)?\s?%", whole_text):
        problems.append("The amount '" + match.group(0) + "' isn't in the file.")

    # 4. It doesn't make up something they told us. Only our notes can say that.
    has_notes = False
    for item in group["items"]:
        if item["notes"]:
            has_notes = True
    if not has_notes:
        for match in re.finditer(TOLD_US_PATTERN, lower.replace("’", "'")):
            problems.append("'" + match.group(0) + "' refers to something they told us, but the file has no note of it.")

    # 5. Right people.
    allowed_people = [group["person"], group["sender"]]
    for name in group["senders"]:
        allowed_people.append(name)
    if group["cc_name"]:
        allowed_people.append(group["cc_name"])
    for name in known_people:
        if name not in allowed_people and name.lower() in lower:
            problems.append(name + " has nothing to do with this email.")
    if group["person"].split()[0].lower() not in body[:80].lower():
        problems.append("It doesn't greet " + group["person"] + ".")
    if group["sender"].lower() not in body[-120:].lower():
        problems.append("It isn't signed by " + group["sender"] + ".")
    for address in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", whole_text):
        if address.rstrip(".") not in [group["email"], group["cc_email"]]:
            problems.append("The address " + address + " doesn't belong in this email.")

    # 6. The tone fits the stage.
    for match in re.finditer(THREAT_PATTERN, lower):
        problems.append("'" + match.group(0) + "' reads like a threat.")
    if group["stage"] == rules.FRIENDLY:
        for match in re.finditer(PRESSURE_PATTERN, lower):
            problems.append("'" + match.group(0) + "' is too strong for a friendly reminder.")
    elif not re.search(ASK_DATE_PATTERN, lower):
        problems.append("It doesn't ask what date they will deliver.")

    if group["stage"] == rules.ESCALATE:
        for item in group["items"]:
            if rules.get_stage(item, settings) == rules.ESCALATE and item["blocking"]:
                if item["blocking"].lower() not in lower:
                    problems.append("It doesn't say that " + item["id"] + " is holding up: " + item["blocking"] + ".")
    if group["cc_name"]:
        if group["cc_name"].split()[0].lower() not in lower:
            problems.append("It doesn't say that " + group["cc_name"] + " is copied.")
    elif re.search(COPY_PATTERN, lower):
        problems.append("It says someone is copied, but nobody is.")

    # 7. Finished and short enough.
    if re.search(r"\[[^\]]+\]|\{[^}]+\}|<[^>]+>", whole_text):
        problems.append("It still has a placeholder in it.")
    if len(body.split()) > 260:
        problems.append("It's too long.")

    return remove_repeats(problems)


def check_dates(text, allowed_dates, today, problems):
    """Every written date must be in the file. Returns the text with the dates taken out."""
    dates, text_without_dates = find_dates(text, today)
    for found in dates:
        if found["date"] is None:
            problems.append("The date '" + found["text"] + "' is unclear. Write it like December 7, 2026.")
        elif found["date"] not in allowed_dates:
            problems.append("The date '" + found["text"] + "' isn't in the file for these items.")
        elif found["weekday"] and WEEKDAYS[found["date"].weekday()] != found["weekday"].lower():
            problems.append("'" + found["text"] + "' has the wrong day of the week.")
    return text_without_dates


def check_item_line(item, body, settings, problems):
    """Look at the line that lists this item, so two items can't swap dates."""
    line = None
    for candidate in body.split("\n"):
        if item["id"] in candidate:
            line = candidate
            break
    if line is None:
        problems.append(item["id"] + " (" + item["item"] + ") is missing.")
        return

    has_due_date = False
    for found in find_dates(line, settings["today"])[0]:
        if found["date"] == item["due"]:
            has_due_date = True
    if not has_due_date:
        problems.append("The line for " + item["id"] + " doesn't give its due date, " + rules.nice_date(item["due"]) + ".")

    late = rules.days_overdue(item, settings)
    for match in re.finditer(r"\b(\d+) days? (?:overdue|late|past)", line.lower()):
        if int(match.group(1)) != late:
            problems.append("It says " + item["id"] + " is " + match.group(1) + " days overdue, but it's " + str(late) + ".")
    if item["blocking"] is None and re.search(r"\b(?:holding up|blocking|holds up|delaying)\b", line.lower()):
        problems.append("It says " + item["id"] + " is holding something up, but the file doesn't.")


def to_number(text):
    if text in NUMBER_WORDS:
        return NUMBER_WORDS[text]
    return int(text)


def remove_repeats(values):
    result = []
    for value in values:
        if value not in result:
            result.append(value)
    return result


# ---------- Checking a weekly summary ----------

def check_summary(text, summary, settings, known_people):
    """Return a list of problems with a project summary. An empty list means it passed."""
    if text == "":
        return ["The summary is empty."]
    problems = []
    lower = text.lower()

    listed = summary["late"] + summary["coming_up"] + summary["received"] + summary["check_date"]
    item_ids = []
    people = []
    allowed_dates = [settings["today"]]
    days_late = []
    for item in listed:
        item_ids.append(item["id"])
        people.append(item["person"])
        for value in [item["due"], item["received"]]:
            if value is not None:
                allowed_dates.append(value)
        if item["id"] in text and item["item"].lower() not in lower:
            problems.append(item["id"] + " should be called by its name in the file: " + item["item"] + ".")
    for item in summary["late"]:
        days_late.append(rules.days_overdue(item, settings))

    # 1. The most important things are there.
    for item in summary["chase_first"]:
        if item["id"] not in text:
            problems.append(item["id"] + " (" + item["item"] + ") should be named, because it's one of the first to chase.")
    for name in summary["held_up"]:
        if name.lower() not in lower:
            problems.append("It doesn't say that " + name + " is being held up.")

    if summary["biggest"] is None and "biggest" in lower:
        problems.append("Don't call anything the biggest hold-up, because nothing has more late items than the rest.")

    # 2. Nothing from outside this project, and no dates or deadlines that aren't in the file.
    for item_id in sorted(set(re.findall(r"\bOI-\d+\b", text))):
        if item_id not in item_ids:
            problems.append(item_id + " doesn't belong in this summary.")
    for name in known_people:
        if name not in people and name.lower() in lower:
            problems.append(name + " has nothing to do with this summary.")
    text_without_dates = check_dates(text, allowed_dates, settings["today"], problems)
    for match in re.finditer(r"\b(?:" + WEEKDAY_PATTERN + r"|tomorrow|tonight|within \w+ (?:hours?|days?))\b", text_without_dates, re.IGNORECASE):
        problems.append("'" + match.group(0) + "' reads like a deadline that isn't in the file.")

    # 3. Numbers match the file. "4 late items" can be the total, or how many hold up one thing.
    total = len(summary["late"])
    allowed_counts = [total]
    for name in summary["held_up"]:
        allowed_counts.append(len(summary["held_up"][name]))
    says_total = False
    for match in re.finditer(r"\b(\d+) (?:open |outstanding )?items? (?:is |are |that are |currently )*(?:late|overdue)\b|\b(\d+) (?:late|overdue) items?\b", lower):
        number = int(match.group(1) or match.group(2))
        if number == total:
            says_total = True
        if number not in allowed_counts:
            problems.append("It says '" + match.group(0) + "', but " + str(total) + " are late.")
    if total > 0 and not says_total:
        problems.append("It doesn't say how many items are late. Write it like '" + str(total) + " late items'.")
    for match in re.finditer(r"\b(\d+) days? (?:late|overdue|past)\b", lower):
        if int(match.group(1)) not in days_late:
            problems.append("It says '" + match.group(0) + "', but no item here is that late.")

    # 4. Finished and short enough.
    if re.search(r"\[[^\]]+\]|\{[^}]+\}|<[^>]+>", text):
        problems.append("It still has a placeholder in it.")
    if len(text.split()) > 220:
        problems.append("It's too long.")
    return remove_repeats(problems)


# ---------- Checking what the AI read in a reply ----------

ACTIONS = ["received", "new_date", "question", "not_theirs", "unclear"]


def check_update(update, reply, their_items, settings):
    problems = []
    item_ids = []
    for item in their_items:
        item_ids.append(item["id"])

    if update.get("item_id") not in item_ids:
        problems.append("This isn't one of their open items.")
    if update.get("action") not in ACTIONS:
        problems.append("The AI suggested something this tool can't do.")

    quote = str(update.get("quote") or "")
    if quote.strip() == "" or simplify(quote) not in simplify(reply):
        problems.append("The quote isn't in the reply.")

    if update.get("action") == "new_date":
        promised = rules.to_date(update.get("date"))
        if promised is None:
            problems.append("There's no date we can read.")
        elif promised < settings["today"]:
            problems.append("The promised date is in the past.")
        else:
            expected = date_in_words(quote, settings["today"])
            if expected is None:
                problems.append("We couldn't confirm the date from their words. Check it yourself.")
            elif expected != promised:
                problems.append("Their words point to " + rules.nice_date(expected) + ", not " + rules.nice_date(promised) + ".")
    return problems


def date_in_words(text, today):
    """Work out the date in a quote without AI. Returns None if it isn't certain."""
    dates, rest = find_dates(text, today)
    if len(dates) == 1:
        return dates[0]["date"]
    if len(dates) > 1:
        return None

    lower = rest.lower()
    if re.search(r"\bnext " + WEEKDAY_PATTERN, lower):
        return None  # people disagree about what "next Friday" means
    names = re.findall(r"\b" + WEEKDAY_PATTERN + r"\b", lower)
    if len(names) == 1:
        days_ahead = (WEEKDAYS.index(names[0]) - today.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        return today + timedelta(days=days_ahead)
    if len(names) == 0 and re.search(r"\btomorrow\b", lower):
        return today + timedelta(days=1)
    return None


def simplify(text):
    """Ignore differences in spacing, capitals and curly quotes."""
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return " ".join(text.lower().split())
