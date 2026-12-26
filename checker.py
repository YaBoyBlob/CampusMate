"""Checks each AI answer against the facts the model was given. A small model can mix up dates and
numbers, claim you missed a class or say it saved something, so an answer that says anything the records
do not support is not shown."""
import re

MONTHS = {name: i for i, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"

# ---------------------------------------------------------------- never claim to have saved anything
CLAIM = re.compile(
    r"\bi(?:'ve| have|'ll| will| can| just| also| now)*\s+(?:(?:just|now|already|also|successfully)\s+)*"
    r"(?:logged|recorded|saved|added|noted|marked|updated|scheduled|created|set up|log|record|save|add|remind|schedule)\b"
    # "Added!" or "Logged 45 minutes", but not "Added together, you spent..."
    r"|^\W*(?:(?:ok|okay|got it|sure|done|great|alright|noted)\W+)?(?:logged|recorded|saved|added)\b"
    r"(?=\s*[.!:,✅]|\s*$|\s+(?:(?:it|that|this|your|the|to)\b|\d))"
    r"|\b(?:it|that|this|your [a-z]+(?: [a-z]+)?)(?:'s| is| has been| was| have been)\s+(?:now\s+|already\s+|successfully\s+)?"
    r"(?:logged|recorded|saved|added)\b"
    r"|\bhas been (?:successfully )?(?:logged|recorded|saved|added)\b"
    r"|已(?:經)?(?:幫你)?(?:記錄|記下|新增|儲存|登記)|幫你(?:記錄|記下|新增|儲存)了|已记录|已经记录", re.I)
NEGATION = re.compile(r"\b(?:not|nothing|never|no)\b|n't\b|沒有|没有|無法|无法", re.I)

# only counts when a class was really marked as skipped
MISSED = re.compile(
    r"\b(?:missed|skipped|missing)\b[^.!?]{0,40}\b(?:class|classes|lessons?|lectures?|sessions?)\b"
    r"|\b(?:class|classes|lectures?|sessions?)\b[^.!?]{0,40}\b(?:missed|skipped)\b"
    r"|\bdid(?:n't| not) attend|\bhaven't attended|\bhave not attended|\battended (?:0|zero|none|no)\b"
    r"|\bno (?:classes|lectures) attended|缺課|缺课|蹺課|翘课|曠課|沒有出席|没有出席|缺席", re.I)
NOT_MISSED = re.compile(r"not (?:been )?marked|unmarked|no record|\b(?:no|not|never|haven't|hasn't)\b[^.!?]{0,40}"
                        r"\b(?:missed|skipped)\b|\b(?:0|zero|no) (?:classes )?(?:marked (?:as )?)?(?:skipped|missed)\b"
                        r"|(?:沒有|没有|未|不)[^。！？]{0,4}(?:缺課|缺课|蹺課|翘课|缺席)|未標記|沒有標記", re.I)
NOT_YET_DUE = re.compile(r"before (?:the |its )?deadline|\bdue (?:today|tomorrow|soon|next|on |in \d)"
                         r"|deadline (?:is|of)\b|截止(?:日期)?前|到期前", re.I)
DUE_WHEN = re.compile(r"\b(?:due|deadline(?: is)?) (today|tomorrow)\b|(今天|明天)(?:到期|截止|要(?:繳|交)(?!出))", re.I)
NOT_STUDIED = re.compile(r"\b(?:not|never|haven't|hasn't|have not)\b[^.!?;]{0,30}\bstudied\b|\bno study time\b"
                         r"|\bzero minutes\b|(?:沒有|還沒|没有|还没)[^。]{0,6}(?:讀|念|读)", re.I)


# "Study 30 minutes of Linear Algebra" is advice the app never gave, even if 30 is some number in the records
RECOMMENDS = re.compile(r"(?:^\W*|[,;:]\s*|\b(?:and|then|should|could|must|try|aim to|please|to|you can|suggest|recommend)\s+)"
                        r"(?:study|spend|review|revise|practi[sc]e|work on|dedicate|allocate|put in)(?:ing)?\b(?! (?:time|total))"
                        r"[^.!?]{0,30}\d|(?:讀|读|念|複習|复习|花)(?![了過过])[^。]{0,8}\d", re.I)


# "you've already completed most of today's goal" when you haven't
GOAL_CLAIM = re.compile(r"(?:\b(?:have|has|already|you)\b|'ve\b)[^.!?]{0,15}\b(?:reached|met|completed|finished|hit|achieved)\b"
                        r"[^.!?]{0,40}\bgoals?\b"
                        r"|(?:已經|已经|你)[^。！？]{0,4}(?:完成|達成|达成)[^。！？]{0,12}(?:目標|目标)", re.I)


# nobody can know this from a study log
# the model cannot tick anything off
TICKED = re.compile(r"\b(?:is|has been|have been) now (?:done|complete[d]?)\b|\b(?:marked|ticked)\b[^.!?]{0,30}\b(?:done|complete[d]?|off)\b"
                    r"|\bnow marked\b", re.I)
PROMISE = re.compile(r"\byou can (?:still |only )?(?:skip|miss) (?:up to )?(?:\d|zero|no|one|two|three)"
                     r"|\byou(?:'ve| have)?(?: already)? (?:studied|prepared|revised) enough\b|\benough to pass\b"
                     r"|\byou(?:'ll| will)(?: definitely| certainly| surely)? pass\b"
                     r"|(?:讀|念|複習|準備)得?(?:已經)?(?:很|足)?夠了|一定(?:會|能)(?:過|及格)", re.I)


def general_knowledge(message):
    """A maths or "what is" question that has nothing to do with the student's records."""
    subject = r"derivative|integral|equation|theorem|matrix|matrices|vector|probability|limit of|factori[sz]e|x\^|\bsolve\b|微分|積分|方程式|矩陣"
    mine = (r"\b(my|exam|test|quiz|homework|class|today|tonight|tomorrow|week|spen[dt]\w*|budget|due|study|studied)\b|"
            r"考試|作業|今天|明天|我的|花")
    return bool(re.search(subject, message, re.I)) and not re.search(mine, message, re.I)


def claims_to_save(sentence):
    return any(not NEGATION.search(sentence[max(0, m.start() - 20):m.end()]) for m in CLAIM.finditer(sentence))


def sentences(value):
    return [s for s in re.split(r"(?<=[.!?])\s+|(?<=[。！？])|\n+", value) if s.strip()]


# ---------------------------------------------------------------- what a text states
ONES = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                  "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
HANZI = {w: n for n, w in enumerate("一二三四五六七八九", 1)} | {"兩": 2, "两": 2}


def hanzi_number(value):
    if "十" in value:
        tens, ones = value.split("十", 1)
        return 10 * HANZI.get(tens, 1) + HANZI.get(ones, 0)
    return HANZI.get(value[-1], 0)


def digits(low):
    """"twelve days" and "兩小時" become "12 days" and "2小時", so they are checked too."""
    low = re.sub(rf"\b({'|'.join(TENS)})(?:[- ]({'|'.join(list(ONES)[1:10])}))?\b",
                 lambda m: str(TENS[m[1]] + ONES.get(m[2] or "zero", 0)), low)
    low = re.sub(rf"\b({'|'.join(ONES)})\b", lambda m: str(ONES[m[1]]), low)
    return re.sub(r"([一二兩两三四五六七八九十]+)(?=\s*(?:天|個?小時|个?小时|分|月|日|號|号))",
                  lambda m: str(hanzi_number(m[1])), low)


def facts_in(value, currency=""):
    """The checkable things a text says: dates, day counts, clock times, durations, money and rooms."""
    low = digits(value.lower())
    dates = {(int(m), int(d)) for _, m, d in re.findall(r"\b(20\d\d)-(\d\d?)-(\d\d?)", low)}
    dates |= {(int(m), int(d)) for m, d in re.findall(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日號号]", low)}
    dates |= {(MONTHS[m], int(d)) for d, m in re.findall(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{MONTH}\b", low)}
    dates |= {(MONTHS[m], int(d)) for m, d in re.findall(rf"\b{MONTH}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", low)}

    days = set()
    for pattern in (r"\bin\s+(\d+)\s+days?\b", r"\b(\d+)\s+days?\s+(?:late|overdue|ago|left|away|until|till|to go|remaining|from now)\b",
                    r"\b(?:by|passed)\s+(\d+)\s+days?\b", r"(\d+)\s*天"):
        days |= {int(n) for n in re.findall(pattern, low)}
    days |= {7 * int(n) for n in re.findall(r"\bin\s+(\d+)\s+weeks?\b", low)}

    times = {f"{int(h):02d}:{m}" for h, m in re.findall(r"(?<![\d:])([01]?\d|2[0-3])[:：]([0-5]\d)(?![\d:])", low)}

    minutes, rest = set(), low
    for pattern, size in ((r"(\d+)\s*(?:h|hrs?|hours?|個?小時|个?小时)\s*(?:and\s+)?(\d+)\s*(?:m|mins?|minutes?|分鐘|分钟|分(?![之數数]))(?![a-z])", None),
                          (r"(\d+(?:\.\d+)?)\s*(?:h|hrs?|hours?|個?小時|个?小时)(?![a-z])", 60),
                          (r"(\d+)\s*(?:m|mins?|minutes?|分鐘|分钟|分(?![之數数]))(?![a-z])", 1)):
        for found in re.findall(pattern, rest):
            minutes.add(int(found[0]) * 60 + int(found[1]) if size is None else round(float(found) * size))
        rest = re.sub(pattern, " ", rest)

    symbol = r"(?:nt\$|hk\$|ntd|usd|\$|£|€|¥|₩|₹|rm(?![a-z])" + (f"|{re.escape(currency.lower())}" if currency else "") + ")"
    amounts = re.findall(rf"{symbol}\s?(\d[\d,]*(?:\.\d+)?)", low)
    amounts += re.findall(r"(\d[\d,]*(?:\.\d+)?)\s?(?:ntd|元|塊|块|dollars?)", low)
    money = {float(a.replace(",", "")) for a in amounts}

    rooms = {"".join(r.split()) for r in re.findall(r"(?:\broom|\brm\.|教室)\s*((?:[a-z]+\s?)?\d+[a-z]?)(?![a-z])", low)}
    return {"dates": dates, "days": days, "times": times, "minutes": minutes, "money": money, "rooms": rooms}


# ---------------------------------------------------------------- the check itself
LABELS = (("dates", "a date"), ("days", "a number of days"), ("times", "a time"), ("money", "an amount of money"),
          ("rooms", "a room"))
OWN_TIME = re.compile(r"\b(?:today|tonight|tomorrow|this week)\b|今天|今晚|明天|本週|這週", re.I)


def unsupported(answer, facts, day, question="", everything=False):
    """What in `answer` the facts do not support. An empty list means it can be shown.
    With everything=True every length of time must be in the facts, not only those about the student's own things."""
    if not answer.strip():
        return ["is empty"]
    currency = day["settings"]["currency"]
    said = facts_in(answer, currency)
    known = facts_in(facts + "\n" + question, currency)
    if re.search(r"\btoday\b", facts, re.I):
        known["days"].add(0)
    if re.search(r"\btomorrow\b", facts, re.I):
        known["days"].add(1)
    problems = [f"states {label} that is not in your records" for key, label in LABELS if said[key] - known[key]]

    # "25-minute sessions" is fine as general advice; "30 minutes of Linear Algebra" has to be real
    homework = day["homework"]["open"]
    problems += wrong_due_days(answer, homework)
    studied = [c["name"].lower() for c in day["subjects"] if c.get("week_minutes")]
    for part in re.split(r"(?<=[.!?。！？])\s*|;|\bbut\b|\bwhile\b|\bhowever\b|\balthough\b|\n", answer.lower()):
        if (NOT_STUDIED.search(part) and not re.search(r"enough|as much|today|tonight|yesterday|last week|今天|昨天|上週", part)
                and any(n in part for n in studied)):
            problems.append("says you haven't studied something you have")
            break
    events = day["events_today"] + day["events_upcoming"]
    own = [name.lower() for name in day["subject_names"]] + [e["title"].lower() for e in homework + events]
    for sentence in sentences(answer):
        about_me = everything or OWN_TIME.search(sentence) or any(name in sentence.lower() for name in own)
        stated = facts_in(sentence, currency)["minutes"]
        goal = day["study"]["goal"]
        advised = {round(goal), max(0, round(goal - day["study"]["minutes"]))}
        if about_me and (stated - known["minutes"] or (not everything and RECOMMENDS.search(sentence) and stated - advised)):
            problems.append("states a length of time that is not in your records")
            break

    done, goal = day["study"]["minutes"], day["study"]["goal"]
    for sentence in sentences(answer):
        claim = GOAL_CLAIM.search(sentence)
        if claim and not NEGATION.search(claim[0]) and done < goal * (0.5 if re.search(r"\bmost\b|大部分", claim[0]) else 1):
            problems.append("says you reached a goal you haven't")
            break

    if any(not NEGATION.search(answer[max(0, m.start() - 20):m.start()]) for m in PROMISE.finditer(answer)):
        problems.append("promises something your records cannot show")

    if not any(card["skipped"] for card in day["subjects"]):
        if any(MISSED.search(s) and not NOT_MISSED.search(s) for s in sentences(answer)):
            problems.append("says a class was missed, but none is marked as skipped")
    if any(claims_to_save(s) or TICKED.search(s) and not NEGATION.search(s) for s in sentences(answer)):
        problems.append("claims to have saved something")
    return problems


def mentions(low, homework):
    """(position, item) wherever a piece of homework is named in an answer."""
    found = []
    for item in homework:
        parts = [w for w in re.findall(r"[a-z\u3400-\u9fff]+", item["title"].lower())]
        if parts and all(w in low for w in parts):
            found += [(m.start(), item) for m in re.finditer(re.escape(parts[-1]), low)]
        if item["subject"] and sum(h["subject"] == item["subject"] for h in homework) == 1:
            found += [(m.start(), item) for m in re.finditer(re.escape(item["subject"].lower()), low)]
    return sorted(found, key=lambda f: f[0])


def wrong_due_days(answer, homework):
    """"due today" about something due tomorrow, or a deadline given to work that is already late.
    Each such phrase belongs to the piece of homework named just before it (or else just after it)."""
    low = answer.lower()
    named = mentions(low, homework)
    problems = []
    for pattern in (DUE_WHEN, NOT_YET_DUE):
        for match in pattern.finditer(low):
            before = [item for at, item in named if at < match.start()]
            following = [item for at, item in named if at >= match.end()]
            if low[match.end():match.end() + 1] == "的":   # 明天截止的X: the work is named after the phrase
                before = []
            item = before[-1] if before else following[0] if following else None
            if not item:
                continue
            if item["days"] < 0:
                problems.append("treats late work as not yet due")
            elif pattern is DUE_WHEN:
                word = match[1] or match[2]
                if item["days"] != (0 if word in ("today", "今天") else 1):
                    problems.append("gets a due day wrong")
    return problems[:1]


def out_of_order(answer, steps):
    """For a rephrased study plan: the first item must be there and the order must be kept."""
    low = answer.lower()

    def place(step):
        name = (step["subject"] or step["title"]) if step["kind"] == "exam" else step["title"]
        name = name.lower()
        if name in low:
            return low.find(name)
        parts = [w for w in re.findall(r"[a-z\u3400-\u9fff]+", name)]
        if parts and all(w in low for w in parts):
            return low.find(parts[-1])
        # a Chinese answer may translate "Lab report" but keep its subject, which stands for it
        subject = step["subject"].lower()
        alone = sum(s["kind"] != "exam" and s["subject"].lower() == subject for s in steps) == 1
        translated = re.search(r"[\u3400-\u9fff]", answer)
        return low.find(subject) if translated and subject and alone and step["kind"] != "exam" else -1

    if not steps:
        return []
    first = place(steps[0])
    if first < 0:
        return ["leaves out the most urgent item"]
    # exam steps name a subject, which earlier homework may mention too, so only homework is compared
    work = [place(s) for s in steps if s["kind"] != "exam"]
    present = [p for p in work if p >= 0]
    if present != sorted(present) or (steps[0]["kind"] == "exam" and any(p < first for p in present)):
        return ["changes the order of the plan"]
    if len(steps) > 1 and steps[1]["kind"] != "exam" and steps[1]["days"] <= 1 and place(steps[1]) < 0:
        return ["leaves out work that is due very soon"]
    return []
