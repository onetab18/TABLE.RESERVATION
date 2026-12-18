from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Query

from .auth import Admin, OptionalUser, admin_flag
from .db import DB, lock_schedule, expire_bookings
from .errors import ApiError, invalid, not_found
from .schemas import PositiveId, Position, TableInput, TableUpdate, Time, ZoneInput, ZoneUpdate

router = APIRouter(tags=["Схема зала"])
TABLE_SQL = """
    SELECT t.id, t.number, t.zone_id, z.name AS zone_name, t.seats,
           t.pos_x, t.pos_y, t.width, t.height, t.shape, t.is_active
"""
TABLE_FROM = """
    FROM restaurant_tables t JOIN zones z ON z.id = t.zone_id
"""
ZONE_FIELDS = "id, name, description, is_active"


def one_table(db, id, only_active=False):
    return db.execute(TABLE_SQL + TABLE_FROM + """
        WHERE t.id = %s AND (NOT %s OR (t.is_active AND z.is_active))
    """, (id, only_active)).fetchone()


def check_deactivation(db, field, object_id):
    column = {"zone": "t.zone_id", "table": "b.table_id"}[field]
    if db.execute(f"""
        SELECT 1 FROM bookings b JOIN restaurant_tables t ON t.id = b.table_id
        WHERE {column} = %s AND b.status_id IN (1, 2) LIMIT 1
    """, (object_id,)).fetchone():
        raise ApiError(409, "ACTIVE_BOOKINGS_EXIST", "Деактивация невозможна: есть активные брони")


@router.get("/zones")
def list_zones(db: DB, user: OptionalUser, include_inactive: bool = False):
    admin_flag(include_inactive, user)
    return db.execute("SELECT " + ZONE_FIELDS + " FROM zones WHERE is_active OR %s ORDER BY id",
                      (include_inactive,)).fetchall()


@router.post("/zones", status_code=201)
def add_zone(body: ZoneInput, db: DB, admin: Admin):
    lock_schedule(db)
    if db.execute("SELECT count(*) FROM zones").fetchone()["count"] >= 10:
        raise invalid(name="Достигнут предел: 10 зон")
    return db.execute(
        "INSERT INTO zones (name, description) VALUES (%s, %s) RETURNING " + ZONE_FIELDS,
        (body.name, body.description),
    ).fetchone()


def update_zone(db, id, body):
    lock_schedule(db)
    expire_bookings(db)
    if body is None or not body.is_active:
        check_deactivation(db, "zone", id)
    if body is None:
        row = db.execute("UPDATE zones SET is_active = false WHERE id = %s RETURNING id, name, is_active", (id,)).fetchone()
    else:
        row = db.execute(
            "UPDATE zones SET name = %s, description = %s, is_active = %s WHERE id = %s RETURNING " + ZONE_FIELDS,
            (body.name, body.description, body.is_active, id),
        ).fetchone()
    if row is None:
        raise not_found()
    return row


@router.put("/zones/{id}")
def edit_zone(id: PositiveId, body: ZoneUpdate, db: DB, admin: Admin):
    return update_zone(db, id, body)


@router.delete("/zones/{id}")
def deactivate_zone(id: PositiveId, db: DB, admin: Admin):
    return update_zone(db, id, None)


@router.get("/tables")
def list_tables(db: DB, user: OptionalUser, zone_id: PositiveId | None = None,
                min_seats: Annotated[int, Query(ge=1)] | None = None, include_inactive: bool = False):
    admin_flag(include_inactive, user)
    permissions = """
        , (NOT t.is_active AND NOT EXISTS (
            SELECT 1 FROM bookings b WHERE b.table_id = t.id
        )) AS can_delete
    """ if include_inactive else ""
    return db.execute(TABLE_SQL + permissions + TABLE_FROM + """
        WHERE (%(all)s OR (z.is_active AND t.is_active))
          AND (%(zone)s::int IS NULL OR t.zone_id = %(zone)s)
          AND (%(seats)s::int IS NULL OR t.seats >= %(seats)s)
        ORDER BY t.number
    """, {"all": include_inactive, "zone": zone_id, "seats": min_seats}).fetchall()


@router.get("/tables/{id}")
def table_details(id: PositiveId, db: DB, user: OptionalUser):
    row = one_table(db, id, only_active=not user or user["role"] != "admin")
    if row is None:
        raise not_found()
    return row


@router.get("/hall/scheme")
def scheme(db: DB, start_time: Annotated[Time | None, Query()] = None,
           end_time: Annotated[Time | None, Query()] = None,
           guests_count: Annotated[int, Query(ge=1, le=2147483647)] | None = None,
           zone_id: PositiveId | None = None):
    if start_time and end_time is None:
        try:
            end_time = start_time + timedelta(hours=2)
        except OverflowError:
            raise invalid(start_time="Дата вне допустимого диапазона") from None
    if end_time and (start_time is None or end_time <= start_time):
        raise invalid(end_time="Окончание должно быть позже начала интервала")
    # Оба набора возвращаются из одного снимка данных.
    with db.cursor() as cur:
        layout = cur.execute("""
            WITH selected_zones AS (
                SELECT id, name FROM zones WHERE is_active AND (%(zone)s::int IS NULL OR id = %(zone)s)
            ), selected_tables AS (
                SELECT t.id, t.number, t.zone_id, t.seats, t.pos_x, t.pos_y, t.width, t.height, t.shape,
                    CASE WHEN %(start)s::timestamptz IS NULL THEN NULL ELSE NOT EXISTS (
                        SELECT 1 FROM bookings b WHERE b.table_id = t.id
                        AND (b.status_id = 2 OR (b.status_id = 1 AND b.start_time > statement_timestamp()))
                        AND b.start_time < %(end)s AND b.end_time > %(start)s
                    ) END AS is_available,
                    t.seats >= COALESCE(%(guests)s::int, 1) AS fits
                FROM restaurant_tables t JOIN selected_zones z ON t.zone_id = z.id WHERE t.is_active
            )
            SELECT COALESCE((SELECT json_agg(z ORDER BY z.id) FROM selected_zones z), '[]'::json) AS zones,
                   COALESCE((SELECT json_agg(t ORDER BY t.number) FROM selected_tables t), '[]'::json) AS tables
        """, {"start": start_time, "end": end_time, "guests": guests_count, "zone": zone_id}).fetchone()
    from .db import MOSCOW
    return {"start_time": start_time.astimezone(MOSCOW) if start_time else None,
            "end_time": end_time.astimezone(MOSCOW) if end_time else None,
            "hall": {"width": 1000, "height": 600}, **layout}


def check_zone(db, zone_id, require_active):
    zone = db.execute("SELECT is_active FROM zones WHERE id = %s", (zone_id,)).fetchone()
    if zone is None or (require_active and not zone["is_active"]):
        raise invalid(zone_id="Выберите существующую активную зону" if require_active else "Зона не найдена")


@router.post("/tables", status_code=201)
def add_table(body: TableInput, db: DB, admin: Admin):
    lock_schedule(db)
    check_zone(db, body.zone_id, require_active=True)
    if db.execute("SELECT count(*) FROM restaurant_tables").fetchone()["count"] >= 100:
        raise invalid(number="Достигнут предел: 100 столиков")
    row = db.execute("""
        INSERT INTO restaurant_tables (number, zone_id, seats, pos_x, pos_y, width, height, shape)
        VALUES (%(number)s, %(zone_id)s, %(seats)s, %(pos_x)s, %(pos_y)s, %(width)s, %(height)s, %(shape)s)
        RETURNING id
    """, body.model_dump()).fetchone()
    return one_table(db, row["id"])


@router.put("/tables/{id}")
def edit_table(id: PositiveId, body: TableUpdate, db: DB, admin: Admin):
    lock_schedule(db)
    previous = one_table(db, id)
    if previous is None:
        raise not_found()
    check_zone(db, body.zone_id, require_active=body.is_active and (
        not previous["is_active"] or body.zone_id != previous["zone_id"]))
    reducing_seats = body.seats < previous["seats"]
    if not body.is_active or body.zone_id != previous["zone_id"] or reducing_seats:
        expire_bookings(db)
    if not body.is_active:
        check_deactivation(db, "table", id)
    elif reducing_seats:
        minimum = db.execute("""
            SELECT COALESCE(MAX(guests_count), 0) AS required_seats
            FROM bookings WHERE table_id = %s AND status_id IN (1, 2)
        """, (id,)).fetchone()["required_seats"]
        if body.seats < minimum:
            raise ApiError(409, "TABLE_CAPACITY_CONFLICT",
                           "Для действующей брони не хватит мест",
                           {"seats": f"Укажите не менее {minimum} мест"})
    db.execute("""
        UPDATE restaurant_tables SET number = %(number)s, zone_id = %(zone_id)s, seats = %(seats)s,
            pos_x = %(pos_x)s, pos_y = %(pos_y)s, width = %(width)s, height = %(height)s,
            shape = %(shape)s, is_active = %(is_active)s WHERE id = %(id)s
    """, {"id": id, **body.model_dump()})
    return one_table(db, id)


@router.patch("/tables/{id}/position")
def move_table(id: PositiveId, body: Position, db: DB, admin: Admin):
    lock_schedule(db)
    row = db.execute("""
        UPDATE restaurant_tables SET pos_x = %s, pos_y = %s WHERE id = %s RETURNING id, pos_x, pos_y
    """, (body.pos_x, body.pos_y, id)).fetchone()
    if row is None:
        raise not_found()
    return row


@router.delete("/tables/{id}")
def deactivate_table(id: PositiveId, db: DB, admin: Admin):
    lock_schedule(db)
    expire_bookings(db)
    check_deactivation(db, "table", id)
    row = db.execute("""
        UPDATE restaurant_tables SET is_active = false WHERE id = %s RETURNING id, number, is_active
    """, (id,)).fetchone()
    if row is None:
        raise not_found()
    return row


@router.delete("/tables/{id}/permanent")
def delete_table(id: PositiveId, db: DB, admin: Admin):
    lock_schedule(db)
    table = one_table(db, id)
    if table is None:
        raise not_found()
    if table["is_active"]:
        raise ApiError(409, "TABLE_ACTIVE", "Сначала деактивируйте столик")
    if db.execute("SELECT 1 FROM bookings WHERE table_id = %s LIMIT 1", (id,)).fetchone():
        raise ApiError(409, "TABLE_HAS_BOOKINGS", "У столика есть история бронирований. Удаление невозможно.")
    db.execute("DELETE FROM restaurant_tables WHERE id = %s", (id,))
    return {"id": id}
