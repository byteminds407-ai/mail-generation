import os
import urllib.parse
import requests

from flask import Flask, jsonify, redirect, request, session
from flask_cors import CORS
from dotenv import load_dotenv

from database import get_db, init_db
from gmail_service import fetch_emails
from nlp_service import extract_tasks

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-me")
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = False  # Set True in production with HTTPS
app.config["PERMANENT_SESSION_LIFETIME"] = 86400

FRONTEND_URL         = os.getenv("FRONTEND_URL", "http://localhost:5173")
GOOGLE_CLIENT_ID     = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REDIRECT_URI  = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:5000/api/auth/callback")

CORS(app, origins=[FRONTEND_URL], supports_credentials=True)


# ─── Auth ─────────────────────────────────────────────────────────────────────

@app.get("/api/auth/health")
def health():
    return jsonify({"status": "ok", "service": "ByteMinds Flask Backend"})


@app.get("/api/auth/login")
def login():
    scope = " ".join([
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
    ])
    params = {
        "client_id":     GOOGLE_CLIENT_ID,
        "redirect_uri":  GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope":         scope,
        "access_type":   "offline",
        "prompt":        "consent",
    }
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)
    return redirect(url)


@app.get("/api/auth/callback")
def callback():
    code = request.args.get("code")
    if not code:
        return redirect(FRONTEND_URL + "/?error=missing_code")
    try:
        token_resp = requests.post("https://oauth2.googleapis.com/token", data={
            "code":          code,
            "client_id":     GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "redirect_uri":  GOOGLE_REDIRECT_URI,
            "grant_type":    "authorization_code",
        })
        token_data   = token_resp.json()
        access_token = token_data.get("access_token")

        user_info = requests.get(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {access_token}"}
        ).json()

        email = user_info.get("email", "")
        name  = user_info.get("name", "")

        user = _find_or_create_user(email, name, access_token)

        session.permanent = True
        session["user_id"]      = user["id"]
        session["access_token"] = access_token
        session["user_email"]   = email

        return redirect(FRONTEND_URL + "/dashboard")
    except Exception as e:
        return redirect(FRONTEND_URL + "/?error=" + urllib.parse.quote(str(e)))


@app.get("/api/auth/me")
def me():
    user_id = session.get("user_id")
    email   = session.get("user_email")
    if not user_id:
        return jsonify({"error": "Not logged in"}), 401
    return jsonify({"userId": user_id, "email": email})


@app.post("/api/auth/logout")
def logout():
    session.clear()
    return jsonify({"message": "Logged out"})


# ─── Tasks ────────────────────────────────────────────────────────────────────

@app.post("/api/tasks/fetch")
def fetch_and_extract():
    user_id      = session.get("user_id")
    access_token = session.get("access_token")
    if not user_id or not access_token:
        return jsonify({"error": "Not authenticated"}), 401

    try:
        raw_emails = fetch_emails(access_token, max_results=25)
        all_tasks  = []
        db = get_db()
        cursor = db.cursor(dictionary=True)

        for raw in raw_emails:
            gmail_id = raw.get("id")
            cursor.execute("SELECT id FROM emails WHERE gmail_id = %s", (gmail_id,))
            if cursor.fetchone():
                continue

            cursor.execute(
                "INSERT INTO emails (user_id, gmail_id, sender, subject, body, processed) "
                "VALUES (%s, %s, %s, %s, %s, FALSE)",
                (user_id, gmail_id,
                 raw.get("sender", "Unknown"),
                 raw.get("subject", ""),
                 raw.get("body", ""))
            )
            email_id = cursor.lastrowid

            tasks = extract_tasks(
                raw.get("subject", ""), raw.get("body", ""),
                raw.get("sender", "Unknown"), user_id, email_id
            )

            for task in tasks:
                cursor.execute(
                    "SELECT id FROM tasks WHERE email_id = %s AND title = %s",
                    (email_id, task["title"])
                )
                if cursor.fetchone():
                    continue
                cursor.execute(
                    "INSERT INTO tasks (user_id, email_id, title, sender, priority, deadline, is_done) "
                    "VALUES (%s, %s, %s, %s, %s, %s, FALSE)",
                    (task["user_id"], task["email_id"], task["title"],
                     task["sender"], task["priority"], task["deadline"])
                )
                task["id"] = cursor.lastrowid
                all_tasks.append(task)

            cursor.execute("UPDATE emails SET processed = TRUE WHERE id = %s", (email_id,))

        cursor.close()
        db.close()
        return jsonify(all_tasks)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.get("/api/tasks/my")
def my_tasks():
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"error": "Not authenticated"}), 401

    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute(
        "SELECT * FROM tasks WHERE user_id = %s "
        "ORDER BY FIELD(priority,'HIGH','MEDIUM','LOW'), deadline ASC, created_at DESC",
        (user_id,)
    )
    tasks = cursor.fetchall()
    cursor.close()
    db.close()
    return jsonify(_serialize_tasks(tasks))


@app.get("/api/tasks/user/<int:uid>")
def get_user_tasks(uid):
    if session.get("user_id") != uid:
        return jsonify({"error": "Not authenticated"}), 401
    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute(
        "SELECT * FROM tasks WHERE user_id = %s "
        "ORDER BY FIELD(priority,'HIGH','MEDIUM','LOW'), deadline ASC, created_at DESC",
        (uid,)
    )
    tasks = cursor.fetchall()
    cursor.close()
    db.close()
    return jsonify(_serialize_tasks(tasks))


@app.patch("/api/tasks/<int:task_id>/done")
def mark_done(task_id):
    if not session.get("user_id"):
        return jsonify({"error": "Not authenticated"}), 401
    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute("UPDATE tasks SET is_done = TRUE WHERE id = %s", (task_id,))
    cursor.execute("SELECT * FROM tasks WHERE id = %s", (task_id,))
    task = cursor.fetchone()
    cursor.close()
    db.close()
    if not task:
        return jsonify({"error": "Task not found"}), 404
    return jsonify(_serialize_tasks([task])[0])


@app.delete("/api/tasks/<int:task_id>")
def delete_task(task_id):
    if not session.get("user_id"):
        return "", 401
    db = get_db()
    cursor = db.cursor()
    cursor.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
    cursor.close()
    db.close()
    return "", 204


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _find_or_create_user(email, name, token):
    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
    user = cursor.fetchone()
    if user:
        cursor.execute(
            "UPDATE users SET name = %s, gmail_token = %s WHERE id = %s",
            (name, token, user["id"])
        )
        user["name"] = name
    else:
        cursor.execute(
            "INSERT INTO users (email, name, gmail_token) VALUES (%s, %s, %s)",
            (email, name, token)
        )
        user = {"id": cursor.lastrowid, "email": email, "name": name}
    cursor.close()
    db.close()
    return user


def _serialize_tasks(tasks):
    result = []
    for t in tasks:
        t = dict(t)
        if t.get("deadline"):
            t["deadline"] = t["deadline"].isoformat()
        if t.get("created_at"):
            t["created_at"] = str(t["created_at"])
        if t.get("updated_at"):
            t["updated_at"] = str(t["updated_at"])
        # Map is_done → isDone for React frontend
        t["isDone"] = bool(t.get("is_done", False))
        result.append(t)
    return result


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    init_db()
    port = int(os.getenv("PORT", 5000))
    print(f"🚀 ByteMinds Flask backend running on http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=True)
