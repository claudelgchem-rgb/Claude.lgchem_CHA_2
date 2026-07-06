"""Claude API 호출 래퍼.

- 모델: claude-opus-4-8 (adaptive thinking)
- 구조화 출력: client.messages.parse + pydantic (스키마 검증 자동)
- TPH_MOCK=1 환경변수 설정 시 API 호출 없이 목(mock) 데이터로 동작
  (파이프라인/게이트/UI 스모크 테스트용)
"""

from __future__ import annotations

import os
from typing import Type, TypeVar

from pydantic import BaseModel

MODEL = "claude-opus-4-8"
MAX_TOKENS = 16000

T = TypeVar("T", bound=BaseModel)

_client = None


def _get_client():
    global _client
    if _client is None:
        import anthropic

        _client = anthropic.Anthropic()
    return _client


def mock_enabled() -> bool:
    return os.environ.get("TPH_MOCK", "").strip() in ("1", "true", "yes")


def call_structured(system: str, user_content: str, output_model: Type[T]) -> T:
    """구조화 출력 호출 — pydantic 모델로 검증된 객체를 반환한다."""
    if mock_enabled():
        from . import mock

        return mock.structured(output_model)

    response = _get_client().messages.parse(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        thinking={"type": "adaptive"},
        system=system,
        messages=[{"role": "user", "content": user_content}],
        output_format=output_model,
    )
    parsed = response.parsed_output
    if parsed is None:
        raise RuntimeError(
            f"구조화 출력 파싱 실패 (stop_reason={response.stop_reason})"
        )
    return parsed


def call_text(system: str, user_content: str) -> str:
    """자유 텍스트(마크다운) 출력 호출."""
    if mock_enabled():
        from . import mock

        return mock.brief_markdown()

    response = _get_client().messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        thinking={"type": "adaptive"},
        system=system,
        messages=[{"role": "user", "content": user_content}],
    )
    return "".join(b.text for b in response.content if b.type == "text").strip()
