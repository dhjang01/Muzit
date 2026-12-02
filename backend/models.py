from sqlalchemy import Column, String, Integer, Text, JSON, TIMESTAMP, ForeignKey
from sqlalchemy.sql import func
from sqlalchemy.dialects.mysql import VARCHAR
from database import Base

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
    access_token = Column(Text, nullable=False)
    refresh_token = Column(Text, nullable=True)
    token_uri = Column(String(255), nullable=True)
    client_id = Column(String(255), nullable=True)
    client_secret = Column(String(255), nullable=True)
    scopes = Column(JSON, nullable=True)
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())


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
