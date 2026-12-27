import secrets
from datetime import date

from fastapi import Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .db import ROOT, get_db
from .models import KINDS, ROLES, STATUSES, User

tpl = Jinja2Templates(ROOT / "app" / "templates")
tpl.env.globals.update(KINDS=KINDS, ROLES=ROLES, STATUSES=STATUSES)
tpl.env.filters["day"] = lambda d: d.strftime("%d.%m.%Y") if d else "-"
tpl.env.filters["num"] = lambda n: "-" if n is None else f"{n:g}"


class NotLoggedIn(Exception):
    pass


def csrf_token(r: Request) -> str:
    return r.session.setdefault("csrf", secrets.token_hex(16))


def check_csrf(r: Request, csrf: str = Form("")):
    e = r.session.get("csrf", "")
    if not e or not secrets.compare_digest(csrf.encode(), e.encode()):
        raise HTTPException(403, "Форма ескірген. Бетті жаңартып, қайта жіберіңіз.")


def current_user(r: Request, db: Session = Depends(get_db)) -> User:
    u = db.get(User, r.session.get("uid", 0))
    if (
        not u
        or not u.active
        or u.session_version != r.session.get("ver")
    ):
        raise NotLoggedIn
    return u


def require(role: str):
    def checker(u: User = Depends(current_user)) -> User:
        if u.role != role:
            raise HTTPException(403, "Бұл бетке рұқсатыңыз жоқ.")
        return u

    return checker


async def form_data(r: Request):
    return await r.form()


def flash(r: Request, text: str, kind: str = "ok"):
    r.session["flash"] = [kind, text]


def go(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def render(r: Request, name: str, u: User | None = None, **ctx):
    ctx.update(
        user=u,
        csrf=csrf_token(r),
        flash=r.session.pop("flash", None),
        today=date.today(),
    )
    v = ctx.pop("status_code", 200)
    return tpl.TemplateResponse(r, name, ctx, status_code=v)
