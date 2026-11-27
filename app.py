import os
import sqlite3
from datetime import date, timedelta

from cs50 import SQL
from flask import Flask, flash, redirect, render_template, request, session
from flask_session import Session
from werkzeug.security import check_password_hash, generate_password_hash

from helpers import apology, fmt_minutes, login_required
from planner import generate_plan, score

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "planner.db")

app = Flask(__name__)
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
app.config["SESSION_FILE_DIR"] = os.path.join(BASE_DIR, "flask_session")
Session(app)

app.jinja_env.filters["hm"] = fmt_minutes

def init_db():
    """Create planner.db from schema.sql if the tables don't exist yet."""
    with open(os.path.join(BASE_DIR, "schema.sql")) as f, sqlite3.connect(DB_PATH) as conn:
        conn.executescript(f.read())

init_db()
db = SQL(f"sqlite:///{DB_PATH}")

def today():
    """Today's date. TODAY can be set in config to test with a fixed date."""
    fixed = app.config.get("TODAY")
    return date.fromisoformat(fixed) if fixed else date.today()

@app.after_request
def after_request(response):
    """Don't cache responses (same as CS50 Finance)."""
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Expires"] = 0
    response.headers["Pragma"] = "no-cache"
    return response

@app.context_processor
def inject_today():
    return {"today_iso": today().isoformat()}

# Planning helpers (the bridge between the database and planner.py)

def rebuild_plan(user_id):
    """Delete planned sessions from today on and rerun the planner from today.

    Done and missed sessions are never touched. Missed minutes per course are
    passed to the planner, which boosts those courses so the time is caught up. Time already marked done or
    missed today is taken off today's budget so the day isn't double-booked.
    Returns the number of sessions created.
    """
    start = today()
    start_iso = start.isoformat()

    user = db.execute("SELECT daily_hours FROM users WHERE id = ?", user_id)[0]
    courses = db.execute(
        "SELECT c.id, c.units, c.difficulty, c.confidence, c.exam_date, "
        "COALESCE(SUM(CASE WHEN s.status = 'missed' THEN s.minutes END), 0) AS missed "
        "FROM courses c LEFT JOIN sessions s ON s.course_id = c.id "
        "WHERE c.user_id = ? AND c.exam_date > ? GROUP BY c.id", user_id, start_iso)
    used = db.execute(
        "SELECT COALESCE(SUM(minutes), 0) AS m FROM sessions "
        "WHERE user_id = ? AND date = ? AND status IN ('done', 'missed')",
        user_id, start_iso)[0]["m"]

    plan = generate_plan(courses, user["daily_hours"], start, minutes_used_today=used)

    db.execute("BEGIN TRANSACTION")
    try:
        db.execute("DELETE FROM sessions WHERE user_id = ? AND status = 'planned' AND date >= ?",
                   user_id, start_iso)
        for s in plan:
            db.execute("INSERT INTO sessions (user_id, course_id, date, minutes) VALUES (?, ?, ?, ?)",
                       user_id, s["course_id"], s["date"], s["minutes"])
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return len(plan)


def read_course_form(form):
    """Validate the add/edit course form. Returns (data, error)."""
    code = form.get("code", "").strip().upper()
    title = form.get("title", "").strip()
    if not code:
        return None, "must provide a course code"
    if len(code) > 20 or len(title) > 100:
        return None, "course code or title is too long"

    try:
        units = int(form.get("units", ""))
        difficulty = int(form.get("difficulty", ""))
        confidence = int(form.get("confidence", ""))
    except ValueError:
        return None, "units, difficulty and confidence must be whole numbers"
    if not 1 <= units <= 6:
        return None, "credit units must be between 1 and 6"
    if not 1 <= difficulty <= 5 or not 1 <= confidence <= 5:
        return None, "difficulty and confidence must be between 1 and 5"

    try:
        exam_date = date.fromisoformat(form.get("exam_date", ""))
    except ValueError:
        return None, "must provide a valid exam date"
    if exam_date < today():
        return None, "exam date cannot be in the past"

    return {"code": code, "title": title or None, "units": units, "difficulty": difficulty,
            "confidence": confidence, "exam_date": exam_date.isoformat()}, None

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    confirmation = request.form.get("confirmation", "")

    if not username:
        return apology("must provide a username")
    if not password:
        return apology("must provide a password")
    if password != confirmation:
        return apology("passwords do not match")
    if len(password) < 6:
        return apology("password must be at least 6 characters")
    if db.execute("SELECT id FROM users WHERE username = ?", username):
        return apology("username already taken")

    user_id = db.execute("INSERT INTO users (username, hash) VALUES (?, ?)",
                         username, generate_password_hash(password))
    session.clear()
    session["user_id"] = user_id
    session["username"] = username
    flash("Welcome to ExamPace! Start by adding your courses.")
    return redirect("/courses")


@app.route("/login", methods=["GET", "POST"])
def login():
    session.clear()
    if request.method == "GET":
        return render_template("login.html")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    if not username:
        return apology("must provide a username", 403)
    if not password:
        return apology("must provide a password", 403)

    rows = db.execute("SELECT * FROM users WHERE username = ?", username)
    if len(rows) != 1 or not check_password_hash(rows[0]["hash"], password):
        return apology("invalid username and/or password", 403)

    session["user_id"] = rows[0]["id"]
    session["username"] = rows[0]["username"]
    return redirect("/")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

# R5 (Today screen): today's sessions, countdown, per-course progress
@app.route("/")
@login_required
def index():
    uid = session["user_id"]
    t = today().isoformat()

    todays = db.execute(
        "SELECT s.id, s.minutes, s.status, c.code, c.title FROM sessions s "
        "JOIN courses c ON c.id = s.course_id "
        "WHERE s.user_id = ? AND s.date = ? ORDER BY s.minutes DESC", uid, t)

    upcoming = db.execute(
        "SELECT id, code, title, exam_date FROM courses WHERE user_id = ? AND exam_date >= ? "
        "ORDER BY exam_date, code", uid, t)
    for c in upcoming:
        c["days_left"] = (date.fromisoformat(c["exam_date"]) - today()).days

    progress = db.execute(
        "SELECT c.code, c.exam_date, "
        "COALESCE(SUM(s.minutes), 0) AS planned, "
        "COALESCE(SUM(CASE WHEN s.status = 'done' THEN s.minutes END), 0) AS done, "
        "COALESCE(SUM(CASE WHEN s.status = 'missed' THEN s.minutes END), 0) AS missed "
        "FROM courses c LEFT JOIN sessions s ON s.course_id = c.id "
        "WHERE c.user_id = ? GROUP BY c.id ORDER BY c.exam_date, c.code", uid)
    for p in progress:
        p["pct"] = round(100 * p["done"] / p["planned"]) if p["planned"] else 0

    has_courses = bool(db.execute("SELECT 1 FROM courses WHERE user_id = ? LIMIT 1", uid))
    has_plan = bool(db.execute("SELECT 1 FROM sessions WHERE user_id = ? LIMIT 1", uid))

    return render_template("index.html", todays=todays, upcoming=upcoming, progress=progress,
                           next_exam=upcoming[0] if upcoming else None,
                           has_courses=has_courses, has_plan=has_plan,
                           today_total=sum(s["minutes"] for s in todays),
                           today_done=sum(s["minutes"] for s in todays if s["status"] == "done"))

# R2: courses
@app.route("/courses", methods=["GET", "POST"])
@login_required
def courses():
    uid = session["user_id"]

    if request.method == "POST":
        data, error = read_course_form(request.form)
        if error:
            return apology(error)
        db.execute(
            "INSERT INTO courses (user_id, code, title, units, exam_date, difficulty, confidence) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)", uid, data["code"], data["title"], data["units"],
            data["exam_date"], data["difficulty"], data["confidence"])
        flash(f"Added {data['code']}. Generate your plan when your courses are in.")
        return redirect("/courses")

    rows = db.execute("SELECT * FROM courses WHERE user_id = ? ORDER BY exam_date, code", uid)
    t = today()
    for c in rows:
        c["score"] = score(c)
        c["days_left"] = (date.fromisoformat(c["exam_date"]) - t).days
    hours = db.execute("SELECT daily_hours FROM users WHERE id = ?", uid)[0]["daily_hours"]
    return render_template("courses.html", courses=rows, daily_hours=hours)


@app.route("/courses/<int:course_id>/edit", methods=["GET", "POST"])
@login_required
def edit_course(course_id):
    uid = session["user_id"]
    rows = db.execute("SELECT * FROM courses WHERE id = ? AND user_id = ?", course_id, uid)
    if not rows:
        return apology("course not found", 404)

    if request.method == "GET":
        return render_template("edit_course.html", course=rows[0])

    data, error = read_course_form(request.form)
    if error:
        return apology(error)
    db.execute(
        "UPDATE courses SET code = ?, title = ?, units = ?, exam_date = ?, difficulty = ?, "
        "confidence = ? WHERE id = ? AND user_id = ?", data["code"], data["title"], data["units"],
        data["exam_date"], data["difficulty"], data["confidence"], course_id, uid)
    flash(f"Updated {data['code']}. Regenerate your plan to apply the change.")
    return redirect("/courses")


@app.route("/courses/<int:course_id>/delete", methods=["POST"])
@login_required
def delete_course(course_id):
    uid = session["user_id"]
    rows = db.execute("SELECT code FROM courses WHERE id = ? AND user_id = ?", course_id, uid)
    if not rows:
        return apology("course not found", 404)
    # Deleting a course also deletes its sessions.
    db.execute("DELETE FROM sessions WHERE course_id = ? AND user_id = ?", course_id, uid)
    db.execute("DELETE FROM courses WHERE id = ? AND user_id = ?", course_id, uid)
    flash(f"Deleted {rows[0]['code']} and its sessions. Regenerate your plan to share out the freed time.")
    return redirect("/courses")

# R3: daily hours
@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    uid = session["user_id"]
    if request.method == "POST":
        try:
            hours = float(request.form.get("daily_hours", ""))
        except ValueError:
            return apology("daily hours must be a number")
        if not 0.5 <= hours <= 12:
            return apology("daily hours must be between 0.5 and 12")
        db.execute("UPDATE users SET daily_hours = ? WHERE id = ?", hours, uid)
        flash(f"Daily study time set to {fmt_minutes(hours * 60)}. Regenerate your plan to apply it.")
        return redirect(request.form.get("next") or "/settings")

    hours = db.execute("SELECT daily_hours FROM users WHERE id = ?", uid)[0]["daily_hours"]
    return render_template("settings.html", daily_hours=hours)

# R4: generate plan
@app.route("/generate", methods=["POST"])
@login_required
def generate():
    uid = session["user_id"]
    upcoming = db.execute("SELECT 1 FROM courses WHERE user_id = ? AND exam_date > ? LIMIT 1",
                          uid, today().isoformat())
    if not upcoming:
        return apology("no upcoming exams to plan for: add a course with a future exam date first")
    count = rebuild_plan(uid)
    if count == 0:
        flash("No sessions fit before your exams. Try increasing your daily hours.", "warning")
    else:
        flash(f"Plan generated: {count} study sessions.")
    return redirect("/timetable")

# R5: timetable
@app.route("/timetable")
@login_required
def timetable():
    uid = session["user_id"]
    t = today().isoformat()
    show_past = request.args.get("past") == "1"

    rows = db.execute(
        "SELECT s.id, s.date, s.minutes, s.status, c.code, c.title, c.id AS course_id "
        "FROM sessions s JOIN courses c ON c.id = s.course_id "
        "WHERE s.user_id = ? ORDER BY s.date, s.minutes DESC, c.code", uid)
    exams = db.execute("SELECT code, exam_date FROM courses WHERE user_id = ?", uid)

    days = {}
    for r in rows:
        days.setdefault(r["date"], {"sessions": [], "exams": []})["sessions"].append(r)
    for e in exams:
        days.setdefault(e["exam_date"], {"sessions": [], "exams": []})["exams"].append(e["code"])

    hidden_past = 0
    timeline = []
    for d in sorted(days):
        if d < t and not show_past:
            hidden_past += 1
            continue
        info = days[d]
        day = date.fromisoformat(d)
        timeline.append({
            "date": d,
            "label": day.strftime("%a %d %b"),
            "is_today": d == t,
            "is_past": d < t,
            "sessions": info["sessions"],
            "exams": sorted(info["exams"]),
            "total": sum(s["minutes"] for s in info["sessions"]),
        })

    return render_template("timetable.html", timeline=timeline, hidden_past=hidden_past,
                           show_past=show_past, has_sessions=bool(rows))

# R6 + R7: mark done / missed, rebalance on missed
@app.route("/sessions/<int:session_id>/status", methods=["POST"])
@login_required
def set_status(session_id):
    uid = session["user_id"]
    status = request.form.get("status")
    if status not in ("done", "missed"):
        return apology("invalid status")

    rows = db.execute("SELECT date, status FROM sessions WHERE id = ? AND user_id = ?", session_id, uid)
    if not rows:
        return apology("session not found", 404)
    if rows[0]["date"] > today().isoformat():
        return apology("you can only mark today's or past sessions")

    db.execute("UPDATE sessions SET status = ? WHERE id = ? AND user_id = ?", status, session_id, uid)

    if status == "missed":
        rebuild_plan(uid)
        flash("Session marked missed. Your plan has been rebalanced from today.", "warning")
    else:
        flash("Nice work Brethren! Session marked done.")

    back = request.form.get("next", "/timetable")
    return redirect(back if back.startswith("/") and not back.startswith("//") else "/timetable")

if __name__ == "__main__":
    app.run(debug=True)
