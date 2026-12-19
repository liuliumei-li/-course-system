"""仅在演示课程运行，最多调用十次当前配置的模型，不保存会话。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.api.routes.chat import _model_refused
from app.services.rag.chain import generate_answer
from app.services.rag.retriever import retrieve, lacks_evidence


def main():
    if "--use-model" not in sys.argv:
        raise SystemExit("请在演示库中加 --use-model 运行，会将检索片段交给当前配置的模型。")
    questions = json.loads((ROOT / "eval/extended.json").read_text(encoding="utf8"))
    for item in questions:
        if item["type"] != "insufficient":
            continue
        text = item["question"]
        hits = retrieve(text, item["course_id"], 5, mode="hybrid", rerank=True, rewrite=False)
        if lacks_evidence(hits):
            result = "检索拦截"
        else:
            answer = generate_answer(text, hits)
            result = "模型拒答" if _model_refused(answer) else "需人工核对"
        print(item["id"], result)


if __name__ == "__main__":
    main()
