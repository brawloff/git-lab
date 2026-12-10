from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, field_validator

Email = Annotated[str, StringConstraints(strip_whitespace=True, max_length=320, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
Role = Literal["USER", "OPERATOR", "ADMIN"]
Status = Literal["DRAFT", "PUBLISHED", "HIDDEN"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmailInput(Input):
    email: Email

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        return value.lower()


class Login(EmailInput):
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class Registration(Login):
    password: Password
    fullName: Name

    @field_validator("password")
    @classmethod
    def strength(cls, value):
        if not any(char.isalpha() for char in value) or not any(char.isdigit() for char in value):
            raise ValueError("Пароль должен содержать букву и цифру")
        return value


class Code(EmailInput):
    code: Annotated[str, StringConstraints(min_length=10, max_length=128)]


class Reset(Code):
    newPassword: Password

    @field_validator("newPassword")
    @classmethod
    def strength(cls, value):
        return Registration.strength(value)


class ProfileUpdate(Input):
    fullName: Name


class OperatorUpdate(ProfileUpdate):
    isBlocked: bool = Field(strict=True)


class GenreInput(Input):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    description: str = Field(default="", max_length=500)


class Genre(GenreInput):
    id: UUID


class MovieInput(Input):
    title: Name
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    releaseYear: int = Field(strict=True, ge=1888, le=2100)
    durationMinutes: int = Field(strict=True, ge=1, le=720)
    genreId: UUID
    ageRating: Literal[0, 6, 12, 16, 18]
    mediaUrl: HttpUrl
    status: Status = "DRAFT"
    paid: bool = Field(default=False, strict=True)


class MovieCard(BaseModel):
    id: UUID
    title: str
    description: str
    releaseYear: int
    durationMinutes: int
    genreId: UUID
    ageRating: int
    status: Status
    paid: bool


class ManagedMovie(MovieCard):
    mediaUrl: HttpUrl


class Account(BaseModel):
    id: UUID
    email: Email
    fullName: str
    role: Role
    emailConfirmed: bool
    isBlocked: bool
    subscriptionActive: bool


class SignedIn(Account):
    token: str


class CreatedAccount(BaseModel):
    accountId: UUID
    email: Email


class Confirmation(BaseModel):
    emailConfirmed: bool


class Acknowledgment(BaseModel):
    ok: bool


class PasswordChanged(BaseModel):
    passwordChanged: bool


class LoggedOut(BaseModel):
    loggedOut: bool


class Playback(BaseModel):
    mediaUrl: HttpUrl


class ErrorDetail(BaseModel):
    field: str
    message: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail]


class ErrorResponse(BaseModel):
    error: ErrorBody
