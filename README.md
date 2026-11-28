# ExamPace
#### Video Demo: https://youtu.be/cRk-sjZ7DOc
#### Description:

ExamPace is a Flask web app that turns a student's exam dates, course weights and self-rated confidence into a day-by-day revision timetable, then rebuilds that timetable whenever a study session is missed.

## What it does and who it is for
Nigerian university students often sit eight to ten exams in two or three weeks. Most of us plan revision by hand, or not at all, so weak courses get too little time and late exams get crammed. ExamPace is for any student with several exams coming up who can study a fixed number of hours a day. You tell it your courses once; it tells you what to study today, counts down to your next exam and shows how much of each course's planned time you have actually done.

## How to use it
1. Register and log in.
2. On **Courses**, add each course: code, optional title, credit units (1–6), exam date, difficulty (1–5) and how confident you feel (1–5).
3. On **Settings**, set how many hours a day you can study (default 4).
4. Press **Generate plan**. The **Timetable** shows every day up to your last exam, with today highlighted and exam days marked.
5. Each day, mark sessions **Done** or **Missed**. Marking one missed rebalances the rest of your plan automatically.

## Try it
**Live version:** <https://YOUR-USERNAME.pythonanywhere.com>
**Source code:** <https://github.com/AJeremiahalbert/ExamPace>

To run it locally:

    git clone https://github.com/AJeremiahalbert/ExamPace.git
    cd ExamPace
    pip install -r requirements.txt
    flask run

Then open http://127.0.0.1:5000. `planner.db` is created on first run, so there is no setup step.

## Files

**app.py** holds the Flask app and its eleven routes: register, login and logout; the Today page (`/`); course add, edit and delete; settings; `/generate`; the timetable; and `/sessions/<id>/status`. It also contains `rebuild_plan`, the bridge between the database and the planner: it reads the user's courses and how many minutes they have missed per course, deletes planned sessions from today onwards, calls the planner and saves the new sessions inside one transaction. Every query is filtered by `session["user_id"]` and uses `?` placeholders, and every form is validated on the server even where the HTML already has `required` or `min`/`max`.

**planner.py** is the planning algorithm. It has no Flask or SQL in it, so it can be tested on its own: running `python planner.py` runs every planner check from my test plan (budgets never exceeded, the 2-hour cap, the exam-eve rule, empty input and so on).

**helpers.py** contains `login_required`, `apology` and a small filter that formats minutes as "1h 30m".

**schema.sql** defines the three tables (`users`, `courses`, `sessions`) with CHECK constraints on the 1–5 and 1–6 ranges and the session status, cascading deletes, and an index on `sessions(user_id, date)` so the timetable query stays fast. The app creates `planner.db` from it on first run.

**templates/** holds the Jinja pages. `layout.html` is the Bootstrap 5 shell with the navbar and flash messages. `index.html` is the Today screen: next-exam countdown, today's sessions and per-course progress bars. `courses.html` and `edit_course.html` share their form fields through `course_fields.html`. `timetable.html` groups sessions by day and reuses `session_row.html` for the Done/Missed buttons, which only appear on today's and past sessions. `settings.html`, `register.html`, `login.html` and `apology.html` complete the set.

**static/styles.css** adds a small colour theme and the phone-friendly day cards on top of Bootstrap.

**requirements.txt** lists the packages the app needs: Flask, Flask-Session and the cs50 library.

**.gitignore** keeps generated and private files out of the repository: `__pycache__/`, the `flask_session/` login-session files and `planner.db`. The database holds real users' data, so it should never be published. Because the app rebuilds the tables from `schema.sql`, a fresh copy still runs.

The live version runs on **PythonAnywhere**. I chose it over hosts like Render because the app keeps everything in one SQLite file, and some free hosts wipe files on every restart, which would delete users' plans.

## The planning algorithm and its design choices
Each course gets a base score: `units × difficulty × (6 − confidence)`. I **multiply rather than add** because the factors should reinforce each other: a heavy, hard course I feel lost in should dominate, while a course that is light *or* easy *or* well understood should drop sharply. Adding would let one large factor hide the others. I use **6 − confidence** so that confidence 1 to 5 becomes a need of 5 to 1; it never reaches zero, so no course is ever ignored completely. In practice, a light course I feel confident about may only get its exam eve, because its share of a normal day falls under the 30-minute minimum.

On each day the score is multiplied by `1 + 1/d`, where d is the days left until that exam, so urgency grows as the exam gets closer. The day's hours are shared among courses in proportion to these weights. On the **day before an exam** that course gets the whole day (split equally if two exams fall on the same day). No course gets more than **2 hours** on a normal day, because long single-subject blocks have diminishing returns and the cap stops one weak course from swallowing every other subject. Sessions are rounded to 15 minutes, and anything under 30 minutes is dropped and its time given to the top-weighted course.

When a session is missed, I **regenerate rather than shift**. Shifting the missed session to tomorrow would push everything back and could collide with an exam eve; regenerating from today always produces a valid plan. Because the base formula has no memory, a regenerated plan would otherwise be identical, so each course's weight is also multiplied by a **catch-up factor** of `1 + missed/240` (at most ×2), which wins back missed time over the coming days. A course already at the 2-hour cap cannot catch up beyond it, which I accept as the price of the cap. The missed total also never resets, so a course stays boosted even after the lost time has been made up.

## What I would add next
Making the catch-up boost fade once missed time has been recovered; a CGPA tracker on the 5-point scale feeding into priority; a calendar view; and `.ics` and PDF export of the timetable.

## AI use
I used Claude (Anthropic) as a coding assistant. It helped draft parts of `app.py` and `planner.py` and helped me debug errors while building.I chose the features, designed the planning rules and reviewed and tested all the code myself.
