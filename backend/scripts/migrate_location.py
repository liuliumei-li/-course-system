"""一次性迁移：给已有数据补上 location_* / media_type 等字段。

用法（backend 目录）：
    python scripts/migrate_location.py

可重复执行（已存在的列会跳过）。
"""

import json
import sqlite3
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings

settings = get_settings()
DB = settings.storage_dir / "course_system.db"
META = settings.storage_dir / "vectors_meta.json"


def column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r[1] == column for r in rows)


def add_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    if column_exists(conn, table, column):
        print(f"  跳过 {table}.{column}（已存在）")
        return
    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    print(f"  新增 {table}.{column}")


def main() -> None:
    print(f"数据库：{DB}")
    conn = sqlite3.connect(DB)
    try:
        # ---- chunks：位置抽象 ----
        add_column(conn, "chunks", "location_type", "VARCHAR(8) NOT NULL DEFAULT 'page'")
        add_column(conn, "chunks", "location_value", "INTEGER NOT NULL DEFAULT 0")
        # 回填：老数据的页码就是位置
        updated = conn.execute(
            "UPDATE chunks SET location_type='page', location_value=page_no "
            "WHERE location_value = 0"
        ).rowcount
        print(f"  回填 chunks.location_value：{updated} 行")

        # ---- documents：媒介与转换产物 ----
        add_column(conn, "documents", "media_type", "VARCHAR(16) NOT NULL DEFAULT 'pdf'")
        add_column(conn, "documents", "converted_path", "VARCHAR(512) NOT NULL DEFAULT ''")
        add_column(conn, "documents", "duration_sec", "FLOAT")
        migrated = conn.execute(
            "UPDATE documents SET media_type = CASE file_type "
            "WHEN 'pdf' THEN 'pdf' WHEN 'pptx' THEN 'pptx' "
            "WHEN 'docx' THEN 'docx' ELSE file_type END"
        ).rowcount
        print(f"  回填 documents.media_type：{migrated} 行")

        conn.commit()
    finally:
        conn.close()

    # ---- 向量元数据也要补字段（否则检索结果里没有位置信息）----
    if META.exists():
        meta = json.loads(META.read_text(encoding="utf-8"))
        changed = 0
        for item in meta:
            if "location_type" not in item:
                item["location_type"] = "page"
                item["location_value"] = item.get("page_no", 0)
                changed += 1
        if changed:
            META.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        print(f"  vectors_meta.json 补充 {changed} 条（无需重新 embedding）")
    else:
        print("  vectors_meta.json 不存在，跳过")


if __name__ == "__main__":
    main()
    print("迁移完成")