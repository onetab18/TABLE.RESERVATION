from datetime import date as Date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter

from .auth import Current, Guest, Page, PerPage, Staff, page_result
from .db import DB, MOSCOW, expire_bookings, lock_schedule
from .errors import ApiError, forbidden, invalid, not_found
from .hall import one_table
from .schemas import BookingInput, Cancel, Confirm, PositiveId

router = APIRouter(tags=["Бронирования"])
STATUSES = ("pending", "confirmed", "cancelled", "completed")
BOOKING_SQL = """
    SELECT b.id, b.start_time, b.end_time, b.guests_count, b.comment, b.created_at, b.updated_at,
           json_build_object('id', t.id, 'number', t.number, 'seats', t.seats,
               'zone', json_build_object('id', z.id, 'name', z.name)) AS "table",
           json_build_object('id', u.id, 'full_name', u.full_name, 'phone', u.phone) AS "user",
           json_build_object('code', s.code, 'name', s.name) AS status,
           (r.id IS NOT NULL) AS has_review
    FROM bookings b JOIN restaurant_tables t ON t.id = b.table_id
    JOIN zones z ON z.id = t.zone_id JOIN users u ON u.id = b.user_id
    JOIN booking_statuses s ON s.id = b.status_id
    LEFT JOIN reviews r ON r.booking_id = b.id
"""


def now():
    return datetime.now(MOSCOW)


def refresh_expired(db):
    if db.execute("SELECT 1 FROM bookings WHERE status_id = 1 AND start_time <= statement_timestamp() LIMIT 1").fetchone():
        lock_schedule(db)
        expire_bookings(db)


def owned_booking(db, booking_id, user):
    booking = db.execute("SELECT * FROM bookings WHERE id = %s", (booking_id,)).fetchone()
    if booking is None:
        raise not_found()
    if user["role"] == "guest" and booking["user_id"] != user["id"]:
        raise forbidden()
    return booking


def booking_view(db, booking_id):
    return db.execute(BOOKING_SQL + " WHERE b.id = %s", (booking_id,)).fetchone()


def time_error(field, message):
    return ApiError(422, "BOOKING_TIME_INVALID", message, {field: message})


def validate_time(body):
    current = now()
    try:
        start = body.start_time.astimezone(MOSCOW)
        end = body.end_time.astimezone(MOSCOW)
    except (ValueError, OverflowError):
        raise time_error("start_time", "Дата вне допустимого диапазона") from None
    if not current + timedelta(hours=1) <= start <= current + timedelta(days=30):
        raise time_error("start_time", "Бронь можно создать от 1 часа до 30 дней до начала")
    if start.minute % 30 or start.second or start.microsecond:
        raise time_error("start_time", "Выберите время начала с шагом 30 минут")
    if start.time() < time(10):
        raise time_error("start_time", "Ресторан открывается в 10:00")
    duration = end - start
    if end.date() != start.date() or end.time() > time(23):
        raise time_error("end_time", "Бронь должна закончиться в тот же день до 23:00")
    if not timedelta(hours=1) <= duration <= timedelta(hours=4) or duration % timedelta(minutes=30):
        raise time_error("end_time", "Длительность от 1 до 4 часов с шагом 30 минут")
    return start, end


def history_entry(db, booking_id, previous, target, actor, comment, timestamp):
    db.execute("""
        INSERT INTO booking_status_history
            (booking_id, old_status_id, new_status_id, changed_by, comment, changed_at)
        VALUES (%s, %s, %s, %s, %s, %s)
    """, (booking_id, previous, target, actor, comment, timestamp))


@router.get("/booking-statuses")
def statuses(db: DB):
    return db.execute("SELECT id, code, name FROM booking_statuses ORDER BY id").fetchall()


@router.post("/bookings", status_code=201)
def create_booking(body: BookingInput, user: Guest, db: DB):
    lock_schedule(db)
    expire_bookings(db)
    start, end = validate_time(body)
    table = one_table(db, body.table_id)
    if table is None:
        raise not_found()
    table_active = one_table(db, body.table_id, only_active=True) is not None
    overlapping = db.execute("""
        SELECT 1 FROM bookings WHERE table_id = %s AND status_id IN (1, 2)
        AND start_time < %s AND end_time > %s LIMIT 1
    """, (body.table_id, end, start)).fetchone()
    if not table_active or overlapping:
        raise ApiError(409, "TABLE_NOT_AVAILABLE", "Столик занят на выбранное время или деактивирован")
    if body.guests_count > table["seats"]:
        message = f"Максимум {table['seats']} мест за этим столиком"
        raise ApiError(422, "TOO_MANY_GUESTS", message, {"guests_count": message})
    count = db.execute("SELECT count(*) FROM bookings WHERE user_id = %s AND status_id IN (1, 2)",
                       (user["id"],)).fetchone()["count"]
    if count >= 3:
        raise ApiError(409, "ACTIVE_BOOKINGS_LIMIT", "У вас уже 3 активные брони")
    row = db.execute("""
        INSERT INTO bookings (user_id, table_id, status_id, start_time, end_time, guests_count, comment)
        VALUES (%s, %s, 1, %s, %s, %s, %s) RETURNING id, created_at
    """, (user["id"], body.table_id, start, end, body.guests_count, body.comment)).fetchone()
    history_entry(db, row["id"], None, 1, user["id"], None, row["created_at"])
    return booking_view(db, row["id"])


@router.get("/bookings")
def list_bookings(user: Current, db: DB, status: str | None = None, date: Date | None = None,
                  zone_id: PositiveId | None = None, table_id: PositiveId | None = None,
                  user_id: PositiveId | None = None, sort: Literal["start_time", "-start_time"] = "start_time",
                  page: Page = 1, per_page: PerPage = 20):
    if user["role"] == "guest":
        if user_id is not None:
            raise forbidden()
        user_id = user["id"]
    states = status.split(",") if status else None
    if states and any(state not in STATUSES for state in states):
        raise invalid(status="Укажите допустимые статусы через запятую")
    refresh_expired(db)
    condition = """
        WHERE (%(states)s::text[] IS NULL OR s.code = ANY(%(states)s))
          AND (%(date)s::date IS NULL OR (b.start_time AT TIME ZONE 'Europe/Moscow')::date = %(date)s)
          AND (%(zone)s::int IS NULL OR t.zone_id = %(zone)s)
          AND (%(table)s::int IS NULL OR b.table_id = %(table)s)
          AND (%(user)s::int IS NULL OR b.user_id = %(user)s)
    """
    args = {"states": states, "date": date, "zone": zone_id, "table": table_id, "user": user_id,
            "limit": per_page, "offset": (page - 1) * per_page}
    total = db.execute("SELECT count(*) FROM bookings b JOIN restaurant_tables t ON t.id = b.table_id "
                       "JOIN booking_statuses s ON s.id = b.status_id" + condition, args).fetchone()["count"]
    order = "DESC" if sort == "-start_time" else "ASC"
    items = db.execute(BOOKING_SQL + condition + f" ORDER BY b.start_time {order}, b.id {order}"
                       " LIMIT %(limit)s OFFSET %(offset)s", args).fetchall()
    return page_result(items, total, page, per_page)


@router.get("/bookings/{id}")
def details(id: PositiveId, user: Current, db: DB):
    owned_booking(db, id, user)
    refresh_expired(db)
    return booking_view(db, id)


def transition(db, id, user, target, comment=None):
    lock_schedule(db)
    expire_bookings(db)
    booking = owned_booking(db, id, user)
    status = booking["status_id"]
    start = booking["start_time"]
    changed_at = now()
    if target == 2:
        allowed = status == 1 and changed_at < start
    elif target == 4:
        allowed = status == 2 and changed_at >= start
    else:
        if status == 2 and user["role"] == "guest" and changed_at > start - timedelta(hours=2):
            raise ApiError(409, "CANCEL_TOO_LATE", "Подтверждённую бронь можно отменить не позднее чем за 2 часа")
        allowed = status == 1 or (status == 2 and changed_at < start)
    if not allowed:
        raise ApiError(409, "INVALID_STATUS_TRANSITION", "Этот переход статуса сейчас недоступен")
    db.execute("UPDATE bookings SET status_id = %s, updated_at = %s WHERE id = %s", (target, changed_at, id))
    history_entry(db, id, status, target, user["id"], comment, changed_at)
    return booking_view(db, id)


@router.patch("/bookings/{id}/confirm")
def confirm(id: PositiveId, user: Staff, db: DB, body: Confirm | None = None):
    return transition(db, id, user, 2, body.comment if body else None)


@router.patch("/bookings/{id}/cancel")
def cancel(id: PositiveId, user: Current, db: DB, body: Cancel | None = None):
    return transition(db, id, user, 3, body.reason if body else None)


@router.patch("/bookings/{id}/complete")
def complete(id: PositiveId, user: Staff, db: DB):
    return transition(db, id, user, 4)


@router.get("/bookings/{id}/history")
def history(id: PositiveId, user: Current, db: DB):
    owned_booking(db, id, user)
    refresh_expired(db)
    return db.execute("""
        SELECT h.id,
            CASE WHEN o.id IS NOT NULL THEN json_build_object('code', o.code, 'name', o.name) END AS old_status,
            json_build_object('code', n.code, 'name', n.name) AS new_status,
            CASE WHEN u.id IS NOT NULL THEN
                json_build_object('id', u.id, 'full_name', u.full_name, 'role', r.code) END AS changed_by,
            h.changed_at, h.comment
        FROM booking_status_history h LEFT JOIN booking_statuses o ON o.id = h.old_status_id
        JOIN booking_statuses n ON n.id = h.new_status_id
        LEFT JOIN users u ON u.id = h.changed_by LEFT JOIN roles r ON r.id = u.role_id
        WHERE h.booking_id = %s ORDER BY h.changed_at, h.id
    """, (id,)).fetchall()
