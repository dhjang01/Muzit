from getpass import getpass
import os
import argparse

import uvicorn


def main():
    from local_api_keys import configure, load_for_backend

    parser = argparse.ArgumentParser()
    parser.add_argument("--setup-api-keys", action="store_true")
    parser.add_argument("--import-previews", metavar="OLD_SQLITE_FILE")
    args = parser.parse_args()
    if args.setup_api_keys:
        configure()
        return
    load_for_backend()
    password = getpass("MySQL root 비밀번호: ")
    if not password:
        raise SystemExit("비밀번호가 입력되지 않았습니다. 명령을 다시 실행해 주세요.")
    os.environ["DB_PASSWORD"] = password
    if args.import_previews:
        from database import SessionLocal, engine
        from models import YoutubeExportPreview
        from storage_upgrade import import_previews
        YoutubeExportPreview.__table__.create(engine, checkfirst=True)
        import_previews(SessionLocal, args.import_previews)
        print("기존 미리보기 이전 완료. 이제 평소대로 서버를 실행하세요.")
        return
    uvicorn.run("main:app", host="127.0.0.1", port=8000, access_log=False)


if __name__ == "__main__":
    main()
