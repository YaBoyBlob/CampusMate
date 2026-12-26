"""Timetables, exams and homework said in the chat: "calculus Tue and Thu 10:10 to 12 in Delta 204".
The model only reads the sentence into fields. Python tidies them, points out what looks wrong, and nothing
is saved until the student has checked the list and pressed Add."""
import json
import re
from datetime import date, datetime, timedelta

import ai
import answers
import checker
import core
import quick

DAY = (r"\b(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(day|sday|nesday|rsday|urday)?s?\b"
       r"|(星期|週|周|禮拜|礼拜)[一二三四五六日天]")
CLOCK = (r"\d{1,2}:\d{2}|\b\d{1,2}\s*[ap]\.?m\b|\bat \d{1,2}\b|\b\d{1,2}\s*(?:-|–|~|to|until|till)\s*\d{1,2}\b"
         r"|[\d一二兩两三四五六七八九十]+\s*[點点]")
NOT_A_TIMETABLE = r"\b(studied|spent|paid|bought|ran|exam|quiz|midterm|final|homework|due)\b|考試|作業|花了|讀了"
ASKS_TO_ADD = r"\b(add|put|schedule|timetable)\b|新增|加入|課表"

# words that give an end time or a length; without one, any end time the model returns is made up
END_SAID = r"\bto\b|\b(?:un)?till?\b|\d\s*(?:[ap]\.?m\.?)?\s*[-–~]|\bhours?\b|\bhrs?\b|\bmin|\blong\b|到|至|小時|分鐘|一樣長"

SYSTEM = ("Extract the weekly classes from the message. Times are 24-hour HH:MM. Never guess: use \"\" for "
          "anything not said. Keep class names as the student wrote them.")
_TEXT = {"type": "string", "maxLength": 60}  # unlimited, the model once listed every week's date in one
SCHEMA = {"type": "object", "required": ["classes"], "properties": {"classes": {"type": "array", "items": {
    "type": "object", "required": ["name", "days", "start", "end", "room"],
    "properties": {"name": _TEXT, "start": _TEXT, "end": _TEXT, "room": _TEXT,
                   "days": {"type": "array", "items": {"type": "string", "enum": core.WEEKDAYS}}}}}}}


# exams and homework. The model only picks out the words for the day; Python works out the date
EVENT_WORD = r"\b(exams?|quiz(zes)?|mid-?terms?|finals?|tests?|homework|hw|assignments?|essay|report|project)\b|考試|小考|期中|期末|作業|功課|報告"
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
MONTH = rf"({'|'.join(MONTHS)})[a-z]*"
DATE_WORDS = (rf"\b(today|tonight|tomorrow)\b|{DAY}|\bin \d+ (days?|weeks?)\b|\b\d{{1,2}}(st|nd|rd|th)? (of )?{MONTH}\b"
              rf"|\b{MONTH} \d{{1,2}}\b|\b\d{{1,2}}/\d{{1,2}}\b|今天|明天|後天|后天|\d+月\d+[日號号]")
# asking, wanting advice or reporting work already done: not something to add
NOT_NEW = (r"^\s*(what|when|which|where|do|does|is|am|are|did|how|show|list|tell|any|give)\b|\b(help|how|should|stress\w*|"
           r"worried|nervous|plan|study|studied|revise|prepare|spent|paid|bought|finished|done)\b|怎麼|讀|複習|幫我打氣")


def has(pattern, value):
    return re.search(pattern, value, re.I) is not None


def is_deadline(message):
    """An exam or homework with a day, told to us rather than asked."""
    asking = message.rstrip().endswith(("?", "？"))
    return (has(EVENT_WORD, message) and has(DATE_WORDS, message) and (has(ASKS_TO_ADD, message) or
            not asking and not has(NOT_NEW, message)))


def kind_of(message):
    """"event" for exams and homework, "class" for a timetable, None for ordinary chat."""
    return "event" if is_deadline(message) else "class" if is_timetable(message) else None


def due_date(words, today):
    """("2026-12-25", note) from the words for a day. "" when they name no day we can be sure of."""
    text, note, on = (words or "").lower(), "", None
    chinese = re.search(r"(下)?(?:個|个)?(?:星期|週|周|禮拜|礼拜)([一二三四五六日天])", text)
    english = re.search(r"\b(next )?(mon|tue|wed|thu|fri|sat|sun)[a-z]*", text)
    written = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{MONTH}\b|\b{MONTH}\s+(\d{{1,2}})", text)
    numbers = re.search(r"(\d{1,2})\s*(?:/|月)\s*(\d{1,2})", text)
    later = re.search(r"\bin (\d{1,3}) (day|week)", text)
    if re.search(r"day after tomorrow|後天|后天", text):
        on = today + timedelta(days=2)
    elif re.search(r"tomorrow|明天", text):
        on = today + timedelta(days=1)
    elif re.search(r"today|tonight|今天|今晚", text):
        on = today
    elif later:
        on = today + timedelta(days=int(later[1]) * (7 if later[2] == "week" else 1))
    elif written or numbers:
        if written:
            month, number = MONTHS.index(written[2] or written[3]) + 1, int(written[1] or written[4])
        else:
            month, number = int(numbers[1]), int(numbers[2])
        try:
            on = date(today.year, month, number)
            if (today - on).days > 30:
                on = on.replace(year=today.year + 1)
        except ValueError:
            return "", ""
    elif chinese or english:
        if chinese:
            weekday, following = "一二三四五六日".index(chinese[2].replace("天", "日")), bool(chinese[1])
        else:
            weekday, following = "mon tue wed thu fri sat sun".split().index(english[2]), bool(english[1])
        if following:  # "next Friday": the one in next week
            on = today + timedelta(days=7 - today.weekday() + weekday)
        else:
            on = today + timedelta(days=(weekday - today.weekday()) % 7)
        if following or on == today:
            note = f"read “{words.strip()}” as {on:%a} {on.day} {on:%b}"
    if not on:
        return "", ""
    if on < today:
        note = "that date has passed"
    return on.isoformat(), note


EVENT_SYSTEM = ("Extract each exam or homework from the message. A message often names several, in any "
                "language: list every one. title: a short name in the student's words. type: exam "
                "(also quizzes and tests) or homework (also reports and projects). subject: the course, or \"\". "
                "when: copy the words that give its day exactly as written, such as \"next Friday\", or \"\". "
                "Never work out a date yourself. The student's courses: ")
EVENT_SCHEMA = {"type": "object", "required": ["items"], "properties": {"items": {"type": "array", "items": {
    "type": "object", "required": ["title", "type", "subject", "when"],
    "properties": {"title": _TEXT, "subject": _TEXT, "when": _TEXT,
                   "type": {"type": "string", "enum": ["exam", "homework"]}}}}}}


def check_events(found, existing, subjects, today):
    rows = []
    for item in found:
        title = " ".join(str(item.get("title", "")).split())[:80]
        title = title[:1].upper() + title[1:]
        said = " ".join(str(item.get("subject", "")).split())[:80]
        subject = core.match_subject(said or title, subjects) or said[:1].upper() + said[1:]
        when, note = due_date(str(item.get("when", "")), today)
        notes = [n for n in (note, "" if title else "needs a title", "" if when else "needs a date") if n]
        row = {"kind": item.get("type") if item.get("type") in ("homework", "birthday", "event") else "exam", "title": title, "subject": subject,
               "date": when, "notes": notes, "add": True}
        for other in existing + rows:
            if when and other["date"] == when and other.get("type", other.get("kind")) == row["kind"]:
                if other["title"].casefold() == title.casefold():
                    notes.append("already added")
                    row["add"] = False
                    break
                if subject and other.get("subject", "").casefold() == subject.casefold():
                    notes.append(f"you already have {other['title']} that day")
                    break
        rows.append(row)
    return rows


# things already done that the logging patterns could not read
LOG_WORDS = (r"\b(spent|spend|paid|bought|cost|studied|study|studying|revised|reviewed|ran|run|did|played|went|swam|walked|"
             r"cycled|workout|gym|sports?|exercised?|practi[sc]ed|read|lunch|dinner|breakfast|coffee|ntd)\b|[$£€]\s*\d|"
             r"花|元|塊|讀|念書|複習|運動|跑|打球|游泳|健身")
NUMBER = r"\d|\ban? (half )?hour\b|\bhalf an hour\b|[一二兩两三四五六七八九十半]\s*(?:個|个)?\s*(?:小時|小时|分|元|塊|块)"
WANTED = (r"\b(help|plan|should|can|could|will|would|want|need|going to|gonna|have to|tomorrow|how|what|if|remind|"
          r"explain|free|left)\b|明天|幫我|怎麼|應該|想要")


def is_log(message):
    asking = message.rstrip().endswith(("?", "？")) or has(r"^\s*(what|when|which|where|do|does|is|am|are|did|how)\b", message)
    return not asking and has(NUMBER, message) and has(LOG_WORDS, message) and not has(WANTED, message)


def typed_numbers(message):
    """Every amount the student really typed, and the minutes they can stand for."""
    text = checker.digits(quick.clean(message).lower())  # "兩小時" and "two hours" count as typed
    typed = {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    money = {float(n) for n in re.findall(r"(\d+(?:\.\d+)?)\s*(?:ntd|nt\$|dollars?|元|塊)", text)}
    money |= {float(n) for n in re.findall(r"[$£€]\s*(\d+(?:\.\d+)?)", text)}
    lengths = typed - money  # "120ntd" is never 120 minutes
    lengths |= {float(n) * 60 for n in re.findall(r"(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours|個?小時|个?小时)(?![a-z])", text)}
    lengths |= {float(quick.minutes(m.group())) for m in re.finditer(r"\d+\s*h(?:ours?|rs?)?\s*\d+\s*m?", text)}
    for words, value in (("hour and a half", 90), ("half an hour", 30), ("an hour", 60), ("an hr", 60), ("半小時", 30)):
        if words in text:
            lengths.add(float(value))
    return typed, lengths


def check_logs(found, message, subjects, today):
    """A number the student did not type is unticked, and with no number at all nothing is listed."""
    typed, lengths = typed_numbers(message)
    rows = []
    for item in found:
        kind = item.get("kind")
        number = item.get("number")
        if kind not in ("study", "sport", "expenses") or not isinstance(number, (int, float)) or number <= 0:
            continue
        if not (typed or lengths):
            continue
        notes = []
        if kind != "expenses" and number in typed and number * 60 in lengths and number <= 12:
            number *= 60  # hours given back as if they were minutes
        ok = number in (typed if kind == "expenses" else lengths)
        if not ok:
            notes.append("you didn't type this number")
        what = " ".join(quick.WHEN.sub(" ", str(item.get("what", ""))).split())[:40]
        words = str(item.get("when", "")).strip()
        now = not words or has(r"today|tonight|this (morning|afternoon|evening)|今天|今晚|今早|剛剛|^(早上|中午|下午|晚上)$", words)
        now = now or not has(rf"{DATE_WORDS}|yesterday|last|ago|前", words)  # "7-11" is a shop, not a day
        on = today if now else answers.past_day(words, today)
        if not on:
            notes.append(f"couldn't place “{words}”, check the date")
        rows.append({"kind": kind, "number": round(number, 2) if kind == "expenses" else int(number), "what": what,
                     "date": (on or today).isoformat(), "notes": notes, "add": ok and bool(on)})
    return rows


# ---------------------------------------------------------------- /log: anything, including changes to a class
ANY_SYSTEM = ("The student wants these saved. List every separate thing as its own item; never merge two. "
              "action: study, sport or expenses (number = minutes, or money spent; 1h is 60), new_class, change_class "
              "(a room, day or time of a class they already have), exam, homework, birthday, or event. name: the class, "
              "subject, activity, item or title. A thing and a price, like \"the movie was 280\", is expenses. For a new class give day, start and end (24-hour HH:MM) and room. For "
              "change_class, day and start say which weekly slot is meant, and new_day, new_start, new_end and new_room "
              "hold only what changes. when: the words that give the date, copied exactly. Use the notes below to work "
              "out what \"that\" or \"it\" means. Never invent anything: use \"\" for what was not said. If there is "
              "nothing to save, such as a greeting or a question, return an empty list. For a class they already have, "
              "write its name exactly as listed in Classes, even if they said it in another language or shortened it.")
_DAY = {"type": "string", "enum": core.WEEKDAYS + [""]}


def _shape(actions, **fields):
    """One kind of entry, with only the fields it needs, so the model has nothing to fill with junk."""
    properties = {"action": {"type": "string", "enum": actions}, "name": _TEXT, **fields}
    return {"type": "object", "required": list(properties), "properties": properties}


ANY_SCHEMA = {"type": "object", "required": ["items"], "properties": {"items": {"type": "array", "maxItems": 12, "items": {
    "anyOf": [_shape(["study", "sport", "expenses"], number={"type": "number"}, when=_TEXT),
              _shape(["exam", "homework", "birthday", "event"], when=_TEXT),
              _shape(["new_class"], day=_DAY, start=_TEXT, end=_TEXT, room=_TEXT),
              _shape(["change_class"], day=_DAY, start=_TEXT, new_day=_DAY, new_start=_TEXT, new_end=_TEXT,
                     new_room=_TEXT)]}}}}

# things CampusMate has no place for, left out before anything reads them
NOT_TRACKED = (r"\b(slept|nap(ped)?)\b|\b(hours?|hrs?) of sleep\b|\bsleep(ing)? (for )?\d|"
               r"\b(got|received|earned)\s+(?:nt\$|\$)?\d[\d,]*\s*(?:ntd|dollars?|bucks|元)?\s+from\b|\b(salary|allowance)\b|"
               r"\bgave me\b|\bpaid me\b|睡|收到|薪水|零用錢")


# "spend 120ntd did 1h of sports", "... and i paid 90": a new thing starts without any comma
_VERB = r"(?:did|spent|spend|paid|studied|ran|bought)\b"
NEXT_THING = rf"(?:(?<=\d)|(?<=ntd))\s+(?=(?:and\s+)?(?:i\s+)?{_VERB})|\band\s+(?=i\s+{_VERB})"


def clauses(message):
    parts = re.split(rf"\s*(?:[;\n，；、。]|,(?!\d{{3}}\b)|\bthen\b|\bplus\b|\s\+\s|{NEXT_THING})\s*", message, flags=re.I)
    return [piece.strip() for c in parts for piece in _two_amounts(c) if piece.strip(" .")]


def _two_amounts(part):
    """Split at "and" when there is an amount on both sides (but not inside "1 hour and 30 minutes")."""
    amount = r"\d|\ban? (?:hour|hr)\b"
    for joint in re.finditer(r"\s+and\s+", part, re.I):
        left, right = part[:joint.start()], part[joint.end():]
        if has(amount, left) and has(amount, right) and not (has(r"(?:hours?|hrs?|h)$", left) and has(r"^\d+\s*m", right)):
            return [left, *_two_amounts(right)]
    return [part]


def understood(message, data, today):
    """True only when every part of the message is accounted for, so it can be saved without being checked.
    Anything else is shown as a list first."""
    subjects = core.subject_names(data)
    now = datetime.combine(today, datetime.now().time())
    try:
        found = quick.parse(message, now=now, currency=data["settings"]["currency"], subjects=subjects)
        text = quick.clean(message)
        rest = quick.take_days(text, now)[1]
        parts = [p for p in quick.SPLIT.split(text) if p and quick.take_days(p, now)[1]]
    except (quick.Future, quick.MixedDays, quick.Vague):
        return False
    if not found or len(parts) > len(found):  # something was passed over
        return False
    if re.search(r"\d\s*/\s*\d|\b\d+(?:st|nd|rd|th)\b", rest):  # a date or fraction nothing read
        return False
    for kind, fields in found:
        note = fields.get("note", "")
        if kind == "study" and note:
            subject = core.match_subject(note, subjects)
            if not subject or len(core.words(note)) > len(core.words(subject)):
                return False
        if kind == "expenses" and (len(note.split()) > 3 or re.search(r"\d", note)):
            return False
    return True


def is_change(message, data):
    """"linear algebra moved to room 301": something new about a class they have."""
    return (not answers.is_asking(message) and has(MOVED, message) and has(rf"\broom\b|教室|{DAY}|{CLOCK}", message)
            and bool(core.match_subject(message, [c["name"] for c in data["classes"]]))
            and not has(r"\b(might|maybe|if|wish|should)\b", message))


def should_list(message):
    """A report the patterns could not read, so the model lists it instead of it being refused."""
    return is_log(message) or quick.unreadable_report(message) or quick.unsaved_activity(message)


def doubtful(message, data):
    """The logging patterns read something, but not all of it."""
    try:
        found = quick.parse(message, currency=data["settings"]["currency"], subjects=core.subject_names(data))
    except (quick.Future, quick.MixedDays, quick.Vague):
        return False
    return bool(found) and not understood(message, data, date.today())


def by_pattern(text, data, today):
    """Rows for a part the ordinary logging patterns already understand, else None."""
    on_task = any(p.match(quick.take_days(quick.clean(text), datetime.combine(today, datetime.now().time()))[1])
                  for p in quick.ON_TASK)  # listed as study, whatever the model would make of "report"
    if not on_task and not understood(text, data, today):
        return None
    found = quick.parse(text, now=datetime.combine(today, datetime.now().time()), currency=data["settings"]["currency"],
                        subjects=core.subject_names(data))
    return found and [{"kind": kind, "number": float(f["amount"]) if kind == "expenses" else f["minutes"],
                       "what": f.get("note") or f.get("activity") or "", "date": f.get("date") or today.isoformat(),
                       "notes": [], "add": True} for kind, f in found]


def split_message(message, data, today):
    """(rows Python read itself, the text left for the model, parts that cannot be saved)."""
    skipped = [c for c in clauses(message) if has(NOT_TRACKED, c)]
    parts = [c for c in clauses(message) if c not in skipped]
    whole = not skipped and by_pattern(message, data, today)
    if whole:
        return whole, "", skipped
    rows, rest, earlier = [], [], ""
    for part in parts:
        if day := quick.WHEN.search(part):
            gone = not (day["future"] or day["vague"] or (day["rel"] or "").lower() == "next" or day["today"])
            earlier = day.group() if gone and not quick.PURPOSE.search(part) else ""
        elif earlier and (has(r"\d", part) or by_pattern(part, data, today)):  # "half an hour" has no digit
            part = f"{part} {earlier}"
        found = by_pattern(part, data, today)
        rows += found or []
        if not found:
            rest.append(part)
    return rows, ", ".join(rest), skipped


def left_out(message, rows):
    """Numbers that were typed but ended up nowhere in the list."""
    text = checker.digits(quick.clean(" ".join(c for c in clauses(message) if not has(NOT_TRACKED, c))).lower())
    text = re.sub(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTH}\b|\b{MONTH}\s+\d{{1,2}}|\d{{1,2}}[/月:.]\d{{1,2}}[日號]?|\d\s*[ap]\.?m\b"
                  r"|\d+\s*(?:-|–|~|to)\s*\d+|\bin \d+ (?:days?|weeks?)|\d+ days? ago", " ", text)
    shown = json.dumps(rows, ensure_ascii=False).lower()
    values = {float(r["number"]) for r in rows if "number" in r}
    text = re.sub(r"\d+(?:\.\d+)?\s*(?:km|k|kg|pages?)\b", " ", text)  # distances are not tracked
    missing = []
    for n in re.findall(r"\d+(?:\.\d+)?", text):
        if not {float(n), float(n) * 60} & values and n not in shown:
            missing.append(n)
    hours_and_minutes = re.search(r"\d+\s*h\w*\s*\d+", text)
    return [] if hours_and_minutes else missing


THAT_CLASS = r"\b(that|this|the same) (class|one|lesson|course|lecture)\b|那(堂|節|门|門)|這(堂|節|門)"


def referred(data):
    """The weekly slot mentioned most recently in the chat, which is what "that class" means."""
    for message in reversed(data["chat"]):
        text = message["content"].casefold()
        named = [c for c in data["classes"] if c["name"].casefold() in text]
        if named:
            return next((c for c in named if c["start"] in text), named[0])
    return None


def context(data, message, today):
    """What the model needs to know: the timetable, and what "that class" or "it" points at. Older messages
    are left out, because a small model starts copying them."""
    def describe(c):
        return f"{c['name']}, {core.WEEKDAYS[c['day']]} {c['start']}-{c['end']}, room {c['room'] or 'none'}"

    classes = "; ".join(describe(c) for c in data["classes"]) or "none"
    that = referred(data) if has(THAT_CLASS, message) else None
    last = next((m["content"][:300] for m in reversed(data["chat"]) if m["role"] == "assistant"), "")
    note = f'"That class" means: {describe(that)}.' if that else f"Your last reply to them: {last}"
    return f"\n\nToday is {core.WEEKDAYS[today.weekday()]} {today}.\nClasses: {classes}\n{note}"


def class_changes(item, message, classes, that=None):
    """One row per weekly slot the change applies to. Only new values that were really typed are used."""
    name = core.match_subject(item.get("name", ""), [c["name"] for c in classes])
    slots = [c for c in classes if c["name"] == name]
    for key, value in (("day", item.get("day")), ("start", tidy_time(item.get("start"), "")[0])):
        narrowed = [c for c in slots if value and (core.WEEKDAYS[c["day"]] == value if key == "day" else c["start"] == value)]
        slots = narrowed or slots
    if that:  # "that class": Python knows which one, whatever the model says
        name, slots = that["name"], [that]

    def squash(text):
        return "".join(text.lower().split())

    new, room = {}, " ".join(str(item.get("new_room", "")).split())[:40]
    if room and squash(room) not in squash(message):  # "Physics 204" for "physics room is 204"
        room = " ".join(w for w in room.split() if w.lower() not in name.lower().split())
    if room and squash(room) in squash(message):
        new["room"] = room.title() if room.islower() else room
    if item.get("new_day") in core.WEEKDAYS and has(DAY, message):
        new["day"] = core.WEEKDAYS.index(item["new_day"])
    for key in ("start", "end"):
        value = tidy_time(item.get("new_" + key), message)[0]
        if value and has(CLOCK, message):
            new[key] = value
    if not new:
        return []
    note = [f"{name} meets {len(slots)} times a week: untick any you don't mean"] if len(slots) > 1 else []
    return [{"kind": "change", "id": c["id"], "name": c["name"], "day": c["day"], "start": c["start"], "end": c["end"],
             "room": c["room"], **new, "notes": note, "add": True} for c in slots]


MOVED = r"\b(move[ds]?|chang\w*|now|instead|resched\w*|switch\w*)\b|改|換|换"


def sort_out(found, message, data, today):
    """Turn each thing the model listed into checked rows of its own kind."""
    subjects = core.subject_names(data)
    rows = []
    for item in found:
        action, name = item.get("action"), str(item.get("name", ""))
        said = [d for d in core.WEEKDAYS if re.search(rf"\b{d[:3]}(?:{d[3:].lower()}|s|r|rs)?s?\b", message, re.I)]
        if action == "change_class" and said and has(CLOCK, message) and not has(MOVED, message):
            action = "new_class"  # days and times with nothing about moving are a timetable, not a change
            item = {**item, **{k: item.get("new_" + k) or item.get(k) for k in ("start", "end", "room")}}
        if action == "change_class":
            that = referred(data) if has(THAT_CLASS, message) else None
            rows += class_changes(item, message, data["classes"], that)
        elif action == "new_class":
            one = {**item, "days": said or ([item["day"]] if item.get("day") else [])}
            rows += [{**r, "kind": "class"} for r in check([one], message, data["classes"])]
        elif action in ("exam", "homework", "birthday", "event"):
            one = {"title": name, "type": action, "subject": "", "when": item.get("when", "")}
            rows += check_events([one], data["events"], subjects, today)
        elif action in ("study", "sport", "expenses"):
            if action == "expenses" and re.search(r"\bspent\s+[\d.]+\s*(h|hrs?|hours?|mins?|minutes?)\b", message, re.I):
                action = "study"  # "spent 3 hours on the lab report" is time, not money
            if action == "expenses" and re.fullmatch(quick.ACTIVITY, name.strip(), re.I):
                action = "sport"  # "gym for an hour" is not money
            one = {"kind": action, "number": item.get("number"), "what": name, "when": item.get("when", "")}
            rows += check_logs([one], message, subjects, today)
    seen = set()  # the model may list a class once for each day, which would repeat every row
    return [r for r in rows if not (key := str([r.get(k) for k in ("kind", "id", "name", "day", "start", "title", "date",
            "number", "what")])) in seen and not seen.add(key)]


# "calculus tuesday 17.00 - 19.00 room delta 202" needs no model
_A_DAY = r"(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*"
_A_TIME = r"\d{1,2}(?:[:.]\d{2})?\s*(?:[ap]\.?m\.?)?"
PLAIN_CLASS = re.compile(rf"(?P<name>[^\d,]+?)\s+(?:on\s+|every\s+)?(?P<days>{_A_DAY}(?:\s*(?:and|&|/|\+)\s*{_A_DAY})*)\s+"
                         rf"(?:from\s+)?(?P<start>{_A_TIME})\s*(?:-|–|~|to\b|until\b|till\b)\s*(?P<end>{_A_TIME})"
                         r"(?:\s+(?:(?:in|at)\s+)?(?:(?:class)?room\s+)?(?P<room>[a-z]*\s?\d+[a-z]?|[a-z]+\s+[a-z]?\d+))?", re.I)


def plain_classes(message):
    """The classes in a plainly written message, or None if any part of it needs the model."""
    found = []
    for part in filter(None, (p.strip(" .") for p in re.split(r"[,;\n]", message))):
        match = PLAIN_CLASS.fullmatch(re.sub(r"^(?:(?:and|add|i have|i've got)\s+)+", "", part, flags=re.I))
        if not match or has(NOT_A_TIMETABLE, part) or has(r"\b(move[ds]?|chang\w*|now|instead|not|cancel\w*)\b", part):
            return None
        days = [next((d for d in core.WEEKDAYS if d[:3].lower() == w[:3].lower()), "")
                for w in re.findall(_A_DAY, match["days"], re.I)]
        room = match["room"] or ""
        found.append({"name": match["name"].strip(), "days": days, "start": match["start"], "end": match["end"],
                      "room": room.title() if room.islower() else room})
    return found or None


def is_timetable(message):
    """A day and a clock time, told to us rather than asked."""
    asking = message.rstrip().endswith(("?", "？")) or has(r"^\s*(what|when|which|where|do|does|is|am|are|did|how)\b", message)
    return (has(DAY, message) and has(CLOCK, message) and not has(NOT_A_TIMETABLE, message)
            and (not asking or has(ASKS_TO_ADD, message)))


def tidy_time(value, message):
    """("14:00", note). "" when there is no usable time."""
    found = re.fullmatch(r"\s*(\d{1,2})(?:[:.](\d{2}))?\s*([ap])?\.?m?\.?\s*", value or "", re.I)
    if not found:
        return "", ""
    hour, minute, half = int(found[1]), int(found[2] or 0), (found[3] or "").lower()
    if half:
        hour = hour % 12 + (12 if half == "p" else 0)
    if hour > 23 or minute > 59:
        return "", ""
    note = ""
    if 1 <= hour <= 6 and not half and not re.search(r"\b0?%d(:\d\d)?\s*a\.?m|凌晨" % hour, message, re.I):
        hour += 12  # nobody has class at 2 in the morning
        note = f"read {hour - 12}:{minute:02d} as {hour}:{minute:02d}"
    return f"{hour:02d}:{minute:02d}", note


def minutes(value):
    return int(value[:2]) * 60 + int(value[3:])


def check(found, message, existing):
    """One row per class and day, each with the things the student should look at."""
    rows = []
    for item in found:
        name = " ".join(str(item.get("name", "")).split())[:80]
        if name.islower():
            name = name.title()
        for day_name in item.get("days") or [""]:
            start, start_note = tidy_time(item.get("start"), message)
            end, end_note = tidy_time(item.get("end"), message) if re.search(END_SAID, message, re.I) else ("", "")
            notes = [n for n in (start_note, end_note) if n]
            day = core.WEEKDAYS.index(day_name) if day_name in core.WEEKDAYS else None
            if not name:
                notes.append("needs a name")
            if day is None:
                notes.append("needs a day")
            if not start or not end:
                notes.append("needs a start time" if not start else "needs an end time")
            elif end <= start:
                notes.append("ends before it starts")
            rows.append({"name": name, "day": day, "start": start, "end": end,
                         "room": " ".join(str(item.get("room", "")).split())[:40], "notes": notes, "add": True})

    def complete(row):
        return row["day"] is not None and row["start"] and row["end"] > row["start"]

    for i, row in enumerate(rows):
        if not complete(row):
            continue
        length = minutes(row["end"]) - minutes(row["start"])
        others = [r for r in rows if r is not row and r["name"] == row["name"] and complete(r)]
        if any(length > minutes(r["end"]) - minutes(r["start"]) for r in others):
            row["notes"].append(f"longer than your other {row['name']} class")
        for other in existing + rows[:i]:
            if other["day"] == row["day"] and other["start"] < row["end"] and row["start"] < other["end"]:
                same = other["name"].casefold() == row["name"].casefold() and other["start"] == row["start"]
                row["notes"].append("already in your timetable" if same else f"overlaps {other['name']}")
                row["add"] = row["add"] and not same
                break
    return rows


def read(message, data, kind="class"):
    """The rows found in a message. Raises RuntimeError with a friendly text if the model cannot be asked."""
    kind = "any" if kind == "log" else kind
    if kind in ("any", "class") and (plain := plain_classes(message)):
        return [{**row, "kind": "class"} for row in check(plain, message, data["classes"])]
    if kind == "any":
        today = date.today()
        rows, rest, _ = split_message(message, data, today)
        if rest and not (rows and not ai.status()["running"]):
            if not ai.status()["running"]:
                raise RuntimeError("Ollama isn't running, so /log can't read that. The + buttons still work.")
            answer = ai.extract(ai.usable_model(data["settings"]["model"]),
                                ANY_SYSTEM + context(data, rest, today), rest, ANY_SCHEMA)
            try:
                found = [x for x in json.loads(answer)["items"] if isinstance(x, dict)]
            except (ValueError, KeyError, TypeError):
                found = []
            rows += sort_out(found, rest, data, today)
        return rows
    if not ai.status()["running"]:
        raise RuntimeError("Ollama isn't running, so I can't read that. Add it in Schedule instead.")
    subjects = core.subject_names(data)
    system, schema, key = ((EVENT_SYSTEM + (", ".join(subjects) or "none yet"), EVENT_SCHEMA, "items") if kind == "event"
                           else (SYSTEM, SCHEMA, "classes"))
    answer = ai.extract(ai.usable_model(data["settings"]["model"]), system, message, schema)
    try:
        found = [x for x in json.loads(answer)[key] if isinstance(x, dict)]
    except (ValueError, KeyError, TypeError):
        found = []
    if kind == "event":
        return check_events(found, data["events"], subjects, date.today())
    return [{**row, "kind": "class"} for row in check(found, message, data["classes"])]
