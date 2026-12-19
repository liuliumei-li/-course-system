"""检索评测：Recall@1 / @3 / @5、MRR、拒答正确率，以及平均检索耗时。

用法（backend 目录）：
    python scripts/eval_retrieval.py [top_k] [vector|hybrid] [rewrite]

例：
    python scripts/eval_retrieval.py 5 vector           # 基线：纯向量
    python scripts/eval_retrieval.py 5 hybrid           # 混合检索
    python scripts/eval_retrieval.py 5 hybrid rewrite   # 混合 + 查询改写

第三个参数写 rewrite 才开启改写，不写就沿用配置里的 query_rewrite。
题目在 backend/eval/questions.json。
"""

import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.services.rag.retriever import best_score, lacks_evidence, retrieve

QUESTIONS = Path(__file__).resolve().parents[1] / "eval" / "questions.json"
settings = get_settings()


def value_of(hit: dict) -> int:
    """取出位置值：页码（page 类型）或起始秒数（time 类型）。

    题目里的 answer_pages 统一用 "page" 字段承载"位置值"——
    PDF/PPT/DOCX 填页码，视频填秒数。文档名不同，所以不会串。
    """
    return int(hit.get("location_value") if hit.get("location_type") == "time" else hit.get("location_value") or hit.get("page_no") or 0)


def is_hit(hit: dict, answer_pages: list[dict]) -> bool:
    """命中的块是否落在答案位置集合里：文档名 + 位置值都要对上。"""
    return any(
        hit["doc_name"] == a["doc"] and value_of(hit) == a["page"] for a in answer_pages
    )


def main() -> None:
    extended = "--extended" in sys.argv
    if extended:
        sys.argv.remove("--extended")
    top_k = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    mode = sys.argv[2] if len(sys.argv) > 2 else None
    # 不传第三个参数 = None（跟随配置）；传了就按传的来。
    # 用 None 而不是 False 很关键：False 会强制关闭配置里的开关，显示和实际行为对不上
    rewrite_flag = (sys.argv[3] == "rewrite") if len(sys.argv) > 3 else None

    # 第四个参数：rerank / norerank，不传跟随配置
    rerank_arg = sys.argv[4] if len(sys.argv) > 4 else None
    rerank_flag = None if rerank_arg is None else (rerank_arg == "rerank")

    effective_mode = mode or settings.retrieval_mode
    effective_rewrite = settings.query_rewrite if rewrite_flag is None else rewrite_flag
    effective_rerank = settings.rerank_enabled if rerank_flag is None else rerank_flag

    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))

    if extended:
        questions.extend(json.loads(QUESTIONS.with_name("extended.json").read_text(encoding="utf-8")))
    follow = []
    recall_hits = {1: 0, 3: 0, 5: 0}
    rr_sum = 0.0
    answered = 0
    refuse_ok = 0
    refuse_total = 0
    false_refusals = []
    misses: list[int] = []
    total_ms = 0.0          # 累计检索耗时（含改写），最后求平均

    # 按媒介分组统计：pdf / pptx / docx / video
    # 报告里最有价值的一页就是这个分组表——它能说明"哪种媒介的检索更难"
    media_stats: dict[str, dict] = {}

    def stat_of(media: str) -> dict:
        return media_stats.setdefault(
            media, {"answered": 0, "hit1": 0, "hit3": 0, "hit5": 0}
        )

    print(
        f"模式: {effective_mode}   改写: {'开' if effective_rewrite else '关'}   "
        f"重排: {'开' if effective_rerank else '关'}   "
        f"top_k: {top_k}   rrf_k: {settings.rrf_k}   "
        f"权重: 向量 {settings.rrf_vector_weight} / BM25 {settings.rrf_bm25_weight}"
    )
    print(f"{'id':>3}  {'类型':<8} {'媒介':<6} {'排位':<6} {'top1 来源':<14} {'耗时':>7} 结果")
    print("-" * 74)

    for q in questions:
        if q["type"] == "insufficient":
            continue  # 需要单独评测生成阶段
        media = q.get("media", "pdf")
        started = time.perf_counter()
        hits = retrieve(
            q["question"],
            q["course_id"],
            top_k,
            history=q.get("history"), mode=mode,
            rewrite=rewrite_flag,
            rerank=rerank_flag,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000
        total_ms += elapsed_ms

        # ---- 该拒答的题：只看最高余弦是否低于阈值 ----
        if q["type"] == "refuse":
            refuse_total += 1
            best = best_score(hits)
            ok = lacks_evidence(hits)
            refuse_ok += int(ok)
            print(
                f"{q['id']:>3}  {q['type']:<8} {'-':<6} {'-':<6} "
                f"{('最高分 %.3f' % best):<14} {elapsed_ms:>6.0f}ms "
                f"{'OK' if ok else 'FAIL'}"
            )
            continue

        # ---- 正常题：看命中排位 ----
        answered += 1
        if lacks_evidence(hits):
            false_refusals.append(q["id"])
        stats = stat_of(media)
        stats["answered"] += 1

        rank = next(
            (i + 1 for i, h in enumerate(hits) if is_hit(h, q["answer_pages"])),
            None,
        )
        if q.get("history"):
            follow.append(rank is not None)
        for k in recall_hits:
            if rank is not None and rank <= k:
                recall_hits[k] += 1
                stats[f"hit{k}"] += 1
        if rank:
            rr_sum += 1.0 / rank
        else:
            misses.append(q["id"])

        source = hits[0]["doc_name"][:6] if hits else "-"
        print(
            f"{q['id']:>3}  {q['type']:<8} {media:<6} {str(rank or '未中'):<6} "
            f"{source:<14} {elapsed_ms:>6.0f}ms {'OK' if rank else 'MISS'}"
        )

    # ---- 汇总 ----
    print("-" * 74)
    print(f"题目 {len(questions)} 道：{dict(Counter(q['type'] for q in questions))}")
    if follow:
        print(f"追问命中@{top_k}: {sum(follow)}/{len(follow)}")
    if answered:
        for k, v in recall_hits.items():
            if k <= top_k:
                print(f"Recall@{k}: {v}/{answered} = {v / answered:.1%}")
        print(f"有答案题被检索门槛误拒: {len(false_refusals)}/{answered}，题号 {false_refusals}")
        print(f"MRR     : {rr_sum / answered:.3f}")
    if refuse_total:
        print(f"检索阶段拒答正确率: {refuse_ok}/{refuse_total} = {refuse_ok / refuse_total:.1%}")
    print(f"平均检索耗时: {total_ms / (answered + refuse_total):.0f} ms")
    if misses:
        print(f"未命中题号: {misses}")

    # ---- 按媒介分组 ----
    if media_stats:
        print()
        print(f"{'媒介':<8} {'题数':>4} {'R@1':>7} {'R@3':>7} {'R@5':>7}")
        print("-" * 40)
        for media, s in sorted(media_stats.items()):
            total = s["answered"]
            if not total:
                continue
            print(
                f"{media:<8} {total:>4} "
                f"{s['hit1'] / total:>6.0%} {s['hit3'] / total:>6.0%} "
                f"{s['hit5'] / total:>6.0%}"
            )


if __name__ == "__main__":
    main()