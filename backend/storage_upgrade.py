"""Upgrade existing MySQL credentials and optionally import an old preview file."""
from contextlib import closing
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert

from models import StorageKeyCheck, YoutubeExportPreview, YoutubeToken
from token_crypto import PREFIX, prepare_key, seal, unseal


def upgrade_tokens(sessions):
    with sessions.begin() as db:
        name = "youtube-oauth-v1"
        known = db.get(StorageKeyCheck, name)
        prepare_key(existing=known is not None)
        marker = insert(StorageKeyCheck).values(name=name, verifier=seal(name))
        db.execute(marker.on_duplicate_key_update(name=StorageKeyCheck.name))
        verifier = db.scalar(select(StorageKeyCheck.verifier).where(
            StorageKeyCheck.name == name
        ).with_for_update())
        if unseal(verifier) != name:
            raise RuntimeError("MySQL 토큰 암호화 키를 확인하세요.")
        for row in db.scalars(select(YoutubeToken).with_for_update()):
            if not row.sealed_credentials.startswith(PREFIX):
                row.set_credentials(row.sealed_credentials, row.legacy_refresh, row.legacy_secret)


def import_previews(sessions, source):
    import sqlite3  # Read-only bridge for installations predating the MySQL store.

    source_uri = Path(source).expanduser().resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(source_uri, uri=True)) as old, sessions.begin() as db:
        old.row_factory = sqlite3.Row
        rows = old.execute("SELECT id, owner, expires_at, preview, state, result FROM youtube_export_previews")
        for row in rows:
            stmt = insert(YoutubeExportPreview).values(**dict(row))
            db.execute(stmt.on_duplicate_key_update(id=YoutubeExportPreview.id))
