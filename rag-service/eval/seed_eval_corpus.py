"""Nạp corpus đánh giá vào StudyNet QUA API Spring (giống người dùng thật) – plan §16.4.

    python -m eval.seed_eval_corpus            # upload các tài liệu trong eval/corpus_manifest.yaml
    python -m eval.seed_eval_corpus --wait     # ... rồi chờ worker index xong

Idempotent: bài đã có (cùng tác giả + cùng nội dung trong nhóm) thì bỏ qua.
"""

from __future__ import annotations

import argparse
import asyncio
import mimetypes
import sys
import time
from pathlib import Path

import httpx
import yaml
from sqlalchemy import text

from app.config import SERVICE_ROOT, get_settings
from app.db.engine import build_engine

REPO_ROOT = SERVICE_ROOT.parent
MANIFEST = SERVICE_ROOT / "eval" / "corpus_manifest.yaml"


class StudyNetClient:
    def __init__(self, base: str) -> None:
        self.http = httpx.Client(base_url=base, timeout=60)
        self.tokens: dict[str, str] = {}

    def login(self, email: str, password: str) -> str:
        if email not in self.tokens:
            response = self.http.post("/auth/login", json={"email": email, "password": password})
            response.raise_for_status()
            self.tokens[email] = response.headers["X-Auth-Token"]
        return self.tokens[email]

    def headers(self, email: str) -> dict:
        return {"X-Auth-Token": self.tokens[email]}

    def group_id(self, email: str, name: str) -> int:
        groups = self.http.get("/users/me/groups", headers=self.headers(email)).raise_for_status().json()
        for group in groups:
            if group["name"] == name:
                return group["id"]
        raise SystemExit(f"{email} không phải thành viên nhóm '{name}' – chạy lại Spring để seed nhóm IT")

    def existing_post(self, email: str, group_id: int, content: str) -> dict | None:
        detail = self.http.get(f"/groups/{group_id}", headers=self.headers(email)).raise_for_status().json()
        return next((p for p in detail["posts"] if (p.get("content") or "").strip() == content.strip()), None)

    def upload(self, email: str, path: Path) -> dict:
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        with path.open("rb") as handle:
            response = self.http.post("/files", headers=self.headers(email), files={"file": (path.name, handle, mime)})
        return response.raise_for_status().json()

    def create_post(self, email: str, payload: dict) -> dict:
        return self.http.post("/feed", headers=self.headers(email), json=payload).raise_for_status().json()


def seed(manifest: dict) -> list[int]:
    client = StudyNetClient(manifest["api_base"])
    post_ids: list[int] = []
    for doc in manifest["documents"]:
        email = doc["uploader"]
        client.login(email, manifest["default_password"])
        group_id = client.group_id(email, doc["group"])
        content = " ".join(doc["content"].split())
        existing = client.existing_post(email, group_id, content)
        if existing:
            print(f"= {doc['key']:10} đã có (post #{existing['id']}) – bỏ qua")
            post_ids.append(existing["id"])
            continue
        payload = {"content": content, "type": doc.get("type", "MATERIAL"), "groupId": group_id}
        if not doc.get("text_only"):
            path = REPO_ROOT / doc["file"]
            if not path.exists():
                print(f"! {doc['key']:10} thiếu file {path} – bỏ qua", file=sys.stderr)
                continue
            uploaded = client.upload(email, path)
            payload.update(fileUrl=uploaded["fileUrl"], fileName=uploaded["fileName"], fileType=uploaded["fileType"])
        post = client.create_post(email, payload)
        post_ids.append(post["id"])
        print(f"+ {doc['key']:10} post #{post['id']} bởi {email} vào '{doc['group']}'")
    return post_ids


async def wait_indexed(post_ids: list[int], timeout_s: int = 300) -> None:
    engine = build_engine(get_settings())
    deadline = time.monotonic() + timeout_s
    try:
        while True:
            async with engine.connect() as conn:
                pending = await conn.scalar(text("SELECT count(*) FROM public.rag_outbox WHERE processed_at IS NULL"))
                rows = (await conn.execute(text("""
                    SELECT post_id, source_type, status, chunk_count, file_name, coalesce(skip_reason, error) AS note
                    FROM rag.documents WHERE post_id = ANY(:ids) ORDER BY post_id, source_type
                """), {"ids": post_ids})).mappings().all()
            if pending == 0:
                for r in rows:
                    print(f"  post #{r['post_id']} {r['source_type']:10} {r['status']:8} chunks={r['chunk_count']:3} "
                          f"{r['file_name'] or ''} {r['note'] or ''}")
                return
            if time.monotonic() > deadline:
                raise SystemExit(f"Quá {timeout_s}s mà outbox vẫn còn {pending} event – worker có đang chạy không?")
            await asyncio.sleep(2)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait", action="store_true", help="chờ worker index xong")
    args = parser.parse_args()
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    post_ids = seed(manifest)
    if args.wait and post_ids:
        print("Chờ worker index…")
        asyncio.run(wait_indexed(post_ids))


if __name__ == "__main__":
    main()
