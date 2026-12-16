"""数据库连接与会话。

用 SQLite + create_all 起步（当前仍是这个方案，见 docs/技术说明.md §6）；
以后上 Alembic 时，把 init_db() 里的 create_all 换成迁移脚本。
"""

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

# SQLite 允许多线程访问同一个连接文件，但默认禁止跨线程复用连接
_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    connect_args=_connect_args,
    pool_pre_ping=True,
    future=True,
)

@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _record):
    """每个新连接都打开 SQLite 外键开关。

    为什么必须这么写：
    1. SQLite 的外键约束默认是关闭的，`ondelete="CASCADE"` 会静默失效，
       删课程后留下孤儿 documents、删文档后留下孤儿 chunks；
    2. 这个开关是"连接级"的，不是"数据库级"的——每个新连接都要重新打开，
       所以要用事件钩子，而不是启动时执行一次 PRAGMA。
    """
    if settings.database_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""


def get_db() -> Iterator[Session]:
    """FastAPI 依赖：每个请求一个会话，请求结束自动关闭。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """建表（M0 用）。注意：M1 起改为 Alembic 迁移。"""
    settings.ensure_dirs()
    from app.db import base  # noqa: F401  确保模型已注册到 Base.metadata

    Base.metadata.create_all(bind=engine)
