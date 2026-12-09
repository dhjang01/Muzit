"""Protect Google OAuth credentials at rest with an installation-specific key."""
import json
import os
import tempfile
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

PREFIX = "team5:v1:"


@lru_cache(maxsize=1)
def token_cipher():
    configured = os.environ.get("TEAM5_TOKEN_ENCRYPTION_KEY")
    if configured is not None:
        return Fernet(configured)
    return Fernet(key_path().read_bytes().strip())


def key_path():
    return Path.home() / ".team5-playlist" / "youtube-token.key"


def prepare_key(*, existing):
    if "TEAM5_TOKEN_ENCRYPTION_KEY" in os.environ or key_path().exists():
        token_cipher()
        return
    if existing:
        raise RuntimeError("이 MySQL DB에 연결했던 백엔드의 토큰 암호화 키를 복원하세요.")
    path = key_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Publish a complete key without replacing another worker's key.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
        tmp.write(Fernet.generate_key())
    try:
        os.link(temporary, path)
    except FileExistsError:
        pass
    finally:
        temporary.unlink(missing_ok=True)
    token_cipher()


def seal(data):
    raw = json.dumps(data, ensure_ascii=False).encode()
    return PREFIX + token_cipher().encrypt(raw).decode("ascii")


def unseal(value):
    if not value.startswith(PREFIX):
        raise RuntimeError("저장된 OAuth 인증정보의 형식을 확인하세요.")
    try:
        return json.loads(token_cipher().decrypt(value[len(PREFIX):].encode()))
    except InvalidToken:
        raise RuntimeError("저장된 인증정보를 열 수 없습니다. 기존 토큰 암호화 키를 확인하세요.") from None
