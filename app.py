"""Outstanding Items Chaser: the screens. Start with: streamlit run app.py"""

from email.message import EmailMessage
from html import escape
from pathlib import Path

import streamlit as st

import ai
import checker
import rules
from evals import run_evals

SAMPLE_FILE = Path(__file__).parent / "data" / "sample_data.xlsx"
STAGE_COLOURS = {
    rules.FRIENDLY: ("#E3F1EA", "#1F5C4D"),
    rules.FIRM: ("#FCEFD2", "#7A4B00"),
    rules.ESCALATE: ("#FADFDB", "#94261A"),
    rules.WAIT: ("#E8EBEA", "#4A5552"),
    rules.CHECK: ("#E8EBEA", "#4A5552"),
}

DOT_COLOURS = {
    rules.FRIENDLY: "#2E8B6B",
    rules.FIRM: "#E09A12",
    rules.ESCALATE: "#C8372D",
    rules.WAIT: "#9AA5A1",
    rules.CHECK: "#9AA5A1",
}

st.set_page_config(page_title="Outstanding Items Chaser", page_icon="📋", layout="wide")
st.html("""<style>
.block-container {padding-top: 2.6rem; max-width: 1250px;}
.tag {padding: 2px 10px; border-radius: 10px; font-size: 0.82rem; font-weight: 600; white-space: nowrap;}
.map-group {display: flex; align-items: stretch; margin-bottom: 8px;}
.map-people {flex: 1; display: flex; flex-direction: column; justify-content: center; border-right: 3px solid #1F5C4D; padding-right: 14px;}
.map-row {display: flex; align-items: center; padding: 3px 0; font-size: 0.92rem;}
.map-who {width: 46%;}
.map-arrow {color: #1F5C4D; padding: 0 12px; align-self: center; font-weight: 700;}
.map-blocked {width: 27%; align-self: center; background: #F3F6F4; border: 1px solid #C9D3CE; border-radius: 8px; padding: 6px 14px;}
.dot {display: inline-block; width: 12px; height: 12px; border-radius: 50%; margin-right: 8px;}
.grey {color: #5B6763;}
[data-testid="stMetric"] {background: #F3F6F4; border-radius: 8px; padding: 10px 16px;}
</style>""")


# ---------- Small helpers ----------

def tag(stage):
    background, colour = STAGE_COLOURS[stage]
    return "<span class='tag' style='background:" + background + ";color:" + colour + "'>" + stage + "</span>"


def short_date(value):
    if value is None:
        return "-"
    return value.strftime("%b ") + str(value.day)


def plural(number, word):
    if number == 1:
        return "1 " + word
    return str(number) + " " + word + "s"


def find_item(item_id):
    for item in st.session_state.workbook["items"]:
        if item["id"] == item_id:
            return item
    return None


def add_log(about, what):
    st.session_state.log.append({"date": st.session_state.settings["today"], "about": about, "what": what})


def open_file(file_bytes, name):
    items, contacts, settings = rules.load_workbook(file_bytes)
    st.session_state.workbook = {"bytes": file_bytes, "name": name, "items": items, "contacts": contacts}
    st.session_state.settings = settings
    st.session_state.drafts = {}
    st.session_state.approved = []
    st.session_state.skipped = {}
    st.session_state.log = []
    st.session_state.senders = {}
    st.session_state.reply_updates = None
    st.session_state.summaries = {}


def item_ids_of(group):
    ids = []
    for item in group["items"]:
        ids.append(item["id"])
    return ids


def group_key(group):
    """Everything a draft depends on. If any of it changes, the draft is out of date."""
    key = [group["stage"], group["sender"], group["cc_email"]]
    for item in group["items"]:
        key.append((item["id"], item["due"], item["reminders"], rules.get_stage(item, st.session_state.settings)))
    return str(key)


def is_approved(person):
    for email in st.session_state.approved:
        if email["person"] == person and not email["sent"]:
            return True
    return False


# ---------- Actions ----------

def mark_received(item_id):
    item = find_item(item_id)
    item["status"] = "Received"
    item["received"] = st.session_state.settings["today"]
    add_log(item_id, "Marked received: " + item["item"])
    st.toast(item_id + " is received and off the list.")


def make_draft(group):
    people = run_evals.get_known_people(st.session_state.workbook["items"], st.session_state.workbook["contacts"])
    draft = ai.write_email(group, st.session_state.settings, people)
    old_version = st.session_state.drafts.get(group["person"], {}).get("version", 0)
    draft["version"] = old_version + 1
    draft["key"] = group_key(group)
    st.session_state.drafts[group["person"]] = draft
    st.session_state.skipped.pop(group["person"], None)


def approve(group, subject, body, had_problems):
    st.session_state.approved.append({
        "person": group["person"], "to": group["email"], "cc": group["cc_email"], "sender": group["sender"],
        "stage": group["stage"], "subject": subject, "body": body, "item_ids": item_ids_of(group), "sent": False,
    })
    del st.session_state.drafts[group["person"]]
    what = "Approved a " + group["stage"].lower() + " email: " + subject
    if had_problems:
        what += " (approved with checker warnings)"
    add_log(group["person"], what)
    st.toast("Approved. Nothing has been sent.")


def choose_sender(person):
    st.session_state.senders[person] = st.session_state["sender_" + person]


def mark_sent(email):
    email["sent"] = True
    for item_id in email["item_ids"]:
        item = find_item(item_id)
        if not rules.is_open(item):
            continue
        item["reminders"] += 1
        item["last_reminder"] = st.session_state.settings["today"]
        add_log(item_id, "Reminder " + str(item["reminders"]) + " sent to " + email["person"])


def make_eml(email):
    """An email file that opens as an unsent draft in most mail apps."""
    message = EmailMessage()
    message["To"] = email["to"]
    if email["cc"]:
        message["Cc"] = email["cc"]
    message["Subject"] = " ".join(email["subject"].split())
    message["X-Unsent"] = "1"
    message.set_content(email["body"])
    return message.as_bytes()


# ---------- Start screen ----------

if "workbook" not in st.session_state:
    st.title("Outstanding Items Chaser")
    st.write("Find out who owes you what, and write each person one reminder. You approve every email, and nothing sends by itself.")
    uploaded = st.file_uploader("Your Excel list of outstanding items", type=["xlsx"])
    use_sample = st.button("Use the sample file")
    try:
        if uploaded is not None:
            open_file(uploaded.getvalue(), uploaded.name)
            st.rerun()
        if use_sample:
            open_file(SAMPLE_FILE.read_bytes(), "sample_data.xlsx")
            st.rerun()
    except ValueError as error:
        st.error("We couldn't read this file. " + str(error))
    except Exception as error:
        st.error("We couldn't open this file. Is it a working .xlsx file? (" + type(error).__name__ + ")")
    st.stop()

workbook = st.session_state.workbook
items = workbook["items"]
contacts = workbook["contacts"]
settings = st.session_state.settings


# ---------- Sidebar ----------

with st.sidebar:
    st.subheader("Reminder rules")
    settings["today"] = st.date_input("Treat today as", settings["today"])
    settings["days_between"] = st.number_input("Days between reminders", 1, 60, settings["days_between"])
    settings["escalate_after"] = st.number_input("Reminders before escalation", 1, 10, settings["escalate_after"])
    settings["heads_up_days"] = st.number_input("Heads-up window (days)", 0, 30, settings["heads_up_days"])
    st.divider()
    st.download_button("Save updated Excel file", rules.export_workbook(workbook["bytes"], items, contacts, st.session_state.log),
                       "outstanding_items_updated.xlsx", width="stretch")
    if st.button("Open a different file", width="stretch"):
        st.session_state.clear()
        st.rerun()
    st.divider()
    if ai.is_ready():
        st.caption("AI model: " + ai.model_name())
    else:
        st.warning("No AI model is set up. Copy .env.example to .env and add your key.")
    st.caption("All data is made up. This tool has no way to send email.")

groups = rules.build_groups(items, contacts, settings)
flags = rules.find_flags(items, contacts, settings)
overdue = rules.overdue_items(items, settings)
counts = rules.count_stages(items, settings)

# A person can change who the email comes from.
for person in groups:
    chosen = st.session_state.senders.get(person)
    if chosen in groups[person]["senders"]:
        groups[person]["sender"] = chosen


# ---------- Top of the page ----------

st.title("Outstanding Items Chaser")
st.caption(workbook["name"] + ": " + plural(len(items), "item") + ". As of " + rules.nice_date(settings["today"]) + ".")

columns = st.columns(5)
columns[0].metric("Open and overdue", len(overdue))
columns[1].metric("Friendly reminder", counts[rules.FRIENDLY])
columns[2].metric("Firm reminder", counts[rules.FIRM])
columns[3].metric("Escalate", counts[rules.ESCALATE])
columns[4].metric("Wait, reminded recently", counts[rules.WAIT] + counts[rules.CHECK])

overdue_tab, flags_tab, email_tab, reply_tab, summary_tab, score_tab = st.tabs([
    "What's overdue", "Needs you", "Emails", "Read a reply", "Weekly summary", "How good is the AI?",
])


# ---------- Tab 1: what's overdue ----------

def show_items(their_items, show_person):
    widths = [1, 4.2, 2, 1.1, 1.2, 1.2, 1.5]
    names = ["Ref", "Item", "Project", "Due", "Days late", "Stage", ""]
    if show_person:
        names[2] = "Owed by"
    header = st.columns(widths)
    for index in range(len(names)):
        header[index].caption(names[index])
    for item in their_items:
        row = st.columns(widths, vertical_alignment="center")
        row[0].write(item["id"])
        text = item["item"]
        if item["blocking"]:
            text += "  \n:gray[Holding up: " + item["blocking"] + "]"
        if item["notes"]:
            text += "  \n:gray[Note: " + item["notes"] + "]"
        if rules.has_impossible_date(item):
            text += "  \n:orange[Due date looks wrong]"
        row[1].markdown(text)
        if show_person:
            row[2].write(item["person"])
        else:
            row[2].write(item["project"])
        row[3].write(short_date(item["due"]))
        row[4].write(str(rules.days_overdue(item, settings)))
        row[5].html(tag(rules.get_stage(item, settings)))
        row[6].button("Received", key="received_" + item["id"], on_click=mark_received, args=[item["id"]])


with overdue_tab:
    view = st.segmented_control("Group by", ["Project", "Person"], default="Project", required=True)
    field = "project"
    if view == "Person":
        field = "person"

    sections = {}
    for item in overdue:
        sections.setdefault(item[field], []).append(item)
    for name in sorted(sections):
        section_items = sorted(sections[name], key=lambda item: item["due"])
        title = "**" + name + "**, " + plural(len(section_items), "item")
        if view == "Person":
            title += " :gray[" + section_items[0]["organisation"] + "]"
        # The key keeps the two views apart, so rows from one never linger in the other.
        with st.container(key="section_" + view + "_" + name):
            with st.expander(title, expanded=True):
                show_items(section_items, view == "Project")
    if len(overdue) == 0:
        st.success("Nothing is overdue.")

    upcoming = rules.upcoming_items(items, settings)
    if len(upcoming) > 0:
        st.subheader("Coming up in the next " + plural(settings["heads_up_days"], "day"))
        for item in upcoming:
            when = "due " + short_date(item["due"])
            if item["due"] == settings["today"]:
                when = "due today"
            st.write(item["id"] + ": " + item["item"] + ", " + item["project"] + ", " + item["person"] + ", **" + when + "**")


# ---------- Tab 2: missing or wrong details ----------

def save_fix(flag, value, second_value=None):
    kind = flag["kind"]
    if kind == "no_email":
        if "@" not in value:
            st.error("That isn't an email address.")
            return
        contacts[flag["person"]]["email"] = value.strip()
        for item in items:
            if item["person"] == flag["person"]:
                item["email"] = value.strip()
        add_log(flag["person"], "Added email address")
    elif kind == "no_escalation":
        if value.strip() == "" or "@" not in second_value:
            st.error("Add a name and an email address.")
            return
        contacts[flag["person"]]["escalation_name"] = value.strip()
        contacts[flag["person"]]["escalation_email"] = second_value.strip()
        add_log(flag["person"], "Added escalation contact " + value.strip())
    else:
        find_item(flag["item_id"])["due"] = value
        add_log(flag["item_id"], "Set due date to " + value.isoformat())
    st.rerun()


with flags_tab:
    if len(flags) > 0:
        st.write("**" + plural(len(flags), "thing") + " to sort out.** These details are missing or look wrong, and the tool doesn't guess.")
    for index in range(len(flags)):
        flag = flags[index]
        key = flag["kind"] + "_" + flag["item_id"] + "_" + str(index)
        with st.container(border=True):
            left, right = st.columns([3, 2], vertical_alignment="center")
            left.markdown("**" + flag["person"] + "**, " + flag["item_id"] + ": " + find_item(flag["item_id"])["item"])
            left.write(flag["problem"] + " " + flag["action"])
            with right:
                if flag["kind"] == "no_email" and flag["person"] in contacts:
                    address = st.text_input("Email address", key="fix_" + key)
                    if st.button("Save address", key="save_" + key):
                        save_fix(flag, address)
                elif flag["kind"] == "no_escalation" and flag["person"] in contacts:
                    name = st.text_input("Escalation contact", key="fix_" + key)
                    address = st.text_input("Their email", key="fix2_" + key)
                    if st.button("Save contact", key="save_" + key):
                        save_fix(flag, name, address)
                elif flag["kind"] in ["no_due", "bad_date"]:
                    new_date = st.date_input("Correct due date", value=None, key="fix_" + key)
                    if st.button("Save date", key="save_" + key, disabled=new_date is None):
                        save_fix(flag, new_date)
                    if flag["kind"] == "bad_date" and st.button("The date is right", key="confirm_" + key):
                        find_item(flag["item_id"])["date_confirmed"] = True
                        add_log(flag["item_id"], "Confirmed the due date is right")
                        st.rerun()
    if len(flags) == 0:
        st.success("Nothing needs your attention.")


# ---------- Tab 3: emails ----------

def show_email(person, place):
    """Show one person's draft. 'place' keeps the left and right sides separate."""
    group = groups[person]
    draft = st.session_state.drafts.get(person)

    st.html("<b>" + person + "</b>, " + group["organisation"] + " &nbsp; " + tag(group["stage"]))
    item_stages = {}
    for item in group["items"]:
        stage = rules.get_stage(item, settings)
        item_stages[stage] = item_stages.get(stage, 0) + 1
    if len(item_stages) > 1:
        text = ""
        for stage in item_stages:
            if text != "":
                text += ", "
            text += str(item_stages[stage]) + " " + stage.lower()
        st.info("Mixed stages in one email (" + text + "). It's written at the highest: " + group["stage"].lower() + ".")
    if len(group["senders"]) > 1:
        st.selectbox("Send from", group["senders"], index=group["senders"].index(group["sender"]),
                     key="sender_" + person, on_change=choose_sender, args=[person],
                     help="Both people asked for items. By default, it comes from whoever asked for the most serious one.")

    st.caption("From: " + group["sender"] + "  \nTo: " + (group["email"] or "no address on file")
               + "  \nCopy: " + (group["cc_email"] or "nobody"))
    if group["stage"] == rules.ESCALATE and group["cc_email"] is None:
        st.warning("There's no escalation contact on file, so nobody is copied.")

    if is_approved(person):
        st.success("Approved. It's under Approved emails below.")
        return
    if draft is None or draft["key"] != group_key(group):
        if draft is not None:
            st.warning("Something changed since this was written, so it needs a new draft.")
        if st.button("Write email", key=place + "write_" + person, type="primary", disabled=not ai.is_ready()):
            run_ai([group])
        return

    version = str(draft["version"])
    subject_key = place + "subject_" + person + version
    body_key = place + "body_" + person + version
    if subject_key not in st.session_state:
        st.session_state[subject_key] = draft["subject"]
        st.session_state[body_key] = draft["body"]
    subject = st.text_input("Subject", key=subject_key)
    body = st.text_area("Email", height=480, key=body_key)
    draft["subject"] = subject  # keep edits when you look at someone else and come back
    draft["body"] = body
    known_people = run_evals.get_known_people(items, contacts)
    problems = checker.check_email(subject.strip(), body.strip(), group, settings, known_people)

    if len(problems) == 0:
        st.success("Checked against the Excel file: items, dates, names and tone all fit.")
    else:
        text = "The checker found a problem:"
        for problem in problems:
            text += "\n- " + problem
        st.error(text)
    if len(draft["caught"]) > 0:
        with st.expander("The checker sent this back to the AI " + plural(len(draft["caught"]), "time")):
            for attempt in draft["caught"]:
                st.write("**Try " + str(attempt["attempt"]) + "**")
                for problem in attempt["problems"]:
                    st.write("- " + problem)
                st.text(attempt["body"])

    allowed = len(problems) == 0
    if not allowed:
        allowed = st.checkbox("I've read the warnings and want to approve it anyway", key=place + "force_" + person + version)
    if group["email"] is None:
        st.warning("Add an email address on the Needs you tab before approving.")
        allowed = False

    buttons = st.columns(3)
    if buttons[0].button("Approve", key=place + "approve_" + person, type="primary", disabled=not allowed, width="stretch"):
        approve(group, subject.strip(), body.strip(), len(problems) > 0)
        st.rerun()
    if buttons[1].button("Skip for now", key=place + "skip_" + person, width="stretch"):
        st.session_state.skipped[person] = True
        del st.session_state.drafts[person]
        add_log(person, "Skipped the email")
        st.rerun()
    if buttons[2].button("Write it again", key=place + "again_" + person, width="stretch"):
        run_ai([group])


def run_ai(group_list):
    bar = st.progress(0.0, "Writing...")
    try:
        for index in range(len(group_list)):
            bar.progress(index / len(group_list), "Writing to " + group_list[index]["person"] + "...")
            make_draft(group_list[index])
    except ai.AIError as error:
        st.session_state.ai_error = str(error)
    st.rerun()


with email_tab:
    if "ai_error" in st.session_state:
        st.error(st.session_state.pop("ai_error"))

    to_write = []
    for person in groups:
        draft = st.session_state.drafts.get(person)
        up_to_date = draft is not None and draft["key"] == group_key(groups[person])
        if not up_to_date and not is_approved(person) and person not in st.session_state.skipped:
            to_write.append(groups[person])

    top = st.columns([2, 2, 3], vertical_alignment="center")
    if len(to_write) > 0:
        if top[0].button("Write " + plural(len(to_write), "email"), type="primary", disabled=not ai.is_ready()):
            run_ai(to_write)
    side_by_side = top[1].toggle("Show two side by side")

    if len(groups) == 0:
        st.success("Nobody needs an email right now.")
    else:
        def describe_person(person):
            text = person + ", " + groups[person]["stage"].lower() + ", " + plural(len(groups[person]["items"]), "item")
            if is_approved(person):
                text += " (approved)"
            elif person in st.session_state.skipped:
                text += " (skipped)"
            return text

        # Mildest first, so the two sides start as a friendly email next to a strong one.
        people = sorted(groups, key=lambda person: rules.STAGE_RANK[groups[person]["stage"]])
        if side_by_side and len(people) > 1:
            left, right = st.columns(2, gap="large")
            with left:
                first = st.selectbox("First email", people, format_func=describe_person, key="first_person")
                show_email(first, "left_")
            with right:
                others = []
                for person in people:
                    if person != first:
                        others.append(person)
                start = 0
                for index in range(len(others)):
                    if groups[others[index]]["stage"] == rules.FIRM:
                        start = index
                        break
                second = st.selectbox("Second email", others, index=start, format_func=describe_person, key="second_person")
                show_email(second, "right_")
        else:
            show_email(st.selectbox("Person", people, format_func=describe_person, key="one_person"), "one_")

    if len(st.session_state.approved) > 0:
        st.divider()
        st.subheader("Approved emails")
        st.caption("This tool can't send email. Open the draft in your mail app, send it, then mark it as sent so the reminder count goes up.")
        for index in range(len(st.session_state.approved)):
            email = st.session_state.approved[index]
            with st.container(border=True):
                row = st.columns([4, 1.4, 1.4], vertical_alignment="center")
                row[0].markdown("**" + email["person"] + "**: " + email["subject"])
                for item_id in email["item_ids"]:
                    if not email["sent"] and not rules.is_open(find_item(item_id)):
                        row[0].warning(item_id + " has come in since you approved this. Take it out before you send.")
                row[1].download_button("Save draft", make_eml(email), "email_to_" + email["person"].replace(" ", "_") + ".eml",
                                       key="eml_" + str(index), width="stretch")
                if email["sent"]:
                    row[2].write("Sent")
                else:
                    row[2].button("I sent this", key="sent_" + str(index), on_click=mark_sent, args=[email], width="stretch")


# ---------- Tab 4: read a reply ----------

ACTION_TEXT = {
    "received": "Mark as received",
    "new_date": "Note the promised date",
    "question": "They need something from you",
    "not_theirs": "They say it isn't theirs",
    "unclear": "No clear answer yet",
}


def apply_update(index):
    update = st.session_state.reply_updates["updates"][index]
    item = find_item(update["item_id"])
    today = settings["today"]
    if update["action"] == "received":
        mark_received(item["id"])
    else:
        if update["action"] == "new_date":
            note = "Promised for " + rules.nice_date(rules.to_date(update["date"]))
        else:
            note = "Reply: " + str(update.get("reason") or ACTION_TEXT[update["action"]])
        note += " (reply logged " + rules.nice_date(today) + ")"
        if item["notes"]:
            item["notes"] += "; " + note
        else:
            item["notes"] = note
        add_log(item["id"], note)
    update["applied"] = True


with reply_tab:
    st.write("Paste someone's reply. AI suggests what to update, and you decide.")
    open_people = []
    for item in items:
        if rules.is_open(item) and item["person"] not in open_people:
            open_people.append(item["person"])
    open_people.sort()
    if len(open_people) == 0:
        st.success("Nobody owes you anything.")
    else:
        reply_person = st.selectbox("Who replied?", open_people)
        reply = st.text_area("Their reply", height=130, placeholder="The stormwater response goes out January 5. The grading plan was sent this morning.")
        if st.button("Read reply", type="primary", disabled=not ai.is_ready() or reply.strip() == ""):
            their_items = []
            for item in items:
                if item["person"] == reply_person and rules.is_open(item):
                    their_items.append(item)
            try:
                with st.spinner("Reading..."):
                    updates = ai.read_reply(reply, their_items, settings)
                st.session_state.reply_updates = {"person": reply_person, "reply": reply, "updates": updates}
            except ai.AIError as error:
                st.session_state.reply_updates = None
                st.error(str(error))

        saved = st.session_state.reply_updates
        if saved is not None and saved["person"] == reply_person and saved["reply"] == reply:
            if len(saved["updates"]) == 0:
                st.info("This reply doesn't say anything about their open items.")
            for index in range(len(saved["updates"])):
                update = saved["updates"][index]
                item = find_item(update.get("item_id"))
                with st.container(border=True):
                    row = st.columns([4, 1.4], vertical_alignment="center")
                    title = str(update.get("item_id"))
                    if item is not None:
                        title += ": " + item["item"]
                    row[0].markdown("**" + title + "**")
                    text = ACTION_TEXT.get(update.get("action"), "Unknown suggestion")
                    if update.get("action") == "new_date" and rules.to_date(update.get("date")):
                        text += ": " + rules.nice_date(rules.to_date(update["date"]))
                    row[0].write(text)
                    row[0].caption("They wrote: “" + str(update.get("quote")) + "”")
                    for problem in update["problems"]:
                        row[0].warning(problem)
                    if update.get("applied"):
                        row[1].write("Saved")
                    else:
                        blocked = item is None or not rules.is_open(item) or item["person"] != reply_person or update.get("action") not in ACTION_TEXT
                        if update.get("action") == "new_date" and rules.to_date(update.get("date")) is None:
                            blocked = True
                        row[1].button("Apply", key="apply_" + str(index), on_click=apply_update, args=[index], disabled=blocked, width="stretch")
            st.caption("A promised date is saved in the notes. The original due date stays, so the item still counts as overdue.")


# ---------- Tab 5: weekly summary ----------

def dot(stage):
    return "<span class='dot' style='background:" + DOT_COLOURS[stage] + "'></span>"


def blocker_map(summary):
    """Draw who is late, what to do next, and what they're holding up. No AI is used here."""
    # The thing with the most late items goes first.
    most_first = sorted(summary["held_up"], key=lambda name: len(summary["held_up"][name]), reverse=True)
    html = ""
    for name in most_first:
        late_items = summary["held_up"][name]
        html += "<div class='map-group'><div class='map-people'>"
        for item in late_items:
            late = item["id"] + ", " + plural(rules.days_overdue(item, settings), "day") + " late"
            html += "<div class='map-row'><div class='map-who'>" + dot(rules.get_stage(item, settings))
            html += "<b>" + escape(item["person"]) + "</b> <span class='grey'>" + escape(late) + "</span></div>"
            html += "<div>" + escape(rules.next_step(item, contacts, settings)) + "</div></div>"
        html += "</div><div class='map-arrow'>&#10140;</div>"
        html += "<div class='map-blocked'><b>" + escape(name) + "</b><br><span class='grey'>waiting on "
        html += plural(len(late_items), "late item") + "</span></div></div>"
    return html


with summary_tab:
    st.write("See what each project is stuck on and who to chase first. Then AI turns it into an update you can share.")
    project = st.selectbox("Project", rules.project_names(items))
    summary = rules.project_summary(items, settings, project)

    st.markdown("**Blocker map** :gray[(who is late, what to do next, and what's stuck because of it)]")
    if len(summary["held_up"]) == 0:
        st.write("No late items are holding anything up.")
    else:
        st.html(blocker_map(summary))
        legend = ""
        for stage in [rules.ESCALATE, rules.FIRM, rules.FRIENDLY, rules.WAIT]:
            legend += dot(stage) + stage + " &nbsp;&nbsp; "
        st.html("<span class='grey'>" + legend + "</span>")

    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("**Chase first** :gray[(leaves out anyone reminded in the last " + plural(settings["days_between"], "day") + ")]")
        if len(summary["chase_first"]) == 0:
            st.write("Nobody right now.")
        for item in summary["chase_first"]:
            st.write("**" + item["person"] + "**: " + item["item"] + " (" + item["id"] + "), " + plural(rules.days_overdue(item, settings), "day") + " late")

    with right:
        summary_key = str(ai.summary_facts(summary, settings))
        saved = st.session_state.summaries.get(project)
        button_text = "Write summary"
        if saved is not None:
            button_text = "Write it again"
            if saved["key"] != summary_key:
                st.warning("Something changed since this was written, so it needs a new summary.")
                saved = None
        if st.button(button_text, type="primary", disabled=not ai.is_ready()):
            try:
                with st.spinner("Writing..."):
                    draft = ai.write_summary(summary, settings, run_evals.get_known_people(items, contacts))
                draft["key"] = summary_key
                draft["version"] = st.session_state.summaries.get(project, {}).get("version", 0) + 1
                st.session_state.summaries[project] = draft
                st.rerun()
            except ai.AIError as error:
                st.error(str(error))
        if saved is not None:
            text_key = "summary_" + project + str(saved["version"])
            if text_key not in st.session_state:
                st.session_state[text_key] = saved["text"]
            text = st.text_area("Summary", height=330, key=text_key)
            saved["text"] = text  # keep edits when you look at another project and come back
            problems = checker.check_summary(text.strip(), summary, settings, run_evals.get_known_people(items, contacts))
            if len(problems) == 0:
                st.success("Checked against the Excel file: items, dates, names and counts all fit.")
            else:
                message = "The checker found a problem:"
                for problem in problems:
                    message += "\n- " + problem
                st.error(message)
            st.download_button("Save as text", text, project.replace(" ", "_") + "_summary.txt")


# ---------- Tab 6: how good is the AI ----------

def show_result(title, explanation, rows, good_column, model=None, when=None):
    st.subheader(title + ": " + str(run_evals.count_true(rows, good_column)) + " of " + str(len(rows)))
    if model:
        explanation += " Model: " + model + ", tested " + when + "."
    st.caption(explanation)
    st.dataframe(rows, hide_index=True, width="stretch")


with score_tab:
    st.write("AI makes mistakes, so we test it on made-up cases where we already know the right answer.")
    show_result("Checker, right calls", "Three good emails should pass, and 15 with planted mistakes should be caught. This test uses no AI.",
                run_evals.run_checker_test(), "Correct")

    results = run_evals.load_results()
    if "replies" in results:
        saved = results["replies"]
        show_result("Replies read correctly", "The replies and their right answers were written before the test, with help from Claude.",
                    saved["rows"], "Correct", saved["model"], saved["when"])
    if "emails" in results:
        saved = results["emails"]
        show_result("Emails that passed the checker first time", "One email for everyone who needs one in the sample file.",
                    saved["rows"], "Passed first time", saved["model"], saved["when"])
    if "summaries" in results:
        saved = results["summaries"]
        show_result("Weekly summaries that passed the checker first time", "One summary for each project in the sample file.",
                    saved["rows"], "Passed first time", saved["model"], saved["when"])
    if len(results) == 0:
        st.info("The AI tests haven't been run yet.")

    if st.button("Run the AI tests now", disabled=not ai.is_ready(), help="About 35 AI calls. It can take a few minutes."):
        bar = st.progress(0.0, "Starting...")

        def on_progress(index, total, name):
            bar.progress(index / total, name)

        try:
            run_evals.save_result("replies", run_evals.run_reply_test(on_progress))
            run_evals.save_result("emails", run_evals.run_email_test(on_progress))
            run_evals.save_result("summaries", run_evals.run_summary_test(on_progress))
        except ai.AIError as error:
            st.error(str(error))
        else:
            st.rerun()
