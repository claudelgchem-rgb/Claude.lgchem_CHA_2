# TPH-Harness

**팀 현황·우선순위 판단 다중 에이전트 하네스** (Team situation → Priority → Direction Harness)

사용자가 입력한 "우리 팀의 현재 상황(진행 연구의 기술 수준, 양산 수준, 고객사 확보 상황, IP/FTO, 자원 등)"을 받아,
**지금 집중해야 할 업무**와 **효율적 업무 순서**를 근거·신뢰도와 함께 도출합니다.

## 아키텍처

```
사용자 입력 (팀 현황 자유서술/템플릿)
        │
        ▼
[SCAN] ── Evidence Ledger(JSON/표) ──▶ [VERIFY]
                                         │ (+VERIFY_등급, +판정근거)
                                         ▼
                              검증된 Ledger ──▶ [ASSESS]
                                         │ (7축 상태 + 병목 + 격차)
                                         ▼
                                    진단 ──▶ [PRIOR]
                                         │ (우선순위 순번 + 의존그래프)
                                         ▼
                                   우선순위 ──▶ [BRIEF] ──▶ 최종 브리핑
        (ORCH가 각 단계 게이트 검사·반려·완주 보장)
```

| 에이전트 | 역할 | 구현 |
|---|---|---|
| **ORCH** | 파이프라인 구동, 스키마 게이트 검사, 미달 시 1회 반려·재수행, 완주 보장 | `tph_harness/orchestrator.py` |
| **SCAN** | 7개 조사 축으로 구조화, 모든 사실을 근거와 함께 Evidence Ledger에 명문화 | `tph_harness/agents.py` + `prompts.py` |
| **VERIFY** | Ledger 각 행의 신뢰도를 상/중/하 루브릭으로 독립 판정, Action Needed 태깅 | 〃 |
| **ASSESS** | 7축 상태(충분/부분/미흡/미확인)·병목·치명적 격차·⚠️ 리스크·종합진단 | 〃 |
| **PRIOR** | 가중 다기준 스코어링 + 의존성 우선 + 선(先)검증 원칙으로 업무 순서 확정 | 〃 |
| **BRIEF** | 의사결정자용 1페이지 실행 브리핑(fact_id 역추적 가능) | 〃 |

모든 에이전트의 시스템 프롬프트 최상단에 **PRIME DIRECTIVE**(일을 절대 미루지 않고 최선을 다해 업무 수행에 집중)가
예외 없이 삽입됩니다 — `tph_harness/prompts.py`의 `GLOBAL_RULES`.

### 근거(reference) 부착 원칙 — 핵심 요구사항

이 하네스의 핵심은 **웹 UI를 만드는 것이 아니라, 모든 사실과 주장에 검증 가능한 근거(reference)를
표 형태로 반드시 부착해 역추적 가능하게 하는 것**입니다.

- **사실**(SCAN Evidence Ledger): 각 행에 `근거_유형`·`근거_상세`로 출처를 명시(없으면 `미확인_사유`).
- **주장**(ASSESS 7축 판정·전략적 병목·치명적 격차·종합진단): 각 항목에 뒷받침 `fact_id`를 최소 1개 인용.
- **우선순위**(PRIOR 업무): 각 업무에 근거 `fact_id` 인용.
- **브리핑**(BRIEF): 모든 핵심 주장 옆에 `fact_id` 표기 → Evidence Ledger로 역추적.

ORCH 게이트는 근거 fact_id 없는 병목·격차·진단·판정·업무를 **반려**합니다. Streamlit 화면은 이 근거 표를
브라우저로 렌더하는 **선택적 표시 계층**일 뿐이며, 근거 부착 자체는 산출물(JSON/마크다운) 레벨에서 강제됩니다.

### 게이트(품질 관문) 규칙 — ORCH

- 각 단계 산출물이 필수 필드/규칙을 미달하면, **무엇이 왜 미달인지** 명시해 1회 반려하고 재수행시킵니다.
- 근거_상세·미확인_사유가 둘 다 공란인 Ledger 행 = 규칙 위반 → 반려.
- VERIFY '하' 등급 사실이 ASSESS 핵심 판단 근거에 포함되면 ⚠️ 리스크 플래그를 강제합니다.
- PRIOR 가중점수는 코드로 재계산해 정합성을 보장하고(전략영향 0.30 / 긴급도 0.20 / 리스크저감 0.20 /
  실행용이성 0.15 / 가역성 0.15), 의존성 위반·선검증 미배치를 반려합니다.
- 반려는 진행을 미루는 것이 아닙니다 — 재수행 후에도 미달이면 경고로 기록하고 파이프라인을 끝까지 완주합니다.

## 설치

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...   # 또는 `ant auth login`
```

모델: `claude-opus-4-8` (adaptive thinking + structured outputs).

## 실행

### CLI

```bash
python -m tph_harness.cli examples/sample_input.txt
```

산출물은 `output/`에 저장됩니다:

- `ledger.json` — Evidence Ledger(+VERIFY 컬럼) 영속화
- `result.json` — 파이프라인 전체 통합 산출물(게이트 로그·신뢰도 집계 포함)
- `brief.md` — 최종 실행 브리핑

### Streamlit UI (선택 — 근거 표를 브라우저로 표시)

> 웹앱은 **선택 사항**입니다. 근거 부착·판단·우선순위 도출은 CLI/JSON 산출물 레벨에서 모두 이루어지며,
> Streamlit은 그 결과(특히 근거가 붙은 Evidence Ledger 표)를 브라우저로 보기 좋게 렌더할 뿐입니다.

```bash
streamlit run app.py
```

- 8개 항목 입력 템플릿(빈칸이 있어도 SCAN이 '미확인'으로 처리 — 아는 만큼만 채워도 구동)
- Evidence Ledger를 `st.dataframe` + Styler 조건부 셀 색상으로 렌더
  (유형=추정/가정 → 노란색, 근거_유형=구두·미출처/추론 → 회색)
- 신뢰도 집계(상/중/하/미확인) 배지, 7축 상태표(근거 fact_id), 병목·격차(근거 표기),
  우선순위 순번표(근거), mermaid 의존그래프, 브리핑

### API 없이 스모크 테스트 (mock 모드)

```bash
TPH_MOCK=1 python -m tph_harness.cli examples/sample_input.txt
TPH_MOCK=1 streamlit run app.py
```

## 입력 템플릿

```
[기술수준] 진행 연구 주제 / TRL / 확보된 핵심 데이터 / 특허 출원 여부:
[양산수준] 현재 스케일(랩·파일럿·GMP) / 수율 / COGS 추정 / 공정 이슈:
[고객확보] 접촉 고객 / 단계(리드·샘플·POC·LOI·계약) / 규모 / 마감/리드타임:
[IP_FTO] FTO 검토 여부 / 알려진 차단 특허 / 자사 차별화 특허:
[규제인증] 요구 인증 / 진행 단계 / 예상 소요:
[자원실행력] 인력 / 예산 / 타임라인 / 내부 스폰서 지지도:
[경쟁포지션] 주요 경쟁사 / 자사 상대 위치 / 시장 규모·성장성:
[기타] 특별 제약, 데드라인, 의사결정 이벤트(연구소장 보고 등):
```

## 프로젝트 구조

```
tph_harness/
  prompts.py        # GLOBAL_RULES(PRIME DIRECTIVE) + 5개 에이전트 시스템 프롬프트
  schemas.py        # 에이전트 간 데이터 계약(pydantic)
  llm.py            # Claude API 래퍼 (messages.parse 구조화 출력, mock 모드)
  agents.py         # SCAN/VERIFY/ASSESS/PRIOR/BRIEF 실행 함수
  orchestrator.py   # ORCH — 게이트 검사·반려·완주 보장
  mock.py           # TPH_MOCK=1 스모크 테스트 데이터
  cli.py            # CLI 진입점
app.py              # Streamlit UI
examples/sample_input.txt
```
