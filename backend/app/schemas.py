import re
from typing import Annotated, Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, StrictBool, StringConstraints
from pydantic_core import PydanticCustomError


def normalize_email(value):
    if isinstance(value, str):
        try:
            value = validate_email(value.strip(), check_deliverability=False, test_environment=True).normalized.lower()
        except EmailNotValidError:
            pass
        else:
            if len(value) <= 100:
                return value
    raise PydanticCustomError("email_format", "Invalid email")


def validate_password(value):
    if not isinstance(value, str) or len(value) < 8 or not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise PydanticCustomError("password_format", "Invalid password")
    return value


def require_consent(value):
    if value is not True:
        raise PydanticCustomError("consent", "Consent required")
    return value


def iso_time(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})", value):
        raise PydanticCustomError("iso_time", "Use ISO 8601")
    return value


Email = Annotated[str, BeforeValidator(normalize_email)]
Password = Annotated[str, BeforeValidator(validate_password)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
Phone = Annotated[str, StringConstraints(pattern=r"^\+7[0-9]{10}$")]
ZoneName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Role = Literal["guest", "manager", "admin"]
PositiveId = Annotated[int, Field(gt=0, le=2147483647)]
Positive = Annotated[int, Field(strict=True, gt=0, le=2147483647)]
Coordinate = Annotated[int, Field(strict=True, ge=0, le=2147483647)]
Time = Annotated[AwareDatetime, BeforeValidator(iso_time)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Registration(Input):
    full_name: FullName
    phone: Phone
    email: Email
    password: Password
    personal_data_consent: Annotated[StrictBool, BeforeValidator(require_consent)]


class Login(Input):
    email: Email
    password: str


class Profile(Input):
    full_name: FullName = Field(default=None)
    phone: Phone = Field(default=None)


class ZoneInput(Input):
    name: ZoneName
    description: str | None = None


class ZoneUpdate(ZoneInput):
    is_active: StrictBool


class Position(Input):
    pos_x: Coordinate
    pos_y: Coordinate


class TableInput(Position):
    number: Positive
    zone_id: Positive
    seats: Annotated[int, Field(strict=True, ge=1, le=20)]
    width: Positive
    height: Positive
    shape: Literal["round", "square", "rect"]


class TableUpdate(TableInput):
    is_active: StrictBool


class BookingInput(Input):
    table_id: Positive
    start_time: Time
    end_time: Time
    guests_count: Positive
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class Confirm(Input):
    comment: ShortText | None = None


class Cancel(Input):
    reason: ShortText | None = None


class ReviewInput(Input):
    rating: Annotated[int, Field(strict=True, ge=1, le=5)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None


class Moderation(Input):
    is_hidden: StrictBool


class RoleInput(Input):
    role: Role


class BlockInput(Input):
    is_blocked: StrictBool
