"""Password-protected API credentials for local team installations."""

import base64
import json
import os
import tempfile
from getpass import getpass
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


KEY_FILE = Path.home() / ".team5-playlist" / "api-keys.enc"
KEY_NAMES = ("OPENAI_API_KEY", "YOUTUBE_API_KEY")


def cipher(password, salt):
    kdf = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8"))))


def read_keys(password):
    payload = KEY_FILE.read_bytes()
    try:
        return json.loads(cipher(password, payload[:16]).decrypt(payload[16:]))
    except (InvalidToken, ValueError):
        raise SystemExit("API 키 저장소를 열 수 없습니다. 암호와 파일을 확인하세요.") from None


def configure():
    existing = KEY_FILE.exists()
    password = getpass("API 키 저장소 암호: ")
    if not password:
        raise SystemExit("저장소 암호를 입력하세요.")
    keys = read_keys(password) if existing else {}
    if not existing and password != getpass("저장소 암호 다시 입력: "):
        raise SystemExit("저장소 암호가 일치하지 않습니다.")
    for name in KEY_NAMES:
        value = getpass(f"{name} (빈 입력은 건너뜀): ").strip()
        if value:
            keys[name] = value
    if not keys:
        raise SystemExit("입력한 API 키가 없습니다.")
    salt = os.urandom(16)
    payload = salt + cipher(password, salt).encrypt(json.dumps(keys).encode("utf-8"))
    KEY_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=KEY_FILE.parent, delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        tmp_path.write_bytes(payload)
        tmp_path.replace(KEY_FILE)
    finally:
        tmp_path.unlink(missing_ok=True)
    print("API 키를 사용자 홈 폴더에 암호화해 저장했습니다.")


def load_for_backend():
    if KEY_FILE.is_file():
        keys = read_keys(getpass("API 키 저장소 암호: "))
        for name in KEY_NAMES:
            if name in keys:
                os.environ[name] = keys[name]
