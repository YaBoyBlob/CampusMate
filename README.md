# CampusMate

An AI daily-life assistant for students. It shows your day (weather, classes, exams, homework, study, sport, spending, attendance) in your browser, with a local AI chat.

Group 27, Introduction to Programming

## Requirements

- **Python 3** (tested on 3.12). No `pip install` needed, it uses only the standard library.
- **Ollama** (optional, only for the AI): https://ollama.com
- Internet is only needed for the weather and for downloading the AI model.

## How to run

1. Unzip the folder.
2. Double-click `CampusMate.bat` (Windows), or run `python server.py` inside the folder.
3. Your browser opens http://127.0.0.1:8765. On Windows the app runs in the background with no terminal window. It quits a few seconds after you close its last browser tab, or with **Quit CampusMate** on the Settings page. Messages and errors go to `campusmate.log`.

Launching again closes the old copy first. The app starts Ollama for you if it is installed.

## Setting up the AI

```
ollama pull qwen3:8b
```

The model is about 5 GB and needs about the same amount of graphics memory, which is freed 5 minutes after your last question. If the chosen model isn't installed, the app switches to one that is.

| Command | What it does |
|---|---|
| `/log ...` | The AI reads it and shows a list to save |
| `/reset` | Clears the conversation |
| `/model` | Shows the current and installed models |
| `/model NAME` | Switches model |
| `/help` | Lists the commands |

The rest of the app works without Ollama.

### Who answers your question

- **Facts come from Python**, straight from your records: exams, homework, classes, rooms, attendance, study time, sport, spending and budget. With Ollama running, the AI only decides what the question is about, so you can word it your own way ("am I free on Saturday?", "how much did I spend in November?"). Python works out the days and the numbers. Without Ollama, the common wordings still work.
- **Study plans:** Python decides what to do first (late work, then work due soon, then exams) and the AI only words it.
- **Everything else goes to the AI**, and its reply is checked before you see it: dates, days, times, rooms and amounts must match your records, and it can't say you missed a class, reached a goal or saved something when you didn't. A reply that fails is replaced with a plain one from your records.

The check can't catch every mistake (an invented detail with no number in it can get through), so trust the cards. The AI can't save anything.

## First-time setup

- **Schedule:** add your classes (their names become your subjects), exams, homework and birthdays.
- **Settings:** set your city, currency, goals, budget and semester start date.

## Logging

Type a sentence on the Today page or in the chat. It is saved instantly, without the AI.

| You type | It logs |
|---|---|
| `studied calc 45 min` | 45 minutes of study for Calculus |
| `calculus 1 hour` | 1 hour of study for Calculus |
| `ran 20 min` | 20 minutes of sport |
| `spent 80 on lunch and 50 on dinner` | two purchases |
| `studied 2 hours yesterday` | yesterday's study |

A message saves instantly only when every part of it is understood. Anything else is shown as a list to check before it saves.

Saying `skipped physics on monday` or `i attended calculus today` in the chat marks that class. In the chat, other reports worded any way (`drank boba 65`, `i ate ramen 180`) are read by the AI into a list to check.

A time needs a unit (`studied chapter 5` asks how long). If something isn't saved, the app says why.

## Adding things by saying them

In the chat (needs Ollama), say classes, exams or homework in your own words:

- `calculus Tuesday and Thursday 10:10 to 12 in Delta 204`
- `calculus final on 8 January and the lab report is due next Friday`
- `lunch was 120 and then an hour and a half at the gym` (study, sport and spending; simple ones such as `spent 80 on lunch` are still saved instantly)

The AI reads it into a list, Python works out the dates and flags anything odd, and nothing is saved until you check the list and press **Save** (with Undo). Classes need a day and a clock time; exams and homework need a day. Put classes and exams in separate messages.

For anything messy, or to change a class, start with `/log`:

- `/log that class room is delta 207` ("that class" is the one last mentioned in the chat)
- `/log uhh lunch 90 and gym for like an hr`

Plain class lines such as `calculus Tuesday 17.00-19.00 room Delta 202` are read instantly, without the AI. Messier wording takes a few seconds.

`/log` can add logs, classes, exams and homework, and change a class's room, day or time. It cannot delete anything.

## Features

- A short note on the Today page about what matters now
- Subjects overview: study this week, next exam, homework and attendance for each class
- Homework checklist, and exam countdowns however far ahead
- Attendance per class (percentage of the classes you marked), with "mark all as attended" and an optional skip limit
- Week and month calendar: see attended, skipped and not marked classes and upcoming events; tap a date to mark attendance and add, edit or delete events
- Weekly timetable grid that highlights clashes
- History by week or month with goal lines, study per subject and spending per category
- Check and correct any past day
- Focus timer, undo for deletes, daily backups

## Files

| File | Job |
|---|---|
| `server.py` | Local web server |
| `core.py` | Saves data and does every calculation |
| `quick.py` | Reads logging sentences |
| `ask.py` | Answers questions however they are worded: the AI picks the topic, Python finds the days and numbers |
| `answers.py` | Answers factual questions, decides the study order, writes the Today note |
| `checker.py` | Checks AI replies against your records |
| `intake.py` | Reads classes, exams and homework said in the chat into a list to check |
| `ai.py` | Builds the AI prompt and talks to Ollama |
| `index.html` | The page you see (HTML, CSS, JavaScript) |
| `test_app.py` | Automated tests |

## Your data

- Everything, including the chat, is in `data.json` next to the code.
- **Don't share or commit `data.json`.** The included `.gitignore` already leaves it out.
- A copy is kept in `backups/` for each of the last 14 days of use. If `data.json` is damaged, the newest copy is restored.
- Only your own computer can connect. The weather lookup sends your city name to Open-Meteo.

## Working together

- We want the GitHub language bar to stay at least 50% Python. Put new logic in Python and keep `index.html` small.
- Before sharing changes, run `python -m unittest` and try the app.
