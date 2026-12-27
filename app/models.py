from datetime import date, datetime

from sqlalchemy import Column, ForeignKey, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

ROLES = {"student": "Студент", "teacher": "Мұғалім", "admin": "Админ"}
KINDS = {"practice": "Practice task", "assignment": "Assignment"}
STATUSES = {"present": "Қатысты", "late": "Кешікті", "absent": "Қатыспады"}

course_groups = Table(
    "course_groups",
    Base.metadata,
    Column("course_id", ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True),
    Column("group_id", ForeignKey("groups.id"), primary_key=True),
)


class Group(Base):
    __tablename__ = "groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    students: Mapped[list["User"]] = relationship(
        back_populates="group", order_by="User.full_name"
    )
    courses: Mapped[list["Course"]] = relationship(
        secondary=course_groups, back_populates="groups", order_by="Course.name"
    )


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    login: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(10))
    active: Mapped[bool] = mapped_column(default=True)
    session_version: Mapped[int] = mapped_column(default=1)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id"))
    group: Mapped[Group | None] = relationship(back_populates="students")
    courses: Mapped[list["Course"]] = relationship(
        back_populates="teacher", order_by="Course.name"
    )


class Course(Base):
    __tablename__ = "courses"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    weeks: Mapped[int] = mapped_column(default=10)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    teacher: Mapped[User] = relationship(back_populates="courses")
    groups: Mapped[list[Group]] = relationship(
        secondary=course_groups, back_populates="courses", order_by="Group.name"
    )
    topics: Mapped[list["WeekTopic"]] = relationship(cascade="all, delete-orphan")
    activities: Mapped[list["Activity"]] = relationship(
        back_populates="course",
        cascade="all, delete-orphan",
        order_by="Activity.week, Activity.id",
    )
    lessons: Mapped[list["Lesson"]] = relationship(
        back_populates="course", cascade="all, delete-orphan", order_by="Lesson.day"
    )


class WeekTopic(Base):
    __tablename__ = "week_topics"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), primary_key=True)
    week: Mapped[int] = mapped_column(primary_key=True)
    topic: Mapped[str] = mapped_column(String(200))


class Activity(Base):
    __tablename__ = "activities"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    week: Mapped[int]
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    due: Mapped[date | None]
    max_score: Mapped[int] = mapped_column(default=100)
    course: Mapped[Course] = relationship(back_populates="activities")
    works: Mapped[list["Work"]] = relationship(
        back_populates="activity", cascade="all, delete-orphan"
    )


class Work(Base):
    __tablename__ = "works"
    __table_args__ = (UniqueConstraint("activity_id", "student_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activities.id"))
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(Text, default="")
    file_name: Mapped[str | None] = mapped_column(String(255))
    stored_name: Mapped[str | None] = mapped_column(String(64))
    submitted_at: Mapped[datetime | None]
    score: Mapped[float | None]
    comment: Mapped[str] = mapped_column(Text, default="")
    activity: Mapped[Activity] = relationship(back_populates="works")
    student: Mapped[User] = relationship()

    @property
    def is_late(self) -> bool:
        due = self.activity.due
        return bool(due and self.submitted_at and self.submitted_at.date() > due)


class Lesson(Base):
    __tablename__ = "lessons"
    __table_args__ = (UniqueConstraint("course_id", "group_id", "day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    day: Mapped[date]
    course: Mapped[Course] = relationship(back_populates="lessons")
    marks: Mapped[list["Attendance"]] = relationship(cascade="all, delete-orphan")


class Attendance(Base):
    __tablename__ = "attendance"
    lesson_id: Mapped[int] = mapped_column(ForeignKey("lessons.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(10))
    lesson: Mapped[Lesson] = relationship(back_populates="marks")
