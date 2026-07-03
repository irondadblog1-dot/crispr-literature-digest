"""
분석 결과를 fpdf2로 PDF 리포트 생성 (한국어 폰트: Noto Sans KR)
"""

import json
import logging
import re
from datetime import datetime
from pathlib import Path

from fpdf import FPDF, XPos, YPos

from config import OUTPUTS_DIR, BASE_DIR

try:
    from visualize_stats import generate_charts
    _VIZ_OK = True
except ImportError:
    _VIZ_OK = False

logger = logging.getLogger(__name__)

FONT_DIR = BASE_DIR / "assets" / "fonts"
FONT_REGULAR = str(FONT_DIR / "NotoSansKR-Regular.ttf")
FONT_BOLD    = str(FONT_DIR / "NotoSansKR-Bold.ttf")
FONT_SEMI    = str(FONT_DIR / "NotoSansKR-Regular.ttf")

COLOR_PRIMARY  = (15,  52,  96)
COLOR_ACCENT   = (233, 69,  96)
COLOR_LIGHT_BG = (240, 244, 255)
COLOR_GRAY     = (120, 120, 130)
COLOR_TEXT     = (30,  30,  50)
COLOR_WHITE    = (255, 255, 255)

NL = {"new_x": XPos.LMARGIN, "new_y": YPos.NEXT}

_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001F9FF\U00002600-\U000027BF\U0000FE0F\U0000200D]+"
)


def _strip_emoji(text: str) -> str:
    return _EMOJI_RE.sub("", text).strip()


def _disp_journal(name: str) -> str:
    """저널 표시명: 괄호 안 부가설명 제거 후 공백 정규화."""
    return re.sub(r"\s*\([^)]*\)", "", name).strip()


class ReportPDF(FPDF):
    def __init__(self):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.set_margins(10, 14, 10)
        self.set_auto_page_break(auto=True, margin=18)
        self.add_font("Korean",     style="",  fname=FONT_REGULAR)
        self.add_font("Korean",     style="B", fname=FONT_BOLD)
        self.add_font("KoreanSemi", style="",  fname=FONT_SEMI)
        self.set_font("Korean", size=10)

    def header(self):
        if self.page_no() > 1:
            self.set_fill_color(*COLOR_PRIMARY)
            self.rect(0, 0, 210, 8, "F")
            self.set_y(12)

    def footer(self):
        if self.page_no() > 1:
            self.set_y(-12)
            self.set_font("Korean", size=7)
            self.set_text_color(*COLOR_GRAY)
            self.cell(0, 5, f"CRISPR 주간 리포트  |  {self.page_no()} 페이지", align="C")

    # ── 커버 페이지 ─────────────────────────────────────────
    def cover_page(self, report_date: str, journal_count: int, journal_num: int, preprint_num: int):
        self.add_page()
        self.set_fill_color(*COLOR_PRIMARY)
        self.rect(0, 0, 210, 297, "F")
        self.set_fill_color(*COLOR_ACCENT)
        self.rect(0, 0, 7, 297, "F")

        self.set_y(60)
        self.set_font("Korean", "B", 9)
        self.set_text_color(*COLOR_ACCENT)
        self.cell(0, 6, "WEEKLY REPORT", align="C", **NL)

        self.ln(8)
        self.set_font("Korean", "B", 24)
        self.set_text_color(*COLOR_WHITE)
        self.cell(0, 12, "CRISPR & 유전자편집", align="C", **NL)
        self.cell(0, 12, "주간 논문 동향", align="C", **NL)

        self.ln(6)
        self.set_font("Korean", size=13)
        self.set_text_color(200, 210, 240)
        self.cell(0, 8, report_date, align="C", **NL)

        self.ln(20)
        stats = [
            (str(journal_num), "저널 논문"),
            (str(journal_count), "저널 수"),
            (str(preprint_num), "프리프린트 TOP"),
        ]
        box_w, gap = 46, 10
        start_x = (210 - (box_w * 3 + gap * 2)) / 2
        box_y = self.get_y()
        for i, (num, label) in enumerate(stats):
            bx = start_x + i * (box_w + gap)
            self.set_fill_color(*COLOR_WHITE)
            self.rect(bx, box_y, box_w, 22, "F")
            self.set_xy(bx, box_y + 3)
            self.set_font("Korean", "B", 18)
            self.set_text_color(*COLOR_PRIMARY)
            self.cell(box_w, 8, num, align="C")
            self.set_xy(bx, box_y + 12)
            self.set_font("Korean", size=8)
            self.set_text_color(*COLOR_GRAY)
            self.cell(box_w, 5, label, align="C")

        self.set_xy(0, 270)
        self.set_font("Korean", size=8)
        self.set_text_color(150, 160, 180)
        self.cell(0, 5, f"생성: {datetime.now().strftime('%Y-%m-%d %H:%M')}", align="C")

    # ── 목차 페이지 ─────────────────────────────────────────
    def toc_page(self,
                 journal_entries: list[tuple[int, str, str]],
                 preprint_entries: list[tuple[int, str, str]]):
        """목차 페이지. entries = [(번호, 제목, 저널), ...]"""
        self.add_page()
        self.set_y(14)
        self.section_title("목차")
        x = self.l_margin

        def _toc_entry(num: int, title: str, journal: str, doi: str, num_color):
            if self.get_y() > 265:
                self.add_page()
                self.set_y(14)
            doi_url = f"https://doi.org/{doi}" if doi else ""
            self.set_x(x)
            self.set_font("Korean", "B", 8.5)
            self.set_text_color(*num_color)
            self.cell(10, 5, f"{num}.")
            self.set_font("Korean", size=8.5)
            # 하이퍼링크 색상 (DOI 있을 때 파란색)
            self.set_text_color(0, 80, 180) if doi_url else self.set_text_color(*COLOR_TEXT)
            self.multi_cell(180, 5, title, link=doi_url,
                            new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.set_x(x + 10)
            self.set_font("Korean", size=7.5)
            self.set_text_color(*COLOR_GRAY)
            self.cell(0, 4, journal, **NL)
            self.ln(1)

        if journal_entries:
            self.set_font("Korean", "B", 9)
            self.set_text_color(*COLOR_PRIMARY)
            self.cell(0, 6, f"저널 논문  ({len(journal_entries)}편)", **NL)
            self.ln(1)
            for num, title, journal, doi in journal_entries:
                _toc_entry(num, title, journal, doi, COLOR_PRIMARY)

        if preprint_entries:
            self.ln(3)
            self.set_font("Korean", "B", 9)
            self.set_text_color(*COLOR_ACCENT)
            self.cell(0, 6, f"주목할 프리프린트 TOP {len(preprint_entries)}", **NL)
            self.ln(1)
            for num, title, journal, doi in preprint_entries:
                _toc_entry(num, title, journal, doi, COLOR_ACCENT)

    # ── 섹션 헤딩 ───────────────────────────────────────────
    def section_title(self, title: str):
        self.ln(3)
        self.set_fill_color(*COLOR_PRIMARY)
        self.rect(self.l_margin, self.get_y(), 190, 1, "F")
        self.ln(2)
        self.set_font("Korean", "B", 13)
        self.set_text_color(*COLOR_PRIMARY)
        self.cell(0, 8, title, **NL)
        self.ln(2)

    # ── 트렌드 분석 텍스트 박스 ─────────────────────────────
    def _render_md_table(self, rows: list[list[str]], x: int, w: int):
        """마크다운 표를 자동 줄바꿈·비례 컬럼 너비로 렌더링."""
        if not rows:
            return

        indent = 4
        table_w = w - indent * 2
        col_n = max(len(r) for r in rows)
        line_h = 5.0
        pad = 1.5

        # 컬럼별 최대 문자 수 비례로 너비 배분
        col_max = [1] * col_n
        for row in rows:
            for ci in range(col_n):
                text = row[ci].strip() if ci < len(row) else ""
                col_max[ci] = max(col_max[ci], len(text))

        total_chars = sum(col_max) or 1
        col_widths = [max(14, int(table_w * c / total_chars)) for c in col_max]

        # 전체가 table_w 초과 시 비율 축소
        total_raw = sum(col_widths)
        if total_raw > table_w:
            col_widths = [max(10, int(cw * table_w / total_raw)) for cw in col_widths]
        # 마지막 컬럼이 정확히 채우도록 보정 (음수 방지)
        col_widths[-1] = max(10, table_w - sum(col_widths[:-1]))

        for ri, row in enumerate(rows):
            if self.get_y() > 255:
                self.add_page()
                self.set_y(14)

            is_header = ri == 0
            self.set_font("Korean", "B" if is_header else "", 8)

            # 행 높이: 각 셀 텍스트의 줄 수 최댓값 기준
            max_lines = 1
            for ci in range(col_n):
                text = row[ci].strip() if ci < len(row) else ""
                cw_inner = col_widths[ci] - pad * 2
                if cw_inner > 0 and text:
                    sw = self.get_string_width(text)
                    cell_lines = max(1, int(sw / cw_inner) + 1)
                    max_lines = max(max_lines, cell_lines)

            row_h = max_lines * line_h + pad * 2 + 1  # +1 여유
            row_y = self.get_y()
            fill_rgb = (220, 228, 245) if is_header else COLOR_LIGHT_BG

            for ci in range(col_n):
                text = row[ci].strip() if ci < len(row) else ""
                cw = col_widths[ci]
                cell_x = x + indent + sum(col_widths[:ci])

                # 배경·테두리를 rect 로 일정 높이로 그림
                self.set_fill_color(*fill_rgb)
                self.set_draw_color(180, 190, 210)
                self.set_line_width(0.2)
                self.rect(cell_x, row_y, cw, row_h, "FD")

                # 텍스트: multi_cell 로 자동 줄바꿈 (테두리 없음)
                self.set_xy(cell_x + pad, row_y + pad)
                self.set_font("Korean", "B" if is_header else "", 8)
                self.set_text_color(*COLOR_TEXT)
                self.multi_cell(
                    cw - pad * 2, line_h, text,
                    border=0, align="L", fill=False,
                    new_x=XPos.LMARGIN, new_y=YPos.NEXT,
                )

            self.set_y(row_y + row_h)

        self.ln(2)

    def trend_box(self, text: str):
        x = self.l_margin
        w = 190
        self.set_fill_color(*COLOR_LIGHT_BG)
        self.rect(x, self.get_y(), w, 1.5, "F")
        self.ln(2)

        lines = text.split("\n")
        i = 0
        while i < len(lines):
            line = lines[i]
            # 마크다운 테이블 감지: | 로 시작하거나 | 포함하는 연속 행
            if "|" in line and line.strip().startswith("|"):
                table_lines = []
                while i < len(lines) and "|" in lines[i] and lines[i].strip().startswith("|"):
                    row_line = lines[i].strip().strip("|")
                    # 구분선(---|---) 은 건너뜀
                    if re.match(r"^[\s\-:|]+$", row_line):
                        i += 1
                        continue
                    cells = [c.strip() for c in row_line.split("|")]
                    table_lines.append(cells)
                    i += 1
                self._render_md_table(table_lines, x, w)
                self.set_font("Korean", size=9)
                self.set_text_color(*COLOR_TEXT)
                continue
            if line.startswith("### ") or line.startswith("## "):
                clean = line.lstrip("# ").strip()
                self.ln(2)
                self.set_font("KoreanSemi", size=10)
                self.set_text_color(*COLOR_PRIMARY)
                self.set_x(x + 4)
                self.multi_cell(w - 8, 5, clean)
                self.set_font("Korean", size=9)
                self.set_text_color(*COLOR_TEXT)
            elif line.startswith("- ") or line.startswith("* "):
                clean = re.sub(r"\*\*(.+?)\*\*", r"\1", line[2:])
                self.set_x(x + 8)
                self.multi_cell(w - 14, 5, f"• {clean}")
            else:
                clean = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
                if clean.strip():
                    self.set_x(x + 4)
                    self.multi_cell(w - 8, 5, clean)
                else:
                    self.ln(2)
            i += 1
        self.ln(4)

    # ── 막대 통계 ───────────────────────────────────────────
    def stat_bar(self, label: str, count: int, max_count: int):
        x = self.l_margin
        bar_max_w = 95
        bar_h = 5
        bar_w = int(bar_max_w * count / max_count) if max_count > 0 else 0

        y = self.get_y()
        self.set_font("Korean", size=8.5)
        self.set_text_color(*COLOR_TEXT)
        self.set_x(x)
        self.cell(65, bar_h + 2, label)

        self.set_fill_color(220, 228, 245)
        self.rect(x + 67, y + 1, bar_max_w, bar_h, "F")
        if bar_w > 0:
            self.set_fill_color(*COLOR_PRIMARY)
            self.rect(x + 67, y + 1, bar_w, bar_h, "F")

        self.set_x(x + 165)
        self.set_text_color(*COLOR_PRIMARY)
        self.cell(20, bar_h + 2, f"{count}편", align="R", **NL)

    # ── 논문 카드 ───────────────────────────────────────────
    def paper_card(self, paper: dict, number: int = 0):
        x, w = self.l_margin, 190
        if self.get_y() > 220:
            self.add_page()
            self.set_y(14)

        start_y = self.get_y()
        start_page = self.page_no()
        is_preprint = paper.get("is_preprint", False)

        # 번호 + 저널 태그 + 날짜 행
        journal = _disp_journal(paper.get("journal", ""))
        date    = paper.get("date", "")
        tag_bg  = COLOR_ACCENT if is_preprint else COLOR_PRIMARY

        self.set_x(x)
        if number:
            self.set_font("Korean", "B", 8.5)
            self.set_text_color(*tag_bg)
            self.cell(10, 5, f"[{number}]")

        self.set_fill_color(*tag_bg)
        self.set_text_color(*COLOR_WHITE)
        self.set_font("Korean", "B", 7.5)
        tag_w = min(len(journal) * 2.2 + 6, 60)
        self.cell(tag_w, 5, journal[:28], fill=True)
        self.set_font("Korean", size=7.5)
        self.set_text_color(*COLOR_GRAY)
        self.cell(4, 5, "")
        self.cell(40, 5, date, **NL)

        # 제목
        self.set_x(x)
        self.set_font("Korean", "B", 9.5)
        self.set_text_color(*COLOR_TEXT)
        self.multi_cell(w, 5, paper.get("title", ""))

        # 한국어 요약
        summary = paper.get("summary_ko", "")
        if summary and summary not in ("(초록 없음)", "(요약 생성 실패)"):
            self.set_x(x)
            self.set_font("Korean", size=8.5)
            self.set_text_color(60, 65, 90)
            self.multi_cell(w, 5, summary)

        # 저자 + 교신저자
        authors = paper.get("authors", [])
        if authors:
            self.set_x(x)
            self.set_font("Korean", size=7.5)
            self.set_text_color(*COLOR_GRAY)
            txt = ", ".join(authors[:5]) + (" 외" if len(authors) >= 5 else "")
            self.multi_cell(w, 4.5, f"저자: {txt}")
        corr = paper.get("corresponding_author", "")
        if corr:
            self.set_x(x)
            self.set_font("Korean", size=7.5)
            self.set_text_color(*COLOR_GRAY)
            self.cell(w, 4.5, f"교신저자: {corr}", **NL)

        # 기술 태그
        tags = paper.get("tech_tags", [])
        if tags:
            self.set_x(x)
            self.set_font("Korean", size=7.5)
            self.set_text_color(*COLOR_PRIMARY)
            self.cell(w, 4.5, "  ".join([f"[{t}]" for t in tags[:4]]), **NL)

        # DOI (하이퍼링크)
        doi = paper.get("doi", "")
        if doi:
            doi_url = f"https://doi.org/{doi}"
            self.set_x(x)
            self.set_font("Korean", size=7.5)
            self.set_text_color(0, 80, 180)
            self.cell(w, 4.5, f"DOI: {doi[:72]}", link=doi_url, **NL)

        # 카드 테두리 (페이지 변경 없을 때만 그림)
        end_y = self.get_y()
        if self.page_no() == start_page:
            self.set_draw_color(210, 218, 240)
            self.set_line_width(0.3)
            self.rect(x, start_y - 1, w, end_y - start_y + 2)
        self.ln(4)


# ── PDF 생성 진입점 ───────────────────────────────────────────

def generate_pdf(analysis: dict, date_str: str = None) -> Path:
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")

    all_papers        = analysis.get("papers", [])
    featured_preprints = analysis.get("featured_preprints", [])
    tag_stats         = analysis.get("tag_stats", {})
    journal_stats     = analysis.get("journal_stats", {})
    trend_analysis    = _strip_emoji(analysis.get("trend_analysis", ""))

    # 저널 논문만 분리
    journal_papers = [p for p in all_papers if not p.get("is_preprint")]

    # 카테고리별 그룹화 (정렬)
    papers_by_tag: dict[str, list[dict]] = {}
    for p in journal_papers:
        tags = p.get("tech_tags", ["Other"])
        primary = tags[0] if tags else "Other"
        papers_by_tag.setdefault(primary, []).append(p)

    # 전역 번호 부여: JSON에 저장된 번호 우선 사용, 없으면 카테고리 정렬 기준으로 새로 부여
    counter = 1
    for category in sorted(papers_by_tag.keys()):
        for p in papers_by_tag[category]:
            if "_number" not in p:
                p["_number"] = counter
            counter += 1
    for p in featured_preprints:
        if "_number" not in p:
            p["_number"] = counter
        counter += 1

    # 목차용 항목 리스트 (번호, 제목, 저널, DOI)
    journal_toc = [
        (p["_number"], p.get("title", ""), _disp_journal(p.get("journal", "")), p.get("doi", ""))
        for cat in sorted(papers_by_tag.keys())
        for p in papers_by_tag[cat]
    ]
    preprint_toc = [
        (p["_number"], p.get("title", ""), _disp_journal(p.get("journal", "")), p.get("doi", ""))
        for p in featured_preprints
    ]

    try:
        report_date = datetime.strptime(date_str, "%Y%m%d").strftime("%Y년 %m월 %d일")
    except ValueError:
        report_date = date_str

    pdf = ReportPDF()

    # 커버
    pdf.cover_page(
        report_date,
        journal_count=len(journal_stats),
        journal_num=len(journal_papers),
        preprint_num=len(featured_preprints),
    )

    # 목차
    pdf.toc_page(journal_toc, preprint_toc)

    # 차트 생성 (matplotlib)
    charts_dir = OUTPUTS_DIR / f"charts_{date_str}"
    charts = {}
    if _VIZ_OK:
        try:
            charts = generate_charts(analysis, charts_dir)
        except Exception as e:
            logger.warning("차트 생성 오류 (fallback 사용): %s", e)

    # 트렌드 분석
    pdf.add_page()
    pdf.set_y(14)
    pdf.section_title("이번 주 트렌드 분석")
    pdf.trend_box(trend_analysis)

    # 수집 통계 — 항상 새 페이지에서 시작 (차트 잘림 방지)
    pdf.add_page()
    pdf.set_y(14)
    pdf.section_title("수집 통계")
    pdf.set_font("Korean", size=9)
    pdf.set_text_color(*COLOR_TEXT)
    pdf.cell(0, 6,
             f"저널 논문: {len(journal_papers)}편  |  "
             f"프리프린트 TOP: {len(featured_preprints)}편  |  "
             f"저널 수: {len(journal_stats)}개", **NL)
    pdf.ln(4)

    if charts:
        # ── 도넛 + 기술분류 차트를 나란히 배치 ──────────────────────────────
        if "summary" in charts and "tags" in charts:
            y_row = pdf.get_y()
            pdf.image(str(charts["summary"]), x=10,  y=y_row, w=72)
            pdf.image(str(charts["tags"]),    x=86,  y=y_row, w=114)
            pdf.set_y(y_row + 75)
            pdf.ln(4)
        elif "tags" in charts:
            pdf.image(str(charts["tags"]), x=20, w=170)
            pdf.ln(4)
        elif "summary" in charts:
            pdf.image(str(charts["summary"]), x=65, w=80)
            pdf.ln(4)

        # ── 저널 분포 차트 ────────────────────────────────────────────────────
        if "journals" in charts:
            if pdf.get_y() > 180:
                pdf.add_page()
                pdf.set_y(14)
            pdf.set_font("Korean", "B", 10)
            pdf.set_text_color(*COLOR_PRIMARY)
            pdf.cell(0, 6, "저널별 분포", **NL)
            pdf.ln(2)
            pdf.image(str(charts["journals"]), x=20, w=170)
            pdf.ln(4)
    else:
        # matplotlib 없을 때 기존 텍스트 막대 사용 (fallback)
        pdf.set_font("Korean", "B", 10)
        pdf.set_text_color(*COLOR_PRIMARY)
        pdf.cell(0, 6, "기술 분류 분포", **NL)
        pdf.ln(2)
        max_count = max(tag_stats.values(), default=1)
        for tag, count in tag_stats.items():
            pdf.stat_bar(tag, count, max_count)
        pdf.ln(4)

        pdf.set_font("Korean", "B", 10)
        pdf.set_text_color(*COLOR_PRIMARY)
        pdf.cell(0, 6, "저널별 분포", **NL)
        pdf.ln(2)
        max_j = max(journal_stats.values(), default=1)
        for journal, count in list(journal_stats.items())[:15]:
            pdf.stat_bar(_disp_journal(journal)[:40], count, max_j)

    # 기술 분류별 저널 논문 목록
    for category in sorted(papers_by_tag.keys()):
        cat_papers = papers_by_tag[category]
        pdf.add_page()
        pdf.set_y(14)
        pdf.section_title(f"{category}  ({len(cat_papers)}편)")
        for p in cat_papers:
            pdf.paper_card(p, number=p["_number"])

    # 프리프린트 TOP 5 섹션
    if featured_preprints:
        pdf.add_page()
        pdf.set_y(14)
        pdf.section_title(f"주목할 프리프린트 TOP {len(featured_preprints)}")
        for p in featured_preprints:
            pdf.paper_card(p, number=p["_number"])

    output_path = OUTPUTS_DIR / f"report_{date_str}.pdf"
    pdf.output(str(output_path))
    logger.info(f"PDF 저장 완료: {output_path}")
    return output_path


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    date_str = datetime.now().strftime("%Y%m%d")
    analysis_path = OUTPUTS_DIR / f"analyzed_{date_str}.json"

    if not analysis_path.exists():
        print(f"오류: {analysis_path} 파일이 없습니다.")
        sys.exit(1)

    with open(analysis_path, encoding="utf-8") as f:
        analysis = json.load(f)

    pdf_path = generate_pdf(analysis, date_str)
    print(f"\nPDF 생성 완료: {pdf_path}")
