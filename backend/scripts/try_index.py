"""M1 验收：PDF → 切块 → 向量化 → 写入 Chroma → 检索。

用法（在 backend 目录）：
    python scripts/try_index.py "storage/samples/第3章-软件需求.pdf"

注意：这是临时验证脚本，M1 之后真正的索引逻辑会写进 app/services/indexing.py。
"""

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.services import vector_store
from app.services.chunking import chunk_document
from app.services.embedding import embed_in_batches
from app.services.parsing.pdf import parse_pdf

COURSE_ID = 1
DOCUMENT_ID = 1
PREFIX = "《{name}》第{page}页\n"   # 只在送入 embedding 时拼，数据库存原文


def main(path_str: str) -> None:
    settings = get_settings()
    path = Path(path_str)

    pages = parse_pdf(path)
    chunks, skipped = chunk_document(pages, settings.chunk_size, settings.chunk_overlap)
    print(f"解析: {len(pages)} 页 → {len(chunks)} 块（跳过 {skipped}）")

    texts = [PREFIX.format(name=path.stem, page=c.page_no) + c.text for c in chunks]
    vectors = embed_in_batches(texts)
    print(f"向量化: {len(vectors)} 条 × {len(vectors[0])} 维")

    vector_store.delete_document(DOCUMENT_ID)   # 幂等：重跑先清旧的
    items = [
        {
            "course_id": COURSE_ID,
            "page_no": chunk.page_no,
            "chunk_index": chunk.chunk_index,
            "doc_name": path.stem,
            "text": text,
            "embedding": vector,
        }
        for chunk, text, vector in zip(chunks, texts, vectors)
    ]
    vector_store.upsert_chunks(DOCUMENT_ID, items)
    print(f"入库完成，collection 现有 {vector_store.count()} 条")

    for question in ["我们为什么还要学软件工程", "选课请求超出最大人数限制怎么办"]:
        print(f"\n问题: {question}")
        hits = vector_store.query(
            embed_in_batches([question])[0], course_id=COURSE_ID, top_k=3
        )
        for i, hit in enumerate(hits, 1):
            print(f"  [{i}] 第{hit['page_no']}页  score={hit['score']:.3f}")


if __name__ == "__main__":
    main(sys.argv[1])