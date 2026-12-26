"""Real-model test. Run from project root:  python eval/run_eval.py"""
import calendar
import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import db, engine  # noqa: E402
from app.config import S  # noqa: E402

COUNTS = {"adds": "add", "edits": "edit", "completes": "complete", "moves": "move", "deletes": "delete"}


def want_date(tok):
    n = db.now().date()
    if tok == "today":
        return n
    if tok == "tomorrow":
        return n + timedelta(1)
    if tok == "month_end":
        return date(n.year, n.month, calendar.monthrange(n.year, n.month)[1])
    if tok == "next_sunday":
        return n + timedelta((6 - n.weekday()) % 7 or 7)
    return date.fromisoformat(tok)


def check(exp, res):
    r, fails = res["results"], []
    for key, act in COUNTS.items():
        got = sum(1 for x in r if x["action"] == act)
        if key in exp:
            want = exp[key]
            if (got not in want) if isinstance(want, list) else (got != want):
                fails.append(f"{key}={got} want {want}")
    if "create_list" in exp and any(x["action"] == "create_list" for x in r) != exp["create_list"]:
        fails.append(f"create_list should be {exp['create_list']}")
    if "show" in exp and (res["show_list_id"] is not None) != exp["show"]:
        fails.append(f"show should be {exp['show']}")
    pool = [x for x in r if x["action"] in COUNTS.values()]
    if exp.get("inbox") and not any(x["to_inbox"] for x in pool):
        fails.append("should land in Inbox")
    if exp.get("warn") and not res["warnings"]:
        fails.append("expected a warning/note (ambiguity) but got none")
    if any(x["action"] == "review" for x in r):
        fails.append("flagged for review (model dropped something?)")

    def match(kw):
        return [x for x in pool if kw.lower() in (x["text"] or "").lower()]

    for kw, want in exp.get("lists", {}).items():
        m = match(kw)
        if not m:
            fails.append(f"no item containing '{kw}'")
        for x in m:
            if (x["list_name"] or "").lower() not in want.lower().split("|"):
                fails.append(f"'{kw}' went to '{x['list_name']}' want {want}")
    for kw, sub in exp.get("text_has", {}).items():
        if not any(sub in (x["text"] or "") for x in match(kw)):
            fails.append(f"'{kw}' text should contain '{sub}'")
    for kw, spec in exp.get("deadlines", {}).items():
        m = match(kw)
        if not m:
            fails.append(f"no item containing '{kw}'")
            continue
        x = m[0]
        if spec is None:
            if x["deadline"]:
                fails.append(f"'{kw}' should have no deadline, got {x['deadline']}")
            continue
        if not x["deadline"]:
            fails.append(f"'{kw}' has no deadline")
            continue
        dt = datetime.fromisoformat(x["deadline"])
        if "p" in spec and x["deadline_precision"] != spec["p"]:
            fails.append(f"'{kw}' precision={x['deadline_precision']} want {spec['p']}")
        if "date" in spec and dt.date() not in {want_date(t) for t in spec["date"].split("|")}:
            fails.append(f"'{kw}' date={dt.date()} want {spec['date']}")
        if "hour" in spec and dt.hour != spec["hour"]:
            fails.append(f"'{kw}' hour={dt.hour} want {spec['hour']}")
        if "hour_max" in spec and dt.hour > spec["hour_max"]:
            fails.append(f"'{kw}' hour={dt.hour} want <= {spec['hour_max']}")
    return fails


def run_case(case, path):
    res = None
    for s in (case["say"] if isinstance(case["say"], list) else [case["say"]]):
        res = engine.process(s, path=path)
        if res["ai_unavailable"]:
            return res
    return res


def main():
    cases = json.load(open(os.path.join(os.path.dirname(__file__), "cases.json"), encoding="utf-8"))
    tmp, ok = tempfile.mkdtemp(), 0
    pause = float(os.getenv("EVAL_PAUSE", "8"))
    print(f"Provider1: {S.model or '-'} | Provider2: {S.model2 or '-'} | mock: {S.use_mock} | today: {db.now():%Y-%m-%d %A}\n")
    for n, case in enumerate(cases):
        steps = case["say"] if isinstance(case["say"], list) else [case["say"]]
        for attempt in range(4):
            res = run_case(case, os.path.join(tmp, f"{n}_{attempt}.db"))
            if not res["ai_unavailable"]:
                break
            if "429" in res["warnings"][0] and attempt < 3:
                print("   (rate limit 429: 30s wait, phir isi case ko dobara)")
                time.sleep(30)
                continue
            print(f"AI unavailable: {res['warnings'][0]}\n.env check kar (key, model naam) aur dobara chala.")
            sys.exit(1)
        fails = check(case["expect"], res)
        ok += not fails
        print(("PASS " if not fails else "FAIL ") + f"[{case['tag']}] " + " >> ".join(steps) + f"  ({res['model']})")
        for x in res["results"]:
            print(f"     {x['action']:<11}{(x['text'] or '')[:55]!r:<60}[{x['list_name']}] {x['deadline'] or ''}")
        for w in res["warnings"]:
            print("     warn:", w)
        for f in fails:
            print("     X", f)
        time.sleep(pause)
    print(f"\n{ok}/{len(cases)} passed")


if __name__ == "__main__":
    main()
