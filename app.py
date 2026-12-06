import os, io, sqlite3, secrets
from datetime import datetime
from functools import wraps
from pathlib import Path
from flask import Flask, request, jsonify, session, render_template, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "learnhub.db"
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-this-secret"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
)

def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con

def init_db():
    with connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
          email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
          role TEXT NOT NULL CHECK(role IN ('student','instructor','admin')),
          created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS courses(
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
          description TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'General',
          level TEXT NOT NULL DEFAULT 'Beginner', instructor_id INTEGER NOT NULL,
          published INTEGER NOT NULL DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(instructor_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS enrollments(
          id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL,
          course_id INTEGER NOT NULL, enrolled_at TEXT DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(student_id,course_id),
          FOREIGN KEY(student_id) REFERENCES users(id),
          FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS lessons(
          id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER NOT NULL,
          title TEXT NOT NULL, video_url TEXT DEFAULT '', content TEXT DEFAULT '',
          position INTEGER DEFAULT 1,
          FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS lesson_progress(
          id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL,
          lesson_id INTEGER NOT NULL, completed INTEGER DEFAULT 1,
          completed_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(student_id,lesson_id),
          FOREIGN KEY(student_id) REFERENCES users(id),
          FOREIGN KEY(lesson_id) REFERENCES lessons(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS quizzes(
          id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER NOT NULL,
          title TEXT NOT NULL, FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS questions(
          id INTEGER PRIMARY KEY AUTOINCREMENT, quiz_id INTEGER NOT NULL,
          question TEXT NOT NULL, option_a TEXT NOT NULL, option_b TEXT NOT NULL,
          option_c TEXT NOT NULL, option_d TEXT NOT NULL, correct_option TEXT NOT NULL,
          FOREIGN KEY(quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS quiz_attempts(
          id INTEGER PRIMARY KEY AUTOINCREMENT, quiz_id INTEGER NOT NULL,
          student_id INTEGER NOT NULL, score INTEGER NOT NULL, total INTEGER NOT NULL,
          attempted_at TEXT DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
          FOREIGN KEY(student_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS reviews(
          id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER NOT NULL,
          student_id INTEGER NOT NULL, rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
          comment TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(course_id,student_id),
          FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE,
          FOREIGN KEY(student_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS certificates(
          id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER NOT NULL,
          student_id INTEGER NOT NULL, code TEXT UNIQUE NOT NULL,
          issued_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(course_id,student_id),
          FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE,
          FOREIGN KEY(student_id) REFERENCES users(id)
        );
        """)
        if con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            con.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                        ("LearnHub Admin", "admin@learnhub.com",
                         generate_password_hash("Admin@123"), "admin"))

def current_user():
    if not session.get("user_id"):
        return None
    return {"id": session["user_id"], "name": session["name"],
            "email": session["email"], "role": session["role"]}

def require_login(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not current_user():
            return jsonify(error="Please log in first."), 401
        return fn(*args, **kwargs)
    return wrapped

def require_role(*roles):
    def decorator(fn):
        @wraps(fn)
        @require_login
        def wrapped(*args, **kwargs):
            if session.get("role") not in roles:
                return jsonify(error="You do not have permission."), 403
            return fn(*args, **kwargs)
        return wrapped
    return decorator

def owns_course(con, course_id):
    course = con.execute("SELECT * FROM courses WHERE id=?", (course_id,)).fetchone()
    if not course:
        return None, (jsonify(error="Course not found."), 404)
    if session["role"] != "admin" and course["instructor_id"] != session["user_id"]:
        return None, (jsonify(error="You can manage only your own courses."), 403)
    return course, None

def is_enrolled(con, student_id, course_id):
    return con.execute("SELECT 1 FROM enrollments WHERE student_id=? AND course_id=?",
                       (student_id, course_id)).fetchone() is not None

def course_progress(con, student_id, course_id):
    total = con.execute("SELECT COUNT(*) FROM lessons WHERE course_id=?", (course_id,)).fetchone()[0]
    done = con.execute("""SELECT COUNT(*) FROM lesson_progress p JOIN lessons l ON l.id=p.lesson_id
                          WHERE p.student_id=? AND l.course_id=? AND p.completed=1""",
                       (student_id, course_id)).fetchone()[0]
    return {"total_lessons": total, "completed_lessons": done,
            "percentage": round(done * 100 / total) if total else 0}

@app.get("/")
def index():
    return render_template("index.html")

@app.get("/api/me")
def me():
    return jsonify(user=current_user())

@app.post("/api/register")
def register():
    data = request.get_json(silent=True) or {}
    name, email, password = data.get("name","").strip(), data.get("email","").strip().lower(), data.get("password","")
    role = data.get("role","student")
    if not name or "@" not in email or len(password) < 8:
        return jsonify(error="Enter a name, valid email and password of at least 8 characters."), 400
    if role not in ("student","instructor"):
        return jsonify(error="Choose student or instructor."), 400
    try:
        with connect() as con:
            cur = con.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                              (name,email,generate_password_hash(password),role))
            uid = cur.lastrowid
        session.update(user_id=uid,name=name,email=email,role=role)
        return jsonify(message="Account created.", user=current_user()), 201
    except sqlite3.IntegrityError:
        return jsonify(error="That email is already registered."), 409

@app.post("/api/login")
def login():
    data=request.get_json(silent=True) or {}
    with connect() as con:
        user=con.execute("SELECT * FROM users WHERE email=?", (data.get("email","").strip().lower(),)).fetchone()
    if not user or not check_password_hash(user["password_hash"],data.get("password","")):
        return jsonify(error="Invalid email or password."),401
    session.clear()
    session.update(user_id=user["id"],name=user["name"],email=user["email"],role=user["role"])
    return jsonify(message="Welcome back.",user=current_user())

@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(message="Logged out.")

@app.patch("/api/profile")
@require_login
def update_profile():
    data=request.get_json(silent=True) or {}
    name=data.get("name","").strip()
    if not name: return jsonify(error="Name cannot be empty."),400
    with connect() as con:
        con.execute("UPDATE users SET name=? WHERE id=?",(name,session["user_id"]))
    session["name"]=name
    return jsonify(message="Profile updated.",user=current_user())

@app.get("/api/courses")
def courses():
    q=request.args.get("q","").strip()
    with connect() as con:
        rows=con.execute("""SELECT c.*,u.name instructor_name,
          (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) students,
          (SELECT ROUND(AVG(rating),1) FROM reviews r WHERE r.course_id=c.id) rating
          FROM courses c JOIN users u ON u.id=c.instructor_id
          WHERE c.published=1 AND (c.title LIKE ? OR c.description LIKE ? OR c.category LIKE ?)
          ORDER BY c.created_at DESC""",(f"%{q}%",f"%{q}%",f"%{q}%")).fetchall()
    return jsonify([dict(r) for r in rows])

@app.post("/api/courses")
@require_role("instructor","admin")
def create_course():
    d=request.get_json(silent=True) or {}
    title=d.get("title","").strip(); desc=d.get("description","").strip()
    if not title or not desc: return jsonify(error="Title and description are required."),400
    with connect() as con:
        cur=con.execute("""INSERT INTO courses(title,description,category,level,instructor_id)
          VALUES(?,?,?,?,?)""",(title,desc,d.get("category","General").strip() or "General",
          d.get("level","Beginner"),session["user_id"]))
    return jsonify(message="Course created.",id=cur.lastrowid),201

@app.patch("/api/courses/<int:cid>")
@require_role("instructor","admin")
def update_course(cid):
    d=request.get_json(silent=True) or {}
    with connect() as con:
        course,err=owns_course(con,cid)
        if err:return err
        title=d.get("title",course["title"]).strip()
        desc=d.get("description",course["description"]).strip()
        con.execute("UPDATE courses SET title=?,description=?,category=?,level=?,published=? WHERE id=?",
          (title,desc,d.get("category",course["category"]),d.get("level",course["level"]),
           int(d.get("published",course["published"])),cid))
    return jsonify(message="Course updated.")

@app.delete("/api/courses/<int:cid>")
@require_role("instructor","admin")
def delete_course(cid):
    with connect() as con:
        _,err=owns_course(con,cid)
        if err:return err
        con.execute("DELETE FROM courses WHERE id=?",(cid,))
    return jsonify(message="Course deleted.")

@app.post("/api/courses/<int:cid>/enroll")
@require_role("student")
def enroll(cid):
    try:
        with connect() as con:
            if not con.execute("SELECT 1 FROM courses WHERE id=? AND published=1",(cid,)).fetchone():
                return jsonify(error="Course not found."),404
            con.execute("INSERT INTO enrollments(student_id,course_id) VALUES(?,?)",(session["user_id"],cid))
        return jsonify(message="Enrollment successful."),201
    except sqlite3.IntegrityError:
        return jsonify(error="You are already enrolled."),409

@app.get("/api/my-courses")
@require_login
def my_courses():
    with connect() as con:
        if session["role"]=="student":
            rows=con.execute("""SELECT c.*,u.name instructor_name FROM courses c
              JOIN enrollments e ON e.course_id=c.id JOIN users u ON u.id=c.instructor_id
              WHERE e.student_id=? ORDER BY e.enrolled_at DESC""",(session["user_id"],)).fetchall()
            result=[]
            for r in rows:
                item=dict(r);item["progress"]=course_progress(con,session["user_id"],r["id"]);result.append(item)
            return jsonify(result)
        if session["role"]=="instructor":
            rows=con.execute("SELECT * FROM courses WHERE instructor_id=? ORDER BY id DESC",(session["user_id"],)).fetchall()
            return jsonify([dict(r) for r in rows])
        rows=con.execute("SELECT * FROM courses ORDER BY id DESC").fetchall()
        return jsonify([dict(r) for r in rows])

@app.post("/api/courses/<int:cid>/lessons")
@require_role("instructor","admin")
def add_lesson(cid):
    d=request.get_json(silent=True) or {}; title=d.get("title","").strip()
    if not title:return jsonify(error="Lesson title is required."),400
    with connect() as con:
        _,err=owns_course(con,cid)
        if err:return err
        pos=con.execute("SELECT COALESCE(MAX(position),0)+1 FROM lessons WHERE course_id=?",(cid,)).fetchone()[0]
        cur=con.execute("INSERT INTO lessons(course_id,title,video_url,content,position) VALUES(?,?,?,?,?)",
          (cid,title,d.get("video_url","").strip(),d.get("content","").strip(),pos))
    return jsonify(message="Lesson added.",id=cur.lastrowid),201

@app.get("/api/courses/<int:cid>/lessons")
@require_login
def get_lessons(cid):
    with connect() as con:
        if not con.execute("SELECT 1 FROM courses WHERE id=?",(cid,)).fetchone():
            return jsonify(error="Course not found."),404
        if session["role"]=="student" and not is_enrolled(con,session["user_id"],cid):
            return jsonify(error="Enroll to access lessons."),403
        rows=con.execute("""SELECT l.*,
          CASE WHEN p.completed=1 THEN 1 ELSE 0 END completed
          FROM lessons l LEFT JOIN lesson_progress p ON p.lesson_id=l.id AND p.student_id=?
          WHERE l.course_id=? ORDER BY l.position,l.id""",(session["user_id"],cid)).fetchall()
    return jsonify([dict(r) for r in rows])

@app.delete("/api/lessons/<int:lid>")
@require_role("instructor","admin")
def delete_lesson(lid):
    with connect() as con:
        row=con.execute("SELECT * FROM lessons WHERE id=?",(lid,)).fetchone()
        if not row:return jsonify(error="Lesson not found."),404
        _,err=owns_course(con,row["course_id"])
        if err:return err
        con.execute("DELETE FROM lessons WHERE id=?",(lid,))
    return jsonify(message="Lesson deleted.")

@app.post("/api/lessons/<int:lid>/complete")
@require_role("student")
def complete_lesson(lid):
    with connect() as con:
        lesson=con.execute("SELECT * FROM lessons WHERE id=?",(lid,)).fetchone()
        if not lesson:return jsonify(error="Lesson not found."),404
        if not is_enrolled(con,session["user_id"],lesson["course_id"]):
            return jsonify(error="You are not enrolled in this course."),403
        con.execute("""INSERT INTO lesson_progress(student_id,lesson_id,completed) VALUES(?,?,1)
          ON CONFLICT(student_id,lesson_id) DO UPDATE SET completed=1,completed_at=CURRENT_TIMESTAMP""",
          (session["user_id"],lid))
        progress=course_progress(con,session["user_id"],lesson["course_id"])
    return jsonify(message="Lesson completed.",progress=progress)

@app.post("/api/courses/<int:cid>/quizzes")
@require_role("instructor","admin")
def create_quiz(cid):
    d=request.get_json(silent=True) or {}; title=d.get("title","").strip()
    if not title:return jsonify(error="Quiz title is required."),400
    with connect() as con:
        _,err=owns_course(con,cid)
        if err:return err
        cur=con.execute("INSERT INTO quizzes(course_id,title) VALUES(?,?)",(cid,title))
    return jsonify(message="Quiz created.",id=cur.lastrowid),201

@app.post("/api/quizzes/<int:qid>/questions")
@require_role("instructor","admin")
def add_question(qid):
    d=request.get_json(silent=True) or {}
    required=["question","option_a","option_b","option_c","option_d","correct_option"]
    if any(not str(d.get(k,"")).strip() for k in required) or d["correct_option"] not in ["A","B","C","D"]:
        return jsonify(error="Provide the question, four options and correct option A/B/C/D."),400
    with connect() as con:
        quiz=con.execute("SELECT * FROM quizzes WHERE id=?",(qid,)).fetchone()
        if not quiz:return jsonify(error="Quiz not found."),404
        _,err=owns_course(con,quiz["course_id"])
        if err:return err
        con.execute("""INSERT INTO questions(quiz_id,question,option_a,option_b,option_c,option_d,correct_option)
          VALUES(?,?,?,?,?,?,?)""",(qid,*[d[k].strip() for k in required]))
    return jsonify(message="Question added."),201

@app.get("/api/courses/<int:cid>/quizzes")
@require_login
def list_quizzes(cid):
    with connect() as con:
        if session["role"]=="student" and not is_enrolled(con,session["user_id"],cid):
            return jsonify(error="Enroll to access quizzes."),403
        rows=con.execute("""SELECT q.id,q.title,COUNT(questions.id) question_count
          FROM quizzes q LEFT JOIN questions ON questions.quiz_id=q.id
          WHERE q.course_id=? GROUP BY q.id""",(cid,)).fetchall()
    return jsonify([dict(r) for r in rows])

@app.get("/api/quizzes/<int:qid>")
@require_login
def quiz_detail(qid):
    with connect() as con:
        quiz=con.execute("SELECT * FROM quizzes WHERE id=?",(qid,)).fetchone()
        if not quiz:return jsonify(error="Quiz not found."),404
        if session["role"]=="student" and not is_enrolled(con,session["user_id"],quiz["course_id"]):
            return jsonify(error="Enroll to access this quiz."),403
        rows=con.execute("SELECT id,question,option_a,option_b,option_c,option_d FROM questions WHERE quiz_id=?",(qid,)).fetchall()
    return jsonify(quiz=dict(quiz),questions=[dict(r) for r in rows])

@app.post("/api/quizzes/<int:qid>/submit")
@require_role("student")
def submit_quiz(qid):
    answers=(request.get_json(silent=True) or {}).get("answers",{})
    with connect() as con:
        quiz=con.execute("SELECT * FROM quizzes WHERE id=?",(qid,)).fetchone()
        if not quiz:return jsonify(error="Quiz not found."),404
        if not is_enrolled(con,session["user_id"],quiz["course_id"]):
            return jsonify(error="You are not enrolled."),403
        questions=con.execute("SELECT id,correct_option FROM questions WHERE quiz_id=?",(qid,)).fetchall()
        if not questions:return jsonify(error="This quiz has no questions."),400
        score=sum(1 for q in questions if answers.get(str(q["id"]))==q["correct_option"])
        con.execute("INSERT INTO quiz_attempts(quiz_id,student_id,score,total) VALUES(?,?,?,?)",
                    (qid,session["user_id"],score,len(questions)))
    return jsonify(score=score,total=len(questions),percentage=round(score*100/len(questions)))

@app.post("/api/courses/<int:cid>/reviews")
@require_role("student")
def add_review(cid):
    d=request.get_json(silent=True) or {}; rating=d.get("rating")
    if not isinstance(rating,int) or rating<1 or rating>5:return jsonify(error="Rating must be 1 to 5."),400
    with connect() as con:
        if not is_enrolled(con,session["user_id"],cid):return jsonify(error="Enroll before reviewing."),403
        con.execute("""INSERT INTO reviews(course_id,student_id,rating,comment) VALUES(?,?,?,?)
          ON CONFLICT(course_id,student_id) DO UPDATE SET rating=excluded.rating,comment=excluded.comment""",
          (cid,session["user_id"],rating,d.get("comment","").strip()))
    return jsonify(message="Review saved.")

@app.get("/api/dashboard")
@require_login
def dashboard():
    with connect() as con:
        role=session["role"]
        if role=="student":
            enrolled=con.execute("SELECT COUNT(*) FROM enrollments WHERE student_id=?",(session["user_id"],)).fetchone()[0]
            done=con.execute("SELECT COUNT(*) FROM lesson_progress WHERE student_id=? AND completed=1",(session["user_id"],)).fetchone()[0]
            attempts=con.execute("SELECT COUNT(*) FROM quiz_attempts WHERE student_id=?",(session["user_id"],)).fetchone()[0]
            return jsonify(enrolled_courses=enrolled,completed_lessons=done,quiz_attempts=attempts)
        if role=="instructor":
            cid=con.execute("SELECT COUNT(*) FROM courses WHERE instructor_id=?",(session["user_id"],)).fetchone()[0]
            students=con.execute("""SELECT COUNT(DISTINCT e.student_id) FROM enrollments e
              JOIN courses c ON c.id=e.course_id WHERE c.instructor_id=?""",(session["user_id"],)).fetchone()[0]
            return jsonify(created_courses=cid,students_reached=students)
        return jsonify(total_users=con.execute("SELECT COUNT(*) FROM users").fetchone()[0],
          total_courses=con.execute("SELECT COUNT(*) FROM courses").fetchone()[0],
          total_enrollments=con.execute("SELECT COUNT(*) FROM enrollments").fetchone()[0],
          quiz_attempts=con.execute("SELECT COUNT(*) FROM quiz_attempts").fetchone()[0])

@app.get("/api/admin/users")
@require_role("admin")
def admin_users():
    with connect() as con:
        rows=con.execute("SELECT id,name,email,role,created_at FROM users ORDER BY id DESC").fetchall()
    return jsonify([dict(r) for r in rows])

@app.patch("/api/admin/users/<int:uid>/role")
@require_role("admin")
def admin_change_role(uid):
    role=(request.get_json(silent=True) or {}).get("role")
    if role not in ("student","instructor","admin"):return jsonify(error="Invalid role."),400
    if uid==session["user_id"] and role!="admin":return jsonify(error="You cannot remove your own admin role."),400
    with connect() as con:
        if not con.execute("SELECT 1 FROM users WHERE id=?",(uid,)).fetchone():return jsonify(error="User not found."),404
        con.execute("UPDATE users SET role=? WHERE id=?",(role,uid))
    return jsonify(message="User role updated.")

@app.post("/api/courses/<int:cid>/certificate")
@require_role("student")
def issue_certificate(cid):
    with connect() as con:
        if not is_enrolled(con,session["user_id"],cid):return jsonify(error="You are not enrolled."),403
        p=course_progress(con,session["user_id"],cid)
        if p["total_lessons"]==0 or p["percentage"]<100:
            return jsonify(error="Complete every lesson before requesting a certificate.",progress=p),400
        code=secrets.token_hex(5).upper()
        con.execute("INSERT OR IGNORE INTO certificates(course_id,student_id,code) VALUES(?,?,?)",
                    (cid,session["user_id"],code))
        cert=con.execute("SELECT * FROM certificates WHERE course_id=? AND student_id=?",(cid,session["user_id"])).fetchone()
        return jsonify(message="Certificate ready.",certificate=dict(cert))

@app.get("/api/certificates/<int:cert_id>.pdf")
@require_login
def certificate_pdf(cert_id):
    with connect() as con:
        cert=con.execute("""SELECT ce.*,u.name student_name,c.title course_title
          FROM certificates ce JOIN users u ON u.id=ce.student_id
          JOIN courses c ON c.id=ce.course_id WHERE ce.id=?""",(cert_id,)).fetchone()
    if not cert:return jsonify(error="Certificate not found."),404
    if session["role"]!="admin" and cert["student_id"]!=session["user_id"]:return jsonify(error="Not authorized."),403
    buf=io.BytesIO();pdf=canvas.Canvas(buf,pagesize=A4);w,h=A4
    pdf.setStrokeColorRGB(.30,.39,.88);pdf.setLineWidth(5);pdf.rect(35,35,w-70,h-70)
    pdf.setFont("Helvetica-Bold",28);pdf.drawCentredString(w/2,h-170,"CERTIFICATE")
    pdf.setFont("Helvetica",15);pdf.drawCentredString(w/2,h-205,"OF COURSE COMPLETION")
    pdf.setFont("Helvetica",14);pdf.drawCentredString(w/2,h-285,"This certificate is proudly presented to")
    pdf.setFont("Helvetica-Bold",24);pdf.drawCentredString(w/2,h-330,cert["student_name"])
    pdf.setFont("Helvetica",14);pdf.drawCentredString(w/2,h-385,"for successfully completing")
    pdf.setFont("Helvetica-Bold",19);pdf.drawCentredString(w/2,h-420,cert["course_title"][:55])
    pdf.setFont("Helvetica",10);pdf.drawCentredString(w/2,120,f"Certificate ID: {cert['code']}  |  Issued: {cert['issued_at']}")
    pdf.save();buf.seek(0)
    return send_file(buf,mimetype="application/pdf",as_attachment=True,download_name=f"LearnHub_Certificate_{cert['code']}.pdf")

@app.get("/api/reports")
@require_role("admin")
def reports():
    with connect() as con:
        monthly=con.execute("""SELECT substr(enrolled_at,1,7) month,COUNT(*) total
          FROM enrollments GROUP BY month ORDER BY month DESC LIMIT 6""").fetchall()
        categories=con.execute("SELECT category,COUNT(*) total FROM courses GROUP BY category").fetchall()
    return jsonify(enrollments_by_month=[dict(r) for r in monthly],courses_by_category=[dict(r) for r in categories])

@app.errorhandler(413)
def too_large(_):
    return jsonify(error="Uploaded request is too large."),413

if __name__=="__main__":
    init_db()
    app.run(debug=os.environ.get("FLASK_DEBUG","0")=="1")
