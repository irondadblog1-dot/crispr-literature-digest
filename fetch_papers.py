"""
PubMed E-utilities + BioRxiv/MedRxiv API에서 지난 7일간 CRISPR 관련 논문 수집
"""

import json
import time
import logging
import requests
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path

from config import (
    NCBI_API_KEY, SEARCH_QUERY, HIGH_IMPACT_JOURNALS,
    OUTPUTS_DIR, MAX_RETRIES, RETRY_DELAY, HISTORY_PATH
)

logger = logging.getLogger(__name__)


def _request_with_retry(url: str, params: dict = None, max_retries: int = MAX_RETRIES) -> requests.Response:
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, params=params, timeout=60)
            resp.raise_for_status()
            return resp
        except requests.RequestException as e:
            if attempt < max_retries - 1:
                logger.warning(f"Request failed (attempt {attempt+1}/{max_retries}): {e}")
                time.sleep(RETRY_DELAY)
            else:
                raise


def _clean_journal_name(name: str) -> str:
    """괄호 안 부가설명 제거 후 소문자·공백 정규화."""
    import re as _re
    name = _re.sub(r"\s*\(.*?\)", "", name).strip()
    return " ".join(name.lower().split())


_TARGET_JOURNAL_NAMES = {_clean_journal_name(j) for j in HIGH_IMPACT_JOURNALS}


def _is_target_journal(journal_name: str) -> bool:
    """정확한 이름 일치 (괄호 제거·소문자 정규화 후 비교).
    BioRxiv/MedRxiv 프리프린트는 항상 통과."""
    source_lower = journal_name.lower()
    if "biorxiv" in source_lower or "medrxiv" in source_lower:
        return True
    return _clean_journal_name(journal_name) in _TARGET_JOURNAL_NAMES


def fetch_pubmed_papers(days_back: int = 7) -> list[dict]:
    """PubMed에서 지난 N일간 CRISPR 논문 수집."""
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days_back)
    date_str_start = start_date.strftime("%Y/%m/%d")
    date_str_end = end_date.strftime("%Y/%m/%d")

    logger.info(f"PubMed 검색: {date_str_start} ~ {date_str_end}")

    # Step 1: ESearch로 PMID 목록 수집
    esearch_params = {
        "db": "pubmed",
        "term": SEARCH_QUERY,
        "datetype": "pdat",
        "mindate": date_str_start,
        "maxdate": date_str_end,
        "retmax": 500,
        "retmode": "json",
        "tool": "crispr_weekly_report",
        "email": "irondadblog1@gmail.com",
    }
    if NCBI_API_KEY:
        esearch_params["api_key"] = NCBI_API_KEY

    resp = _request_with_retry(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        params=esearch_params
    )
    pmids = resp.json()["esearchresult"]["idlist"]
    logger.info(f"PubMed 검색 결과: {len(pmids)}개 PMID")

    if not pmids:
        return []

    # Step 2: EFetch로 상세 정보 수집 (100개씩 배치)
    papers = []
    batch_size = 100
    for i in range(0, len(pmids), batch_size):
        batch = pmids[i:i + batch_size]
        efetch_params = {
            "db": "pubmed",
            "id": ",".join(batch),
            "retmode": "xml",
            "rettype": "abstract",
            "tool": "crispr_weekly_report",
            "email": "irondadblog1@gmail.com",
        }
        if NCBI_API_KEY:
            efetch_params["api_key"] = NCBI_API_KEY

        resp = _request_with_retry(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
            params=efetch_params
        )
        papers.extend(_parse_pubmed_xml(resp.text))
        time.sleep(0.5)  # API 부하 방지

    # 저널 필터링
    filtered = [p for p in papers if _is_target_journal(p.get("journal", ""))]
    logger.info(f"저널 필터링 후: {len(filtered)}개 논문 (전체 {len(papers)}개 중)")
    return filtered


def _parse_pubmed_xml(xml_text: str) -> list[dict]:
    """PubMed XML 응답을 파싱하여 논문 딕셔너리 목록 반환."""
    papers = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        logger.error(f"XML 파싱 오류: {e}")
        return []

    for article in root.findall(".//PubmedArticle"):
        try:
            paper = _extract_pubmed_article(article)
            if paper:
                papers.append(paper)
        except Exception as e:
            logger.warning(f"논문 파싱 오류: {e}")

    return papers


def _extract_pubmed_article(article) -> dict | None:
    """단일 PubMed 논문 XML 노드에서 데이터 추출."""
    medline = article.find("MedlineCitation")
    if medline is None:
        return None

    pmid_el = medline.find("PMID")
    pmid = pmid_el.text if pmid_el is not None else ""

    art = medline.find("Article")
    if art is None:
        return None

    # 제목
    title_el = art.find("ArticleTitle")
    title = "".join(title_el.itertext()) if title_el is not None else ""

    # 초록
    abstract_texts = art.findall(".//AbstractText")
    abstract = " ".join("".join(el.itertext()) for el in abstract_texts)

    # 저널
    journal_el = art.find("Journal/Title")
    journal = journal_el.text if journal_el is not None else ""

    # 발행일
    pub_date = art.find("Journal/JournalIssue/PubDate")
    date_str = ""
    if pub_date is not None:
        year = pub_date.findtext("Year", "")
        month = pub_date.findtext("Month", "")
        day = pub_date.findtext("Day", "")
        date_str = f"{year}-{month}-{day}".strip("-")

    # 저자 + 교신저자 추출
    import re as _re
    _email_re = _re.compile(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}')

    authors = []
    corresponding_author = ""
    for author in art.findall("AuthorList/Author"):
        last = author.findtext("LastName", "")
        fore = author.findtext("ForeName", "")
        name = f"{last} {fore}".strip()
        if last:
            authors.append(name)
        # 소속에 이메일 있으면 교신저자로 지정 (마지막 발견 우선)
        for aff in author.findall("AffiliationInfo/Affiliation"):
            if aff.text and _email_re.search(aff.text):
                corresponding_author = name
                break

    # 이메일로 못 찾으면 마지막 저자를 교신저자로 추정
    if not corresponding_author and authors:
        corresponding_author = authors[-1]

    # DOI
    doi = ""
    for id_el in article.findall(".//ArticleId"):
        if id_el.get("IdType") == "doi":
            doi = id_el.text or ""
            break

    return {
        "source": "pubmed",
        "pmid": pmid,
        "title": title,
        "abstract": abstract,
        "journal": journal,
        "date": date_str,
        "authors": authors[:5],
        "corresponding_author": corresponding_author,
        "doi": doi,
        "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
        "is_preprint": False,
    }


def fetch_biorxiv_papers(server: str = "biorxiv", days_back: int = 7) -> list[dict]:
    """BioRxiv 또는 MedRxiv에서 지난 N일간 CRISPR 논문 수집."""
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days_back)
    interval = f"{start_date.strftime('%Y-%m-%d')}/{end_date.strftime('%Y-%m-%d')}"

    logger.info(f"{server} 검색: {interval}")

    papers = []
    cursor = 0

    while True:
        url = f"https://api.biorxiv.org/details/{server}/{interval}/{cursor}/json"
        try:
            resp = _request_with_retry(url)
            data = resp.json()
        except Exception as e:
            logger.error(f"{server} API 오류: {e}")
            break

        collection = data.get("collection", [])
        if not collection:
            break

        for item in collection:
            # CRISPR 관련 키워드 필터링
            text = (item.get("title", "") + " " + item.get("abstract", "")).lower()
            keywords = ["crispr", "base edit", "prime edit", "gene edit", "genome edit", "cas9", "cas12"]
            if any(kw in text for kw in keywords):
                papers.append({
                    "source": server,
                    "pmid": "",
                    "title": item.get("title", ""),
                    "abstract": item.get("abstract", ""),
                    "journal": server.capitalize(),
                    "date": item.get("date", ""),
                    "authors": [a.strip() for a in item.get("authors", "").split(";")][:5],
                    "corresponding_author": item.get("author_corresponding", ""),
                    "doi": item.get("doi", ""),
                    "url": f"https://doi.org/{item.get('doi', '')}" if item.get("doi") else "",
                    "is_preprint": True,
                    "biorxiv_version": int(item.get("version", 1)),
                })

        messages = data.get("messages", [])
        total = int(messages[0].get("total", 0)) if messages else 0
        cursor += len(collection)
        if cursor >= total:
            break
        time.sleep(0.5)

    logger.info(f"{server} 결과: {len(papers)}개 논문")
    return papers


def fetch_all_papers(days_back: int = 7) -> list[dict]:
    """모든 소스에서 논문 수집 후 합치기."""
    all_papers = []

    logger.info("=== 논문 수집 시작 ===")

    pubmed = fetch_pubmed_papers(days_back)
    all_papers.extend(pubmed)

    biorxiv = fetch_biorxiv_papers("biorxiv", days_back)
    all_papers.extend(biorxiv)

    medrxiv = fetch_biorxiv_papers("medrxiv", days_back)
    all_papers.extend(medrxiv)

    # DOI 기준 중복 제거
    seen_dois = set()
    unique_papers = []
    for p in all_papers:
        key = p.get("doi") or p.get("pmid") or p.get("title")
        if key and key not in seen_dois:
            seen_dois.add(key)
            unique_papers.append(p)

    logger.info(f"=== 수집 완료: 총 {len(unique_papers)}개 (중복 제거 후) ===")
    return unique_papers


def load_selected_history() -> set[str]:
    """직전 주 selected_history.json 에서 선정 DOI 집합 로드."""
    if not HISTORY_PATH.exists():
        logger.info("이전 선정 이력 없음 (첫 실행)")
        return set()
    with open(HISTORY_PATH, encoding="utf-8") as f:
        data = json.load(f)
    dois = set(data.get("doi_list", []))
    logger.info(f"이전 선정 이력 로드: {len(dois)}개 DOI (기준일: {data.get('date', '?')})")
    return dois


def filter_seen_papers(papers: list[dict], seen_dois: set[str]) -> list[dict]:
    """직전 주 선정 DOI와 일치하는 논문을 제거. DOI 없는 논문은 통과."""
    if not seen_dois:
        return papers
    before = len(papers)
    filtered = [p for p in papers if not (p.get("doi") and p["doi"] in seen_dois)]
    removed = before - len(filtered)
    if removed:
        logger.info(f"직전 주 중복 제거: {removed}편 제외 → {len(filtered)}편 남음")
    return filtered


def save_papers(papers: list[dict], date_str: str = None) -> Path:
    """수집된 논문을 JSON으로 저장."""
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")
    output_path = OUTPUTS_DIR / f"papers_{date_str}.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(papers, f, ensure_ascii=False, indent=2)
    logger.info(f"논문 저장 완료: {output_path}")
    return output_path


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    papers = fetch_all_papers(days_back=7)
    path = save_papers(papers)
    print(f"\n수집 완료: {len(papers)}개 논문 → {path}")
