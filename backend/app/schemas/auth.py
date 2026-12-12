"""认证相关的请求/响应模型。"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RegisterRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64, description="登录名，全局唯一")
    password: str = Field(min_length=6, max_length=72, description="密码，至少 6 位")
    # 课程项目允许自助选择角色，方便演示两种界面。
    # 真实系统里角色必须由管理员分配，不能自己选。
    role: str = Field(default="student", pattern="^(student|teacher)$")
    display_name: str = Field(default="", max_length=64, description="展示名，可空")


class LoginRequest(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str
    display_name: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
