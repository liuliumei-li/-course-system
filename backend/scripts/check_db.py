"""检查数据库结构：表、索引、唯一约束、外键是否真的生效。

用法（backend 目录）：python scripts/check_db.py
改了 models.py 之后跑一次，比开数据库工具翻表快。
"""

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
# 让脚本能 import app.*（脚本在 scripts/ 下，项目根在上一级）
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import inspect, text

from app.db.session import SessionLocal, engine, init_db


def main() -> None:
    # create_all 是"建缺失的表"，已存在的表不会被改动——改列名请用迁移
    init_db()
    inspector = inspect(engine)

    tables = sorted(inspector.get_table_names())
    print(f"共 {len(tables)} 张表：{', '.join(tables)}\n")

    for table in tables:
        columns = [c["name"] for c in inspector.get_columns(table)]
        print(f"[{table}] {len(columns)} 列")
        print(f"   {', '.join(columns)}")

        # 普通索引
        for idx in inspector.get_indexes(table):
            flag = " (唯一)" if idx.get("unique") else ""
            print(f"   索引: {idx['name']} -> {idx['column_names']}{flag}")

        # 唯一约束。注意：SQLite 会把 UNIQUE 约束实现成自动索引，
        # 因此这里可能显示为 sqlite_autoindex_xxx 而不是我们起的名字，
        # 只要列组合 (document_id, chunk_index) 出现且带"唯一"即算通过
        for uc in inspector.get_unique_constraints(table):
            print(f"   唯一: {uc['name']} -> {uc['column_names']}")

    # ---- 外键实测：故意插一条指向不存在文档的 chunk ----
    with SessionLocal() as db:
        enabled = db.execute(text("PRAGMA foreign_keys")).scalar()
        print(f"\nPRAGMA foreign_keys = {enabled}（1 = 已开启）")
        try:
            db.execute(
                text(
                    "INSERT INTO chunks"
                    "(document_id, course_id, page_no, chunk_index, content, char_len) "
                    "VALUES (99999, 1, 1, 0, 'x', 1)"
                )
            )
            db.rollback()  # 真插进去了，回滚掉，避免污染数据
            print("外键: 未生效 —— 非法 document_id 竟然写进去了，检查 ③ 的 PRAGMA")
        except Exception as exc:
            db.rollback()
            print(f"外键: 生效 —— 非法 document_id 被拒绝（{type(exc).__name__}）")


if __name__ == "__main__":
    main()