import os
from fastapi import Request, Depends
from fastapi.responses import RedirectResponse
from itsdangerous import URLSafeSerializer, BadSignature
from passlib.context import CryptContext
from sqlalchemy.orm import Session
from database import get_db
import models

SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production-history-quest")
COOKIE_NAME = "hq_session"

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
signer = URLSafeSerializer(SECRET_KEY, salt="hq-auth")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str | None) -> bool:
    if not hashed_password:
        return False
    return pwd_context.verify(plain_password, hashed_password)


def create_session_token(user_id: int, role: str) -> str:
    return signer.dumps({"user_id": user_id, "role": role})


def read_session_token(token: str | None) -> dict | None:
    if not token:
        return None
    try:
        data = signer.loads(token)
        if isinstance(data, dict) and "user_id" in data:
            return data
    except BadSignature:
        return None
    return None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> models.User | None:
    token = request.cookies.get(COOKIE_NAME)
    payload = read_session_token(token)
    if not payload:
        return None
    return db.query(models.User).filter(models.User.id == payload["user_id"]).first()


def require_login(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if not user:
        return None, RedirectResponse(url="/?error=Войдите в систему", status_code=303)
    return user, None


def require_teacher_or_admin(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if not user:
        return None, RedirectResponse(url="/?error=Требуется вход в аккаунт", status_code=303)
    if user.role not in ("teacher", "admin"):
        return None, RedirectResponse(url="/?error=Недостаточно прав доступа", status_code=303)
    return user, None