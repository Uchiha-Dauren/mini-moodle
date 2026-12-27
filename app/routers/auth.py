from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import check_csrf, current_user, go, render
from ..models import User
from ..security import hash_password, verify_password

router = APIRouter()
DH = hash_password("dummy")


@router.get("/")
def home(u: User = Depends(current_user)):
    return go(f"/{u.role}")


@router.get("/login")
def login_page(r: Request):
    return render(r, "login.html")


@router.post("/login", dependencies=[Depends(check_csrf)])
def login(
    r: Request,
    login: str = Form(""),
    password: str = Form(""),
    db: Session = Depends(get_db),
):
    u = db.scalar(select(User).where(User.login == login.strip().lower()))
    ok = verify_password(password, u.password_hash if u else DH)
    if not (u and ok and u.active):
        return render(
            r, "login.html", login=login, status_code=401,
            error="Логин немесе құпия сөз қате. Ұмытсаңыз, админнен жаңасын сұраңыз.",
        )
    r.session.clear()
    r.session.update(uid=u.id, ver=u.session_version)
    return go(f"/{u.role}")


@router.post("/logout", dependencies=[Depends(check_csrf)])
def logout(r: Request):
    r.session.clear()
    return go("/login")
