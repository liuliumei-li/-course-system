"""业务服务层。

- parsing/      PDF → 统一的 TextPage 列表（带页码），clean.py 做行合并
- chunking.py   按页切块，唯一入口，保证元数据格式统一
- embedding.py  Ollama 批量编码（qwen3-embedding:0.6b）
- vector_store.py 向量库封装（numpy 余弦检索 + npz/json 落盘）
- indexing.py   索引编排与状态机（唯一同时写关系库和向量库的地方）
- rag/          retriever / prompt / chain
"""
