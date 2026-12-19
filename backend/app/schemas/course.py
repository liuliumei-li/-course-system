"""课程相关的请求/响应模型。

为什么单独搞一套 schema 而不直接用 ORM 模型：
- ORM 模型里有 password_hash、stored_path 这类"绝不能返回给前端"的字段；
- API 契约要能独立演进（比如以后给 Course 加一个 teacher_name 展示字段，
  但数据库里没有这一列）。
"""

from app.core.clock import SchoolTime

from pydantic import BaseModel, ConfigDict, Field


class CourseCreate(BaseModel):
    """创建课程的入参。Field 约束会在进业务逻辑前就拦掉脏数据。"""

    name: str = Field(min_length=1, max_length=128, description="课程名，如：软件工程")
    code: str = Field(min_length=1, max_length=32, description="课程代码，如：SE2026，需全局唯一")
    description: str = Field(default="", description="课程简介，可为空")
    # 新建默认不发布：老师先传课件，确认无误再发布给学生
    is_published: bool = Field(default=False, description="是否发布给学生")


class CourseUpdate(BaseModel):
    """修改课程。所有字段都可选——只传要改的，其余保持不变。"""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    is_published: bool | None = None


class CourseOut(BaseModel):
    """课程出参。"""

    # from_attributes=True：允许直接传 ORM 对象进来，pydantic 会按属性名取值
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    description: str
    is_published: bool = True
    created_at: SchoolTime