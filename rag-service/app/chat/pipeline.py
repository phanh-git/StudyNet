"""Pipeline hỏi đáp (plan §5.1–§5.2, bước ⑤–⑱).

Không giữ transaction DB trong lúc gọi LLM/embedding: 3 transaction ngắn
  tx1  session + quyền + idempotency + lưu user message + lịch sử
  ---  condense (LLM) + embed câu hỏi
  tx2  hybrid search (lọc quyền trong SQL)
  ---  answer (LLM) + repair (nếu cần)
  tx3  lưu assistant message + trace
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.chat import citations as cit
from app.chat.history import format_history
from app.chat.permissions import approved_group_ids, scoped_groups
from app.config import Settings
from app.db.repositories import chat_repo
from app.embedding.base import Embedder
from app.llm.base import LLMResult
from app.llm.errors import ProviderError, ProviderSafetyBlockedError
from app.llm.resilient import ResilientLLM
from app.prompts.messages import MessageCatalog
from app.prompts.registry import PromptRegistry
from app.retrieval.context_builder import build_context, select_sources
from app.retrieval.fusion import RankedSource, fuse, has_enough_relevance
from app.retrieval.hybrid_search import Candidate, hybrid_search
from app.retrieval.query_processing import build_tsquery, keyword_terms
from app.schemas.chat import AnswerIn, AnswerOut, message_out

log = logging.getLogger("rag.chat")
TZ = ZoneInfo("Asia/Ho_Chi_Minh")


class ChatError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass
class _Outcome:
    content: str
    status: str                                   # OK | NO_ANSWER | SOURCES_ONLY | ERROR
    citations: list[dict] = field(default_factory=list)
    unverified: bool = False
    suggest_post_question: bool = False
    error_code: str | None = None
    llm: LLMResult | None = None
    attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    prompt_version: str | None = None


class ChatPipeline:
    def __init__(self, *, settings: Settings, engine: AsyncEngine, llm: ResilientLLM, embedder: Embedder,
                 prompts: PromptRegistry, messages: MessageCatalog) -> None:
        self.settings = settings
        self.engine = engine
        self.llm = llm
        self.embedder = embedder
        self.prompts = prompts
        self.messages = messages

    # ------------------------------------------------------------------ entry
    async def answer(self, request: AnswerIn, request_id: str) -> AnswerOut:
        started = time.perf_counter()
        latency: dict[str, int] = {}
        question = request.content.strip()
        if not question or len(question) > self.settings.max_question_chars:
            raise ChatError(400, "INVALID_INPUT", f"Câu hỏi phải từ 1 đến {self.settings.max_question_chars} ký tự.")

        # ---- tx1 -----------------------------------------------------------------
        async with self.engine.begin() as conn:
            session = await chat_repo.get_session(conn, request.session_id, request.user_id)
            if session is None:
                raise ChatError(404, "SESSION_NOT_FOUND", "Không tìm thấy phiên chat.")
            approved = await approved_group_ids(conn, request.user_id)
            allowed = scoped_groups(approved, session["scope_type"], session["scope_group_id"])
            if session["scope_type"] == "GROUP" and not allowed:
                raise ChatError(403, "NOT_GROUP_MEMBER", "Bạn không còn là thành viên của nhóm này.")

            user_message = await chat_repo.find_by_client_id(conn, session["id"], request.client_message_id)
            if user_message is not None:
                reply = await chat_repo.find_reply(conn, user_message["id"])
                # Thử lại sau ERROR/SOURCES_ONLY (LLM lỗi) → sinh lại; các trạng thái khác → trả kết quả cũ.
                if reply is not None and reply["status"] not in ("ERROR", "SOURCES_ONLY"):
                    log.info("clientMessageId trùng → trả lại kết quả cũ (message #%s)", reply["id"])
                    return AnswerOut(user_message=message_out(user_message), assistant_message=message_out(reply))
            else:
                try:
                    async with conn.begin_nested():
                        user_message = await chat_repo.insert_message(
                            conn, session_id=session["id"], role="user", client_message_id=request.client_message_id,
                            content=question, status="OK",
                            subject_filter_id=request.subject_id if session["scope_type"] == "ALL" else None,
                        )
                except IntegrityError:  # gửi trùng đồng thời
                    user_message = await chat_repo.find_by_client_id(conn, session["id"], request.client_message_id)
            history_rows = await chat_repo.recent_history(conn, session["id"], before_id=user_message["id"],
                                                          turns=self.settings.history_turns)

        scope_label = self._scope_label(session)
        subject_id = request.subject_id if session["scope_type"] == "ALL" else None

        if not allowed:  # scope ALL nhưng chưa tham gia nhóm nào (luồng B1) – không gọi LLM
            outcome = _Outcome(content=self.messages.render("no_groups"), status="NO_ANSWER")
            return await self._persist(session, user_message, outcome, request_id, latency, started, [], None, None)

        # ---- condense + embed ------------------------------------------------------
        history = format_history(history_rows)
        standalone = question
        if history_rows:
            t = time.perf_counter()
            standalone = await self._condense(history, question)
            latency["condense"] = _ms(t)

        t = time.perf_counter()
        query_vector: list[float] | None
        try:
            query_vector = (await self.embedder.embed([standalone]))[0]
        except ProviderError as error:  # degrade: chỉ dùng keyword search (plan §5.2 bước ⑪)
            log.warning("Embed câu hỏi lỗi, chỉ dùng keyword search: %s", error)
            query_vector = None
        latency["embed"] = _ms(t)

        # ---- tx2: retrieval ----------------------------------------------------------
        t = time.perf_counter()
        async with self.engine.begin() as conn:
            candidates = await hybrid_search(
                conn, allowed_group_ids=allowed, query_vector=query_vector, tsquery=build_tsquery(standalone),
                subject_id=subject_id, k_vec=self.settings.k_vec, k_kw=self.settings.k_kw,
            )
        latency["search"] = _ms(t)

        ranked = fuse(candidates, rrf_k=self.settings.rrf_k, w_engagement=self.settings.w_engagement,
                      w_material_attachment=self.settings.w_material_attachment,
                      max_chunks_per_doc=self.settings.max_chunks_per_doc)
        if not ranked or not has_enough_relevance(candidates, self.settings.min_sim):
            outcome = _Outcome(content=self.messages.render("no_answer", scope_label=scope_label),
                               status="NO_ANSWER", suggest_post_question=True)
            return await self._persist(session, user_message, outcome, request_id, latency, started, candidates,
                                       [], standalone)

        sources = select_sources(ranked, max_sources=self.settings.max_sources,
                                 token_budget=self.settings.context_token_budget)

        # ---- answer (LLM) -------------------------------------------------------------
        t = time.perf_counter()
        outcome = await self._generate(question=standalone, sources=sources, history=history,
                                       scope_label=scope_label)
        latency["llm"] = _ms(t)
        return await self._persist(session, user_message, outcome, request_id, latency, started, candidates,
                                   sources, standalone)

    # ------------------------------------------------------------------ steps
    def _scope_label(self, session: dict) -> str:
        if session["scope_type"] == "GROUP":
            return f"nhóm {session.get('group_name') or ''}".strip()
        return "các nhóm bạn đã tham gia"

    async def _condense(self, history: str, question: str) -> str:
        prompt = self.prompts.get("condense_question", self.llm.provider)
        try:
            result = await self.llm.generate(
                prompt.render(history=history, question=question),
                prompt.generation_params(timeout_s=self.settings.condense_timeout_s),
            )
        except ProviderError as error:
            log.warning("condense lỗi → dùng câu hỏi gốc: %s", error)
            return question
        parsed = _loose_json(result.text)
        standalone = parsed.get("standalone_question") if isinstance(parsed, dict) else None
        if isinstance(standalone, str) and standalone.strip():
            return standalone.strip()[: self.settings.max_question_chars]
        log.warning("condense trả về không đúng JSON → dùng câu hỏi gốc: %r", result.text[:200])
        return question

    async def _generate(self, *, question: str, sources: list[RankedSource], history: str,
                        scope_label: str) -> _Outcome:
        prompt = self.prompts.get("answer", self.llm.provider)
        context = build_context(sources)
        focus = keyword_terms(question)
        messages = prompt.render(today=datetime.now(TZ).strftime("%Y-%m-%d"), scope_label=scope_label,
                                 question=question, sources=context, history=history)
        if self.settings.log_prompts:
            log.info("PROMPT answer:\n%s", "\n---\n".join(m.content for m in messages))
        try:
            params = prompt.generation_params(timeout_s=self.settings.answer_timeout_s)
            result = await self.llm.generate(messages, params)
        except ProviderSafetyBlockedError:
            return _Outcome(content=self.messages.render("safety_blocked"), status="ERROR",
                            error_code="SAFETY_BLOCKED", prompt_version=prompt.version)
        except ProviderError as error:
            log.error("LLM lỗi sau khi retry → SOURCES_ONLY: %s", error)
            return _Outcome(content=self.messages.render("sources_only"), status="SOURCES_ONLY",
                            citations=cit.sources_only_citations(sources, focus_terms=focus),
                            error_code="LLM_UNAVAILABLE",
                            prompt_version=prompt.version)

        processed = cit.process_answer(result.text, sources, focus)
        outcome = _Outcome(content=processed.text, status="OK", citations=processed.citations, llm=result,
                           attempts=result.attempts, input_tokens=result.input_tokens or 0,
                           output_tokens=result.output_tokens or 0, prompt_version=prompt.version)

        if processed.no_answer:
            outcome.status = "NO_ANSWER"
            outcome.suggest_post_question = True
            if not outcome.content:
                outcome.content = self.messages.render("no_answer", scope_label=scope_label)
            return outcome

        if cit.PROBLEM_NO_CITATIONS in processed.problems:
            repaired = await self._repair(question=question, context=context, previous=result.text,
                                          problems=processed.problems, sources=sources, outcome=outcome,
                                          focus=focus)
            if repaired is not None:
                processed = repaired
                outcome.content, outcome.citations = repaired.text, repaired.citations
                if repaired.no_answer:
                    outcome.status, outcome.suggest_post_question = "NO_ANSWER", True
                    outcome.content = repaired.text or self.messages.render("no_answer", scope_label=scope_label)
                    return outcome
            if not outcome.citations:
                outcome.unverified = True
        if not outcome.content:
            outcome.content = self.messages.render("llm_unavailable")
            outcome.status, outcome.error_code = "ERROR", "EMPTY_OUTPUT"
        return outcome

    async def _repair(self, *, question: str, context: str, previous: str, problems: list[str],
                      sources: list[RankedSource], outcome: _Outcome,
                      focus: list[str]) -> cit.ProcessedAnswer | None:
        prompt = self.prompts.get("repair_answer", self.llm.provider)
        try:
            result = await self.llm.generate(
                prompt.render(question=question, sources=context, previous_answer=previous, problems=problems),
                prompt.generation_params(timeout_s=self.settings.answer_timeout_s),
            )
        except ProviderError as error:
            log.warning("repair lỗi → giữ câu trả lời cũ (unverified): %s", error)
            return None
        outcome.attempts += result.attempts
        outcome.input_tokens += result.input_tokens or 0
        outcome.output_tokens += result.output_tokens or 0
        repaired = cit.process_answer(result.text, sources, focus)
        return repaired if repaired.text else None

    async def _persist(self, session: dict, user_message: dict, outcome: _Outcome, request_id: str,
                       latency: dict[str, int], started: float, candidates: list[Candidate],
                       sources: list[RankedSource] | None, standalone: str | None) -> AnswerOut:
        latency["total"] = _ms(started)
        used = {c.chunk_id: s.sid for s in (sources or []) for c in s.candidates}
        retrieved = [
            {"chunkId": c.chunk_id, "postId": c.post_id, "groupId": c.group_id, "sourceType": c.source_type,
             "vecRank": c.vec_rank, "vecSim": round(c.vec_sim, 4) if c.vec_sim is not None else None,
             "kwRank": c.kw_rank, "kwScore": round(c.kw_score, 4) if c.kw_score is not None else None,
             "rrf": round(c.rrf, 5), "final": round(c.final, 5), "usedAs": used.get(c.chunk_id)}
            for c in sorted(candidates, key=lambda c: -c.final)
        ]
        async with self.engine.begin() as conn:
            if standalone and standalone != user_message["content"]:
                await chat_repo.update_standalone(conn, user_message["id"], standalone)
            assistant = await chat_repo.insert_message(
                conn, session_id=session["id"], role="assistant", reply_to_id=user_message["id"],
                content=outcome.content, status=outcome.status, citations=outcome.citations,
                unverified=outcome.unverified, suggest_post_question=outcome.suggest_post_question,
                error_code=outcome.error_code,
            )
            await chat_repo.insert_trace(
                conn, message_id=assistant["id"], request_id=request_id, retrieved=retrieved,
                prompt_id="answer" if outcome.llm or outcome.prompt_version else None,
                prompt_version=outcome.prompt_version,
                llm_provider=outcome.llm.provider if outcome.llm else None,
                llm_model=outcome.llm.model if outcome.llm else None,
                attempts=outcome.attempts or None, input_tokens=outcome.input_tokens or None,
                output_tokens=outcome.output_tokens or None, latency_ms=latency,
            )
            await chat_repo.touch_session(conn, session["id"], user_message["content"][:60])
        log.info("answer session=%s status=%s citations=%d latency=%s", session["id"], outcome.status,
                 len(outcome.citations), latency)
        return AnswerOut(user_message=message_out(user_message), assistant_message=message_out(assistant))


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def _loose_json(raw: str) -> object:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                return None
    return None
