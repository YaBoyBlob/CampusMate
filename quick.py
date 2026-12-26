"""Quick logging: turn "studied calc 45 min" or "spent 80 on lunch and 50 on dinner" into log entries.
Plain pattern matching, so it is instant, predictable and works without the AI.
It only saves what it is sure about; otherwise it says why, or leaves the message to the AI."""
import re
from datetime import datetime, timedelta

import core

UNIT = r"(?:hours?|hrs?|h|minutes?|mins?|m)\b"
# a length of time, always with its unit
TIME = (r"(?P<duration>\d+(?:\.\d+)?\s*(?:hours?|hrs?|h)(?:\s*(?:and\s+)?\d+\s*(?:minutes?|mins?|m))?\b"
        r"|\d+\s*(?:minutes?|mins?|m)\b|an? hour and a half|half an hour|an hour)")
START = r"^(?:i\s+)?(?:(?:have|just|also)\s+)*"
STUDIED = r"(?:studied|study|revised|revise|reviewed)"
ACTIVITY = (r"(?P<activity>ran|running|run|jogged|jogging|jog|swam|swimming|swim|walked|walking|walk|cycled|cycling|"
            r"biked|biking|bike|hiked|hiking|hike|gym|workout|worked out|exercised|exercise|sports|sport|yoga|basketball|badminton|"
            r"tennis|football|soccer|volleyball|played [a-z]+(?: [a-z]+)?)")

# minutes without a unit are only accepted right after the verb or "for" ("studied 45", not "chapter 5")
STUDY = [re.compile(p, re.I) for p in (
    rf"{START}{STUDIED}\s+(?:(?P<before>.+?)\s+)??(?:for\s+)?{TIME}(?:\s+(?:of\s+|on\s+)?(?P<note>.+))?$",
    rf"{START}{STUDIED}\s+(?:(?P<before>.+?)\s+for\s+|for\s+)?(?P<bare>\d+)$",
    rf"{START}(?:did\s+)?{TIME}\s+(?:of\s+)?(?:studying|study|revision|revising)(?:\s+(?:of\s+|on\s+|for\s+)?(?P<note>.+))?$",
    rf"{START}spent\s+{TIME}\s+(?:studying|revising|on\s+studying)(?:\s+(?P<note>.+))?$",
)]
# "spent 3 hours on the lab report": time, not money
ON_TASK = [re.compile(p, re.I) for p in (
    rf"{START}spent\s+{TIME}\s+on\s+(?:the\s+|my\s+)?(?P<note>(?:[a-z]+\s+)?(?:report|essay|assignment|homework|project|problem set)(?:\s+\d+)?)$",
    rf"{START}worked\s+on\s+(?:the\s+|my\s+)?(?P<note>(?:[a-z]+\s+)?(?:report|essay|assignment|homework|project|problem set)(?:\s+\d+)?)\s+for\s+{TIME}$",
)]
STUDY += ON_TASK
# "calculus 45 min" and "spent 1 hour on calc": only when the words name one of the student's classes
SUBJECT_FIRST = [re.compile(p, re.I) for p in (
    rf"^(?P<note>(?:[a-z0-9]+\s+){{0,3}}[a-z0-9]+)\s+(?:for\s+)?{TIME}$",
    rf"{START}spent\s+{TIME}\s+on\s+(?P<note>.+)$",
    rf"{START}(?:(?:finished|did|done)\s+)?{TIME}\s+(?:of|on)\s+(?P<note>.+)$",
)]
NOT_A_SUBJECT = re.compile(r"\b(will|should|need|want|plan|going|have|must|might|can|maybe|only|not)\b", re.I)
SPORT = [re.compile(p, re.I) for p in (
    rf"{START}(?:(?:went\s+(?:to\s+the\s+|to\s+|for\s+(?:an?\s+)?)?|did\s+|had\s+))?{ACTIVITY}"
    rf"(?:\s+session)?(?:\s+with\s+(?:my\s+)?[a-z]+)?\s+(?:for\s+)?(?:{TIME}|(?P<bare>\d+))$",
    rf"{START}(?:(?:went\s+for|did|had)\s+)?(?:an?\s+)?{TIME}\s+(?:of\s+)?{ACTIVITY}(?:\s+session)?$",
)]
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WHEN = re.compile(r"\b(?:(?P<before>(?:the\s+)?day before yesterday)|(?P<yesterday>yesterday|last night)"
                  r"|(?P<today>today|tonight|this (?:morning|afternoon|evening))"
                  r"|(?P<future>tomorrow|next (?:week|month))|(?P<ago>\d+) days? ago"
                  r"|(?P<vague>last (?:week|month))"
                  r"|(?:on\s+)?(?P<date>\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
                  r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?"
                  r"|(?<![\d/])\d{1,2}/\d{1,2}(?![\d/])|\d{1,2}月\d{1,2}[日號号])"
                  rf"|(?:(?P<rel>on|last|this|next)\s+)?(?P<weekday>{'|'.join(DAYS)}))\b(?!['’])", re.I)
# a weekday or "tomorrow" after one of these is about the topic ("for my exam on friday"), not the log
PURPOSE = re.compile(r"\b(?:for|before|until|till|due|exam|test|quiz|midterm|final|assignment|homework|"
                     r"deadline|presentation)\b", re.I)
SPLIT = re.compile(r"\s*(?:,(?!\d{3}\b)|;|\band then\b|\band\b|\bthen\b|\bbut\b|\bplus\b)\s*", re.I)
CHATTER = re.compile(r"^(?:(?:i|so|now|and|it|that|still)\s+)?(?:am|i'm|im|was|feel|feeling|felt|so|very|really|it|"
                     r"that|now|still|will|gonna|need|want|should|have to|went to (?:bed|sleep)|slept|can't|cannot)\b", re.I)

QUESTION = re.compile(r"^(?:how|what|when|where|why|who|which|is|am|are|can|could|should|will|would|do|does)\b|"
                      r"^did (?:i|you|we|my)\b", re.I)
REPORT_TIME = re.compile(rf"{START}(?:studied|revised|reviewed|ran|jogged|swam|walked|cycled|hiked|exercised|"
                         r"worked out|played|did (?:some |a )?(?:yoga|workout|exercise|revision|studying)|"
                         r"went (?:to the gym|for (?:a|an) (?:run|walk|swim|jog|ride|hike)))\b.*?"
                         rf"(?:\d+(?:\.\d+)?\s*{UNIT}|\ban hour\b)", re.I)
REPORT_MONEY = re.compile(rf"{START}(?:spent|paid|bought)\b(?!.*\b\d+(?:\.\d+)?\s*{UNIT}).*"
                          r"(?:[$£€¥₩₹]\s*\d|\d+\s*(?:dollars?|bucks|ntd|nt|yuan)\b|\bfor \d+|(?:spent|paid) \d)", re.I)
SAVE_REQUEST = re.compile(r"^(?:(?:can|could|would) you |please |pls )*(?:log|record|save|add|mark|note down|"
                          r"remind me|set (?:a )?reminder)\b(?=.*\b(?:it|that|this|homework|hw|assignment|exam|test|"
                          r"quiz|event|class|reminder|attendance|attended|skipped|stud\w*|expense|spend\w*|sport|"
                          r"minutes?|mins?|hours?|\d+)\b)", re.I)
# "studied chapter 5": the number is part of the topic, so it is not a length of time
NUMBERED = re.compile(r"(?:^|\s)(?:chapter|ch|unit|lecture|lec|week|page|pages|p|exercise|ex|problem|question|q|part|"
                      r"section|topic|module|lab|hw|homework|assignment|quiz|test|exam|midterm|final|number|no|#)\.?\s*\d+$", re.I)


class Future(Exception):
    """The sentence is about a day that has not happened yet."""


class Vague(Exception):
    """"last week" is not a day something can be saved to."""


def written_date(words, today):
    """"20 dec", "Dec 20", "12/20" or "12月20日" as a date; "future" if it hasn't come; None if it is no date."""
    months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    numbers = re.findall(r"\d+", words)
    name = re.search("|".join(months), words.lower())
    try:
        month, day = (months.index(name.group()) + 1, int(numbers[0])) if name else (int(numbers[0]), int(numbers[1]))
        if month > 12:  # 20/12
            month, day = day, month
        on = today.replace(month=month, day=day)
    except (ValueError, IndexError):
        return None
    if (on - today).days > 30:
        on = on.replace(year=today.year - 1)
    return "future" if on > today else on


class MixedDays(Exception):
    """Several days are mentioned and it is unclear which part belongs to which."""


def minutes(text):
    """'45' -> 45, '1.5 hours' -> 90, '1h 30m' -> 90, 'half an hour' -> 30."""
    text = text.strip().lower()
    words = {"an hour": 60, "a hour": 60, "half an hour": 30, "an hour and a half": 90, "a hour and a half": 90}
    if text in words:
        return words[text]
    if text.isdigit():
        return int(text)
    hours = re.search(r"(\d+(?:\.\d+)?)\s*h", text)
    mins = re.search(r"(\d+)\s*m", text)
    return round(float(hours.group(1)) * 60 if hours else 0) + (int(mins.group(1)) if mins else 0)


def length(match):
    """Minutes from a match; a bare number under 5 is too doubtful to save."""
    found = match.groupdict()
    if found.get("duration"):
        return minutes(found["duration"])
    bare = int(found.get("bare") or 0)
    return bare if 5 <= bare <= 1440 else 0


def spend_patterns(currency):
    symbol = "(?:" + "|".join([re.escape(currency)] if currency else []) + r"|nt\$|hk\$|ntd|usd|gbp|eur|rm|[$£€¥₩₹])"
    money = (rf"(?:{symbol}\s*)?(?P<amount>\d{{1,3}}(?:,\d{{3}})+(?:\.\d{{1,2}})?|\d+(?:\.\d{{1,2}})?)"
             rf"(?:\s*(?:{symbol}|dollars?|bucks|pounds?|euros?|yuan))?")
    return [re.compile(p, re.I) for p in (
        rf"{START}(?:spent|spend|paid|used)\s+{money}(?:\s+(?:on|for|at)\s+(?P<note>.+))?$",
        rf"{START}bought\s+(?P<note>.+?)\s+for\s+{money}$",
        # "bought headphones 500", without "for"; a small number is more likely part of the name
        rf"{START}(?:bought|paid)\s+(?P<note>(?!.*\b(?:min|mins|minutes?|hours?)\b).*?[a-z].*?)\s+(?=\D*\d{{2}}){money}$",
        r"^(?P<note>(?:[a-z]+ )?(?:tea|milk|juice|burger|noodles|rice|sandwich|snacks?|bento|drink))\s+"
        rf"(?=\D*\d{{2}}){money}$",
        rf"{START}(?P<had>had|got)\s+(?P<note>.+?)\s+for\s+{money}$",
        rf"{START}(?:took|rode)\s+(?:the\s+|an?\s+)?(?P<note>mrt|bus|train|taxi|uber)\s+(?=\D*\d{{2}}){money}$",
        rf"^(?P<note>breakfast|lunch|dinner|supper|coffee|bus|mrt|taxi)\s+(?:(?:was|cost)\s+)?{money}$",
    )]


def one(text, hour, currency, subjects):
    """Parse a single clause into (kind, fields), or None."""
    for pattern in SPORT:
        match = pattern.match(text)
        if match and length(match):
            return "sport", {"minutes": length(match), "activity": re.sub(r"^played ", "", match["activity"], flags=re.I).capitalize()}
    for pattern in STUDY:
        match = pattern.match(text)
        if match and length(match):
            found = match.groupdict()
            note = found.get("before") or found.get("note") or ""
            if re.search(r"\b(and|then)\b.*\d", note) or re.search(TIME, note, re.I):  # a second length of time
                return None
            return "study", {"minutes": length(match), "note": note}
    for pattern in SUBJECT_FIRST:
        match = pattern.match(text)
        if match and not NOT_A_SUBJECT.search(match["note"]) and core.match_subject(match["note"], subjects):
            return "study", {"minutes": length(match), "note": match["note"]}
    for pattern in spend_patterns(currency):
        match = pattern.match(text)
        if match:
            note = match["note"] or ""
            if re.search(r"\b(and|then)\b.*\d", note):
                return None
            # "had a meeting for 2" is not money; "had ramen for 120" is
            if match.groupdict().get("had") and core.category_for(note) == "Other":
                continue
            note = re.sub(r"^(?:a|an|the)\s+", "", note, flags=re.I)
            return "expenses", {"amount": match["amount"].replace(",", ""), "note": note,
                                "period": core.period_for(note, hour)}
    return None


def resolve(match, now):
    """The date a day word means, or "future"."""
    today = now.date()
    if match["before"]:
        return today - timedelta(days=2)
    if match["yesterday"]:
        return today - timedelta(days=1)
    if match["today"]:
        return today
    if match["future"]:
        return "future"
    if match["vague"]:
        raise Vague()
    if match["date"]:
        return written_date(match["date"], today)
    if match["ago"]:
        return today - timedelta(days=min(int(match["ago"]), 365))
    weekday, rel = DAYS.index(match["weekday"].lower()), (match["rel"] or "").lower()
    if rel == "next":
        return "future"
    if rel == "this":
        day = today + timedelta(days=weekday - today.weekday())
        return "future" if day > today else day
    back = (today.weekday() - weekday) % 7
    return today - timedelta(days=back or (7 if rel == "last" else 0))


NOT_A_DATE = re.compile(r"\b(?:chapter|ch|unit|page|pages|pp?|exercise|ex|problem|question|q|part|section|lecture|lec|"
                        r"week|lab|hw|homework|sheet|set)\.?\s*$", re.I)


def take_days(clause, now):
    """Split the day words off a clause: (days mentioned, what is left)."""
    days, rest, last = [], [], 0
    for match in WHEN.finditer(clause):
        if match["future"] or match["weekday"] or match["date"] or match["vague"]:
            before = re.sub(rf"(?:for\s+)?{TIME}", " ", clause[:match.start()], flags=re.I)
            if PURPOSE.search(before):
                continue
        if match["date"] and "/" in match["date"] and NOT_A_DATE.search(clause[:match.start()]):
            continue
        days.append(resolve(match, now))
        rest.append(clause[last:match.start()])
        last = match.end()
    rest.append(clause[last:])
    left = " ".join(" ".join(rest).split()).strip(" ,")
    return days, re.sub(r"\s+(?:on|for|at)$", "", left)


EACH = re.compile(rf"{START}{STUDIED}\s+(?P<names>.+?)\s+(?:for\s+)?{TIME}\s+each$", re.I)


def by_clause(text, now, currency, subjects):
    """Parse "X and Y" as separate entries, each with its own day. None if that does not fit."""
    clauses = [c for c in SPLIT.split(text) if c]
    if len(clauses) < 2:
        return None
    found, waiting, verb = [], [], ""
    for clause in clauses:
        days, rest = take_days(clause, now)
        if not rest:  # only a day ("yesterday, ..."): it belongs to what follows
            waiting += days
            continue
        entry = one(rest, now.hour, currency, subjects)
        # ("2 hours", "30 min physics"), but not to "slept 8 hours", which is something else
        if not entry and verb and (verb != "studied" or re.match(TIME, rest, re.I) or core.match_subject(rest, subjects)):
            entry = one(f"{verb} {rest}", now.hour, currency, subjects)
        # "studied calc 2 hours and physics 45"
        bare = re.fullmatch(r"(.+?)\s+(\d+)", rest)
        if not entry and verb == "studied" and bare and core.match_subject(bare[1], subjects) and 5 <= int(bare[2]) <= 600:
            entry = "study", {"minutes": int(bare[2]), "note": bare[1]}
        if not entry:
            if found and CHATTER.match(rest):
                continue
            return None
        days, waiting = waiting + days, []
        if len(set(days)) > 1:
            return None
        found.append((entry, days[0] if days else None))
        verb = {"study": "studied", "expenses": "spent"}.get(entry[0]) or entry[1]["activity"].lower()
    if waiting and found and found[-1][1] is None:  # "..., yesterday"
        found[-1] = (found[-1][0], waiting[0])
    return found or None


def clean(message):
    """Tidy a message, and write "1h30" and "1 hour and a half" the way the patterns read them."""
    text = " ".join(message.split()).rstrip(".!。！")
    text = re.sub(r"\b(\d+)\s*(?:hours?|hrs?|h)\s+and\s+a\s+half\b|\b(\d+)\s+and\s+a\s+half\s+(?:hours?|hrs?)\b",
                  lambda m: f"{m[1] or m[2]}.5 hours", text, flags=re.I)
    text = re.sub(r"\ban?\s+hour\s+and\s+a\s+half\b", "1.5 hours", text, flags=re.I)
    words = "one two three four five six seven eight nine ten".split()
    text = re.sub(rf"\b({'|'.join(words)})\b(?=\s+(?:and a half\s+)?(?:hours?|hrs?|minutes?|mins?)\b)",
                  lambda m: str(words.index(m[1].lower()) + 1), text, flags=re.I)
    return re.sub(r"\b(\d{1,2})\s*(?:h|hr)\s?([0-5]\d)\b(?!\s*(?:m|min|mins|minutes?)\b)", r"\1h \2m", text, flags=re.I)


def is_question(text):
    return not text or text.endswith(("?", "？")) or bool(QUESTION.match(text))


def parse(message, now=None, currency="$", subjects=()):
    """Return a list of (kind, fields) for a logging sentence, otherwise None.
    Raises Future or MixedDays when it must not be saved."""
    now = now or datetime.now()
    text = clean(message)
    if is_question(text):
        return None
    found = by_clause(text, now, currency, subjects)
    days, rest = take_days(text, now)
    if each := EACH.match(rest):  # "studied calculus and linear algebra 1 hour each"
        day = days[0] if days else None
        names = [n for n in re.split(r"\s*(?:,|&|\band\b)\s*", each["names"]) if n]
        found = [(("study", {"minutes": minutes(each["duration"]), "note": n}), day) for n in names]
    if found is None:
        days, rest = take_days(text, now)
        entry = one(rest, now.hour, currency, subjects)
        if entry is None:
            return None
        if len(set(days)) > 1:
            raise MixedDays()
        found = [(entry, days[0] if days else None)]
    dates = {day for _, day in found if day is not None}
    if "future" in dates:
        raise Future()
    if len(dates) > 1 and any(day is None for _, day in found):
        raise MixedDays()
    entries = []
    for (kind, fields), day in found:
        day = day or (next(iter(dates)) if dates else None)
        if day and day != now.date():
            fields["date"] = day.isoformat()
        entries.append((kind, fields))
    return entries


def needs_detail(message, subjects=()):
    """What to say about a log that lacks a length of time ("studied chapter 5"), else None."""
    text = clean(message)
    if is_question(text) or len(text.split()) > 6 or re.search(r"\b(until|till)\b", text, re.I) or re.search(
            r"\b(?:and|but|so|feel|felt|tired|because|hard|lot|really|very|too|all)\b", text, re.I):
        return None
    study = re.match(rf"{START}(?:studied|revised|reviewed)\b\s*(.*)$", text, re.I)
    if study and (re.search(r"\d", study[1]) or core.match_subject(study[1], subjects)):
        number = re.search(r"\b(\d+)$", study[1])
        if number and not NUMBERED.search(study[1]):
            if int(number[1]) >= 5:
                return f'add a unit, like "{text} min".'
            return f'did you mean {number[1]} hours? Type "{text} hours".'
        return f'how long did you study? Try "{text} for 30 min".'
    sport = re.match(rf"{START}(ran|jogged|swam|walked|cycled|hiked)\b.*\d", text, re.I)
    if sport and not re.search(rf"\d+\s*{UNIT}", text, re.I):
        return f'how long did it take? Try "{sport[1].lower()} 30 min".'
    return None


def unreadable_report(message):
    """True for reports with a time or amount that parse() could not read, so nobody thinks they were saved."""
    text = clean(message)
    return not is_question(text) and bool(REPORT_TIME.match(text) or REPORT_MONEY.match(text))


# words that show a sentence with a length of time is a request or a plan, not something that was done
NOT_DONE = re.compile(r"\b(?:help|plan|give|make|tell|show|explain|remind|should|can|could|would|will|need|want|have|"
                      r"going|gonna|free|left|tomorrow|next|how|what|when|if|in)\b|'(?:ll|ve|d)\b", re.I)


def unsaved_activity(message):
    """True for a short "read 30 min" that fits no kind of log, so it is not left to the AI to answer."""
    text = clean(message)
    return (not is_question(text) and len(text.split()) <= 12 and not NOT_DONE.search(text)
            and bool(re.search(TIME, text, re.I)))


def wants_save(message):
    """True for "add this to my homework" - something chat cannot do."""
    text = clean(message)
    return bool(SAVE_REQUEST.match(text)) and not re.search(r"\b(?:what|when|which|how|where|why)\b", text, re.I)


def mentions_activity(message):
    """True if the message reports an amount of something done, so the reply must say nothing was saved."""
    text = clean(message)
    return not is_question(text) and bool(re.search(r"\d|\ban hour\b", text, re.I)) and bool(re.search(
        r"\b(?:studied|revised|ran|jogged|swam|walked|cycled|exercised|worked out|paid|bought)\b"
        rf"|\bspent\b(?!\s+\d+(?:\.\d+)?\s*{UNIT})"
        r"|\b(?:finished|completed|did)\b.*\d", text, re.I))


def describe(kind, item, currency):
    """A short description of a saved entry."""
    if kind == "expenses":
        return f"{currency}{item['amount']:g}" + (f" for {item['note']}" if item["note"] else "")
    if kind == "sport":
        return f"{item['minutes']} min of {item.get('activity') or 'sport'}"
    label = " - ".join(x for x in (item.get("subject"), item.get("note")) if x)
    return f"{item['minutes']} min of study" + (f" ({label})" if label else "")
