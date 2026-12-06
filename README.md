# LearnHub LMS - Complete Full-Stack Project

LearnHub is a role-based Learning Management System built with Python Flask, SQLite, HTML, CSS and JavaScript.

## Included modules
- Student, instructor and admin registration/login
- Password hashing and session-based authentication
- Role-based dashboards and authorization
- Course create, edit API, search, publish status and delete
- Student enrollment and personal course list
- Lessons with video/resource URLs and notes
- Lesson completion and progress tracking
- Quiz creation, MCQ question management and automatic scoring
- Course ratings and reviews
- Completion certificate PDF generation
- Admin user-role management and platform reports
- Responsive frontend

## Requirements
- Python 3.10 or newer
- VS Code recommended

## Windows setup
Open PowerShell in this folder:

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

If PowerShell blocks environment activation:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

Open: http://127.0.0.1:5000

## Demo admin
Email: `admin@learnhub.com`
Password: `Admin@123`

The admin is created automatically only when the database is first initialized. Delete `learnhub.db` to reset the local demo database. Change the demo password and `SECRET_KEY` before any public deployment.

## Suggested demo sequence
1. Log in as the demo admin and inspect the admin dashboard.
2. Register an instructor account in another browser/private window.
3. Create a course. Note its Course ID on the course card.
4. Add lessons using that Course ID.
5. Create a quiz using the same Course ID. Note the Quiz ID.
6. Add questions using the Quiz ID.
7. Register a student account in a separate browser/private window.
8. Enroll in the course, complete lessons and submit the quiz.
9. Once all lessons are complete, generate the course completion certificate.
10. Submit a course review.

## Folder structure
```text
LearnHub_LMS_Complete/
├── app.py
├── requirements.txt
├── README.md
├── ARCHITECTURE.md
├── .gitignore
├── templates/
│   └── index.html
└── static/
    ├── style.css
    └── app.js
```

The SQLite database `learnhub.db` is created automatically at first startup.

## Configuration
Set a strong secret key in your environment before running:
```powershell
$env:SECRET_KEY="replace-with-a-long-random-secret"
python app.py
```
For HTTPS production deployment set `COOKIE_SECURE=1`. Use a production WSGI server (such as Waitress on Windows or Gunicorn on Linux), disable debug mode, and configure HTTPS.

## Important production hardening
This is a full educational project suitable for local demonstration and extension, not a security-audited production LMS. Before public launch:
- Add CSRF protection to state-changing requests.
- Add rate limiting, email verification and secure password reset.
- Use HTTPS, secure secret management and production server settings.
- Add stricter content sanitization and trusted-domain validation for resource URLs.
- Add pagination, audit logs, database backups and automated tests.
- Add moderation and reporting for user-generated reviews.
- Store uploaded media in controlled object storage; this version uses external video/resource URLs rather than arbitrary file uploads.

## API overview
- `POST /api/register`, `POST /api/login`, `POST /api/logout`
- `GET /api/me`, `PATCH /api/profile`
- `GET /api/courses`, `POST /api/courses`, `PATCH/DELETE /api/courses/<id>`
- `POST /api/courses/<id>/enroll`, `GET /api/my-courses`
- `GET/POST /api/courses/<id>/lessons`
- `POST /api/lessons/<id>/complete`
- `POST /api/courses/<id>/quizzes`
- `POST /api/quizzes/<id>/questions`
- `GET /api/quizzes/<id>`, `POST /api/quizzes/<id>/submit`
- `POST /api/courses/<id>/reviews`
- `POST /api/courses/<id>/certificate`, `GET /api/certificates/<id>.pdf`
- `GET /api/admin/users`, `PATCH /api/admin/users/<id>/role`
- `GET /api/reports`
