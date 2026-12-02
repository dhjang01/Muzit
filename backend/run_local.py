from getpass import getpass
import os

import uvicorn


def main():
    password = getpass("MySQL root 비밀번호: ")
    if not password:
        raise SystemExit("비밀번호가 입력되지 않았습니다. 명령을 다시 실행해 주세요.")
    os.environ["DB_PASSWORD"] = password
    uvicorn.run("main:app", host="127.0.0.1", port=8000, access_log=False)


if __name__ == "__main__":
    main()
