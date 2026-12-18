"""Приёмочные испытания работающего API. Запускать только на тестовой базе."""
import concurrent.futures
import json
import os
import secrets
import time as timer
import unittest
from datetime import datetime, time, timedelta
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import psycopg

BASE = os.getenv("TEST_API", "http://127.0.0.1:8000/api/v1")
MOSCOW = ZoneInfo("Europe/Moscow")
PASSWORD = "ТестовыйПароль123"


def request(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(BASE + path, headers=headers, method=method,
                  data=json.dumps(body).encode() if body is not None else None)
    try:
        stream = urlopen(req, timeout=15)
    except HTTPError as error:
        stream = error
    with stream:
        return stream.status, json.load(stream)


def slot(day=2, hour=17):
    date = datetime.now(MOSCOW).date() + timedelta(days=day)
    start = datetime.combine(date, time(hour), MOSCOW)
    return start.isoformat(), (start + timedelta(hours=2)).isoformat()


class Acceptance(unittest.TestCase):
    def ok(self, method, path, body=None, token=None, status=200):
        actual, result = request(method, path, body, token)
        self.assertEqual(actual, status, result)
        return result

    def failure(self, method, path, status, code, body=None, token=None):
        data = self.ok(method, path, body, token, status)
        self.assertEqual(data["error"]["code"], code, data)
        return data["error"]

    def register(self):
        stamp = str(secrets.randbelow(10**9)).zfill(9)
        body = {"full_name": "Иванов Иван", "email": f"test{stamp}@restaurant.test",
                "phone": "+78" + stamp, "password": PASSWORD, "personal_data_consent": True}
        result = self.ok("POST", "/auth/register", body, status=201)
        return body, result["user"]["id"], result["access_token"]

    def login_admin(self):
        return self.ok("POST", "/auth/login", {"email": os.getenv("ADMIN_EMAIL", "admin@restaurant.test"),
                                              "password": os.environ["ADMIN_PASSWORD"]})["access_token"]

    def payload(self, table, day=2, hour=17, guests=2):
        start, end = slot(day, hour)
        return {"table_id": table, "start_time": start, "end_time": end, "guests_count": guests}

    def tables(self):
        return self.ok("GET", "/tables")

    def book(self, table, token, **time_args):
        return self.ok("POST", "/bookings", self.payload(table, **time_args), token, 201)

    def test_auth_and_permissions(self):
        data, uid, guest = self.register()
        admin = self.login_admin()
        user = self.ok("GET", "/auth/me", token=guest)
        self.assertEqual(user["role"], "guest")
        self.assertNotIn("password_hash", user)
        self.failure("POST", "/auth/register", 409, "EMAIL_TAKEN",
                     {**data, "phone": "+76" + data["phone"][3:]})
        self.assertEqual(self.ok("PATCH", "/auth/me", {"full_name": "Иванов Иван Иванович"}, guest)["id"], uid)
        matches = self.ok("GET", "/users?search=" + quote("иВАНОВ"), token=admin)["items"]
        self.assertIn(uid, {item["id"] for item in matches})
        self.failure("GET", "/roles", 403, "FORBIDDEN", token=guest)
        self.failure("GET", "/bookings", 401, "UNAUTHORIZED")
        self.failure("POST", "/zones", 403, "FORBIDDEN", {"name": "Проверка"}, guest)
        self.failure("POST", "/auth/login", 403, "FORBIDDEN", data, guest)
        self.failure("GET", "/bookings?user_id=1", 403, "FORBIDDEN", token=guest)
        admin_id = self.ok("GET", "/auth/me", token=admin)["id"]
        self.failure("PATCH", f"/users/{admin_id}/role", 409, "CANNOT_CHANGE_SELF", {"role": "guest"}, admin)
        self.ok("PATCH", f"/users/{uid}/role", {"role": "manager"}, admin)
        self.assertEqual(self.ok("GET", "/auth/me", token=guest)["role"], "manager")
        self.failure("POST", "/bookings", 403, "FORBIDDEN", self.payload(1), guest)
        self.ok("PATCH", f"/users/{uid}/block", {"is_blocked": True}, admin)
        self.failure("GET", "/auth/me", 403, "USER_BLOCKED", token=guest)
        self.failure("POST", "/auth/login", 403, "USER_BLOCKED",
                     {"email": data["email"], "password": PASSWORD})
        self.ok("PATCH", f"/users/{uid}/block", {"is_blocked": False}, admin)
        self.ok("GET", "/auth/me", token=guest)

    def test_hall_and_validation(self):
        a = self.login_admin()
        _, _, guest = self.register()
        hall = self.ok("GET", "/hall/scheme")
        self.assertEqual(hall["hall"], {"width": 1000, "height": 600})
        self.assertTrue(all(row["is_available"] is None for row in hall["tables"]))
        self.assertGreaterEqual(len(hall["tables"]), 20)
        table = self.tables()[0]
        self.failure("POST", "/bookings", 422, "TOO_MANY_GUESTS",
                     self.payload(table["id"], guests=table["seats"] + 1), guest)
        self.failure("POST", "/bookings", 422, "BOOKING_TIME_INVALID", self.payload(table["id"], hour=9), guest)
        self.failure("POST", "/bookings", 422, "BOOKING_TIME_INVALID", self.payload(table["id"], day=31), guest)
        self.failure("POST", "/bookings", 422, "BOOKING_TIME_INVALID",
                     {**self.payload(table["id"]), "end_time": slot(hour=16)[0]}, guest)
        result = self.book(table["id"], guest, day=4)
        scheme = self.ok("GET", "/hall/scheme?start_time=" + slot(day=4)[0].replace("+", "%2B"))
        self.assertFalse(next(t for t in scheme["tables"] if t["id"] == table["id"])["is_available"])
        self.failure("DELETE", f"/tables/{table['id']}", 409, "ACTIVE_BOOKINGS_EXIST", token=a)
        self.failure("DELETE", f"/zones/{table['zone_id']}", 409, "ACTIVE_BOOKINGS_EXIST", token=a)
        self.ok("PATCH", f"/bookings/{result['id']}/cancel", {"reason": "Проверка"}, guest)

    def test_booking_race_and_limit(self):
        _, _, first = self.register()
        _, _, second = self.register()
        ids = [row["id"] for row in self.tables()[:5]]
        payload = self.payload(ids[0], day=5)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(lambda token: request("POST", "/bookings", payload, token), (first, second)))
        self.assertEqual(sorted(status for status, _ in result), [201, 409], result)
        self.assertEqual(next(data for status, data in result if status == 409)["error"]["code"], "TABLE_NOT_AVAILABLE")
        winner = (first, second)[next(index for index, (status, _) in enumerate(result) if status == 201)]
        loser = second if winner == first else first
        own = next(data for status, data in result if status == 201)
        self.failure("GET", f"/bookings/{own['id']}/history", 403, "FORBIDDEN", token=loser)
        self.assertFalse(self.ok("GET", "/bookings", token=loser)["items"])
        active = [own]
        active.extend(self.book(table, winner, day=5) for table in ids[1:3])
        self.failure("POST", "/bookings", 409, "ACTIVE_BOOKINGS_LIMIT", self.payload(ids[3], day=5), winner)
        # Соседние интервалы разрешены даже у одного столика.
        adjacent = self.book(ids[0], loser, day=5, hour=19)
        self.ok("PATCH", f"/bookings/{adjacent['id']}/cancel", token=loser)
        for booking in active:
            self.ok("PATCH", f"/bookings/{booking['id']}/cancel", token=winner)

    def test_table_capacity_with_bookings(self):
        admin = self.login_admin()
        _, _, guest = self.register()
        data = {"zone_id": self.tables()[0]["zone_id"], "number": secrets.randbelow(10**8) + 1000,
                "seats": 8, "pos_x": 80, "pos_y": 80, "width": 60, "height": 60, "shape": "round"}
        table = self.ok("POST", "/tables", data, admin, 201)
        path = f"/tables/{table['id']}"
        large = self.book(table["id"], guest, day=8, guests=6)
        small = self.book(table["id"], guest, day=9, guests=3)
        update = {**data, "is_active": True, "seats": 2}
        self.failure("PUT", path, 409, "TABLE_CAPACITY_CONFLICT", update, admin)
        self.assertEqual(self.ok("GET", path)["seats"], 8)
        self.ok("PATCH", f"/bookings/{large['id']}/confirm", {}, admin)
        self.failure("PUT", path, 409, "TABLE_CAPACITY_CONFLICT", {**update, "seats": 5}, admin)
        self.ok("PUT", path, {**update, "seats": 6}, admin)
        self.ok("PATCH", f"/bookings/{large['id']}/cancel", {"reason": "Проверка"}, guest)
        self.ok("PUT", path, {**update, "seats": 3}, admin)
        self.ok("PATCH", f"/bookings/{small['id']}/cancel", {"reason": "Проверка"}, guest)
        self.assertEqual(self.ok("PUT", path, update, admin)["seats"], 2)
        self.ok("DELETE", path, token=admin)

    def test_editor_crud(self):
        admin = self.login_admin()
        suffix = secrets.token_hex(4)
        zone = self.ok("POST", "/zones", {"name": "Проверка " + suffix}, admin, 201)
        table_data = {"zone_id": zone["id"], "number": secrets.randbelow(10**8) + 1000, "seats": 4,
                      "pos_x": 80, "pos_y": 80, "width": 60, "height": 60, "shape": "round"}
        t = self.ok("POST", "/tables", table_data, admin, 201)
        path = f"/tables/{t['id']}"
        self.failure("POST", "/tables", 409, "TABLE_NUMBER_TAKEN", table_data, admin)
        moved = self.ok("PATCH", path + "/position", {"pos_x": 82, "pos_y": 99}, admin)
        self.assertEqual(moved["pos_y"], 99)
        self.assertEqual(self.ok("PUT", path, {**table_data, "seats": 3, "is_active": True}, admin)["seats"], 3)
        self.ok("DELETE", path, token=admin)
        self.failure("GET", path, 404, "NOT_FOUND")
        self.assertFalse(self.ok("GET", path, token=admin)["is_active"])
        def can_delete():
            rows = self.ok("GET", "/tables?include_inactive=true", token=admin)
            return next(row["can_delete"] for row in rows if row["id"] == t["id"])

        permanent = path + "/permanent"
        _, _, guest = self.register()
        self.assertTrue(can_delete())
        self.failure("DELETE", permanent, 403, "FORBIDDEN", token=guest)
        self.ok("PUT", path, {**table_data, "is_active": True}, admin)
        self.failure("DELETE", permanent, 409, "TABLE_ACTIVE", token=admin)
        self.ok("DELETE", path, token=admin)
        self.ok("DELETE", permanent, token=admin)
        self.failure("GET", path, 404, "NOT_FOUND", token=admin)
        self.failure("DELETE", permanent, 404, "NOT_FOUND", token=admin)

        t = self.ok("POST", "/tables", table_data, admin, 201)
        path = f"/tables/{t['id']}"
        booking = self.book(t["id"], guest)
        self.failure("DELETE", path, 409, "ACTIVE_BOOKINGS_EXIST", token=admin)
        self.ok("PATCH", f"/bookings/{booking['id']}/cancel", {"reason": "Проверка"}, guest)
        self.ok("DELETE", path, token=admin)
        self.assertFalse(can_delete())
        self.failure("DELETE", path + "/permanent", 409, "TABLE_HAS_BOOKINGS", token=admin)
        self.assertFalse(self.ok("GET", path, token=admin)["is_active"])
        self.ok("PUT", f"/zones/{zone['id']}", {"name": zone["name"], "description": "Обновлено", "is_active": True}, admin)
        self.ok("DELETE", f"/zones/{zone['id']}", token=admin)

    @unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Нужна отдельная база в TEST_DATABASE_URL")
    def test_transitions_reviews_and_expiry(self):
        admin = self.login_admin()
        _, _, guest = self.register()
        table = self.tables()[0]["id"]
        booking = self.book(table, guest, day=6)
        path = f"/bookings/{booking['id']}"
        self.failure("PATCH", path + "/complete", 409, "INVALID_STATUS_TRANSITION", token=admin)
        self.failure("POST", path + "/review", 409, "REVIEW_NOT_ALLOWED", {"rating": 5}, guest)
        self.ok("PATCH", path + "/confirm", {"comment": "Связались с гостем"}, admin)
        test_dsn = os.environ["TEST_DATABASE_URL"]
        with psycopg.connect(test_dsn) as conn:
            conn.execute("UPDATE bookings SET start_time = clock_timestamp() - interval '90 minutes', "
                         "end_time = clock_timestamp() - interval '30 minutes' WHERE id = %s", (booking["id"],))
        self.failure("PATCH", path + "/cancel", 409, "CANCEL_TOO_LATE", token=guest)
        self.failure("DELETE", f"/tables/{table}", 409, "ACTIVE_BOOKINGS_EXIST", token=admin)
        self.ok("PATCH", path + "/complete", token=admin)
        review = self.ok("POST", path + "/review", {"rating": 5, "text": "<script>проверка текста</script>"}, guest, 201)
        self.assertEqual(review["author"], "Иванов И.")
        self.failure("POST", path + "/review", 409, "REVIEW_ALREADY_EXISTS", {"rating": 5}, guest)
        self.ok("PATCH", f"/reviews/{review['id']}/hide", {"is_hidden": True}, admin)
        self.assertFalse(any(row["id"] == review["id"] for row in self.ok("GET", "/reviews")["items"]))
        self.assertTrue(any(row["id"] == review["id"] for row in self.ok("GET", "/reviews?include_hidden=true", token=admin)["items"]))
        self.assertEqual([row["new_status"]["code"] for row in self.ok("GET", path + "/history", token=guest)],
                         ["pending", "confirmed", "completed"])
        overdue = self.book(table, guest, day=7)
        with psycopg.connect(test_dsn) as conn:
            conn.execute("UPDATE bookings SET start_time = clock_timestamp() - interval '1 minute', "
                         "end_time = clock_timestamp() + interval '1 hour' WHERE id = %s", (overdue["id"],))
        overdue_path = f"/bookings/{overdue['id']}"
        for _ in range(10):
            timer.sleep(1)
            with psycopg.connect(test_dsn) as conn:
                row = conn.execute("SELECT status_id FROM bookings WHERE id = %s", (overdue["id"],)).fetchone()
            if row[0] == 3:
                break
        self.assertEqual(row[0], 3, "Планировщик не отменил просроченную бронь")
        self.assertIsNone(self.ok("GET", overdue_path + "/history", token=guest)[-1]["changed_by"])

    def test_50_parallel_hall_requests(self):
        def visit(_):
            start = timer.perf_counter()
            status, data = request("GET", "/hall/scheme")
            return status, len(data["tables"]), timer.perf_counter() - start
        with concurrent.futures.ThreadPoolExecutor(max_workers=50) as pool:
            results = list(pool.map(visit, range(50)))
        self.assertTrue(all(status == 200 and count >= 20 for status, count, _ in results), results)
        maximum = max(duration for _, _, duration in results)
        print(f"\n50 запросов к залу: максимум {maximum:.3f} с")
        self.assertLessEqual(maximum, 2.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
