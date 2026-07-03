"""
로컬 HTTP 서버 — 이메일의 "Notion에 저장" 버튼 요청 처리
실행: python tools/notion_server.py
포트: 8765 (이 컴퓨터에서 이메일을 열 때 버튼이 동작함)
"""

import base64
import json
import logging
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, str(Path(__file__).parent))

from sync_notion import setup_notion_db, _create_paper_db_entry, _get_existing_dois

logger = logging.getLogger(__name__)
PORT = 8765

_CSS = """
body{font-family:-apple-system,Arial,sans-serif;max-width:520px;margin:60px auto;
     text-align:center;color:#1a1a2e;padding:24px;}
h2{color:#0f3460;} .ok{color:#2e7d32;} .warn{color:#e65100;} .err{color:#c62828;}
a{color:#0f3460;} .btn{display:inline-block;background:#0f3460;color:white;
  padding:8px 20px;border-radius:6px;text-decoration:none;margin-top:16px;}
"""


class NotionSaveHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/save":
            self._handle_save(parse_qs(parsed.query))
        elif parsed.path == "/health":
            self._respond(200, "ok", "Notion 저장 서버 실행 중", "서버가 정상 작동 중입니다.")
        else:
            self._respond(404, "err", "Not Found", "")

    def _handle_save(self, params: dict):
        data_b64 = params.get("d", [""])[0]
        if not data_b64:
            self._respond(400, "err", "오류", "데이터가 없습니다.")
            return
        try:
            # base64 패딩 보정 후 디코딩
            padded = data_b64 + "=" * (-len(data_b64) % 4)
            paper = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        except Exception as e:
            self._respond(400, "err", "디코딩 오류", str(e))
            return

        title = paper.get("title", "(제목 없음)")
        doi = paper.get("doi", "")

        try:
            existing_dois = _get_existing_dois()
            if doi and doi in existing_dois:
                self._respond(200, "warn", "이미 저장된 논문",
                              f'<p>"{title}"</p><p>이미 Notion DB에 저장되어 있습니다.</p>')
                return

            ok = _create_paper_db_entry(paper)
            if ok:
                self._respond(200, "ok", "저장 완료",
                              f'<p>"{title}"</p><p>Notion DB에 저장되었습니다.</p>')
            else:
                self._respond(500, "err", "저장 실패", "Notion API 오류. 로그를 확인하세요.")
        except Exception as e:
            logger.error(f"Notion 저장 오류: {e}")
            self._respond(500, "err", "오류 발생", str(e))

    def _respond(self, code: int, cls: str, title: str, body: str):
        html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>{title}</title><style>{_CSS}</style></head>
<body><h2 class="{cls}">{title}</h2>{body}
<br><a class="btn" href="javascript:window.close()">창 닫기</a>
</body></html>"""
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(html.encode("utf-8"))

    def log_message(self, fmt, *args):
        logger.info(fmt % args)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s"
    )
    logger.info("Notion DB 컬럼 확인 중...")
    setup_notion_db()
    print(f"\nNotion 저장 서버 시작: http://localhost:{PORT}")
    print("이메일의 'Notion에 저장' 버튼이 이 서버로 요청을 보냅니다.")
    print("서버 종료: Ctrl+C\n")
    server = HTTPServer(("localhost", PORT), NotionSaveHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n서버 종료됨.")
