import hashlib
import re

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader


session_header = APIKeyHeader(name="X-Team5-Session", auto_error=False)


def require_test_session(token: str | None = Security(session_header)) -> str:
    if token is None or re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is None:
        raise HTTPException(status_code=401, detail="테스트 세션이 필요합니다. 앱에서 다시 시도해 주세요.")
    return hashlib.sha256(token.encode("ascii")).hexdigest()[:48]
