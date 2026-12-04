import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

import bcrypt
import jwt
from fastapi import APIRouter, Depends, Header, Query

from .db import DB
from .errors import ApiError, forbidden, not_found
from .schemas import BlockInput, Login, Profile, Registration, Role, RoleInput

router = APIRouter(tags=["Пользователи"])
SECRET = os.getenv("JWT_SECRET", secrets.token_urlsafe(48))
JWT_ALGORITHM = "HS256"
TOKEN_LIFETIME = timedelta(hours=24)
USER_SQL = """
    SELECT u.id, u.full_name, u.phone, u.email, u.is_blocked, u.created_at, r.code AS role
    FROM users u JOIN roles r ON r.id = u.role_id
"""
RU_UPPER = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
RU_LOWER = RU_UPPER.lower()


def password_bytes(password):
    # SHA-256 перед bcrypt позволяет принять любой пароль по контракту
    # без усечения bcrypt на 72 байтах, включая кириллицу.
    return hashlib.sha256(password.encode("utf-8")).hexdigest().encode("ascii")


def hash_password(password):
    return bcrypt.hashpw(password_bytes(password), bcrypt.gensalt()).decode("ascii")


DUMMY_HASH = hash_password(secrets.token_urlsafe(32))


def user_by_id(db, user_id):
    return db.execute(USER_SQL + " WHERE u.id = %s", (user_id,)).fetchone()


def session(user):
    token = jwt.encode(
        {"sub": str(user["id"]), "role": user["role"], "exp": datetime.now(timezone.utc) + TOKEN_LIFETIME},
        SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return {"user": user, "access_token": token, "token_type": "Bearer", "expires_in": 86400}


def unauthorized():
    return ApiError(401, "UNAUTHORIZED", "Для этого действия нужно войти в систему")


def blocked():
    return ApiError(403, "USER_BLOCKED", "Учётная запись заблокирована")


def optional_user(db: DB, authorization: Annotated[str | None, Header()] = None):
    if authorization is None:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise unauthorized()
    try:
        payload = jwt.decode(token, SECRET, algorithms=[JWT_ALGORITHM], options={"require": ["sub", "exp"]})
        user_id = int(payload["sub"])
        if not 0 < user_id <= 2147483647:
            raise ValueError
    except (jwt.PyJWTError, ValueError):
        raise unauthorized() from None
    user = user_by_id(db, user_id)
    if user is None:
        raise unauthorized()
    if user["is_blocked"]:
        raise blocked()
    return user


OptionalUser = Annotated[dict | None, Depends(optional_user)]


def require_role(*roles):
    def authorize(user: OptionalUser):
        if user is None:
            raise unauthorized()
        if roles and user["role"] not in roles:
            raise forbidden()
        return user

    return Depends(authorize)


Current = Annotated[dict, require_role()]
Guest = Annotated[dict, require_role("guest")]
Staff = Annotated[dict, require_role("manager", "admin")]
Admin = Annotated[dict, require_role("admin")]


def visitor(user: OptionalUser):
    if user is not None:
        raise forbidden()


def admin_flag(value, user):
    if value and (user is None or user["role"] != "admin"):
        raise forbidden()


def page_result(items, total, page, per_page):
    return {"items": items, "page": page, "per_page": per_page, "total": total}


Page = Annotated[int, Query(ge=1, le=2147483647)]
PerPage = Annotated[int, Query(ge=1, le=100)]


@router.post("/auth/register", status_code=201, dependencies=[Depends(visitor)])
def register(body: Registration, db: DB):
    row = db.execute(
        """INSERT INTO users (full_name, phone, email, password_hash)
           VALUES (%s, %s, %s, %s) RETURNING id""",
        (body.full_name, body.phone, body.email, hash_password(body.password)),
    ).fetchone()
    return session(user_by_id(db, row["id"]))


@router.post("/auth/login", dependencies=[Depends(visitor)])
def login(body: Login, db: DB):
    credentials = db.execute("SELECT id, password_hash FROM users WHERE email = %s", (body.email,)).fetchone()
    stored = credentials["password_hash"] if credentials else DUMMY_HASH
    if not bcrypt.checkpw(password_bytes(body.password), stored.encode("ascii")) or credentials is None:
        raise ApiError(401, "INVALID_CREDENTIALS", "Неверный e-mail или пароль")
    user = user_by_id(db, credentials["id"])
    if user["is_blocked"]:
        raise blocked()
    return session(user)


@router.get("/auth/me")
def profile(user: Current):
    return user


@router.patch("/auth/me")
def update_profile(body: Profile, user: Current, db: DB):
    db.execute(
        "UPDATE users SET full_name = COALESCE(%s, full_name), phone = COALESCE(%s, phone) WHERE id = %s",
        (body.full_name, body.phone, user["id"]),
    )
    return user_by_id(db, user["id"])


@router.get("/roles")
def roles(db: DB, admin: Admin):
    return db.execute("SELECT id, code, name FROM roles ORDER BY id").fetchall()


@router.get("/users")
def users(db: DB, admin: Admin, role: Role | None = None, search: str | None = None,
          is_blocked: bool | None = None, page: Page = 1, per_page: PerPage = 20):
    condition = """
        WHERE (%(role)s::text IS NULL OR r.code = %(role)s)
          AND (%(blocked)s::boolean IS NULL OR u.is_blocked = %(blocked)s)
          AND (%(search)s::text IS NULL
            OR strpos(lower(translate(u.full_name, %(ru_upper)s, %(ru_lower)s)), %(search)s) > 0
            OR strpos(u.email, %(search)s) > 0 OR strpos(u.phone, %(search)s) > 0)
    """
    args = {"role": role, "search": search.strip().lower() if search else None, "blocked": is_blocked,
            "ru_upper": RU_UPPER, "ru_lower": RU_LOWER, "limit": per_page, "offset": (page - 1) * per_page}
    total = db.execute("SELECT count(*) FROM users u JOIN roles r ON r.id = u.role_id" + condition, args).fetchone()["count"]
    items = db.execute(USER_SQL + condition + " ORDER BY u.id LIMIT %(limit)s OFFSET %(offset)s", args).fetchall()
    return page_result(items, total, page, per_page)


def prevent_self(admin, user_id):
    if admin["id"] == user_id:
        raise ApiError(409, "CANNOT_CHANGE_SELF", "Нельзя менять свою роль или блокировку")


@router.patch("/users/{id}/role")
def change_role(id: int, body: RoleInput, db: DB, admin: Admin):
    prevent_self(admin, id)
    if not db.execute("UPDATE users SET role_id = (SELECT id FROM roles WHERE code = %s) WHERE id = %s",
                      (body.role, id)).rowcount:
        raise not_found()
    return user_by_id(db, id)


@router.patch("/users/{id}/block")
def change_block(id: int, body: BlockInput, db: DB, admin: Admin):
    prevent_self(admin, id)
    if not db.execute("UPDATE users SET is_blocked = %s WHERE id = %s", (body.is_blocked, id)).rowcount:
        raise not_found()
    return user_by_id(db, id)
