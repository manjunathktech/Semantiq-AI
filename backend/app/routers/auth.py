import logging
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session
from sqlalchemy import select
from authlib.integrations.starlette_client import OAuth
from ..config import settings
from ..database import get_db
from ..models import User, OAuthAccount
from ..security import validate_password, hash_password, check_password, make_token, current_user
from ..services import rag
from ..services.email_service import (
    METHOD_GOOGLE,
    METHOD_PASSWORD,
    queue_login_notification,
)

log = logging.getLogger("SEMANTIQ AI")
router = APIRouter(prefix="/api/auth", tags=["auth"])
oauth = OAuth()
oauth.register(name="google", client_id=settings.GOOGLE_CLIENT_ID, client_secret=settings.GOOGLE_CLIENT_SECRET,
               server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
               client_kwargs={"scope": "openid email profile"})

def set_cookie(resp, user_id):
    resp.set_cookie("access_token", make_token(user_id), httponly=True, samesite="lax",
                    secure=settings.COOKIE_SECURE, max_age=7 * 86400, path="/")

def public(u: User):
    return {"id": u.id, "email": u.email, "name": u.name, "picture": u.picture, "has_password": bool(u.password_hash)}

class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=100)
    password: str
    confirm_password: str

class LoginIn(BaseModel):
    email: EmailStr
    password: str

class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str

@router.post("/register")
def register(data: RegisterIn, response: Response, db: Session = Depends(get_db)):
    if data.password != data.confirm_password:
        raise HTTPException(422, "Passwords do not match")
    validate_password(data.password)
    email = data.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    u = User(email=email, name=data.name.strip(), password_hash=hash_password(data.password))
    db.add(u); db.commit()
    set_cookie(response, u.id)
    return public(u)

@router.post("/login")
def login(
    data: LoginIn,
    response: Response,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
):
    u = db.scalar(select(User).where(User.email == data.email.lower()))

    if not u or not u.password_hash or not check_password(
        data.password,
        u.password_hash
    ):
        raise HTTPException(401, "Invalid email or password")

    set_cookie(response, u.id)

    queue_login_notification(
        background_tasks,
        u,
        METHOD_PASSWORD,
        request,
    )

    return public(u)

@router.post("/logout")
def logout(response: Response):
    response.delete_cookie("access_token", path="/")
    return {"ok": True}

@router.get("/me")
def me(user: User = Depends(current_user)):
    return public(user)

@router.post("/change-password")
def change_password(data: PasswordChangeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.password_hash or not check_password(data.current_password, user.password_hash):
        raise HTTPException(401, "Current password is incorrect")
    validate_password(data.new_password)
    user.password_hash = hash_password(data.new_password); db.commit()
    return {"ok": True}

@router.delete("/account")
def delete_account(response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rag.delete_user_vectors(user.id)
    db.delete(user); db.commit()
    response.delete_cookie("access_token", path="/")
    return {"ok": True}

@router.get("/google/login")
async def google_login(request: Request):
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(503, "Google login is not configured")
    return await oauth.google.authorize_redirect(request, settings.GOOGLE_REDIRECT_URI)

@router.get("/google/callback")
async def google_callback(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    try:
        token = await oauth.google.authorize_access_token(request)
        info = token["userinfo"]
    except Exception:
        log.exception("Google OAuth failed")
        return RedirectResponse(f"{settings.FRONTEND_URL}/login?error=google")

    if not info.get("email_verified"):
        return RedirectResponse(f"{settings.FRONTEND_URL}/login?error=unverified")

    acct = db.scalar(
        select(OAuthAccount).where(
            OAuthAccount.provider == "google",
            OAuthAccount.provider_user_id == info["sub"]
        )
    )

    if acct:
        user = db.get(User, acct.user_id)
    else:
        user = db.scalar(
            select(User).where(
                User.email == info["email"].lower()
            )
        )

        if not user:
            user = User(
                email=info["email"].lower(),
                name=info.get("name", ""),
                picture=info.get("picture")
            )
            db.add(user)
            db.flush()

        db.add(
            OAuthAccount(
                user_id=user.id,
                provider="google",
                provider_user_id=info["sub"]
            )
        )

    if info.get("picture"):
        user.picture = info["picture"]

    db.commit()

    queue_login_notification(
        background_tasks,
        user,
        METHOD_GOOGLE,
        request,
    )

    resp = RedirectResponse(f"{settings.FRONTEND_URL}/")
    set_cookie(resp, user.id)

    return resp