from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field
from pydantic_core import PydanticCustomError

from app.core.security import BCRYPT_MAX_BYTES

# Email is matched byte-for-byte against users.email (no COLLATE NOCASE), so a
# single capital from autofill/autocapitalize would miss the row and surface as
# "invalid password". Normalize once, here, for every auth path — login must
# lowercase the same way register does or the two disagree.
NormalizedEmail = Annotated[EmailStr, AfterValidator(str.lower)]

PASSWORD_MIN_LENGTH = 8


# bcrypt limits input to 72 bytes, not characters: bcrypt 5 raises on longer
# input (a 500), older versions truncate silently so two passwords sharing a
# 72-byte prefix verify as equal. A non-ASCII character takes 2-4 bytes.
def _fits_bcrypt(password: str) -> str:
    if len(password.encode()) > BCRYPT_MAX_BYTES:
        raise PydanticCustomError(
            "password_too_long",
            "Password is too long: at most {max_bytes} bytes "
            "(non-Latin characters count as 2 or more)",
            {"max_bytes": BCRYPT_MAX_BYTES},
        )
    return password


BcryptPassword = Annotated[str, AfterValidator(_fits_bcrypt)]


class LoginRequest(BaseModel):
    email: NormalizedEmail
    password: str


class RegisterRequest(BaseModel):
    email: NormalizedEmail
    password: BcryptPassword = Field(min_length=PASSWORD_MIN_LENGTH)
    name: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class UserResponse(BaseModel):
    id: int
    email: str
    name: str
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
