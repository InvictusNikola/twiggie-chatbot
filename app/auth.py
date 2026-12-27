import hashlib
import hmac
import secrets
import time

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import TOKEN_DAYS
from app.db import get_session
from app.models import Token, User
from app.rules import CITY_CENTRES
from app.schemas import Profile


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return f"{salt}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt = stored.split("$")[0]
    return hmac.compare_digest(hash_password(password, salt), stored)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_user(session: Session, email: str, password: str, profile: Profile) -> User:
    lat, lng = CITY_CENTRES[profile.city]
    user = User(
        email=email.lower(),
        password_hash=hash_password(password),
        address=profile.address or f"City centre, {profile.city}",
        city=profile.city,
        lat=lat,
        lng=lng,
        diet=profile.diet,
        allergens=profile.allergens,
        budget=profile.budget,
    )
    session.add(user)
    session.commit()
    return user


def create_token(session: Session, user: User) -> str:
    token = "twg_" + secrets.token_urlsafe(32)
    expires_at = time.time() + TOKEN_DAYS * 24 * 3600
    session.add(Token(token_hash=hash_token(token), user_id=user.id, expires_at=expires_at))
    session.commit()
    return token


def find_token(session: Session, token: str) -> Token | None:
    row = session.get(Token, hash_token(token))
    return row if row and row.expires_at > time.time() else None


def bearer_token(authorization: str = Header("")) -> str:
    return authorization.removeprefix("Bearer ").strip()


def current_user(token: str = Depends(bearer_token), session: Session = Depends(get_session)) -> User:
    row = find_token(session, token)
    if not row:
        raise HTTPException(401, "Please log in")
    return session.get(User, row.user_id)
