"""ORCH — 지휘(오케스트레이터) 에이전트.

파이프라인을 순서대로 구동하고(SCAN→VERIFY→ASSESS→PRIOR→BRIEF),
각 단계 산출물이 계약(스키마+규칙)을 만족하는지 게이트에서 검사하며,
미달 시 '무엇이 왜 미달인지'를 명시해 1회 반려·재수행시킨다.
반려는 진행을 미루는 것이 아니다 — 반려 즉시 재수행을 지시해 파이프라인을 끝까지 완주시킨다.
PRIME DIRECTIVE의 실질적 집행자.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, List, Optional

from . import agents
from .prompts import REJECTION_NOTICE
from .schemas import (
    AXES,
    SCORE_WEIGHTS,
    Assessment,
    EvidenceLedger,
    GateLog,
    PipelineResult,
    PriorityPlan,
    VerifyResult,
    merged_ledger_rows,
)

ProgressCb = Callable[[str, str], None]  # (단계, 메시지)


# ── 게이트(품질 관문) 규칙 ───────────────────────────────────────────────────


def gate_scan(ledger: EvidenceLedger) -> List[str]:
    issues: List[str] = []
    if not ledger.facts:
        issues.append("Evidence Ledger가 비어 있음 — 최소 1개 이상의 행 필수")
    seen = set()
    for f in ledger.facts:
        if f.fact_id in seen:
            issues.append(f"{f.fact_id}: fact_id 중복")
        seen.add(f.fact_id)
        if not f.근거_상세.strip() and not f.미확인_사유.strip():
            issues.append(
                f"{f.fact_id}: 근거_상세·미확인_사유 둘 다 공란 (규칙 위반 — 반드시 하나는 채울 것)"
            )
        if f.유형 == "사실" and f.근거_유형 in ("구두·미출처", "추론", "없음"):
            issues.append(
                f"{f.fact_id}: 근거 없는 진술({f.근거_유형})을 '사실'로 표기 — '추정/가정'으로 낮추고 미확인_사유 기재"
            )
    covered = {f.조사축 for f in ledger.facts}
    missing_axes = [a for a in AXES if a not in covered]
    if missing_axes:
        issues.append(
            f"조사축 누락: {missing_axes} — 입력에 정보가 없으면 '미확인' 행으로라도 추가할 것"
        )
    summarized = {s.조사축 for s in ledger.축별_요약}
    if missing := [a for a in AXES if a not in summarized]:
        issues.append(f"축별_요약 누락: {missing}")
    if not ledger.자기점검:
        issues.append("[완료 자기점검] 체크리스트 누락")
    return issues


def gate_verify(verify: VerifyResult, ledger: EvidenceLedger) -> List[str]:
    issues: List[str] = []
    ledger_ids = {f.fact_id for f in ledger.facts}
    verified_ids = {v.fact_id for v in verify.verified}
    if missing := sorted(ledger_ids - verified_ids):
        issues.append(f"판정 누락 fact_id: {missing} — 모든 행을 빠짐없이 판정할 것")
    if unknown := sorted(verified_ids - ledger_ids):
        issues.append(f"Ledger에 없는 fact_id 판정: {unknown}")
    for v in verify.verified:
        if not v.VERIFY_판정근거.strip():
            issues.append(f"{v.fact_id}: VERIFY_판정근거 공란")
    # 집계는 코드로 재계산해 정합성 강제
    tally = {"상": 0, "중": 0, "하": 0}
    for v in verify.verified:
        tally[v.VERIFY_등급] += 1
    if (verify.집계.상, verify.집계.중, verify.집계.하) != (
        tally["상"], tally["중"], tally["하"],
    ):
        verify.집계.상, verify.집계.중, verify.집계.하 = (
            tally["상"], tally["중"], tally["하"],
        )  # 자동 교정(반려 사유 아님)
    # 검증필요_리스트 정합성
    flagged = {v.fact_id for v in verify.verified if v.검증필요}
    verify.검증필요_리스트 = sorted(flagged)
    return issues


def gate_assess(assessment: Assessment, verify: VerifyResult) -> List[str]:
    issues: List[str] = []
    judged = {j.조사축 for j in assessment.축상태}
    if missing := [a for a in AXES if a not in judged]:
        issues.append(f"7축 판정 누락: {missing}")
    low_ids = {v.fact_id for v in verify.verified if v.VERIFY_등급 == "하"}
    for j in assessment.축상태:
        if j.판정 != "미확인" and not j.근거_fact_ids:
            issues.append(f"{j.조사축}: 근거 fact_id 인용 누락")
        # VERIFY '하' 근거가 핵심 판단에 포함되면 ⚠️ 리스크 플래그 강제(자동 교정)
        if any(fid in low_ids for fid in j.근거_fact_ids) and not j.리스크플래그:
            j.리스크플래그 = True
            note = f"⚠️ {j.조사축} 판정: 이 판단은 미검증 정보에 의존"
            if note not in assessment.리스크_판단:
                assessment.리스크_판단.append(note)
    if not assessment.전략적_병목:
        issues.append("전략적 병목 누락 — 최소 1개")
    if len(assessment.전략적_병목) > 3:
        issues.append("전략적 병목은 1~3개로 압축할 것")
    if not assessment.종합진단.strip():
        issues.append("종합진단(한 줄 규정) 누락")
    # 근거 부착 원칙: 모든 주장(병목·격차·종합진단)에 fact_id 인용 필수
    all_ids = {f.fact_id for f in verify.verified}
    for i, c in enumerate(assessment.전략적_병목):
        if not c.근거_fact_ids:
            issues.append(f"전략적 병목 #{i + 1} '{c.내용[:20]}': 근거 fact_id 누락")
        elif bad := [x for x in c.근거_fact_ids if x not in all_ids]:
            issues.append(f"전략적 병목 #{i + 1}: 존재하지 않는 fact_id {bad}")
    for i, c in enumerate(assessment.치명적_격차):
        if not c.근거_fact_ids:
            issues.append(f"치명적 격차 #{i + 1} '{c.내용[:20]}': 근거 fact_id 누락")
        elif bad := [x for x in c.근거_fact_ids if x not in all_ids]:
            issues.append(f"치명적 격차 #{i + 1}: 존재하지 않는 fact_id {bad}")
    if not assessment.종합진단_근거_fact_ids:
        issues.append("종합진단: 근거 fact_id 누락")
    return issues


def gate_prior(priority: PriorityPlan, verify: VerifyResult) -> List[str]:
    issues: List[str] = []
    n = len(priority.순번표)
    if not (5 <= n <= 10):
        issues.append(f"업무 후보 수 {n}개 — 5~10개로 생성할 것")
    if len(priority.집중_Top3) != 3:
        issues.append(f"집중_Top3가 {len(priority.집중_Top3)}개 — 정확히 3개 선정")
    # 가중점수는 코드로 재계산해 자동 교정
    for t in priority.순번표:
        s = t.scores
        recomputed = round(
            s.전략영향 * SCORE_WEIGHTS["전략영향"]
            + s.긴급도 * SCORE_WEIGHTS["긴급도"]
            + s.리스크저감 * SCORE_WEIGHTS["리스크저감"]
            + s.실행용이성 * SCORE_WEIGHTS["실행용이성"]
            + s.가역성 * SCORE_WEIGHTS["가역성"],
            2,
        )
        t.가중점수 = recomputed
        if not t.근거_fact_ids:
            issues.append(f"업무 '{t.업무명}': 근거 fact_id 누락")
    # 순번 무결성
    order = sorted(t.순번 for t in priority.순번표)
    if order != list(range(1, n + 1)):
        issues.append(f"순번이 1..{n} 연속이 아님: {order}")
    # 의존성 우선 배치 검사: 의존 업무는 자신보다 앞 순번이어야 함
    rank = {t.업무명: t.순번 for t in priority.순번표}
    for t in priority.순번표:
        for dep in t.의존:
            if dep in rank and rank[dep] >= t.순번:
                issues.append(
                    f"의존성 위반: '{t.업무명}'(순번 {t.순번})의 선행 업무 '{dep}'(순번 {rank[dep]})가 뒤에 배치됨"
                )
    # 선검증 원칙: 검증필요 항목이 있으면 선검증 업무가 존재하고 최상위에 있어야 함
    if verify.검증필요_리스트:
        pre = [t for t in priority.순번표 if t.선검증업무]
        if not pre:
            issues.append(
                f"검증필요 항목 {verify.검증필요_리스트} 존재 — '하' 신뢰도 핵심 근거를 검증하는 선검증 업무를 최우선 순번에 삽입할 것"
            )
        elif min(t.순번 for t in pre) != 1:
            issues.append("선검증 업무가 최우선 순번(1)에 배치되지 않음")
    if "flowchart" not in priority.의존그래프 and "graph" not in priority.의존그래프:
        issues.append("의존그래프가 mermaid flowchart 형식이 아님")
    return issues


def gate_brief(brief: str, ledger: EvidenceLedger) -> List[str]:
    issues: List[str] = []
    if len(brief.strip()) < 200:
        issues.append("브리핑이 비었거나 지나치게 짧음")
    if not any(f.fact_id in brief for f in ledger.facts):
        issues.append("근거 추적 누락 — 핵심 주장에 fact_id(F-xxx)를 표기할 것")
    return issues


# ── 파이프라인 ───────────────────────────────────────────────────────────────


class Orchestrator:
    """게이트 검사·반려·완주를 보장하는 메인 루프."""

    def __init__(self, progress: Optional[ProgressCb] = None):
        self._progress = progress or (lambda stage, msg: None)
        self.gate_logs: List[GateLog] = []

    def _run_gated(self, stage: str, run_fn, gate_fn):
        """1회 반려 규칙: 미달 시 사유를 명시해 재수행, 재수행 결과는 경고와 함께 수용."""
        self._progress(stage, "수행 중")
        result = run_fn("")
        issues = gate_fn(result)
        if not issues:
            self.gate_logs.append(GateLog(단계=stage, 상태="통과"))
            self._progress(stage, "게이트 통과")
            return result

        self._progress(stage, f"게이트 반려({len(issues)}건) → 즉시 재수행")
        previous = (
            result if isinstance(result, str)
            else json.dumps(result.model_dump(), ensure_ascii=False, indent=2)
        )
        rejection = "\n\n" + REJECTION_NOTICE.format(
            reasons="\n".join(f"- {i}" for i in issues), previous=previous
        )
        result = run_fn(rejection)
        issues2 = gate_fn(result)
        if not issues2:
            self.gate_logs.append(
                GateLog(단계=stage, 상태="반려 후 재수행·통과", 상세="; ".join(issues))
            )
            self._progress(stage, "재수행 후 게이트 통과")
        else:
            # 완주 보장: 잔여 미달은 경고로 기록하고 파이프라인을 계속 진행
            self.gate_logs.append(
                GateLog(
                    단계=stage,
                    상태="반려 후 재수행·미달(경고)",
                    상세="; ".join(issues2),
                )
            )
            self._progress(stage, f"재수행 후에도 {len(issues2)}건 미달 — 경고 기록 후 진행")
        return result

    def run(self, user_input: str) -> PipelineResult:
        ledger: EvidenceLedger = self._run_gated(
            "SCAN", lambda rej: agents.run_scan(user_input, rej), gate_scan
        )
        verify: VerifyResult = self._run_gated(
            "VERIFY",
            lambda rej: agents.run_verify(ledger, rej),
            lambda v: gate_verify(v, ledger),
        )
        assessment: Assessment = self._run_gated(
            "ASSESS",
            lambda rej: agents.run_assess(ledger, verify, rej),
            lambda a: gate_assess(a, verify),
        )
        priority: PriorityPlan = self._run_gated(
            "PRIOR",
            lambda rej: agents.run_prior(ledger, verify, assessment, rej),
            lambda p: gate_prior(p, verify),
        )
        brief: str = self._run_gated(
            "BRIEF",
            lambda rej: agents.run_brief(ledger, verify, assessment, priority, rej),
            lambda b: gate_brief(b, ledger),
        )

        unknown = sum(1 for f in ledger.facts if f.유형 == "미확인")
        confidence_summary = {
            "상": verify.집계.상,
            "중": verify.집계.중,
            "하": verify.집계.하,
            "미확인": unknown,
        }
        return PipelineResult(
            evidence_ledger=ledger,
            verify=verify,
            assessment=assessment,
            priority=priority,
            brief_markdown=brief,
            gate_logs=self.gate_logs,
            confidence_summary=confidence_summary,
        )


def save_result(result: PipelineResult, out_dir: str | Path = "output") -> Path:
    """ledger.json 영속화 + 통합 결과/브리핑 저장."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ledger_rows = merged_ledger_rows(result.evidence_ledger, result.verify)
    (out / "ledger.json").write_text(
        json.dumps(ledger_rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out / "result.json").write_text(
        json.dumps(result.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out / "brief.md").write_text(result.brief_markdown, encoding="utf-8")
    return out
