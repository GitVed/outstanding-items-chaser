"""Measures how well the AI and the checker do. Run from the main folder:

    python -m evals.run_evals
"""

import json
import sys
from datetime import datetime
from pathlib import Path

import ai
import checker
import rules
from evals import checker_cases

FOLDER = Path(__file__).parent
SAMPLE_FILE = FOLDER.parent / "data" / "sample_data.xlsx"
RESULTS_FILE = FOLDER / "results.json"


def load_sample():
    return rules.load_workbook(SAMPLE_FILE.read_bytes())


def get_known_people(items, contacts):
    names = []
    for item in items:
        for name in [item["person"], item["requested_by"]]:
            if name and name not in names:
                names.append(name)
    for contact in contacts.values():
        if contact["escalation_name"] and contact["escalation_name"] not in names:
            names.append(contact["escalation_name"])
    return names


def run_checker_test():
    """No AI needed: 3 good emails must pass and every planted mistake must be caught."""
    items, contacts, settings = load_sample()
    groups = rules.build_groups(items, contacts, settings)
    known_people = get_known_people(items, contacts)
    rows = []
    for case in checker_cases.CASES:
        problems = checker.check_email("Outstanding items", checker_cases.build_email(case), groups[case[1]], settings, known_people)
        should_pass = case[3] is None
        found = "Passed"
        if len(problems) > 0:
            found = problems[0]
        rows.append({"Test": case[0], "Should be": "Passed" if should_pass else "Caught", "Checker said": found,
                     "Correct": (len(problems) == 0) == should_pass})
    return rows


def run_reply_test(on_progress=None):
    """Read 15 replies with the AI and compare with answers written beforehand."""
    items, contacts, settings = load_sample()
    cases = json.loads((FOLDER / "reply_cases.json").read_text(encoding="utf-8"))
    rows = []
    for index in range(len(cases)):
        case = cases[index]
        if on_progress:
            on_progress(index, len(cases), case["name"])
        their_items = []
        for item in items:
            if item["person"] == case["person"] and rules.is_open(item):
                their_items.append(item)

        updates = ai.read_reply(case["reply"], their_items, settings)
        found = []
        flagged = 0
        for update in updates:
            found_date = None
            if update.get("action") == "new_date":
                found_date = update.get("date")
            found.append([update.get("item_id"), update.get("action"), found_date])
            if len(update["problems"]) > 0:
                flagged += 1

        rows.append({"Test": case["name"], "Reply": case["reply"], "Expected": describe(case["expected"]),
                     "AI said": describe(found), "Correct": sort_updates(found) == sort_updates(case["expected"]),
                     "Checker flagged": flagged})
    return rows


def sort_updates(updates):
    return sorted(updates, key=lambda update: str(update))


def describe(updates):
    if len(updates) == 0:
        return "No update"
    text = ""
    for update in updates:
        if text != "":
            text += "; "
        text += str(update[0]) + " " + str(update[1])
        if update[2]:
            text += " " + str(update[2])
    return text


def run_email_test(on_progress=None):
    """Write every email that's due and count how many pass the checker the first time."""
    items, contacts, settings = load_sample()
    groups = rules.build_groups(items, contacts, settings)
    known_people = get_known_people(items, contacts)
    rows = []
    people = list(groups)
    for index in range(len(people)):
        person = people[index]
        if on_progress:
            on_progress(index, len(people), person)
        draft = ai.write_email(groups[person], settings, known_people)
        first_problem = ""
        if len(draft["caught"]) > 0:
            first_problem = draft["caught"][0]["problems"][0]
        rows.append({"Person": person, "Stage": groups[person]["stage"], "Passed first time": len(draft["caught"]) == 0,
                     "Passed in the end": len(draft["problems"]) == 0, "What the checker caught": first_problem})
    return rows


def run_summary_test(on_progress=None):
    """Write a weekly summary for every project and count how many pass the checker the first time."""
    items, contacts, settings = load_sample()
    known_people = get_known_people(items, contacts)
    projects = rules.project_names(items)
    rows = []
    for index in range(len(projects)):
        if on_progress:
            on_progress(index, len(projects), projects[index])
        summary = rules.project_summary(items, settings, projects[index])
        draft = ai.write_summary(summary, settings, known_people)
        first_problem = ""
        if len(draft["caught"]) > 0:
            first_problem = draft["caught"][0]["problems"][0]
        rows.append({"Project": projects[index], "Late items": len(summary["late"]), "Passed first time": len(draft["caught"]) == 0,
                     "Passed in the end": len(draft["problems"]) == 0, "What the checker caught": first_problem})
    return rows


def count_true(rows, column):
    total = 0
    for row in rows:
        if row[column]:
            total += 1
    return total


def load_results():
    if RESULTS_FILE.exists():
        return json.loads(RESULTS_FILE.read_text(encoding="utf-8"))
    return {}


def save_result(name, rows):
    results = load_results()
    results[name] = {"model": ai.model_name(), "when": datetime.now().strftime("%Y-%m-%d %H:%M"), "rows": rows}
    RESULTS_FILE.write_text(json.dumps(results, indent=2), encoding="utf-8")


def show_progress(index, total, name):
    print("  " + str(index + 1) + "/" + str(total) + " " + name)


if __name__ == "__main__":
    checker_rows = run_checker_test()
    print("Checker: " + str(count_true(checker_rows, "Correct")) + "/" + str(len(checker_rows)) + " correct")
    for row in checker_rows:
        if not row["Correct"]:
            print("  WRONG: " + row["Test"])

    if not ai.is_ready():
        print("No AI model is set up, so the AI tests were skipped. See .env.example.")
        sys.exit(0)

    print("Reading replies...")
    reply_rows = run_reply_test(show_progress)
    save_result("replies", reply_rows)
    print("Replies: " + str(count_true(reply_rows, "Correct")) + "/" + str(len(reply_rows)) + " correct")
    for row in reply_rows:
        if not row["Correct"]:
            print("  WRONG: " + row["Test"] + " | expected " + row["Expected"] + " | AI said " + row["AI said"])

    print("Writing emails...")
    email_rows = run_email_test(show_progress)
    save_result("emails", email_rows)
    print("Emails: " + str(count_true(email_rows, "Passed first time")) + "/" + str(len(email_rows)) + " passed the first time, "
          + str(count_true(email_rows, "Passed in the end")) + "/" + str(len(email_rows)) + " in the end")

    print("Writing weekly summaries...")
    summary_rows = run_summary_test(show_progress)
    save_result("summaries", summary_rows)
    print("Summaries: " + str(count_true(summary_rows, "Passed first time")) + "/" + str(len(summary_rows)) + " passed the first time, "
          + str(count_true(summary_rows, "Passed in the end")) + "/" + str(len(summary_rows)) + " in the end")
