import os

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import models
from .db import ROOT, UP, Base, engine
from .deps import NotLoggedIn, go, render
from .routers import admin, auth, student, teacher
from .security import get_secret_key

Base.metadata.create_all(engine)
UP.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Дәптер", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=get_secret_key(),
    same_site="lax",
    https_only=os.getenv("HTTPS_ONLY") == "1",
    max_age=60 * 60 * 12,
)
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")

for m in (auth, student, teacher, admin):
    app.include_router(m.router)


@app.exception_handler(NotLoggedIn)
async def to_login(r: Request, _):
    return go("/login")


@app.exception_handler(HTTPException)
async def error_page(r: Request, e: HTTPException):
    text = "Мұндай бет табылмады." if e.detail == "Not Found" else e.detail
    return render(
        r, "error.html", code=e.status_code, text=text,
        status_code=e.status_code,
    )
