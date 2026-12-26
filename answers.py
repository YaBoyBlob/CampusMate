"""What CampusMate answers by itself: look-ups, the study order and the home page remark.
These come straight from the student's records, so nothing here is guessed.
Anything it does not recognise goes to the AI, whose reply is then checked (see checker.py)."""
import re
from datetime import date, datetime, timedelta

import core
import quick
from core import hm

CHINESE = re.compile(r"[\u3400-\u9fff]")
ZH_DAYS = "一二三四五六日"

# ---------------------------------------------------------------- what kind of question is it
PLAN = (r"\bwhat (should|do|can) i (study|do|work on|focus on|revise|prioriti[sz]e|tackle|finish)\b"
        r"|\bwhat to (study|work on|revise|do (now|first|today|tonight))\b|\bwhere (should|do) i start\b"
        r"|\b(study|revision) plan\b|\bplan (my )?(study|studying|evening|day|week|tonight)\b"
        r"|\bwhat('s| is) (the )?(most )?(urgent|important)\b"
        r"|(該|应该|應該)(先)?(讀|读|念|做|複習|复习)(什麼|什么|哪)|(讀書|读书|複習|复习)(計畫|计划|計劃)|最(重要|緊急|紧急)")
NOT_PLAN = r"\b(stress\w*|feel\w*|tired|sick|eat|food|wear|buy|cook)\b|吃"
# wants advice or an explanation, not a fact
ADVICE = (r"\b(tips?|advice|explain|help me|worried|nervous|stress\w*|anxious|feel(ing)?)\b|\bhow (do|should|can|to)\b"
          r"|\b(should|can|may) i\b|\bis it (a )?(good|bad|ok|okay)\b|可以.{0,6}嗎|應該|应该")
ASKING = (r"[?？]\s*$|^\s*(when|what|which|how|where|do|does|is|are|am|did|have|has|can|will|any|list|show|tell|compare)\b"
          r"|\bnext\b|什麼|什么|幾|几|哪|嗎|吗|多少|多久|下次|下一|有沒有|有没有")
HOW_LONG = r"\bhow (long|much time) (should|do|will|would) (i|it|that|this)\b|要花多久|需要多久"
ENOUGH = r"\b(am|was) i (studying|doing|revising) enough\b|\bstudy(ing)? enough\b|(讀|念|複習)得?夠(嗎|不)"
ATTENDANCE = (r"\battendance\b|\b(miss|missed|skip|skipped)\b.*\b(class\w*|lesson\w*|lecture\w*|most)\b"
              r"|\b(class\w*|lesson\w*|lecture\w*)\b.*\b(miss|missed|skip|skipped)\b|\bdid i (go to|attend)\b"
              r"|缺課|缺课|蹺課|翘课|曠課|出席")
SKIP_LIMIT = (r"\b(how many|can i|could i|may i|am i allowed)\b.*\b(skip|miss)\w*\b|\bskip(ping)? limit\b"
              r"|\bhow many (absences|skips)\b|(可以|能)(再)?(翹|翘|蹺|缺)|缺課上限|缺课上限")
STUDY_TIME = (r"\b(did|have) i (stud(y|ied)|revised?)\b|(有沒有|有没有)(讀書|读书|念書|唸書)|"
              r"\bhow (much|long|many hours)\b.*\b(have i|did i|i have|i've)\b.*\b(stud\w*|revis\w*)\b"
              r"|\bhow (much|long|many hours) (have|did) i (stud\w*|revis\w*)|(讀|读|念|學習|学习|複習|复习)了(多久|多少)")
SPEND = r"\bhow much\b.*\b(spen[dt]\w*|paid|pay)\b|\bwhat did i spend\b|\bmy (spending|expenses)\b|花了多少|花多少錢"
NOT_SPEND = r"\b(should|can|could) i (spend|afford|pay)\b|\bafford\b"
WEEK = (r"\bhow (was|is|has) (my |this )?week\b|\b(summary|summari[sz]e|recap)\b.*\bweek\b|\bweek so far\b"
        r"|(這|这)(週|周|星期)(怎麼樣|怎么样|過得|过得)")
ROOM = (r"\b(which|what) (room|classroom)\b|\bwhere('s| is| are)\b|\broom (for|of|number)\b"
        r"|(哪間|哪间|哪個|哪个)教室|教室在哪|在哪(裡|里)?上(課|课)")
HOMEWORK = r"\b(homework|assignments?|hw|coursework)\b|\bwhat('s| is) (due|overdue)\b|作業|作业|功課|功课"
EXAM = r"\b(exams?|finals?|mid-?terms?|quiz(zes)?|tests?)\b|考試|考试|期中|期末|小考|測驗|测验"
NEXT_CLASS = r"\bnext (class|lesson|lecture)\b|\b(class|lesson|lecture) (do i have )?next\b|下(一)?(堂|節|节)(課|课)"
CLASS_WORDS = r"\b(class(es)?|lessons?|lectures?)\b|課|课"
DAY_WORDS = (r"\b(today|tonight|tomorrow|weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"
             r"|今天|明天|後天|后天|週末|周末|(星期|週|周|禮拜|礼拜)[一二三四五六日天]")
OVERVIEW = r"\bwhat (do i have|about)\b|\bwhat('s| is) (on|happening)\b|\bdo i have anything\b|有什麼|有什么"
AFFORD = r"\bafford\b|買得起|买得起"
MONEY_TALK = r"\d|\b(buy|dinner|lunch|breakfast|food|meal|coffee|drinks?|snacks?|movies?|tickets?|books?)\b|吃|喝|買(?!得起)"
NEGLECT = (r"\b(subjects?|courses?|class(es)?|i)\b.*\bneglect\w*|\bneglect\w*\b.*\b(subjects?|courses?|class(es)?|i)\b|\bleast studied\b|\bstudied (the )?least\b|\bwhich subjects?\b.*\bnot\b.*\bstud\w*"
           r"|\bhaven'?t i studied\b|忽略|最少(讀|念|读)|哪(科|一科|个科目|個科目)沒(讀|念)")
COMPARE = r"\bcompared?\b|\b(versus|vs)\b|\bthan (last|the previous) week\b|比較|比较|(跟|和|比)上(週|周|星期)"
# "what did I do on Monday?" is answered from the same record the day editor shows
RECAP = (r"\bwhat (did|have) i (do|done|log(ged)?|have|get done)\b|\bwhat did i have\b|\bdid i have\b|\bwhat i did\b"
         r"|\bwhat happened\b|\bhow (was|did) (?!my week)|\b(show|summari[sz]e|recap)\b|做了(什麼|什么|啥|哪些)|有什麼紀錄")
PAST_TENSE = r"\b(did|was|were|had|happened)\b|做了|過了|过了|上了"
SPENDING_ON = (("Food", r"food|meals?|lunch|dinner|breakfast|eating|coffee|drinks?|吃|餐|飲"),
               ("Transport", r"transport|bus|mrt|train|taxi|交通"), ("Study", r"books?|stationery|書|文具"),
               ("Fun", r"\bfun\b|entertainment|movies?|games?|娛樂|娱乐"), ("Shopping", r"shopping|clothes|購物|购物"))


def has(pattern, value):
    return re.search(pattern, value, re.I) is not None


def language(value):
    return "zh" if CHINESE.search(value) else "en"


def pick(lang, english, chinese):
    return chinese if lang == "zh" else english


def when(days, lang="en"):
    if lang == "en":
        return core.when(days)
    if days < 0:
        return f"已過期 {-days} 天"
    return "今天" if days == 0 else "明天" if days == 1 else f"{days} 天後"


def day_label(day, lang="en"):
    d = date.fromisoformat(day)
    return f"{d.month}月{d.day}日 週{ZH_DAYS[d.weekday()]}" if lang == "zh" else f"{d:%a} {d.day} {d:%b}"


def late(days):
    return f"{-days} day{'s' if days < -1 else ''} late"


def subject_in(value, day):
    return core.match_subject(value, day["subject_names"])


def named(item):
    """"Calculus final" stays; "Midterm" becomes "Midterm (Linear Algebra)"."""
    subject = item.get("subject", "")
    if subject and subject.casefold() not in item["title"].casefold():
        return f"{item['title']} ({subject})"
    return item["title"]


def slot(lesson):
    return f"{lesson['name']} {lesson['start']}–{lesson['end']}" + (f" in {lesson['room']}" if lesson["room"] else "")


def exam_list(day):
    return [e for e in day["events_today"] + day["events_upcoming"] if e["type"] == "exam"]


def study_goal_left(day):
    return max(0, round(day["study"]["goal"] - day["study"]["minutes"]))


# ---------------------------------------------------------------- periods and totals
HOLIDAYS = ((r"christmas eve|平安夜", 12, 24), (r"christmas|xmas|聖誕|圣诞", 12, 25), (r"new year'?s? eve|跨年", 12, 31),
            (r"new year|元旦", 1, 1))
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def named_date(question, today, ahead):
    """"21 December", "Dec 25", "12/25" or "Christmas" as a date: the coming one if `ahead`, else the last one."""
    month = number = None
    for pattern, m, d in HOLIDAYS:
        if has(pattern, question):
            month, number = m, d
            break
    if not month:
        name = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
        written = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{name}|\b{name}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", question, re.I)
        numbers = re.search(r"(?<![\d/])(\d{1,2})(?:/|月)(\d{1,2})(?![\d/])", question)
        if written:
            month = _MONTHS.index((written[2] or written[3])[:3].lower()) + 1
            number = int(written[1] or written[4])
        elif numbers:
            month, number = int(numbers[1]), int(numbers[2])
        else:
            return None
    try:
        on = date(today.year, month, number)
    except ValueError:
        return None
    if ahead and on < today:
        return on.replace(year=today.year + 1)
    if not ahead and on > today:
        return on.replace(year=today.year - 1)
    return on


def period(question, day, default):
    """(first day, last day, "this week", "這週") the question is about."""
    today = date.fromisoformat(day["date"])
    monday = today - timedelta(days=today.weekday())
    spans = {"today": (today, today, "today", "今天"),
             "yesterday": (today - timedelta(days=1), today - timedelta(days=1), "yesterday", "昨天"),
             "last week": (monday - timedelta(days=7), monday - timedelta(days=1), "last week", "上週"),
             "week": (monday, today, "this week", "這週"),
             "month": (today.replace(day=1), today, f"in {today:%B}", "這個月")}
    end = today.replace(day=1) - timedelta(days=1)
    spans["last month"] = (end.replace(day=1), end, f"in {end:%B}", "上個月")
    exact = named_date(question, today, ahead=False)
    if exact:
        return exact.isoformat(), exact.isoformat(), f"on {day_label(exact.isoformat())}", day_label(exact.isoformat(), "zh")
    before = today - timedelta(days=2)
    if has(r"\bday before yesterday\b|前天", question):
        return before.isoformat(), before.isoformat(), "the day before yesterday", "前天"
    for index, name in enumerate(core.WEEKDAYS):
        if has(rf"\b{name}\b", question):
            on = today - timedelta(days=(today.weekday() - index) % 7)
            return on.isoformat(), on.isoformat(), f"on {name}", f"週{ZH_DAYS[index]}"
    for key, pattern in (("last month", r"\blast month\b|上個?个?月"), ("yesterday", r"\byesterday\b|昨天"), ("today", r"\b(today|tonight)\b|今天"),
                         ("last week", r"\blast week\b|上(週|周|星期)"), ("week", r"\bweek\b|週|周|星期|禮拜"),
                         ("month", r"\bmonth\b|月")):
        if has(pattern, question):
            default = key
            break
    first, last, english, chinese = spans[default]
    return first.isoformat(), last.isoformat(), english, chinese


def entries(data, kind, first, last):
    return [x for d, log in data["logs"].items() if first <= d <= last for x in log.get(kind, [])]


def study_minutes(data, day, first, last, subject=""):
    return sum(x["minutes"] for x in entries(data, "study", first, last)
               if not subject or core.subject_of(x, day["subject_names"]) == subject)


# ---------------------------------------------------------------- the look-ups
def how_long(day, lang):
    rest = study_goal_left(day)
    return pick(lang, "I can't tell how long that will take. " +
                (f"You have {hm(rest)} left of today's study goal." if rest else "You've reached today's study goal."),
                "我無法知道要花多久。" + (f"今天的讀書目標還剩 {hm(rest)}。" if rest else "今天的讀書目標已經達成。"))


def enough(question, data, day, lang):
    exams = exam_list(day)
    subject = subject_in(question, day) or (exams[0]["subject"] if exams else "")
    exam = next((e for e in exams if not subject or e["subject"] == subject), None)
    first, last, _, _ = period("week", day, "week")
    done = study_minutes(data, day, first, last, subject)
    name = f"{subject} " if subject else ""
    reply = pick(lang, f"You've studied {name}{hm(done)} this week." if done else
                 f"You haven't logged any {name}study this week.",
                 f"這週{subject}讀了 {hm(done)}。" if done else f"這週還沒有記錄{subject}的讀書時間。")
    if exam:
        reply += pick(lang, f" {exam['title']} is {when(exam['days'])} ({day_label(exam['next_date'])}).",
                      f"{exam['title']} 在 {when(exam['days'], lang)}（{day_label(exam['next_date'], lang)}）。")
    return reply


def attendance(question, data, day, lang):
    subject = subject_in(question, day)
    rows = core.class_attendance(data)
    week = day["attendance_week"]
    lesson = next((c for c in day["lessons"] if subject and c["name"].casefold() == subject.casefold()), None)
    if lesson and has(r"\bdid i (go|attend)\b|\b(today|this morning)\b|今天|早上", question):
        english = {"attended": f"Yes, you marked {subject} as attended today.",
                   "skipped": f"You marked {subject} as skipped today.",
                   "cancelled": f"You marked {subject} as not held today.",
                   "": f"{subject} today isn't marked yet. Tap Attended or Skipped on the Today page."}
        chinese = {"attended": f"有，今天的 {subject} 已標記出席。", "skipped": f"今天的 {subject} 標記為缺席。",
                   "cancelled": f"今天的 {subject} 標記為停課。", "": f"今天的 {subject} 還沒有標記。"}
        return pick(lang, english, chinese)[lesson["attendance"]]
    if subject:
        r = next(r for r in rows if r["name"] == subject)
        return pick(lang, f"{subject} this semester: {r['attended']} attended, {r['skipped']} skipped, "
                          f"{r['unmarked']} not marked yet.",
                    f"{subject} 本學期：出席 {r['attended']}、缺席 {r['skipped']}、未標記 {r['unmarked']}。")
    skipped = [r for r in rows if r["skipped"]]
    unmarked = sum(r["unmarked"] for r in rows)
    if has(r"\b(miss|missed|skip|skipped)\b|缺|蹺|翘|曠", question):
        if not skipped:
            return pick(lang, f"No class is marked as skipped. {unmarked} aren't marked yet, so I can't say more; "
                              "you can mark past classes in History.",
                        f"目前沒有任何課被標記為缺席。還有 {unmarked} 堂沒有標記，可以到 History 補登。")
        listed = ", ".join(f"{r['name']} ({r['skipped']})" for r in sorted(skipped, key=lambda r: -r["skipped"]))
        return pick(lang, f"Marked as skipped: {listed}. {unmarked} classes aren't marked yet.",
                    f"標記缺席：{listed}。另有 {unmarked} 堂未標記。")
    total = {key: sum(r[key] for r in rows) for key in ("attended", "skipped", "unmarked")}
    return pick(lang, f"This week: {week['attended']} attended, {week['skipped']} skipped, {week['unmarked']} not marked. "
                      f"This semester: {total['attended']} attended, {total['skipped']} skipped, "
                      f"{total['unmarked']} not marked.",
                f"這週：出席 {week['attended']}、缺席 {week['skipped']}、未標記 {week['unmarked']}。"
                f"本學期：出席 {total['attended']}、缺席 {total['skipped']}、未標記 {total['unmarked']}。")


def skips_left(question, data, day, lang):
    """Only the school knows the limit, so it has to be entered in Settings."""
    limit = day["settings"].get("skip_limit", "")
    if limit == "":
        return pick(lang, "I don't know your school's limit. Enter it in Settings (skips allowed per subject) "
                          "and I can tell you how many you have left.",
                    "我不知道學校的缺課上限。請到 Settings 填入每科可缺課次數，我就能算出還剩幾次。")
    subject = subject_in(question, day)
    rows = [r for r in core.class_attendance(data) if not subject or r["name"] == subject]
    if not rows:
        return pick(lang, "Add your classes in Schedule first.", "請先在 Schedule 新增課程。")
    lines = []
    for r in rows:
        left = limit - r["skipped"]
        english = f"{r['name']}: " + (f"{left} of {limit} skips left" if left >= 0 else f"{-left} over the limit of {limit}")
        chinese = f"{r['name']}：" + (f"還可缺 {left} 次（上限 {limit}）" if left >= 0 else f"已超過上限 {limit} 共 {-left} 次")
        if r["unmarked"]:
            english += f" ({r['unmarked']} past classes not marked, which could change this)"
            chinese += f"（另有 {r['unmarked']} 堂未標記，結果可能不同）"
        lines.append(pick(lang, english, chinese))
    return "\n".join(lines)


def study_time(question, data, day, lang):
    first, last, english, chinese = period(question, day, "week")
    subject = subject_in(question, day)
    done = study_minutes(data, day, first, last, subject)
    if not done:
        return pick(lang, f"You haven't logged any {subject + ' ' if subject else ''}study {english}.",
                    f"{chinese}還沒有記錄{subject}的讀書時間。")
    return pick(lang, f"You've studied {subject + ' for ' if subject else ''}{hm(done)} {english}.",
                f"{chinese}{subject}讀了 {hm(done)}。")


def spending(question, data, day, lang):
    first, last, english, chinese = period(question, day, "month")
    category = next((name for name, pattern in SPENDING_ON if has(pattern, question)), "")
    total = round(sum(x["amount"] for x in entries(data, "expenses", first, last)
                      if not category or (x.get("category") or core.category_for(x.get("note", ""), x.get("period")))
                      == category), 2)
    money = f"{day['settings']['currency']}{total:g}"
    return pick(lang, f"You spent {money}{' on ' + category.lower() if category else ''} {english}.",
                f"{chinese}花了 {money}{'（' + category + '）' if category else ''}。")


def compare(data, day, lang):
    """This week so far next to last week, so nothing has to be worked out by the model."""
    today = date.fromisoformat(day["date"])
    monday = today - timedelta(days=today.weekday())
    money = day["settings"]["currency"]

    def totals(first, last):
        first, last = first.isoformat(), last.isoformat()
        return (hm(study_minutes(data, day, first, last)), sum(x["minutes"] for x in entries(data, "sport", first, last)),
                f"{money}{round(sum(x['amount'] for x in entries(data, 'expenses', first, last)), 2):g}")

    now, before = totals(monday, today), totals(monday - timedelta(days=7), monday - timedelta(days=1))
    return pick(lang, f"This week so far: {now[0]} studied, {now[1]} min of sport, {now[2]} spent. "
                      f"Last week (full): {before[0]} studied, {before[1]} min of sport, {before[2]} spent.",
                f"這週到目前：讀書 {now[0]}、運動 {now[1]} 分鐘、花費 {now[2]}。"
                f"上週整週：讀書 {before[0]}、運動 {before[1]} 分鐘、花費 {before[2]}。")


def neglected(day, lang):
    """The subjects with no study time this week, most urgent first."""
    cards = day["subjects"]
    if not cards:
        return pick(lang, "Add your classes in Schedule first.", "請先在 Schedule 新增課程。")
    untouched = [c for c in cards if not c["week_minutes"]]
    if not untouched:
        least = min(cards, key=lambda c: c["week_minutes"])
        return pick(lang, f"You've studied every subject this week; the least is {least['name']} ({hm(least['week_minutes'])}).",
                    f"這週每科都讀了，最少的是 {least['name']}（{hm(least['week_minutes'])}）。")
    first, reason = untouched[0], ""
    if first["due"] is not None:
        reason = pick(lang, f"its homework is {late(first['due'])}" if first["due"] < 0 else
                      f"its homework is due {when(first['due'])}", f"作業{when(first['due'], lang)}")
    elif first["exam"]:
        reason = pick(lang, f"{first['exam']['title']} is {when(first['exam']['days'])}",
                      f"{first['exam']['title']} {when(first['exam']['days'], lang)}")
    names = ", ".join(c["name"] for c in untouched)
    start = pick(lang, f" Start with {first['name']}: {reason}.", f"建議先從 {first['name']} 開始：{reason}。") if reason else ""
    return pick(lang, f"Not studied yet this week: {names}.", f"這週還沒讀：{names}。") + start


def affordable(question, day, lang):
    """"Can I afford a NTD150 dinner?" against what is left of today's budget."""
    money = day["settings"]["currency"]
    spare = round(day["expenses"]["budget"] - day["expenses"]["total"], 2)
    budget = f"{money}{day['expenses']['budget']:g}"
    reply = pick(lang, f"You have {money}{spare:g} left of today's {budget} budget" if spare >= 0 else
                 f"You're already {money}{-spare:g} over today's {budget} budget",
                 f"今天預算 {budget}，還剩 {money}{spare:g}" if spare >= 0 else f"今天已超出預算 {money}{-spare:g}")
    wanted = re.findall(r"\d[\d,]*(?:\.\d+)?", question)
    if not wanted:
        return reply + pick(lang, ".", "。")
    price = float(wanted[-1].replace(",", ""))
    over = round(price - max(spare, 0), 2)
    return reply + pick(lang, f", so {money}{price:g} fits." if over <= 0 else f", so {money}{price:g} would put you {money}{over:g} over.",
                        f"，{money}{price:g} 在預算內。" if over <= 0 else f"，花 {money}{price:g} 會超出 {money}{over:g}。")


def week_summary(question, data, day, lang):
    if has(r"\b(last|this) month\b|上個?个?月|這個?个?月|\blast week\b|上(週|周|星期)", question):
        first, last, english, chinese = period(question, day, "week")
        study = study_minutes(data, day, first, last)
        sport = sum(x["minutes"] for x in entries(data, "sport", first, last))
        spent = f"{day['settings']['currency']}{round(sum(x['amount'] for x in entries(data, 'expenses', first, last)), 2):g}"
        return pick(lang, f"{english[0].upper() + english[1:]} ({day_label(first)} to {day_label(last)}): {hm(study)} studied, "
                          f"{sport} min of sport, {spent} spent.",
                    f"{chinese}：讀書 {hm(study)}、運動 {sport} 分鐘、花費 {spent}。")
    first, last, _, _ = period("week", day, "week")
    by_subject = core.study_by_subject(data, date.fromisoformat(first), date.fromisoformat(last))
    study = sum(by_subject.values())
    detail = ", ".join(f"{name or 'Other'} {hm(value)}" for name, value in sorted(by_subject.items(), key=lambda i: -i[1]))
    sport = sum(x["minutes"] for x in entries(data, "sport", first, last))
    spent = f"{day['settings']['currency']}{round(sum(x['amount'] for x in entries(data, 'expenses', first, last)), 2):g}"
    at = day["attendance_week"]
    return pick(lang, f"This week: {hm(study)} studied{f' ({detail})' if detail else ''}, {sport} min of sport, "
                      f"{spent} spent. Classes: {at['attended']} attended, {at['skipped']} skipped, "
                      f"{at['unmarked']} not marked yet.",
                f"這週：讀書 {hm(study)}{f'（{detail}）' if detail else ''}、運動 {sport} 分鐘、花費 {spent}。"
                f"課堂：出席 {at['attended']}、缺席 {at['skipped']}、未標記 {at['unmarked']}。")


def room(question, day, lang):
    subject = subject_in(question, day)
    if subject:
        slots = [c for c in day["timetable"] if c["name"].casefold() == subject.casefold()]
        rooms = list(dict.fromkeys(c["room"] for c in slots if c["room"]))
        if not rooms:
            return pick(lang, f"No room is entered for {subject}. You can add it in Schedule.",
                        f"{subject} 還沒有填教室，可以到 Schedule 補上。")
        days = ", ".join(dict.fromkeys(core.WEEKDAYS[c["day"]][:3] for c in slots if c["room"]))
        return pick(lang, f"{subject} is in {' and '.join(rooms)} ({days}).", f"{subject} 在 {'、'.join(rooms)}。")
    if has(r"\broom\b|教室|" + CLASS_WORDS, question):
        return next_class(day, lang)
    return None  # "where is the library?" is not about the timetable


def title_in(item, question):
    wanted = set(core.words(item["title"]))
    return bool(wanted) and wanted <= set(core.words(question))


def homework(question, day, lang):
    to_do, done = day["homework"]["open"], day["homework"]["done"]

    def line(e):
        if e.get("done"):
            return pick(lang, f"{named(e)} is ticked off.", f"{named(e)} 已完成。")
        if e["days"] < 0:
            return pick(lang, f"{named(e)} is {late(e['days'])}; it was due {day_label(e['next_date'])}.",
                        f"{named(e)} {when(e['days'], lang)}（原訂 {day_label(e['next_date'], lang)}）。")
        return pick(lang, f"{named(e)} is due {when(e['days'])}, {day_label(e['next_date'])}.",
                    f"{named(e)} {when(e['days'], lang)}到期（{day_label(e['next_date'], lang)}）。")

    asked = [e for e in to_do + done if title_in(e, question)]
    if asked:
        return "\n".join(line(e) for e in asked)
    subject = subject_in(question, day)
    found = [e for e in to_do if not subject or e["subject"] == subject]
    if has(r"\b(overdue|late)\b|過期|过期|遲交|迟交", question):
        found = [e for e in found if e["days"] < 0]
    elif has(r"\btomorrow\b|明天", question):
        found = [e for e in found if e["days"] == 1]
    elif has(r"\btoday\b|今天", question):
        found = [e for e in found if e["days"] == 0]
    elif has(r"\bthis week\b|這週|这周|本週", question):
        found = [e for e in found if e["days"] <= 7]
    if not found:
        return pick(lang, "No homework matches that. Open homework is listed on the Today page." if to_do else
                    "Nothing to do: no open homework.", "沒有符合的作業。" if to_do else "目前沒有未完成的作業。")
    head = pick(lang, f"{len(found)} to do:", f"有 {len(found)} 項作業：")
    return "\n".join([head] + ["• " + line(e) for e in found])


def exams(question, day, lang):
    found = exam_list(day)
    subject = subject_in(question, day)
    if subject:
        found = [e for e in found if e["subject"] == subject]
    for asked, title in ((r"\bfinals?\b|期末", r"final|期末"), (r"\bmid-?terms?\b|期中", r"mid-?term|期中"),
                         (r"\bquiz|小考", r"quiz|小考")):
        if has(asked, question):
            found = [e for e in found if has(title, e["title"])] or found
    if not found:
        return pick(lang, f"No {subject + ' ' if subject else ''}exam is entered. Add it in Schedule.",
                    f"目前沒有輸入{subject}考試，可以到 Schedule 新增。")
    if has(r"\bnext\b|下次|下一", question) or len(found) == 1:
        e = found[0]
        english = (f"Your {named(e)} is {when(e['days'])} ({day_label(e['next_date'])})." if subject else
                   f"Your next exam is {named(e)}, {when(e['days'])} ({day_label(e['next_date'])}).")
        return pick(lang, english,
                    f"下次{subject}考試是 {named(e)}，{when(e['days'], lang)}（{day_label(e['next_date'], lang)}）。")
    return "\n".join([pick(lang, "Exams:", "考試：")] + [
        pick(lang, f"• {named(e)}: {when(e['days'])}, {day_label(e['next_date'])}",
             f"• {named(e)}：{when(e['days'], lang)}，{day_label(e['next_date'], lang)}") for e in found[:5]])


def next_class(day, lang):
    now = next((c for c in day["lessons"] if c["state"] == "now"), None)
    later = next((c for c in day["lessons"] if c["state"] == "next"), None)
    when_text = pick(lang, "today", "今天")
    if not later:
        today = date.fromisoformat(day["date"])
        for offset in range(1, 8):
            ahead = today + timedelta(days=offset)
            later = next((c for c in day["timetable"] if c["day"] == ahead.weekday()), None)
            if later:
                when_text = pick(lang, "tomorrow" if offset == 1 else f"on {day_label(ahead.isoformat())}",
                                 "明天" if offset == 1 else day_label(ahead.isoformat(), lang))
                break
    parts = []
    if now:
        parts.append(pick(lang, f"You're in {now['name']} now, until {now['end']}.", f"現在是 {now['name']}，到 {now['end']}。"))
    if later:
        parts.append(pick(lang, f"Next class: {slot(later)}, {when_text}.", f"下一堂課：{when_text} {slot(later)}。"))
    return " ".join(parts) or pick(lang, "No classes on your timetable.", "課表上沒有課。")


def which_days(question, today):
    weekday = today.weekday()
    if exact := named_date(question, today, ahead=True):
        return [exact]
    if has(r"\bweekend\b|週末|周末", question):
        saturday = today + timedelta(days=(5 - weekday) % 7)
        return [saturday, saturday + timedelta(days=1)]
    for pattern, offset in ((r"\btomorrow\b|明天", 1), (r"後天|后天", 2)):
        if has(pattern, question):
            return [today + timedelta(days=offset)]
    chinese = re.search(r"(?:星期|週|周|禮拜|礼拜)([一二三四五六日天])", question)
    for index, name in enumerate(core.WEEKDAYS):
        if has(rf"\b{name}\b", question) or (chinese and ZH_DAYS.index(chinese[1].replace("天", "日")) == index):
            offset = (index - weekday) % 7
            return [today + timedelta(days=offset or (7 if has(rf"\bnext {name}\b", question) else 0))]
    return [today]


def day_overview(question, day, lang):
    today = date.fromisoformat(day["date"])
    only_classes = has(CLASS_WORDS, question)
    lines = []
    for on in which_days(question, today):
        iso = on.isoformat()
        label = {0: pick(lang, "Today", "今天"), 1: pick(lang, "Tomorrow", "明天")}.get((on - today).days,
                                                                                    day_label(iso, lang))
        classes = [slot(c) for c in day["timetable"] if c["day"] == on.weekday()]
        parts = [", ".join(classes) if classes else pick(lang, "no classes", "沒有課")]
        if not only_classes:
            due = [named(e) for e in day["homework"]["open"] if e["next_date"] == iso]
            other = [named(e) for e in day["events_today"] + day["events_upcoming"] if e["next_date"] == iso]
            if due:
                parts.append(pick(lang, "due: ", "到期作業：") + ", ".join(due))
            if other:
                parts.append(", ".join(other))
        lines.append(f"{label}: " + "; ".join(parts))
    return "\n".join(lines)


def past_day(question, today):
    """The day already gone (or today) that a question names, else None."""
    if has(r"前天", question):
        return today - timedelta(days=2)
    if has(r"昨天|昨晚", question):
        return today - timedelta(days=1)
    chinese = re.search(r"(上)?(?:星期|週|周|禮拜|礼拜)([一二三四五六日天])", question)
    if chinese:
        back = (today.weekday() - ZH_DAYS.index(chinese[2].replace("天", "日"))) % 7
        return today - timedelta(days=back or (7 if chinese[1] else 0))
    months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    name = rf"({'|'.join(months)})[a-z]*"
    found = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{name}\b|\b{name}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b|(\d{{1,2}})月(\d{{1,2}})",
                      question, re.I)
    if found:
        d, m1, m2, d2, m3, d3 = found.groups()
        month = int(m3) if m3 else months.index((m1 or m2).lower()) + 1
        try:
            on = date(today.year, month, int(d or d2 or d3))
            return on if on <= today else on.replace(year=today.year - 1)
        except ValueError:
            return None
    match = quick.WHEN.search(question)
    if not match or match["vague"]:
        return None
    on = quick.resolve(match, datetime.combine(today, datetime.min.time()))
    return on if on != "future" and on <= today else None


def day_record(on, data, day, lang):
    """Everything saved for one day: classes and their marks, study, sport, spending, homework ticked off."""
    iso = on.isoformat()
    view = core.day_view(data, iso)
    money = day["settings"]["currency"]
    marks = {"attended": ("attended", "出席"), "skipped": ("skipped", "缺席"), "cancelled": ("not held", "停課"),
             "": ("not marked", "未標記")}
    classes = [f"{c['name']} {c['start']}–{c['end']} ({pick(lang, *marks[c['attendance']])})" for c in view["lessons"]]

    def listed(entries, text):
        return ", ".join(text(e) for e in entries)

    study, sport, spent = view["study"], view["sport"], view["expenses"]
    detail = listed(study["entries"], lambda e: f"{e.get('subject') or pick(lang, 'no subject', '未分類')} {hm(e['minutes'])}")
    active = listed(sport["entries"], lambda e: f"{e.get('activity') or pick(lang, 'Sport', '運動')} {e['minutes']} min")
    bought = listed(spent["entries"], lambda e: f"{e.get('note') or e.get('category', '')} {money}{e['amount']:g}".strip())
    lines = [pick(lang, f"{day_label(iso)}:", f"{day_label(iso, lang)}："),
             pick(lang, "• Classes: ", "• 課堂：") + (", ".join(classes) or pick(lang, "none on the timetable", "課表上沒有課")),
             pick(lang, "• Study: ", "• 讀書：") + (f"{hm(study['minutes'])} ({detail})" if detail else pick(lang, "nothing logged", "沒有記錄")),
             pick(lang, "• Sport: ", "• 運動：") + (f"{sport['minutes']} min ({active})" if active else pick(lang, "nothing logged", "沒有記錄")),
             pick(lang, "• Spending: ", "• 花費：") + (f"{money}{round(spent['total'], 2):g} ({bought})" if bought else pick(lang, "nothing logged", "沒有記錄"))]
    done = [e["title"] for e in data["events"] if e["type"] == "homework" and e.get("done_on") == iso]
    if done:
        lines.append(pick(lang, "• Homework finished: ", "• 完成的作業：") + ", ".join(done))
    return "\n".join(lines)


def wants_plan(question):
    return has(PLAN, question) and not has(NOT_PLAN, question)


def asks_limit(q):
    """How many skips are left - not how many were already taken."""
    return has(SKIP_LIMIT, q) and not has(r"\b(did|have|has) i\b|\bi(?:'ve| have)? (missed|skipped)\b", q)


def is_asking(message):
    return has(ASKING, message.strip()) and not has(r"^\s*(add|log|record)\b", message)


def special(message):
    """Questions with their own wording-based answer, which the model is not asked to sort."""
    q = message.strip()
    return (has(HOW_LONG, q) or has(ENOUGH, q) or asks_limit(q) or (has(AFFORD, q) and has(MONEY_TALK, q))
            or has(NEGLECT, q) or (has(COMPARE, q) and has(r"\bweek\b|週|周|星期|禮拜", q)) or has(ADVICE, q))


def answer(message, data, day):
    """The reply to a factual question, or None when it needs the AI."""
    q = message.strip()
    lang = language(q)
    if has(HOW_LONG, q):
        return how_long(day, lang)
    if wants_plan(q):
        return None  # the study plan is phrased by the AI (server.respond)
    if has(ENOUGH, q):
        return enough(q, data, day, lang)
    if has(AFFORD, q) and has(MONEY_TALK, q):
        return affordable(q, day, lang)
    if asks_limit(q):
        return skips_left(q, data, day, lang)
    today = date.fromisoformat(day["date"])
    on = past_day(q, today)
    if on and has(RECAP, q) and not has(r"\b(stud\w*|spen[dt]\w*|homework|exam)\b|讀|花", q):
        return day_record(on, data, day, lang)
    if has(ADVICE, q) or not has(ASKING, q):
        return None
    if has(ATTENDANCE, q):
        return attendance(q, data, day, lang)
    if has(NEGLECT, q):
        return neglected(day, lang)
    if has(COMPARE, q) and has(r"\bweek\b|週|周|星期|禮拜", q):
        return compare(data, day, lang)
    if has(STUDY_TIME, q):
        return study_time(q, data, day, lang)
    if has(SPEND, q) and not has(NOT_SPEND, q):
        return spending(q, data, day, lang)
    if has(WEEK, q) or (has(RECAP, q) and has(r"\b(last|this) (week|month)\b|(上|這)個?(週|周|星期|月)", q)):
        return week_summary(q, data, day, lang)
    if has(ROOM, q) and (reply := room(q, day, lang)):
        return reply
    listed = day["homework"]["open"] + day["homework"]["done"]
    if has(HOMEWORK, q) or (has(r"\b(late|overdue|due|when)\b|到期|過期", q) and any(title_in(e, q) for e in listed)):
        return homework(q, day, lang)
    if has(EXAM, q):
        return exams(q, day, lang)
    if has(NEXT_CLASS, q):
        return next_class(day, lang)
    if on and on < today and has(PAST_TENSE, q):
        return day_record(on, data, day, lang)  # never left to the model, which is not given past days
    if (has(DAY_WORDS, q) or named_date(q, today, ahead=True)) and (has(CLASS_WORDS, q) or has(OVERVIEW, q)):
        return day_overview(q, day, lang)
    return None


# ---------------------------------------------------------------- the study order
def plan(day, subject=""):
    """What to do, most urgent first: late work, work due soon, then the nearest exams."""
    to_do, coming = day["homework"]["open"], exam_list(day)
    week = {card["name"]: card["week_minutes"] for card in day["subjects"]}
    steps, seen = [], set()

    def add(kind, items):
        for item in items:
            key = (kind, item["subject"] or item["title"]) if kind == "exam" else (kind, item["title"])
            if key not in seen:
                seen.add(key)
                steps.append({"kind": kind, "title": item["title"], "subject": item["subject"],
                              "days": item["days"], "week": week.get(item["subject"], 0)})

    if subject:  # "study plan for the calculus final"
        to_do = [e for e in to_do if e["subject"] == subject]
        coming = [e for e in coming if e["subject"] == subject]
        add("late", [e for e in to_do if e["days"] < 0])
        add("due", [e for e in to_do if e["days"] >= 0])
        add("exam", coming)
    else:
        add("late", [e for e in to_do if e["days"] < 0])
        add("due", [e for e in to_do if 0 <= e["days"] <= 3])
        add("exam", [e for e in coming if e["days"] <= 14])
        add("due", [e for e in to_do if 3 < e["days"] <= 7])
        add("exam", [e for e in coming if 14 < e["days"] <= 45])
    return steps[:3]


def step_line(step, lang="en"):
    name = named(step)
    if step["kind"] == "late":
        return pick(lang, f"Finish {name}, {late(step['days'])}", f"先完成 {name}（{when(step['days'], lang)}）")
    if step["kind"] == "due":
        return pick(lang, f"Do {name}, due {when(step['days'])}", f"完成 {name}（{when(step['days'], lang)}到期）")
    return pick(lang, f"Study for {name}, {when(step['days'])} ({hm(step['week'])} studied this week)",
                f"準備 {name}（{when(step['days'], lang)}，本週已讀 {hm(step['week'])}）")


def plan_text(question, day, lang="en"):
    subject = subject_in(question, day)
    steps = plan(day, subject)
    rest = study_goal_left(day)
    left = pick(lang, f"You have {hm(rest)} left of today's study goal.", f"今天的讀書目標還剩 {hm(rest)}。")
    if not steps:
        nothing = pick(lang, f"Nothing is due and no {subject + ' ' if subject else ''}exam is coming up.",
                       f"目前沒有{subject}到期的作業或即將到來的考試。")
        return nothing + (" " + left if rest else "")
    lines = [f"{i}. {step_line(s, lang)}" for i, s in enumerate(steps, 1)]
    if rest and has(r"\b(today|tonight|now)\b|今天|今晚|現在", question):
        lines.append(left)
    return "\n".join(lines)


# ---------------------------------------------------------------- the home page remark
def remark(day):
    """One or two sentences about what matters now, written from the records."""
    steps = plan(day)
    parts = []
    if steps:
        step = steps[0]
        if step["kind"] == "late":
            parts.append(f"{named(step)} is {late(step['days'])}. Do it first.")
        elif step["kind"] == "due":
            parts.append(f"{named(step)} is due {when(step['days'])}.")
        else:
            parts.append(f"{step['title']} is {when(step['days'])}: {hm(step['week'])} of "
                         f"{step['subject'] or 'study'} so far this week.")
    lesson = next((c for c in day["lessons"] if c["state"] in ("now", "next")), None)
    if lesson:
        room_text = f" in {lesson['room']}" if lesson["room"] else ""
        parts.append(f"Now: {lesson['name']}{room_text}, until {lesson['end']}." if lesson["state"] == "now"
                     else f"Next: {lesson['name']} at {lesson['start']}{room_text}.")
    if not steps:
        rest = study_goal_left(day)
        parts.append(f"{hm(rest)} left of today's study goal." if rest else "Today's study goal is done. 🎉")
    return " ".join(parts)


def fallback(day, lang):
    """Shown instead of an AI answer that did not match the records."""
    steps = plan(day)
    first = step_line(steps[0], lang) if steps else pick(lang, remark(day), "目前沒有緊急的事。")
    return pick(lang, "I couldn't check my answer against your records, so I won't guess. "
                      f"Most important right now: {first}.",
                f"我無法用你的紀錄確認回答，所以不亂猜。目前最重要的是：{first}。")
