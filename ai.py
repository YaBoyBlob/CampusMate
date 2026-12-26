"""CampusMate AI assistant: talks to a local Ollama server (https://ollama.com).
Your data never leaves your computer. Install Ollama, then:  ollama pull qwen3:8b
"""
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from datetime import date, timedelta

import core
from core import hm

OLLAMA = "http://127.0.0.1:11434"
PREFERRED = "qwen3:8b"
KEEP_LOADED = "5m"    # then the model frees the graphics memory (games need it)
HISTORY_SENT = 8      # recent messages sent to the model each turn
HISTORY_KEPT = 60     # messages saved in data.json

HELP = """You can log things by typing: "studied calc 45 min", "went to the gym for 1 hour",
"spent 80 on lunch and 50 on dinner", "studied 2 hours yesterday".
For messy wording, start with /log and check the list before it saves:
"/log that class room is delta 207", "/log physics exam next friday, lunch was 90".

Commands:
/log ... - let the AI read it and log it (needs Ollama)
/reset  - forget this conversation
/model  - show the current model and the ones installed
/model NAME  - switch model (e.g. /model qwen3:8b)
/help   - show this list
/quit   - how to close CampusMate
Or just ask: "What should I study tonight?", "When is my next exam?", "What homework is due?\""""

SETUP_HELP = ("I can't reach Ollama. Install it from ollama.com, start it, then run "
              "`ollama pull {model}` in a terminal and try again.")
EXAMPLE = '"studied calculus 45 min" or "spent 80 on lunch"'
NOT_SAVED = f"(Nothing was saved from that message. To log something, type it like {EXAMPLE}.)"
CANNOT_SAVE = (f"I can't save that from chat. Type a log like {EXAMPLE}, "
               "or say an exam, homework or class with its day, such as \"Calculus exam on Friday\".")

# ---------------------------------------------------------------- what the model is told
RULES = [
    "You are CampusMate, the study assistant of one university student.",
    "Answer only the question asked, in 1 to 3 short sentences, then stop. If asked what is due or "
    "coming up, name every item in that list.",
    "If they are only chatting about how they feel, reply warmly in one short sentence without "
    "mentioning deadlines, numbers or other facts.",
    "No greeting, no praise, no pep talk, no closing offer, and no tips that were not asked for.",
    "Be specific: name the subject, exam or homework, with its date or days left.",
    "For advice on what to do, put the nearest deadline and the least studied subject first.",
    "You cannot save, log or change anything and you cannot send reminders. Never say you logged, saved, "
    "added or noted something. Do not mention saving or logging unless they ask you to save something.",
    "Use only the facts below about the student. If something is not there, say you don't know.",
    "Never work out new numbers, dates or times; use only the ones written below.",
    "Never say which class covers a topic unless the facts say so.",
    "For general questions (explaining a topic, study methods), answer briefly from your own knowledge.",
    "Plain text, no headings.",
]
PLAN_SYSTEM = ("You are CampusMate. Answer the student's question by rephrasing the plan below in 1 to 3 short, "
               "friendly sentences. Keep every item in the same order. Use only the names, days and numbers written "
               "in the plan. Add no other advice, times or dates. Plain text.")


def left(goal, show):
    """Say outright whether a goal is met; small models often misread the numbers."""
    rest = goal["goal"] - goal["minutes"]
    return "goal already reached" if rest <= 0 else f"{show(rest)} still to go"


def week_summary(week, cur):
    """One line about the past days, so the advice can follow trends."""
    past = week["days"][:-1]
    logged = [x for x in past if x["study"] or x["sport"] or x["spent"]]
    if not logged:
        return "Past 6 days: nothing logged."
    n = len(logged)
    return (f"Past 6 days ({n} with records): average study {hm(sum(x['study'] for x in logged) / n)}, "
            f"sport {sum(x['sport'] for x in logged) // n} min, spending {cur}{sum(x['spent'] for x in logged) / n:.0f} "
            f"per recorded day. Study goal streak: {week['streak']} day(s).")


def this_week(d):
    """Totals since Monday, so the model does not have to add them up."""
    today = date.fromisoformat(d["date"])
    monday = (today - timedelta(days=today.weekday())).isoformat()
    days = [x for x in d["week"]["days"] if x["date"] >= monday]
    return (f"This week since Monday: {hm(sum(x['study'] for x in days))} studied, "
            f"{sum(x['sport'] for x in days)} min of sport, {d['settings']['currency']}"
            f"{round(sum(x['spent'] for x in days), 2):g} spent.")


def month_line(month, cur):
    by_category = ", ".join(f"{c['name']} {cur}{c['value']:g}" for c in month["categories"])
    return (f"{month['name']} so far: {hm(month['study'])} studied, {month['sport']:g} min of sport, "
            f"{cur}{month['spent']:g} spent" + (f" ({by_category})." if by_category else "."))


def lesson(c):
    return f"{c['name']} {c['start']}-{c['end']}" + (f" in room {c['room']}" if c["room"] else "")


def coming_days(d):
    """The next 7 days with their dates and classes, so the model never has to work out a date."""
    lines = ["Classes on the next 7 days:"]
    today = date.fromisoformat(d["date"])
    for offset in range(1, 8):
        day = today + timedelta(days=offset)
        names = [lesson(c) for c in d["timetable"] if c["day"] == day.weekday()]
        label = "tomorrow, " if offset == 1 else ""
        lines.append(f"- {label}{core.WEEKDAYS[day.weekday()]} {day.isoformat()}: {', '.join(names) or 'no classes'}")
    return lines


def dated(item):
    subject = f" ({item['subject']})" if item["subject"] and item["subject"] != item["title"] else ""
    if item["type"] == "homework" and item["days"] < 0:  # no date: it is not a deadline to meet any more
        return f"{item['title']}{subject}: already late, its deadline passed {-item['days']} day(s) ago"
    return f"{item['title']}{subject}: {core.when(item['days'])}, {item['weekday']} {item['next_date']}"


def numbered(title, items, none):
    """A counted list, so the model does not stop after the first item."""
    if not items:
        return [none]
    return [f"{title} (all {len(items)}):"] + [f"{i}. {dated(e)}" for i, e in enumerate(items, 1)]


def next_class(d):
    """Said outright: a small model otherwise skips to tomorrow."""
    for state, words in (("now", "Happening now"), ("next", "Next class, today")):
        found = next((c for c in d["lessons"] if c["state"] == state), None)
        if found:
            return f"{words}: {lesson(found)}."
    today = date.fromisoformat(d["date"])
    for offset in range(1, 8):
        day = today + timedelta(days=offset)
        found = next((c for c in d["timetable"] if c["day"] == day.weekday()), None)
        if found:
            return f"Next class, {core.WEEKDAYS[day.weekday()]} {day.isoformat()}: {lesson(found)}."
    return "Next class: none."


def deadlines(d):
    """Events, exams and homework, each with how far away it is."""
    events = d["events_today"] + d["events_upcoming"]
    other = [e for e in events if e["type"] != "exam"]
    lines = numbered("Events and birthdays", other, "Events: none.") if other else []
    lines += numbered("Exams", [e for e in events if e["type"] == "exam"], "Exams: none entered.")
    return lines + numbered("Homework not done yet", d["homework"]["open"], "Homework: nothing open.")


def attendance_words(card):
    """Unmarked classes are unknown, not skipped - said plainly, or the model reports them as missed."""
    if not card["attended"] and not card["skipped"]:
        return f"{card['unmarked']} classes not marked, so unknown whether they went"
    return f"attended {card['attended']}, skipped {card['skipped']}, {card['unmarked']} not marked (unknown)"


def subject_lines(d):
    lines = []
    for card in d["subjects"]:
        bits = [f"{hm(card['week_minutes'])} studied this week"]
        if card["held"]:
            bits.append(attendance_words(card))
        lines.append(f"- {card['name']}: {', '.join(bits)}")
    return (["Subjects:"] + lines) if lines else []


def week_attendance_line(at):
    if not at["attended"] and not at["skipped"]:
        return f"Attendance this week: {at['unmarked']} classes not marked, so it is unknown whether they went."
    return (f"Attendance this week: {at['attended']} attended, {at['skipped']} skipped, "
            f"{at['unmarked']} not marked (unknown).")


def with_language(message):
    """What the model sees: a small model only keeps to Traditional Chinese if the message itself asks."""
    if re.search(r"[\u3400-\u9fff]", message):
        return message + "\n（請用繁體中文回答，不要用簡體字。）"
    return message + "\n(Reply in English.)"


def plan_request(question, plan):
    """The message for rephrasing a study plan that Python has already decided."""
    message = with_language(f"{question}\n\nPlan:\n{plan}")
    if re.search(r"[\u3400-\u9fff]", question):  # translated names cannot be checked against the plan
        message += "\n作業、考試和科目的名稱請保留英文原文。"
    return {"role": "user", "content": message}


def system_prompt(d):
    """Turn today's dashboard into the context the model sees on every turn."""
    cur = d["settings"]["currency"]
    w = d["weather"]
    lines = RULES + ["", "FACTS",
                     f"Today is {d['weekday']} {d['date']}, the time is {d['now']}.", next_class(d)]
    if w["ok"]:
        lines.append(f"Weather in {w['city']}: {w['condition']}, {w['temp_now']}C now, {w['temp_min']}-{w['temp_max']}C "
                     f"today. {w['message']}" + (f" Rain likely around {', '.join(w['rain_hours'][:4])}."
                                                if w["rain_hours"] else ""))
    else:
        lines.append("Weather: unavailable.")
    if d["lessons"]:
        lines.append("Today's classes:")
        for c in d["lessons"]:
            note = {"done": "finished", "now": "happening now", "next": "next lesson"}.get(c["state"], "later")
            marked = f", marked {c['attendance']}" if c["attendance"] else ""
            lines.append(f"- {lesson(c)} ({note}{marked})")
    else:
        lines.append("No classes today.")
    lines += coming_days(d) + subject_lines(d)
    st, sp, ex = d["study"], d["sport"], d["expenses"]
    spent = ", ".join(f"{e['category']} {cur}{e['amount']:g} {e['note']}".strip() for e in ex["entries"])
    lines += [
        f"Study today: {hm(st['minutes'])} of a {hm(st['goal'])} goal ({left(st, hm)}).",
        f"Sport today: {sp['minutes']} min of a {sp['goal']:g} min goal ({left(sp, lambda m: f'{m:g} min')}).",
        f"Spending today: {cur}{ex['total']:g} of a {cur}{ex['budget']:g} budget" + (f" ({spent})." if spent else "."),
        week_attendance_line(d["attendance_week"]),
        this_week(d),
        month_line(d["month"], cur),
        week_summary(d["week"], cur),
    ]
    lines += deadlines(d)  # last, where a small model notices them best
    if d["priority"]:
        lines.append(f"Most urgent right now: {d['priority']}.")
    return "\n".join(lines)


def facts(system):
    """The part of the prompt an answer is checked against (not the instructions)."""
    return system.split("\nFACTS\n", 1)[-1]


# ---------------------------------------------------------------- talking to Ollama
def installed_models():
    with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=3) as resp:
        return [m["name"] for m in json.loads(resp.read().decode("utf-8")).get("models", [])]


def status():
    try:
        return {"running": True, "models": installed_models()}
    except Exception:
        return {"running": False, "models": []}


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # or a console flashes up when we have none
_ollama = None  # the Ollama process this app started, if any


def stop_ollama():
    """Stop Ollama only if this app started it, so the old window can close."""
    if _ollama and _ollama.poll() is None:
        if os.name == "nt":  # its model process has to go too, and there is no window to close it with
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(_ollama.pid)], capture_output=True,
                           creationflags=NO_WINDOW)
        else:
            _ollama.terminate()


def start_ollama():
    """Start Ollama in the background if it isn't running. It stops when CampusMate quits."""
    if status()["running"]:
        return "Ollama is already running."
    exe = shutil.which("ollama") or os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
    if not os.path.isfile(exe):
        return "Ollama is not installed, so the AI chat is off."
    global _ollama
    try:
        _ollama = subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except OSError as e:
        return f"Could not start Ollama: {e}"
    return "Starting Ollama..."


def usable_model(configured):
    """The chosen model if installed, else qwen3:8b, else any installed one (so it works out of the box)."""
    names = status()["models"]
    for name in (configured, f"{configured}:latest", PREFERRED):
        if name in names:
            return name
    return names[0] if names else configured


def stream_reply(model, system, history):
    """Yield text pieces of the model's answer as they arrive. Raises RuntimeError with a friendly message."""
    payload = json.dumps({"model": model, "stream": True, "think": False, "keep_alive": KEEP_LOADED,
                          "options": {"temperature": 0.2, "num_predict": 260},
                          "messages": [{"role": "system", "content": system}] + history}).encode("utf-8")
    req = urllib.request.Request(OLLAMA + "/api/chat", data=payload,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            for raw in resp:
                if not raw.strip():
                    continue
                chunk = json.loads(raw.decode("utf-8"))
                if chunk.get("error"):
                    raise RuntimeError(chunk["error"])
                piece = chunk.get("message", {}).get("content", "")
                if piece:
                    yield piece
                if chunk.get("done"):
                    return
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise RuntimeError(f"Model '{model}' is not installed. Run `ollama pull {model}` "
                               "or pick another with /model.")
        raise RuntimeError(f"Ollama error {e.code}.")
    except (urllib.error.URLError, OSError):
        raise RuntimeError(SETUP_HELP.format(model=model))


def generate(model, system, history):
    """The whole answer at once, so it can be checked before anything is shown."""
    return "".join(stream_reply(model, system, history)).strip()


def extract(model, system, message, schema):
    """A reply forced into the shape of `schema`, for reading fields out of a sentence."""
    payload = json.dumps({"model": model, "stream": False, "think": False, "keep_alive": KEEP_LOADED, "format": schema,
                          "options": {"temperature": 0, "num_predict": 900},
                          "messages": [{"role": "system", "content": system},
                                       {"role": "user", "content": message}]}).encode("utf-8")
    request = urllib.request.Request(OLLAMA + "/api/chat", data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=90) as reply:
            return json.load(reply)["message"]["content"]
    except (OSError, ValueError, KeyError):
        raise RuntimeError("The AI couldn't read that. Try again, or add the classes in Schedule.")


def warm(model):
    """Load the model ahead of the first question (called when the Assistant page opens)."""
    payload = json.dumps({"model": model, "keep_alive": KEEP_LOADED}).encode("utf-8")
    try:
        urllib.request.urlopen(urllib.request.Request(OLLAMA + "/api/generate", data=payload,
                                                      headers={"Content-Type": "application/json"}), timeout=180).read()
    except OSError:
        pass  # the first question will report the problem


# ---------------------------------------------------------------- /commands
def command(data, text):
    """Handle /commands. Returns the reply text, or None if `text` is not a command.
    May change `data` (caller saves it)."""
    if not text.startswith("/"):
        return None
    name, _, arg = text[1:].partition(" ")
    name, arg = name.lower(), arg.strip()
    if name == "reset":
        data["chat"] = []
        return "Conversation cleared. Fresh start!"
    if name == "log":
        return "Type what to log after it, such as /log lunch 90 and an hour at the gym."
    if name == "help":
        return HELP
    if name == "quit":
        return "Close this browser tab to leave. To stop the app, press Ctrl+C in the terminal running server.py."
    if name == "model":
        info = status()
        if not arg:
            listed = ", ".join(info["models"]) if info["models"] else (
                "none found" if info["running"] else "Ollama is not running")
            return f"Current model: {usable_model(data['settings']['model'])}\nInstalled: {listed}"
        if " " in arg or len(arg) > 60:
            return "Model names have no spaces, e.g. /model qwen3:8b"
        if info["running"] and arg not in info["models"] and f"{arg}:latest" not in info["models"]:
            return (f"'{arg}' is not installed, so the model was not changed.\n"
                    f"Installed: {', '.join(info['models']) or 'none'}")
        data["settings"]["model"] = arg
        return f"Model set to {arg}." + ("" if info["running"] else " (Ollama is off, so I couldn't check it.)")
    return f"Unknown command /{name}. Type /help to see the list."
