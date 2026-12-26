"""Questions about the records, however they are worded.
The model only says what the question is about. Python works out the dates from the words and every number
from the records, so the model never states a fact. Without Ollama, answers.py does what it can alone."""
import json
import re
from datetime import date, timedelta

import ai
import answers
import core
from core import hm

# ---------------------------------------------------------------- which days
_MONTHS = "january february march april may june july august september october november december".split()
_MONTH = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?"
          r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_ZH = {c: i for i, c in enumerate("一二三四五六七八九十", 1)}
_NUMBERS = "one two three four five six seven eight nine ten eleven twelve".split()
PAST = r"\b(did|was|were|spent|paid|studied|done|missed|skipped|went|ran|had|happened|been|ago|last)\b|了|過"


def _number(text):
    if text.isdigit():
        return int(text)
    if text in _NUMBERS:
        return _NUMBERS.index(text) + 1
    if text.startswith("十"):
        return 10 + _ZH.get(text[1:], 0)
    return _ZH.get(text, 0)


def _month_of(today, year, month):
    year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
    first = date(year, month, 1)
    return first, (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def dates(question, today):
    """(first day, last day) the words ask about, or None when they name no day."""
    q = question.lower()
    one = lambda n: (today + timedelta(days=n),) * 2
    monday = today - timedelta(days=today.weekday())
    week = lambda n: (monday + timedelta(weeks=n), monday + timedelta(weeks=n, days=6))
    past = bool(re.search(PAST, q))

    count = rf"(\d+|{'|'.join(_NUMBERS)})"
    if m := re.search(rf"\b(last|past|previous|next|coming) {count} (day|week|month)s?\b", q):
        span = _number(m[2]) * {"day": 1, "week": 7, "month": 30}[m[3]]
        span = max(1, min(span, 366))
        if m[1] in ("next", "coming"):
            return today, today + timedelta(days=span)
        return today - timedelta(days=span - 1), today
    if m := re.search(rf"\b{count} days? ago\b", q):
        return one(-min(_number(m[1]), 365))
    if re.search(r"day before yesterday|前天", q):
        return one(-2)
    if re.search(r"day after tomorrow|後天|后天", q):
        return one(2)
    if re.search(r"yesterday.*today|today.*yesterday", q):
        return today - timedelta(days=1), today
    for pattern, offset in ((r"\byesterday\b|\blast night\b|昨天|昨晚", -1), (r"\btomorrow\b|明天", 1)):
        if re.search(pattern, q):
            return one(offset)

    for pattern, month, day in answers.HOLIDAYS:
        if re.search(pattern, q):
            return (answers.named_date(q, today, ahead=not past),) * 2
    written = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}\b|\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", q)
    numbers = re.search(r"(?<![\d/])(\d{1,2})\s*(?:/|月)\s*(\d{1,2})(?![\d/])", q)
    if written or numbers:
        if written:
            month = [n[:3] for n in _MONTHS].index((written[2] or written[3])[:3]) + 1
            day = int(written[1] or written[4])
        else:
            month, day = int(numbers[1]), int(numbers[2])
            if month > 12:
                month, day = day, month
        try:
            on = date(today.year, month, day)
        except ValueError:
            return None
        if past and on > today:
            on = on.replace(year=on.year - 1)
        elif not past and (today - on).days > 30:
            on = on.replace(year=on.year + 1)
        return on, on

    # a whole month by name; "may" only counts after "in", "last" and the like
    named = re.search(rf"\b(?:in|during|of|for|last|this|next|since) {_MONTH}\b|\b(?!may\b|mar\b){_MONTH}\b", q)
    chinese = re.search(r"(十[一二]?|[一二三四五六七八九]|1[0-2]|[1-9])月", q)
    if named or chinese:
        month = ([n[:3] for n in _MONTHS].index((named[1] or named[2])[:3]) + 1) if named else _number(chinese[1])
        year = today.year
        if re.search(r"\bnext\b|明年", q):
            year += month <= today.month
        elif month > today.month:  # "November" asked in December is this year; in March it is last year's
            year -= past or bool(re.search(r"\blast\b", q))
        elif month < today.month and not past and re.search(r"exam|due|deadline|考|交", q):
            year += 1
        first, last = _month_of(today, year, month)
        if re.search(rf"\bsince {_MONTH}\b", q):
            last = today
        return first, last

    if re.search(r"\bweekend\b|週末|周末", q):
        saturday = monday + timedelta(days=5)
        if re.search(r"\blast\b|上", q):
            saturday -= timedelta(days=7)
        elif re.search(r"\bnext\b|下", q) and today.weekday() >= 5:
            saturday += timedelta(days=7)
        return saturday, saturday + timedelta(days=1)

    if m := re.search(r"\b(?:before|by|until|till)\s+((?:next\s+)?[a-z]+(?:\s+\d{1,2})?|\d{1,2}[ /][a-z0-9]+)", q):
        end = dates(m[1], today)  # "anything due before friday": from now to then
        if end and end[1] >= today:
            return today, end[1]
    zh = re.search(r"(上|下)?(?:個|个)?(?:星期|週|周|禮拜|礼拜)([一二三四五六日天])", q)
    english = re.search(r"\b(?:(last|next|this|since) )?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", q)
    if zh or english:
        if zh:
            index, rel = "一二三四五六日".index(zh[2].replace("天", "日")), {"上": "last", "下": "next", None: ""}[zh[1]]
        else:
            index, rel = [d.lower() for d in core.WEEKDAYS].index(english[2]), english[1] or ""
        back = (today.weekday() - index) % 7
        ahead = (index - today.weekday()) % 7
        if rel == "since":
            return today - timedelta(days=back), today
        if rel == "last":
            on = today - timedelta(days=back or 7)
        elif rel == "next":
            on = today + timedelta(days=ahead or 7)
        elif past:
            on = today - timedelta(days=back)
        else:
            on = today + timedelta(days=ahead)
        return on, on

    for unit, pattern in (("week", r"\b(last|this|next) week\b|(上|下|這|这|本)(?:個|个)?(?:週|周|星期|禮拜)"),
                          ("month", r"\b(last|this|next) month\b|(上|下|這|这|本)(?:個|个)?月")):
        if m := re.search(pattern, q):
            shift = {"last": -1, "上": -1, "next": 1, "下": 1}.get(m[1] or m[2], 0)
            return week(shift) if unit == "week" else _month_of(today, today.year, today.month + shift)
    if re.search(r"\bweek\b|週|周", q):
        return week(0)
    if re.search(r"\bmonth\b|月", q):
        return _month_of(today, today.year, today.month)
    if re.search(r"\b(today|tonight|this (morning|afternoon|evening))\b|今天|今晚|今早", q):
        return one(0)
    return None


def said(first, last, today, lang):
    """"yesterday", "on Mon 21 Dec", "in November", "from ... to ..."."""
    names = {0: ("today", "今天"), -1: ("yesterday", "昨天"), 1: ("tomorrow", "明天")}
    label = lambda d: answers.day_label(d.isoformat(), lang)
    monday = today - timedelta(days=today.weekday())
    for start, english, chinese in ((monday, "this week", "這週"), (monday - timedelta(days=7), "last week", "上週")):
        if first == start and last in (start + timedelta(days=6), today):
            return answers.pick(lang, english, chinese)
    if first == today.replace(day=1) and last == today and first != last:
        return answers.pick(lang, f"in {first:%B}", f"{first.month}月")
    if first == last:
        off = (first - today).days
        if off in names:
            return answers.pick(lang, *names[off])
        return answers.pick(lang, f"on {label(first)}", label(first))
    if first.day == 1 and last == _month_of(today, first.year, first.month)[1]:
        year = f" {first.year}" if first.year != today.year else ""
        return answers.pick(lang, f"in {first:%B}{year}", f"{first.month}月")
    return answers.pick(lang, f"from {label(first)} to {label(last)}", f"{label(first)}到{label(last)}")


# ---------------------------------------------------------------- what about
TOPICS = ["classes", "exams", "homework", "study", "sport", "spending", "money_left", "attendance", "day_record",
          "report", "chat"]
SYSTEM = (
    "Sort a university student's message by what it asks about their own records. topic:\n"
    "classes: timetable, when or where a class is, whether they have class or are free\n"
    "exams: exams, quizzes, tests\n"
    "homework: homework, assignments, deadlines, what is due, whether one is finished\n"
    "study: how much or what they studied, study goal or streak\n"
    "sport: exercise they did\n"
    "spending: money they spent\n"
    "money_left: budget left, or whether they can afford something\n"
    "attendance: classes attended, missed or skipped\n"
    "day_record: what they did or what happened on some days, a recap or summary; or everything on a coming day\n"
    "report: not a question - they are telling you something to save: what they did, bought, ate or paid (often "
    "with a number; a thing and a price like 'netflix 390' or 'the movie was 280' is report), a change to a class, or a coming exam, deadline, birthday or appointment\n"
    "chat: anything else: greetings, feelings, advice, study tips, explanations, general knowledge, weather\n"
    "When a class starts or finishes is classes, not homework.")


# class names are stored as typed, usually in English
ZH_CLASSES = {"微積分": "calculus", "微积分": "calculus", "物理": "physics", "線性代數": "linear algebra", "线性代数": "linear algebra",
              "線代": "linear algebra", "化學": "chemistry", "化学": "chemistry", "程式": "programming", "程設": "programming",
              "英文": "english", "統計": "statistics", "经济": "economics", "經濟": "economics"}


def class_named(message, names):
    """The class the message names, never a guess."""
    found = core.match_subject(message, names)
    if found:
        return found
    for chinese, english in ZH_CLASSES.items():
        if chinese in message:
            return next((n for n in names if english in n.lower()), "")
    return ""


def route(model, message, previous=""):
    """The topic as the model reads the question, or None if it cannot be asked."""
    schema = {"type": "object", "required": ["topic"], "properties": {"topic": {"type": "string", "enum": TOPICS}}}
    system = SYSTEM
    if previous:  # "and last week?"
        system += f"\nTheir previous question, for a follow-up only: {previous[:200]}"
    try:
        topic = json.loads(ai.extract(model, system, message, schema))["topic"]
    except (ValueError, KeyError, TypeError, RuntimeError):
        return None
    return topic if topic in TOPICS else "chat"


FOLLOW_UP = r"^\s*(and|what about|how about|then)\b|^\s*(那|還有)|呢[?？]?\s*$"


def follow_up(message, chat, today):
    """(the question whose topic applies, the text to answer). "and calculus?" keeps the topic of the question
    before it, and its days unless new ones are named."""
    if not (re.search(FOLLOW_UP, message, re.I) and len(message.split()) <= 6):
        return message, message
    earlier = [m["content"] for m in reversed(chat) if m["role"] == "user"]
    base = next((m for m in earlier if not re.search(FOLLOW_UP, m, re.I)), "")
    if not base:
        return message, message
    if dates(message, today):
        return base, message
    return base, f"{message} {next((m for m in earlier if dates(m, today)), base)}"


# ---------------------------------------------------------------- the answers
def _days(first, last):
    return [first + timedelta(days=i) for i in range(min((last - first).days + 1, 14))]


def _slots(data, name):
    return sorted((c for c in data["classes"] if c["name"] == name), key=lambda c: (c["day"], c["start"]))


def classes(q, data, day, lang, span, name):
    today = date.fromisoformat(day["date"])
    pick = answers.pick
    if answers.has(r"\b(which|what) (room|classroom)\b|\bwhere\b|教室|在哪", q) and name:
        return answers.room(q if answers.subject_in(q, day) == name else f"{name} {q}", day, lang)
    if answers.has(answers.NEXT_CLASS, q) and not span:
        return answers.next_class(day, lang)
    if name and not span:  # "when is physics?"
        slots = _slots(data, name)
        listed = ", ".join(f"{core.WEEKDAYS[c['day']]} {c['start']}–{c['end']}" + (f" in {c['room']}" if c["room"] else "")
                           for c in slots)
        return pick(lang, f"{name}: {listed}.", f"{name}：{listed}。")
    first, last = span or (today, today)
    lines = []
    for on in _days(first, last):
        found = [answers.slot(c) for c in sorted(data["classes"], key=lambda c: c["start"])
                 if c["day"] == on.weekday() and (not name or c["name"] == name)]
        label = said(on, on, today, lang)
        label = label.removeprefix("on ")
        if found or first == last:
            what = pick(lang, f"no {name + ' ' if name else ''}class", f"沒有{name}課")
            lines.append(f"{label[0].upper() + label[1:]}: " + (", ".join(found) or what))
    return "\n".join(lines) or pick(lang, f"No {name + ' ' if name else ''}class {said(first, last, today, lang)}.",
                                    f"{said(first, last, today, lang)}沒有{name}課。")


def _upcoming(data, day, kind):
    names = core.subject_names(data)
    found = [core.event_info(e, names) for e in data["events"] if e["type"] == kind]
    return sorted(found, key=lambda e: e["next_date"])


def events(q, data, day, lang, span, name, kind):
    """Exams or homework due inside the days asked about."""
    today = date.fromisoformat(day["date"])
    pick, when = answers.pick, answers.when
    found = [e for e in _upcoming(data, day, kind) if not name or e["subject"] == name]
    asked = [e for e in found if answers.title_in(e, q)]
    word = pick(lang, "exam" if kind == "exam" else "homework", "考試" if kind == "exam" else "作業")

    def line(e):
        if e.get("done"):
            return pick(lang, f"{answers.named(e)} is ticked off.", f"{answers.named(e)} 已完成。")
        label = answers.day_label(e["next_date"], lang)
        if e["days"] < 0:
            return pick(lang, f"{answers.named(e)} is {answers.late(e['days'])}; it was due {label}.",
                        f"{answers.named(e)} {when(e['days'], lang)}（原訂 {label}）。")
        return pick(lang, f"{answers.named(e)} is {'due ' if kind == 'homework' else ''}{when(e['days'])}, {label}.",
                    f"{answers.named(e)} {when(e['days'], lang)}（{label}）。")

    if asked:
        return "\n".join(line(e) for e in asked)
    to_do = [e for e in found if not e.get("done") and (kind == "homework" or e["days"] >= 0)]
    if answers.has(r"\b(finished|completed|done|submitted)\b|寫完|完成", q) and not answers.has(r"\bnot\b|unfinished|left|還沒|未", q):
        done = [e for e in found if e.get("done")]
        return pick(lang, "Ticked off: " + ", ".join(answers.named(e) for e in done) + ".",
                    "已完成：" + "、".join(answers.named(e) for e in done) + "。") if done else \
            pick(lang, "No homework is ticked off.", "沒有已完成的作業。")
    if answers.has(r"\b(overdue|late)\b|過期|遲交", q):
        to_do = [e for e in to_do if e["days"] < 0]
        span = None
    wanted = to_do
    if span:
        first, last = span[0].isoformat(), span[1].isoformat()
        wanted = [e for e in to_do if first <= e["next_date"] <= last]
    if answers.has(r"\bnext (exam|quiz|test|one|homework|assignment)\b|下次|下一", q) and not span:
        wanted = to_do[:1]
    if kind == "exam":
        for asked_word, title in ((r"\bfinals?\b|期末", r"final|期末"), (r"\bmid-?terms?\b|期中", r"mid-?term|期中"),
                                  (r"\bquiz|小考", r"quiz|小考")):
            if answers.has(asked_word, q):
                wanted = [e for e in wanted if answers.has(title, e["title"])] or wanted
    lines = [line(e) for e in wanted[:8]]
    if not lines:
        of = f"{name} " if name else ""
        if not span:
            return pick(lang, f"No {of}{word} is coming up.", f"目前沒有{name}{word}。")
        lines = [pick(lang, f"No {of}{word} {said(*span, today, 'en')}.", f"{said(*span, today, 'zh')}沒有{name}{word}。")]
        if later := next((e for e in to_do if e["next_date"] > span[1].isoformat()), None):
            lines.append(pick(lang, "The next one: ", "下一個：") + line(later))
    elif span and kind == "homework" and span[1] >= today:  # never hide late work behind "next week"
        late = [e for e in to_do if e["days"] < 0 and e not in wanted]
        lines += [pick(lang, "Also still open: ", "另外還沒交：") + line(e) for e in late]
    return "\n".join(lines)


def _money(day, value):
    return f"{day['settings']['currency']}{round(value, 2):g}"


def totals(topic, q, data, day, lang, span, name):
    """Study, sport or spending over the days asked about."""
    today = date.fromisoformat(day["date"])
    pick = answers.pick
    if not span:
        if answers.has(r"\b(total|all time|ever|so far|altogether|semester)\b|總共|一共", q) \
                and not answers.has(r"\bso far (today|this)\b", q):
            span = (today.replace(year=today.year - 1), today)
        else:
            span = (today.replace(day=1), today) if topic == "spending" else (today - timedelta(days=today.weekday()), today)
    first, last = span
    words = said(first, last, today, lang)
    if (today - first).days >= 365:
        words = pick(lang, "in the past year", "過去一年")
    if first > today:
        return pick(lang, f"That is still to come, so there is nothing logged {words}.", f"{words}還沒到，沒有紀錄。")
    if answers.has(r"\bstreak\b|連續", q):
        streak = day["week"]["streak"]
        return pick(lang, f"Your study goal streak is {streak} day(s).", f"讀書目標已連續達成 {streak} 天。")
    if answers.has(r"\bgoal\b|目標", q) and topic == "study":
        goal = day["study"]
        rest = max(0, round(goal["goal"] - goal["minutes"]))
        return pick(lang, f"Today: {hm(goal['minutes'])} of your {hm(goal['goal'])} study goal" +
                    (f", {hm(rest)} to go." if rest else ". Done."),
                    f"今天讀了 {hm(goal['minutes'])}，目標 {hm(goal['goal'])}" + (f"，還差 {hm(rest)}。" if rest else "，已達成。"))
    start, end = first.isoformat(), last.isoformat()
    if topic == "study":
        found = [x for x in answers.entries(data, "study", start, end)
                 if not name or core.subject_of(x, day["subject_names"]) == name]
        done = sum(x["minutes"] for x in found)
        if not done:
            return pick(lang, f"You haven't logged any {name + ' ' if name else ''}study {words}.",
                        f"{words}還沒有記錄{name}的讀書時間。")
        by = {}
        for x in found:
            key = core.subject_of(x, day["subject_names"]) or pick(lang, "no subject", "未分類")
            by[key] = by.get(key, 0) + x["minutes"]
        split = "" if name else " (" + ", ".join(f"{k} {hm(v)}" for k, v in sorted(by.items(), key=lambda i: -i[1])) + ")"
        return pick(lang, f"You've studied {name + ' for ' if name else ''}{hm(done)} {words}{split}.",
                    f"{words}{name}讀了 {hm(done)}{split}。")
    if topic == "sport":
        found = answers.entries(data, "sport", start, end)
        done = sum(x["minutes"] for x in found)
        if not done:
            return pick(lang, f"You haven't logged any sport {words}.", f"{words}沒有運動紀錄。")
        by = {}
        for x in found:
            key = x.get("activity") or pick(lang, "Sport", "運動")
            by[key] = by.get(key, 0) + x["minutes"]
        split = ", ".join(f"{k} {v} min" for k, v in by.items())
        return pick(lang, f"You did {done} min of sport {words} ({split}).", f"{words}運動了 {done} 分鐘（{split}）。")
    found = answers.entries(data, "expenses", start, end)
    category = next((n for n, pattern in answers.SPENDING_ON if answers.has(pattern, q)), "")

    def of(x):
        return x.get("category") or core.category_for(x.get("note", ""), x.get("period"))

    if category:
        found = [x for x in found if of(x) == category]
    on = f" on {category.lower()}" if category else ""
    total = sum(x["amount"] for x in found)
    reply = pick(lang, f"You spent {_money(day, total)}{on} {words}.",
                 f"{words}花了 {_money(day, total)}{'（' + category + '）' if category else ''}。")
    if not category and answers.has(r"\b(most|breakdown|on what|what did)\b|什麼|最多", q) and found:
        by = {}
        for x in found:
            by[of(x)] = by.get(of(x), 0) + x["amount"]
        reply += " " + ", ".join(f"{k} {_money(day, v)}" for k, v in sorted(by.items(), key=lambda i: -i[1])) + "."
    return reply


def attendance(q, data, day, lang, span, name):
    today = date.fromisoformat(day["date"])
    pick = answers.pick
    if not span or (span[1] - span[0]).days > 31:
        return answers.attendance(q if not name or answers.subject_in(q, day) else f"{q} {name}", data, day, lang)
    first, last = span
    if first > today:
        return classes(q, data, day, lang, span, name)
    marks = {"attended": ("attended", "出席"), "skipped": ("skipped", "缺席"), "cancelled": ("not held", "停課"),
             "": ("not marked", "未標記")}
    lines, count = [], dict.fromkeys(marks, 0)
    for offset in range((min(last, today) - first).days + 1):
        on = first + timedelta(days=offset)
        for c in core.day_view(data, on.isoformat())["lessons"]:
            if not name or c["name"] == name:
                count[c["attendance"]] += 1
                lines.append(f"{answers.day_label(on.isoformat(), lang)}: {c['name']} {pick(lang, *marks[c['attendance']])}")
    words = said(first, last, today, lang)
    if len(lines) > 5:
        missed = [line for line in lines if line.endswith((" skipped", " 缺席"))]
        head = pick(lang, f"{words[0].upper() + words[1:]}: {count['skipped']} skipped, {count['attended']} attended, "
                          f"{count['cancelled']} not held, {count['']} not marked.",
                    f"{words}：缺席 {count['skipped']}、出席 {count['attended']}、停課 {count['cancelled']}、未標記 {count['']}。")
        return "\n".join([head] + missed)
    return "\n".join(lines) or pick(lang, f"No {name + ' ' if name else ''}class on the timetable {words}.",
                                    f"{words}課表上沒有{name}課。")


def record(q, data, day, lang, span):
    today = date.fromisoformat(day["date"])
    pick = answers.pick
    first, last = span or (today - timedelta(days=today.weekday()), today)
    if first > today:
        return answers.day_overview(q, day, lang) if first == last else classes(q, data, day, lang, span, "")
    if first == last:
        return answers.day_record(first, data, day, lang)
    start, end = first.isoformat(), min(last, today).isoformat()
    study = sum(x["minutes"] for x in answers.entries(data, "study", start, end))
    sport = sum(x["minutes"] for x in answers.entries(data, "sport", start, end))
    spent = _money(day, sum(x["amount"] for x in answers.entries(data, "expenses", start, end)))
    words = said(first, last, today, lang)
    done = [e["title"] for e in data["events"] if e["type"] == "homework" and start <= (e.get("done_on") or "") <= end]
    reply = pick(lang, f"{words[0].upper() + words[1:]}: {hm(study)} studied, {sport} min of sport, {spent} spent.",
                 f"{words}：讀書 {hm(study)}、運動 {sport} 分鐘、花費 {spent}。")
    if done:
        reply += pick(lang, " Homework finished: ", "完成的作業：") + ", ".join(done) + "."
    return reply


def answer(topic, message, data, day):
    """The reply for a routed question, or None for ordinary chat."""
    lang = answers.language(message)
    today = date.fromisoformat(day["date"])
    name = class_named(message, day["subject_names"])  # never guessed: only a class the message names
    span = dates(message, today)
    if topic == "classes":
        return classes(message, data, day, lang, span, name)
    if topic in ("exams", "homework"):
        return events(message, data, day, lang, span, name, "exam" if topic == "exams" else "homework")
    if topic in ("study", "sport", "spending"):
        return totals(topic, message, data, day, lang, span, name)
    if topic == "money_left":
        return answers.affordable(message, day, lang)
    if topic == "attendance":
        return attendance(message, data, day, lang, span, name)
    if topic == "day_record":
        return record(message, data, day, lang, span)
    return None
