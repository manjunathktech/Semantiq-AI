import re, bcrypt, jwt
from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from .config import settings
from .database import get_db
from .models import User

def validate_password(p: str):
    rules = [(len(p) >= 8, "at least 8 characters"), (re.search(r"[A-Z]", p), "an uppercase letter"),
             (re.search(r"[a-z]", p), "a lowercase letter"), (re.search(r"\d", p), "a number"),
             (re.search(r"[^A-Za-z0-9]", p), "a special character")]
    missing = [m for ok, m in rules if not ok]
    if missing:
        raise HTTPException(422, "Password needs " + ", ".join(missing))

def hash_password(p: str) -> str:
    return bcrypt.hashpw(p.encode()[:72], bcrypt.gensalt()).decode()

def check_password(p: str, h: str) -> bool:
    return bcrypt.checkpw(p.encode()[:72], h.encode())

def make_token(user_id: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(days=7)
    return jwt.encode({"sub": user_id, "exp": exp}, settings.JWT_SECRET, algorithm="HS256")

def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get("access_token")
    try:
        uid = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])["sub"]
    except Exception:
        raise HTTPException(401, "Not authenticated")
    user = db.get(User, uid)
    if not user:
        raise HTTPException(401, "Not authenticated")
    return user
