"""Run with: python -m pytest"""

from datetime import date
from pathlib import Path

import ai
import checker
import rules
from evals import run_evals

FILE_BYTES = (Path(__file__).parent.parent / "data" / "sample_data.xlsx").read_bytes()
TODAY = date(2026, 12, 29)


def load():
    return rules.load_workbook(FILE_BYTES)


def find(items, item_id):
    for item in items:
        if item["id"] == item_id:
            return item


def flag_kinds(flags):
    result = []
    for flag in flags:
        result.append((flag["item_id"], flag["kind"]))
    return result


def test_counts():
    items, contacts, settings = load()
    assert len(items) == 42
    assert len(rules.overdue_items(items, settings)) == 24
    counts = rules.count_stages(items, settings)
    assert counts[rules.FRIENDLY] == 9
    assert counts[rules.FIRM] == 7
    assert counts[rules.ESCALATE] == 4
    assert counts[rules.WAIT] == 4


def test_due_today_is_not_overdue():
    items, contacts, settings = load()
    assert rules.get_stage(find(items, "OI-008"), settings) == rules.NOT_DUE


def test_exactly_seven_days_is_long_enough():
    items, contacts, settings = load()
    assert rules.get_stage(find(items, "OI-021"), settings) == rules.FIRM  # reminded Dec 22
    assert rules.get_stage(find(items, "OI-027"), settings) == rules.WAIT  # reminded Dec 23


def test_ten_days_between_reminders():
    items, contacts, settings = load()
    settings["days_between"] = 10
    assert rules.get_stage(find(items, "OI-021"), settings) == rules.WAIT
    assert rules.get_stage(find(items, "OI-001"), settings) == rules.ESCALATE  # 11 days


def test_mixed_stages_make_one_email():
    items, contacts, settings = load()
    group = rules.build_groups(items, contacts, settings)["Avery Stone"]
    assert len(group["items"]) == 4
    assert group["stage"] == rules.ESCALATE
    assert group["sender"] == "Dana Kessler"
    assert group["cc_name"] == "Renee Okafor"


def test_waiting_items_stay_out():
    items, contacts, settings = load()
    groups = rules.build_groups(items, contacts, settings)
    assert len(groups["Tomas Lindqvist"]["items"]) == 1
    assert "Priya Nair" not in groups


def test_flags():
    items, contacts, settings = load()
    kinds = flag_kinds(rules.find_flags(items, contacts, settings))
    assert sorted(kinds) == [("OI-001", "two_senders"), ("OI-011", "no_escalation"), ("OI-019", "no_email"),
                             ("OI-020", "no_due"), ("OI-029", "no_escalation"), ("OI-032", "bad_date")]


def test_impossible_date_stays_out_until_confirmed():
    items, contacts, settings = load()
    assert len(rules.build_groups(items, contacts, settings)["Bianca Rossi"]["items"]) == 1
    find(items, "OI-032")["date_confirmed"] = True
    assert len(rules.build_groups(items, contacts, settings)["Bianca Rossi"]["items"]) == 2


def test_export_loads_again():
    items, contacts, settings = load()
    item = find(items, "OI-007")
    item["status"] = "Received"
    item["received"] = TODAY
    contacts["Felix Arsenault"]["email"] = "felix@merrowby.example"
    saved = rules.export_workbook(FILE_BYTES, items, contacts, [{"date": TODAY, "about": "OI-007", "what": "Marked received"}])
    items, contacts, settings = rules.load_workbook(saved)
    assert find(items, "OI-007")["received"] == TODAY
    assert contacts["Felix Arsenault"]["email"] == "felix@merrowby.example"
    assert len(rules.overdue_items(items, settings)) == 23


def test_checker_catches_every_planted_mistake():
    for row in run_evals.run_checker_test():
        assert row["Correct"], row


def test_dates_in_words():
    assert checker.date_in_words("on Monday", TODAY) == date(2027, 1, 4)
    assert checker.date_in_words("Tuesday", TODAY) == date(2027, 1, 5)
    assert checker.date_in_words("January 6", TODAY) == date(2027, 1, 6)
    assert checker.date_in_words("11 January", TODAY) == date(2027, 1, 11)
    assert checker.date_in_words("tomorrow", TODAY) == date(2026, 12, 30)
    assert checker.date_in_words("next Friday", TODAY) is None
    assert checker.date_in_words("soon", TODAY) is None


def test_reply_checks():
    items, contacts, settings = load()
    theirs = [find(items, "OI-005")]
    reply = "You'll have it Monday."
    good = {"item_id": "OI-005", "action": "new_date", "date": "2027-01-04", "quote": "have it Monday"}
    assert checker.check_update(good, reply, theirs, settings) == []
    for change in [{"date": "2027-01-05"}, {"date": None}, {"date": "2026-12-01"}, {"quote": "sent it"}, {"item_id": "OI-001"}, {"action": "delete"}]:
        bad = dict(good)
        bad.update(change)
        assert len(checker.check_update(bad, reply, theirs, settings)) > 0


def test_ai_gets_to_fix_its_mistake(monkeypatch):
    """Uses a stand-in for the AI: the first email has a made-up deadline, the second is fine."""
    from evals import checker_cases
    items, contacts, settings = load()
    group = rules.build_groups(items, contacts, settings)["Daniel Cho"]
    good = checker_cases.GOOD_FRIENDLY
    answers = [{"subject": "Unit areas", "body": good.replace("when you get a chance", "by Friday")}, {"subject": "Unit areas", "body": good}]
    monkeypatch.setattr(ai, "ask_ai", lambda messages: answers.pop(0))
    draft = ai.write_email(group, settings, run_evals.get_known_people(items, contacts))
    assert draft["problems"] == []
    assert draft["attempts"] == 2
    assert "by friday" in draft["caught"][0]["body"].lower()


def test_ai_answer_formats():
    """The model sometimes adds a code fence, or sends only the list of updates."""
    assert ai.parse_json('Here you go: {"subject": "Hi"}') == {"subject": "Hi"}
    assert ai.parse_json('[{"item_id": "OI-005"}]') == {"updates": [{"item_id": "OI-005"}]}
    assert ai.parse_json('```json\n[{"item_id": "OI-005"}]\n```') == {"updates": [{"item_id": "OI-005"}]}


def test_checker_catches_made_up_conversations():
    """The real AI wrote claims like these about people whose items have no notes."""
    from evals import checker_cases
    items, contacts, settings = load()
    groups = rules.build_groups(items, contacts, settings)
    people = run_evals.get_known_people(items, contacts)
    for claim in ["As you mentioned you would have these ready shortly, what", "You told us it was almost done. What", "As discussed, what"]:
        body = checker_cases.GOOD_FIRM.replace("What", claim)
        assert len(checker.check_email("Late item", body, groups["Liam Gauthier"], settings, people)) == 1

    body = checker_cases.GOOD_FIRM.replace("What date will you deliver it?", "Could you let me know what date you will deliver it?")
    assert checker.check_email("Late item", body, groups["Liam Gauthier"], settings, people) == []

    # Avery's items do have a note about dates that were promised, so this wording is fine.
    body = checker_cases.GOOD_ESCALATION.replace("What date", "You promised this for December 18, 2026. What date")
    assert checker.check_email("Late items", body, groups["Avery Stone"], settings, people) == []


GOOD_SUMMARY = """Project Elm has 1 late item. It is holding up the lender package.

Chase Daniel Cho first for the unit area schedule in spreadsheet format (OI-009), due December 19, 2026, which is 10 days late.

Response to urban design comments (OI-008) is due December 29, 2026. The due date for the transformer location approval (OI-032) needs checking."""


def test_project_summary():
    items, contacts, settings = load()
    alder = rules.project_summary(items, settings, "Project Alder")
    assert len(alder["late"]) == 11
    assert len(alder["held_up"]["Site plan resubmission"]) == 4
    assert alder["biggest"] == "Site plan resubmission"
    assert alder["chase_first"][0]["id"] == "OI-005"  # 25 days late

    dogwood = rules.project_summary(items, settings, "Project Dogwood")
    assert len(dogwood["late"]) == 3
    assert dogwood["biggest"] is None  # two things are held up by one item each
    assert len(dogwood["chase_first"]) == 1  # the other two were reminded in the last 7 days

    elm = rules.project_summary(items, settings, "Project Elm")
    assert len(elm["late"]) == 1
    assert elm["check_date"][0]["id"] == "OI-032"  # due before it was requested


def test_next_steps():
    """The blocker map says what to do next about each late item."""
    items, contacts, settings = load()
    expected = {
        "OI-001": "Escalate and copy Renee Okafor",
        "OI-002": "Ask for a delivery date",
        "OI-003": "Send a friendly reminder",
        "OI-011": "Escalate, but there's nobody to copy",
        "OI-019": "No email on file, so add one or phone",
        "OI-027": "Wait, next reminder December 30, 2026",
    }
    for item_id in expected:
        assert rules.next_step(find(items, item_id), contacts, settings) == expected[item_id]


def test_summary_checker():
    items, contacts, settings = load()
    elm = rules.project_summary(items, settings, "Project Elm")
    people = run_evals.get_known_people(items, contacts)
    assert checker.check_summary(GOOD_SUMMARY, elm, settings, people) == []
    changes = [("1 late item", "3 late items"), ("10 days late", "12 days late"), ("December 19", "December 18"), ("(OI-009)", ""), ("unit area schedule", "tree plan"),
               ("OI-008", "OI-001"), ("Daniel Cho", "Avery Stone"), ("the lender package", "the project"), ("needs checking", "needs checking by Friday")]
    for old, new in changes:
        assert len(checker.check_summary(GOOD_SUMMARY.replace(old, new), elm, settings, people)) > 0, new
