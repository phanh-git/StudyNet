"""Ma trận phân quyền của retrieval (plan §15.2 – điều kiện bắt buộc trước khi merge, NFR-03 leak = 0).

Chạy trên Postgres thật (docker compose) bằng user postgres, TRONG MỘT TRANSACTION rồi ROLLBACK → không để lại dữ liệu.
Bỏ qua nếu không kết nối được DB. Đổi DB bằng biến TEST_DATABASE_URL.

Kịch bản: U thuộc G1 (APPROVED) và G2 (PENDING).
  - scope ALL  → chỉ thấy chunk của G1;
  - scope GROUP=G2 → không có nhóm nào được phép;
  - xóa post trong public.posts nhưng CHƯA chạy worker → chunk của post đó không được trả về;
  - U rời G1 → truy vấn kế tiếp không còn kết quả.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.chat.permissions import approved_group_ids, scoped_groups
from app.embedding.fake_embedder import FakeEmbedder
from app.ingestion.normalizer import normalize_for_search
from app.retrieval.hybrid_search import hybrid_search, vector_literal

DB_URL = os.getenv("TEST_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/studynet_db")
TEXT = "HDFS chia file thành các chunk 64 MB và nhân bản 3 lần"


@pytest.fixture
async def conn():
    engine = create_async_engine(DB_URL)
    try:
        connection = await engine.connect()
    except Exception as error:  # noqa: BLE001
        await engine.dispose()
        pytest.skip(f"không kết nối được Postgres: {error}")
    transaction = await connection.begin()
    try:
        yield connection
    finally:
        await transaction.rollback()
        await connection.close()
        await engine.dispose()


async def _insert(conn, sql: str, **params) -> int:
    return (await conn.execute(text(sql + " RETURNING id"), params)).scalar_one()


async def _seed(conn, embedder: FakeEmbedder) -> dict:
    user = await _insert(conn, """INSERT INTO public.users (email, password, full_name, role, created_at)
                                  VALUES ('perm-test@studynet.local', 'x', 'Perm Test', 'USER', now())""")
    ids = {"user": user}
    for name in ("g1", "g2"):
        ids[name] = await _insert(conn, f"""INSERT INTO public.groups (name, description, creator_id, created_at)
                                            VALUES ('perm-{name}', 'test', {user}, now())""")
    await conn.execute(text("""
        INSERT INTO public.group_members (user_id, group_id, role, membership_status, joined_at) VALUES
        (:u, :g1, 'MEMBER', 'APPROVED', now()), (:u, :g2, 'MEMBER', 'PENDING', now())
    """), {"u": user, "g1": ids["g1"], "g2": ids["g2"]})

    vector = (await embedder.embed([TEXT]))[0]
    for key, group in (("p1", "g1"), ("p2", "g2"), ("p3", "g1")):
        post = await _insert(conn, """INSERT INTO public.posts (content, type, user_id, group_id, created_at)
                                      VALUES (:c, 'MATERIAL', :u, :g, now())""", c=TEXT, u=user, g=ids[group])
        doc = await _insert(conn, """INSERT INTO rag.documents (source_type, post_id, group_id, author_id,
                                         content_hash, status, chunk_count)
                                     VALUES ('POST', :p, :g, :u, 'h', 'INDEXED', 1)""", p=post, g=ids[group], u=user)
        await conn.execute(text("""
            INSERT INTO rag.chunks (document_id, source_type, post_id, group_id, chunk_index, content, embed_text,
                                    content_norm, token_count, embedding, embedding_model)
            VALUES (:d, 'POST', :p, :g, 0, :c, :c, :n, 20, CAST(:v AS vector), 'fake')
        """), {"d": doc, "p": post, "g": ids[group], "c": TEXT, "n": normalize_for_search(TEXT),
               "v": vector_literal(vector)})
        ids[key] = post
    return ids


async def _search(conn, embedder, user_id: int, scope_type: str, scope_group: int | None) -> set[int]:
    allowed = scoped_groups(await approved_group_ids(conn, user_id), scope_type, scope_group)
    candidates = await hybrid_search(conn, allowed_group_ids=allowed, query_vector=(await embedder.embed([TEXT]))[0],
                                     tsquery="hdfs | chunk", subject_id=None, k_vec=50, k_kw=50)
    return {c.post_id for c in candidates}


async def test_permission_matrix(conn):
    embedder = FakeEmbedder()
    ids = await _seed(conn, embedder)
    test_posts = {ids["p1"], ids["p2"], ids["p3"]}

    found = await _search(conn, embedder, ids["user"], "ALL", None) & test_posts
    assert found == {ids["p1"], ids["p3"]}, "scope ALL chỉ được thấy nhóm APPROVED"

    assert await _search(conn, embedder, ids["user"], "GROUP", ids["g2"]) == set(), "PENDING không được thấy G2"

    await conn.execute(text("DELETE FROM public.posts WHERE id = :p"), {"p": ids["p3"]})
    found = await _search(conn, embedder, ids["user"], "ALL", None) & test_posts
    assert found == {ids["p1"]}, "bài đã xóa (index chưa cập nhật) không được trả về"

    await conn.execute(text("DELETE FROM public.group_members WHERE user_id = :u AND group_id = :g"),
                       {"u": ids["user"], "g": ids["g1"]})
    assert await _search(conn, embedder, ids["user"], "ALL", None) & test_posts == set(), "rời nhóm → mất quyền ngay"
