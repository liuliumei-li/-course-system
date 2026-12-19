"""认证接口：注册、登录、当前用户。"""

from secrets import compare_digest

from app.core.config import get_settings
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserOut

router = APIRouter()


def _token_response(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user.id, user.role),
        user=UserOut.model_validate(user),
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="注册（可选择学生或教师）",
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """注册并直接返回 token，省掉"注册完再登录"的一次往返。

    注册即登录：用户体验上少一步，实现上也少一个失败点。
    """
    if payload.role == "teacher":
        code = get_settings().teacher_invite_code.strip()
        if not code:
            raise HTTPException(403, "暂未开放教师注册，请联系管理员。")
        if not compare_digest(payload.invite_code.strip().encode(), code.encode()):
            raise HTTPException(403, "教师邀请码无效。")
    exists = db.scalar(select(User).where(User.username == payload.username))
    if exists is not None:
        raise HTTPException(status_code=409, detail=f"用户名 {payload.username} 已被占用")

    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name or payload.username,
        role=payload.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _token_response(user)


@router.post("/login", response_model=TokenResponse, summary="登录")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """登录失败统一返回 401 + 同一句提示。

    不能区分"用户不存在"和"密码错误"——那等于给暴力破解提供用户名枚举。
    """
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return _token_response(user)


@router.get("/me", response_model=UserOut, summary="当前登录用户")
def me(user: User = Depends(get_current_user)) -> User:
    """前端刷新页面后用它恢复登录态（token 在 localStorage，用户信息不存）。"""
    return user
