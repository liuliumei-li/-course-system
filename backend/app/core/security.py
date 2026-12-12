"""密码哈希与 JWT 签发/校验。

两个刻意的选择：

1. **bcrypt 而不是 SHA-256**：SHA 类是"快"的哈希，正好适合暴力破解；
   bcrypt 内置 salt 且可调代价因子，专为存密码设计。
2. **JWT 只放 uid 与 role，不放昵称、邮箱等**：token 是客户端可解码的
   （只是签名不可伪造），放进去的东西都会泄漏；需要用户信息就再查库。
"""

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import get_settings

settings = get_settings()

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    """生成哈希。bcrypt 上限 72 字节，超长先截断，否则新版库会直接抛错。"""
    raw = password.encode("utf-8")[:72]
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        # 哈希格式损坏时按"验证失败"处理，不要让登录接口 500
        return False


def create_access_token(user_id: int, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),      # JWT 规范里 sub 必须是字符串
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """解出 payload；过期或签名不对一律返回 None。"""
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
