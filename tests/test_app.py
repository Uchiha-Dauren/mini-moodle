import os
import re
import tempfile
from datetime import date, timedelta

tmp = tempfile.mkdtemp()
os.environ.update(DATABASE_URL=f"sqlite:///{tmp}/test.db", UPLOAD_DIR=f"{tmp}/up", SECRET_KEY="test")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import Attendance, Course, Group, Lesson, User, Work
from app.seed import PW, demo


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        demo(db)
        db.commit()


class Client(TestClient):
    def submit(self, url, d=None, **kw):
        if "csrf" not in self.__dict__:
            self.csrf = re.search(r'name="csrf" value="(\w+)"', self.get("/").text)[1]
        return self.post(url, data={"csrf": self.csrf, **(d or {})}, **kw)


def login(name, pw=PW):
    c = Client(app)
    r = c.submit("/login", {"login": name, "password": pw})
    c.__dict__.pop("csrf")
    c.last = r
    return c


def one(q):
    with SessionLocal() as db:
        return db.scalar(q)


def course_id(name):
    return one(select(Course.id).where(Course.name == name))


def activity_id(name, k):
    with SessionLocal() as db:
        c = db.scalar(select(Course).where(Course.name == name))
        return next(a.id for a in c.activities if a.week == k)


def test_each_role_lands_on_own_page():
    for name, p in [("student1", "/student"), ("teacher1", "/teacher"), ("admin", "/admin")]:
        c = login(name)
        assert c.last.url.path == p and c.last.status_code == 200
        for other in {"/student", "/teacher", "/admin"} - {p}:
            assert c.get(other).status_code == 403


def test_wrong_password_and_anonymous():
    assert login("student1", "nope").last.status_code == 401
    assert Client(app).get("/student").url.path == "/login"


def test_all_pages_open():
    s, t, a = login("student1"), login("teacher1"), login("admin")
    cid, aid = course_id("Python бағдарламалау"), activity_id("Python бағдарламалау", 1)
    for tab in ("plan", "activities", "grades", "attendance"):
        assert s.get(f"/student/courses/{cid}?tab={tab}").status_code == 200
        assert t.get(f"/teacher/courses/{cid}?tab={tab}").status_code == 200
    assert s.get(f"/student/activities/{aid}").status_code == 200
    assert t.get(f"/teacher/activities/{aid}").status_code == 200
    for url in ("/admin/groups", "/admin/courses", f"/admin/courses/{cid}"):
        assert a.get(url).status_code == 200
    p = s.get("/student").text
    assert "SE-2501" in p and "Айгүл Нұрланова" in p


def test_submit_grade_and_see_it():
    aid = activity_id("Python бағдарламалау", 4)
    s, t = login("student1"), login("teacher1")
    r = s.submit(f"/student/activities/{aid}", {"text": "жауап"},
               files={"file": ("үй.py", b"print(1)")})
    assert "Жұмыс жіберілді" in r.text and "үй.py" in r.text
    with SessionLocal() as db:
        w = db.scalar(select(Work).where(Work.activity_id == aid))
        gid = w.student.group_id
    assert t.get(f"/teacher/works/{w.id}/file").content == b"print(1)"
    assert login("teacher2").get(f"/teacher/works/{w.id}/file").status_code == 404

    url = f"/teacher/activities/{aid}?group={gid}"
    for bad in ("101", "-1", "nan", "abc"):
        assert "Ештеңе сақталмады" in t.submit(url, {f"score_{w.student_id}": bad}).text
    t.submit(url, {f"score_{w.student_id}": "88,5", f"comment_{w.student_id}": "Жарайсың"})
    p = s.get(f"/student/activities/{aid}").text
    assert "88.5" in p and "Жарайсың" in p

    assert "бағаланып қойған" in s.submit(f"/student/activities/{aid}", {"text": "жаңа"}).text


def test_attendance():
    cid = course_id("Python бағдарламалау")
    s = one(select(User).where(User.login == "student5"))
    t = login("teacher1")
    d = {"group": s.group_id, "day": str(date.today())}
    for v in ("absent", "late"):
        t.submit(f"/teacher/courses/{cid}/attendance", {**d, f"status_{s.id}": v})
        assert one(
            select(Attendance.status).join(Lesson)
            .where(Attendance.student_id == s.id, Lesson.day == date.today())
        ) == v
    assert "Кешікті" in login("student5").get(f"/student/courses/{cid}?tab=attendance").text
    d["day"] = str(date.today() + timedelta(days=1))
    assert t.submit(f"/teacher/courses/{cid}/attendance", d).status_code == 400


def test_foreign_courses_are_hidden():
    cid, aid = course_id("Дерекқорлар"), activity_id("Дерекқорлар", 1)
    assert login("student5").get(f"/student/courses/{cid}").status_code == 404
    assert login("student5").get(f"/student/activities/{aid}").status_code == 404
    t = login("teacher1")
    assert t.get(f"/teacher/courses/{cid}").status_code == 404
    assert t.submit(f"/teacher/activities/{aid}?group=1").status_code == 404


def test_admin_builds_everything():
    a = login("admin")
    a.submit("/admin/groups", {"name": "SE-9"})
    gid = one(select(Group.id).where(Group.name == "SE-9"))
    r = a.submit("/admin/users", {"full_name": "Жаңа Студент", "login": "new.one",
                                "role": "student", "group_id": gid})
    pw = re.search(r"Құпия сөз: <code>(\w+)</code>", r.text)[1]
    s = login("new.one", pw)
    assert s.last.url.path == "/student"
    assert "бос емес" in a.submit("/admin/users", {"full_name": "X", "login": "new.one",
                                                 "role": "teacher"}).text
    tid = one(select(User.id).where(User.login == "teacher2"))
    r = a.submit("/admin/courses", {"name": "Физика", "teacher_id": tid, "weeks": 3, "groups": gid})
    cid = course_id("Физика")
    assert r.url.path == f"/admin/courses/{cid}"
    a.submit(f"/admin/courses/{cid}/topics", {"topic_1": "Механика"})
    a.submit(f"/admin/courses/{cid}/activities",
           {"title": "1-есеп", "kind": "practice", "week": 1, "max_score": 100})
    p = s.get(f"/student/courses/{cid}").text
    assert "Механика" in p and "1-есеп" in p
    r = a.submit(f"/admin/courses/{cid}", {"name": "", "teacher_id": tid, "weeks": 3})
    assert "Пәннің атын" in r.text and course_id("Физика") == cid

    uid = one(select(User.id).where(User.login == "new.one"))
    a.submit(f"/admin/users/{uid}/reset")
    assert s.get("/student").url.path == "/login"
    a.submit(f"/admin/activities/{activity_id('Физика', 1)}/delete")
    assert "1-есеп" not in a.get(f"/admin/courses/{cid}").text


def test_blocked_user_and_csrf():
    a, s = login("admin"), login("student1")
    uid = one(select(User.id).where(User.login == "student1"))
    assert a.post(f"/admin/users/{uid}/toggle").status_code == 403
    a.submit(f"/admin/users/{uid}/toggle")
    assert s.get("/student").url.path == "/login"
    assert login("student1").last.status_code == 401
