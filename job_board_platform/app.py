import os
import uuid
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, request, session, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from database import get_connection, create_tables

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
ALLOWED_EXTENSIONS = {"pdf", "doc", "docx"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

app = Flask(__name__)
app.secret_key = os.environ.get("JOB_BOARD_SECRET", "change-this-secret-before-deployment")
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
create_tables()

def json_error(message, code=400):
    return jsonify({"error": message}), code

def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    conn = get_connection()
    row = conn.execute(
        "SELECT id,name,email,role FROM users WHERE id=?", (user_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None

def login_required(role=None):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return json_error("Please log in first.", 401)
            if role and user["role"] != role:
                return json_error("You do not have permission for this action.", 403)
            request.user = user
            return fn(*args, **kwargs)
        return wrapper
    return decorator

def notify(conn, user_id, message):
    conn.execute("INSERT INTO notifications(user_id,message) VALUES(?,?)", (user_id, message))

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

@app.get("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")

@app.get("/<path:filename>")
def static_files(filename):
    if filename in {"style.css", "script.js"}:
        return send_from_directory(BASE_DIR, filename)
    return json_error("Not found.", 404)

@app.get("/api/me")
def me():
    return jsonify({"user": current_user()})

@app.post("/api/register")
def register():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    role = data.get("role")
    if not name or not email or len(password) < 8:
        return json_error("Enter your name, email and a password of at least 8 characters.")
    if role not in ("candidate", "employer"):
        return json_error("Choose candidate or employer account type.")
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
            (name, email, generate_password_hash(password), role)
        )
        user_id = cur.lastrowid
        if role == "candidate":
            conn.execute("INSERT INTO candidates(user_id) VALUES(?)", (user_id,))
        else:
            company = str(data.get("company_name", "")).strip()
            if not company:
                raise ValueError("Company name is required for employer accounts.")
            conn.execute(
                "INSERT INTO employers(user_id,company_name,description,website) VALUES(?,?,?,?)",
                (user_id, company, data.get("company_description", ""), data.get("website", ""))
            )
        conn.commit()
        session["user_id"] = user_id
        return jsonify({"message": "Account created.", "user": current_user()}), 201
    except sqlite3_integrity_error():
        conn.rollback()
        return json_error("An account with this email already exists.", 409)
    except ValueError as exc:
        conn.rollback()
        return json_error(str(exc))
    finally:
        conn.close()

def sqlite3_integrity_error():
    import sqlite3
    return sqlite3.IntegrityError

@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    conn = get_connection()
    user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    conn.close()
    if not user or not check_password_hash(user["password_hash"], password):
        return json_error("Invalid email or password.", 401)
    session.clear()
    session["user_id"] = user["id"]
    return jsonify({"message": "Logged in.", "user": current_user()})

@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify({"message": "Logged out."})

@app.get("/api/jobs")
def list_jobs():
    keyword = request.args.get("q", "").strip()
    location = request.args.get("location", "").strip()
    job_type = request.args.get("job_type", "").strip()
    conn = get_connection()
    query = """
        SELECT j.*, e.company_name
        FROM jobs j JOIN employers e ON e.id=j.employer_id
        WHERE j.status='Open'
    """
    params = []
    if keyword:
        query += " AND (j.title LIKE ? OR j.description LIKE ? OR j.skills LIKE ? OR e.company_name LIKE ?)"
        term = f"%{keyword}%"
        params.extend([term, term, term, term])
    if location:
        query += " AND j.location LIKE ?"
        params.append(f"%{location}%")
    if job_type:
        query += " AND j.job_type=?"
        params.append(job_type)
    query += " ORDER BY j.created_at DESC"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.get("/api/jobs/<int:job_id>")
def job_detail(job_id):
    conn = get_connection()
    row = conn.execute("""
        SELECT j.*,e.company_name,e.description AS company_description,e.website
        FROM jobs j JOIN employers e ON e.id=j.employer_id WHERE j.id=?
    """, (job_id,)).fetchone()
    conn.close()
    if not row:
        return json_error("Job not found.", 404)
    return jsonify(dict(row))

@app.post("/api/jobs")
@login_required("employer")
def create_job():
    data = request.get_json(silent=True) or {}
    required = ["title", "description", "location"]
    if any(not str(data.get(k, "")).strip() for k in required):
        return json_error("Title, description and location are required.")
    try:
        salary_min = float(data["salary_min"]) if data.get("salary_min") not in (None, "") else None
        salary_max = float(data["salary_max"]) if data.get("salary_max") not in (None, "") else None
        if salary_min is not None and salary_min < 0 or salary_max is not None and salary_max < 0:
            raise ValueError
        if salary_min is not None and salary_max is not None and salary_max < salary_min:
            return json_error("Maximum salary cannot be lower than minimum salary.")
    except (TypeError, ValueError):
        return json_error("Salary values must be valid non-negative numbers.")
    conn = get_connection()
    employer = conn.execute("SELECT id FROM employers WHERE user_id=?", (request.user["id"],)).fetchone()
    cur = conn.execute("""
        INSERT INTO jobs(employer_id,title,description,location,job_type,salary_min,salary_max,skills)
        VALUES(?,?,?,?,?,?,?,?)
    """, (employer["id"], data["title"].strip(), data["description"].strip(),
          data["location"].strip(), data.get("job_type", "Full-time"),
          salary_min, salary_max, data.get("skills", "")))
    conn.commit()
    job_id = cur.lastrowid
    conn.close()
    return jsonify({"message": "Job published.", "job_id": job_id}), 201

@app.patch("/api/jobs/<int:job_id>")
@login_required("employer")
def update_job(job_id):
    data = request.get_json(silent=True) or {}
    status = data.get("status")
    if status not in ("Open", "Closed"):
        return json_error("Status must be Open or Closed.")
    conn = get_connection()
    employer = conn.execute("SELECT id FROM employers WHERE user_id=?", (request.user["id"],)).fetchone()
    cur = conn.execute("UPDATE jobs SET status=? WHERE id=? AND employer_id=?",
                       (status, job_id, employer["id"]))
    conn.commit()
    conn.close()
    if not cur.rowcount:
        return json_error("Job not found or not owned by your account.", 404)
    return jsonify({"message": f"Job {status.lower()}."})

@app.get("/api/my/jobs")
@login_required("employer")
def my_jobs():
    conn = get_connection()
    employer = conn.execute("SELECT id FROM employers WHERE user_id=?", (request.user["id"],)).fetchone()
    rows = conn.execute("SELECT * FROM jobs WHERE employer_id=? ORDER BY created_at DESC",
                        (employer["id"],)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.post("/api/resumes")
@login_required("candidate")
def upload_resume():
    uploaded = request.files.get("resume")
    if not uploaded or not uploaded.filename:
        return json_error("Choose a resume file.")
    if not allowed_file(uploaded.filename):
        return json_error("Only PDF, DOC and DOCX files are allowed.")
    original = secure_filename(uploaded.filename)
    extension = original.rsplit(".", 1)[1].lower()
    stored = f"{uuid.uuid4().hex}.{extension}"
    path = UPLOAD_DIR / stored
    uploaded.save(path)
    conn = get_connection()
    candidate = conn.execute("SELECT id FROM candidates WHERE user_id=?", (request.user["id"],)).fetchone()
    cur = conn.execute(
        "INSERT INTO resumes(candidate_id,original_filename,stored_filename) VALUES(?,?,?)",
        (candidate["id"], original, stored)
    )
    conn.commit()
    resume_id = cur.lastrowid
    conn.close()
    return jsonify({"message": "Resume uploaded.", "resume_id": resume_id,
                    "filename": original}), 201

@app.get("/api/resumes")
@login_required("candidate")
def my_resumes():
    conn = get_connection()
    candidate = conn.execute("SELECT id FROM candidates WHERE user_id=?", (request.user["id"],)).fetchone()
    rows = conn.execute(
        "SELECT id,original_filename,uploaded_at FROM resumes WHERE candidate_id=? ORDER BY uploaded_at DESC",
        (candidate["id"],)
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.post("/api/applications")
@login_required("candidate")
def apply_job():
    data = request.get_json(silent=True) or {}
    try:
        job_id = int(data.get("job_id"))
        resume_id = int(data.get("resume_id")) if data.get("resume_id") else None
    except (TypeError, ValueError):
        return json_error("A valid job ID is required.")
    conn = get_connection()
    candidate = conn.execute("SELECT id FROM candidates WHERE user_id=?", (request.user["id"],)).fetchone()
    job = conn.execute("""
        SELECT j.id,j.title,e.user_id AS employer_user_id
        FROM jobs j JOIN employers e ON e.id=j.employer_id
        WHERE j.id=? AND j.status='Open'
    """, (job_id,)).fetchone()
    if not job:
        conn.close()
        return json_error("This job is not available.", 404)
    if resume_id:
        resume = conn.execute("SELECT id FROM resumes WHERE id=? AND candidate_id=?",
                              (resume_id, candidate["id"])).fetchone()
        if not resume:
            conn.close()
            return json_error("Selected resume does not belong to your account.")
    try:
        cur = conn.execute("""
            INSERT INTO applications(job_id,candidate_id,resume_id,cover_letter)
            VALUES(?,?,?,?)
        """, (job_id, candidate["id"], resume_id, data.get("cover_letter", "")))
        notify(conn, job["employer_user_id"],
               f"New application received for '{job['title']}'.")
        conn.commit()
        app_id = cur.lastrowid
        conn.close()
        return jsonify({"message": "Application submitted.", "application_id": app_id}), 201
    except Exception:
        conn.rollback()
        conn.close()
        return json_error("You may already have applied for this job.", 409)

@app.get("/api/my/applications")
@login_required("candidate")
def candidate_applications():
    conn = get_connection()
    candidate = conn.execute("SELECT id FROM candidates WHERE user_id=?", (request.user["id"],)).fetchone()
    rows = conn.execute("""
        SELECT a.*,j.title,j.location,e.company_name
        FROM applications a JOIN jobs j ON j.id=a.job_id
        JOIN employers e ON e.id=j.employer_id
        WHERE a.candidate_id=? ORDER BY a.applied_at DESC
    """, (candidate["id"],)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.get("/api/employer/applications")
@login_required("employer")
def employer_applications():
    conn = get_connection()
    employer = conn.execute("SELECT id FROM employers WHERE user_id=?", (request.user["id"],)).fetchone()
    rows = conn.execute("""
        SELECT a.id,a.status,a.applied_at,a.cover_letter,j.title AS job_title,
               u.name AS candidate_name,u.email AS candidate_email,
               r.id AS resume_id,r.original_filename
        FROM applications a JOIN jobs j ON j.id=a.job_id
        JOIN candidates c ON c.id=a.candidate_id
        JOIN users u ON u.id=c.user_id
        LEFT JOIN resumes r ON r.id=a.resume_id
        WHERE j.employer_id=? ORDER BY a.applied_at DESC
    """, (employer["id"],)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.patch("/api/applications/<int:application_id>")
@login_required("employer")
def update_application(application_id):
    data = request.get_json(silent=True) or {}
    status = data.get("status")
    allowed = ("Reviewed", "Shortlisted", "Rejected", "Hired")
    if status not in allowed:
        return json_error("Choose Reviewed, Shortlisted, Rejected or Hired.")
    conn = get_connection()
    employer = conn.execute("SELECT id FROM employers WHERE user_id=?", (request.user["id"],)).fetchone()
    row = conn.execute("""
        SELECT a.id,a.candidate_id,j.title,u.id AS candidate_user_id
        FROM applications a JOIN jobs j ON j.id=a.job_id
        JOIN candidates c ON c.id=a.candidate_id JOIN users u ON u.id=c.user_id
        WHERE a.id=? AND j.employer_id=?
    """, (application_id, employer["id"])).fetchone()
    if not row:
        conn.close()
        return json_error("Application not found for your jobs.", 404)
    conn.execute("UPDATE applications SET status=? WHERE id=?", (status, application_id))
    notify(conn, row["candidate_user_id"],
           f"Your application for '{row['title']}' is now {status.lower()}.")
    conn.commit()
    conn.close()
    return jsonify({"message": "Application status updated."})

@app.get("/api/notifications")
@login_required()
def get_notifications():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 50",
                        (request.user["id"],)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.post("/api/notifications/read")
@login_required()
def read_notifications():
    conn = get_connection()
    conn.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (request.user["id"],))
    conn.commit()
    conn.close()
    return jsonify({"message": "Notifications marked as read."})

@app.get("/api/admin/stats")
@login_required("admin")
def admin_stats():
    conn = get_connection()
    stats = {
        "users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "candidates": conn.execute("SELECT COUNT(*) FROM users WHERE role='candidate'").fetchone()[0],
        "employers": conn.execute("SELECT COUNT(*) FROM users WHERE role='employer'").fetchone()[0],
        "jobs": conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
        "open_jobs": conn.execute("SELECT COUNT(*) FROM jobs WHERE status='Open'").fetchone()[0],
        "applications": conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0],
    }
    by_status = conn.execute(
        "SELECT status,COUNT(*) AS count FROM applications GROUP BY status"
    ).fetchall()
    conn.close()
    stats["application_statuses"] = [dict(r) for r in by_status]
    return jsonify(stats)

@app.get("/api/admin/users")
@login_required("admin")
def admin_users():
    conn = get_connection()
    rows = conn.execute(
        "SELECT id,name,email,role,created_at FROM users ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.get("/api/admin/applications")
@login_required("admin")
def admin_applications():
    conn = get_connection()
    rows = conn.execute("""
        SELECT a.id,a.status,a.applied_at,u.name AS candidate,j.title AS job_title,e.company_name
        FROM applications a JOIN candidates c ON c.id=a.candidate_id
        JOIN users u ON u.id=c.user_id JOIN jobs j ON j.id=a.job_id
        JOIN employers e ON e.id=j.employer_id ORDER BY a.applied_at DESC
    """).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.get("/api/resumes/<int:resume_id>/download")
@login_required()
def download_resume(resume_id):
    conn = get_connection()
    row = conn.execute("""
        SELECT r.*,c.user_id AS candidate_user_id,j.employer_id,e.user_id AS employer_user_id
        FROM resumes r JOIN candidates c ON c.id=r.candidate_id
        LEFT JOIN applications a ON a.resume_id=r.id
        LEFT JOIN jobs j ON j.id=a.job_id
        LEFT JOIN employers e ON e.id=j.employer_id
        WHERE r.id=?
    """, (resume_id,)).fetchone()
    if not row:
        conn.close()
        return json_error("Resume not found.", 404)
    allowed = request.user["role"] == "admin" or request.user["id"] == row["candidate_user_id"]
    if request.user["role"] == "employer":
        allowed = conn.execute("""
            SELECT 1 FROM applications a JOIN jobs j ON j.id=a.job_id
            JOIN employers e ON e.id=j.employer_id
            WHERE a.resume_id=? AND e.user_id=?
        """, (resume_id, request.user["id"])).fetchone() is not None
    conn.close()
    if not allowed:
        return json_error("You are not allowed to access this resume.", 403)
    return send_from_directory(UPLOAD_DIR, row["stored_filename"],
                               as_attachment=True, download_name=row["original_filename"])

@app.errorhandler(413)
def too_large(_):
    return json_error("File is too large. Maximum size is 5 MB.", 413)

if __name__ == "__main__":
    app.run(debug=True)
