from sqlalchemy import Column, String, Integer, Text, JSON, TIMESTAMP, ForeignKey
from sqlalchemy.sql import func
from sqlalchemy.dialects.mysql import DOUBLE, LONGTEXT, VARCHAR
from database import Base
from token_crypto import seal, unseal

class Song(Base):
    __tablename__ = "songs"
    song_id = Column(String(50), primary_key=True)
    title = Column(String(255), nullable=False)
    artists = Column(JSON, nullable=False)
    tags = Column(JSON, nullable=True)
    youtube_video_id = Column(String(50), nullable=True)
    created_at = Column(TIMESTAMP, server_default=func.now())

class Recommendation(Base):
    __tablename__ = "recommendations"
    recommendation_id = Column(String(50), primary_key=True)
    activity = Column(String(50), nullable=True)
    mood = Column(String(50), nullable=True)
    favorite_mode = Column(String(20), nullable=False)
    favorite_song_ids = Column(JSON, nullable=False)
    recommended_tracks = Column(JSON, nullable=False)
    created_at = Column(TIMESTAMP, server_default=func.now())

class RecommendationOwner(Base):
    __tablename__ = "recommendation_owners"
    recommendation_id = Column(String(50), ForeignKey("recommendations.recommendation_id", ondelete="CASCADE"), primary_key=True)
    session_id = Column(String(50), nullable=False)

class RerollContext(Base):
    __tablename__ = "reroll_contexts"
    recommendation_id = Column(String(50), ForeignKey("recommendations.recommendation_id", ondelete="CASCADE"), primary_key=True)
    label_ids = Column(JSON, nullable=False)
    profile = Column(JSON, nullable=True)
    seen_ids = Column(JSON, nullable=False)

class YoutubeToken(Base):
    __tablename__ = "youtube_tokens"
    user_id = Column(String(50), primary_key=True)
    sealed_credentials = Column("access_token", Text, nullable=False)
    legacy_refresh = Column("refresh_token", Text, nullable=True)
    token_uri = Column(String(255), nullable=True)
    client_id = Column(String(255), nullable=True)
    legacy_secret = Column("client_secret", String(255), nullable=True)
    scopes = Column(JSON, nullable=True)
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())

    def set_credentials(self, access_token, refresh_token, client_secret):
        self.sealed_credentials = seal(dict(access_token=access_token, refresh_token=refresh_token,
                                            client_secret=client_secret))
        self.legacy_refresh = self.legacy_secret = None

    def credentials(self):
        return unseal(self.sealed_credentials)

    @property
    def access_token(self):
        return self.credentials()["access_token"]


class StorageKeyCheck(Base):
    __tablename__ = "storage_key_checks"
    name = Column(String(32), primary_key=True)
    verifier = Column(Text, nullable=False)


class YoutubeExportPreview(Base):
    __tablename__ = "youtube_export_previews"
    __table_args__ = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}
    id = Column(VARCHAR(32, charset="ascii", collation="ascii_bin"), primary_key=True)
    owner = Column(VARCHAR(64, charset="ascii", collation="ascii_bin"), nullable=False, index=True)
    expires_at = Column(DOUBLE, nullable=False)
    preview = Column(LONGTEXT, nullable=False)
    state = Column(String(12), nullable=False, server_default="ready")
    result = Column(LONGTEXT)


class TasteSurvey(Base):
    __tablename__ = "taste_surveys"
    session_id = Column(String(50), primary_key=True)
    song_ids = Column(JSON, nullable=False)
    artists = Column(JSON, nullable=False)


class PlaylistPreferences:
    session_id = Column(String(50), primary_key=True)
    playlist_id = Column(String(128).with_variant(VARCHAR(128, charset="ascii", collation="ascii_bin"), "mysql"), primary_key=True)
    preview_id = Column(String(32), nullable=False)
    matched_ids = Column(JSON, nullable=False)
    selected_ids = Column(JSON, nullable=False)
    omitted_ids = Column(JSON, nullable=False)


class TastePlaylist(PlaylistPreferences, Base):
    __tablename__ = "taste_playlists"


class PublicTastePlaylist(PlaylistPreferences, Base):
    __tablename__ = "public_taste_playlists"

class ExportLog(Base):
    __tablename__ = "export_logs"
    export_id = Column(Integer, primary_key=True, autoincrement=True)
    recommendation_id = Column(String(50), ForeignKey("recommendations.recommendation_id"), nullable=False)
    playlist_title = Column(String(255), nullable=False)
    playlist_url = Column(String(500), nullable=False)
    saved_song_ids = Column(JSON, nullable=False)
    excluded_song_ids = Column(JSON, nullable=True)
    created_at = Column(TIMESTAMP, server_default=func.now())


class PlaylistReview(Base):
    __tablename__ = "playlist_reviews"
    preview_id = Column(String(64), primary_key=True)
    owner = Column(String(64), nullable=False, index=True)
    recommendation_id = Column(String(50), ForeignKey("recommendations.recommendation_id"), nullable=False)
    song_ids = Column(JSON, nullable=False)
    rating = Column(Integer, nullable=True)
    dislikes = Column(JSON, nullable=True)
    created_at = Column(TIMESTAMP, server_default=func.now())


class PlaylistLibraryEntry(Base):
    __tablename__ = "playlist_library_entries"
    preview_id = Column(String(64), ForeignKey("playlist_reviews.preview_id"), primary_key=True)
    export_id = Column(Integer, ForeignKey("export_logs.export_id"), nullable=False, unique=True)
