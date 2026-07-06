"""CLI 진입점.

사용:
    python -m tph_harness.cli examples/sample_input.txt
    python -m tph_harness.cli examples/sample_input.txt --out output
    TPH_MOCK=1 python -m tph_harness.cli examples/sample_input.txt   # API 없이 스모크 테스트
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .orchestrator import Orchestrator, save_result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="tph-harness",
        description="TPH-Harness — 팀 현황·우선순위 판단 다중 에이전트 파이프라인",
    )
    parser.add_argument("input", help="팀 현황 입력 파일(자유서술 또는 템플릿, UTF-8)")
    parser.add_argument("--out", default="output", help="산출물 저장 디렉터리 (기본: output)")
    args = parser.parse_args(argv)

    text = Path(args.input).read_text(encoding="utf-8")

    def progress(stage: str, msg: str):
        print(f"[ORCH] {stage}: {msg}", file=sys.stderr)

    orch = Orchestrator(progress=progress)
    result = orch.run(text)
    out = save_result(result, args.out)

    cs = result.confidence_summary
    print(f"\n=== 파이프라인 신뢰도: 상 {cs['상']} / 중 {cs['중']} / 하 {cs['하']} / 미확인 {cs['미확인']} ===")
    print("=== 게이트 로그 ===")
    for log in result.gate_logs:
        detail = f" — {log.상세}" if log.상세 else ""
        print(f"  [{log.단계}] {log.상태}{detail}")
    print(f"\n산출물 저장: {out}/ (ledger.json, result.json, brief.md)\n")
    print(result.brief_markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
