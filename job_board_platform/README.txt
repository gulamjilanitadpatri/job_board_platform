CAREERBRIDGE - JOB BOARD PLATFORM
=================================

A flat-folder educational job board built with Flask, SQLite, HTML, CSS and JavaScript.

FILES
-----
app.py          Flask backend and REST API
database.py     SQLite schema
index.html      Main interface and account dialog
style.css       Responsive styling
script.js       Frontend behavior
requirements.txt
uploads/        Created automatically for uploaded resumes
job_board.db    Created automatically on first run

RUN ON WINDOWS
--------------
1. Install Python 3.10 or newer.
2. Open this folder in VS Code or Command Prompt.
3. Install Flask:

   py -m pip install -r requirements.txt

4. Start the server:

   py app.py

5. Open:

   http://127.0.0.1:5000

ACCOUNT TYPES
-------------
Candidate:
- Register and sign in
- Search and filter open jobs
- Upload PDF, DOC or DOCX resume (maximum 5 MB)
- Apply to jobs and track application status
- Receive status notifications

Employer:
- Register with company details
- Post and close job listings
- View applications for own jobs
- Download resumes attached to applications
- Update application status (Reviewed, Shortlisted, Rejected, Hired)
- Receive new-application notifications

Admin:
- Admin API provides platform counts, application statistics and user list.
- For this local demo, create an admin account manually using the instructions below.

CREATE A DEMO ADMIN ACCOUNT
---------------------------
1. Register a normal candidate or employer account through the website.
2. Stop the server.
3. Open a Python terminal in this folder and run:

   from database import get_connection
   from werkzeug.security import generate_password_hash
   c = get_connection()
   c.execute("UPDATE users SET role='admin' WHERE email=?", ("YOUR_EMAIL",))
   c.commit()
   c.close()

4. Restart the server and sign in again. The admin overview will appear.

API OVERVIEW
------------
POST   /api/register
POST   /api/login
POST   /api/logout
GET    /api/me
GET    /api/jobs?q=&location=&job_type=
GET    /api/jobs/<id>
POST   /api/jobs                         employer
GET    /api/my/jobs                      employer
PATCH  /api/jobs/<id>                    employer
POST   /api/resumes                      candidate multipart upload
GET    /api/resumes                      candidate
POST   /api/applications                 candidate
GET    /api/my/applications              candidate
GET    /api/employer/applications        employer
PATCH  /api/applications/<id>            employer
GET    /api/notifications                signed-in user
POST   /api/notifications/read           signed-in user
GET    /api/admin/stats                  admin
GET    /api/admin/users                  admin
GET    /api/admin/applications           admin
GET    /api/resumes/<id>/download        authorized user

IMPORTANT SECURITY NOTES
------------------------
This is a local learning prototype, not a production hiring platform.
- Set a strong JOB_BOARD_SECRET environment variable before deployment.
- Use HTTPS, secure cookie settings, CSRF protection, rate limiting and email verification.
- Validate uploaded file contents (not only extensions), scan uploads, and store them
  outside the public web root or in private object storage.
- Configure production database backups and access controls.
- Notifications are stored in the database and displayed in the dashboard; email/SMS
  delivery is not configured.
- Admin role is intentionally not available in public registration.
