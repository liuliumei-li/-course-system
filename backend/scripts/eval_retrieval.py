"""检索评测：算 Recall@1 / @3 / @5、MRR 与拒答正确率。

用法（backend 目录）：
    python scripts/eval_retrieval.py [top_k] [vector|hybrid]

例：
    python scripts/eval_retrieval.py 5 vector    # 纯向量基线
    python scripts/eval_retrieval.py 5 hybrid    # 混合检索

题目在 backend/eval/questions.json。改题直接改那个文件，不用动脚本。
"""

import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.services.rag.retriever import retrieve

QUESTIONS = Path(__file__).resolve().parents[1] / "eval" / "questions.json"
settings = get_settings()


def is_hit(hit: dict, answer_pages: list[dict]) -> bool:
    """命中的块是否落在答案页集合里：文档名和页码都要对上。"""
    return any(
        hit["doc_name"] == a["doc"] and hit["page_no"] == a["page"] for a in answer_pages
    )


def main() -> None:
    top_k = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    # 不传就跟随配置（默认 hybrid），传了强制覆盖
    mode = sys.argv[2] if len(sys.argv) > 2 else None
    effective_mode = mode or settings.retrieval_mode

    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))

    recall_hits = {1: 0, 3: 0, 5: 0}
    rr_sum = 0.0
    answered = 0
    refuse_ok = 0
    refuse_total = 0
    misses: list[int] = []

    print(f"检索模式: {effective_mode}    top_k: {top_k}")
    print(f"{'id':>3}  {'类型':<8} {'排位':<6} {'top1 来源':<14} 结果")
    print("-" * 58)

    for q in questions:
        hits = retrieve(q["question"], q["course_id"], top_k, mode=mode)

        # ---- 该拒答的题：只看最高余弦是否低于阈值 ----
        if q["type"] == "refuse":
            refuse_total += 1
            # 混合模式下第一名可能是 BM25 命中（score=0），所以取全局最大
            best = max((float(h["score"]) for h in hits), default=0.0)
            ok = best < settings.min_relevance_score
            refuse_ok += int(ok)
            print(
                f"{q['id']:>3}  {q['type']:<8} {'-':<6} "
                f"{('最高分 %.3f' % best):<14} {'OK' if ok else 'FAIL'}"
            )
            continue

        # ---- 正常题：看命中排位 ----
        answered += 1
        rank = next(
            (i + 1 for i, h in enumerate(hits) if is_hit(h, q["answer_pages"])),
            None,
        )
        for k in recall_hits:
            if rank is not None and rank <= k:
                recall_hits[k] += 1
        if rank:
            rr_sum += 1.0 / rank
        else:
            misses.append(q["id"])

        source = hits[0]["doc_name"][:6] if hits else "-"
        print(
            f"{q['id']:>3}  {q['type']:<8} {str(rank or '未中'):<6} "
            f"{source:<14} {'OK' if rank else 'MISS'}"
        )

    # ---- 汇总 ----
    print("-" * 58)
    print(f"题目 {len(questions)} 道：{dict(Counter(q['type'] for q in questions))}")
    if answered:
        for k, v in recall_hits.items():
            if k <= top_k:
                print(f"Recall@{k}: {v}/{answered} = {v / answered:.1%}")
        print(f"MRR     : {rr_sum / answered:.3f}")
    if refuse_total:
        print(f"拒答正确率: {refuse_ok}/{refuse_total} = {refuse_ok / refuse_total:.1%}")
    if misses:
        print(f"未命中题号: {misses}")


if __name__ == "__main__":
    main()