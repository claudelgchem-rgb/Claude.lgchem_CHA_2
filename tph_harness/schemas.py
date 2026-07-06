"""에이전트 간 데이터 계약(Data Contract) — pydantic 스키마.

모든 에이전트 산출물은 이 스키마를 만족해야 하며,
ORCH가 게이트(품질 관문)에서 스키마 검증에 사용한다.
"""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

# ── 공통 타입 ────────────────────────────────────────────────────────────────

Axis = Literal[
    "기술수준", "양산수준", "고객확보", "IP_FTO", "규제인증", "자원실행력", "경쟁포지션"
]
AXES: tuple[str, ...] = (
    "기술수준", "양산수준", "고객확보", "IP_FTO", "규제인증", "자원실행력", "경쟁포지션"
)

FactType = Literal["사실", "추정", "가정", "미확인"]
EvidenceType = Literal["1차자료", "2차자료", "구두·미출처", "추론", "없음"]
Confidence = Literal["상", "중", "하"]
AxisState = Literal["충분", "부분", "미흡", "미확인"]

# PRIOR 가중 다기준 스코어링 기본 가중치
SCORE_WEIGHTS: dict[str, float] = {
    "전략영향": 0.30,
    "긴급도": 0.20,
    "리스크저감": 0.20,
    "실행용이성": 0.15,
    "가역성": 0.15,
}


# ── SCAN: Evidence Ledger ───────────────────────────────────────────────────


class EvidenceFact(BaseModel):
    """Evidence Ledger 한 행 — 근거 명문화 UI의 기본 단위."""

    fact_id: str = Field(description="고유 ID, F-001 형식")
    조사축: Axis
    사실_진술: str = Field(description="한 문장, 정량 우선")
    유형: FactType
    근거_유형: EvidenceType
    근거_상세: str = Field(
        default="", description="출처명·문서·날짜·화자 등 검증 가능한 식별정보. 없으면 빈 문자열"
    )
    수집일: str = Field(description="YYYY-MM-DD")
    SCAN_자체신뢰도: Confidence
    미확인_사유: str = Field(
        default="", description="근거_상세가 비었을 때 왜 확인 못 했는지. 근거가 있으면 빈 문자열"
    )


class AxisSummary(BaseModel):
    조사축: Axis
    요약: str = Field(description="해당 축 3줄 이내 요약")


class EvidenceLedger(BaseModel):
    """SCAN 산출물."""

    facts: List[EvidenceFact]
    축별_요약: List[AxisSummary]
    미확인_항목: List[str] = Field(description="입력에 없지만 판단에 필수인 미확인 항목 목록")
    자기점검: List[str] = Field(description="[완료 자기점검] 체크리스트")


# ── VERIFY ──────────────────────────────────────────────────────────────────


class VerifiedFact(BaseModel):
    fact_id: str
    VERIFY_등급: Confidence
    VERIFY_판정근거: str = Field(description="판정근거 1줄")
    불일치: bool = Field(description="SCAN 자체신뢰도와 다르면 True")
    불일치_사유: str = Field(default="")
    검증필요: bool = Field(
        description="'하' 등급이면서 후속 판단의 핵심 근거가 될 가능성이 높으면 True"
    )


class ConfidenceTally(BaseModel):
    상: int
    중: int
    하: int


class VerifyResult(BaseModel):
    """VERIFY 산출물 — Ledger에 등급/판정근거 컬럼을 추가한 결과."""

    verified: List[VerifiedFact]
    집계: ConfidenceTally
    검증필요_리스트: List[str] = Field(description="Action Needed로 태깅된 fact_id 목록")
    자기점검: List[str]


# ── ASSESS ──────────────────────────────────────────────────────────────────


class AxisJudgement(BaseModel):
    조사축: Axis
    판정: AxisState
    근거_fact_ids: List[str]
    판정_사유: str
    리스크플래그: bool = Field(
        description="근거에 VERIFY '하' 등급 사실이 포함되면 True (⚠️ 이 판단은 미검증 정보에 의존)"
    )


class Claim(BaseModel):
    """근거(reference)가 부착된 주장 — 병목/격차 등. 근거 없는 주장은 허용하지 않는다."""

    내용: str
    근거_fact_ids: List[str] = Field(description="이 주장을 뒷받침하는 fact_id 1개 이상 (필수)")


class Assessment(BaseModel):
    """ASSESS 산출물. 모든 주장(병목·격차·종합진단)에 근거 fact_id를 부착한다."""

    축상태: List[AxisJudgement]
    전략적_병목: List[Claim] = Field(description="다음 단계 진전을 막는 결정적 제약 1~3개 (각 근거 fact_id 필수)")
    치명적_격차: List[Claim] = Field(description="방치 시 사업이 무산되는 요소 (각 근거 fact_id 필수)")
    리스크_판단: List[str] = Field(description="⚠️ 미검증 정보 의존 판단 목록")
    종합진단: str = Field(description="팀의 상업화 단계 한 줄 규정")
    종합진단_근거_fact_ids: List[str] = Field(description="종합진단을 뒷받침하는 fact_id (필수)")
    자기점검: List[str]


# ── PRIOR ───────────────────────────────────────────────────────────────────


class TaskScores(BaseModel):
    전략영향: int = Field(ge=1, le=5)
    긴급도: int = Field(ge=1, le=5)
    리스크저감: int = Field(ge=1, le=5)
    실행용이성: int = Field(ge=1, le=5)
    가역성: int = Field(ge=1, le=5, description="되돌리기 어려운 결정일수록 높은 점수(선행 검증 필요)")


class TaskCandidate(BaseModel):
    순번: int
    업무명: str
    목표: str
    산출물: str
    예상소요: str
    선행조건: str = Field(default="")
    담당: str = Field(default="미정")
    성공기준: str
    scores: TaskScores
    가중점수: float = Field(description="가중합. ORCH가 재계산해 검증")
    의존: List[str] = Field(default_factory=list, description="선행되어야 하는 업무명 목록")
    근거_fact_ids: List[str]
    선검증업무: bool = Field(
        description="VERIFY '하'+핵심근거 정보를 검증하는 업무이면 True(최우선 순번 강제 배치)"
    )


class PriorityPlan(BaseModel):
    """PRIOR 산출물."""

    집중_Top3: List[str] = Field(description="이번 주/스프린트 착수 업무명 3개")
    순번표: List[TaskCandidate]
    의존그래프: str = Field(description="mermaid flowchart 텍스트")
    자기점검: List[str]


# ── 파이프라인 통합 결과 ─────────────────────────────────────────────────────


class GateLog(BaseModel):
    단계: str
    상태: Literal["통과", "반려 후 재수행·통과", "반려 후 재수행·미달(경고)"]
    상세: str = Field(default="")


class PipelineResult(BaseModel):
    """ORCH가 반환하는 최종 통합 산출물."""

    evidence_ledger: EvidenceLedger
    verify: VerifyResult
    assessment: Assessment
    priority: PriorityPlan
    brief_markdown: str
    gate_logs: List[GateLog]
    confidence_summary: dict


def merged_ledger_rows(
    ledger: EvidenceLedger, verify: Optional[VerifyResult]
) -> List[dict]:
    """Ledger + VERIFY 컬럼을 병합한 표 데이터(UI/JSON 직렬화용)."""
    vmap = {v.fact_id: v for v in verify.verified} if verify else {}
    rows = []
    for f in ledger.facts:
        row = f.model_dump()
        v = vmap.get(f.fact_id)
        row["VERIFY_등급"] = v.VERIFY_등급 if v else ""
        row["VERIFY_판정근거"] = v.VERIFY_판정근거 if v else ""
        row["검증필요"] = "Action Needed" if (v and v.검증필요) else ""
        rows.append(row)
    return rows
