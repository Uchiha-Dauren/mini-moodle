from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Activity, Attendance, Course, Lesson, Work


def average(ws: list[Work]) -> float | None:
    ms = [w.score / w.activity.max_score * 100 for w in ws if w.score is not None]
    return round(sum(ms) / len(ms), 1) if ms else None


def attendance_percent(ms: list[Attendance]) -> int | None:
    if not ms:
        return None
    return round(sum(m.status != "absent" for m in ms) / len(ms) * 100)


def student_works(db: Session, cid: int, sid: int) -> dict[int, Work]:
    rows = db.scalars(
        select(Work)
        .join(Activity)
        .where(Activity.course_id == cid, Work.student_id == sid)
    )
    return {w.activity_id: w for w in rows}


def student_marks(db: Session, cid: int, sid: int) -> list[Attendance]:
    return list(
        db.scalars(
            select(Attendance)
            .join(Lesson)
            .where(Lesson.course_id == cid, Attendance.student_id == sid)
            .order_by(Lesson.day)
        )
    )


def week_plan(c: Course) -> list[dict]:
    tp = {t.week: t.topic for t in c.topics}
    return [
        {
            "number": n,
            "topic": tp.get(n, ""),
            "activities": [a for a in c.activities if a.week == n],
        }
        for n in range(1, c.weeks + 1)
    ]


def get_or_create_work(db: Session, aid: int, sid: int) -> Work:
    w = db.scalar(
        select(Work).where(
            Work.activity_id == aid, Work.student_id == sid
        )
    )
    if not w:
        w = Work(activity_id=aid, student_id=sid, comment="", text="")
        db.add(w)
    return w
