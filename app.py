"""TPH-Harness Streamlit UI.

실행:
    streamlit run app.py
    TPH_MOCK=1 streamlit run app.py   # API 없이 UI 스모크 테스트

- Evidence Ledger: st.dataframe + Styler 조건부 셀 색상
  (유형=추정/가정 → 노란색, 근거_유형=구두·미출처/추론 → 회색)
- 신뢰도 집계(상/중/하/미확인)를 대시보드 상단 배지로 노출
- ledger.json / result.json / brief.md 영속화
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from tph_harness.orchestrator import Orchestrator, save_result
from tph_harness.schemas import merged_ledger_rows

st.set_page_config(page_title="TPH-Harness", page_icon="🧭", layout="wide")

INPUT_FIELDS = [
    ("기술수준", "진행 연구 주제 / TRL / 확보된 핵심 데이터 / 특허 출원 여부"),
    ("양산수준", "현재 스케일(랩·파일럿·GMP) / 수율 / COGS 추정 / 공정 이슈"),
    ("고객확보", "접촉 고객 / 단계(리드·샘플·POC·LOI·계약) / 규모 / 마감·리드타임"),
    ("IP_FTO", "FTO 검토 여부 / 알려진 차단 특허 / 자사 차별화 특허"),
    ("규제인증", "요구 인증 / 진행 단계 / 예상 소요"),
    ("자원실행력", "인력 / 예산 / 타임라인 / 내부 스폰서 지지도"),
    ("경쟁포지션", "주요 경쟁사 / 자사 상대 위치 / 시장 규모·성장성"),
    ("기타", "특별 제약, 데드라인, 의사결정 이벤트(연구소장 보고 등)"),
]


def _style_ledger(df: pd.DataFrame):
    """유형=추정/가정 → 노란 배경, 근거_유형=구두·미출처/추론 → 회색 배경."""
    def yellow(v):
        return "background-color: #fff3b0" if v in ("추정", "가정", "미확인") else ""

    def gray(v):
        return "background-color: #d9d9d9" if v in ("구두·미출처", "추론", "없음") else ""

    styler = df.style
    # pandas 2.1+ 은 Styler.map, 이전 버전은 applymap
    cell_map = getattr(styler, "map", None) or styler.applymap
    styler = cell_map(yellow, subset=["유형"])
    cell_map = getattr(styler, "map", None) or styler.applymap
    styler = cell_map(gray, subset=["근거_유형"])
    return styler


def render_result(result):
    cs = result.confidence_summary
    st.subheader("파이프라인 신뢰도")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("🟢 상 (High)", cs["상"])
    c2.metric("🟡 중 (Medium)", cs["중"])
    c3.metric("🔴 하 (Low)", cs["하"])
    c4.metric("⚪ 미확인", cs["미확인"])

    st.subheader("📒 Evidence Ledger (근거 명문화)")
    st.caption("노란색 = 추정/가정/미확인 · 회색 = 구두·미출처/추론/근거없음")
    rows = merged_ledger_rows(result.evidence_ledger, result.verify)
    df = pd.DataFrame(rows)
    st.dataframe(_style_ledger(df), width="stretch", hide_index=True)

    with st.expander("축별 요약 / 미확인 항목"):
        for s in result.evidence_ledger.축별_요약:
            st.markdown(f"- **{s.조사축}**: {s.요약}")
        st.markdown("**미확인 항목**")
        for m in result.evidence_ledger.미확인_항목:
            st.markdown(f"- ⚪ {m}")

    st.subheader("🔍 현황 판단 (ASSESS)")
    st.info(f"**종합진단** — {result.assessment.종합진단}")
    adf = pd.DataFrame(
        [
            {
                "조사축": j.조사축,
                "판정": j.판정,
                "근거 fact_id": ", ".join(j.근거_fact_ids),
                "⚠️": "⚠️" if j.리스크플래그 else "",
                "판정 사유": j.판정_사유,
            }
            for j in result.assessment.축상태
        ]
    )
    st.dataframe(adf, width="stretch", hide_index=True)
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("**전략적 병목** (근거 표기)")
        for b in result.assessment.전략적_병목:
            st.markdown(f"- 🚧 {b.내용}  `근거: {', '.join(b.근거_fact_ids)}`")
    with col_b:
        st.markdown("**치명적 격차** (근거 표기)")
        for g in result.assessment.치명적_격차:
            st.markdown(f"- 🛑 {g.내용}  `근거: {', '.join(g.근거_fact_ids)}`")
    st.caption(
        "종합진단 근거: " + ", ".join(result.assessment.종합진단_근거_fact_ids)
    )
    if result.assessment.리스크_판단:
        st.warning("\n\n".join(result.assessment.리스크_판단))

    st.subheader("🎯 우선순위·업무 순서 (PRIOR)")
    st.markdown("**지금 집중 Top 3**: " + " → ".join(f"`{t}`" for t in result.priority.집중_Top3))
    pdf = pd.DataFrame(
        [
            {
                "순번": t.순번,
                "업무": ("🔎 " if t.선검증업무 else "") + t.업무명,
                "가중점수": t.가중점수,
                "의존": ", ".join(t.의존) or "—",
                "예상소요": t.예상소요,
                "성공기준": t.성공기준,
                "근거": ", ".join(t.근거_fact_ids),
            }
            for t in sorted(result.priority.순번표, key=lambda x: x.순번)
        ]
    )
    st.dataframe(pdf, width="stretch", hide_index=True)
    with st.expander("의존성 그래프 (mermaid)"):
        st.code(result.priority.의존그래프, language="mermaid")

    st.subheader("📋 실행 브리핑 (BRIEF)")
    st.markdown(result.brief_markdown)
    st.download_button("brief.md 다운로드", result.brief_markdown, "brief.md")

    with st.expander("ORCH 게이트 로그"):
        for log in result.gate_logs:
            icon = "✅" if log.상태 == "통과" else ("🔁" if "통과" in log.상태 else "⚠️")
            st.markdown(f"{icon} **{log.단계}** — {log.상태}" + (f" ({log.상세})" if log.상세 else ""))


def main():
    st.title("🧭 TPH-Harness")
    st.caption("팀 현황 → 우선순위 판단 다중 에이전트 하네스 (SCAN → VERIFY → ASSESS → PRIOR → BRIEF)")

    with st.sidebar:
        st.markdown("### 입력 방식")
        mode = st.radio("입력 방식", ["템플릿", "자유서술"], label_visibility="collapsed")
        st.markdown("빈칸이 있어도 SCAN이 **미확인**으로 처리하므로 아는 만큼만 채워도 구동됩니다.")

    if mode == "템플릿":
        values = {}
        cols = st.columns(2)
        for i, (name, hint) in enumerate(INPUT_FIELDS):
            with cols[i % 2]:
                values[name] = st.text_area(f"[{name}]", placeholder=hint, height=90)
        user_input = "\n".join(f"[{k}] {v}" for k, v in values.items() if v.strip())
    else:
        user_input = st.text_area("팀 현황 자유서술", height=280)

    if st.button("🚀 파이프라인 실행", type="primary", width="stretch"):
        if not user_input.strip():
            st.error("입력이 비어 있습니다. 아는 만큼이라도 채워 주세요.")
            st.stop()
        status = st.status("ORCH 파이프라인 구동 중…", expanded=True)

        def progress(stage, msg):
            status.write(f"**{stage}** — {msg}")

        orch = Orchestrator(progress=progress)
        result = orch.run(user_input)
        out = save_result(result)
        status.update(label=f"완료 — 산출물 저장: {out}/", state="complete")
        st.session_state["result"] = result

    if "result" in st.session_state:
        render_result(st.session_state["result"])


main()
