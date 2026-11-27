from functools import wraps

from flask import redirect, render_template, session

def apology(message, code=400):
    """Render an apology page with a message and HTTP status code."""
    return render_template("apology.html", message=message, code=code), code

def login_required(f):
    """Redirect to /login unless a user is logged in."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get("user_id") is None:
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated_function

def fmt_minutes(minutes):
    """Format minutes as '1h 30m', '2h' or '45m'."""
    minutes = int(minutes or 0)
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h}h {m}m"
    if h:
        return f"{h}h"
    return f"{m}m"
