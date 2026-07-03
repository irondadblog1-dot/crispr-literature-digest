"""
matplotlib 기반 출판 품질 통계 차트 생성
Scientific Visualization 스킬 원칙:
  - Okabe-Ito 색각 안전(colorblind-safe) 팔레트
  - sans-serif 폰트, 최소 스파인, 충분한 여백
  - 300 DPI PNG 출력 → fpdf2 PDF에 삽입
"""

import re
import logging
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # 화면 없는 서버 환경
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

logger = logging.getLogger(__name__)

# NotoSansKR 폰트 등록 (프로젝트 assets에 포함된 폰트)
_FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
_NOTO_REGULAR = _FONT_DIR / "NotoSansKR-Regular.ttf"
_NOTO_BOLD    = _FONT_DIR / "NotoSansKR-Bold.ttf"

def _register_korean_font() -> str:
    """NotoSansKR을 matplotlib에 등록하고 폰트 이름 반환"""
    for ttf in [_NOTO_BOLD, _NOTO_REGULAR]:
        if ttf.exists():
            fm.fontManager.addfont(str(ttf))
    # 등록된 폰트 중 NotoSansKR 찾기
    for f in fm.fontManager.ttflist:
        if "NotoSansKR" in f.name or "Noto Sans KR" in f.name:
            return f.name
    return "DejaVu Sans"  # fallback

_KR_FONT = _register_korean_font()

# ── Okabe-Ito 팔레트 (색맹 안전, Scientific Visualization 권장) ─────────────
OKABE_ITO = [
    "#0072B2",  # 파란색
    "#E69F00",  # 주황색
    "#009E73",  # 초록색
    "#CC79A7",  # 보라-분홍
    "#56B4E9",  # 하늘색
    "#D55E00",  # 빨간-주황
    "#F0E442",  # 노란색
    "#000000",  # 검정
]

COLOR_PRIMARY = "#0F3460"
COLOR_ACCENT  = "#E94560"


def _pub_style() -> None:
    """출판 기준 matplotlib rcParams 적용"""
    plt.rcParams.update({
        "font.family":        "sans-serif",
        "font.sans-serif":    [_KR_FONT, "Arial", "DejaVu Sans"],
        "font.size":          9,
        "axes.labelsize":     10,
        "axes.titlesize":     11,
        "axes.titleweight":   "bold",
        "xtick.labelsize":    8,
        "ytick.labelsize":    8,
        "axes.spines.top":    False,
        "axes.spines.right":  False,
        "axes.linewidth":     0.8,
        "xtick.major.width":  0.8,
        "ytick.major.width":  0.8,
        "figure.dpi":         150,
        "savefig.dpi":        150,
        "savefig.bbox":       "tight",
        "savefig.pad_inches": 0.15,
    })


def _trim_label(text: str, max_chars: int = 32) -> str:
    """괄호 안 부가설명 제거 + 길이 제한"""
    text = re.sub(r"\s*\([^)]*\)", "", text).strip()
    return text[:max_chars] + ("…" if len(text) > max_chars else "")


# ── 차트 1: 기술 분류 분포 ───────────────────────────────────────────────────
def make_tag_chart(tag_stats: dict, out_path: Path) -> Path | None:
    """기술 분류별 논문 수 — 수평 막대 (Okabe-Ito 팔레트)"""
    if not tag_stats:
        return None

    _pub_style()

    # 값 오름차순 정렬 (차트에서 큰 값이 위쪽으로)
    pairs = sorted(tag_stats.items(), key=lambda x: x[1])
    labels = [_trim_label(k) for k, _ in pairs]
    values = [v for _, v in pairs]
    n = len(labels)
    colors = [OKABE_ITO[i % len(OKABE_ITO)] for i in range(n)]

    fig, ax = plt.subplots(figsize=(5.5, max(2.8, n * 0.5)))

    bars = ax.barh(labels, values, color=colors, height=0.65,
                   edgecolor="white", linewidth=0.6)

    # 값 레이블
    for bar, val in zip(bars, values):
        ax.text(
            bar.get_width() + max(values) * 0.02,
            bar.get_y() + bar.get_height() / 2,
            f"{val}건", va="center", ha="left", fontsize=8.5, color="#333333",
        )

    ax.set_xlabel("태그 수 (논문당 복수 태그 포함)", fontsize=10)
    ax.set_title("기술 분류별 태그 분포", pad=10)
    ax.set_xlim(0, max(values) * 1.22)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", alpha=0.25, linewidth=0.5, color="#aaaaaa")

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    logger.info("tag chart → %s", out_path)
    return out_path


# ── 차트 2: 저널별 분포 ──────────────────────────────────────────────────────
def make_journal_chart(journal_stats: dict, out_path: Path, top_n: int = 12) -> Path | None:
    """저널별 논문 수 TOP N — 수평 막대"""
    if not journal_stats:
        return None

    _pub_style()

    items = sorted(journal_stats.items(), key=lambda x: x[1], reverse=True)[:top_n]
    items = sorted(items, key=lambda x: x[1])  # 오름차순 (차트 상단이 최대)
    labels = [_trim_label(k) for k, _ in items]
    values = [v for _, v in items]
    n = len(labels)

    fig, ax = plt.subplots(figsize=(5.5, max(2.8, n * 0.52)))

    bars = ax.barh(labels, values, color=COLOR_PRIMARY, height=0.65,
                   alpha=0.88, edgecolor="white", linewidth=0.6)

    for bar, val in zip(bars, values):
        ax.text(
            bar.get_width() + max(values) * 0.02,
            bar.get_y() + bar.get_height() / 2,
            f"{val}편", va="center", ha="left", fontsize=8.5, color="#333333",
        )

    ax.set_xlabel("논문 수", fontsize=10)
    ax.set_title(f"저널별 논문 분포  (TOP {n})", pad=10)
    ax.set_xlim(0, max(values) * 1.25)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", alpha=0.25, linewidth=0.5, color="#aaaaaa")

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    logger.info("journal chart → %s", out_path)
    return out_path


# ── 차트 3: 수집 요약 도넛 차트 ──────────────────────────────────────────────
def make_summary_donut(journal_num: int, preprint_num: int, out_path: Path) -> Path | None:
    """저널 논문 vs 프리프린트 비율 도넛 차트"""
    total = journal_num + preprint_num
    if total == 0:
        return None

    _pub_style()

    sizes  = [journal_num, preprint_num]
    labels = [f"저널 논문\n{journal_num}편", f"프리프린트\n{preprint_num}편"]
    colors = [COLOR_PRIMARY, COLOR_ACCENT]

    fig, ax = plt.subplots(figsize=(3.6, 3.2))

    wedges, texts, autotexts = ax.pie(
        sizes,
        labels=labels,
        colors=colors,
        explode=(0.04, 0.04),
        autopct="%1.0f%%",
        startangle=90,
        wedgeprops=dict(width=0.55, edgecolor="white", linewidth=2.5),
        textprops=dict(fontsize=9),
    )
    for at in autotexts:
        at.set_fontsize(10)
        at.set_fontweight("bold")
        at.set_color("white")

    ax.set_title(f"총 수집 논문  {total}편", pad=14)

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    logger.info("donut chart → %s", out_path)
    return out_path


# ── 공개 진입점 ───────────────────────────────────────────────────────────────
def generate_charts(analysis: dict, charts_dir: Path) -> dict[str, Path]:
    """
    분석 결과에서 차트 3종 생성.
    반환: {'tags': Path, 'journals': Path, 'summary': Path}  (생성 실패 시 키 누락)
    """
    charts_dir.mkdir(parents=True, exist_ok=True)

    tag_stats     = analysis.get("tag_stats", {})
    journal_stats = analysis.get("journal_stats", {})
    papers        = analysis.get("papers", [])
    preprints     = analysis.get("featured_preprints", [])

    journal_num  = sum(1 for p in papers if not p.get("is_preprint"))
    preprint_num = len(preprints)

    result: dict[str, Path] = {}

    try:
        p = make_tag_chart(tag_stats, charts_dir / "chart_tags.png")
        if p:
            result["tags"] = p
    except Exception as e:
        logger.warning("tag chart 생성 실패: %s", e)

    try:
        p = make_journal_chart(journal_stats, charts_dir / "chart_journals.png")
        if p:
            result["journals"] = p
    except Exception as e:
        logger.warning("journal chart 생성 실패: %s", e)

    try:
        p = make_summary_donut(journal_num, preprint_num, charts_dir / "chart_summary.png")
        if p:
            result["summary"] = p
    except Exception as e:
        logger.warning("summary donut 생성 실패: %s", e)

    return result
