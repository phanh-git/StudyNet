"""Nạp prompt từ file YAML + Jinja2 (§9.1). Không hard-code prompt trong code.

Quy ước file: `prompts/<id>.<version>.yaml` hoặc `prompts/<id>.<version>.<provider>.yaml`
(bản riêng cho provider được ưu tiên nếu tồn tại).

Lúc khởi động, registry kiểm tra:
  - các field bắt buộc;
  - mọi biến dùng trong template đều được khai báo trong `input_variables`;
  - version được cấu hình cho từng prompt có tồn tại.
Sai → ném `PromptError` (fail fast).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, StrictUndefined, meta

from app.llm.base import ChatMessage, GenerationParams

log = logging.getLogger(__name__)

_JINJA = Environment(
    undefined=StrictUndefined,
    autoescape=False,          # không phải HTML; nội dung nguồn được escape ở context_builder
    keep_trailing_newline=False,
    trim_blocks=True,
    lstrip_blocks=True,
)

_REQUIRED_FIELDS = ("id", "version", "system", "user", "input_variables")


class PromptError(Exception):
    pass


@dataclass(frozen=True)
class PromptTemplate:
    id: str
    version: str
    provider: str | None
    description: str
    params: dict[str, Any]
    input_variables: tuple[str, ...]
    system: str
    user: str
    source_path: Path
    _compiled: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def generation_params(self, *, timeout_s: float) -> GenerationParams:
        return GenerationParams(timeout_s=timeout_s, **self.params)

    def render(self, **variables: Any) -> list[ChatMessage]:
        missing = set(self.input_variables) - set(variables)
        if missing:
            raise PromptError(f"Prompt {self.key}: thiếu biến {sorted(missing)}")
        return [
            ChatMessage(role="system", content=self._compiled["system"].render(**variables).strip()),
            ChatMessage(role="user", content=self._compiled["user"].render(**variables).strip()),
        ]

    @property
    def key(self) -> str:
        return f"{self.id}.{self.version}" + (f".{self.provider}" if self.provider else "")


def _load_file(path: Path) -> PromptTemplate:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    missing = [f for f in _REQUIRED_FIELDS if f not in data]
    if missing:
        raise PromptError(f"{path.name}: thiếu field {missing}")

    declared = tuple(data["input_variables"])
    compiled = {}
    used: set[str] = set()
    for part in ("system", "user"):
        source = data[part]
        used |= meta.find_undeclared_variables(_JINJA.parse(source))
        compiled[part] = _JINJA.from_string(source)

    undeclared = used - set(declared)
    if undeclared:
        raise PromptError(f"{path.name}: template dùng biến chưa khai báo {sorted(undeclared)}")
    unused = set(declared) - used
    if unused:
        log.warning("%s: biến khai báo nhưng không dùng %s", path.name, sorted(unused))

    params = dict(data.get("params") or {})
    unknown = set(params) - {"temperature", "max_output_tokens", "json_mode"}
    if unknown:
        raise PromptError(f"{path.name}: params không hỗ trợ {sorted(unknown)}")

    template = PromptTemplate(
        id=data["id"],
        version=data["version"],
        provider=data.get("provider"),
        description=data.get("description", ""),
        params=params,
        input_variables=declared,
        system=data["system"],
        user=data["user"],
        source_path=path,
        _compiled=compiled,
    )
    if path.stem != template.key:
        raise PromptError(f"{path.name}: tên file phải là '{template.key}.yaml'")
    return template


class PromptRegistry:
    def __init__(self, templates: list[PromptTemplate], versions: dict[str, str]) -> None:
        self._by_key = {t.key: t for t in templates}
        self._versions = dict(versions)
        for prompt_id, version in self._versions.items():
            if f"{prompt_id}.{version}" not in self._by_key:
                raise PromptError(f"Không tìm thấy prompt '{prompt_id}' version '{version}'")

    @classmethod
    def load(cls, directory: Path, versions: dict[str, str]) -> PromptRegistry:
        if not directory.is_dir():
            raise PromptError(f"Không thấy thư mục prompt: {directory}")
        templates = [_load_file(p) for p in sorted(directory.glob("*.yaml"))]
        return cls(templates, versions)

    def get(self, prompt_id: str, provider: str | None = None) -> PromptTemplate:
        version = self._versions.get(prompt_id)
        if version is None:
            raise PromptError(f"Chưa cấu hình version cho prompt '{prompt_id}'")
        if provider and (specific := self._by_key.get(f"{prompt_id}.{version}.{provider}")):
            return specific
        return self._by_key[f"{prompt_id}.{version}"]

    def keys(self) -> list[str]:
        return sorted(self._by_key)
