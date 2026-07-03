"""
Notion REST API로 논문 DB 행 추가 + 주간 요약 페이지 생성
"""

import json
import logging
import time
from datetime import datetime
from pathlib import Path

import requests

from config import (
    NOTION_API_KEY, NOTION_DATABASE_ID, NOTION_WEEKLY_PAGE_ID,
    OUTPUTS_DIR, MAX_RETRIES, RETRY_DELAY
)

logger = logging.getLogger(__name__)

NOTION_VERSION = "2022-06-28"
HEADERS = {
    "Authorization": f"Bearer {NOTION_API_KEY}",
    "Content-Type": "application/json",
    "Notion-Version": NOTION_VERSION,
}


def _notion_request(method: str, endpoint: str, payload: dict = None) -> dict:
    url = f"https://api.notion.com/v1/{endpoint}"
    for attempt in range(MAX_RETRIES):
        try:
            resp = requests.request(method, url, headers=HEADERS, json=payload, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            if attempt < MAX_RETRIES - 1:
                logger.warning(f"Notion API 오류 (시도 {attempt+1}/{MAX_RETRIES}): {e}")
                time.sleep(RETRY_DELAY)
            else:
                raise


def setup_notion_db() -> bool:
    """Notion DB에 필요한 컬럼이 없으면 자동 추가."""
    try:
        resp = requests.get(
            f"https://api.notion.com/v1/databases/{NOTION_DATABASE_ID}",
            headers=HEADERS, timeout=15
        )
        resp.raise_for_status()
        existing_props = set(resp.json().get("properties", {}).keys())

        needed = {
            "저널": {"select": {}},
            "날짜": {"date": {}},
            "DOI": {"rich_text": {}},
            "한국어 요약": {"rich_text": {}},
            "기술 분류": {"multi_select": {}},
            "저자": {"rich_text": {}},
            "프리프린트": {"checkbox": {}},
            "소스": {"select": {}},
            "URL": {"url": {}},
        }
        to_add = {k: v for k, v in needed.items() if k not in existing_props}

        if to_add:
            patch_resp = requests.patch(
                f"https://api.notion.com/v1/databases/{NOTION_DATABASE_ID}",
                headers=HEADERS, json={"properties": to_add}, timeout=15
            )
            patch_resp.raise_for_status()
            logger.info(f"Notion DB 컬럼 추가: {list(to_add.keys())}")
        else:
            logger.info("Notion DB 컬럼 설정 완료 (추가 불필요)")
        return True
    except Exception as e:
        logger.error(f"Notion DB 설정 실패: {e}")
        return False


def _get_existing_dois() -> set[str]:
    """DB에 이미 존재하는 DOI 목록 조회 (중복 방지)."""
    existing = set()
    has_more = True
    start_cursor = None

    while has_more:
        payload = {"page_size": 100}
        if start_cursor:
            payload["start_cursor"] = start_cursor

        try:
            result = _notion_request("POST", f"databases/{NOTION_DATABASE_ID}/query", payload)
            for page in result.get("results", []):
                props = page.get("properties", {})
                doi_prop = props.get("DOI", {})
                doi_texts = doi_prop.get("rich_text", [])
                if doi_texts:
                    existing.add(doi_texts[0]["text"]["content"])

            has_more = result.get("has_more", False)
            start_cursor = result.get("next_cursor")
        except Exception as e:
            logger.warning(f"기존 DOI 조회 실패: {e}")
            break

    return existing


def _create_paper_db_entry(paper: dict) -> bool:
    """논문 한 편을 Notion DB에 행으로 추가."""
    tags = paper.get("tech_tags", ["Other"])
    authors_str = ", ".join(paper.get("authors", []))

    properties = {
        "Name": {
            "title": [{"text": {"content": paper.get("title", "")[:2000]}}]
        },
        "저널": {
            "select": {"name": _clean_journal_name(paper.get("journal", "Unknown"))}
        },
        "날짜": {
            "date": {"start": _normalize_date(paper.get("date", ""))}
        },
        "DOI": {
            "rich_text": [{"text": {"content": paper.get("doi", "")[:500]}}]
        },
        "한국어 요약": {
            "rich_text": [{"text": {"content": paper.get("summary_ko", "")[:2000]}}]
        },
        "기술 분류": {
            "multi_select": [{"name": t[:100]} for t in tags[:5]]
        },
        "저자": {
            "rich_text": [{"text": {"content": authors_str[:500]}}]
        },
        "프리프린트": {
            "checkbox": paper.get("is_preprint", False)
        },
        "소스": {
            "select": {"name": paper.get("source", "pubmed")[:100]}
        },
    }

    if paper.get("url"):
        properties["URL"] = {"url": paper["url"][:500]}

    payload = {
        "parent": {"database_id": NOTION_DATABASE_ID},
        "properties": properties,
    }

    try:
        _notion_request("POST", "pages", payload)
        return True
    except Exception as e:
        logger.warning(f"DB 항목 추가 실패 ({paper.get('title','')[:40]}): {e}")
        return False


def _clean_journal_name(name: str) -> str:
    """괄호 안 부가설명 제거 후 최대 100자로 정제."""
    import re as _re
    name = _re.sub(r"\s*\(.*?\)", "", name).strip()
    return name[:100] if name else "Unknown"


def _normalize_date(date_str: str) -> str:
    """다양한 날짜 형식을 YYYY-MM-DD로 통일."""
    if not date_str:
        return datetime.now().strftime("%Y-%m-%d")

    date_str = date_str.strip()

    # YYYY-MM-DD 형식 (숫자만)
    import re as _re
    if _re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        return date_str

    # YYYY-Mon-DD 형식 처리
    months = {
        "Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04",
        "May": "05", "Jun": "06", "Jul": "07", "Aug": "08",
        "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12",
    }
    parts = date_str.split("-")
    if len(parts) == 3:
        year, mon, day = parts
        month_num = months.get(mon, mon)
        return f"{year}-{month_num.zfill(2)}-{day.zfill(2)}"

    # 연도만 있는 경우
    if len(date_str) == 4:
        return f"{date_str}-01-01"

    return datetime.now().strftime("%Y-%m-%d")


def _create_weekly_summary_page(analysis: dict, date_str: str) -> str:
    """주간 요약 페이지를 Notion에 생성 후 page_id 반환."""
    try:
        dt = datetime.strptime(date_str, "%Y%m%d")
        title = f"CRISPR 주간 동향 {dt.strftime('%Y년 %m월 %d일')}"
    except ValueError:
        title = f"CRISPR 주간 동향 {date_str}"

    trend = analysis.get("trend_analysis", "")
    total = analysis.get("total_papers", 0)
    tag_stats = analysis.get("tag_stats", {})
    journal_stats = analysis.get("journal_stats", {})

    # 통계 텍스트
    tag_text = "\n".join(f"  - {t}: {c}편" for t, c in list(tag_stats.items())[:8])
    journal_text = "\n".join(f"  - {j}: {c}편" for j, c in list(journal_stats.items())[:8])

    content_blocks = [
        # 개요 callout
        {
            "object": "block",
            "type": "callout",
            "callout": {
                "rich_text": [{"type": "text", "text": {
                    "content": f"총 {total}편 수집 | 생성: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
                }}],
                "icon": {"emoji": "📊"},
                "color": "blue_background",
            }
        },
        # 트렌드 분석 헤딩
        {
            "object": "block",
            "type": "heading_2",
            "heading_2": {"rich_text": [{"type": "text", "text": {"content": "이번 주 트렌드 분석"}}]}
        },
    ]

    # 트렌드 분석을 단락으로 분할 (2000자 제한)
    for chunk in [trend[i:i+2000] for i in range(0, len(trend), 2000)]:
        content_blocks.append({
            "object": "block",
            "type": "paragraph",
            "paragraph": {"rich_text": [{"type": "text", "text": {"content": chunk}}]}
        })

    # 통계 섹션
    content_blocks += [
        {
            "object": "block",
            "type": "heading_2",
            "heading_2": {"rich_text": [{"type": "text", "text": {"content": "수집 통계"}}]}
        },
        {
            "object": "block",
            "type": "heading_3",
            "heading_3": {"rich_text": [{"type": "text", "text": {"content": "기술 분류별"}}]}
        },
        {
            "object": "block",
            "type": "paragraph",
            "paragraph": {"rich_text": [{"type": "text", "text": {"content": tag_text}}]}
        },
        {
            "object": "block",
            "type": "heading_3",
            "heading_3": {"rich_text": [{"type": "text", "text": {"content": "저널별"}}]}
        },
        {
            "object": "block",
            "type": "paragraph",
            "paragraph": {"rich_text": [{"type": "text", "text": {"content": journal_text}}]}
        },
    ]

    payload = {
        "parent": {"page_id": NOTION_WEEKLY_PAGE_ID},
        "properties": {
            "title": {"title": [{"text": {"content": title}}]}
        },
        "children": content_blocks,
    }

    result = _notion_request("POST", "pages", payload)
    page_id = result.get("id", "")
    logger.info(f"주간 요약 페이지 생성 완료: {title} (ID: {page_id})")
    return page_id


def sync_to_notion(analysis: dict, date_str: str = None) -> dict:
    """분석 결과를 Notion에 동기화 (DB + 주간 페이지)."""
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")

    papers = analysis.get("papers", [])
    logger.info(f"=== Notion 동기화 시작: {len(papers)}편 ===")

    # DB 컬럼 자동 설정
    setup_notion_db()

    # 기존 DOI 조회 (중복 방지)
    existing_dois = _get_existing_dois()
    logger.info(f"기존 DB 항목: {len(existing_dois)}개")

    # 논문 DB 추가
    added = 0
    skipped = 0
    for paper in papers:
        doi = paper.get("doi", "")
        if doi and doi in existing_dois:
            skipped += 1
            continue

        if _create_paper_db_entry(paper):
            added += 1
            if doi:
                existing_dois.add(doi)
        time.sleep(0.3)  # Notion API 부하 방지

    logger.info(f"DB 추가: {added}편 / 중복 스킵: {skipped}편")

    # 주간 요약 페이지 생성 (실패해도 파이프라인 계속)
    weekly_page_id = ""
    try:
        weekly_page_id = _create_weekly_summary_page(analysis, date_str)
    except Exception as e:
        logger.warning(
            f"주간 요약 페이지 생성 실패: {e}\n"
            "Notion Integration이 NOTION_WEEKLY_PAGE_ID 페이지에 연결되어 있는지 확인하세요."
        )

    result = {
        "db_added": added,
        "db_skipped": skipped,
        "weekly_page_id": weekly_page_id,
    }
    logger.info(f"=== Notion 동기화 완료 ===")
    return result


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

    result = sync_to_notion(analysis, date_str)
    print(f"\nNotion 동기화 완료: {result}")
