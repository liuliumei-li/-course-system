"""一次性迁移：接入鉴权。

做的事：
  1. 给 users 加 display_name、给 courses 加 is_published
  2. 建 course_members 表（选课关系）
  3. 建两个默认账号：teacher / student
  4. 把所有老课程的 owner_id 指给 teacher
  5. 把所有老会话的 user_id 指给 student
  6. 让 student 选修所有老课程（否则演示时学生什么都看不见）

为什么必须做 4/5：鉴权要求"老师只能管自己的课""学生只能看自己的会话"，
如果 owner_id / user_id 是空的，这些判断就全落空——接口表面加了权限，
实际谁都能过。

用法（backend 目录）：
    python scripts/migrate_auth.py
可重复执行（已存在的列/账号/关系会跳过）。
"""

import sqlite3
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.security import hash_password

settings = get_settings()
DB = settings.storage_dir / "course_system.db"

TEACHER = {"username": "teacher", "password": "teacher123", "role": "teacher", "name": "王老师"}
STUDENT = {"username": "student", "password": "student123", "role": "student", "name": "李同学"}


def column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    return any(r[1] == column for r in conn.execute(f"PRAGMA table_info({table})").fetchall())


def add_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    if column_exists(conn, table, column):
        print(f"  跳过 {table}.{column}（已存在）")
        return
    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    print(f"  新增 {table}.{column}")


def ensure_user(conn: sqlite3.Connection, spec: dict) -> int:
    row = conn.execute(
        "SELECT id FROM users WHERE username = ?", (spec["username"],)
    ).fetchone()
    if row:
        print(f"  账号 {spec['username']} 已存在（id={row[0]}）")
        return row[0]

    cur = conn.execute(
        "INSERT INTO users (username, password_hash, display_name, role, created_at) "
        "VALUES (?, ?, ?, ?, datetime('now', 'localtime'))",
        (
            spec["username"],
            hash_password(spec["password"]),
            spec["name"],
            spec["role"],
        ),
    )
    print(f"  创建账号 {spec['username']} / {spec['password']}（{spec['role']}）")
    return int(cur.lastrowid)


def main() -> None:
    print(f"数据库：{DB}")
    conn = sqlite3.connect(DB)
    try:
        print("[1] 补列")
        add_column(conn, "users", "display_name", "VARCHAR(64) NOT NULL DEFAULT ''")
        add_column(conn, "courses", "is_published", "BOOLEAN NOT NULL DEFAULT 1")

        print("[2] 建选课表")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS course_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                created_at DATETIME NOT NULL,
                CONSTRAINT uq_course_member UNIQUE (user_id, course_id)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS ix_course_members_user_id ON course_members(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_course_members_course_id ON course_members(course_id)")
        print("  course_members 就绪")

        print("[3] 建默认账号")
        teacher_id = ensure_user(conn, TEACHER)
        student_id = ensure_user(conn, STUDENT)

        print("[4] 老课程绑定教师")
        n = conn.execute(
            "UPDATE courses SET owner_id = ? WHERE owner_id IS NULL", (teacher_id,)
        ).rowcount
        print(f"  已绑定 {n} 门课程给 teacher（id={teacher_id}）")

        print("[5] 老会话绑定学生")
        n = conn.execute(
            "UPDATE conversations SET user_id = ? WHERE user_id IS NULL", (student_id,)
        ).rowcount
        print(f"  已绑定 {n} 条会话给 student（id={student_id}）")

        print("[6] 学生选修所有已发布课程")
        courses = [r[0] for r in conn.execute("SELECT id FROM courses").fetchall()]
        added = 0
        for cid in courses:
            cur = conn.execute(
                "INSERT OR IGNORE INTO course_members (user_id, course_id, created_at) "
                "VALUES (?, ?, datetime('now', 'localtime'))",
                (student_id, cid),
            )
            added += cur.rowcount
        print(f"  新增 {added} 条选课记录（共 {len(courses)} 门课）")

        conn.commit()
    finally:
        conn.close()

    print("迁移完成")
    print(f"  教师账号：{TEACHER['username']} / {TEACHER['password']}")
    print(f"  学生账号：{STUDENT['username']} / {STUDENT['password']}")


if __name__ == "__main__":
    main()
