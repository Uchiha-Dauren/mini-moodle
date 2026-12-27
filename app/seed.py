import sys
from datetime import date, datetime, timedelta

from sqlalchemy import select

from .db import Base, SessionLocal, engine
from .models import (
    Activity, Attendance, Course, Group, Lesson, User, WeekTopic, Work,
)
from .security import generate_password, hash_password

PW = "demo12345"


def make_user(name, login, role, group=None, password=PW):
    return User(full_name=name, login=login, role=role, group=group,
                password_hash=hash_password(password))


def demo(db):
    td = date.today()
    g1, g2 = Group(name="SE-2501"), Group(name="SE-2502")
    t1 = make_user("Айгүл Нұрланова", "teacher1", "teacher")
    t2 = make_user("Ерлан Сәдуақасов", "teacher2", "teacher")
    s1 = [make_user(n, f"student{i}", "student", g1) for i, n in enumerate(
        ["Алихан Бекенов", "Мадина Оспанова", "Нұрсұлтан Ахметов", "Дана Қасымова"], 1)]
    s2 = [make_user(n, f"student{i}", "student", g2) for i, n in enumerate(
        ["Тимур Жақсыбеков", "Әсел Мұратова"], 5)]
    db.add_all([make_user("Жүйе админі", "admin", "admin"), t1, t2, *s1, *s2])

    pl = [
        ("Python бағдарламалау", t1, [g1, g2],
         ["Кіріспе, айнымалылар", "Шарттар мен циклдер", "Функциялар", "Тізім мен сөздік",
          "Файлдармен жұмыс", "ООП негіздері"]),
        ("Дерекқорлар", t2, [g1],
         ["Реляциялық модель", "SELECT сұраныстары", "JOIN", "Нормалдау",
          "Индекстер", "Транзакциялар"]),
        ("Веб-технологиялар", t1, [g1],
         ["HTTP қалай жұмыс істейді", "HTML және CSS", "JavaScript негіздері",
          "REST API", "Аутентификация", "Деплой"]),
    ]
    sc = [92, 78, 85, 64]
    for ci, (nm, t, gs, tp) in enumerate(pl):
        c = Course(name=nm, teacher=t, groups=gs, weeks=10)
        c.topics = [WeekTopic(week=i, topic=t) for i, t in enumerate(tp, 1)]
        for k in range(1, 6):
            dd = td + timedelta(days=(k - 4) * 7 + 3 + ci)
            kd = "assignment" if k % 2 == 0 else "practice"
            c.activities.append(Activity(
                week=k, kind=kd, due=dd, title=f"{tp[k - 1]}: "
                f"{'үй жұмысы' if kd == 'assignment' else 'практика'}",
                description="Тапсырманы орындап, файлды немесе жауабыңызды осында жүктеңіз."))
        for a in c.activities[:3]:
            for i, s in enumerate(s1):
                ok = a.week < 3
                if a.week == 3 and i == 0:
                    continue
                a.works.append(Work(
                    student=s, text="Жұмыс дайын.",
                    submitted_at=datetime.combine(a.due - timedelta(days=1), datetime.min.time())
                    .replace(hour=18, minute=30),
                    score=max(0, sc[i] - ci * 3 + a.week) if ok else None,
                    comment="Жақсы жұмыс" if ok and i == 0 else ""))
        db.add(c)
        db.flush()
        for n, b in enumerate((21, 14, 7)):
            for g, ps in ((g1, s1), (g2, s2)):
                if g not in gs:
                    continue
                ln = Lesson(group_id=g.id, day=td - timedelta(days=b - ci))
                ln.marks = [
                    Attendance(student_id=s.id, status=(
                        "absent" if (i + n + ci) % 5 == 4 else
                        "late" if (i + n) % 4 == 3 else "present"))
                    for i, s in enumerate(ps)]
                c.lessons.append(ln)


def main():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.scalar(select(User).limit(1)):
            sys.exit("Базада қолданушылар бар. Жаңадан бастау үшін dapter.db файлын өшіріңіз.")
        if sys.argv[1:] == ["admin"]:
            pw = generate_password()
            db.add(make_user("Админ", "admin", "admin", password=pw))
            db.commit()
            print(f"Админ дайын. Логин: admin  Құпия сөз: {pw}")
            return
        demo(db)
        db.commit()
        print(f"Демо дайын: admin, teacher1, student1. Құпия сөз: {PW}")


if __name__ == "__main__":
    main()
