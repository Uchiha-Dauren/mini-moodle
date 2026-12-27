import math
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import UP, get_db
from ..deps import check_csrf, flash, form_data, go, render, require
from ..models import STATUSES, Activity, Attendance, Course, Group, Lesson, User, Work
from ..services import attendance_percent, average, get_or_create_work, week_plan

router = APIRouter(prefix="/teacher")
teacher = require("teacher")


def get_course(db: Session, u: User, cid: int) -> Course:
    c = db.get(Course, cid)
    if not c or c.teacher_id != u.id:
        raise HTTPException(404, "Пән табылмады.")
    return c


def get_activity(db: Session, u: User, aid: int) -> Activity:
    a = db.get(Activity, aid)
    if not a or a.course.teacher_id != u.id:
        raise HTTPException(404, "Тапсырма табылмады.")
    return a


def pick_group(c: Course, gid: int | None) -> Group | None:
    if gid is None:
        return c.groups[0] if c.groups else None
    for g in c.groups:
        if g.id == gid:
            return g
    raise HTTPException(404, "Топ табылмады.")


def active_students(g: Group | None) -> list[User]:
    return [s for s in g.students if s.active] if g else []


def parse_day(v: str | None) -> date:
    if not v:
        return date.today()
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise HTTPException(400, "Күн қате жазылған.")


@router.get("")
def dashboard(r: Request, u: User = Depends(teacher)):
    cs = [
        {
            "course": c,
            "waiting": sum(
                w.submitted_at is not None and w.score is None
                for a in c.activities for w in a.works
            ),
        }
        for c in u.courses
    ]
    return render(r, "teacher/dashboard.html", u, cards=cs)


@router.get("/courses/{cid}")
def course_page(
    r: Request,
    cid: int,
    tab: Literal["plan", "activities", "grades", "attendance"] = "activities",
    group: int | None = None,
    day: str | None = None,
    u: User = Depends(teacher),
    db: Session = Depends(get_db),
):
    c = get_course(db, u, cid)
    g = pick_group(c, group)
    st = active_students(g)
    ctx = dict(course=c, tab=tab, group=g, students=st)

    if tab == "plan":
        ctx["plan"] = week_plan(c)
    elif tab == "grades":
        ws = {(w.student_id, w.activity_id): w for a in c.activities for w in a.works}
        ctx["works"] = ws
        ctx["averages"] = {
            s.id: average([w for (sid, _), w in ws.items() if sid == s.id])
            for s in st
        }
    elif tab == "attendance":
        ls = [x for x in c.lessons if g and x.group_id == g.id]
        d = parse_day(day)
        ms = {(m.student_id, x.id): m for x in ls for m in x.marks}
        cur = next((x for x in ls if x.day == d), None)
        ctx.update(
            lessons=ls, day=d, marks=ms, current=cur,
            percents={
                s.id: attendance_percent([m for (sid, _), m in ms.items() if sid == s.id])
                for s in st
            },
        )
    return render(r, "teacher/course.html", u, **ctx)


@router.post("/courses/{cid}/attendance", dependencies=[Depends(check_csrf)])
def save_attendance(
    r: Request, cid: int, form=Depends(form_data),
    u: User = Depends(teacher), db: Session = Depends(get_db),
):
    c = get_course(db, u, cid)
    gv = str(form.get("group", ""))
    g = pick_group(c, int(gv) if gv.isdecimal() else 0)
    day = parse_day(form.get("day"))
    if day > date.today():
        raise HTTPException(400, "Болашақ күнге қатысу белгілеуге болмайды.")
    ln = db.scalar(
        select(Lesson).where(
            Lesson.course_id == c.id, Lesson.group_id == g.id, Lesson.day == day
        )
    )
    if not ln:
        ln = Lesson(course_id=c.id, group_id=g.id, day=day)
        db.add(ln)
        db.flush()
    for s in active_students(g):
        v = form.get(f"status_{s.id}")
        if v in STATUSES:
            db.merge(Attendance(lesson_id=ln.id, student_id=s.id, status=v))
    db.commit()
    flash(r, f"{day:%d.%m.%Y} күнгі қатысу сақталды.")
    return go(f"/teacher/courses/{c.id}?tab=attendance&group={g.id}&day={day}")


@router.get("/activities/{aid}")
def activity_page(
    r: Request, aid: int, group: int | None = None,
    u: User = Depends(teacher), db: Session = Depends(get_db),
):
    a = get_activity(db, u, aid)
    g = pick_group(a.course, group)
    return render(
        r, "teacher/activity.html", u, activity=a, course=a.course,
        group=g, students=active_students(g),
        works={w.student_id: w for w in a.works},
    )


@router.post("/activities/{aid}", dependencies=[Depends(check_csrf)])
def save_grades(
    r: Request, aid: int, group: int, form=Depends(form_data),
    u: User = Depends(teacher), db: Session = Depends(get_db),
):
    a = get_activity(db, u, aid)
    g = pick_group(a.course, group)
    p = go(f"/teacher/activities/{a.id}?group={g.id}")
    ids = {w.student_id for w in a.works}
    for s in active_students(g):
        if f"score_{s.id}" not in form:
            continue
        v = str(form[f"score_{s.id}"]).strip().replace(",", ".")
        cm = str(form.get(f"comment_{s.id}", "")).strip()
        if not v and not cm and s.id not in ids:
            continue
        x = None
        if v:
            try:
                x = float(v)
            except ValueError:
                x = math.nan
            if not 0 <= x <= a.max_score:
                db.rollback()
                flash(
                    r,
                    f"{s.full_name}: баға 0 мен {a.max_score} аралығында болуы "
                    "керек. Ештеңе сақталмады.",
                    "error",
                )
                return p
        w = get_or_create_work(db, a.id, s.id)
        w.score, w.comment = x, cm
    db.commit()
    flash(r, "Бағалар сақталды.")
    return p


@router.get("/works/{wid}/file")
def work_file(wid: int, u: User = Depends(teacher), db: Session = Depends(get_db)):
    w = db.get(Work, wid)
    if not w or not w.stored_name or w.activity.course.teacher_id != u.id:
        raise HTTPException(404, "Файл табылмады.")
    return FileResponse(UP / w.stored_name, filename=w.file_name,
                        media_type="application/octet-stream")
