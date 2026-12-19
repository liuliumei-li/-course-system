"""模型聚合入口。

作用只有一个：让 init_db() 里的 Base.metadata.create_all() 能看到全部 6 张表。
SQLAlchemy 只认识"已经被 import 过的模型类"，所以这里必须显式导入。

以后每加一张表，都要在本文件补一行 import——漏了就会出现
"表在 models.py 里写了，但数据库里没建出来"的诡异现象。
"""

from app.db.models import (  # noqa: F401  （导入即注册，变量本身不使用）
    Chunk,
    Conversation,
    Course,
    Document,
    LearningDemo,
    Message,
    Practice,
    User,
)
