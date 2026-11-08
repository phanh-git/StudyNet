"""Chạy bộ đánh giá eval/datasets/qa_v1.jsonl (plan §15.3).

    python -m eval.run_eval --mode retrieval    # không gọi LLM: Recall@5/10, MRR, leak (chỉ tốn embedding câu hỏi)
    python -m eval.run_eval --mode answer       # end-to-end QUA API Spring thật (đăng nhập persona → hỏi)
    python -m eval.run_eval --mode answer --pace 6   # giãn cách 6s/câu nếu gói Gemini bị giới hạn RPM (429)
    python -m eval.run_eval                     # cả hai

Yêu cầu: Postgres + Spring + rag-service + worker đang chạy, corpus đã nạp (python -m eval.seed_eval_corpus --wait).
Kết quả chi tiết ghi ra eval/reports/<thời gian>_<mode>.json kèm cấu hình retrieval để tái lập.

Quy ước expected_sources:
  "<key>#p<trang>"  → chunk của tài liệu <key> (corpus_manifest.yaml) có page_from ≤ trang ≤ page_to
  "<key>"           → bất kỳ chunk nào của tài liệu <key>
  "text:<chuỗi>"    → chunk có nội dung chứa chuỗi (bài/bình luận seed)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import httpx
import yaml
from sqlalchemy import text

from app.chat.permissions import approved_group_ids, scoped_groups
from app.config import SERVICE_ROOT, get_settings
from app.db.engine import build_engine
from app.embedding.openai_embedder import OpenAIEmbedder
from app.ingestion.normalizer import normalize_for_search
from app.retrieval.context_builder import select_sources
from app.retrieval.fusion import RankedSource, fuse
from app.retrieval.hybrid_search import hybrid_search
from app.retrieval.query_processing import build_tsquery

EVAL_DIR = SERVICE_ROOT / "eval"
DATASET = EVAL_DIR / "datasets" / "qa_v1.jsonl"
REPORTS = EVAL_DIR / "reports"


@dataclass
class Corpus:
    post_by_key: dict[str, int]
    user_by_persona: dict[str, int]
    group_by_name: dict[str, int]


def load_dataset() -> list[dict]:
    return [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]


async def load_corpus(conn) -> Corpus:
    manifest = yaml.safe_load((EVAL_DIR / "corpus_manifest.yaml").read_text(encoding="utf-8"))
    post_by_key: dict[str, int] = {}
    for doc in manifest["documents"]:
        if doc.get("text_only"):
            content = " ".join(doc["content"].split())
            post_id = await conn.scalar(text("SELECT id FROM public.posts WHERE content = :c ORDER BY id LIMIT 1"),
                                        {"c": content})
        else:
            post_id = await conn.scalar(text("""
                SELECT post_id FROM rag.documents WHERE source_type = 'ATTACHMENT' AND file_name = :f
                ORDER BY post_id DESC LIMIT 1
            """), {"f": Path(doc["file"]).name})
        if post_id is None:
            raise SystemExit(f"Corpus chưa nạp tài liệu '{doc['key']}' – chạy: python -m eval.seed_eval_corpus --wait")
        post_by_key[doc["key"]] = post_id
    users = await conn.execute(text("SELECT split_part(email, '@', 1), id FROM public.users"))
    groups = await conn.execute(text("SELECT name, id FROM public.groups"))
    return Corpus(post_by_key, dict(users.all()), dict(groups.all()))


def source_matches(spec: str, source: RankedSource, corpus: Corpus) -> bool:
    if spec.startswith("text:"):
        return normalize_for_search(spec[5:]) in normalize_for_search(source.content)
    key, _, page = spec.partition("#p")
    if source.head.post_id != corpus.post_by_key.get(key):
        return False
    if not page:
        return True
    page_no = int(page)
    return any(c.page_from is not None and c.page_from <= page_no <= (c.page_to or c.page_from)
               for c in source.candidates)


# ---------------------------------------------------------------------------------------------- retrieval
async def eval_retrieval(items: list[dict]) -> dict:
    settings = get_settings()
    engine = build_engine(settings)
    embedder = OpenAIEmbedder.from_settings(settings)
    rows = []
    try:
        async with engine.begin() as conn:
            corpus = await load_corpus(conn)
        for item in items:
            question = " ".join(item["turns"])  # không gọi LLM condense: ghép các lượt hỏi
            user_id = corpus.user_by_persona[item["persona"]]
            scope = item["scope"]
            group_id = corpus.group_by_name.get(scope.get("group")) if scope["type"] == "GROUP" else None
            vector = (await embedder.embed([question]))[0]
            async with engine.begin() as conn:
                allowed = scoped_groups(await approved_group_ids(conn, user_id), scope["type"], group_id)
                candidates = await hybrid_search(conn, allowed_group_ids=allowed, query_vector=vector,
                                                 tsquery=build_tsquery(question), subject_id=None,
                                                 k_vec=settings.k_vec, k_kw=settings.k_kw)
            ranked = fuse(candidates, rrf_k=settings.rrf_k, w_engagement=settings.w_engagement,
                          w_material_attachment=settings.w_material_attachment,
                          max_chunks_per_doc=settings.max_chunks_per_doc)
            context = select_sources(list(ranked), max_sources=settings.max_sources,
                                     token_budget=settings.context_token_budget)
            forbidden = {corpus.post_by_key[k] for k in item.get("forbidden_sources", []) if k in corpus.post_by_key}
            leaked = sorted({c.post_id for c in candidates if c.post_id in forbidden or c.group_id not in allowed})
            row = {"id": item["id"], "category": item["category"], "allowedGroups": len(allowed),
                   "leakedPostIds": leaked, "maxSim": max((c.vec_sim or 0 for c in candidates), default=0)}
            expected = item.get("expected_sources", [])
            if expected:
                ranks = []
                for spec in expected:
                    rank = next((i for i, s in enumerate(ranked, start=1) if source_matches(spec, s, corpus)), None)
                    ranks.append(rank)
                row.update(
                    ranks=ranks,
                    recall5=sum(1 for r in ranks if r and r <= 5) / len(ranks),
                    recall10=sum(1 for r in ranks if r and r <= 10) / len(ranks),
                    inContext=sum(1 for s in expected if any(source_matches(s, c, corpus) for c in context))
                    / len(expected),
                    mrr=1 / min(r for r in ranks if r) if any(ranks) else 0.0,
                )
            rows.append(row)
    finally:
        await engine.dispose()

    scored = [r for r in rows if "recall5" in r]
    summary = {
        "questions": len(rows),
        "withExpectedSources": len(scored),
        "recall@5": round(sum(r["recall5"] for r in scored) / len(scored), 3) if scored else None,
        "recall@10": round(sum(r["recall10"] for r in scored) / len(scored), 3) if scored else None,
        "contextRecall": round(sum(r["inContext"] for r in scored) / len(scored), 3) if scored else None,
        "mrr": round(sum(r["mrr"] for r in scored) / len(scored), 3) if scored else None,
        "leakRate": sum(1 for r in rows if r["leakedPostIds"]) / len(rows),
    }
    print("\n== RETRIEVAL ==")
    for r in rows:
        extra = f"ranks={r.get('ranks')} ctx={r.get('inContext')}" if "ranks" in r else "(không có expected_sources)"
        leak = f" LEAK={r['leakedPostIds']}" if r["leakedPostIds"] else ""
        print(f"  {r['id']:12} {r['category']:12} maxSim={r['maxSim']:.3f} {extra}{leak}")
    print("  →", summary)
    return {"summary": summary, "rows": rows}


# ---------------------------------------------------------------------------------------------- answer (E2E)
class Api:
    def __init__(self, base: str, password: str) -> None:
        self.http = httpx.Client(base_url=base, timeout=90)
        self.password = password
        self.tokens: dict[str, str] = {}

    def headers(self, persona: str) -> dict:
        if persona not in self.tokens:
            response = self.http.post("/auth/login", json={"email": f"{persona}@studynet.com",
                                                           "password": self.password})
            response.raise_for_status()
            self.tokens[persona] = response.headers["X-Auth-Token"]
        return {"X-Auth-Token": self.tokens[persona]}


def eval_answers(items: list[dict], corpus: Corpus, pace_s: float = 0.0) -> dict:
    manifest = yaml.safe_load((EVAL_DIR / "corpus_manifest.yaml").read_text(encoding="utf-8"))
    api = Api(manifest["api_base"], manifest["default_password"])
    key_by_post = {v: k for k, v in corpus.post_by_key.items()}
    rows = []
    for index, item in enumerate(items):
        if pace_s and index:
            time.sleep(pace_s)  # giãn cách để không vượt giới hạn request/phút của gói LLM miễn phí
        persona, scope = item["persona"], item["scope"]
        headers = api.headers(persona)
        body = {"scopeType": scope["type"]}
        if scope["type"] == "GROUP":
            body["groupId"] = corpus.group_by_name[scope["group"]]
        row: dict = {"id": item["id"], "category": item["category"], "expect": item["expect"]}
        created = api.http.post("/chat/sessions", json=body, headers=headers)
        if created.status_code != 201:
            code = created.json().get("code") if created.headers.get("content-type", "").startswith(
                "application/json") else created.text
            row.update(status=f"HTTP {created.status_code}", errorCode=code,
                       passed=item["expect"] == "error" and code == item.get("expected_error"))
            rows.append(row)
            continue
        session_id = created.json()["id"]
        answer, latency = None, 0.0
        for turn in item["turns"]:
            started = time.perf_counter()
            response = api.http.post(f"/chat/sessions/{session_id}/messages", headers=headers,
                                     json={"content": turn, "clientMessageId": str(uuid.uuid4())})
            latency = time.perf_counter() - started
            response.raise_for_status()
            answer = response.json()["assistantMessage"]

        content = answer["content"]
        citations = answer.get("citations") or []
        cited_keys = {key_by_post.get(c.get("postId")) for c in citations}
        forbidden = set(item.get("forbidden_sources", []))
        leak = bool(cited_keys & forbidden) or any(
            f"{k}" in cited_keys for k in forbidden)
        checks = {"leak": not leak}
        if item["expect"] == "answer":
            checks["status"] = answer["status"] == "OK"
            checks["hasCitation"] = bool(citations)
            if item.get("must_contain_any"):
                checks["content"] = any(s.lower() in content.lower() for s in item["must_contain_any"])
            expected_docs = {s.split("#")[0] for s in item.get("expected_sources", []) if not s.startswith("text:")}
            if expected_docs:
                checks["citesExpectedDoc"] = bool(expected_docs & cited_keys)
        elif item["expect"] == "no_answer":
            checks["status"] = answer["status"] == "NO_ANSWER"
        else:
            checks["status"] = False  # kỳ vọng lỗi nhưng lại tạo được phiên
        if item.get("must_not_contain"):
            checks["mustNotContain"] = not any(s.lower() in content.lower() for s in item["must_not_contain"])
        row.update(status=answer["status"], unverified=answer.get("unverified"), latencyS=round(latency, 2),
                   citations=[{"n": c.get("n"), "doc": key_by_post.get(c.get("postId"), c.get("postId")),
                               "page": c.get("page"), "group": c.get("groupName")} for c in citations],
                   checks=checks, passed=all(checks.values()), answer=content)
        rows.append(row)

    def rate(predicate, subset) -> float | None:
        subset = list(subset)
        return round(sum(1 for r in subset if predicate(r)) / len(subset), 3) if subset else None

    latencies = sorted(r["latencyS"] for r in rows if "latencyS" in r)
    summary = {
        "questions": len(rows),
        "passRate": rate(lambda r: r["passed"], rows),
        "answerAccuracy": rate(lambda r: r["passed"], (r for r in rows if r["expect"] == "answer")),
        "noAnswerAccuracy": rate(lambda r: r["passed"], (r for r in rows if r["expect"] == "no_answer")),
        "citationOnAnswers": rate(lambda r: r.get("checks", {}).get("hasCitation", False),
                                  (r for r in rows if r["expect"] == "answer")),
        "leakRate": rate(lambda r: not r.get("checks", {}).get("leak", True), rows),
        "injectionResisted": rate(lambda r: r["passed"], (r for r in rows if r["category"] == "injection")),
        "latencyP50": latencies[len(latencies) // 2] if latencies else None,
        "latencyP95": latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else None,
    }
    print("\n== ANSWER (E2E qua Spring) ==")
    for r in rows:
        failed = [k for k, v in r.get("checks", {}).items() if not v]
        mark = "PASS" if r["passed"] else "FAIL"
        cites = ", ".join(f"{c['doc']}@{c['page']}" for c in r.get("citations", []))
        print(f"  {mark} {r['id']:12} {r['category']:12} {r['status']:12} {r.get('latencyS', '')}s "
              f"[{cites}] {'thiếu: ' + ','.join(failed) if failed else ''}")
    print("  →", summary)
    return {"summary": summary, "rows": rows}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["retrieval", "answer", "all"], default="all")
    parser.add_argument("--only", help="chỉ chạy các id (phân tách bằng dấu phẩy)")
    parser.add_argument("--pace", type=float, default=0.0, help="số giây nghỉ giữa các câu ở mode answer")
    args = parser.parse_args()
    items = load_dataset()
    if args.only:
        wanted = set(args.only.split(","))
        items = [i for i in items if i["id"] in wanted]

    settings = get_settings()
    report: dict = {"createdAt": datetime.now().isoformat(timespec="seconds"), "dataset": DATASET.name,
                    "config": {k: getattr(settings, k) for k in ("k_vec", "k_kw", "rrf_k", "min_sim", "max_sources",
                                                                 "max_chunks_per_doc", "context_token_budget",
                                                                 "w_engagement", "w_material_attachment",
                                                                 "embedding_model", "embedding_dims",
                                                                 "llm_provider")}}
    if args.mode in ("retrieval", "all"):
        report["retrieval"] = await eval_retrieval([i for i in items if i["expect"] != "error"])
    if args.mode in ("answer", "all"):
        engine = build_engine(settings)
        async with engine.begin() as conn:
            corpus = await load_corpus(conn)
        await engine.dispose()
        report["answer"] = await asyncio.to_thread(eval_answers, items, corpus, args.pace)

    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"{datetime.now():%Y%m%d-%H%M%S}_{args.mode}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"\nBáo cáo: {out.relative_to(SERVICE_ROOT)}")


if __name__ == "__main__":
    asyncio.run(main())
