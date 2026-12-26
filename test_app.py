"""Automated tests. Run: python -m unittest -v   (they never touch your data.json)"""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import ai
import answers
import ask
import checker
import core
import intake
import quick
import server

WEATHER = {"ok": False, "error": "offline test"}
TODAY = date.today()


def ahead(days):
    return (TODAY + timedelta(days=days)).isoformat()


class TempData(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.real = core.DATA_FILE
        core.DATA_FILE = Path(self.dir.name) / "data.json"

    def tearDown(self):
        core.DATA_FILE = self.real
        self.dir.cleanup()


class CloseTests(TempData):
    def test_app_quits_when_the_last_page_closes(self):
        stopped, saved = threading.Event(), (server.CLOSE_AFTER, server.PHONE)
        server.CLOSE_AFTER, server.PHONE = 0.2, False
        try:
            server.page_open("a")
            server.page_open("b")
            server.page_closed("a", stopped.set)
            self.assertFalse(stopped.wait(0.5))
            server.page_closed("b", stopped.set)
            server.page_open("b")  # a reload
            self.assertFalse(stopped.wait(0.5))
            server.page_closed("b", stopped.set)
            self.assertTrue(stopped.wait(2))
        finally:
            server.CLOSE_AFTER, server.PHONE = saved


class AskTests(TempData):
    DAY = date(2026, 12, 24)  # a Thursday

    def test_the_days_a_question_means(self):
        for text, first, last in (
                ("how much did I spend in November?", (2026, 11, 1), (2026, 11, 30)),
                ("do I have class next Monday?", (2026, 12, 28), (2026, 12, 28)),
                ("did I go to class on Monday?", (2026, 12, 21), (2026, 12, 21)),
                ("what's due next week", (2026, 12, 28), (2027, 1, 3)),
                ("how much did I spend in the last 3 days", (2026, 12, 22), (2026, 12, 24)),
                ("anything due before friday", (2026, 12, 24), (2026, 12, 25)),
                ("how much did I study today and yesterday", (2026, 12, 23), (2026, 12, 24)),
                ("any exams in january?", (2027, 1, 1), (2027, 1, 31)),
                ("下週要考什麼", (2026, 12, 28), (2027, 1, 3)),
                ("十一月讀了多久", (2026, 11, 1), (2026, 11, 30))):
            self.assertEqual(ask.dates(text, self.DAY), (date(*first), date(*last)), text)
        self.assertIsNone(ask.dates("when is physics", self.DAY))

    def test_answers_use_the_days_asked_about(self):
        data = core.load()
        core.add_class(data, {"name": "Physics", "day": TODAY.weekday(), "start": "10:00", "end": "12:00"})
        core.add_log(data, "expenses", {"amount": 70, "note": "lunch", "date": ahead(-1)})
        day = core.dashboard(data, WEATHER)
        self.assertIn("70", ask.answer("spending", "what did I spend yesterday", data, day))
        self.assertIn("Physics", ask.answer("classes", "when is physics", data, day))
        self.assertIsNone(ask.answer("chat", "hello there", data, day))

    def test_changes_and_work_on_a_report(self):
        data = core.load()
        core.add_class(data, {"name": "Linear Algebra", "day": 2, "start": "09:00", "end": "11:00"})
        self.assertTrue(intake.is_change("linear algebra moved to room 301", data))
        self.assertFalse(intake.is_change("did linear algebra move rooms?", data))
        rows = intake.split_message("spent 3 hours on the lab report", data, TODAY)[0]
        self.assertEqual([(r["kind"], r["number"]) for r in rows], [("study", 180)])

    def test_follow_up_keeps_topic_and_days(self):
        chat = [{"role": "user", "content": "how much did i spend last month"}, {"role": "assistant", "content": "..."}]
        base, asked = ask.follow_up("what about food", chat, self.DAY)
        self.assertEqual(base, "how much did i spend last month")
        self.assertEqual(ask.dates(asked, self.DAY), (date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(ask.follow_up("when is physics", chat, self.DAY), ("when is physics",) * 2)

    def test_attendance_said_in_chat_is_marked(self):
        data = core.load()
        lesson = core.add_class(data, {"name": "Physics", "day": TODAY.weekday(), "start": "10:00", "end": "12:00"})
        self.assertIn("skipped", server.mark_attendance(data, "i skipped physics today"))
        self.assertEqual(core.day_view(data, TODAY.isoformat())["lessons"][0]["attendance"], "skipped", lesson)
        self.assertIsNone(server.mark_attendance(data, "did I skip physics?"))
        self.assertIsNone(server.mark_attendance(data, "i might skip physics"))

    def test_more_ways_of_saying_things(self):
        parse = lambda t: [(k, f.get("amount"), f.get("note")) for k, f in quick.parse(t)]
        self.assertEqual(parse("took the mrt 35"), [("expenses", "35", "mrt")])
        self.assertFalse(intake.has(intake.NOT_TRACKED, "got lunch 90 from 7-11"))
        self.assertFalse(intake.has(intake.NOT_TRACKED, "bought sleep mask 200"))
        self.assertTrue(intake.has(intake.NOT_TRACKED, "got 500 from mom"))
        rows = intake.split_message("yesterday i had lunch for 90, dinner 120", core.load(), TODAY)
        self.assertNotIn(TODAY.isoformat(), [r["date"] for r in rows[0]])


class QuickLogTests(unittest.TestCase):
    NOW = datetime(2026, 1, 7, 12, 30)  # a Wednesday
    CLASSES = ["Calculus", "I2P Lab", "Introduction to Programming", "Linear Algebra"]

    def parse(self, text, currency="$"):
        return quick.parse(text, self.NOW, currency, self.CLASSES)

    def lengths(self, text):
        return [fields["minutes"] for _, fields in self.parse(text)]

    def test_many_phrasings(self):
        for text, kind, length in (
                ("studied 45 min python", "study", 45), ("studied python 45 min", "study", 45),
                ("I studied for 1.5 hours", "study", 90), ("studied chapter 3 for 1 hour", "study", 60),
                ("studied chapter 5 for 30 min", "study", 30), ("1 hour of studying", "study", 60),
                ("studied 45", "study", 45), ("calculus 45 min", "study", 45), ("spent 1 hour on calc", "study", 60),
                ("spent 3 hours studying calculus", "study", 180), ("ran 20 minutes", "sport", 20),
                ("did 30 min of yoga", "sport", 30), ("went to the gym for 1 hour", "sport", 60),
                ("went for a 30 min run", "sport", 30), ("played basketball for an hour", "sport", 60)):
            found = self.parse(text)
            self.assertIsNotNone(found, text)
            self.assertEqual((found[0][0], found[0][1]["minutes"]), (kind, length), text)

    def test_numbers_in_a_topic_are_not_minutes(self):
        for text in ("studied chapter 5", "studied page 45", "studied python 45", "ran 5 km"):
            self.assertIsNone(self.parse(text), text)
            self.assertTrue(quick.needs_detail(text, self.CLASSES), text)
        self.assertIn("add a unit", quick.needs_detail("studied python 45"))
        self.assertIn("how long", quick.needs_detail("studied chapter 5"))

    def test_dates(self):
        self.assertEqual(self.parse("studied 2 hours yesterday")[0][1]["date"], "2026-01-06")
        self.assertEqual(self.parse("ran 20 min on monday")[0][1]["date"], "2026-01-05")
        for text in ("study 2 hours tomorrow", "spent 80 on lunch tomorrow"):
            with self.assertRaises(quick.Future):
                self.parse(text)

    def test_a_weekday_about_the_topic_is_not_the_log_date(self):
        for text in ("studied 2 hours for my exam on friday", "studied 2 hours for tomorrow's quiz",
                     "studied 2 hours for the quiz tomorrow"):
            self.assertNotIn("date", self.parse(text)[0][1], text)
        self.assertEqual(self.parse("studied for 2 hours on friday")[0][1]["date"], "2026-01-02")

    def test_two_days_in_one_sentence(self):
        first, second = self.parse("studied 1 hour yesterday and 2 hours today")
        self.assertEqual((first[1]["minutes"], first[1]["date"]), (60, "2026-01-06"))
        self.assertEqual((second[1]["minutes"], second[1].get("date")), (120, None))
        self.assertEqual({f["date"] for _, f in self.parse("yesterday, studied 1 hour and ran 20 min")}, {"2026-01-06"})
        with self.assertRaises(quick.MixedDays):
            self.parse("studied 1 hour yesterday, ran 20 min and spent 80 today")

    def test_several_items_and_currencies(self):
        found = self.parse("spent 80 on lunch and 50 on dinner")
        self.assertEqual([(f["amount"], f["period"]) for _, f in found], [("80", "noon"), ("50", "night")])
        self.assertEqual([k for k, _ in self.parse("studied 1 hour and ran 20 min")], ["study", "sport"])
        self.assertEqual(self.lengths("studied 1 hour calculus and 30 min physics"), [60, 30])
        self.assertEqual(self.parse("spent £20 on lunch", "£")[0][1]["amount"], "20")
        self.assertEqual(self.parse("spent NTD 1,200 on books", "NTD")[0][1]["amount"], "1200")

    def test_normal_chat_is_left_alone(self):
        for text in ("I went to bed at 2 and feel tired", "I studied really hard and I'm tired",
                     "spent 3 hours watching netflix", "had a meeting for 2", "netflix 2 hours"):
            self.assertIsNone(self.parse(text), text)
            self.assertIsNone(quick.needs_detail(text, self.CLASSES), text)
            self.assertFalse(quick.unreadable_report(text), text)

    def test_feelings_after_a_log_are_ignored(self):
        self.assertEqual(self.parse("studied 2 hours and feel tired"), [("study", {"minutes": 120, "note": ""})])

    def test_questions_are_not_logged(self):
        for text in ("should I study 2 hours?", "how long did I study", "studied 2 hours, is that ok?",
                     "what should I eat", "study tips", "spent too much", "did i study yesterday"):
            self.assertIsNone(self.parse(text), text)

    def test_requests_to_save_are_recognised(self):
        self.assertTrue(quick.wants_save("add calculus homework due friday"))
        self.assertTrue(quick.wants_save("can you log that"))
        self.assertFalse(quick.wants_save("remind me what I have tomorrow"))


class CheckerTests(unittest.TestCase):
    DAY = {"settings": {"currency": "NTD"}, "subject_names": ["Calculus", "I2P Lab", "Linear Algebra"],
           "study": {"minutes": 45, "goal": 180}, "events_today": [], "events_upcoming": [{"title": "Calculus final"}],
           "homework": {"open": [{"title": "Lab report", "subject": "I2P Lab", "days": -2}]},
           "subjects": [{"name": "Calculus", "skipped": 0}]}
    FACTS = """Today is Wednesday 2026-12-23, the time is 04:00.
Next class, today: Linear Algebra 13:30-15:20 in room Delta 105.
- Linear Algebra: 30m studied this week
Study today: 45m of a 3h 0m goal (2h 15m still to go).
Spending today: NTD70 of a NTD100 budget.
tomorrow, Thursday 2026-12-24
1. Calculus final (Calculus): in 12 days, Monday 2027-01-04
1. Lab report (I2P Lab): already late, its deadline passed 2 days ago"""

    def problems(self, answer):
        return checker.unsupported(answer, self.FACTS, self.DAY)

    def test_answers_that_match_the_records_are_kept(self):
        for text in ("Your Calculus final is in 12 days, on 4 January.", "Linear Algebra is at 13:30 in Delta 105.",
                     "You spent NTD70 today.", "You have 2 hours and 15 minutes left to study today.",
                     "Your lab report is late; its deadline passed 2 days ago.", "Try 25-minute focus sessions.",
                     "You haven't marked any classes as skipped.", "Calculus final 在 12 天後（1月4日）。"):
            self.assertEqual(self.problems(text), [], text)

    def test_wrong_answers_are_caught(self):
        for text in ("Your final is on 4 December.", "The final is in 10 days.", "You spent NTD900.",
                     "Linear Algebra is at 14:00.", "It is in room Delta 999.", "Study 30 minutes of Linear Algebra.",
                     "You missed all classes this week.", "You have attended 0 classes.",
                     "Submit the lab report before the deadline.", "I've logged it for you.", "已經幫你記錄了。", ""):
            self.assertTrue(self.problems(text), text)

    def test_due_days_belong_to_the_work_they_are_about(self):
        day = {**self.DAY, "homework": {"open": [{"title": "Lab report", "subject": "I2P Lab", "days": -2},
                                                 {"title": "Exercise sheet 3", "subject": "Calculus", "days": 1}]}}
        facts = self.FACTS + "\nExercise sheet 3 (Calculus): due tomorrow"
        for text, ok in (("You have the Lab report overdue, and Exercise sheet 3 is due tomorrow.", True),
                         ("Your lab report is late. Linear Algebra is today.", True),
                         ("Finish exercise sheet 3, which is due today.", False),
                         ("Your lab report is due tomorrow.", False),
                         ("Try to study Linear Algebra for 30 minutes.", False),
                         ("Your study total for Linear Algebra is 30 minutes.", True),
                         ("Your lab report is twelve days late.", True),
                         ("Your lab report is ten days late.", False),
                         ("You haven't studied Calculus or Linear Algebra this week.", False)):
            day["subjects"] = [{"name": "Linear Algebra", "skipped": 0, "week_minutes": 30}]
            self.assertEqual(not checker.unsupported(text, facts, day), ok, text)

    def test_chinese_word_order_and_translated_titles(self):
        day = {**self.DAY, "homework": {"open": [{"title": "Lab report", "subject": "I2P Lab", "days": -2},
                                                 {"title": "Exercise sheet 3", "subject": "Calculus", "days": 1}]}}
        facts = self.FACTS + "\nExercise sheet 3 (Calculus): due tomorrow"
        text = "先完成遲交兩天的 I2P Lab 報告，接著做明天截止的 Calculus Exercise sheet 3。"
        self.assertEqual(checker.unsupported(text, facts, day), [])
        self.assertTrue(checker.unsupported("Exercise sheet 3 has a deadline today.", facts, day))
        steps = [{"kind": "late", "title": "Lab report", "subject": "I2P Lab", "days": -2},
                 {"kind": "due", "title": "Exercise sheet 3", "subject": "Calculus", "days": 1}]
        self.assertEqual(checker.out_of_order(text, steps), [])

    def test_goals_are_not_claimed_early(self):
        for text in ("You've already completed most of today's study goal.", "加油，你已經完成了今天大部分的學習目標。",
                     "You have reached your study goal."):
            self.assertTrue(self.problems(text), text)
        for text in ("You haven't reached your study goal yet.", "2 hours and 15 minutes to go to reach your goal."):
            self.assertEqual(self.problems(text), [], text)

    def test_nothing_is_promised(self):
        for text in ("You've studied enough to pass.", "You will definitely pass!", "你已經讀得夠了。", "你一定會及格的。"):
            self.assertTrue(self.problems(text), text)
        for text in ("You've got this, trust your preparation.", "That is not enough to pass yet.", "你一定可以的！"):
            self.assertEqual(self.problems(text), [], text)

    def test_missed_class_is_fine_once_one_is_marked_skipped(self):
        day = {**self.DAY, "subjects": [{"name": "Calculus", "skipped": 1}]}
        self.assertEqual(checker.unsupported("You skipped a Calculus class.", self.FACTS, day), [])

    def test_a_rephrased_plan_must_keep_the_order(self):
        steps = [{"kind": "late", "title": "Lab report", "subject": "I2P Lab", "days": -2},
                 {"kind": "due", "title": "Exercise sheet 3", "subject": "Calculus", "days": 1},
                 {"kind": "exam", "title": "Calculus final", "subject": "Calculus", "days": 12}]
        self.assertEqual(checker.out_of_order("Do your lab report, then exercise sheet 3, then study Calculus.", steps), [])
        self.assertTrue(checker.out_of_order("Do exercise sheet 3, then your lab report.", steps))
        self.assertTrue(checker.out_of_order("Study for Calculus.", steps))
        self.assertTrue(checker.out_of_order("Finish the lab report, then study Calculus.", steps))

    def test_saving_claims_are_recognised(self):
        self.assertTrue(checker.claims_to_save("I've added it to your homework list."))
        self.assertFalse(checker.claims_to_save("Added together, you spent 130."))
        self.assertFalse(checker.claims_to_save("I can't save anything."))


class AnswerTests(TempData):
    def setUp(self):
        super().setUp()
        data = core.load()
        data["settings"]["currency"] = "NTD"
        weekday = TODAY.weekday()
        core.add_class(data, {"name": "Calculus", "day": (weekday + 1) % 7, "start": "10:10", "end": "12:00",
                              "room": "Delta 204", "added": ahead(-14)})
        core.add_class(data, {"name": "Linear Algebra", "day": weekday, "start": "00:00", "end": "23:59",
                              "added": ahead(-14)})
        for title, kind, days, subject in (("Calculus final", "exam", 12, ""), ("Lab report", "homework", -2, "I2P Lab"),
                                           ("Exercise sheet 3", "homework", 1, "Calculus")):
            core.add_event(data, {"title": title, "type": kind, "date": ahead(days), "subject": subject})
        core.add_log(data, "study", {"minutes": 90, "subject": "Calculus"})
        core.add_log(data, "expenses", {"amount": 70, "note": "lunch"})
        self.data = data
        self.day = core.dashboard(data, WEATHER)

    def ask(self, question):
        return answers.answer(question, self.data, self.day)

    def test_factual_questions_are_answered_from_the_records(self):
        for question, words in (("When is my next exam?", "Calculus final, in 12 days"),
                                ("Is my lab report late?", "2 days late"), ("What homework is due?", "2 to do"),
                                ("Which room is calculus in?", "Delta 204"), ("What class do I have next?", "Calculus"),
                                ("How much did I spend on food today?", "NTD70"),
                                ("How long have I studied calculus this week?", "1h 30m"),
                                ("What do I have tomorrow?", "Exercise sheet 3"), ("How was my week?", "1h 30m studied"),
                                ("Am I doing enough for the calculus final?", "1h 30m"),
                                ("How long should I spend on it?", "can't tell"),
                                ("我下次考試是什麼時候？", "12 天後"), ("我有哪些作業？", "Lab report")):
            self.assertIn(words, self.ask(question) or "", question)

    def test_money_comparisons_and_neglected_subjects(self):
        self.assertIn("NTD150 would put you NTD", self.ask("Can I afford a NTD150 dinner tonight?"))
        self.assertIn("NTD20 fits", self.ask("Can I afford a NTD20 coffee?"))
        self.assertIn("Last week (full)", self.ask("Compare my study this week with last week."))
        neglected = self.ask("Which subject am I neglecting?")
        self.assertIn("Linear Algebra", neglected)
        self.assertNotIn("Calculus", neglected)
        for question in ("Compare integrals vs derivatives", "What is child neglect?"):
            self.assertIsNone(self.ask(question), question)

    def test_yesterday_and_the_skip_limit(self):
        core.add_log(self.data, "study", {"minutes": 47, "date": ahead(-1)})
        for question in ("Did I study yesterday?", "How much did I study yesterday?"):
            self.assertIn("47m yesterday", self.ask(question), question)
        self.assertIn("don't know", self.ask("How many classes can I skip?"))
        self.day["settings"]["skip_limit"] = 3
        self.assertIn("Calculus: 3 of 3 skips left", self.ask("How many calculus classes can I skip?"))

    def test_a_past_day_is_read_from_the_records(self):
        on = TODAY - timedelta(days=2)
        core.add_class(self.data, {"name": "Physics", "day": on.weekday(), "start": "08:00", "end": "09:00",
                                   "added": ahead(-14)})
        core.add_log(self.data, "study", {"minutes": 64, "date": on.isoformat()})
        core.add_log(self.data, "expenses", {"amount": 86, "note": "dinner", "date": on.isoformat()})
        self.day = core.dashboard(self.data, WEATHER)
        name = core.WEEKDAYS[on.weekday()]
        for question in (f"What did I do on {name}?", f"what did i do last {name}", f"How was {name}?",
                         f"Did I have class on {name}?", f"Tell me about what I did on {name}"):
            reply = self.ask(question) or ""
            for part in ("Physics", "1h 4m", "NTD86"):
                self.assertIn(part, reply, question)
        self.assertIn("1h 4m", self.ask("前天我做了什麼？"))
        self.assertIsNone(self.ask("What should I do on Monday?"))

    def test_holidays_months_and_single_days(self):
        core.add_log(self.data, "expenses", {"amount": 33, "note": "bus", "date": "2026-12-21"})
        core.add_log(self.data, "study", {"minutes": 25, "date": "2026-11-10"})
        day = {**self.day, "date": "2026-12-23"}
        reply = answers.answer("Do I have class on Christmas?", self.data, day)
        self.assertEqual(reply, answers.answer("Do I have class on December 25?", self.data, day))
        self.assertIn("25m in November", answers.answer("How much did I study last month?", self.data, day))
        self.assertIn("NTD33 on Mon 21 Dec", answers.answer("How much did I spend on 21 December?", self.data, day))
        self.assertIn("Last week (", answers.answer("What did I do last week?", self.data, day))

    def test_mark_all_attended_and_undo(self):
        marked = core.mark_all_attended(self.data)
        self.assertTrue(marked)
        self.assertEqual(core.mark_all_attended(self.data), 0)
        core.undo(self.data)
        self.assertEqual(core.mark_all_attended(self.data), marked)

    def test_awkward_log_sentences(self):
        def saved(text):
            found = quick.parse(text, currency="NTD")
            return found and [(k, f.get("minutes") or f.get("amount")) for k, f in found]
        for text, expected in (("studied 1 hour and a half", ("study", 90)), ("studied 1h30", ("study", 90)),
                               ("studied 2 and a half hours", ("study", 150)),
                               ("played badminton with friends for 1 hour", ("sport", 60)),
                               ("bought headphones 500", ("expenses", "500")), ("coffee 30", ("expenses", "30"))):
            self.assertEqual(saved(text), [expected], text)
        self.assertIsNone(saved("bought iphone 5"))
        self.assertTrue(quick.unsaved_activity("read 30 min"))
        for text in ("help me plan 2 hours of study", "I have 2 hours free", "What can I do in 30 min"):
            self.assertFalse(quick.unsaved_activity(text), text)

    def test_unmarked_classes_are_never_called_missed(self):
        for question in ("Did I miss any classes?", "Which class have I skipped the most?"):
            reply = self.ask(question)
            self.assertIn("aren't marked", reply)
            self.assertNotIn("You missed", reply)
        self.assertIn("isn't marked", self.ask("Did I go to linear algebra today?"))

    def test_advice_and_chat_are_left_to_the_ai(self):
        for question in ("I'm so stressed about everything", "Explain what a derivative is", "I have an exam tomorrow",
                         "How should I prepare for the calculus final?", "Is it a good idea to skip tomorrow's class?",
                         "Where is the library?", "What should I study tonight?"):
            self.assertIsNone(self.ask(question), question)

    def test_the_study_order_is_late_then_due_then_exams(self):
        self.assertEqual([s["title"] for s in answers.plan(self.day)], ["Lab report", "Exercise sheet 3", "Calculus final"])
        self.assertTrue(answers.wants_plan("What should I study tonight?"))
        self.assertFalse(answers.wants_plan("What should I eat tonight?"))
        self.assertIn("2 days late", answers.remark(self.day))


class CoreTests(TempData):
    def add_class(self, data, name="Calculus", day=0, start="09:00", end="10:00", **more):
        return core.add_class(data, {"name": name, "day": day, "start": start, "end": end, **more})

    def test_times_are_padded_so_they_sort(self):
        self.assertEqual(self.add_class(core.load(), start="9:30", end="10:00")["start"], "09:30")

    def test_subjects_are_matched_to_classes(self):
        names = ["Calculus", "I2P Lab", "Introduction to Programming", "Linear Algebra"]
        for text, name in (("calc", "Calculus"), ("Calculus final", "Calculus"), ("itp", "Introduction to Programming"),
                           ("i2p", "Introduction to Programming"), ("i2p lab", "I2P Lab"), ("LA homework", "Linear Algebra"),
                           ("algebra", "Linear Algebra"), ("programming", "Introduction to Programming"),
                           ("python", ""), ("calculus and algebra", "")):
            self.assertEqual(core.match_subject(text, names), name, text)

    def test_edit_delete_undo(self):
        data = core.load()
        item = core.add_log(data, "study", {"minutes": 30, "note": "a"})
        core.edit(data, "study", item["id"], {"minutes": 40})
        log = core.day_log(data, TODAY.isoformat())["study"]
        self.assertEqual((log[0]["minutes"], log[0]["note"], log[0]["id"]), (40, "a", item["id"]))
        core.remove(data, "study", item["id"])
        self.assertEqual(log, [])
        core.undo(data)
        self.assertEqual(len(log), 1)

    def test_a_past_day_can_be_seen_corrected_and_moved(self):
        data = core.load()
        item = core.add_log(data, "study", {"minutes": 30, "date": ahead(-1)})
        self.assertEqual(core.day_view(data, ahead(-1))["study"]["minutes"], 30)
        core.edit(data, "study", item["id"], {"minutes": 50, "date": ahead(-2)}, ahead(-1))
        self.assertEqual(core.day_view(data, ahead(-1))["study"]["entries"], [])
        self.assertEqual(core.day_view(data, ahead(-2))["study"]["minutes"], 50)

    def test_bad_edit_keeps_the_original(self):
        data = core.load()
        item = self.add_class(data)
        with self.assertRaises(core.ApiError):
            core.edit(data, "classes", item["id"], {"end": "08:00"})
        self.assertEqual(data["classes"][0]["end"], "10:00")

    def test_renaming_a_class_keeps_its_study_time(self):
        data = core.load()
        klass = self.add_class(data, "Calc")
        core.add_log(data, "study", {"minutes": 30, "subject": "Calc"})
        core.edit(data, "classes", klass["id"], {"name": "Calculus"})
        self.assertEqual(core.day_log(data, TODAY.isoformat())["study"][0]["subject"], "Calculus")

    def test_homework_can_be_ticked_off(self):
        data = core.load()
        self.add_class(data)
        item = core.add_event(data, {"title": "Calculus exercise 3", "type": "homework", "date": ahead(1)})
        self.assertEqual(core.dashboard(data, WEATHER)["homework"]["open"][0]["subject"], "Calculus")
        core.edit(data, "events", item["id"], {"done": True})
        found = core.dashboard(data, WEATHER)["homework"]
        self.assertEqual((len(found["open"]), found["done"][0]["done_on"]), (0, TODAY.isoformat()))
        core.edit(data, "events", item["id"], {"done": False})
        self.assertEqual(len(core.dashboard(data, WEATHER)["homework"]["open"]), 1)

    def test_unmarked_classes_count_in_attendance(self):
        data = core.load()
        yesterday = TODAY - timedelta(days=1)
        klass = self.add_class(data, day=yesterday.weekday(), added=ahead(-15))
        mark = {"class_id": klass["id"], "status": "attended", "date": yesterday.isoformat()}
        core.add_log(data, "attendance", mark)
        row = core.class_attendance(data)[0]
        self.assertEqual((row["attended"], row["unmarked"], row["held"]), (1, 2, 3))
        core.add_log(data, "attendance", {**mark, "status": "cancelled", "date": ahead(-8)})
        self.assertEqual(core.class_attendance(data)[0]["held"], 2)

    def test_editing_an_older_class_keeps_its_attendance(self):
        data = core.load()
        data["logs"][ahead(-20)] = {}
        day = (TODAY - timedelta(days=1)).weekday()
        data["classes"].append({"id": "old1", "name": "calc", "day": day, "start": "09:00", "end": "10:00", "room": ""})
        core.add_log(data, "study", {"minutes": 30, "subject": "calc"})
        before = core.class_attendance(data)[0]["held"]
        core.edit(data, "classes", "old1", {"name": "Calc", "room": "A1"})
        self.assertEqual(core.class_attendance(data)[0]["held"], before)
        self.assertEqual(core.subject_cards(data)[0]["week_minutes"], 30)

    def test_timetable_grid_shows_clashes_side_by_side(self):
        data = core.load()
        self.add_class(data, "A", 0, "09:00", "11:00")
        self.add_class(data, "B", 0, "10:00", "12:00")
        self.add_class(data, "C", 1, "09:00", "10:00")
        grid = core.week_grid(data)
        monday, tuesday = grid["days"][0]["items"], grid["days"][1]["items"]
        self.assertEqual([(c["lane"], c["lanes"], c["clash"]) for c in monday], [(0, 2, True), (1, 2, True)])
        self.assertEqual((tuesday[0]["lanes"], tuesday[0]["clash"], len(grid["clashes"])), (1, False, 1))
        self.assertEqual(len(grid["days"]), 5)

    def test_history_breakdown_and_comparison(self):
        data = core.load()
        self.add_class(data)
        core.add_log(data, "study", {"minutes": 180, "note": "calc"})
        core.add_log(data, "study", {"minutes": 60, "date": ahead(-7)})
        core.add_log(data, "expenses", {"amount": 80, "note": "lunch"})
        core.add_log(data, "expenses", {"amount": 25, "note": "bus"})
        week = core.history(data)
        self.assertEqual((len(week["days"]), week["streak"], week["previous"]["study"]), (7, 1, 60))
        self.assertEqual(week["subjects"], [{"name": "Calculus", "value": 180}])
        self.assertEqual([c["name"] for c in week["categories"]], ["Food", "Transport"])
        self.assertEqual(len(core.history(data, 30)["days"]), 30)

    def test_exams_stay_visible_however_far_away(self):
        data = core.load()
        self.add_class(data, room="Delta 204")
        core.add_event(data, {"title": "Calculus final", "type": "exam", "date": ahead(200)})
        found = core.dashboard(data, WEATHER)
        self.assertEqual(found["events_upcoming"][0]["days"], 200)
        self.assertEqual(found["subjects"][0]["exam"]["days"], 200)
        prompt = ai.system_prompt(found)
        self.assertIn(ahead(200), prompt)
        self.assertIn("Delta 204", prompt)

    def test_night_is_not_sunny(self):
        self.assertEqual(core.sky(0, 0)[0], "🌙")
        self.assertEqual(core.sky(0, 1)[0], "☀️")
        self.assertEqual(core.sky(63, 0)[1], "Rain")

    def test_damaged_file_is_restored_from_backup(self):
        data = core.load()
        data["settings"]["city"] = "Hsinchu"
        core.save(data)
        core.save(data)  # second save makes today's backup
        core.DATA_FILE.write_text("{broken", encoding="utf-8")
        self.assertEqual(core.load()["settings"]["city"], "Hsinchu")


class ServerTests(TempData):
    def setUp(self):
        super().setUp()
        self.weather, core.get_weather = core.get_weather, lambda city: WEATHER  # no network in tests
        self.ai = ai.status, ai.generate
        ai.status = lambda: {"running": False, "models": []}  # never the real model in tests
        self.old = server.PORT, server.PHONE, server.is_local
        self.httpd = server.Server((server.HOST, 0), server.Handler)
        server.PORT = self.httpd.server_address[1]
        server._failures.clear()
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        server.PORT, server.PHONE, server.is_local = self.old
        core.get_weather = self.weather
        ai.status, ai.generate = self.ai
        super().tearDown()

    def call(self, method, path, body=None, headers=None):
        request = urllib.request.Request(
            f"http://{server.HOST}:{server.PORT}/api/{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:
                self.cookie = reply.headers.get("Set-Cookie", "")
                return reply.status, json.loads(reply.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_quick_log_edit_delete_undo(self):
        status, saved = self.call("POST", "quick", {"message": "studied 25 min"})
        self.assertEqual((status, saved["kind"]), (200, "study"))
        path = f"log/study/{saved['id']}"
        self.assertEqual(self.call("PUT", path, {"minutes": 50})[1]["minutes"], 50)
        self.assertEqual(self.call("DELETE", path)[0], 200)
        self.assertEqual(self.call("POST", "undo")[1]["minutes"], 50)

    def test_logging_says_something_useful(self):
        self.call("POST", "classes", {"name": "Calculus", "day": 0, "start": "09:00", "end": "10:00"})
        self.call("POST", "events", {"title": "Calculus final", "type": "exam", "date": ahead(12)})
        reply = self.call("POST", "quick", {"message": "studied calc 40 min"})[1]["logged"]
        self.assertIn("Calculus: 40m this week", reply)
        self.assertIn("in 12 days", reply)
        added = self.call("POST", "log/study", {"minutes": 20, "subject": "Calculus"})[1]
        self.assertIn("1h 0m this week", added["insight"])

    def test_nothing_is_saved_without_saying_so(self):
        for text, words in (("studied chapter 5", "how long"), ("add calculus homework", "can't save"),
                            ("study 2 hours tomorrow", "hasn't happened")):
            status, reply = self.call("POST", "chat", {"message": text})
            self.assertEqual(status, 200)
            self.assertIn(words, reply["reply"], text)
        self.assertEqual(core.day_log(core.load(), TODAY.isoformat())["study"], [])
        self.assertEqual(len(core.load()["chat"]), 6)
        self.assertEqual(self.call("POST", "log/study", {"minutes": 5, "date": "2999-01-01"})[0], 400)

    def fake_model(self, reply):
        ai.status = lambda: {"running": True, "models": ["qwen3:8b"]}
        ai.generate = lambda model, system, history: reply

    def test_chat_checks_the_model_before_showing_it(self):
        self.call("POST", "events", {"title": "Lab report", "type": "homework", "date": ahead(-2)})
        self.fake_model("Start with your lab report, which is late.")
        reply = self.call("POST", "chat", {"message": "What should I study tonight?"})[1]
        self.assertEqual((reply["by"], reply["reply"]), ("ai", "Start with your lab report, which is late."))
        self.fake_model("Study 3 hours of physics before the deadline.")
        reply = self.call("POST", "chat", {"message": "What should I study tonight?"})[1]
        self.assertEqual(reply["by"], "app")
        self.assertIn("Lab report", reply["reply"])
        self.fake_model("You missed all your classes.")
        reply = self.call("POST", "chat", {"message": "I'm so stressed about everything"})[1]
        self.assertEqual(reply["by"], "app")
        self.assertNotIn("missed all", reply["reply"])
        self.assertNotIn("missed all", core.load()["chat"][-1]["content"])

    def test_lookups_and_plans_work_without_the_model(self):
        ai.status = lambda: {"running": False, "models": []}
        self.assertEqual(self.call("POST", "chat", {"message": "What homework is due?"})[1]["by"], "app")
        self.assertEqual(self.call("POST", "chat", {"message": "What should I study tonight?"})[1]["by"], "app")
        self.assertIn("remark", self.call("GET", "dashboard")[1])
        self.assertEqual(self.call("POST", "warm")[0], 200)

    def test_the_default_model_is_qwen_not_the_newest_download(self):
        ai.status = lambda: {"running": True, "models": ["gemma4:e4b", "qwen3.5:9b", "qwen3:8b"]}
        self.assertEqual(ai.usable_model(core.load()["settings"]["model"]), "qwen3:8b")
        self.assertEqual(ai.usable_model("llama3.2"), "qwen3:8b")
        self.assertEqual(ai.usable_model("gemma4:e4b"), "gemma4:e4b")

    def test_past_day_api(self):
        item = self.call("POST", "log/sport", {"minutes": 20, "date": ahead(-3)})[1]
        self.assertEqual(self.call("GET", f"day?date={ahead(-3)}")[1]["sport"]["minutes"], 20)
        self.call("PUT", f"log/sport/{item['id']}?date={ahead(-3)}", {"minutes": 30, "date": ahead(-4)})
        self.assertEqual(self.call("GET", f"day?date={ahead(-4)}")[1]["sport"]["minutes"], 30)
        self.assertEqual(len(self.call("GET", "history?days=30")[1]["days"]), 30)
        self.assertEqual(self.call("GET", "grid")[1]["start"], 8)

    def test_other_websites_are_refused(self):
        self.assertEqual(self.call("GET", "classes", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.call("POST", "undo", headers={"Origin": "http://evil.example"})[0], 403)

    def test_a_phone_needs_the_code(self):
        server.PHONE, server.is_local = True, lambda ip: False  # pretend we are another device
        self.assertEqual(self.call("GET", "classes")[0], 401)
        code = server.phone_settings()["code"]
        wrong = "000000" if code != "000000" else "111111"
        self.assertEqual(self.call("POST", "login", {"code": wrong})[0], 401)
        self.assertEqual(self.call("POST", "login", {"code": code})[0], 200)
        cookie = {"Cookie": self.cookie.split(";")[0]}
        self.assertEqual(self.call("GET", "classes", headers=cookie)[0], 200)
        self.assertEqual(self.call("GET", "phone", headers=cookie)[0], 403)
        self.assertEqual(self.call("POST", "shutdown", {}, headers=cookie)[0], 403)
        self.assertEqual(self.call("GET", "classes", headers={"Cookie": "campusmate=forged"})[0], 401)

    def test_guessing_the_code_is_slowed_down(self):
        server.PHONE, server.is_local = True, lambda ip: False
        code = server.phone_settings()["code"]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.call("POST", "login", {"code": wrong})
        self.assertEqual(self.call("POST", "login", {"code": code})[0], 429)

    def test_other_devices_are_refused_without_phone_mode(self):
        server.is_local = lambda ip: False
        self.assertEqual(self.call("GET", "classes")[0], 403)


class IntakeTests(TempData):
    def test_only_told_timetables_are_picked_up(self):
        for text in ("calculus tuesday 10:10 to 12 in Delta 204", "add physics on monday at 2",
                     "can you add calculus mon 9-11?", "禮拜一下午三點有程式設計"):
            self.assertTrue(intake.is_timetable(text), text)
        for text in ("What do I have Monday at 2?", "studied 2 hours on monday", "calculus exam friday at 10:00",
                     "I have class on Monday", "spent 80 on lunch"):
            self.assertFalse(intake.is_timetable(text), text)

    def test_doubtful_times_are_flagged_and_duplicates_unticked(self):
        have = [{"name": "Art", "day": 4, "start": "09:00", "end": "12:00"}]
        rows = intake.check([{"name": "physics", "days": ["Monday"], "start": "2", "end": "14:50", "room": ""},
                             {"name": "Art", "days": ["Friday"], "start": "09:00", "end": "12", "room": ""}],
                            "add physics on monday at 2", have)
        self.assertEqual(rows[0]["end"], "")
        rows = intake.check([{"name": "physics", "days": ["Monday"], "start": "2", "end": "", "room": ""},
                             {"name": "Art", "days": ["Friday"], "start": "09:00", "end": "12", "room": ""}],
                            "physics monday at 2, art friday 9 to 12", have)
        self.assertEqual((rows[0]["name"], rows[0]["start"], rows[0]["end"]), ("Physics", "14:00", ""))
        self.assertIn("needs an end time", rows[0]["notes"])
        self.assertFalse(rows[1]["add"])

    def test_deadlines_are_told_apart_from_questions(self):
        for text in ("calculus exam on friday", "lab report due 8 January", "add a quiz tomorrow", "下週五有微積分考試"):
            self.assertEqual(intake.kind_of(text), "event", text)
        for text in ("When is my exam on friday?", "help me study for the exam tomorrow", "I finished my homework today",
                     "I'm stressed about the test tomorrow", "what homework is due tomorrow"):
            self.assertIsNone(intake.kind_of(text), text)

    def test_python_works_out_the_dates(self):
        wednesday = date(2026, 12, 23)
        for words, expected in (("tomorrow", "2026-12-24"), ("Friday", "2026-12-25"), ("next Friday", "2027-01-01"),
                                ("下週五", "2027-01-01"), ("8 January", "2027-01-08"), ("Jan 8th", "2027-01-08"),
                                ("in 2 weeks", "2027-01-06"), ("12/28", "2026-12-28"), ("soon", "")):
            self.assertEqual(intake.due_date(words, wednesday)[0], expected, words)

    def test_events_are_added_together_and_undone_together(self):
        data = core.load()
        rows = intake.check_events([{"title": "calculus final", "type": "exam", "subject": "", "when": "tomorrow"},
                                    {"title": "essay", "type": "homework", "subject": "", "when": "whenever"}],
                                   [], ["Calculus"], TODAY)
        self.assertEqual((rows[0]["title"], rows[0]["subject"], rows[1]["notes"]),
                         ("Calculus final", "Calculus", ["needs a date"]))
        core.add_events(data, {"events": [{**rows[0], "type": "exam"}]})
        again = intake.check_events([{"title": "Calculus final", "type": "exam", "when": "tomorrow"}],
                                    data["events"], [], TODAY)
        self.assertFalse(again[0]["add"])
        core.undo(data)
        self.assertEqual(data["events"], [])

    def test_logs_the_patterns_miss_are_checked_and_undoable(self):
        self.assertEqual([k for k, _ in quick.parse("spend 120ntd, did 1h of sports", currency="NTD")],
                         ["expenses", "sport"])
        self.assertTrue(intake.is_log("lunch set me back 120 and then 1h at the gym"))
        for text in ("How much did I spend?", "I need 2 hours to study", "help me plan 1h of sport"):
            self.assertFalse(intake.is_log(text), text)
        rows = intake.check_logs([{"kind": "expenses", "number": 999, "what": "lunch", "when": ""},
                                  {"kind": "sport", "number": 60, "what": "gym", "when": "yesterday"}],
                                 "lunch was 120, gym 1h yesterday", [], TODAY)
        self.assertEqual((rows[0]["notes"], rows[1]["notes"], rows[1]["date"]), (["you didn't type this number"], [], ahead(-1)))
        zh = intake.check_logs([{"kind": "study", "number": 120, "what": "微積分", "when": "今天"}], "今天讀了兩小時", [], TODAY)
        self.assertEqual(zh[0]["notes"], [])
        data = core.load()
        core.add_logs(data, {"logs": rows})
        core.undo(data)
        self.assertFalse(any(log[k] for log in data["logs"].values() for k in core.LOG_KINDS))

    def test_log_command_changes_a_class_and_one_undo_takes_all_back(self):
        data = core.load()
        for day in (0, 3):
            core.add_class(data, {"name": "Introduction to Programming", "day": day, "start": "14:20", "end": "15:10"})
        item = {"action": "change_class", "name": "introduction to programming", "day": "Thursday", "start": "14:20",
                "new_room": "delta 207", "new_day": "Friday", "new_start": "09:00"}
        rows = intake.sort_out([item, {"action": "expenses", "number": 90, "name": "lunch"}],
                               "that class room is in delta 207, lunch 90", data, TODAY)
        self.assertEqual([(r["kind"], r.get("room"), r.get("day"), r.get("start")) for r in rows[:1]],
                         [("change", "Delta 207", 3, "14:20")])
        data["chat"] = [{"role": "assistant", "content": "Next class: Introduction to Programming 14:20, tomorrow."}]
        wrong = {"action": "change_class", "name": "Calculus", "new_room": "delta 207"}
        self.assertEqual([r["start"] for r in intake.sort_out([wrong], "that class room is delta 207", data, TODAY)],
                         ["14:20"])
        before = json.dumps(data["classes"])
        core.apply_rows(data, {"rows": rows})
        self.assertEqual(data["classes"][1]["room"], "Delta 207")
        core.undo(data)
        self.assertEqual(json.dumps(data["classes"]), before)
        self.assertFalse(any(log["expenses"] for log in data["logs"].values()))
        with self.assertRaises(core.ApiError):
            core.apply_rows(data, {"rows": rows + [{"kind": "exam", "title": "x", "date": ""}]})
        self.assertEqual(json.dumps(data["classes"]), before)

    def test_plain_class_lines_need_no_model(self):
        text = "calculus tuesday 17.00 - 19.00 room delta 202, calculus thurday 17.00 - 19.00 room delta 202"
        rows = intake.read(text, core.load(), "any")
        self.assertEqual([(r["name"], r["day"], r["start"], r["end"], r["room"]) for r in rows],
                         [("Calculus", 1, "17:00", "19:00", "Delta 202"), ("Calculus", 3, "17:00", "19:00", "Delta 202")])
        self.assertEqual(len(intake.plain_classes("linear algebra mon and wed 1:30pm-3:20pm")[0]["days"]), 2)
        for text in ("calc moved to friday 9 to 11", "calculus tuesday 10 to 12, lunch 90", "physics monday at 2"):
            self.assertIsNone(intake.plain_classes(text), text)

    def test_log_reads_what_it_can_without_the_model(self):
        data = core.load()
        def both(text):
            rows, rest, _ = intake.split_message(text, data, TODAY)
            return [(r["kind"], r["number"]) for r in rows], rest
        self.assertEqual(both("spend 120ntd, did 1h of sports"), ([("expenses", 120.0), ("sport", 60)], ""))
        self.assertEqual(both("spend 120ntd did 1h of sports"), ([("expenses", 120.0), ("sport", 60)], ""))
        self.assertEqual(both("physics exam next friday and i paid 90 for lunch")[0], [("expenses", 90.0)])
        self.assertEqual(both("physics exam next friday, lunch was 90"),
                         ([("expenses", 90.0)], "physics exam next friday"))
        self.assertEqual(intake.split_message("slept 8 hours, got 500 from mom", data, TODAY)[:2], ([], ""))
        self.assertEqual(intake.check_logs([{"kind": "study", "number": 60, "what": "", "when": ""}] * 4, "hello", [], TODAY), [])
        self.assertEqual(intake.left_out("lunch 90, gym 1h", [{"kind": "sport", "number": 60}]), ["90"])
        birthday = intake.sort_out([{"action": "birthday", "name": "mom's birthday", "when": "january 5"}],
                                   "mom's birthday january 5", data, TODAY)
        self.assertEqual((birthday[0]["kind"], birthday[0]["date"][5:]), ("birthday", "01-05"))
        room = intake.class_changes({"name": "Physics", "new_room": "Physics 204"}, "physics room is 204",
                                    [{"id": "a", "name": "Physics", "day": 0, "start": "09:00", "end": "10:00", "room": ""}])
        self.assertEqual(room[0]["room"], "204")

    def test_past_dates_and_common_phrases_are_logged_correctly(self):
        def parse(text):
            found = quick.parse(text, now=datetime(2026, 12, 23, 12), currency="NTD", subjects=["Calculus", "Linear Algebra"])
            return found and [(k, f.get("minutes") or f.get("amount"), f.get("date")) for k, f in found]
        for text in ("studied calc 45 min on 20 dec", "studied calc 45 min 12/20"):
            self.assertEqual(parse(text), [("study", 45, "2026-12-20")], text)
        with self.assertRaises(quick.Vague):
            parse("studied calc 45 min last week")
        for text, expected in (("45 min of calculus", ("study", 45)), ("just finished 45 min of calc", ("study", 45)),
                               ("bike 20 min", ("sport", 20)), ("studied two hours", ("study", 120)),
                               ("bubble tea 65", ("expenses", "65")), ("studied calc for two hours", ("study", 120))):
            self.assertEqual((parse(text) or [("", 0, None)])[0][:2], expected, text)
        self.assertEqual([m for _, m, _ in parse("studied calculus and linear algebra 1 hour each")], [60, 60])
        for text in ("didn't study", "did not spend 50"):
            self.assertIsNone(parse(text), text)

    def test_money_with_a_currency_stays_in_the_list(self):
        for text, number in (("uh dinner was 150 ntd", 150), ("$5 coffee", 5), ("花了80元吃午餐", 80)):
            rows = intake.check_logs([{"kind": "expenses", "number": number, "what": "", "when": ""}], text, [], TODAY)
            self.assertEqual([(r["number"], r["add"]) for r in rows], [(number, True)], text)

    def test_only_fully_understood_messages_save_without_a_list(self):
        data = core.load()
        data["settings"]["currency"] = "NTD"
        core.add_class(data, {"name": "Calculus", "day": 0, "start": "10:00", "end": "11:00"})
        core.add_class(data, {"name": "Physics", "day": 1, "start": "10:00", "end": "11:00"})
        day = date(2026, 12, 23)
        for text in ("studied calc 45 min and slept 8 hours", "studied calc 45 min, watched netflix 2 hours",
                     "studied calc 45 min, hit the gym for an hour", "studied calc chapter 3/4 for 45 min",
                     "studied calc 45 min on the 20th"):
            self.assertFalse(intake.understood(text, data, day), text)
        for text in ("studied calc 45 min", "spent 80 on lunch and 50 on dinner", "studied calc 45 min 20/12",
                     "studied calc 2 hours and physics 45 min", "bike 20 min",
                     "studied calc 2 hours and physics 45"):
            self.assertTrue(intake.understood(text, data, day), text)
        noon = datetime(2026, 12, 23, 12)
        for text in ("studied calc 45 min and slept 8 hours", "studied calc 45 min, watched netflix 2 hours"):
            found = quick.parse(text, now=noon, subjects=["Calculus"]) or []
            self.assertNotIn(480 if "slept" in text else 120, [f.get("minutes") for _, f in found], text)
        self.assertEqual(quick.parse("studied calc 45 min 20/12", now=noon, subjects=["Calculus"])[0][1]["date"],
                         "2026-12-20")
        self.assertNotIn("date", (quick.parse("studied calc chapter 3/4 for 45 min", now=noon) or [(0, {})])[0][1])
        self.assertEqual(intake.clauses("studied calc 45 min and slept 8 hours"), ["studied calc 45 min", "slept 8 hours"])

    def test_bulk_add_is_all_or_nothing_and_undoable(self):
        data = core.load()
        good = {"name": "Physics", "day": "0", "start": "10:00", "end": "11:00"}
        with self.assertRaises(core.ApiError):
            core.add_classes(data, {"classes": [good, {**good, "end": "09:00"}]})
        self.assertEqual(data["classes"], [])
        core.add_classes(data, {"classes": [good]})
        core.undo(data)
        self.assertEqual(data["classes"], [])


class CalendarTests(unittest.TestCase):
    def test_week_and_month(self):
        today = date.today()
        data = {"settings": {"semester_start": "", "study_goal_hours": 2, "sport_goal_minutes": 30, "daily_budget": 200},
                "classes": [], "events": [], "logs": {}}
        klass = core.add_class(data, {"name": "Calculus", "day": today.weekday(), "start": "00:00", "end": "00:01",
                                      "added": (today - timedelta(days=7)).isoformat()})
        core.add_log(data, "attendance", {"class_id": klass["id"], "status": "skipped",
                                          "date": (today - timedelta(days=7)).isoformat()})
        core.add_event(data, {"type": "exam", "title": "Final", "date": today.isoformat()})
        week = core.calendar_view(data, "week", today.isoformat())
        self.assertEqual(len(week["days"]), 7)
        day = week["days"][today.weekday()]
        self.assertEqual([c["name"] for c in day["classes"]], ["Calculus"])
        self.assertEqual(day["events"][0]["title"], "Final")
        self.assertEqual(week["attendance"]["unmarked"], 1)
        month = core.calendar_view(data, "month", today.isoformat())
        self.assertEqual(len(month["days"]) % 7, 0)
        self.assertEqual(sum(d["inside"] and d["date"] == today.isoformat() for d in month["days"]), 1)


class CarriedDayTests(unittest.TestCase):
    def test_yesterday_carries_to_a_part_without_digits(self):
        data = {"classes": [], "events": [], "logs": {}, "settings": {"currency": "$"}}
        today = date.today()
        rows = intake.split_message("yesterday had lunch 90 and jogged for half an hour", data, today)[0]
        self.assertEqual({r["date"] for r in rows}, {(today - timedelta(days=1)).isoformat()})


if __name__ == "__main__":
    unittest.main()
