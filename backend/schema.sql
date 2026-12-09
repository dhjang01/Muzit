CREATE DATABASE IF NOT EXISTS music_rec_db DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE music_rec_db;

CREATE TABLE songs (
    song_id VARCHAR(50) PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    artists JSON NOT NULL,               -- 예: ["NewJeans"]
    tags JSON,                           -- 분위기/상황 매칭용 태그
    youtube_video_id VARCHAR(50) NULL,   -- 한 번 찾은 유튜브 영상 ID 캐싱용
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE recommendations (
    recommendation_id VARCHAR(50) PRIMARY KEY, -- 예: "rec_20261116_001"
    activity VARCHAR(50) NULL,                 -- "study", "exercise", null
    mood VARCHAR(50) NULL,                     -- "calm", "energetic", "bright", null
    favorite_mode VARCHAR(20) NOT NULL,        -- "mix", "exclude"
    favorite_song_ids JSON NOT NULL,           -- 사용자가 선택한 선호곡 ID 목록
    recommended_tracks JSON NOT NULL,          -- 추천된 3곡의 상세 결과(점수 포함)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE recommendation_owners (
    recommendation_id VARCHAR(50) PRIMARY KEY,
    session_id VARCHAR(50) NOT NULL,
    FOREIGN KEY (recommendation_id) REFERENCES recommendations(recommendation_id) ON DELETE CASCADE
);

CREATE TABLE reroll_contexts (
    recommendation_id VARCHAR(50) PRIMARY KEY,
    label_ids JSON NOT NULL,
    profile JSON,
    seen_ids JSON NOT NULL,
    FOREIGN KEY (recommendation_id) REFERENCES recommendations(recommendation_id) ON DELETE CASCADE
);

CREATE TABLE youtube_tokens (
    user_id VARCHAR(50) PRIMARY KEY,           -- 브라우저 테스트 세션 식별자
    access_token TEXT NOT NULL,
    refresh_token TEXT NULL,
    token_uri VARCHAR(255),
    client_id VARCHAR(255),
    client_secret VARCHAR(255),
    scopes JSON,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

CREATE TABLE storage_key_checks (
    name VARCHAR(32) PRIMARY KEY,
    verifier TEXT NOT NULL
);

CREATE TABLE youtube_export_previews (
    id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    owner VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    expires_at DOUBLE NOT NULL,
    preview LONGTEXT NOT NULL,
    state VARCHAR(12) NOT NULL DEFAULT 'ready',
    result LONGTEXT,
    INDEX ix_youtube_export_previews_owner (owner)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE taste_surveys (
    session_id VARCHAR(50) PRIMARY KEY,
    song_ids JSON NOT NULL,
    artists JSON NOT NULL
);

CREATE TABLE taste_playlists (
    session_id VARCHAR(50) NOT NULL,
    playlist_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    preview_id VARCHAR(32) NOT NULL,
    matched_ids JSON NOT NULL,
    selected_ids JSON NOT NULL,
    omitted_ids JSON NOT NULL,
    PRIMARY KEY (session_id, playlist_id)
);

CREATE TABLE public_taste_playlists LIKE taste_playlists;

CREATE TABLE export_logs (
    export_id INT AUTO_INCREMENT PRIMARY KEY,
    recommendation_id VARCHAR(50) NOT NULL,
    playlist_title VARCHAR(255) NOT NULL,
    playlist_url VARCHAR(500) NOT NULL,
    saved_song_ids JSON NOT NULL,
    excluded_song_ids JSON NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (recommendation_id) REFERENCES recommendations(recommendation_id)
);

CREATE TABLE IF NOT EXISTS playlist_reviews (
    preview_id VARCHAR(64) PRIMARY KEY,
    owner VARCHAR(64) NOT NULL,
    recommendation_id VARCHAR(50) NOT NULL,
    song_ids JSON NOT NULL,
    rating INT,
    dislikes JSON,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX (owner),
    FOREIGN KEY (recommendation_id) REFERENCES recommendations(recommendation_id)
);

CREATE TABLE IF NOT EXISTS playlist_library_entries (
    preview_id VARCHAR(64) PRIMARY KEY,
    export_id INT NOT NULL UNIQUE,
    FOREIGN KEY (preview_id) REFERENCES playlist_reviews(preview_id),
    FOREIGN KEY (export_id) REFERENCES export_logs(export_id)
);
