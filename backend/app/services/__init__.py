"""业务服务层。

M1 起依次放入：
- parsing/     PDF / PPTX / DOCX → 统一的 TextPage 列表（带页码）
- chunking.py  切块，唯一入口，保证元数据格式统一
- embedding.py Ollama 批量编码（qwen3-embedding:0.6b）
- vector_store.py Chroma 封装（add / query / delete_by_document）
- rag/         retriever / prompt / chain / cite
"""
