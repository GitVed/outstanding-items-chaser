"""The reminder rules. No AI in this file: dates and stages must be exact."""

from datetime import date, datetime, timedelta
from io import BytesIO

import openpyxl

FRIENDLY = "Friendly"
FIRM = "Firm"
ESCALATE = "Escalate"
WAIT = "Wait"
NOT_DUE = "Not due yet"
NO_DATE = "No due date"
CHECK = "Needs checking"
CLOSED = "Closed"

# A bigger number is a stronger stage. Only these three stages get an email.
STAGE_RANK = {FRIENDLY: 1, FIRM: 2, ESCALATE: 3}

REGISTER_COLUMNS = {
    "Item ID": "id",
    "Project": "project",
    "Item": "item",
    "Type": "type",
    "Owed by": "person",
    "Organisation": "organisation",
    "Party type": "party_type",
    "Email": "email",
    "Requested by": "requested_by",
    "Date requested": "requested",
    "Date due": "due",
    "Status": "status",
    "Date received": "received",
    "Reminders sent": "reminders",
    "Last reminder": "last_reminder",
    "Priority": "priority",
    "Blocking": "blocking",
    "Notes": "notes",
}
DATE_FIELDS = ["requested", "due", "received", "last_reminder"]

CONTACT_COLUMNS = {
    "Name": "name",
    "Organisation": "organisation",
    "Party type": "party_type",
    "Email": "email",
    "Escalation contact": "escalation_name",
    "Escalation email": "escalation_email",
}


# ---------- Loading ----------

def read_table(sheet, columns):
    """Turn a sheet into a list of dictionaries, using our own field names."""
    headers = {}
    for cell in sheet[1]:
        if cell.value is not None:
            headers[str(cell.value).strip()] = cell.column

    for name in columns:
        if name not in headers:
            raise ValueError("The " + sheet.title + " tab has no column called '" + name + "'.")

    rows = []
    for row_number in range(2, sheet.max_row + 1):
        record = {"row": row_number}
        has_data = False
        for name in columns:
            value = sheet.cell(row_number, headers[name]).value
            if isinstance(value, str):
                value = value.strip()
                if value == "":
                    value = None
            if value is not None:
                has_data = True
            record[columns[name]] = value
        if has_data:
            rows.append(record)
    return rows


def to_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None
    return None


def load_workbook(file_bytes):
    """Read the Excel file. Returns items, contacts (by name) and settings."""
    book = openpyxl.load_workbook(BytesIO(file_bytes))
    for name in ["Register", "Contacts", "Settings"]:
        if name not in book.sheetnames:
            raise ValueError("This file has no tab called '" + name + "'.")

    items = read_table(book["Register"], REGISTER_COLUMNS)
    for item in items:
        item["load_problems"] = []
        item["date_confirmed"] = False
        for field in DATE_FIELDS:
            original = item[field]
            item[field] = to_date(original)
            if original is not None and item[field] is None:
                item["load_problems"].append("'" + str(original) + "' is not a date we can read")
        if item["reminders"] is None:
            item["reminders"] = 0
        elif not isinstance(item["reminders"], (int, float)):
            item["load_problems"].append("the number of reminders sent is not a number")
            item["reminders"] = 0
        item["reminders"] = int(item["reminders"])

    contacts = {}
    for contact in read_table(book["Contacts"], CONTACT_COLUMNS):
        contacts[contact["name"]] = contact

    raw_settings = {}
    for row in book["Settings"].iter_rows(min_row=2, values_only=True):
        raw_settings[row[0]] = row[1]
    today = to_date(raw_settings.get("Today"))
    if today is None:
        raise ValueError("The Settings tab has no date for 'Today'.")
    settings = {
        "today": today,
        "days_between": int(raw_settings.get("Days between reminders") or 7),
        "escalate_after": int(raw_settings.get("Reminders before escalation") or 2),
        "heads_up_days": int(raw_settings.get("Heads-up window (days)") or 3),
    }
    return items, contacts, settings


# ---------- Stages ----------

def is_open(item):
    return item["status"] is not None and str(item["status"]).lower() == "open"


def get_stage(item, settings):
    """Work out the stage of one item from the rules in the Settings tab."""
    if not is_open(item):
        return CLOSED
    if item["due"] is None:
        return NO_DATE
    if item["due"] >= settings["today"]:
        return NOT_DUE
    if item["reminders"] == 0:
        return FRIENDLY
    if item["last_reminder"] is None:
        return CHECK

    days_since = (settings["today"] - item["last_reminder"]).days
    if days_since < settings["days_between"]:
        return WAIT
    if item["reminders"] >= settings["escalate_after"]:
        return ESCALATE
    return FIRM


def days_overdue(item, settings):
    return (settings["today"] - item["due"]).days


def is_overdue(item, settings):
    return is_open(item) and item["due"] is not None and item["due"] < settings["today"]


def has_impossible_date(item):
    """True if the item was due before anyone asked for it."""
    if item["due"] is None or item["requested"] is None:
        return False
    return item["due"] < item["requested"] and not item["date_confirmed"]


def overdue_items(items, settings):
    result = []
    for item in items:
        if is_overdue(item, settings):
            result.append(item)
    return result


def upcoming_items(items, settings):
    result = []
    for item in items:
        if is_open(item) and item["due"] is not None:
            days_left = (item["due"] - settings["today"]).days
            if 0 <= days_left <= settings["heads_up_days"]:
                result.append(item)
    result.sort(key=lambda item: item["due"])
    return result


def count_stages(items, settings):
    counts = {FRIENDLY: 0, FIRM: 0, ESCALATE: 0, WAIT: 0, CHECK: 0}
    for item in overdue_items(items, settings):
        counts[get_stage(item, settings)] += 1
    return counts


# ---------- One email per person ----------

def build_groups(items, contacts, settings):
    """Group the items that need a reminder now, one group (one email) per person."""
    groups = {}
    for item in items:
        stage = get_stage(item, settings)
        if stage not in STAGE_RANK:
            continue
        if has_impossible_date(item):
            continue  # flagged for a person instead of emailed

        person = item["person"]
        contact = contacts.get(person, {})
        if person not in groups:
            groups[person] = {
                "person": person,
                "organisation": item["organisation"],
                "internal": item["party_type"] == "Internal",
                "email": item["email"] or contact.get("email"),
                "items": [],
                "stage": stage,
                "sender": item["requested_by"],
                "senders": [],
            }
        group = groups[person]
        group["items"].append(item)

        # The email uses the highest stage, and comes from whoever asked for that item.
        if STAGE_RANK[stage] > STAGE_RANK[group["stage"]]:
            group["stage"] = stage
            group["sender"] = item["requested_by"]
        if item["requested_by"] not in group["senders"]:
            group["senders"].append(item["requested_by"])

    for person in groups:
        group = groups[person]
        contact = contacts.get(person, {})
        group["cc_name"] = None
        group["cc_email"] = None
        if group["stage"] == ESCALATE and contact.get("escalation_email"):
            group["cc_name"] = contact.get("escalation_name")
            group["cc_email"] = contact.get("escalation_email")
        group["items"].sort(key=lambda item: item["due"])
    return groups


# ---------- Weekly summary for one project ----------

def chase_order(item):
    """Items that hold something up come first, then the ones that were due earliest."""
    return (item["blocking"] is None, item["due"])


def project_names(items):
    names = []
    for item in items:
        if item["project"] not in names:
            names.append(item["project"])
    names.sort()
    return names


def project_summary(items, settings, project):
    """Sort one project's items into what a weekly summary needs."""
    today = settings["today"]
    summary = {"project": project, "late": [], "held_up": {}, "coming_up": [], "received": [], "check_date": []}
    for item in items:
        if item["project"] != project:
            continue
        if is_open(item) and (item["due"] is None or has_impossible_date(item)):
            summary["check_date"].append(item)
        elif is_overdue(item, settings):
            summary["late"].append(item)
        elif is_open(item) and (item["due"] - today).days <= 7:
            summary["coming_up"].append(item)
        elif item["received"] is not None and 0 <= (today - item["received"]).days <= 7:
            summary["received"].append(item)

    summary["late"].sort(key=chase_order)
    summary["coming_up"].sort(key=lambda item: item["due"])
    for item in summary["late"]:
        if item["blocking"]:
            summary["held_up"].setdefault(item["blocking"], []).append(item)

    # Only call something the biggest hold-up if it has more late items than anything else.
    summary["biggest"] = None
    most = 1
    for name in summary["held_up"]:
        count = len(summary["held_up"][name])
        if count > most:
            most = count
            summary["biggest"] = name
        elif count == most:
            summary["biggest"] = None  # a tie

    # Someone we reminded in the last few days gets time to answer, so they aren't in "chase first".
    summary["chase_first"] = []
    for item in summary["late"]:
        if get_stage(item, settings) in STAGE_RANK and len(summary["chase_first"]) < 3:
            summary["chase_first"].append(item)
    return summary


def next_step(item, contacts, settings):
    """Say in a few words what to do next about one late item. Used by the blocker map."""
    stage = get_stage(item, settings)
    contact = contacts.get(item["person"], {})
    if stage == WAIT:
        remind_on = item["last_reminder"] + timedelta(days=settings["days_between"])
        return "Wait, next reminder " + nice_date(remind_on)
    if stage == CHECK:
        return "Check the last reminder date"
    if not (item["email"] or contact.get("email")):
        return "No email on file, so add one or phone"
    if stage == ESCALATE:
        if contact.get("escalation_email"):
            return "Escalate and copy " + contact["escalation_name"]
        return "Escalate, but there's nobody to copy"
    if stage == FIRM:
        return "Ask for a delivery date"
    return "Send a friendly reminder"


# ---------- Things a person has to sort out ----------

def find_flags(items, contacts, settings):
    """List missing or wrong details. The tool never fills these in by itself."""
    flags = []
    seen_ids = set()
    people_without_email = {}

    for item in items:
        if item["id"] in seen_ids:
            flags.append(make_flag("other", item, "This item ID appears more than once.", "Fix the ID in the Excel file."))
        seen_ids.add(item["id"])

        if not is_open(item):
            continue
        for problem in item["load_problems"]:
            flags.append(make_flag("other", item, "In this row, " + problem + ".", "Fix it in the Excel file."))
        if item["due"] is None:
            flags.append(make_flag("no_due", item, "No due date, so we can't tell if it's late. No email.", "Add the date."))
        if has_impossible_date(item):
            text = "Due " + nice_date(item["due"]) + ", but only requested " + nice_date(item["requested"]) + ". Left out of emails until someone checks it."
            flags.append(make_flag("bad_date", item, text, "Correct the due date, or confirm it."))
        if get_stage(item, settings) == CHECK:
            flags.append(make_flag("other", item, "Reminders were sent, but there's no date for the last one.", "Fix it in the Excel file."))

        contact = contacts.get(item["person"], {})
        if not item["email"] and not contact.get("email"):
            people_without_email.setdefault(item["person"], []).append(item)
        elif item["email"] and contact.get("email") and item["email"] != contact["email"]:
            flags.append(make_flag("other", item, "The Register and Contacts tabs have different email addresses.", "Check which one is right."))

    for person in people_without_email:
        their_items = people_without_email[person]
        text = "No email address for " + person + "."
        for item in their_items:
            if item["notes"]:
                text += " Note on file: " + item["notes"] + "."
        flags.append(make_flag("no_email", their_items[0], text, "Phone them, or add an address."))

    groups = build_groups(items, contacts, settings)
    for person in groups:
        group = groups[person]
        first = group["items"][0]
        if group["stage"] == ESCALATE and group["cc_email"] is None:
            flags.append(make_flag("no_escalation", first, person + " is due for escalation, but there's nobody to copy.", "Add a contact, or send it without a copy."))
        if group["cc_name"] is not None and group["cc_name"] == group["sender"]:
            flags.append(make_flag("other", first, "The escalation contact for " + person + " is also the sender.", "Decide who else should be copied."))
        if len(group["senders"]) > 1:
            names = ""
            for name in group["senders"]:
                if names != "":
                    names += " and "
                names += name
            flags.append(make_flag("two_senders", first, names + " each asked " + person + " for items, but one person gets one email.", "Pick the sender on the Emails tab."))
    return flags


def make_flag(kind, item, problem, action):
    return {"kind": kind, "item_id": item["id"], "person": item["person"], "problem": problem, "action": action}


def nice_date(value):
    return value.strftime("%B ") + str(value.day) + ", " + str(value.year)


# ---------- Saving ----------

def export_workbook(file_bytes, items, contacts, log):
    """Write the changes into a copy of the original file, so its layout is kept."""
    book = openpyxl.load_workbook(BytesIO(file_bytes))

    write_fields(book["Register"], REGISTER_COLUMNS, items,
                 ["email", "due", "status", "received", "reminders", "last_reminder", "notes"])
    write_fields(book["Contacts"], CONTACT_COLUMNS, contacts.values(),
                 ["email", "escalation_name", "escalation_email"])

    if "Activity log" in book.sheetnames:
        sheet = book["Activity log"]
    else:
        sheet = book.create_sheet("Activity log")
        sheet.append(["Date", "Item or person", "What happened"])
        sheet.column_dimensions["A"].width = 14
        sheet.column_dimensions["B"].width = 22
        sheet.column_dimensions["C"].width = 90
    for entry in log:
        sheet.append([entry["date"], entry["about"], entry["what"]])

    output = BytesIO()
    book.save(output)
    return output.getvalue()


def write_fields(sheet, columns, records, fields):
    column_numbers = {}
    for cell in sheet[1]:
        name = str(cell.value).strip()
        if name in columns:
            column_numbers[columns[name]] = cell.column
    for record in records:
        for field in fields:
            cell = sheet.cell(record["row"], column_numbers[field])
            old_value = cell.value
            new_value = record[field]
            if field in DATE_FIELDS:
                if new_value is None and old_value is not None:
                    continue  # never erase a value we could not read
                if to_date(old_value) == new_value:
                    continue
                cell.value = new_value
                cell.number_format = "yyyy-mm-dd"
            elif old_value != new_value:
                cell.value = new_value
