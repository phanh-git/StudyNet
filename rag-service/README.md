# rag-service – Trợ lý học tập (RAG) của StudyNet

Service Python (FastAPI) trả lời câu hỏi dựa trên bài viết, bình luận và tài liệu mà thành viên đã chia sẻ trong
nhóm, kèm trích dẫn nguồn. Thiết kế & trạng thái: [docs/chatbot/PLAN_chatbot_rag.md](../docs/chatbot/PLAN_chatbot_rag.md).

```
Frontend ──X-Auth-Token──> Spring :8080 /api/chat/** ──X-Internal-Token──> rag-service :8001 (127.0.0.1)
                                │ FeedService ghi public.rag_outbox                     │
                                ▼                                                      ▼
                   PostgreSQL + pgvector (docker) <── rag-worker: outbox → trích xuất → chunk → embed
```

- **Phân quyền**: rag-service tự tính nhóm `APPROVED` của user ở mỗi request và lọc ngay trong SQL; nội dung đã
  xóa không bao giờ được trả về (JOIN `public.posts/comments`).
- **Embedding**: OpenAI `text-embedding-3-large` (1536 chiều). **LLM**: Gemini (đổi sang DeepSeek bằng `LLM_PROVIDER`).
- **Prompt**: `prompts/*.yaml` (Jinja2, có version) – không viết prompt trong code.

## 1. Cài đặt lần đầu

```bash
# PostgreSQL + pgvector (tạo role rag_service, schema rag, bảng rag_outbox)
docker compose up -d                       # tại thư mục gốc repo; tắt Postgres cài trên WSL nếu đang chạy (trùng cổng 5432)

cd rag-service
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env                       # điền OPENAI_API_KEY, GEMINI_API_KEY, GEMINI_MODEL, INTERNAL_TOKEN
.venv/bin/alembic upgrade head             # tạo bảng schema rag

# Spring đọc token nội bộ từ backend/.env.local.properties (gitignore) – phải trùng INTERNAL_TOKEN ở trên
echo "studynet.rag.internal-token=$(grep '^INTERNAL_TOKEN=' .env | cut -d= -f2)" > ../backend/.env.local.properties

.venv/bin/python -m scripts.check_providers   # kiểm tra key OpenAI + Gemini
```

## 2. Chạy (4 tiến trình, mỗi lệnh một terminal)

```bash
cd backend && ./mvnw spring-boot:run                                          # Spring :8080 (tự seed dữ liệu + 3 nhóm IT)
cd rag-service && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8001 # API trợ lý
cd rag-service && .venv/bin/python -m app.ingestion.worker                    # worker đồng bộ chỉ mục
cd frontend && npm run dev                                                    # http://localhost:5173
```

Lần đầu: đưa dữ liệu seed vào chỉ mục và nạp tài liệu mẫu (upload qua API thật như người dùng):

```bash
cd rag-service
.venv/bin/python -m scripts.backfill               # bài/bình luận seed → outbox (worker sẽ index)
.venv/bin/python -m eval.seed_eval_corpus --wait   # upload 3 PDF trong ../Tailieu vào 3 nhóm IT rồi chờ index
```

Thử nhanh: đăng nhập `long@studynet.com` / `12345678` → Nhóm **Big Data** → **Hỏi trợ lý học tập** →
"Theo slide HDFS thì file được chia thành chunk kích thước bao nhiêu?". Đăng nhập `an@studynet.com` (không thuộc
Big Data) hỏi cùng câu từ Feed → trợ lý trả lời không tìm thấy, không lộ tài liệu.

Tài khoản seed hữu ích (mật khẩu `12345678`):

| Email | Software Engineering | Machine Learning | Big Data |
|---|---|---|---|
| long@ | admin | – | thành viên |
| an@ | thành viên | thành viên | – |
| tung@ | – | admin | thành viên |
| phuc@ | thành viên | – | admin |
| khoa@ | – | thành viên | – |
| binh@ | – | **PENDING** | – |

## 3. Kiểm thử

```bash
cd rag-service
.venv/bin/pytest -q                          # unit + integration (integration cần docker compose; rollback, không để lại dữ liệu)
.venv/bin/ruff check app scripts tests eval

.venv/bin/python -m eval.run_eval --mode retrieval          # Recall@k, MRR, leak (không gọi LLM)
.venv/bin/python -m eval.run_eval --mode answer --pace 5    # E2E qua Spring: 22 câu (đúng/no-answer/quyền/injection)

cd ../frontend
npx playwright install --with-deps chromium   # lần đầu
npm run test:e2e                              # 5 kịch bản UI, ảnh chụp ở e2e/screenshots/
```

Báo cáo eval: `eval/reports/<thời gian>_<mode>.json`. Thử trích xuất một tài liệu mà không index:
`.venv/bin/python -m scripts.inspect_extraction ../Tailieu` (kết quả ở `eval/corpus/extracted/`).

## 4. Vận hành

| Việc | Lệnh |
|---|---|
| Đổi LLM sang DeepSeek | `LLM_PROVIDER=deepseek` + `DEEPSEEK_API_KEY` trong `.env`, restart API (không cần reindex) |
| Index lại tài liệu lỗi | `python -m scripts.reindex --failed` |
| Ép index lại toàn bộ (vd đổi model embedding) | `python -m scripts.reindex --all --force` |
| Xem tình trạng | `curl -H "X-Internal-Token: …" localhost:8001/internal/health` (`?deep=true` gọi thử provider) |
| Làm lại DB từ đầu | `docker compose down -v && docker compose up -d && alembic upgrade head`, chạy lại Spring + backfill |

## 5. Sự cố thường gặp

| Triệu chứng | Nguyên nhân / cách xử lý |
|---|---|
| FE: "Trợ lý đang tạm thời gián đoạn" | rag-service chưa chạy, hoặc token trong `backend/.env.local.properties` ≠ `INTERNAL_TOKEN` |
| Câu trả lời "Trợ lý tạm thời không tạo được câu trả lời…" (SOURCES_ONLY) | LLM lỗi sau khi retry – thường là 429 vượt quota Gemini; xem log rag-service, chờ rồi bấm "Thử lại" |
| Tài liệu mới không được trả lời | worker chưa chạy (`public.rag_outbox` còn event `processed_at IS NULL`) hoặc file định dạng chưa hỗ trợ / ảnh / PDF scan (`rag.documents.status = SKIPPED`) |
| `alembic upgrade` báo thiếu pgvector | chưa chạy `docker compose up -d` (image pgvector) |

## 6. Cấu trúc

```
app/
  api/            routes FastAPI (/internal/*), xác thực X-Internal-Token
  chat/           pipeline hỏi đáp, citations, permissions, history
  retrieval/      hybrid_search (SQL), fusion (RRF), context_builder, query_processing
  ingestion/      worker outbox, handlers, indexer, chunker, loaders, extractors/
  llm/            base, gemini_client, openai_compat (DeepSeek), resilient (retry/fallback), errors
  embedding/      openai_embedder, fake_embedder
  prompts/        registry (YAML + Jinja2), messages
  db/             engine, models_rag, tables_public, repositories/
prompts/          answer.v1, condense_question.v1, repair_answer.v1, messages/*
alembic/          migration schema rag
scripts/          check_providers, backfill, reindex, inspect_extraction
eval/             corpus_manifest.yaml, datasets/qa_v1.jsonl, seed_eval_corpus.py, run_eval.py, reports/
tests/            unit + integration/test_permission_matrix.py
```
