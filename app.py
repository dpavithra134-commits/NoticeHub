
from flask import Flask, request, jsonify, session
from flask_cors import CORS
from functools import wraps
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
import sqlite3
import os
from datetime import date

# =====================================================
# FLASK APP
# =====================================================

app = Flask(__name__)

app.secret_key = os.environ.get(
    "FLASK_SECRET_KEY",
    "noticehub-local-development-secret-change-before-deployment"
)

app.config.update(
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=False,  # Local HTTP development only
    SESSION_COOKIE_HTTPONLY=True
)

CORS(
    app,
    origins=["http://127.0.0.1:5500"],
    supports_credentials=True
)

DATABASE = "noticehub.db"

GOOGLE_CLIENT_ID = (
    "654592444041-tehcma5537nadtsejclv17s6b5h4eu95.apps.googleusercontent.com"
)


# =====================================================
# DATABASE CONNECTION
# =====================================================

def get_db():

    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row

    return connection


# =====================================================
# INITIALIZE DATABASE
# =====================================================

def init_database():

    connection = get_db()
    cursor = connection.cursor()

    # -------------------------------------------------
    # OLD PROFILE TABLE - PRESERVED
    # -------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS profile (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            role TEXT NOT NULL,
            department TEXT DEFAULT '',
            image TEXT DEFAULT ''
        )
    """)

    # -------------------------------------------------
    # GOOGLE USERS TABLE
    # -------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            google_sub TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            picture TEXT DEFAULT '',
            role TEXT DEFAULT 'Student',
            department TEXT DEFAULT ''
        )
    """)

    # -------------------------------------------------
    # NOTICES TABLE - PRESERVED
    # -------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            date TEXT NOT NULL,
            category TEXT NOT NULL,
            important INTEGER DEFAULT 0
        )
    """)

    # -------------------------------------------------
    # DEFAULT PROFILE
    # -------------------------------------------------

    cursor.execute("SELECT COUNT(*) FROM profile")

    if cursor.fetchone()[0] == 0:

        cursor.execute("""
            INSERT INTO profile
            (id, name, role, department, image)
            VALUES
            (1, 'Student', 'Student', '', '')
        """)

    # -------------------------------------------------
    # DEFAULT NOTICES
    # -------------------------------------------------

    cursor.execute("SELECT COUNT(*) FROM notices")

    if cursor.fetchone()[0] == 0:

        default_notices = [
            (
                "Internal Assessment Examination",
                "Internal assessment examination schedule has been published.",
                "2026-09-29",
                "Exam",
                1
            ),
            (
                "Department Meeting",
                "Students are informed about the upcoming department meeting.",
                "2026-10-02",
                "Academic",
                0
            ),
            (
                "AI & DS Workshop",
                "A technical workshop on Artificial Intelligence and Data Science.",
                "2026-10-05",
                "Event",
                1
            ),
            (
                "Assignment Submission",
                "Students are requested to submit their pending assignments.",
                "2026-10-08",
                "Academic",
                0
            ),
            (
                "Hackathon Registration",
                "Registration details for the upcoming college hackathon.",
                "2026-10-12",
                "Event",
                1
            )
        ]

        cursor.executemany("""
            INSERT INTO notices
            (title, description, date, category, important)
            VALUES (?, ?, ?, ?, ?)
        """, default_notices)

    connection.commit()
    connection.close()


# =====================================================
# LOGIN REQUIRED DECORATOR
# =====================================================

def login_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if "google_sub" not in session:

            return jsonify({
                "success": False,
                "message": "Please login with Google first."
            }), 401

        return function(*args, **kwargs)

    return wrapper


# =====================================================
# GET LOGGED-IN USER
# =====================================================

def get_logged_in_user():

    google_sub = session.get("google_sub")

    if not google_sub:
        return None

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT *
        FROM users
        WHERE google_sub = ?
    """, (google_sub,))

    user = cursor.fetchone()

    connection.close()

    return user


# =====================================================
# FORMAT USER PROFILE
# =====================================================

def format_profile(user):

    return {
        "name": user["name"],
        "email": user["email"],
        "picture": user["picture"],
        "image": user["picture"],
        "role": user["role"],
        "department": user["department"]
    }


# =====================================================
# HOME
# =====================================================

@app.route("/", methods=["GET"])
def home():

    return jsonify({
        "success": True,
        "message": "NoticeHub Backend is Running!"
    })


# =====================================================
# GOOGLE LOGIN
# =====================================================

@app.route("/api/auth/google", methods=["POST"])
def google_login():

    data = request.get_json(silent=True) or {}

    credential = data.get("credential")

    if not credential:

        return jsonify({
            "success": False,
            "message": "Google credential is missing."
        }), 400

    try:

        # Verify Google's ID token on the server.
        user_info = id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            GOOGLE_CLIENT_ID
        )

        # Verify token issuer.
        if user_info.get("iss") not in [
            "accounts.google.com",
            "https://accounts.google.com"
        ]:
            raise ValueError("Invalid token issuer.")

        # Accept only verified Google email addresses.
        if user_info.get("email_verified") is not True:
            return jsonify({
                "success": False,
                "message": "Google email is not verified."
            }), 403

        google_sub = user_info.get("sub")
        name = user_info.get("name", "")
        email = user_info.get("email", "")
        picture = user_info.get("picture", "")

        if not google_sub or not email:

            return jsonify({
                "success": False,
                "message": "Google account details are incomplete."
            }), 400

        connection = get_db()
        cursor = connection.cursor()

        # Each Google account has a unique stable ID.
        cursor.execute("""
            INSERT INTO users
            (google_sub, name, email, picture)
            VALUES (?, ?, ?, ?)

            ON CONFLICT(google_sub)
            DO UPDATE SET
                name = excluded.name,
                email = excluded.email,
                picture = excluded.picture
        """, (
            google_sub,
            name,
            email,
            picture
        ))

        connection.commit()

        cursor.execute("""
            SELECT *
            FROM users
            WHERE google_sub = ?
        """, (google_sub,))

        user = cursor.fetchone()

        connection.close()

        # Create authenticated server session.
        session.clear()
        session["google_sub"] = google_sub

        return jsonify({
            "success": True,
            "message": "Google login successful!",
            "profile": format_profile(user)
        })

    except ValueError:

        return jsonify({
            "success": False,
            "message": "Invalid or expired Google login token."
        }), 401

    except Exception as error:

        app.logger.exception("Google login error")

        return jsonify({
            "success": False,
            "message": "Unable to complete Google login."
        }), 500


# =====================================================
# CHECK LOGIN SESSION
# =====================================================

@app.route("/api/auth/me", methods=["GET"])
@login_required
def auth_me():

    user = get_logged_in_user()

    if user is None:

        session.clear()

        return jsonify({
            "success": False,
            "message": "User session not found."
        }), 401

    return jsonify({
        "success": True,
        "profile": format_profile(user)
    })


# =====================================================
# GOOGLE LOGOUT
# =====================================================

@app.route("/api/auth/logout", methods=["POST"])
def google_logout():

    session.clear()

    return jsonify({
        "success": True,
        "message": "Logged out successfully."
    })


# =====================================================
# GET PROFILE
# =====================================================

@app.route("/api/profile", methods=["GET"])
@login_required
def get_profile():

    user = get_logged_in_user()

    if user is None:

        return jsonify({
            "success": False,
            "message": "Profile not found."
        }), 404

    return jsonify({
        "success": True,
        "profile": format_profile(user)
    })


# =====================================================
# UPDATE PROFILE
# =====================================================

@app.route("/api/profile", methods=["PUT"])
@login_required
def update_profile():

    data = request.get_json(silent=True)

    if not data:

        return jsonify({
            "success": False,
            "message": "No data received."
        }), 400

    name = data.get("name", "").strip()
    role = data.get("role", "Student")
    department = data.get("department", "")
    image = data.get("image", "")

    if not name:

        return jsonify({
            "success": False,
            "message": "Name cannot be empty."
        }), 400

    google_sub = session["google_sub"]

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE users
        SET
            name = ?,
            role = ?,
            department = ?,
            picture = ?
        WHERE google_sub = ?
    """, (
        name,
        role,
        department,
        image,
        google_sub
    ))

    connection.commit()

    cursor.execute("""
        SELECT *
        FROM users
        WHERE google_sub = ?
    """, (google_sub,))

    user = cursor.fetchone()

    connection.close()

    return jsonify({
        "success": True,
        "message": "Profile updated successfully.",
        "profile": format_profile(user)
    })


# =====================================================
# GET ALL NOTICES
# =====================================================

@app.route("/api/notices", methods=["GET"])
def get_notices():

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT *
        FROM notices
        ORDER BY date DESC
    """)

    rows = cursor.fetchall()
    connection.close()

    notices = []

    for row in rows:

        notice = dict(row)
        notice["important"] = bool(notice["important"])

        notices.append(notice)

    return jsonify({
        "success": True,
        "notices": notices
    })


# =====================================================
# ADD NOTICE
# =====================================================

@app.route("/api/notices", methods=["POST"])
def add_notice():

    data = request.get_json(silent=True)

    if not data:

        return jsonify({
            "success": False,
            "message": "No notice data received."
        }), 400

    title = data.get("title", "").strip()
    description = data.get("description", "").strip()
    notice_date = data.get("date", "")
    category = data.get("category", "General")
    important = data.get("important", False)

    if not title or not description or not notice_date:

        return jsonify({
            "success": False,
            "message": "Please fill all required fields."
        }), 400

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        INSERT INTO notices
        (title, description, date, category, important)
        VALUES (?, ?, ?, ?, ?)
    """, (
        title,
        description,
        notice_date,
        category,
        int(bool(important))
    ))

    new_id = cursor.lastrowid

    connection.commit()
    connection.close()

    return jsonify({
        "success": True,
        "message": "Notice added successfully.",
        "notice": {
            "id": new_id,
            "title": title,
            "description": description,
            "date": notice_date,
            "category": category,
            "important": bool(important)
        }
    }), 201


# =====================================================
# DELETE NOTICE
# =====================================================

@app.route("/api/notices/<int:notice_id>", methods=["DELETE"])
def delete_notice(notice_id):

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        DELETE FROM notices
        WHERE id = ?
    """, (notice_id,))

    deleted = cursor.rowcount

    connection.commit()
    connection.close()

    if deleted == 0:

        return jsonify({
            "success": False,
            "message": "Notice not found."
        }), 404

    return jsonify({
        "success": True,
        "message": "Notice deleted successfully."
    })


# =====================================================
# GET UPCOMING NOTIFICATIONS
# =====================================================

@app.route("/api/notifications", methods=["GET"])
def get_notifications():

    today = date.today().isoformat()

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT *
        FROM notices
        WHERE date >= ?
        ORDER BY date ASC
    """, (today,))

    rows = cursor.fetchall()
    connection.close()

    notifications = []

    for row in rows:

        notification = dict(row)
        notification["important"] = bool(
            notification["important"]
        )

        notifications.append(notification)

    return jsonify({
        "success": True,
        "count": len(notifications),
        "notifications": notifications
    })


# =====================================================
# DATABASE STATUS
# =====================================================

@app.route("/api/status", methods=["GET"])
def status():

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("SELECT COUNT(*) FROM notices")
    notice_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM profile")
    profile_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM users")
    user_count = cursor.fetchone()[0]

    connection.close()

    return jsonify({
        "success": True,
        "database": "SQLite",
        "legacy_profile_records": profile_count,
        "google_users": user_count,
        "notice_records": notice_count
    })


# =====================================================
# START SERVER
# =====================================================

if __name__ == "__main__":

    init_database()

    print("")
    print("======================================")
    print("          NOTICEHUB BACKEND")
    print("======================================")
    print("")
    print("Backend running at:")
    print("http://127.0.0.1:5000")
    print("")
    print("Google authentication enabled")
    print("Database: noticehub.db")
    print("")
    print("======================================")

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )
