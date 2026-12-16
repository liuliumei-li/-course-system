"""一次性：把 documents 里的绝对路径改成相对 storage 的路径。

背景：老代码把 `D:\\...\\backend\\storage\\uploads\\1\\x.pdf` 这种绝对路径
直接写进数据库，换一台机器（或进 Docker 容器）就找不到文件。
新代码写库时已经存相对路径，这个脚本负责把存量数据改过来。

用法：python scripts/migrate_paths.py
幂等：已经是相对路径的记录会被跳过。
"""

from pathlib import Path
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.paths import to_storage_relative
from app.db.models import Document
from app.db.session import SessionLocal


def main() -> None:
    session = SessionLocal()
    try:
        docs = session.query(Document).all()
        changed = 0
        for doc in docs:
            for field in ("stored_path", "converted_path"):
                raw = getattr(doc, field)
                if raw and Path(raw).is_absolute():
                    rel = to_storage_relative(raw)
                    if rel != raw:
                        print(f"  [{doc.id}] {field}: {raw}  →  {rel}")
                        setattr(doc, field, rel)
                        changed += 1
        session.commit()
        print(f"共处理 {len(docs)} 份课件，修改 {changed} 个字段")
    finally:
        session.close()


if __name__ == "__main__":
    main()
