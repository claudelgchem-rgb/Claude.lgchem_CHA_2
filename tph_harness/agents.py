"""SCAN / VERIFY / ASSESS / PRIOR / BRIEF 에이전트 실행 함수.

각 에이전트는 시스템 프롬프트(PRIME DIRECTIVE 포함) + 이전 단계 산출물(JSON)을
입력으로 받아, 스키마로 검증된 산출물을 반환한다. ORCH(orchestrator)가 순서대로 호출한다.
"""

from __future__ import annotations

import datetime
import json

from . import llm, prompts
from .schemas import (
    Assessment,
    EvidenceLedger,
    PriorityPlan,
    VerifyResult,
    merged_ledger_rows,
)


def _dump(model) -> str:
    return json.dumps(model.model_dump(), ensure_ascii=False, indent=2)


def run_scan(user_input: str, rejection: str = "") -> EvidenceLedger:
    today = datetime.date.today().isoformat()
    content = (
        f"[오늘 날짜] {today}\n\n"
        f"[팀 현황 입력 — 자유서술/템플릿]\n{user_input.strip()}\n"
    ) + rejection
    return llm.call_structured(prompts.SCAN_SYSTEM, content, EvidenceLedger)


def run_verify(ledger: EvidenceLedger, rejection: str = "") -> VerifyResult:
    content = (
        f"[SCAN이 산출한 Evidence Ledger]\n{_dump(ledger)}\n\n"
        "위 Ledger의 모든 fact_id를 루브릭으로 독립 판정하라."
    ) + rejection
    return llm.call_structured(prompts.VERIFY_SYSTEM, content, VerifyResult)


def run_assess(
    ledger: EvidenceLedger, verify: VerifyResult, rejection: str = ""
) -> Assessment:
    rows = merged_ledger_rows(ledger, verify)
    content = (
        f"[검증된 Evidence Ledger (VERIFY 등급 포함)]\n"
        f"{json.dumps(rows, ensure_ascii=False, indent=2)}\n\n"
        f"[VERIFY 집계] {_dump(verify.집계)}\n"
        f"[검증필요(Action Needed) fact_id] {verify.검증필요_리스트}\n\n"
        "7축 상태·병목·치명적 격차·리스크·종합진단을 도출하라."
    ) + rejection
    return llm.call_structured(prompts.ASSESS_SYSTEM, content, Assessment)


def run_prior(
    ledger: EvidenceLedger,
    verify: VerifyResult,
    assessment: Assessment,
    rejection: str = "",
) -> PriorityPlan:
    content = (
        f"[ASSESS 진단]\n{_dump(assessment)}\n\n"
        f"[검증필요(Action Needed) fact_id] {verify.검증필요_리스트}\n"
        f"[참고 — Evidence Ledger 요약]\n"
        f"{json.dumps(merged_ledger_rows(ledger, verify), ensure_ascii=False, indent=2)}\n\n"
        "지금 집중할 업무와 최적 수행 순서를 도출하라."
    ) + rejection
    return llm.call_structured(prompts.PRIOR_SYSTEM, content, PriorityPlan)


def run_brief(
    ledger: EvidenceLedger,
    verify: VerifyResult,
    assessment: Assessment,
    priority: PriorityPlan,
    rejection: str = "",
) -> str:
    content = (
        f"[Evidence Ledger + VERIFY]\n"
        f"{json.dumps(merged_ledger_rows(ledger, verify), ensure_ascii=False, indent=2)}\n\n"
        f"[신뢰도 집계] {_dump(verify.집계)}\n"
        f"[검증필요 리스트] {verify.검증필요_리스트}\n\n"
        f"[ASSESS 진단]\n{_dump(assessment)}\n\n"
        f"[PRIOR 우선순위]\n{_dump(priority)}\n\n"
        "위 전 단계 산출물을 1페이지 실행 브리핑(마크다운)으로 통합하라."
    ) + rejection
    return llm.call_text(prompts.BRIEF_SYSTEM, content)
