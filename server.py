"""CampusMate web server. Run: python server.py  ->  http://127.0.0.1:8765
Only this computer can connect.
Standard library only; the logic lives in core.py, data is saved in data.json."""
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import ai
import answers
import ask
import checker
import core
import intake
import quick
from core import ApiError

HOST, PORT = "127.0.0.1", int(os.environ.get("CAMPUSMATE_PORT") or 8765)
INDEX_FILE = Path(__file__).parent / "index.html"
MAX_BODY = 64 * 1024


# ---------------------------------------------------------------- who may connect
def is_local(ip):
    return ip.startswith("127.") or ip == "::1"


def allowed_hosts():
    return {f"{name}:{PORT}" for name in ("127.0.0.1", "localhost")}


# ---------------------------------------------------------------- quitting when the page is closed
CLOSE_AFTER = 6  # seconds: long enough for a reload to connect again
PING_EVERY = 2
_tabs, _tabs_lock, _closing = set(), threading.Lock(), None


def page_open(tab):
    global _closing
    with _tabs_lock:
        _tabs.add(tab)
        if _closing:
            _closing.cancel()
            _closing = None


def page_closed(tab, stop):
    """Stop once the last page has gone and none has come back."""
    global _closing
    with _tabs_lock:
        _tabs.discard(tab)
        if _tabs:
            return
        if _closing:
            _closing.cancel()
        _closing = threading.Timer(CLOSE_AFTER, stop)
        _closing.daemon = True
        _closing.start()


# ---------------------------------------------------------------- logging by sentence
TRY = 'Try "studied calculus 45 min", "ran 20 min" or "spent 80 on lunch".'


def day_name(day):
    today = date.today()
    day = date.fromisoformat(day) if day else today
    if day == today:
        return "today"
    if (today - day).days == 1:
        return "yesterday"
    return f"on {day:%a} {day.day} {day:%b}"


FINISHED = re.compile(r"^(?:i\s+)?(?:(?:have|just|finally|also)\s+)*(?:finished|completed|submitted|handed in|turned in|"
                      r"(?:am |'m )?done with)\s+(?:my\s+|the\s+)?(.+)$|^我?(?:寫完|做完|完成|交)了?(.+?)了?$", re.I)


def tick_off(data, message):
    """"I finished problem set 3" ticks that homework. Returns the reply, or None if no open homework is named."""
    match = FINISHED.match(quick.clean(message))
    if not match:
        return None
    said = set(core.words(match[1] or match[2]))
    named = [e for e in data["events"] if e["type"] == "homework" and not e.get("done")
             and core.words(e["title"]) and set(core.words(e["title"])) <= said
             and said - set(core.words(e["title"])) <= set(core.words(e.get("subject", "") + " for homework today now"))]
    if len(named) != 1:
        return None
    named[0].update(done=True, done_on=date.today().isoformat())
    return f"Ticked off {named[0]['title']}. To undo, untick it under Homework on the Today page."


MARKED = (("attended", r"\b(attended|went to|was (?:in|at))\b|出席了|去上了"),
          ("skipped", r"\b(skipped|missed|did ?n[o']t (?:go|attend))\b|蹺了|翹了|沒去上"),
          ("cancelled", r"\b(cancell?ed|called off)\b|停課"))


def mark_attendance(data, message):
    """"skipped physics on monday" marks that class. None when it is not clearly such a sentence."""
    text = quick.clean(message)
    if answers.is_asking(message) or len(text.split()) > 9 or re.search(r"\d\s*(h|hour|min|m\b)|\b(will|going|gonna|might|should|next|tomorrow|if|not sure)\b", text, re.I):
        return None
    status = next((s for s, pattern in MARKED if re.search(pattern, text, re.I)), None)
    name = ask.class_named(text, core.subject_names(data))
    if not status or not name:
        return None
    span = ask.dates(text + " did", date.today())
    day = span[0] if span and span[0] == span[1] else date.today()
    lessons = [c for c in data["classes"] if c["name"] == name and c["day"] == day.weekday()]
    if not lessons or day > date.today():
        return f"Not marked: {name} isn't on your timetable {day_name(day.isoformat())}."
    for lesson in lessons:
        core.add_log(data, "attendance", {"class_id": lesson["id"], "status": status, "date": day.isoformat()})
    word = {"attended": "attended", "skipped": "skipped", "cancelled": "not held"}[status]
    return f"Marked {name} as {word} {day_name(day.isoformat())}. You can change it on the Today or History page."


def quick_log(data, message):
    """Handle a message that needs no AI. Returns None if the AI should answer it.
    The exchange is kept in the chat, so it does not disappear."""
    currency = data["settings"]["currency"]
    subjects = core.subject_names(data)
    result = {"bad": True}
    if done := tick_off(data, message):
        remember(data, message, done)
        return {"logged": done, "bad": False, "kind": "homework"}
    if marked := mark_attendance(data, message):
        remember(data, message, marked)
        return {"logged": marked, "bad": marked.startswith("Not"), "kind": "attendance"}
    parts = intake.clauses(message)
    if (parts and not answers.is_asking(message) and len(message.split()) <= 8
            and all(intake.has(intake.NOT_TRACKED, c) for c in parts)):
        text = "Not logged: CampusMate only tracks study, sport and spending, not sleep or money received."
        remember(data, message, text)
        return {"logged": text, "bad": True}
    if re.fullmatch(r"(hi+|hey+|hello+|yo|good (morning|afternoon|evening)|你好|哈囉|嗨)( there| campusmate)?", quick.clean(message), re.I):
        text = "Hi! Ask about your classes, homework or spending, or tell me what you did."
        remember(data, message, text)
        return {"logged": text, "bad": False}
    if re.fullmatch(r"(?:i'?m|i am|i feel|feeling)\s+(?:(?:so|really|very|a bit|kinda|super)\s+)?"
                    r"(tired|exhausted|stressed|sad|anxious|burn(?:ed|t) out|sleepy|overwhelmed)(?: today| tonight| now)?",
                    quick.clean(message), re.I):
        text = 'That sounds rough. Take a breather - when you are ready, ask "what should I do first?" and we start small.'
        remember(data, message, text)
        return {"logged": text, "bad": False}
    try:
        entries = quick.parse(message, currency=currency, subjects=subjects)
        if entries and not intake.understood(message, data, date.today()):
            return None  # shown as a list to check instead
        if entries:
            saved, studied = [], []
            for kind, fields in entries:
                if kind == "study":
                    note = fields.get("note", "")
                    subject = core.match_subject(note, subjects)
                    fields["subject"] = subject
                    if subject and len(core.words(note)) <= len(core.words(subject)):
                        fields["note"] = ""  # "calc" is just the subject, not a note
                    if subject and subject not in studied:
                        studied.append(subject)
                item = core.add_log(data, kind, fields)
                saved.append(f"{quick.describe(kind, item, currency)} {day_name(fields.get('date'))}")
            text = "Logged " + " and ".join(saved) + "."
            text += "".join(f"\n{core.subject_note(data, name)}." for name in studied)
            result = {"bad": False, "kind": entries[0][0], "id": item["id"]}
        elif quick.wants_save(message):
            text = ai.CANNOT_SAVE
        elif hint := quick.needs_detail(message, subjects):
            text = "Not logged: " + hint
        elif intake.should_list(message) and ai.status()["running"]:
            return None
        elif quick.unreadable_report(message):
            text = "Not logged: I couldn't read that. " + TRY
        elif quick.unsaved_activity(message):
            text = ('Not logged: I only save study, sport and spending, and I couldn\'t tell which this was. '
                    'Type it like "studied 30 min", "sport 30 min" or "spent 80 on lunch".')
        else:
            return None
    except quick.Future:
        text = "Not logged: that day hasn't happened yet."
    except quick.Vague:
        text = 'Not logged: which day was that? Say "yesterday", "on Monday" or a date like "20 Dec".'
    except quick.MixedDays:
        text = "Not logged: I couldn't tell which day each part was. Log one day per message."
    except ApiError as e:
        text = f"Not logged: {e}"
    remember(data, message, text)
    return {"logged": text, **result}


PENDING = "Check the list, then press Save. Nothing is saved yet."


def settle(data, outcome):
    """A list in the chat was saved or thrown away, so its message stops saying nothing is saved."""
    for message in data["chat"]:
        message["content"] = message["content"].replace(PENDING, outcome)


def remember(data, message, reply):
    data["chat"] = (data["chat"] + [{"role": "user", "content": message},
                                    {"role": "assistant", "content": reply}])[-ai.HISTORY_KEPT:]


# ---------------------------------------------------------------- answering a chat message
FALLBACKS = ("I couldn't check my answer against your records", "我無法用你的紀錄確認回答")
def respond(message, data, day):
    """Answer a message that was not a command or a log. Python answers what it can; the model handles
    the rest, and its answer is checked against the records before it is shown."""
    lang = answers.language(message)
    planning = answers.wants_plan(message)
    online = ai.status()["running"]
    if online and not planning and not answers.special(message):
        model = ai.usable_model(data["settings"]["model"])
        previous = next((m["content"] for m in reversed(data["chat"]) if m["role"] == "user"), "")
        base, asked = ask.follow_up(message, data["chat"], date.today())
        topic = ask.route(model, base, previous if base == message else "")
        if topic not in (None, "report") and not answers.is_asking(message) and re.match(r"(i|i've|i'm|my)\b", message, re.I):
            topic = "chat"  # "i moved to a new dorm" is not a question about the records
        short_amount = topic == "chat" and len(message.split()) <= 6 and re.search(r"\d", message) \
            and not checker.general_knowledge(message)  # "did laundry 50": never left for the model to claim
        if (topic == "report" or short_amount) and not answers.is_asking(message):
            return {"listed": True}
        reply = ask.answer(topic, asked, data, day) if topic else answers.answer(message, data, day)
        if reply:
            return {"reply": reply, "by": "app", "model": model}
    elif reply := answers.answer(message, data, day):
        return {"reply": reply, "by": "app"}
    if planning and not online:
        return {"reply": answers.plan_text(message, day, lang), "by": "app"}  # the plan needs no model
    model = ai.usable_model(data["settings"]["model"])
    if planning:  # Python decides what to do and in which order; the model only words it
        plan = answers.plan_text(message, day, "en")
        answer = ai.generate(model, ai.PLAN_SYSTEM, [ai.plan_request(message, plan)])
        problems = checker.unsupported(answer, plan, day, message, everything=True)
        problems += checker.out_of_order(answer, answers.plan(day, answers.subject_in(message, day)))
        backup = answers.plan_text(message, day, lang)
    else:
        system = ai.system_prompt(day)
        earlier = [m for m in data["chat"] if not (m["role"] == "assistant" and m["content"].startswith(FALLBACKS))]
        earlier = earlier[1 - ai.HISTORY_SENT:]
        answer = ai.generate(model, system, earlier + [{"role": "user", "content": ai.with_language(message)}])
        problems = checker.unsupported(answer, ai.facts(system), day, message)
        if checker.general_knowledge(message):  # "derivative of x^2": there is no record to check it against
            problems = [p for p in problems if p in ("is empty", "claims to have saved something")]
            answer = re.sub(r"\$\s?([^$\n]+?)\s?\$", r"\1", answer)  # maths marks the chat cannot draw
        backup = answers.fallback(day, lang)
    result = {"reply": backup if problems else answer, "by": "app" if problems else "ai", "model": model}
    if problems:
        result["rejected"] = problems  # kept for testing; the person only sees the safe reply
    if quick.mentions_activity(message):
        result["reply"] += "\n" + ai.NOT_SAVED
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def send(self, payload, status=200, ctype="application/json; charset=utf-8", headers=()):
        raw = payload if isinstance(payload, bytes) else json.dumps(
            payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 <= length <= MAX_BODY:
                raise ApiError("Request too large", 413)
            parsed = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        except (ValueError, UnicodeDecodeError):
            raise ApiError("Invalid JSON")
        if not isinstance(parsed, dict):
            raise ApiError("JSON object expected")
        return parsed

    def stay_open(self):
        """A connection each open page holds. It breaks however the page is closed, which is how we find out."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        page = object()
        page_open(page)
        try:
            while True:
                self.wfile.write(b": open\n\n")
                time.sleep(PING_EVERY)
        except OSError:
            pass
        finally:
            page_closed(page, self.server.shutdown)

    def route(self, method):
        url = urllib.parse.urlparse(self.path)
        parts = [p for p in url.path.split("/") if p]
        query = urllib.parse.parse_qs(url.query)
        day = query.get("date", [None])[0]
        if not is_local(self.client_address[0]):
            raise ApiError("Forbidden", 403)
        # only answer to our own address, so other websites cannot reach the app
        if self.headers.get("Host") not in allowed_hosts():
            raise ApiError("Forbidden host", 403)
        origin = self.headers.get("Origin")
        if method != "GET" and origin and origin.split("//")[-1] not in allowed_hosts():
            raise ApiError("Forbidden origin", 403)
        if not parts and method == "GET":
            return self.send(INDEX_FILE.read_bytes(), ctype="text/html; charset=utf-8")
        if not parts or parts[0] != "api":
            raise ApiError("Not found", 404)
        parts = parts[1:]
        if method == "POST" and parts == ["shutdown"]:  # a newer copy is taking over
            self.send({"ok": True})
            return threading.Thread(target=self.server.shutdown).start()
        if method == "GET" and parts == ["alive"]:
            return self.stay_open()
        if method == "POST" and parts == ["chat"]:
            return self.chat()
        if method == "POST" and parts == ["warm"]:  # the Assistant page opened: load the model
            with core.LOCK:
                model = core.load()["settings"]["model"]
            if ai.status()["running"]:
                threading.Thread(target=ai.warm, args=(ai.usable_model(model),), daemon=True).start()
            return self.send({"ok": True})
        if method == "GET" and parts == ["chat"]:
            ollama = ai.status()
            with core.LOCK:
                data = core.load()
            model = data["settings"]["model"]
            if ollama["running"]:  # show the model that will really be used
                model = ai.usable_model(model)
            return self.send({"messages": data["chat"], "model": model, **ollama})
        if method == "GET" and parts == ["dashboard"]:
            with core.LOCK:
                city = core.load()["settings"]["city"]
            weather = core.get_weather(city)  # slow when offline, so not under the lock
            with core.LOCK:
                day = core.dashboard(core.load(), weather)
            return self.send({**day, "remark": answers.remark(day)})
        if method == "GET" and parts in (["history"], ["day"], ["grid"], ["calendar"]):
            with core.LOCK:
                data = core.load()
                if parts == ["history"]:
                    days = 30 if query.get("days") == ["30"] else 7
                    return self.send(core.history_view(data, days))
                if parts == ["day"]:
                    return self.send(core.day_view(data, day or date.today().isoformat()))
                if parts == ["calendar"]:
                    view = "month" if query.get("view") == ["month"] else "week"
                    return self.send(core.calendar_view(data, view, day or date.today().isoformat()))
                return self.send(core.week_grid(data))
        body = self.body() if method in ("POST", "PUT") else {}
        with core.LOCK:
            data = core.load()
            result, changed = self.api(method, parts, body, data, day)
            if changed:
                core.save(data)
        self.send(result)

    def api(self, method, parts, body, data, day):
        """Everything that only reads or changes the data. Returns (reply, changed)."""
        head = parts[0] if parts else ""
        if method == "GET" and parts in (["classes"], ["events"]):
            if head == "events":
                names = core.subject_names(data)
                return [core.event_info(e, names) for e in data["events"]], False
            return data[head], False
        if method == "POST":
            if parts == ["quick"]:
                saved = quick_log(data, core.text(body, "message", limit=200))
                return (saved, True) if saved else ({"logged": None}, False)
            if parts == ["undo"]:
                return core.undo(data), True
            if parts == ["attendance", "all"]:
                return {"marked": core.mark_all_attended(data)}, True
            if parts == ["settings"]:
                return core.set_settings(data, body), True
            if parts == ["classes"]:
                item = core.add_class(data, body)
                return {**item, "warning": core.overlap_warning(data, item)}, True
            if parts == ["apply"]:
                added = core.apply_rows(data, body)
                settle(data, "Saved.")
                return {"added": added}, True
            if parts == ["discard"]:
                settle(data, "Discarded.")
                return {"ok": True}, True
            if parts == ["events"]:
                return core.add_event(data, body), True
            if len(parts) == 2 and head == "log":
                item = core.add_log(data, parts[1], body)
                if parts[1] == "study" and (name := core.subject_of(item, core.subject_names(data))):
                    item = {**item, "insight": core.subject_note(data, name)}
                return item, True
        if method in ("PUT", "DELETE"):
            if len(parts) == 2 and head in ("classes", "events"):
                kind, item_id = head, parts[1]
            elif len(parts) == 3 and head == "log" and parts[1] in core.LOG_KINDS:
                kind, item_id = parts[1], parts[2]
            else:
                raise ApiError("Not found", 404)
            if method == "DELETE":
                core.remove(data, kind, item_id, day)
                return {"ok": True}, True
            item = core.edit(data, kind, item_id, body, day)
            warning = core.overlap_warning(data, item) if kind == "classes" else ""
            return {**item, "warning": warning}, True
        raise ApiError("Not found", 404)

    def chat(self):
        """POST /api/chat {message}: {"reply", "by": "app" or "ai"}, or {"error"}."""
        message = core.text(self.body(), "message", limit=2000)
        with core.LOCK:
            data = core.load()
            command, _, rest = message.partition(" ")
            text = message
            if command.lower() == "/log" and rest.strip():
                reply, listed, text = None, "any", rest.strip()
            elif ai.status()["running"] and (quick.wants_save(message) or intake.is_change(message, data)):
                reply, listed = None, "any"
            else:
                reply = ai.command(data, message)
                listed = intake.kind_of(message) if reply is None else None
            if reply is None and not listed:
                saved = quick_log(data, message)  # logging sentences need no model
                reply = saved["logged"] if saved else None
                if reply is None and (intake.doubtful(message, data) or intake.should_list(message) and ai.status()["running"]):
                    listed = "log"
            if reply is not None:
                core.save(data)
                return self.send({"reply": reply, "by": "app", "model": data["settings"]["model"]})
            city = data["settings"]["city"]
        if listed:
            return self.listed(message, data, listed, text)
        weather = core.get_weather(city)  # outside the lock: slow when offline
        with core.LOCK:
            data = core.load()
            day = core.dashboard(data, weather)
        try:  # outside the lock, so the app stays usable while the model writes
            result = respond(message, data, day)
        except RuntimeError as e:
            return self.send({"error": str(e)})
        if result.get("listed"):
            return self.listed(message, data, "log", message)
        with core.LOCK:  # remember the exchange
            data = core.load()
            data["settings"]["model"] = result.get("model", data["settings"]["model"])
            remember(data, message, result["reply"])
            core.save(data)
        self.send(result)

    def listed(self, message, data, kind, text):
        """What was said in the chat comes back as a list to check; /api/apply saves it."""
        try:
            rows = intake.read(text, data, kind)
            if not rows and kind in ("class", "event"):
                kind = "any"
                rows = intake.read(text, data, kind)
        except RuntimeError as e:
            return self.send({"error": str(e)})
        one, many = {"class": ("class time", "class times"), "log": ("thing to log", "things to log"),
                     "event": ("exam or homework item", "exam or homework items"), "any": ("change", "changes")}[kind]
        reply = (f"I read {len(rows)} {one if len(rows) == 1 else many}. {PENDING}" if rows else
                 'I couldn\'t find anything to add. Try "Calculus Tuesday 10:10 to 12:00" or "Calculus exam on 8 January".')
        if kind in ("any", "log"):
            if missing := intake.left_out(text, rows):
                reply += f"\n⚠ Not in the list: {', '.join(missing)}. Add that separately."
            if skipped := intake.split_message(text, data, date.today())[2]:
                reply += f"\nNot tracked by CampusMate, so left out: {'; '.join(skipped)}."
        with core.LOCK:
            data = core.load()
            remember(data, message, reply)
            core.save(data)
        self.send({"reply": reply, "by": "ai", "classes": rows})

    def handle_any(self, method):
        try:
            self.route(method)
        except ApiError as e:
            self.send({"error": str(e)}, e.status)
        except ConnectionError:
            pass
        except Exception as e:  # one bad request must never kill the server
            self.send({"error": f"Server error: {e}"}, 500)

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def do_PUT(self):
        self.handle_any("PUT")

    def do_DELETE(self):
        self.handle_any("DELETE")


class Server(ThreadingHTTPServer):
    # Windows would otherwise let a second copy share the port, and the old one keeps answering
    allow_reuse_address = os.name != "nt"
    daemon_threads = True


# ---------------------------------------------------------------- starting up
def running(url):
    """True if a CampusMate server is already answering at this address."""
    try:
        with urllib.request.urlopen(url, timeout=3) as reply:
            return b"<title>CampusMate</title>" in reply.read(2000)
    except OSError:
        return False


def kill_old():
    """For copies that cannot be asked to stop: end the Python server.py processes using our port."""
    table = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, creationflags=ai.NO_WINDOW).stdout
    for line in table.splitlines():
        cells = line.split()
        if len(cells) == 5 and cells[1].rsplit(":", 1)[-1] == str(PORT) and cells[2] == "0.0.0.0:0":
            query = f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(cells[4])}').CommandLine"
            command = subprocess.run(["powershell", "-NoProfile", "-Command", query],
                                     capture_output=True, text=True, creationflags=ai.NO_WINDOW).stdout
            if "server.py" in command:
                subprocess.run(["taskkill", "/F", "/T", "/PID", cells[4]], capture_output=True, creationflags=ai.NO_WINDOW)


def close_old(url):
    """Close any CampusMate already running, so the newest code is the one that answers."""
    if not running(url):
        return
    print("Closing the CampusMate that was already running...")
    try:
        urllib.request.urlopen(urllib.request.Request(url + "/api/shutdown", data=b"{}"), timeout=3)
        time.sleep(2)  # let its window close
    except OSError:
        pass  # an older version without this request
    if os.name == "nt" and running(url):
        kill_old()
        time.sleep(1)


def use_log_file():
    """Started with no window (pythonw): what would be printed goes to campusmate.log instead."""
    if sys.stdout is None or sys.stderr is None:
        sys.stdout = sys.stderr = open(core.DATA_FILE.with_name("campusmate.log"), "w", encoding="utf-8", buffering=1)
        return True
    return False


def main():
    hidden = use_log_file()
    url = f"http://{HOST}:{PORT}"
    browser = "--no-browser" not in sys.argv
    close_old(url)
    try:
        server = Server((HOST, PORT), Handler)
    except OSError:
        problem = f"Port {PORT} is being used by another program, so CampusMate can't start."
        print(problem)
        if hidden and os.name == "nt":  # nobody can read a log they don't know about
            ctypes.windll.user32.MessageBoxW(None, problem, "CampusMate", 0x10)
        sys.exit(1)
    print(f"CampusMate running at {url}  (Quit from the Settings page)")
    print(ai.start_ollama())
    if browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBye!")
    finally:
        server.server_close()
        ai.stop_ollama()


if __name__ == "__main__":
    main()
