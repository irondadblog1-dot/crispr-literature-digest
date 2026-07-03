"""
저널 목록, 검색 키워드, 전역 설정값
"""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# API 키
NCBI_API_KEY = os.getenv("NCBI_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS", "")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "")
GMAIL_RECIPIENT = os.getenv("GMAIL_RECIPIENT", "")
NOTION_API_KEY = os.getenv("NOTION_API_KEY", "")
NOTION_DATABASE_ID = os.getenv("NOTION_DATABASE_ID", "")
NOTION_WEEKLY_PAGE_ID = os.getenv("NOTION_WEEKLY_PAGE_ID", "")

# 출력/로그 경로
OUTPUTS_DIR = BASE_DIR / "outputs"
LOGS_DIR = BASE_DIR / "logs"
OUTPUTS_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)

# 직전 주 선정 논문 이력 파일
HISTORY_PATH = OUTPUTS_DIR / "selected_history.json"

# PubMed 검색 키워드
SEARCH_QUERY = (
    "(CRISPR OR \"base editing\" OR \"prime editing\" OR \"gene editing\" "
    "OR \"genome editing\" OR \"Cas9\" OR \"Cas12\" OR \"Cas13\" "
    "OR \"adenine base editor\" OR \"cytosine base editor\" OR \"epigenome editing\")"
)

# IF ≥ 30 저널 목록 — PubMed 저널명 정확히 일치 (대소문자 무관, 괄호 부가설명 제거 후 비교)
# 각 항목은 PubMed 'Journal/Title' 필드값과 일치해야 함
# BioRxiv / MedRxiv 는 _is_target_journal()에서 별도로 항상 통과
HIGH_IMPACT_JOURNALS = [
    # Nature 계열 (IF ≥ 30 확인)
    "Nature",                                    # ~50
    "Nature Medicine",                           # ~82
    "Nature Biotechnology",                      # ~68
    "Nature Methods",                            # ~47
    "Nature Genetics",                           # ~31
    "Nature Reviews Cancer",                     # ~82
    "Nature Reviews Genetics",                   # ~46
    "Nature Reviews Molecular Cell Biology",     # ~94
    "Nature Reviews Drug Discovery",             # ~120
    "Nature Immunology",                         # ~30
    # Science 계열
    "Science",                                   # ~44
    # Cell 계열 (IF ≥ 30)
    "Cell",                                      # ~66
    "Cancer Cell",                               # ~50
    "Cell Research",                             # ~44
    "Cell Host & Microbe",                       # ~31
    "Immunity",                                  # ~43
    # 의학 최상위
    "The New England Journal of Medicine",       # ~176
    "New England Journal of Medicine",
    "The Lancet",                                # ~168
    "Lancet",
    "JAMA",                                      # ~157
    "BMJ",                                       # ~107
    "The BMJ",
]

# 기술 분류 태그 (Claude 분석 시 사용)
TECH_CATEGORIES = [
    "CRISPR-Cas9",
    "Base Editing",
    "Prime Editing",
    "Epigenome Editing",
    "CRISPR Delivery",
    "Clinical Application",
    "In Vivo Therapy",
    "Off-target Analysis",
    "New CRISPR Tool",
    "Gene Regulation",
    "Other",
]

# BioRxiv/MedRxiv 검색 카테고리
BIORXIV_CATEGORIES = [
    "genomics",
    "molecular biology",
    "genetics",
    "cell biology",
    "synthetic biology",
]

# Claude 모델 설정
CLAUDE_MODEL = "claude-sonnet-4-6"

# 재시도 설정
MAX_RETRIES = 3
RETRY_DELAY = 5  # 초
