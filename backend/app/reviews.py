from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Query

from .auth import Admin, Guest, OptionalUser, Page, PerPage, admin_flag, page_result
from .bookings import now, owned_booking
from .db import DB, lock_schedule
from .errors import ApiError, not_found
from .schemas import Moderation, PositiveId, ReviewInput

router = APIRouter(tags=["Отзывы"])
REVIEW_SQL = """
    SELECT r.id, r.booking_id, r.rating, r.text, r.is_hidden, r.created_at, u.full_name
    FROM reviews r JOIN bookings b ON b.id = r.booking_id JOIN users u ON u.id = b.user_id
"""


def review_view(row):
    last, *names = row["full_name"].split()
    output = {key: value for key, value in row.items() if key != "full_name"}
    output["author"] = f"{last} {names[0][0]}." if names else last
    return output


@router.post("/bookings/{id}/review", status_code=201)
def create_review(id: PositiveId, body: ReviewInput, user: Guest, db: DB):
    lock_schedule(db)
    booking = owned_booking(db, id, user)
    if booking["status_id"] != 4 or now() > booking["end_time"] + timedelta(days=14):
        raise ApiError(409, "REVIEW_NOT_ALLOWED", "Отзыв доступен после завершения брони в течение 14 дней после её окончания")
    row = db.execute("INSERT INTO reviews (booking_id, rating, text) VALUES (%s, %s, %s) RETURNING id",
                     (id, body.rating, body.text)).fetchone()
    return review_view(db.execute(REVIEW_SQL + " WHERE r.id = %s", (row["id"],)).fetchone())


@router.get("/reviews")
def reviews(db: DB, user: OptionalUser, rating: Annotated[int, Query(ge=1, le=5)] | None = None,
            include_hidden: bool = False, page: Page = 1, per_page: PerPage = 20):
    admin_flag(include_hidden, user)
    condition = " WHERE (%(hidden)s OR NOT r.is_hidden) AND (%(rating)s::int IS NULL OR r.rating = %(rating)s)"
    args = {"hidden": include_hidden, "rating": rating, "limit": per_page, "offset": (page - 1) * per_page}
    total = db.execute("SELECT count(*) FROM reviews r" + condition, args).fetchone()["count"]
    average = db.execute("SELECT round(avg(rating), 1) AS score FROM reviews WHERE NOT is_hidden").fetchone()["score"]
    rows = db.execute(REVIEW_SQL + condition + " ORDER BY r.created_at DESC, r.id DESC LIMIT %(limit)s OFFSET %(offset)s",
                      args).fetchall()
    return {**page_result([review_view(row) for row in rows], total, page, per_page),
            "average_rating": float(average) if average is not None else None}


@router.patch("/reviews/{id}/hide")
def moderate(id: PositiveId, body: Moderation, db: DB, admin: Admin):
    if not db.execute("UPDATE reviews SET is_hidden = %s WHERE id = %s", (body.is_hidden, id)).rowcount:
        raise not_found()
    return review_view(db.execute(REVIEW_SQL + " WHERE r.id = %s", (id,)).fetchone())
