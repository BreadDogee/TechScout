from datetime import datetime, timedelta, timezone
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from fastapi import HTTPException


def password_matches(hashed: str, value: str) -> bool:
    if not hashed:
        return False
    try:
        return PasswordHasher().verify(hashed, value)
    except (VerifyMismatchError, InvalidHashError):
        return False


def token(secret: str, email: str) -> str:
    if len(secret) < 32:
        raise HTTPException(503, "Доступ администратора не настроен")
    return jwt.encode({"sub": email, "role": "admin", "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
                       "iss": "techscout", "aud": "techscout-admin"}, secret, algorithm="HS256")


def admin_from_header(secret: str, authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer ") or len(secret) < 32:
        raise HTTPException(401, "Требуется вход администратора")
    try:
        verified = jwt.PyJWT().decode_complete(
            authorization[7:], secret, algorithms=["HS256"], audience="techscout-admin",
            issuer="techscout", options={"require": ["exp", "sub", "role"]},
        )
    except jwt.InvalidTokenError as e:
        raise HTTPException(401, "Маркер недействителен") from e
    body = verified["payload"]
    if not body["sub"] or verified["header"].get("typ") != "JWT":
        raise HTTPException(401, "Маркер недействителен")
    if body["role"] != "admin":
        raise HTTPException(403, "Недостаточно прав")
    return body["sub"]
