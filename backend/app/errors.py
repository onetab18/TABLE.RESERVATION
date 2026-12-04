from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import errors
from starlette.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status, code, message, details=None):
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def invalid(**details):
    return ApiError(422, "VALIDATION_ERROR", "Ошибка проверки данных", details)


def not_found():
    return ApiError(404, "NOT_FOUND", "Объект не найден")


def forbidden():
    return ApiError(403, "FORBIDDEN", "Недостаточно прав для действия")


def response(status, code, message, details=None):
    error = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse({"error": error}, status_code=status)


async def api_error(request: Request, exc: ApiError):
    return response(exc.status, exc.code, exc.message, exc.details)


VALIDATION_MESSAGES = {
    "missing": "Обязательное поле",
    "int_type": "Введите целое число",
    "int_parsing": "Введите целое число",
    "bool_type": "Укажите логическое значение",
    "bool_parsing": "Укажите логическое значение",
    "string_type": "Введите текст",
    "string_too_short": "Не менее {min_length} символов",
    "string_too_long": "Не более {max_length} символов",
    "string_pattern_mismatch": "Формат телефона: +7XXXXXXXXXX",
    "greater_than_equal": "Значение должно быть не меньше {ge}",
    "less_than_equal": "Значение должно быть не больше {le}",
    "literal_error": "Допустимые значения: {expected}",
    "timezone_aware": "Укажите время с часовым поясом",
    "datetime_type": "Укажите время в формате ISO 8601 с часовым поясом",
    "value_error": "Некорректное значение",
}
FIELD_MESSAGES = {
    "consent": "Подтвердите согласие на обработку персональных данных",
    "password_format": "Не менее 8 символов, обязательно используйте буквы и цифры",
    "email_format": "Введите корректный e-mail длиной до 100 символов",
    "iso_time": "Укажите дату и время по ISO 8601 с часовым поясом",
    "must_not_be_null": "Укажите значение",
}


async def validation_error(request: Request, exc: RequestValidationError):
    details = {}
    bad_format = False
    for error in exc.errors():
        source, *field = error["loc"]
        kind = error["type"]
        bad_format |= kind == "json_invalid" or source == "path" or (
            source == "query" and kind in {
                "int_parsing", "bool_parsing", "date_from_datetime_parsing",
                "date_from_datetime_inexact", "date_parsing", "datetime_from_date_parsing", "iso_time",
            }
        )
        message = FIELD_MESSAGES.get(kind)
        if not message:
            message = VALIDATION_MESSAGES.get(kind, "Проверьте значение поля").format(**error.get("ctx", {}))
        details[".".join(map(str, field)) or source] = message
    if bad_format:
        return response(400, "BAD_REQUEST", "Некорректный JSON или формат параметра", details)
    return response(422, "VALIDATION_ERROR", "Ошибка проверки данных", details)


async def http_error(request: Request, exc: HTTPException):
    codes = {404: ("NOT_FOUND", "Объект не найден"), 405: ("METHOD_NOT_ALLOWED", "Метод не поддерживается")}
    code, message = codes.get(exc.status_code, ("BAD_REQUEST", "Некорректный запрос"))
    return response(exc.status_code, code, message)


async def constraint_error(request: Request, exc: errors.IntegrityError):
    conflicts = {
        "users_email_key": ("EMAIL_TAKEN", "E-mail уже зарегистрирован", "email"),
        "users_phone_key": ("PHONE_TAKEN", "Телефон уже зарегистрирован", "phone"),
        "zones_name_key": ("ZONE_NAME_TAKEN", "Зона с таким названием уже существует", "name"),
        "restaurant_tables_number_key": ("TABLE_NUMBER_TAKEN", "Столик с таким номером уже существует", "number"),
        "reviews_booking_id_key": ("REVIEW_ALREADY_EXISTS", "По брони уже есть отзыв", None),
    }
    if isinstance(exc, errors.ExclusionViolation):
        return response(409, "TABLE_NOT_AVAILABLE", "Столик занят на выбранное время")
    conflict = conflicts.get(exc.diag.constraint_name)
    if conflict:
        code, message, field = conflict
        return response(409, code, message, {field: message} if field else None)
    return await server_error(request, exc)


async def server_error(request: Request, exc: Exception):
    import logging

    logging.getLogger("uvicorn.error").error("Ошибка обработки запроса", exc_info=exc)
    return response(500, "INTERNAL_SERVER_ERROR", "Внутренняя ошибка сервера")
