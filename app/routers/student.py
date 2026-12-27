import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..db import UP, get_db
from ..deps import check_csrf, flash, go, render, require
from ..models import Activity, Course, User
from ..services import (
    attendance_percent, average, get_or_create_work, student_marks, student_works,
    week_plan,
)

router = APIRouter(prefix="/student")
student = require("student")
MAX = 10 * 1024 * 1024


def get_course(db: Session, u: User, cid: int) -> Course:
    c = db.get(Course, cid)
    if not c or u.group not in c.groups:
        raise HTTPException(404, "Пән табылмады.")
    return c


def get_activity(db: Session, u: User, aid: int) -> Activity:
    a = db.get(Activity, aid)
    if not a:
        raise HTTPException(404, "Тапсырма табылмады.")
    get_course(db, u, a.course_id)
    return a


@router.get("")
def dashboard(r: Request, u: User = Depends(student), db: Session = Depends(get_db)):
    cs, up = [], []
    for c in u.group.courses if u.group else []:
        ws = student_works(db, c.id, u.id)
        cs.append({
            "course": c,
            "average": average(list(ws.values())),
            "attendance": attendance_percent(student_marks(db, c.id, u.id)),
        })
        for a in c.activities:
            w = ws.get(a.id)
            done = w and (w.submitted_at or w.score is not None)
            if a.due and a.due >= date.today() and not done:
                up.append(a)
    up.sort(key=lambda a: a.due)
    return render(r, "student/dashboard.html", u, cards=cs, upcoming=up[:6])


@router.get("/courses/{cid}")
def course_page(
    r: Request,
    cid: int,
    tab: Literal["plan", "activities", "grades", "attendance"] = "plan",
    u: User = Depends(student),
    db: Session = Depends(get_db),
):
    c = get_course(db, u, cid)
    ws = student_works(db, c.id, u.id)
    ms = student_marks(db, c.id, u.id)
    return render(
        r, "student/course.html", u, course=c, tab=tab, works=ws,
        marks=ms, plan=week_plan(c), average=average(list(ws.values())),
        percent=attendance_percent(ms),
    )


@router.get("/activities/{aid}")
def activity_page(
    r: Request, aid: int,
    u: User = Depends(student), db: Session = Depends(get_db),
):
    a = get_activity(db, u, aid)
    w = student_works(db, a.course_id, u.id).get(a.id)
    return render(r, "student/activity.html", u, activity=a,
                  course=a.course, work=w)


@router.post("/activities/{aid}", dependencies=[Depends(check_csrf)])
def submit(
    r: Request,
    aid: int,
    text: str = Form(""),
    file: UploadFile | None = File(None),
    u: User = Depends(student),
    db: Session = Depends(get_db),
):
    a = get_activity(db, u, aid)
    p = go(f"/student/activities/{a.id}")
    w = get_or_create_work(db, a.id, u.id)
    if w.score is not None:
        flash(r, "Жұмыс бағаланып қойған, оны өзгертуге болмайды.", "error")
        return p

    ok = bool(file and file.filename)
    if not text.strip() and not ok:
        flash(r, "Файл таңдаңыз немесе жауап жазыңыз.", "error")
        return p

    old = None
    if ok:
        b = file.file.read(MAX + 1)
        if len(b) > MAX:
            flash(r, "Файл 10 МБ-тан аспауы керек.", "error")
            return p
        old, w.stored_name = w.stored_name, uuid.uuid4().hex
        w.file_name = file.filename.replace("\\", "/").split("/")[-1][-200:]
        (UP / w.stored_name).write_bytes(b)
    w.text = text.strip()
    w.submitted_at = datetime.now()
    db.commit()
    if old:
        (UP / old).unlink(missing_ok=True)
    flash(r, "Жұмыс жіберілді.")
    return p


@router.get("/activities/{aid}/file")
def my_file(aid: int, u: User = Depends(student), db: Session = Depends(get_db)):
    a = get_activity(db, u, aid)
    w = student_works(db, a.course_id, u.id).get(a.id)
    if not w or not w.stored_name:
        raise HTTPException(404, "Файл табылмады.")
    return FileResponse(UP / w.stored_name, filename=w.file_name,
                        media_type="application/octet-stream")
