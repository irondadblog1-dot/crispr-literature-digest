"""
Gmail SMTP로 PDF 리포트 이메일 발송
"""

import base64
import json
import logging
import smtplib
import time
from datetime import datetime
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from config import (
    GMAIL_ADDRESS, GMAIL_APP_PASSWORD, GMAIL_RECIPIENT,
    OUTPUTS_DIR, MAX_RETRIES, RETRY_DELAY
)

logger = logging.getLogger(__name__)

NOTION_SERVER_URL = "https://notion-server-20nc.onrender.com"


def _disp_journal(name: str) -> str:
    """저널 표시명: 괄호 안 부가설명 제거."""
    import re as _re
    return _re.sub(r"\s*\([^)]*\)", "", name).strip()


def _markdown_to_html(text: str) -> str:
    """Claude 트렌드 분석 마크다운을 이메일용 HTML로 변환."""
    import re
    lines = text.split("\n")
    html_parts = []
    in_ul = False
    i = 0

    def _bold(s: str) -> str:
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)

    while i < len(lines):
        line = lines[i]

        # 마크다운 테이블 감지: | 로 시작하는 연속 행
        if line.strip().startswith("|") and "|" in line:
            if in_ul:
                html_parts.append("</ul>")
                in_ul = False
            table_rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = lines[i].strip().strip("|")
                # 구분선(---|---) 스킵
                if re.match(r"^[\s\-:|]+$", row):
                    i += 1
                    continue
                cells = [c.strip() for c in row.split("|")]
                table_rows.append(cells)
                i += 1
            if table_rows:
                tbl = ['<table style="width:100%;border-collapse:collapse;font-size:9.5pt;margin:8px 0;">']
                for ri, row in enumerate(table_rows):
                    tag = "th" if ri == 0 else "td"
                    bg = "background:#e8eeff;" if ri == 0 else ("background:#f8f9ff;" if ri % 2 == 0 else "")
                    tbl.append("<tr>")
                    for cell in row:
                        tbl.append(
                            f'<{tag} style="border:1px solid #d0d8f0;padding:5px 8px;{bg}text-align:left;">'
                            f'{_bold(cell)}</{tag}>'
                        )
                    tbl.append("</tr>")
                tbl.append("</table>")
                html_parts.append("\n".join(tbl))
            continue

        # ## / ### 헤딩
        if line.startswith("### "):
            if in_ul:
                html_parts.append("</ul>")
                in_ul = False
            html_parts.append(
                f'<p style="font-weight:700;color:#0f3460;margin:14px 0 4px;font-size:10.5pt;">{_bold(line[4:].strip())}</p>'
            )
        elif line.startswith("## "):
            if in_ul:
                html_parts.append("</ul>")
                in_ul = False
            html_parts.append(
                f'<p style="font-weight:700;color:#0f3460;margin:16px 0 4px;font-size:11pt;'
                f'border-bottom:1px solid #d0d8f0;padding-bottom:4px;">{_bold(line[3:].strip())}</p>'
            )
        # 불릿 리스트
        elif line.startswith("- ") or line.startswith("* "):
            if not in_ul:
                html_parts.append('<ul style="margin:4px 0 4px 16px;padding:0;line-height:1.75;">')
                in_ul = True
            html_parts.append(f'<li style="margin-bottom:3px;font-size:10pt;">{_bold(line[2:].strip())}</li>')
        # 빈 줄
        elif not line.strip():
            if in_ul:
                html_parts.append("</ul>")
                in_ul = False
            html_parts.append('<div style="height:6px;"></div>')
        # 일반 텍스트
        else:
            if in_ul:
                html_parts.append("</ul>")
                in_ul = False
            html_parts.append(
                f'<p style="margin:4px 0;font-size:10pt;line-height:1.7;">{_bold(line.strip())}</p>'
            )
        i += 1

    if in_ul:
        html_parts.append("</ul>")
    return "\n".join(html_parts)


def _encode_paper(paper: dict) -> str:
    """논문 데이터를 URL-safe base64로 인코딩 (Notion 저장 버튼용)."""
    minimal = {
        "title": paper.get("title", ""),
        "journal": paper.get("journal", ""),
        "date": paper.get("date", ""),
        "doi": paper.get("doi", ""),
        "summary_ko": paper.get("summary_ko", ""),
        "tech_tags": paper.get("tech_tags", []),
        "authors": paper.get("authors", [])[:3],
        "corresponding_author": paper.get("corresponding_author", ""),
        "is_preprint": paper.get("is_preprint", False),
        "source": paper.get("source", ""),
        "url": paper.get("url", ""),
    }
    raw = json.dumps(minimal, ensure_ascii=False).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode()


def _paper_card_html(paper: dict, number: int, save_url: str) -> str:
    """논문 한 편의 HTML 카드 (Notion 저장 버튼 포함)."""
    title = paper.get("title", "")
    journal = _disp_journal(paper.get("journal", ""))
    date = paper.get("date", "")
    summary = paper.get("summary_ko", "")
    doi = paper.get("doi", "")
    corr = paper.get("corresponding_author", "")
    authors = paper.get("authors", [])
    tags = paper.get("tech_tags", [])
    is_preprint = paper.get("is_preprint", False)

    doi_link = f'<a href="https://doi.org/{doi}" style="color:#0050b0;">DOI: {doi}</a>' if doi else ""
    corr_html = f'<span style="color:#888;">교신저자: {corr}</span>' if corr else ""
    authors_html = (
        f'<span style="color:#888;">저자: {", ".join(authors[:4])}'
        f'{"외" if len(authors) >= 4 else ""}</span>'
    ) if authors else ""
    tags_html = " ".join(
        f'<span style="background:#e8eeff;color:#0f3460;border-radius:4px;padding:1px 6px;font-size:8.5pt;">{t}</span>'
        for t in tags[:4]
    )
    journal_color = "#e94560" if is_preprint else "#0f3460"
    border_color = "#e94560" if is_preprint else "#0f3460"
    summary_short = summary[:120] + ("…" if len(summary) > 120 else "")
    summary_html = f'<p style="margin:6px 0;color:#444;font-size:9.5pt;line-height:1.6;">{summary_short}</p>' if summary and summary not in ("(초록 없음)", "(요약 생성 실패)") else ""

    notion_btn = (
        f'<a href="{save_url}" target="_blank" '
        f'style="display:inline-block;background:#0f3460;color:white;font-size:8.5pt;'
        f'padding:5px 12px;border-radius:5px;text-decoration:none;margin-top:6px;">'
        f'Notion에 저장</a>'
    )

    return f"""
<div style="border-left:3px solid {border_color};padding:10px 14px;margin-bottom:12px;background:#fafbff;border-radius:0 6px 6px 0;">
  <div style="margin-bottom:4px;">
    <span style="background:{journal_color};color:white;font-size:8pt;padding:2px 7px;border-radius:3px;margin-right:6px;">{journal}</span>
    <span style="font-size:8pt;color:#999;">{date}</span>
  </div>
  <p style="margin:4px 0;font-weight:700;font-size:10pt;color:#1a1a2e;">
    <span style="color:{border_color};margin-right:4px;">[{number}]</span>
    {title}
  </p>
  {summary_html}
  <div style="font-size:8pt;margin-top:4px;line-height:1.8;">
    {authors_html}<br>{corr_html}<br>{doi_link}
  </div>
  <div style="margin-top:5px;">{tags_html} {notion_btn}</div>
</div>"""


def _build_html_body(analysis: dict, report_date: str) -> str:
    """이메일 본문 HTML 생성."""
    total = analysis.get("total_papers", 0)
    trend = analysis.get("trend_analysis", "")
    tag_stats = analysis.get("tag_stats", {})
    journal_stats = analysis.get("journal_stats", {})
    all_papers = analysis.get("papers", [])
    featured_preprints = analysis.get("featured_preprints", [])

    journal_papers = [p for p in all_papers if not p.get("is_preprint")]

    # 태그·저널 통계 행
    tag_rows = "".join(
        f"<tr><td style='padding:4px 12px 4px 0;'>{tag}</td>"
        f"<td style='padding:4px 0;color:#0f3460;font-weight:700;'>{count}</td></tr>"
        for tag, count in list(tag_stats.items())[:8]
    )
    journal_rows = "".join(
        f"<tr><td style='padding:4px 12px 4px 0;'>{_disp_journal(j)}</td>"
        f"<td style='padding:4px 0;color:#0f3460;font-weight:700;'>{c}편</td></tr>"
        for j, c in list(journal_stats.items())[:8]
    )

    trend_html = _markdown_to_html(trend)

    # 저널 논문 카드 목록 (번호 순서 부여)
    base_url = f"{NOTION_SERVER_URL}/save?d="
    journal_cards = ""
    for i, p in enumerate(journal_papers, 1):
        save_url = base_url + _encode_paper(p)
        journal_cards += _paper_card_html(p, i, save_url)

    # 프리프린트 TOP 5 카드
    preprint_cards = ""
    start_num = len(journal_papers) + 1
    for i, p in enumerate(featured_preprints, start_num):
        save_url = base_url + _encode_paper(p)
        preprint_cards += _paper_card_html(p, i, save_url)

    preprint_section = f"""
  <h2 style="font-size:13pt;color:#e94560;margin:28px 0 12px;">
    주목할 프리프린트 TOP {len(featured_preprints)}
  </h2>
  {preprint_cards}""" if preprint_cards else ""

    notion_notice = """
  <div style="background:#e8f5e9;border:1px solid #a5d6a7;border-radius:8px;padding:12px 16px;margin-bottom:24px;font-size:9pt;color:#2e7d32;">
    <strong>Notion 저장 버튼</strong> — 버튼을 클릭하면 바로 Notion DB에 저장됩니다.
  </div>"""

    # ── 트렌드 섹션: 20KB 이하 목표 (헤더 + 트렌드 분석만 포함) ──────────
    critical_section = (
        '<html><body style="font-family:Arial,sans-serif;color:#1a1a2e;max-width:700px;margin:0 auto;padding:14px;">'
        f'<table width="100%" cellpadding="0" cellspacing="0" style="background:#0f3460;border-radius:10px;margin-bottom:16px;">'
        f'<tr><td style="padding:20px;text-align:center;color:white;">'
        f'<div style="font-size:9pt;opacity:0.8;margin-bottom:4px;">WEEKLY CRISPR REPORT</div>'
        f'<div style="font-size:17pt;font-weight:700;margin-bottom:4px;">CRISPR &amp; 유전자편집 주간 동향</div>'
        f'<div style="font-size:10pt;opacity:0.9;">{report_date} · 저널 {len(journal_papers)}편 + 프리프린트 TOP {len(featured_preprints)}</div>'
        '</td></tr></table>'
        '<table width="100%" cellpadding="0" cellspacing="0" style="background:#f8f9ff;border-left:4px solid #0f3460;border-radius:0 6px 6px 0;margin-bottom:16px;">'
        '<tr><td style="padding:14px 18px;">'
        '<div style="font-size:11pt;font-weight:700;color:#0f3460;margin-bottom:8px;">이번 주 트렌드 분석</div>'
        f'<div style="font-size:10pt;line-height:1.7;">{trend_html}</div>'
        '</td></tr></table>'
    )

    # ── 나머지 섹션: 통계 + 논문 목록 (Gmail이 잘라도 무방) ──────────────
    stats_section = (
        '<table width="100%" cellpadding="0" cellspacing="0" style="margin-bottom:10px;">'
        f'<tr><td style="background:#f0f4ff;border-radius:8px;padding:12px;padding-bottom:6px;">'
        f'<div style="font-size:9pt;font-weight:700;color:#555;margin-bottom:5px;">기술 분류별 <span style="font-weight:400;color:#999;font-size:8pt;">(논문당 복수 태그 포함)</span></div>'
        f'<table width="100%" style="font-size:9pt;">{tag_rows}</table>'
        '</td></tr></table>'
        '<table width="100%" cellpadding="0" cellspacing="0" style="margin-bottom:16px;">'
        f'<tr><td style="background:#f0f4ff;border-radius:8px;padding:12px;padding-bottom:6px;">'
        f'<div style="font-size:9pt;font-weight:700;color:#555;margin-bottom:5px;">저널별</div>'
        f'<table width="100%" style="font-size:9pt;">{journal_rows}</table>'
        '</td></tr></table>'
    )

    papers_section = (
        f'{notion_notice}'
        f'<div style="font-size:11pt;font-weight:700;color:#0f3460;margin:0 0 10px;">저널 논문 ({len(journal_papers)}편)</div>'
        # 논문 목록 전체를 하나의 div로 묶음 (부분 표시 방지용)
        f'<div>{journal_cards}{preprint_section}</div>'
        '<p style="font-size:8pt;color:#999;text-align:center;margin-top:20px;">'
        '자세한 내용은 첨부된 PDF 리포트를 확인하세요.<br>자동 생성 · Claude Code CRISPR Weekly Pipeline</p>'
        '</body></html>'
    )

    return critical_section + stats_section + papers_section


def send_report(pdf_path: Path, analysis: dict, date_str: str = None) -> bool:
    """PDF 리포트를 Gmail로 발송."""
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")

    try:
        dt = datetime.strptime(date_str, "%Y%m%d")
        report_date = dt.strftime("%Y년 %m월 %d일")
    except ValueError:
        report_date = date_str

    all_papers = analysis.get("papers", [])
    journal_count = sum(1 for p in all_papers if not p.get("is_preprint"))
    preprint_count = len(analysis.get("featured_preprints", []))
    subject = f"[CRISPR 리포트] {report_date} 저널 {journal_count}편 + 프리프린트 TOP {preprint_count}"

    # 이메일 구성 (mixed: HTML 본문 + PDF 첨부파일 분리)
    msg = MIMEMultipart("mixed")
    msg["Subject"] = subject
    msg["From"] = GMAIL_ADDRESS
    msg["To"] = GMAIL_RECIPIENT

    html_body = _build_html_body(analysis, report_date)
    html_part = MIMEMultipart("alternative")
    html_part.attach(MIMEText(html_body, "html", "utf-8"))
    msg.attach(html_part)

    # PDF 첨부
    if pdf_path.exists():
        with open(pdf_path, "rb") as f:
            attachment = MIMEApplication(f.read(), _subtype="pdf")
            attachment.add_header(
                "Content-Disposition",
                "attachment",
                filename=f"CRISPR_Weekly_{date_str}.pdf"
            )
            msg.attach(attachment)
    else:
        logger.warning(f"PDF 파일 없음: {pdf_path}")

    # SMTP 발송 (재시도 포함)
    for attempt in range(MAX_RETRIES):
        try:
            with smtplib.SMTP("smtp.gmail.com", 587) as server:
                server.ehlo()
                server.starttls()
                server.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
                server.sendmail(GMAIL_ADDRESS, GMAIL_RECIPIENT, msg.as_string())
            logger.info(f"이메일 발송 완료 → {GMAIL_RECIPIENT}")
            return True
        except smtplib.SMTPException as e:
            if attempt < MAX_RETRIES - 1:
                logger.warning(f"이메일 발송 실패 (시도 {attempt+1}/{MAX_RETRIES}): {e}")
                time.sleep(RETRY_DELAY)
            else:
                logger.error(f"이메일 발송 최종 실패: {e}")
                return False


def send_error_alert(error_msg: str) -> None:
    """파이프라인 오류 발생 시 알림 이메일 발송."""
    msg = MIMEText(
        f"CRISPR 주간 리포트 파이프라인에서 오류가 발생했습니다.\n\n{error_msg}\n\n"
        f"발생 시각: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "plain",
        "utf-8"
    )
    msg["Subject"] = "[CRISPR 리포트] 오류 발생 알림"
    msg["From"] = GMAIL_ADDRESS
    msg["To"] = GMAIL_RECIPIENT

    try:
        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.ehlo()
            server.starttls()
            server.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_ADDRESS, GMAIL_RECIPIENT, msg.as_string())
        logger.info("오류 알림 이메일 발송 완료")
    except Exception as e:
        logger.error(f"오류 알림 이메일 발송 실패: {e}")


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    date_str = datetime.now().strftime("%Y%m%d")
    analysis_path = OUTPUTS_DIR / f"analyzed_{date_str}.json"
    pdf_path = OUTPUTS_DIR / f"report_{date_str}.pdf"

    if not analysis_path.exists():
        print(f"오류: {analysis_path} 파일이 없습니다.")
        sys.exit(1)

    with open(analysis_path, encoding="utf-8") as f:
        analysis = json.load(f)

    success = send_report(pdf_path, analysis, date_str)
    print("이메일 발송 성공!" if success else "이메일 발송 실패.")
