"""Câu trả lời dựng sẵn, KHÔNG gọi LLM (không có nhóm, NO_ANSWER do ngưỡng, lỗi...).

Mỗi file `prompts/messages/<name>.yaml` có field `text` (Jinja2) và tùy chọn `input_variables`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, StrictUndefined, Template

from app.prompts.registry import PromptError

_JINJA = Environment(undefined=StrictUndefined, autoescape=False, trim_blocks=True, lstrip_blocks=True)


class MessageCatalog:
    def __init__(self, templates: dict[str, Template]) -> None:
        self._templates = templates

    @classmethod
    def load(cls, directory: Path) -> MessageCatalog:
        templates: dict[str, Template] = {}
        for path in sorted(directory.glob("*.yaml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if "text" not in data:
                raise PromptError(f"messages/{path.name}: thiếu field 'text'")
            templates[path.stem] = _JINJA.from_string(data["text"])
        return cls(templates)

    def render(self, name: str, **variables: Any) -> str:
        if name not in self._templates:
            raise PromptError(f"Không có message '{name}'")
        return self._templates[name].render(**variables).strip()

    def names(self) -> list[str]:
        return sorted(self._templates)
