import re
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import UP, get_db
from ..deps import check_csrf, flash, form_data, go, render, require
from ..models import KINDS, ROLES, Activity, Course, Group, User, WeekTopic
from ..security import generate_password, hash_password
from ..services import week_plan

router = APIRouter(prefix="/admin")
admin = require("admin")
LR = re.compile(r"[a-z0-9._-]{3,50}")


def find(db: Session, m, i: int):
    x = db.get(m, i)
    if not x:
        raise HTTPException(404, "Жазба табылмады.")
    return x


def all_groups(db: Session) -> list[Group]:
    return list(db.scalars(select(Group).order_by(Group.name)))


def users_page(r: Request, db: Session, u: User, **ctx):
    ps = db.scalars(select(User).order_by(User.role, User.full_name)).all()
    return render(r, "admin/users.html", u, people=ps,
                  groups=all_groups(db), **ctx)


@router.get("")
def users(r: Request, u: User = Depends(admin), db: Session = Depends(get_db)):
    return users_page(r, db, u)


@router.post("/users", dependencies=[Depends(check_csrf)])
def create_user(
    r: Request,
    full_name: str = Form(""), login: str = Form(""), password: str = Form(""),
    role: str = Form("student"), group_id: str = Form(""),
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    full_name, login = full_name.strip(), login.strip().lower()
    g = db.get(Group, int(group_id)) if group_id.isdecimal() else None
    e = None
    if not full_name:
        e = "Аты-жөнін жазыңыз."
    elif not LR.fullmatch(login):
        e = "Логин: 3-50 таңба, тек латын әріптері, сандар және . _ -"
    elif db.scalar(select(User).where(User.login == login)):
        e = f"«{login}» логині бос емес, басқасын таңдаңыз."
    elif password and len(password) < 8:
        e = "Құпия сөз кемінде 8 таңба болуы керек."
    elif role not in ROLES:
        e = "Рөл қате."
    elif role == "student" and not g:
        e = "Студентке топ таңдаңыз."
    if e:
        return users_page(
            r, db, u, error=e, status_code=400,
            old=dict(full_name=full_name, login=login, role=role, group_id=group_id),
        )
    password = password or generate_password()
    db.add(User(full_name=full_name, login=login, role=role,
                password_hash=hash_password(password),
                group=g if role == "student" else None))
    db.commit()
    return users_page(r, db, u,
                      issued=dict(name=full_name, login=login, password=password))


@router.post("/users/{uid}/reset", dependencies=[Depends(check_csrf)])
def reset_password(
    r: Request, uid: int,
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    t = find(db, User, uid)
    pw = generate_password()
    t.password_hash = hash_password(pw)
    t.session_version += 1
    if t.id == u.id:
        r.session["ver"] = t.session_version
    db.commit()
    return users_page(r, db, u, issued=dict(
        name=t.full_name, login=t.login, password=pw))


@router.post("/users/{uid}/toggle", dependencies=[Depends(check_csrf)])
def toggle_user(
    r: Request, uid: int,
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    t = find(db, User, uid)
    if t.id == u.id:
        flash(r, "Өз аккаунтыңызды бұғаттай алмайсыз.", "error")
    else:
        t.active = not t.active
        db.commit()
        flash(r, f"{t.full_name}: "
                 f"{'аккаунт ашылды' if t.active else 'аккаунт бұғатталды'}.")
    return go("/admin")


@router.post("/users/{uid}/group", dependencies=[Depends(check_csrf)])
def move_user(
    r: Request, uid: int, group_id: int = Form(...),
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    t = find(db, User, uid)
    if t.role == "student":
        t.group = find(db, Group, group_id)
        db.commit()
        flash(r, f"{t.full_name} енді {t.group.name} тобында.")
    return go("/admin")


@router.get("/groups")
def groups(r: Request, u: User = Depends(admin), db: Session = Depends(get_db)):
    return render(r, "admin/groups.html", u, groups=all_groups(db))


@router.post("/groups", dependencies=[Depends(check_csrf)])
def create_group(
    r: Request, name: str = Form(""),
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    name = name.strip()
    if not name:
        flash(r, "Топтың атын жазыңыз.", "error")
    elif db.scalar(select(Group).where(Group.name == name)):
        flash(r, f"{name} тобы бұрыннан бар.", "error")
    else:
        db.add(Group(name=name))
        db.commit()
        flash(r, f"{name} тобы қосылды.")
    return go("/admin/groups")


def teachers(db: Session) -> list[User]:
    return list(db.scalars(
        select(User).where(User.role == "teacher", User.active).order_by(User.full_name)))


def fill_course(db: Session, c: Course, form) -> str | None:
    name = str(form.get("name", "")).strip()
    tid, wk = str(form.get("teacher_id", "")), str(form.get("weeks", ""))
    t = db.get(User, int(tid)) if tid.isdecimal() else None
    if not name:
        return "Пәннің атын жазыңыз."
    if not t or t.role != "teacher":
        return "Мұғалім таңдаңыз."
    if not wk.isdecimal() or not 1 <= int(wk) <= 30:
        return "Апта саны 1 мен 30 аралығында болуы керек."
    if any(a.week > int(wk) for a in c.activities):
        return "Соңғы апталарда тапсырма бар. Алдымен соларды өшіріңіз."
    ids = [int(g) for g in form.getlist("groups") if str(g).isdecimal()]
    c.name, c.weeks, c.teacher = name, int(wk), t
    c.groups = list(db.scalars(select(Group).where(Group.id.in_(ids))))
    return None


@router.get("/courses")
def courses(r: Request, u: User = Depends(admin), db: Session = Depends(get_db)):
    return render(r, "admin/courses.html", u, groups=all_groups(db),
                  teachers=teachers(db),
                  courses=db.scalars(select(Course).order_by(Course.name)).all())


@router.post("/courses", dependencies=[Depends(check_csrf)])
def create_course(
    r: Request, form=Depends(form_data),
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    c = Course()
    with db.no_autoflush:
        e = fill_course(db, c, form)
    if e:
        db.rollback()
        flash(r, e, "error")
        return go("/admin/courses")
    db.add(c)
    db.commit()
    flash(r, "Пән ашылды. Енді апталық жоспарын толтырыңыз.")
    return go(f"/admin/courses/{c.id}")


@router.get("/courses/{cid}")
def course_page(
    r: Request, cid: int,
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    c = find(db, Course, cid)
    ts = teachers(db)
    if c.teacher not in ts:
        ts.append(c.teacher)
    return render(r, "admin/course.html", u, course=c,
                  plan=week_plan(c), groups=all_groups(db), teachers=ts)


@router.post("/courses/{cid}", dependencies=[Depends(check_csrf)])
def update_course(
    r: Request, cid: int, form=Depends(form_data),
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    c = find(db, Course, cid)
    e = fill_course(db, c, form)
    if e:
        flash(r, e, "error")
    else:
        db.commit()
        flash(r, "Пән сақталды.")
    return go(f"/admin/courses/{cid}")


@router.post("/courses/{cid}/topics", dependencies=[Depends(check_csrf)])
def save_topics(
    r: Request, cid: int, form=Depends(form_data),
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    c = find(db, Course, cid)
    for k in range(1, c.weeks + 1):
        tp = str(form.get(f"topic_{k}", "")).strip()[:200]
        db.merge(WeekTopic(course_id=c.id, week=k, topic=tp))
    db.commit()
    flash(r, "Апта тақырыптары сақталды.")
    return go(f"/admin/courses/{c.id}")


@router.post("/courses/{cid}/activities", dependencies=[Depends(check_csrf)])
def add_activity(
    r: Request, cid: int,
    title: str = Form(""), kind: str = Form(""), week: int = Form(...),
    due: str = Form(""), max_score: int = Form(100), description: str = Form(""),
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    c = find(db, Course, cid)
    try:
        d = date.fromisoformat(due) if due else None
    except ValueError:
        raise HTTPException(400, "Күн қате жазылған.")
    if (not title.strip() or kind not in KINDS or not 1 <= week <= c.weeks
            or not 1 <= max_score <= 1000):
        flash(r, "Тапсырма қосылмады: атын, аптасын және максимум балын тексеріңіз.",
              "error")
    else:
        db.add(Activity(course_id=c.id, title=title.strip()[:200], kind=kind, week=week,
                        due=d, max_score=max_score, description=description.strip()))
        db.commit()
        flash(r, f"{week}-аптаға «{title.strip()}» қосылды.")
    return go(f"/admin/courses/{c.id}")


@router.post("/activities/{aid}/delete", dependencies=[Depends(check_csrf)])
def delete_activity(
    r: Request, aid: int,
    u: User = Depends(admin), db: Session = Depends(get_db),
):
    a = find(db, Activity, aid)
    fs = [w.stored_name for w in a.works if w.stored_name]
    cid = a.course_id
    db.delete(a)
    db.commit()
    for name in fs:
        (UP / name).unlink(missing_ok=True)
    flash(r, "Тапсырма өшірілді.")
    return go(f"/admin/courses/{cid}")
