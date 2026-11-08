from pathlib import Path

import pytest

from app.config import SERVICE_ROOT
from app.prompts.messages import MessageCatalog
from app.prompts.registry import PromptError, PromptRegistry

PROMPTS = SERVICE_ROOT / "prompts"
VERSIONS = {"answer": "v1", "condense_question": "v1", "repair_answer": "v1"}

SAMPLE_VARS = {
    "answer": dict(today="2026-11-07", scope_label="nhóm X", question="Q?", sources="<source id='S1'>a</source>",
                   history=""),
    "condense_question": dict(history="user: a", question="b?"),
    "repair_answer": dict(question="Q?", sources="s", previous_answer="p", problems=["thiếu trích dẫn"]),
}


def test_all_prompts_load_and_render():
    registry = PromptRegistry.load(PROMPTS, VERSIONS)
    for prompt_id, variables in SAMPLE_VARS.items():
        messages = registry.get(prompt_id).render(**variables)
        assert [m.role for m in messages] == ["system", "user"]
        assert all("{{" not in m.content and "{%" not in m.content for m in messages)


def test_missing_variable_raises():
    registry = PromptRegistry.load(PROMPTS, VERSIONS)
    with pytest.raises(PromptError):
        registry.get("answer").render(question="Q?")


def test_unknown_version_fails_fast():
    with pytest.raises(PromptError):
        PromptRegistry.load(PROMPTS, {**VERSIONS, "answer": "v999"})


def test_undeclared_variable_rejected(tmp_path: Path):
    (tmp_path / "bad.v1.yaml").write_text(
        "id: bad\nversion: v1\ninput_variables: [a]\nsystem: '{{ a }}'\nuser: '{{ b }}'\n", encoding="utf-8"
    )
    with pytest.raises(PromptError, match="chưa khai báo"):
        PromptRegistry.load(tmp_path, {"bad": "v1"})


def test_message_catalog():
    catalog = MessageCatalog.load(PROMPTS / "messages")
    assert "nhóm Big Data" in catalog.render("no_answer", scope_label="nhóm Big Data")
    assert catalog.render("no_groups")
