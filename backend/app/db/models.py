"""六张核心表。

设计原则（改动任何一条前先读这里）：
1. 关系库存"事实"，向量库存"语义"。chunks 表存原文，向量库存 (id, 向量, 元数据)，
   两边用（document_id, chunk_index）对齐——这是删除、重建索引的唯一依据。
2. 标 🔒 的字段属于全项目约定，改了要同步改：切块、检索过滤、引用回填、重建索引。
3. 所有"时间"字段由数据库生成，不信任应用传值；所有"状态"字段用字符串常量化，
   不用 bool（状态会从 2 个涨到 5 个）。
"""

from datetime import datetime
from app.core.clock import utc_now

# JSON 列：SQLite 里实际以 TEXT 存储，SQLAlchemy 负责自动序列化/反序列化。
# 用来存"引用快照"这种结构灵活、不需要按字段查询的数据。
from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class User(Base):
    """账号表。学生和教师共用一张表，用 role 区分。

    课程项目不需要独立的权限表：role 只有两个值，加一张 role 表属于过度设计。
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)  # 自增主键
    # unique + index：登录按用户名查，必须走索引；重复注册在数据库层就被拦住
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # 只存哈希，永不存明文；长度留 128 是为兼容未来的 argon2/bcrypt 输出格式
    password_hash: Mapped[str] = mapped_column(String(128))
    # 展示名：界面上显示"张老师"而不是登录名；可空，空则回退到 username
    display_name: Mapped[str] = mapped_column(String(64), default="")
    role: Mapped[str] = mapped_column(String(16), default="student")  # student / teacher
    # 数据库时间统一使用 UTC。
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Course(Base):
    """课程表。它是检索隔离的边界：查资料永远带 course_id。"""

    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))  # 展示名，如"软件工程"
    # code 是给程序看的短标识（如 SE2026），unique 保证不会建出两门同码课程
    code: Mapped[str] = mapped_column(String(32), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")  # Text 不限制长度
    # owner_id 可空：允许"系统预置课程"没有创建者。不设 ondelete，删用户不该删课
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # 是否已发布。学生只能看到已发布的课程；老师先建草稿再发布
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    # relationship 是"导航属性"，不产生数据库列：
    #   course.documents 拿到该课程下所有 Document 对象
    #   back_populates 与 Document.course 双向绑定，两边都可赋值
    #
    # passive_deletes=True 很关键：默认行为是 ORM 先把子行的外键置 NULL
    # （UPDATE documents SET course_id=NULL），而这一列 NOT NULL，会直接炸。
    # 加上它之后，ORM 不碰子行，交给数据库的 ON DELETE CASCADE 处理。
    documents: Mapped[list["Document"]] = relationship(
        back_populates="course",
        passive_deletes=True,
    )


class CourseMember(Base):
    """选课关系。学生加入课程后，才能在该课程内检索与提问。

    为什么用关联表而不是在 users 上存课程 id 数组：
    关系库的一对多就该这么建模——能按课程查"有多少人"，
    也能靠唯一约束天然防重复选课。
    """

    __tablename__ = "course_members"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    # 同一个学生对同一门课只能有一条记录：靠数据库约束保证，不靠代码检查
    __table_args__ = (
        UniqueConstraint("user_id", "course_id", name="uq_course_member"),
    )


class Document(Base):
    """文档表。一个上传的文件 = 一行 = 后台索引任务的处理单元。

    status 是整条异步链路的核心：前端靠它轮询进度，失败后靠 error_msg 定位问题。
    """

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)

    # 🔒 课程隔离的根。ondelete="CASCADE"：删课程时，它下面的文档一起删
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )

    # filename 是"展示名"，会出现在引用里（《第3章-软件需求.pdf》第2页），
    # 所以它必须与用户看到的名字一致，不能是磁盘上的 uuid 名
    filename: Mapped[str] = mapped_column(String(255))
    # stored_path 是"磁盘真实路径"，用 uuid 命名防止同名覆盖与路径注入
    stored_path: Mapped[str] = mapped_column(String(512))
    file_type: Mapped[str] = mapped_column(String(16))  # pdf / pptx / docx

    # pdf / pptx / docx / video
    media_type: Mapped[str] = mapped_column(String(16), default="pdf")
    # PPT/DOCX 转换出的 PDF 路径（视频为空）
    converted_path: Mapped[str] = mapped_column(String(512), default="")
    # 视频时长（秒），非视频为空
    duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)


    # page_count / chunk_count：索引进度与规模的可视化指标，
    # 前端不需要再查 chunks 表算 count(*)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)

    # 🔒 状态机：pending → parsing → indexing → indexed，任一环节异常转 failed。
    # 用 String 而非 Enum：SQLite 不支持原生枚举，且以后加状态不用改表结构
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    # 失败原因截断存这里（前 500 字），前端直接展示，省去翻日志
    error_msg: Mapped[str] = mapped_column(Text, default="")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    # indexed_at 只在成功时写入，可空；用来算"索引耗时"
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    course: Mapped["Course"] = relationship(back_populates="documents")
    # cascade="all, delete-orphan"：删除 Document 对象时，ORM 会连带删除它的 chunks。
    # passive_deletes=True：把删除交给数据库的外键 CASCADE，ORM 不先 SELECT 一遍
    #   所有子行再逐条 DELETE——文档大时这是数量级的性能差异
    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Chunk(Base):
    """知识块表。与向量库一一对应：向量库里的 id 就是 f"{document_id}:{chunk_index}"。

    这里存 content 原文副本，而不是只存向量库里的 id：
    - 前端展示出处时需要原文，不能每次都去向量库里捞
    - 向量库是"可重建的缓存"，关系库才是"事实来源"——重建向量库时只要能读到这张表
    """

    __tablename__ = "chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )

    # 🔒 冗余存一份 course_id：检索时按课程过滤，不用 join documents 表。
    # 这是典型的"用一点存储换一次 join"，在只读查询占主导的场景下划算
    course_id: Mapped[int] = mapped_column(Integer, index=True)

    # 🔒 出处页码，1-based，指"第几张纸"，不是打印的页码。
    # 引用回溯完全依赖它，错一位整个功能就废了
    page_no: Mapped[int] = mapped_column(Integer)
    # 🔒 文档内全局递增（不是每页从 0 开始），与向量库 id 的后半段严格对应

    # 出处位置：page（页码）或 time（视频起始秒数）。
    # 与 page_no 并存是刻意的：page_no 是老字段，location 是新抽象，
    # 让两种数据都能读，避免一次性大迁移。
    location_type: Mapped[str] = mapped_column(String(8), default="page", index=True)
    location_value: Mapped[int] = mapped_column(Integer, default=0)

    chunk_index: Mapped[int] = mapped_column(Integer)

    # 存"干净原文"，不拼接《文档名》第N页前缀。
    # 前缀只在送去 embedding 和送去 LLM 时临时拼——这样前端高亮时能精确匹配原文
    content: Mapped[str] = mapped_column(Text)
    # char_len 是给"切块质量体检"用的：平均值、最大值、异常短块一眼可见
    char_len: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    document: Mapped["Document"] = relationship(back_populates="chunks")

    # 两个数据库级约束：
    # 1) 唯一约束保证"同一文档内 chunk_index 不重复"，是幂等重建的最后一道防线
    #    （应用层已经先删后插，但并发/重试时可能漏，交给数据库兜底）
    # 2) 联合索引服务"按课程+文档查块"这个高频查询
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_chunk_doc_index"),
        Index("ix_chunk_course_doc", "course_id", "document_id"),
    )


class Conversation(Base):
    """会话表。一次"进入某门课的知识问答"= 一个会话，M4 前端左侧列表就是它。"""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 允许匿名会话（user_id 可空），方便你先不做登录也能演示
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # 会话绑定到课程：同一个会话里不该混着两门课的资料
    course_id: Mapped[int] = mapped_column(Integer, index=True)
    # 标题默认"新会话"，实际会在第一次提问后用问题前 20 字回填
    title: Mapped[str] = mapped_column(String(255), default="新会话")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


    scope_row: Mapped["ConversationScope | None"] = relationship(
        cascade="all, delete-orphan", lazy="selectin")

    @property
    def scope(self):
        return self.scope_row.value if self.scope_row else {}


class ConversationScope(Base):
    __tablename__ = "conversation_scopes"
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class Message(Base):
    """消息表。一问一答各一行，assistant 那行带引用与耗时。"""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))  # user / assistant
    content: Mapped[str] = mapped_column(Text)

    # 引用快照，形如：
    # [{"chunk_id": "1:5", "doc_name": "第3章-软件需求", "page_no": 2, "score": 0.68}]
    # 关键：存的是"当时的快照"而不是外键。将来重建索引、chunk 被删，
    # 历史回答里的引用仍然能完整展示——这在答辩演示时很重要
    sources: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # 工程指标：每条回答的端到端耗时，M5 做性能统计直接读这列
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 点赞/点踩，M5 做"人工反馈 vs 检索分数"的相关性分析要用
    feedback: Mapped[str | None] = mapped_column(String(8), nullable=True)  # up / down
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")


class Assignment(Base):
    __tablename__ = "assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(100))
    questions: Mapped[list] = mapped_column(JSON)
    roster: Mapped[list] = mapped_column(JSON, default=list)
    demo: Mapped[bool] = mapped_column(default=False)
    deadline: Mapped[datetime] = mapped_column(DateTime)
    published: Mapped[datetime | None] = mapped_column(DateTime)
    reminder: Mapped[datetime | None] = mapped_column(DateTime)
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": revision}


class AssignmentReceipt(Base):
    """一名用户对一份作业的一次提醒只确认一次。"""
    __tablename__ = "assignment_receipts"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), primary_key=True)
    event: Mapped[str] = mapped_column(String(120), primary_key=True)


class AssignmentFile(Base):
    """每份作业一份题目文件，每名学生一份答卷。与作业同事务保存。"""
    __tablename__ = "assignment_files"
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), primary_key=True)
    owner: Mapped[int] = mapped_column(primary_key=True)  # 0 表示教师的题目
    filename: Mapped[str] = mapped_column(String(180))
    content: Mapped[bytes] = mapped_column(deferred=True)


class AnswerSheet(Base):
    __tablename__ = "answer_sheets"
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), primary_key=True)
    # 真实学生使用发布名单的用户编号，演示名单仅使用负数。
    student_id: Mapped[int] = mapped_column(primary_key=True)
    answers: Mapped[list] = mapped_column(JSON)
    submitted: Mapped[datetime | None] = mapped_column(DateTime)
    marks: Mapped[list | None] = mapped_column(JSON)
    reviews: Mapped[list] = mapped_column(JSON, default=list)
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": revision}


class Practice(Base):
    """个人练习。试题和批改结果均为快照，提交后不可改分。"""
    __tablename__ = "practices"
    __table_args__ = (Index("ix_practice_owner", "user_id", "course_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    scope: Mapped[str] = mapped_column(String(255))
    difficulty: Mapped[str] = mapped_column(String(16))
    questions: Mapped[list] = mapped_column(JSON)
    results: Mapped[list | None] = mapped_column(JSON, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)


class LearningDemo(Base):
    """独立的模拟数据集，不创建用户、选课关系或真实成绩。"""
    __tablename__ = "learning_demos"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True)
    students: Mapped[list] = mapped_column(JSON)
