import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from psycopg.errors import IntegrityError
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from . import auth, bookings, hall, reviews
from .db import POOL, ROOT, expire_bookings, initialize, lock_schedule
from .errors import ApiError, api_error, constraint_error, http_error, not_found, server_error, validation_error
from .schemas import Registration

logger = logging.getLogger("uvicorn.error")


def bootstrap():
    with POOL.connection() as conn:
        initialize(conn)
        if conn.execute("SELECT 1 FROM users WHERE role_id = 3 LIMIT 1").fetchone() is None:
            try:
                admin = Registration(
                    full_name=os.getenv("ADMIN_NAME", "Администратор ресторана"),
                    phone=os.getenv("ADMIN_PHONE", "+79000000001"),
                    email=os.getenv("ADMIN_EMAIL", "admin@restaurant.test"),
                    password=os.getenv("ADMIN_PASSWORD", ""),
                    personal_data_consent=True,
                )
            except ValidationError:
                raise RuntimeError("Укажите пароль администратора в ADMIN_PASSWORD и корректные ADMIN_EMAIL / ADMIN_PHONE") from None
            conn.execute("""
                INSERT INTO users (role_id, full_name, phone, email, password_hash) VALUES (3, %s, %s, %s, %s)
            """, (admin.full_name, admin.phone, admin.email, auth.hash_password(admin.password)))
        expire_bookings(conn)


def expiration_tick():
    with POOL.connection() as conn:
        lock_schedule(conn)
        expire_bookings(conn)


async def expiration_worker():
    while True:
        await asyncio.sleep(5)
        try:
            await asyncio.to_thread(expiration_tick)
        except Exception:
            logger.exception("Не удалось обработать истёкшие брони")


@asynccontextmanager
async def lifespan(app):
    POOL.open()
    worker = None
    try:
        await asyncio.to_thread(POOL.wait, 15)
        await asyncio.to_thread(bootstrap)
        worker = asyncio.create_task(expiration_worker())
        yield
    finally:
        if worker:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
        await asyncio.to_thread(POOL.close)


app = FastAPI(title="Бронирование столиков", version="1.0", lifespan=lifespan, docs_url="/docs")
for error, handler in [
    (ApiError, api_error), (RequestValidationError, validation_error), (HTTPException, http_error),
    (IntegrityError, constraint_error), (Exception, server_error),
]:
    app.add_exception_handler(error, handler)

for module in (auth, hall, bookings, reviews):
    app.include_router(module.router, prefix="/api/v1")


@app.middleware("http")
async def prevent_personal_data_cache(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


dist = ROOT.parent / "frontend" / "dist"
if (dist / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def frontend():
        return FileResponse(dist / "index.html")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return FileResponse(dist / "favicon.svg")

    @app.get("/{path:path}", include_in_schema=False)
    def fallback(path: str):
        raise not_found()
