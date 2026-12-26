"""CampusMate core: data storage and every calculation (no UI)."""
import json
import os
import re
import shutil
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

BASE = Path(__file__).parent
DATA_FILE = Path(os.environ.get("CAMPUSMATE_DATA") or BASE / "data.json")
BACKUPS_KEPT = 14
LOCK = threading.Lock()
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
EVENT_TYPES = ("exam", "homework", "event", "birthday")
CATEGORIES = ("Food", "Transport", "Study", "Shopping", "Fun", "Other")
ATTENDANCE = ("attended", "skipped", "cancelled", "")
LOG_KINDS = ("study", "sport", "expenses")

DEFAULT = {
    "settings": {
        "city": "Hong Kong",
        "study_goal_hours": 3,
        "sport_goal_minutes": 30,
        "daily_budget": 100,
        "currency": "$",
        "semester_start": "",  # "YYYY-MM-DD"; attendance is counted from here
        "skip_limit": "",      # classes you may skip per subject; "" = not known
        "model": "qwen3:8b",   # Ollama model used by the AI assistant
    },
    "classes": [],   # {id, name, day(0=Mon), start "HH:MM", end, room, added}
    "events": [],    # {id, title, date, type (EVENT_TYPES), subject, done, done_on (homework)}
    "chat": [],      # [{role: "user"|"assistant", content}] - the AI conversation
    "logs": {},      # "YYYY-MM-DD": {study:[], sport:[], expenses:[], attendance:{class_id: status}}
}


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- storage
def read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (ValueError, OSError):
        return None


def backup_dir():
    return DATA_FILE.parent / "backups"


def recover():
    """data.json is damaged: keep it aside for inspection and use the newest good backup."""
    DATA_FILE.replace(DATA_FILE.with_name(f"data.damaged-{int(time.time())}.json"))
    for path in sorted(backup_dir().glob("data-*.json"), reverse=True):
        data = read_json(path)
        if data is not None:
            shutil.copy(path, DATA_FILE)
            print(f"data.json was damaged; restored {path.name}")
            return data
    print("data.json was damaged and there is no backup; starting empty (old file kept).")
    return {}


def load():
    data = {}
    if DATA_FILE.exists():
        data = read_json(DATA_FILE)
        if data is None:
            data = recover()
    for key, value in DEFAULT.items():
        data.setdefault(key, json.loads(json.dumps(value)))
    for key, value in DEFAULT["settings"].items():
        data["settings"].setdefault(key, value)
    return data


def daily_backup():
    """Before the first change of each day, keep a copy of yesterday's data."""
    target = backup_dir() / f"data-{date.today().isoformat()}.json"
    if target.exists() or not DATA_FILE.exists() or read_json(DATA_FILE) is None:
        return
    target.parent.mkdir(exist_ok=True)
    shutil.copy(DATA_FILE, target)
    for old in sorted(target.parent.glob("data-*.json"))[:-BACKUPS_KEPT]:
        old.unlink()


def save(data):
    daily_backup()
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    for attempt in range(1, 5):
        try:
            tmp.replace(DATA_FILE)
            return
        except PermissionError:  # Windows: an antivirus or sync tool is holding the file for a moment
            time.sleep(0.1 * attempt)
    tmp.replace(DATA_FILE)


def day_log(data, day):
    log = data["logs"].setdefault(day, {})
    log.setdefault("study", [])
    log.setdefault("sport", [])
    log.setdefault("expenses", [])
    log.setdefault("attendance", {})
    return log


def new_id():
    return uuid.uuid4().hex[:8]


# ---------------------------------------------------------------- small helpers
def hm(minutes):
    h, m = divmod(int(minutes), 60)
    return f"{h}h {m}m" if h else f"{m}m"


def when(days):
    """How far away something is, in words."""
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if days < 0:
        return f"{-days} day{'s' if days < -1 else ''} late"
    return f"in {days} days"


def period_for(note, hour):
    note = note.lower()
    if "lunch" in note:
        return "noon"
    if "dinner" in note or "supper" in note:
        return "night"
    if "breakfast" in note:
        return "other"
    if 11 <= hour < 15:
        return "noon"
    return "night" if hour >= 17 else "other"


# ---------------------------------------------------------------- subjects and categories
FILLER = {"introduction", "intro", "to", "of", "and", "the", "a", "an", "class", "course", "lecture",
          "lab", "my", "for", "in", "on", "i", "ii", "iii"}
CATEGORY_WORDS = (
    ("Fun", "movie cinema game ktv karaoke concert party netflix spotify bowling 電影 遊戲"),
    ("Study", "book textbook stationery pen pencil notebook print printing photocopy tuition course 書 文具 影印"),
    ("Transport", "bus mrt metro train hsr taxi uber gas petrol fuel parking youbike bike ticket flight 公車 捷運 火車 高鐵 車票"),
    ("Food", "breakfast lunch dinner supper coffee tea boba snack food meal noodle rice bento drink restaurant "
             "pizza burger ramen sandwich bread fruit 飯 麵 早餐 午餐 晚餐 咖啡 飲料 宵夜"),
    ("Shopping", "clothes shirt shoes jacket gift shampoo toiletries amazon shopee phone 衣服"),
)


def words(value):
    return re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", str(value).lower())


def category_for(note, period="other"):
    tokens = set(words(note))
    for name, keys in CATEGORY_WORDS:
        for key in keys.split():
            if key.isascii():
                if tokens & {key, key + "s", key + "es"}:
                    return name
            elif key in note:
                return name
    return "Food" if period in ("noon", "night") else "Other"


def subject_names(data):
    """The student's subjects: every class name once, A to Z."""
    names = {}
    for c in data["classes"]:
        names.setdefault(c["name"].casefold(), c["name"])
    return sorted(names.values(), key=str.casefold)


def acronyms(name):
    parts = words(name)
    if len(parts) < 2:
        return set()
    return {"".join(p[0] for p in parts), "".join("2" if p == "to" else p[0] for p in parts)}


def match_subject(value, names):
    """The one class that `value` refers to ("calc" -> "Calculus"), or "" when unsure."""
    tokens = words(value)
    if not tokens:
        return ""
    joined = " ".join(tokens)
    plain = {n: " ".join(words(n)) for n in names}
    for name, spelled in plain.items():
        if spelled == joined:
            return name
    def initials(name):  # two letters ("la") only count on their own or written in capitals
        return any(a in tokens and (len(a) > 2 or a == joined or re.search(rf"\b{a.upper()}\b", str(value)))
                   for a in acronyms(name))

    def part_of(name, parts):
        own = [w for w in words(name) if w not in FILLER]
        return any(t not in FILLER and any(w == t or (len(t) >= 4 and w.startswith(t)) for w in own)
                   for t in parts)

    inside = [n for n, spelled in plain.items() if spelled and f" {spelled} " in f" {joined} "]
    if inside:
        best = max(inside, key=len)
        rest = f" {joined} ".replace(f" {plain[best]} ", " ").split()
        others = [n for n in names if plain[n] not in plain[best] and part_of(n, rest)]
        return best if all(plain[n] in plain[best] for n in inside) and not others else ""
    found = [n for n in names if initials(n)] or [n for n in names if part_of(n, tokens)]
    return found[0] if len(found) == 1 else ""


def canonical(subject, names):
    """The class name as written in the timetable ("calc" and "Calc" are the same subject)."""
    return next((n for n in names if n.casefold() == subject.casefold()), subject)


def subject_of(entry, names):
    """The class a study entry belongs to; older entries are matched from their note."""
    return canonical(entry.get("subject") or match_subject(entry.get("note", ""), names), names)


def event_subject(event, names):
    return canonical(event.get("subject") or match_subject(event.get("title", ""), names), names)


# ---------------------------------------------------------------- validation
def num(body, key, minimum=0.0, maximum=1_000_000.0):
    try:
        value = float(body.get(key))
    except (TypeError, ValueError):
        raise ApiError(f"'{key}' must be a number")
    if not minimum <= value <= maximum:
        raise ApiError(f"'{key}' must be between {minimum:g} and {maximum:g}")
    return value


def text(body, key, required=True, limit=80):
    value = str(body.get(key) or "").strip()
    if required and not value:
        raise ApiError(f"'{key}' is required")
    return value[:limit]


def clock(body, key):
    value = str(body.get(key, "")).strip()
    try:
        parsed = time.strptime(value, "%H:%M")
    except ValueError:
        raise ApiError(f"'{key}' must look like 09:30")
    return time.strftime("%H:%M", parsed)  # "9:30" -> "09:30" so times sort correctly


def iso_date(value):
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ApiError("date must look like 2026-11-23")


# ---------------------------------------------------------------- weather
_weather_cache = {}  # city -> (timestamp, result)
RAIN_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}


def sky(code, is_day):
    """An icon and a word for Open-Meteo's weather code, so night is not shown as sunshine."""
    if code == 0:
        return ("☀️", "Clear") if is_day else ("🌙", "Clear night")
    if code in (1, 2):
        return ("🌤️" if is_day else "☁️"), "Partly cloudy"
    for codes, icon, word in (((3,), "☁️", "Cloudy"), ((45, 48), "🌫️", "Fog"),
                              ((51, 53, 55, 56, 57), "🌦️", "Drizzle"), ((61, 63, 65, 66, 67), "🌧️", "Rain"),
                              ((71, 73, 75, 77, 85, 86), "❄️", "Snow"), ((80, 81, 82), "🌧️", "Showers"),
                              ((95, 96, 99), "⛈️", "Thunderstorm")):
        if code in codes:
            return icon, word
    return "🌡️", ""


def http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "CampusMate/0.2"})
    with urllib.request.urlopen(req, timeout=6) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_weather(city):
    cached = _weather_cache.get(city)
    if cached and time.time() - cached[0] < (1800 if cached[1]["ok"] else 60):
        return cached[1]
    try:
        geo = http_json("https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                        + urllib.parse.quote(city))
        if not geo.get("results"):
            return {"ok": False, "error": f"Could not find a place called '{city}'."}
        place = geo["results"][0]
        fc = http_json(
            "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
            "&current=temperature_2m,weather_code,is_day&hourly=precipitation_probability"
            "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
            "&timezone=auto&forecast_days=1" % (place["latitude"], place["longitude"]))
        probs = fc["hourly"]["precipitation_probability"]
        rain_max = fc["daily"]["precipitation_probability_max"][0] or 0
        code = fc["current"].get("weather_code")
        icon, condition = sky(code, fc["current"].get("is_day", 1))
        raining = code in RAIN_CODES
        umbrella = raining or rain_max >= 40
        if raining:
            message = "Bring an umbrella - it's raining now."
        elif umbrella:
            message = f"Bring an umbrella today - {rain_max}% chance of rain."
        else:
            message = f"No umbrella needed ({rain_max}% chance of rain)."
        result = {
            "ok": True,
            "city": place["name"],
            "icon": icon,
            "condition": condition,
            "temp_now": round(fc["current"]["temperature_2m"]),
            "temp_min": round(fc["daily"]["temperature_2m_min"][0]),
            "temp_max": round(fc["daily"]["temperature_2m_max"][0]),
            "rain_max": rain_max,
            "rain_hours": [f"{h:02d}:00" for h, p in enumerate(probs) if p is not None and p >= 50],
            "umbrella": umbrella,
            "message": message,
        }
    except Exception:
        result = {"ok": False, "error": "Weather is unavailable (no internet?)."}
    _weather_cache[city] = (time.time(), result)
    return result


# ---------------------------------------------------------------- events and attendance
def yearly(day, year):
    try:
        return day.replace(year=year)
    except ValueError:  # 29 February
        return date(year, 2, 28)


def event_info(event, names, today=None):
    """An event with its next date, days left and subject."""
    today = today or date.today()
    original = date.fromisoformat(event["date"])
    day = original
    if event["type"] == "birthday":  # birthdays come back every year
        day = yearly(original, today.year)
        if day < today:
            day = yearly(original, today.year + 1)
    return {**event, "days": (day - today).days, "next_date": day.isoformat(),
            "weekday": WEEKDAYS[day.weekday()], "subject": event_subject(event, names)}


def first_day(data, klass):
    """Where counting starts for a class: the semester start, else when it was added."""
    start = data["settings"].get("semester_start") or klass.get("added") or min(data["logs"], default="")
    return date.fromisoformat(start) if start else date.today()


def occurrences(data, klass, since=None):
    """(day, status) for each time this class has been held. Unmarked ones have status ""."""
    today, now = date.today(), datetime.now().strftime("%H:%M")
    marked = {day: log["attendance"][klass["id"]] for day, log in data["logs"].items()
              if klass["id"] in log.get("attendance", {})}
    first = first_day(data, klass)
    day = first + timedelta(days=(klass["day"] - first.weekday()) % 7)
    days = set(marked)
    while day < today or (day == today and klass["start"] <= now):
        days.add(day.isoformat())
        day += timedelta(days=7)
    limit = max(since.isoformat() if since else "", data["settings"].get("semester_start", ""))
    return [(d, marked.get(d, "")) for d in sorted(days) if d >= limit]


def tally(statuses):
    result = {key: statuses.count(key) for key in ("attended", "skipped", "cancelled")}
    result["unmarked"] = statuses.count("")
    result["held"] = result["attended"] + result["skipped"] + result["unmarked"]
    return result


def week_attendance(data):
    monday = date.today() - timedelta(days=date.today().weekday())
    return tally([status for c in data["classes"] for _, status in occurrences(data, c, monday)])


def class_attendance(data):
    """Attendance per subject over the semester (all its weekly slots together)."""
    rows = []
    for name in subject_names(data):
        statuses = [status for c in data["classes"] if c["name"].casefold() == name.casefold()
                    for _, status in occurrences(data, c)]
        rows.append({"name": name, **tally(statuses)})
    return rows


# ---------------------------------------------------------------- subjects overview
def study_by_subject(data, first, last):
    names, totals = subject_names(data), {}
    for day, log in data["logs"].items():
        if first.isoformat() <= day <= last.isoformat():
            for entry in log.get("study", []):
                name = subject_of(entry, names)
                totals[name] = totals.get(name, 0) + entry["minutes"]
    return totals


def subject_cards(data):
    """For each subject: study this week, next exam, open homework, attendance. Most urgent first."""
    today = date.today()
    names = subject_names(data)
    week = study_by_subject(data, today - timedelta(days=today.weekday()), today)
    events = [event_info(e, names, today) for e in data["events"]]
    attendance = {row["name"]: row for row in class_attendance(data)}
    cards = []
    for name in names:
        exams = sorted((e for e in events if e["type"] == "exam" and e["subject"] == name and e["days"] >= 0),
                       key=lambda e: e["days"])
        homework = sorted((e for e in events if e["type"] == "homework" and e["subject"] == name
                           and not e.get("done")), key=lambda e: e["days"])
        cards.append({"name": name, "week_minutes": week.get(name, 0),
                      "exam": {k: exams[0][k] for k in ("title", "days", "next_date", "weekday")} if exams else None,
                      "homework": len(homework), "due": homework[0]["days"] if homework else None,
                      "due_title": homework[0]["title"] if homework else "",
                      **{k: attendance[name][k] for k in ("attended", "skipped", "unmarked", "held")}})

    def urgency(card):
        dates = [card["exam"]["days"] if card["exam"] else 999, 999 if card["due"] is None else card["due"]]
        return min(dates), card["week_minutes"], card["name"].casefold()

    return sorted(cards, key=urgency)


def due_words(title, days):
    if days < 0:
        return f"homework '{title}' is already late: its deadline passed {-days} day{'s' if days < -1 else ''} ago"
    return f"homework '{title}' is due {when(days)}"


def priority(cards):
    """One sentence naming the subject that needs attention now, or ""."""
    for card in cards[:1]:
        exam, due = card["exam"], card["due"]
        if due is not None and due <= 3:
            return f"{card['name']}: {due_words(card['due_title'], due)}"
        if exam and exam["days"] <= 30:
            return (f"{card['name']}: {exam['title']} {when(exam['days'])}, "
                    f"{hm(card['week_minutes'])} studied this week")
    return ""


def subject_note(data, name):
    """Feedback after logging study: "Calculus: 1h this week · final in 12 days"."""
    card = next((c for c in subject_cards(data) if c["name"] == name), None)
    if not card:
        return ""
    bits = [f"{hm(card['week_minutes'])} this week"]
    if card["exam"]:
        bits.append(f"{card['exam']['title']} {when(card['exam']['days'])}")
    if card["homework"]:
        bits.append(f"{card['homework']} homework to do")
    return f"{name}: " + " · ".join(bits)


# ---------------------------------------------------------------- dashboard
def day_entries(data, day, names=None):
    """Study, sport and spending of one day, with subject and category filled in."""
    names = subject_names(data) if names is None else names
    log = data["logs"].get(day, {})
    s = data["settings"]
    study = [{**x, "subject": subject_of(x, names)} for x in log.get("study", [])]
    sport = log.get("sport", [])
    expenses = [{**x, "category": x.get("category") or category_for(x.get("note", ""), x.get("period"))}
                for x in log.get("expenses", [])]
    return {
        "study": {"minutes": sum(x["minutes"] for x in study), "goal": s["study_goal_hours"] * 60,
                  "entries": study},
        "sport": {"minutes": sum(x["minutes"] for x in sport), "goal": s["sport_goal_minutes"],
                  "entries": sport},
        "expenses": {"total": round(sum(x["amount"] for x in expenses), 2), "budget": s["daily_budget"],
                     "entries": expenses},
    }


def dashboard(data, weather=None):
    now = datetime.now()
    today = now.date()
    today_s = today.isoformat()
    now_s = now.strftime("%H:%M")
    s = data["settings"]
    names = subject_names(data)
    log = data["logs"].get(today_s, {})

    # lessons
    lessons = sorted((c for c in data["classes"] if c["day"] == today.weekday()), key=lambda c: c["start"])
    attendance = log.get("attendance", {})
    next_lesson = None
    out_lessons = []
    for c in lessons:
        if c["end"] <= now_s:
            state = "done"
        elif c["start"] <= now_s:
            state = "now"
        else:
            state = "later"
            if next_lesson is None:
                state = "next"
                next_lesson = c["id"]
        out_lessons.append({**c, "state": state, "attendance": attendance.get(c["id"], "")})

    # events: exams however far away, events 90 days, birthdays 7; homework is its own list
    todays, upcoming, to_do, done = [], [], [], []
    for event in data["events"]:
        item = event_info(event, names, today)
        if item["type"] == "homework":
            (done if item.get("done") else to_do).append(item)
            continue
        limit = {"birthday": 7, "event": 90}.get(item["type"])
        if item["days"] == 0:
            todays.append(item)
        elif item["days"] > 0 and (limit is None or item["days"] <= limit):
            upcoming.append(item)
    upcoming.sort(key=lambda e: e["days"])
    to_do.sort(key=lambda e: e["days"])
    done.sort(key=lambda e: e.get("done_on", ""), reverse=True)

    entries = day_entries(data, today_s, names)
    periods = {x.get("period") for x in entries["expenses"]["entries"]}
    entries["expenses"]["ask_noon"] = now_s >= "12:00" and "noon" not in periods
    entries["expenses"]["ask_night"] = now_s >= "20:00" and "night" not in periods

    if weather is None:
        weather = get_weather(s["city"])
    if weather["ok"]:  # hours that have already passed are not worth warning about
        weather = {**weather, "rain_hours": [h for h in weather["rain_hours"] if h[:2] >= now_s[:2]]}
    cards = subject_cards(data)
    tomorrow = (today.weekday() + 1) % 7

    return {
        "date": today_s,
        "weekday": WEEKDAYS[today.weekday()],
        "now": now_s,
        "settings": s,
        "weather": weather,
        "lessons": out_lessons,
        "tomorrow": sorted((c for c in data["classes"] if c["day"] == tomorrow), key=lambda c: c["start"]),
        "timetable": sorted(data["classes"], key=lambda c: (c["day"], c["start"])),
        "events_today": todays,
        "events_upcoming": upcoming,
        "homework": {"open": to_do, "done": done[:8]},
        "subject_names": names,
        "subjects": cards,
        "other_study": study_by_subject(data, today - timedelta(days=today.weekday()), today).get("", 0),
        "priority": priority(cards),
        "attendance_week": week_attendance(data),
        "week": history(data),
        "month": month_totals(data),
        **entries,
    }


# ---------------------------------------------------------------- history and past days
def history(data, days=7):
    """Totals per day for the last `days` days, the period before, breakdowns and the study streak."""
    today = date.today()
    goal = data["settings"]["study_goal_hours"] * 60

    def total(day, kind, key):
        return sum(x[key] for x in data["logs"].get(day.isoformat(), {}).get(kind, []))

    def totals(day):
        return {"study": total(day, "study", "minutes"), "sport": total(day, "sport", "minutes"),
                "spent": round(total(day, "expenses", "amount"), 2)}

    first = today - timedelta(days=days - 1)
    rows = []
    for i in range(days):
        day = first + timedelta(days=i)
        marks = list(data["logs"].get(day.isoformat(), {}).get("attendance", {}).values())
        rows.append({"date": day.isoformat(), "weekday": WEEKDAYS[day.weekday()][:3], **totals(day),
                     "attended": marks.count("attended"), "skipped": marks.count("skipped")})
    before = [totals(first - timedelta(days=i)) for i in range(1, days + 1)]
    previous = {key: round(sum(t[key] for t in before), 2) for key in ("study", "sport", "spent")}

    categories = {}
    for row in rows:
        for x in data["logs"].get(row["date"], {}).get("expenses", []):
            name = x.get("category") or category_for(x.get("note", ""), x.get("period"))
            categories[name] = round(categories.get(name, 0) + x["amount"], 2)

    # an unfinished today does not break the streak
    day = today if total(today, "study", "minutes") >= goal else today - timedelta(days=1)
    streak = 0
    while total(day, "study", "minutes") >= goal:
        streak += 1
        day -= timedelta(days=1)

    def ranked(values):
        return [{"name": name or "Other", "value": value}
                for name, value in sorted(values.items(), key=lambda item: -item[1])]

    return {"days": rows, "previous": previous, "streak": streak,
            "subjects": ranked(study_by_subject(data, first, today)), "categories": ranked(categories)}


def month_totals(data):
    """This calendar month so far, for "how much did I spend this month?"."""
    today = date.today()
    month = history(data, today.day)
    sums = {key: round(sum(row[key] for row in month["days"]), 2) for key in ("study", "sport", "spent")}
    return {"name": today.strftime("%B"), **sums, "categories": month["categories"]}


def history_view(data, days):
    return {**history(data, days), "attendance": class_attendance(data)}


def day_view(data, day):
    """Everything recorded on one day, so it can be checked and corrected."""
    day = iso_date(day)
    weekday = date.fromisoformat(day).weekday()
    marks = data["logs"].get(day, {}).get("attendance", {})
    lessons = [{**c, "attendance": marks.get(c["id"], "")}
               for c in sorted(data["classes"], key=lambda c: c["start"])
               if c["day"] == weekday or c["id"] in marks]
    return {"date": day, "weekday": WEEKDAYS[weekday], "lessons": lessons, **day_entries(data, day)}


def week_grid(data):
    """The timetable laid out as a grid; overlapping classes share the column side by side."""
    def mins(value):
        return int(value[:2]) * 60 + int(value[3:])

    classes = sorted(data["classes"], key=lambda c: (c["start"], c["end"]))
    shown = [d for d in range(7) if d < 5 or any(c["day"] == d for c in classes)]
    start = min([mins(c["start"]) // 60 for c in classes] + [8])
    end = max([-(-mins(c["end"]) // 60) for c in classes] + [18])
    days, clashes = [], []
    for d in shown:
        items, cluster, until = [], [], ""

        def place():
            lanes = []  # end time of the last class in each lane
            for c in cluster:
                lane = next((i for i, busy in enumerate(lanes) if busy <= c["start"]), len(lanes))
                lanes[lane:lane + 1] = [c["end"]]
                items.append({**c, "lane": lane, "clash": len(cluster) > 1})
            for item in items[len(items) - len(cluster):]:
                item["lanes"] = len(lanes)

        for c in (c for c in classes if c["day"] == d):
            if cluster and c["start"] >= until:
                place()
                cluster, until = [], ""
            clashes += [f"{WEEKDAYS[d]}: {other['name']} overlaps {c['name']}"
                        for other in cluster if other["end"] > c["start"]]
            cluster.append(c)
            until = max(until, c["end"])
        if cluster:
            place()
        days.append({"day": d, "name": WEEKDAYS[d][:3], "items": items})
    return {"start": start, "end": end, "days": days, "clashes": clashes}


def calendar_view(data, view, day):
    """The week or month around `day`: what is on each date and how each class went."""
    chosen = date.fromisoformat(iso_date(day))
    if view == "month":
        first, last = chosen.replace(day=1), (chosen.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    else:
        first = chosen - timedelta(days=chosen.weekday())
        last = first + timedelta(days=6)
    start, end = first - timedelta(days=first.weekday()), last + timedelta(days=6 - last.weekday())
    today, now = date.today(), datetime.now().strftime("%H:%M")
    names = subject_names(data)
    semester = data["settings"].get("semester_start", "")
    classes = [(c, first_day(data, c)) for c in sorted(data["classes"], key=lambda c: (c["start"], c["end"]))]
    days, counted = [], []
    for offset in range((end - start).days + 1):
        current = start + timedelta(days=offset)
        key, inside = current.isoformat(), first <= current <= last
        log = data["logs"].get(key, {})
        lessons = []
        for c, since in classes:
            status = log.get("attendance", {}).get(c["id"], "")
            # as in the attendance totals: not before the semester or the class began, unless marked
            if semester and key < semester or not status and (c["day"] != current.weekday() or current < since):
                continue
            held = current < today or current == today and c["start"] <= now
            lessons.append({**c, "attendance": status, "held": held})
            if inside and (held or status):
                counted.append(status)
        events = []
        for event in data["events"]:
            original = date.fromisoformat(event["date"])
            on = original
            if event["type"] == "birthday" and current.year >= original.year:
                on = yearly(original, current.year)
            if on == current:
                events.append({**event_info(event, names, today), "next_date": key, "days": (current - today).days})
        entries = day_entries(data, key, names)
        days.append({"date": key, "day": current.day, "inside": inside, "classes": lessons, "events": events,
                     "study": entries["study"]["minutes"], "sport": entries["sport"]["minutes"],
                     "spent": entries["expenses"]["total"]})
    return {"view": view, "date": chosen.isoformat(), "today": today.isoformat(), "days": days,
            "attendance": tally(counted)}


# ---------------------------------------------------------------- mutations
def set_settings(data, body):
    s = data["settings"]
    if "city" in body:
        s["city"] = text(body, "city", limit=60)
    if "currency" in body:
        s["currency"] = text(body, "currency", limit=4)
    if "study_goal_hours" in body:
        s["study_goal_hours"] = num(body, "study_goal_hours", 0.5, 16)
    if "sport_goal_minutes" in body:
        s["sport_goal_minutes"] = num(body, "sport_goal_minutes", 5, 600)
    if "daily_budget" in body:
        s["daily_budget"] = num(body, "daily_budget", 0)
    if "semester_start" in body:
        s["semester_start"] = iso_date(body["semester_start"]) if body["semester_start"] else ""
    if "skip_limit" in body:
        s["skip_limit"] = "" if body["skip_limit"] in ("", None) else int(num(body, "skip_limit", 0, 99))
    return s


def mark_all_attended(data):
    """Mark every finished class that has no mark yet as attended. Undo puts them back."""
    today, now = date.today().isoformat(), datetime.now().strftime("%H:%M")
    marked = []
    for klass in data["classes"]:
        for day, status in occurrences(data, klass):
            if not status and (day < today or klass["end"] <= now):
                day_log(data, day)["attendance"][klass["id"]] = "attended"
                marked.append((day, klass["id"]))
    if marked:
        _trash.append(("marks", "", 0, marked))
        del _trash[:-20]
    return len(marked)


def add_class(data, body):
    day = int(num(body, "day", 0, 6))
    start, end = clock(body, "start"), clock(body, "end")
    if end <= start:
        raise ApiError("End time must be after start time")
    item = {"id": new_id(), "name": text(body, "name"), "day": day, "start": start, "end": end,
            "room": text(body, "room", False, 40), "added": body.get("added") or date.today().isoformat()}
    data["classes"].append(item)
    return item


def add_many(data, key, add, body):
    """Several at once (from the chat), all or none. One undo removes them."""
    rows = body.get(key)
    if not isinstance(rows, list) or not 0 < len(rows) <= 40 or not all(isinstance(r, dict) for r in rows):
        raise ApiError("Nothing to add")
    before = len(data[key])
    try:
        for row in rows:
            add(data, {**row, "added": None, "done": False})
    except ApiError:
        del data[key][before:]
        raise
    _trash.append(("added", key, 0, [c["id"] for c in data[key][before:]]))
    del _trash[:-20]
    return len(rows)


def add_classes(data, body):
    return add_many(data, "classes", add_class, body)


def add_events(data, body):
    return add_many(data, "events", add_event, body)


def add_logs(data, body):
    """Study, sport and spending read from one chat message, all or none."""
    rows = body.get("logs")
    if not isinstance(rows, list) or not 0 < len(rows) <= 20 or not all(isinstance(r, dict) for r in rows):
        raise ApiError("Nothing to add")
    added = []
    try:
        for row in rows:
            kind, day = row.get("type") or row.get("kind"), row.get("date") or date.today().isoformat()
            if kind not in LOG_KINDS:
                raise ApiError("Unknown log type")
            what = str(row.get("what", "")).strip()
            fields = {"date": day, "minutes": row.get("number"), "amount": row.get("number"), "note": what}
            if kind == "study":
                subject = match_subject(what, subject_names(data))
                fields.update(subject=subject, note="" if subject and len(words(what)) <= len(words(subject)) else what)
            elif kind == "sport":
                fields["activity"] = what[:1].upper() + what[1:]
            added.append((day, kind, add_log(data, kind, fields)["id"]))
    except ApiError:
        remove_logs(data, added)
        raise
    _trash.append(("logged", "", 0, added))
    del _trash[:-20]
    return len(added)


def remove_logs(data, added):
    for day, kind, item_id in added:
        entries = day_log(data, day)[kind]
        entries[:] = [x for x in entries if x["id"] != item_id]


def apply_rows(data, body):
    """Everything on a checked list from the chat: all or none, and one undo takes it all back."""
    rows = body.get("rows")
    if not isinstance(rows, list) or not 0 < len(rows) <= 40 or not all(isinstance(r, dict) for r in rows):
        raise ApiError("Nothing to add")
    done = []
    try:
        for row in rows:
            kind = row.get("type") or row.get("kind")
            if kind == "change":
                old = dict(data["classes"][find(data["classes"], row.get("id"))])
                edit(data, "classes", old["id"], {k: row[k] for k in ("day", "start", "end", "room") if k in row})
                done.append(("changed", "", 0, old))
                continue
            if kind == "class":
                add_classes(data, {"classes": [row]})
            elif kind in ("exam", "homework", "birthday", "event"):
                add_events(data, {"events": [{**row, "type": kind}]})
            else:
                add_logs(data, {"logs": [{**row, "type": kind}]})
            done.append(_trash.pop())
    except ApiError:
        for entry in reversed(done):
            _trash.append(entry)
            undo(data)
        raise
    _trash.append(("group", "", 0, done))
    del _trash[:-20]
    return len(done)


def add_event(data, body):
    kind = body.get("type")
    if kind not in EVENT_TYPES:
        raise ApiError("type must be 'exam', 'homework', 'event' or 'birthday'")
    item = {"id": new_id(), "title": text(body, "title"), "date": iso_date(body.get("date")),
            "type": kind, "subject": text(body, "subject", False, 80)}
    if kind == "homework":
        item["done"] = body.get("done") in (True, "true")
        item["done_on"] = (body.get("done_on") or date.today().isoformat()) if item["done"] else ""
    data["events"].append(item)
    return item


def add_log(data, kind, body):
    day = iso_date(body.get("date") or date.today().isoformat())
    if day > date.today().isoformat():
        raise ApiError("You can't log a day that hasn't happened yet")
    log = day_log(data, day)
    if kind == "study":
        item = {"id": new_id(), "minutes": int(num(body, "minutes", 1, 1440)),
                "subject": text(body, "subject", False, 80), "note": text(body, "note", False)}
        log["study"].append(item)
    elif kind == "sport":
        item = {"id": new_id(), "minutes": int(num(body, "minutes", 1, 1440)),
                "activity": text(body, "activity", False, 40)}
        log["sport"].append(item)
    elif kind == "expenses":
        note = text(body, "note", False)
        period = body.get("period") or period_for(note, datetime.now().hour)
        if period not in ("noon", "night", "other"):
            raise ApiError("period must be noon, night or other")
        category = body.get("category") or category_for(note, period)
        if category not in CATEGORIES:
            raise ApiError("Unknown category")
        item = {"id": new_id(), "period": period, "amount": round(num(body, "amount", 0), 2),
                "category": category, "note": note}
        log["expenses"].append(item)
    elif kind == "attendance":
        class_id, status = body.get("class_id"), body.get("status", "")
        if not any(c["id"] == class_id for c in data["classes"]):
            raise ApiError("Unknown class", 404)
        if status not in ATTENDANCE:
            raise ApiError("status must be attended, skipped, cancelled or empty")
        if status:
            log["attendance"][class_id] = status
        else:
            log["attendance"].pop(class_id, None)
        item = {"class_id": class_id, "status": status}
    else:
        raise ApiError("Unknown log type", 404)
    return item


# ---------------------------------------------------------------- edit, delete, undo
_trash = []  # (kind, day, position, item) of recently deleted things, newest last


def items_of(data, kind, day=None):
    if kind in ("classes", "events"):
        return data[kind]
    if kind in LOG_KINDS:
        return day_log(data, iso_date(day or date.today().isoformat()))[kind]
    raise ApiError("Unknown type", 404)


def find(items, item_id):
    for i, item in enumerate(items):
        if item["id"] == item_id:
            return i
    raise ApiError("Not found", 404)


def delete_by_id(items, item_id):
    del items[find(items, item_id)]


def remove(data, kind, item_id, day=None):
    day = day or date.today().isoformat()
    items = items_of(data, kind, day)
    i = find(items, item_id)
    _trash.append((kind, day, i, items.pop(i)))
    del _trash[:-20]


def undo(data):
    if not _trash:
        raise ApiError("Nothing to undo")
    kind, day, i, item = _trash.pop()
    if kind == "group":
        for entry in reversed(item):
            _trash.append(entry)
            undo(data)
        return {"group": len(item)}
    if kind == "changed":
        data["classes"][find(data["classes"], item["id"])] = item
        return item
    if kind == "logged":
        remove_logs(data, item)
        return {"logged": len(item)}
    if kind == "added":
        data[day][:] = [x for x in data[day] if x["id"] not in item]
        return {"added": len(item)}
    if kind == "marks":
        for marked_day, class_id in item:
            day_log(data, marked_day)["attendance"].pop(class_id, None)
        return {"marks": len(item)}
    items_of(data, kind, day).insert(i, item)
    return item


def rename_subject(data, old, new):
    """A renamed class takes its study time, homework and exams with it."""
    if old.casefold() == new.casefold() or any(c["name"].casefold() == old.casefold() for c in data["classes"]):
        return
    entries = [x for log in data["logs"].values() for x in log.get("study", [])]
    for item in entries + data["events"]:
        if item.get("subject", "").casefold() == old.casefold():
            item["subject"] = new


def edit(data, kind, item_id, body, day=None):
    """Replace one entry, validating it exactly like a new one. A log can also move to another day."""
    day = day or date.today().isoformat()
    items = items_of(data, kind, day)
    i = find(items, item_id)
    old = items[i]
    merged = {**old, **body}
    if kind == "classes" and not old.get("added"):  # keep counting attendance from where it did
        merged["added"] = first_day(data, old).isoformat()
    if kind in LOG_KINDS:
        merged["date"] = body.get("date") or day
    scratch = {"classes": [], "events": [], "logs": {}}
    if kind == "classes":
        item = add_class(scratch, merged)
    elif kind == "events":
        item = add_event(scratch, merged)
    else:
        item = add_log(scratch, kind, merged)
    item["id"] = item_id
    if kind in LOG_KINDS and merged["date"] != day:
        del items[i]
        day_log(data, merged["date"])[kind].append(item)
    else:
        items[i] = item
    if kind == "classes":
        rename_subject(data, old["name"], item["name"])
    return item


def overlap_warning(data, item):
    for c in data["classes"]:
        if c["id"] != item["id"] and c["day"] == item["day"] and c["start"] < item["end"] and item["start"] < c["end"]:
            return f"Note: this overlaps {c['name']} ({c['start']}-{c['end']})."
    return ""
