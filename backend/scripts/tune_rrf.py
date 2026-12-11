"""扫 RRF 的 BM25 权重，找最优值。

用法（backend 目录）：
    python scripts/tune_rrf.py [top_k]

做法：每道题只算一次向量结果和一次 BM25 结果（共 25 次 embedding），
然后对同一批候选反复用不同权重融合、打分。
比"每换一个权重就重跑一遍评测"快一个数量级。
"""

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.services import bm25_index
from app.services.rag.retriever import _rrf_fuse, _vector_search

QUESTIONS = Path(__file__).resolve().parents[1] / "eval" / "questions.json"
settings = get_settings()

WEIGHTS = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.7, 1.0]


def is_hit(hit: dict, answer_pages: list[dict]) -> bool:
    return any(
        hit["doc_name"] == a["doc"] and hit["page_no"] == a["page"] for a in answer_pages
    )


def main() -> None:
    top_k = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    questions = [q for q in json.loads(QUESTIONS.read_text(encoding="utf-8")) if q["type"] != "refuse"]
    candidates = max(top_k, settings.hybrid_candidates)

    # ---- 预计算：每题的两路候选各算一次 ----
    prepared = []
    for q in questions:
        vector_hits = _vector_search(q["question"], q["course_id"], candidates)
        keyword_hits = bm25_index.search(q["question"], q["course_id"], candidates)
        prepared.append((q, vector_hits, keyword_hits))

    print(f"参与评测 {len(prepared)} 道题（已排除拒答题），top_k={top_k}, k={settings.rrf_k}")
    print(f"{'bm25 权重':>9} {'R@1':>7} {'R@3':>7} {'R@5':>7} {'MRR':>7}")
    print("-" * 44)

    best = None
    for weight in WEIGHTS:
        hit_at = {1: 0, 3: 0, 5: 0}
        rr = 0.0

        for q, vector_hits, keyword_hits in prepared:
            fused = _rrf_fuse(
                [vector_hits, keyword_hits],
                top_k,
                settings.rrf_k,
                weights=[1.0, weight],
            )
            rank = next((i + 1 for i, h in enumerate(fused) if is_hit(h, q["answer_pages"])), None)
            for k in hit_at:
                if rank and rank <= k:
                    hit_at[k] += 1
            if rank:
                rr += 1.0 / rank

        n = len(prepared)
        r1, r3, r5 = (hit_at[1] / n, hit_at[3] / n, hit_at[5] / n)
        mrr = rr / n
        marker = ""
        # 排序标准：先看 R@1，再看 MRR
        if best is None or (r1, mrr) > (best[1], best[2]):
            best = (weight, r1, mrr)
            marker = "  ← 目前最优"
        print(f"{weight:>9.1f} {r1:>6.1%} {r3:>6.1%} {r5:>6.1%} {mrr:>7.3f}{marker}")

    print("-" * 44)
    print(f"建议 rrf_bm25_weight = {best[0]}（R@1={best[1]:.1%}, MRR={best[2]:.3f}）")


if __name__ == "__main__":
    main()
