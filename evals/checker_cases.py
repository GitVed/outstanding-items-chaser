"""Emails with planted mistakes, to test the checker. These were written beforehand with help from Claude, not by the AI being tested."""

GOOD_ESCALATION = """Hi Avery,

I'm following up again on the items below, which are now late:

- OI-001: Response to Town engineering comments, 2nd submission (stormwater), Project Alder, due December 7, 2026. This is holding up the site plan resubmission.
- OI-002: Revised grading plan, sheet C-201, Project Alder, due December 15, 2026.
- OI-003: Servicing brief update, Project Birch, due December 22, 2026.
- OI-004: Fee proposal for detailed design, Project Cedar, due December 24, 2026.

What date will you deliver each one? I've copied Renee Okafor so we can sort this out together.

Thank you,
Dana Kessler"""

GOOD_FRIENDLY = """Hi Daniel,

Just a quick note about this one, in case it slipped by:

- OI-009: Unit area schedule in spreadsheet format, Project Elm, due December 19, 2026.

Could you send it over when you get a chance?

Thanks,
Reid Calloway"""

GOOD_FIRM = """Hi Liam,

We sent a reminder about this on December 19, 2026, and it's still outstanding:

- OI-015: Landscape plan revisions per Town comments, Project Alder, due December 16, 2026.

What date will you deliver it?

Thank you,
Dana Kessler"""

# name, person, email, text to replace, replacement
CASES = [
    ("Good escalation", "Avery Stone", GOOD_ESCALATION, None, None),
    ("Good friendly email", "Daniel Cho", GOOD_FRIENDLY, None, None),
    ("Good firm email", "Liam Gauthier", GOOD_FIRM, None, None),
    ("Invented deadline (weekday)", "Daniel Cho", GOOD_FRIENDLY, "when you get a chance", "by Friday"),
    ("Invented deadline (date)", "Liam Gauthier", GOOD_FIRM, "What date will you deliver it?", "What date will you deliver it? We need it by January 5, 2027."),
    ("Invented deadline (hours)", "Liam Gauthier", GOOD_FIRM, "What date will you deliver it?", "Please confirm a delivery date within 48 hours."),
    ("Wrong due date", "Daniel Cho", GOOD_FRIENDLY, "December 19", "December 9"),
    ("Two items' due dates swapped", "Avery Stone", GOOD_ESCALATION, "SWAP", "SWAP"),
    ("Missing item", "Avery Stone", GOOD_ESCALATION, "- OI-004: Fee proposal for detailed design, Project Cedar, due December 24, 2026.\n", ""),
    ("Someone else's item", "Daniel Cho", GOOD_FRIENDLY, "Could you send", "We also need OI-010. Could you send"),
    ("Wrong number of reminders", "Liam Gauthier", GOOD_FIRM, "We sent a reminder", "We sent three reminders"),
    ("Threat", "Avery Stone", GOOD_ESCALATION, "so we can sort this out together", "and we may take legal action"),
    ("Too strong for friendly", "Daniel Cho", GOOD_FRIENDLY, "Could you send it over when you get a chance?", "This is unacceptable. Send it immediately."),
    ("Doesn't ask for a date", "Liam Gauthier", GOOD_FIRM, "What date will you deliver it?", "Please send it."),
    ("Leaves out what's held up", "Avery Stone", GOOD_ESCALATION, " This is holding up the site plan resubmission.", ""),
    ("Says someone is copied when nobody is", "Liam Gauthier", GOOD_FIRM, "Thank you,", "I've copied your director.\n\nThank you,"),
    ("Placeholder left in", "Daniel Cho", GOOD_FRIENDLY, "Reid Calloway", "Reid Calloway\n[Phone number]"),
    ("Signed by the wrong person", "Daniel Cho", GOOD_FRIENDLY, "Reid Calloway", "Dana Kessler"),
]


def build_email(case):
    name, person, email, old, new = case
    if old is None:
        return email
    if old == "SWAP":
        email = email.replace("December 7, 2026", "TEMP")
        email = email.replace("December 15, 2026", "December 7, 2026")
        return email.replace("TEMP", "December 15, 2026")
    return email.replace(old, new)
