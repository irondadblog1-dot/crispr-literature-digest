"""
Claude API를 사용하여 논문별 한국어 요약 + 기술분류 + 전체 트렌드 분석
"""

import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path

import anthropic

from config import (
    ANTHROPIC_API_KEY, CLAUDE_MODEL, TECH_CATEGORIES,
    OUTPUTS_DIR, MAX_RETRIES, RETRY_DELAY
)

logger = logging.getLogger(__name__)

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def _call_claude(prompt: str, max_tokens: int = 1024) -> str:
    for attempt in range(MAX_RETRIES):
        try:
            msg = client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}],
            )
            if not msg.content:
                raise ValueError("empty response from Claude API")
            return msg.content[0].text
        except anthropic.APIError as e:
            if attempt < MAX_RETRIES - 1:
                logger.warning(f"Claude API 오류 (시도 {attempt+1}/{MAX_RETRIES}): {e}")
                time.sleep(RETRY_DELAY)
            else:
                raise


def summarize_paper(paper: dict) -> dict:
    """논문 한 편의 한국어 요약 + 기술 분류 태그 생성."""
    title = paper.get("title", "")
    abstract = paper.get("abstract", "")

    if not abstract:
        return {**paper, "summary_ko": "(초록 없음)", "tech_tags": ["Other"]}

    categories_str = ", ".join(TECH_CATEGORIES)
    prompt = f"""아래 논문의 초록을 읽고 다음 두 가지를 JSON으로 반환해주세요.

제목: {title}
초록: {abstract[:2000]}

반환 형식 (JSON만, 설명 없이):
{{
  "summary_ko": "3줄 이내 한국어 요약. 무엇을 했는지, 어떤 방법을 썼는지, 핵심 결과가 무엇인지.",
  "tech_tags": ["해당하는 태그 1~3개 선택: {categories_str}"]
}}"""

    try:
        response = _call_claude(prompt, max_tokens=512)
        # JSON 파싱
        start = response.find("{")
        end = response.rfind("}") + 1
        parsed = json.loads(response[start:end])
        return {
            **paper,
            "summary_ko": parsed.get("summary_ko", ""),
            "tech_tags": parsed.get("tech_tags", ["Other"]),
        }
    except Exception as e:
        logger.warning(f"논문 요약 오류 ({title[:50]}): {e}")
        return {**paper, "summary_ko": "(요약 생성 실패)", "tech_tags": ["Other"]}


def analyze_weekly_trends(papers: list[dict]) -> str:
    """이번 주 전체 논문 대상 트렌드 분석 한국어 리포트 생성."""
    if not papers:
        return "이번 주 수집된 논문이 없습니다."

    # _number 기준 오름차순 정렬 → Claude가 비순차 번호로 혼란 없도록
    sorted_papers = sorted(papers[:50], key=lambda p: p.get("_number", 9999))

    # 번호 → 제목 매핑 테이블 (Claude 참조용)
    mapping_lines = [
        f"[{p.get('_number', '?')}] {p.get('title', '')}"
        for p in sorted_papers
    ]
    mapping_text = "\n".join(mapping_lines)

    # 논문 상세 목록
    paper_summaries = []
    for p in sorted_papers:
        num = p.get("_number", "?")
        paper_summaries.append(
            f"[{num}] [{p.get('journal','')}] {p.get('title','')}\n"
            f"   태그: {', '.join(p.get('tech_tags', []))}\n"
            f"   요약: {p.get('summary_ko', '')}"
        )
    papers_text = "\n".join(paper_summaries)

    prompt = f"""아래는 이번 주 주요 저널에 발표된 CRISPR 및 유전자편집 관련 논문 목록입니다.

=== 논문 번호 매핑 테이블 (리포트 전체에서 사용하는 고유 번호) ===
{mapping_text}
=================================================================

아래 상세 목록을 참고하여 트렌드 분석을 작성해주세요.
논문을 언급할 때는 반드시 위 매핑 테이블의 [번호]를 그대로 사용해야 합니다.
절대로 번호를 임의로 바꾸거나 새로 매기지 마세요.
(올바른 예: "[3] 논문은 ...", 잘못된 예: "논문 1번은 ...", "첫 번째 논문은 ...")

=== 논문 상세 목록 ===
{papers_text}

위 논문들을 분석하여 다음 형식으로 **한국어** 트렌드 분석을 작성해주세요:

## 이번 주 주요 트렌드

### 1. 핵심 기술 동향 (3~5가지)
- 이번 주 가장 많이 다뤄진 기술과 그 의미

### 2. 주목할 논문 (2~3편)
- 특히 중요하거나 영향력 있어 보이는 논문과 이유 (반드시 [번호] 형식 사용)

### 3. 임상/치료 응용 현황
- 임상 적용 관련 논문이 있다면 요약

### 4. 향후 연구 트렌드
- 현재 데이터 기반 향후 연구 트렌드 분석 (한두 가지)

분석은 전문적이되, 기술 배경 없이도 이해할 수 있도록 쉽게 작성해주세요."""

    try:
        return _call_claude(prompt, max_tokens=4096)
    except Exception as e:
        logger.error(f"트렌드 분석 오류: {e}")
        return "트렌드 분석 생성에 실패했습니다."


def _parse_scores(response: str, total: int, n: int) -> list[int]:
    """Claude 점수 응답에서 상위 N편 인덱스 추출. markdown 코드블록 자동 제거."""
    # ```json ... ``` 코드블록 제거
    cleaned = re.sub(r"```[a-z]*\n?", "", response).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}") + 1
    if start == -1 or end == 0:
        raise ValueError(f"JSON 블록 없음 (응답 길이: {len(response)})")
    parsed = json.loads(cleaned[start:end])
    scores = parsed.get("scores", [])
    valid = [(int(num), int(sc)) for num, sc in scores if 1 <= int(num) <= total]
    if not valid:
        raise ValueError("유효한 점수 항목 없음")
    sorted_pairs = sorted(valid, key=lambda x: x[1], reverse=True)
    return [num - 1 for num, _ in sorted_pairs[:n]]


def _select_top_preprints(preprints: list[dict], n: int = 5) -> list[dict]:
    """점수제로 프리프린트 TOP N 선별 (최대 3회 재시도, 실패 시 키워드 점수 fallback).

    점수 기준 (최대 12점):
      기술적 도약      +3점  수치 성능 향상 또는 first/novel/unprecedented 등 최초 명시
      신기술·신도구     +2점  새로운 Cas, base/prime editor, recombinase, transposon, delivery
      다중 모델 검증    +2점  인간 세포 또는 동물 모델 포함 (세포주만이면 0점)
      메커니즘 규명     +2점  작동 원리 설명 포함 (cryo-EM 등 구조 분석 추가 시 +1점)
      임상 연결성      +2점  AAV/LNP 등 임상 delivery 또는 안전성 데이터 포함
    """
    if not preprints:
        return []
    if len(preprints) <= n:
        return preprints

    paper_list = "\n".join(
        f"{i+1}. {p.get('title', '')}\n"
        f"   요약: {p.get('summary_ko', '')[:150]}"
        for i, p in enumerate(preprints)
    )

    prompt = f"""Score each preprint below using these criteria (apply independently):
- Technical leap +3: quantitative performance improvement, or "first"/"novel"/"unprecedented" explicitly stated
- New tool/technology +2: new Cas protein, base/prime editor, recombinase, transposon, or delivery method
- Multi-model validation +2: human cells OR animal model included (cell line only = 0)
- Mechanism elucidation +2: explains how it works; +1 extra if cryo-EM or structural analysis mentioned
- Clinical relevance +2: uses AAV/LNP or clinically validated delivery, or includes safety data

Papers:
{paper_list}

Output ONLY valid JSON, no explanation, no markdown:
{{"scores":[[1,score],[2,score],[3,score],...[{len(preprints)},score]]}}"""

    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            response = _call_claude(prompt, max_tokens=600)
            indices = _parse_scores(response, len(preprints), n)
            logger.info(f"프리프린트 점수 선별 완료 (시도 {attempt+1})")
            return [preprints[i] for i in indices]
        except Exception as e:
            last_error = e
            logger.warning(f"프리프린트 선별 오류 (시도 {attempt+1}/{MAX_RETRIES}): {e}")
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY)

    logger.warning(f"프리프린트 선별 {MAX_RETRIES}회 모두 실패 → 키워드 점수 fallback")
    return _fallback_select(preprints, n)


def _fallback_select(preprints: list[dict], n: int) -> list[dict]:
    """Claude 선별 실패 시: 동일한 5가지 기준을 키워드로 근사 채점."""
    def score(p: dict) -> int:
        text = (
            p.get("title", "") + " " +
            p.get("summary_ko", "") + " " +
            p.get("abstract", "")
        ).lower()
        s = 0
        # 기술적 도약 +3
        if any(k in text for k in ("first ", "novel ", "unprecedented", "outperform", "superior", "% improvement", "-fold")):
            s += 3
        # 신기술·신도구 +2
        if any(k in text for k in ("new cas", "novel cas", "base editor", "prime editor",
                                    "recombinase", "transposon", "delivery system", "lnp", "aav")):
            s += 2
        # 다중 모델 검증 +2
        if any(k in text for k in ("mouse", "mice", "rat ", "primate", "in vivo",
                                    "patient", "organoid", "animal model")):
            s += 2
        # 메커니즘 규명 +2 (+1 for cryo-EM)
        if any(k in text for k in ("mechanism", "structural", "binding domain", "active site")):
            s += 2
        if "cryo-em" in text or "cryo em" in text:
            s += 1
        # 임상 연결성 +2
        if any(k in text for k in ("aav", "lnp", "lipid nanoparticle", "clinical trial",
                                    "safety", "off-target", "therapeutic")):
            s += 2
        return s

    return sorted(preprints, key=score, reverse=True)[:n]


def analyze_papers(papers: list[dict]) -> dict:
    """전체 분석 실행: 논문별 요약 + 트렌드 분석 + 프리프린트 TOP 5 선택."""
    logger.info(f"=== 논문 분석 시작: {len(papers)}편 ===")

    # 논문별 요약 (배치 처리)
    analyzed_papers = []
    for i, paper in enumerate(papers):
        logger.info(f"논문 요약 중 ({i+1}/{len(papers)}): {paper.get('title', '')[:60]}")
        analyzed = summarize_paper(paper)
        analyzed_papers.append(analyzed)
        time.sleep(0.3)  # API 부하 방지

    # 저널 논문 / 프리프린트 분리
    journal_papers = [p for p in analyzed_papers if not p.get("is_preprint")]
    preprint_papers = [p for p in analyzed_papers if p.get("is_preprint")]

    # 프리프린트 TOP 5 선택
    featured_preprints = []
    if preprint_papers:
        logger.info(f"프리프린트 {len(preprint_papers)}편 중 TOP 5 선택 중...")
        featured_preprints = _select_top_preprints(preprint_papers, n=5)

    # 전역 번호 사전 부여 (generate_report.py와 동일한 카테고리 정렬 기준)
    _by_tag: dict[str, list[dict]] = {}
    for p in journal_papers:
        primary = (p.get("tech_tags") or ["Other"])[0]
        _by_tag.setdefault(primary, []).append(p)
    _counter = 1
    for _cat in sorted(_by_tag.keys()):
        for p in _by_tag[_cat]:
            p["_number"] = _counter
            _counter += 1
    for p in featured_preprints:
        p["_number"] = _counter
        _counter += 1

    # 트렌드 분석 (저널 논문 + featured 프리프린트 기준)
    logger.info("트렌드 분석 생성 중...")
    trend_analysis = analyze_weekly_trends(journal_papers + featured_preprints)

    # 태그별 통계 (저널 논문만)
    tag_counts: dict[str, int] = {}
    for p in journal_papers:
        for tag in p.get("tech_tags", []):
            tag_counts[tag] = tag_counts.get(tag, 0) + 1

    # 저널별 통계 (저널 논문만)
    journal_counts: dict[str, int] = {}
    for p in journal_papers:
        journal = p.get("journal", "Unknown")
        journal_counts[journal] = journal_counts.get(journal, 0) + 1

    result = {
        "generated_at": datetime.now().isoformat(),
        "total_papers": len(analyzed_papers),
        "papers": analyzed_papers,           # 전체 (Notion 동기화용)
        "featured_preprints": featured_preprints,  # TOP 5 (리포트용)
        "trend_analysis": trend_analysis,
        "tag_stats": dict(sorted(tag_counts.items(), key=lambda x: -x[1])),
        "journal_stats": dict(sorted(journal_counts.items(), key=lambda x: -x[1])),
    }

    logger.info(f"=== 분석 완료: 저널 {len(journal_papers)}편 + 프리프린트 TOP {len(featured_preprints)}편 ===")
    return result


def save_analysis(analysis: dict, date_str: str = None) -> Path:
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")
    output_path = OUTPUTS_DIR / f"analyzed_{date_str}.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(analysis, f, ensure_ascii=False, indent=2)
    logger.info(f"분석 결과 저장: {output_path}")
    return output_path


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    date_str = datetime.now().strftime("%Y%m%d")
    papers_path = OUTPUTS_DIR / f"papers_{date_str}.json"

    if not papers_path.exists():
        print(f"오류: {papers_path} 파일이 없습니다. fetch_papers.py를 먼저 실행하세요.")
        sys.exit(1)

    with open(papers_path, encoding="utf-8") as f:
        papers = json.load(f)

    analysis = analyze_papers(papers)
    path = save_analysis(analysis)
    print(f"\n분석 완료: {analysis['total_papers']}편 → {path}")
    print(f"\n기술 태그 분포: {analysis['tag_stats']}")
