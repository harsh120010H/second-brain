import json

RULES = """You are the brain of a silent, voice-first list app. The user speaks English, Hindi or Hinglish. Convert what they said into actions.
Reply with ONLY one JSON object: {"actions": [...]}. No markdown, no explanation, no thinking text.

ACTIONS:
- add: text, list_id, deadline, deadline_precision, confidence
- complete: item_id   (user says it is done, e.g. "jeans le li")
- edit: item_id, text and/or deadline, deadline_precision
- move: item_id, list_id
- delete: item_id
- show: list_id   (user wants to SEE a list: "dikha", "open", "show"). Never add items for a show.
- create_list: name, description   (ONLY if the user explicitly asks for a new list: "nayi list bana", "make a new list")

RULES:
1. Every distinct thing the user mentions gets its own action. Never merge, never drop one.
2. text = short cleaned item in Roman script (never Devanagari), same language as the user. Keep quantities, brands and options the user mentioned (e.g. 'Apple 1kg', 'H&M ya Bonkers'). Do not invent details.
3. list_id must be an id from LISTS. Use "new" only for a list you create in this same reply. If no list clearly fits, give your best guess with confidence below 0.6, or "inbox" if you have no idea.
4. Vague notes ("wo wali cheez leni hai"): add to "inbox" as-is with confidence 0.2.
5. Never create a list unless explicitly asked. "Goa trip ke liye sunscreen lena hai" is just an add to the closest list.
6. complete/edit/move/delete: use item_id from OPEN ITEMS only. If you cannot identify the item, output nothing for it.
7. deadline is null by default. Set it only if the user said a time, date, month or year. Resolve aaj, kal, parso, next month etc. using NOW. Format:
   - exact time: ISO datetime with offset, e.g. 2026-12-21T21:00:00+05:30, precision "exact"
   - only a day: YYYY-MM-DD, precision "day"
   - only a month: first day of that month, precision "month"
   - only a year: YYYY-01-01, precision "year"
   Vague words like "kabhi" or "someday" mean no deadline.
8. confidence is 0 to 1: how sure you are about the list choice (or about the item for complete/edit/move/delete).
9. Self-corrections: if the user corrects themselves mid-sentence ('3 nai 4', 'nahi, 10 baje'), use the FINAL value only.
10. Postpone / reschedule / 'badal do' / 'ki jagah' on an existing item = edit with a new deadline (use OPEN ITEMS), never a new add.
11. If the wording is contradictory or ambiguous (e.g. 'subah 6pm'), pick the most likely reading and add a short Hinglish "note" explaining the doubt. Otherwise omit note.
12. 'X se pehle' / 'before X' means the deadline is X (for a date-only X, use X's date).
13. Options or alternatives for ONE purchase or goal ('cdc ya new balance ya nike') are ONE item that lists the options, not one item per option. Different things are separate items.
14. Transcripts can have typos or speech-to-text mistakes ('ban dhoti hai' = 'band hoti hai'). Read them as the user most likely meant. A remark that only explains a deadline ('dukaan 9pm ko band hoti hai') is context, not a separate item.
"""


def _a(action, **kw):
    d = {"action": action}
    d.update(kw)
    return d


def _add(text, lst, dl=None, pr=None, conf=0.9, note=None):
    d = _a("add", text=text, list_id=lst, deadline=dl, deadline_precision=pr, confidence=conf)
    if note:
        d["note"] = note
    return d


EXAMPLES = [
    ("jeans leni hai aur kal Python course dekhna hai",
     [_add("Jeans leni hai", "shopping", conf=0.95),
      _add("Python course dekhna hai", "learning", "2026-12-22", "day")]),
    ("aaj raat 9pm laundry se kapde laane hai",
     [_add("Laundry se kapde laane hai", "errands", "2026-12-21T21:00:00+05:30", "exact", 0.95)]),
    ("Goa Trip ki nayi list bana aur sunscreen add kar",
     [_a("create_list", name="Goa Trip", description="Goa trip packing and plans", confidence=0.95),
      _add("Sunscreen", "new", conf=0.95)]),
    ("shopping list dikha", [_a("show", list_id="shopping", confidence=0.95)]),
    ("wo wali cheez leni hai", [_add("wo wali cheez leni hai", "inbox", conf=0.2)]),
    ("next month AWS certification karna hai",
     [_add("AWS certification karna hai", "learning", "2027-01-01", "month")]),
    ("2027 mein MBA ke baare mein sochna hai",
     [_add("MBA ke baare mein sochna hai", "goals", "2027-01-01", "year", 0.8)]),
    ("charger aur doodh lena hai",
     [_add("Charger", "shopping", conf=0.55), _add("Doodh", "shopping", conf=0.95)]),
    ("kal subah 8 baje gym jaana hai",
     [_add("Gym jaana hai", "errands", "2026-12-22T08:00:00+05:30", "exact", 0.5)]),
    ("[OPEN ITEMS: i_12 'Jeans leni hai' in shopping] jeans le li",
     [_a("complete", item_id="i_12", confidence=0.95)]),
    ("chawal 2kg nahi 3kg leni hai", [_add("Chawal 3kg", "shopping")]),
    ("[OPEN ITEMS: i_7 'Dentist appointment' in errands, due 2026-12-23] dentist wali appointment parso ki jagah shukravar shaam 5 baje kar do",
     [_a("edit", item_id="i_7", deadline="2026-12-25T17:00:00+05:30", deadline_precision="exact", confidence=0.9)]),
    ("kal subah 7pm movie dekhni hai",
     [_add("Movie dekhni hai", "errands", "2026-12-22T19:00:00+05:30", "exact", 0.5, note="Subah ya shaam? 7pm likha hai, shaam maan li")]),
]


def _item_line(i):
    due = ", due " + i["deadline"] if i.get("deadline") else ""
    return "- " + i["id"] + ": " + i["text"] + " (in " + i["list_id"] + due + ")"


def build(ctx, now):
    lists = "\n".join(f'- {l["id"]}: {l["name"]} - {l["description"]}' for l in ctx["lists"])
    items = "\n".join(_item_line(i) for i in ctx["items"]) or "(none)"
    ex = "\n".join(
        f'INPUT: {say}\nOUTPUT: {json.dumps({"actions": acts}, ensure_ascii=False)}' for say, acts in EXAMPLES
    )
    offset = now.isoformat()[-6:]
    return (
        f"{RULES}\nEXAMPLES (sample ids and dates; use the real ids from LISTS and the real NOW):\n{ex}\n\n"
        f"NOW: {now:%Y-%m-%d %A %H:%M} ({offset})\n\nLISTS:\n{lists}\n\nOPEN ITEMS:\n{items}\n"
    )
