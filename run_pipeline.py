"""
전체 CRISPR 주간 리포트 파이프라인 실행
: fetch → analyze → generate PDF → send email
  (Notion 저장은 이메일 본문의 "Notion에 저장" 버튼으로 개별 처리)
"""

import logging
import sys
from datetime import datetime
from pathlib import Path

# tools/ 폴더가 sys.path에 없는 경우 추가
sys.path.insert(0, str(Path(__file__).parent))

from config import OUTPUTS_DIR, LOGS_DIR, HISTORY_PATH
from fetch_papers import fetch_all_papers, save_papers, load_selected_history, filter_seen_papers
from analyze_trends import analyze_papers, save_analysis
from generate_report import generate_pdf
from send_email import send_report, send_error_alert


def _save_selected_history(analysis: dict, date_str: str) -> None:
    """이번 주 선정 DOI를 selected_history.json에 덮어쓰기 저장."""
    import json
    doi_list = []
    for p in analysis.get("papers", []):
        if not p.get("is_preprint") and p.get("doi"):
            doi_list.append(p["doi"])
    for p in analysis.get("featured_preprints", []):
        if p.get("doi"):
            doi_list.append(p["doi"])
    with open(HISTORY_PATH, "w", encoding="utf-8") as f:
        json.dump({"date": date_str, "doi_list": doi_list}, f, ensure_ascii=False, indent=2)
    logger = logging.getLogger(__name__)
    logger.info(f"선정 이력 저장 완료: {len(doi_list)}개 DOI → {HISTORY_PATH}")


def setup_logging(date_str: str) -> None:
    log_path = LOGS_DIR / f"pipeline_{date_str}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ]
    )


def run(days_back: int = 7) -> None:
    date_str = datetime.now().strftime("%Y%m%d")
    setup_logging(date_str)
    logger = logging.getLogger(__name__)

    logger.info("=" * 60)
    logger.info(f"CRISPR 주간 리포트 파이프라인 시작 | {date_str}")
    logger.info("=" * 60)

    # ── Step 1: 논문 수집 ──────────────────────────────────
    logger.info("[1/4] 논문 수집 시작")
    try:
        papers = fetch_all_papers(days_back=days_back)
        # 직전 주 선정 논문 중복 제거
        seen_dois = load_selected_history()
        papers = filter_seen_papers(papers, seen_dois)
        papers_path = save_papers(papers, date_str)
        logger.info(f"[1/4] 완료: {len(papers)}편 → {papers_path}")
    except Exception as e:
        msg = f"논문 수집 단계 실패: {e}"
        logger.error(msg)
        send_error_alert(msg)
        sys.exit(1)

    if not papers:
        logger.warning("수집된 논문이 없습니다. 파이프라인을 종료합니다.")
        send_error_alert("이번 주 수집된 CRISPR 논문이 없습니다.")
        return

    # ── Step 2: 분석 ───────────────────────────────────────
    logger.info("[2/4] 논문 분석 시작")
    try:
        analysis = analyze_papers(papers)
        analysis_path = save_analysis(analysis, date_str)
        logger.info(f"[2/4] 완료: {analysis['total_papers']}편 분석 → {analysis_path}")
        # 이번 주 선정 DOI를 이력 파일에 저장 (다음 주 중복 제거용)
        _save_selected_history(analysis, date_str)
    except Exception as e:
        msg = f"논문 분석 단계 실패: {e}"
        logger.error(msg)
        send_error_alert(msg)
        sys.exit(1)

    # ── Step 3: PDF 생성 ────────────────────────────────────
    logger.info("[3/4] PDF 리포트 생성 시작")
    try:
        pdf_path = generate_pdf(analysis, date_str)
        logger.info(f"[3/4] 완료: {pdf_path}")
    except Exception as e:
        msg = f"PDF 생성 단계 실패: {e}"
        logger.error(msg)
        send_error_alert(msg)
        pdf_path = OUTPUTS_DIR / f"report_{date_str}.pdf"

    # ── Step 4: 이메일 발송 ─────────────────────────────────
    logger.info("[4/4] 이메일 발송 시작")
    try:
        success = send_report(pdf_path, analysis, date_str)
        if success:
            logger.info("[4/4] 완료: 이메일 발송 성공")
        else:
            logger.error("[4/4] 이메일 발송 실패 (재시도 초과)")
    except Exception as e:
        logger.error(f"[4/4] 이메일 발송 오류: {e}")

    logger.info("=" * 60)
    logger.info("파이프라인 완료!")
    logger.info("=" * 60)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="CRISPR 주간 리포트 파이프라인")
    parser.add_argument("--days", type=int, default=7, help="수집 기간 (기본: 7일)")
    args = parser.parse_args()
    run(days_back=args.days)
