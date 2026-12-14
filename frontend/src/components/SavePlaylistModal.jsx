import { useEffect, useRef, useState } from 'react';
import Modal from './Modal.jsx';
import Thumb from './Thumb.jsx';
import {
    previewExport,
    confirmExportPreview,
    saveExportPlaylist,
} from '../api/client.js';
import "../styles/SavePlaylistModal.css";

export default function SavePlaylistModal({
    open,
    tracks,
    recommendationId,
    videoIds = {},
    onClose,
    onPick,
    onSaved,
}) {
    const [title, setTitle] = useState('');
    const [preview, setPreview] = useState(null);
    const [choices, setChoices] = useState({});
    const [loading, setLoading] = useState(false);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState('');
    const [titleError, setTitleError] = useState(false);
    const [playingId, setPlayingId] = useState(null);
    const requestRef = useRef(null);

    const validSongIds = (tracks ?? [])
        .map((t) => Number(t.songId ?? t.id))
        .filter((n) => Number.isFinite(n) && n > 0);
    const songIdsKey = validSongIds.join(',');
    const previewKey = `${recommendationId}:${songIdsKey}`;

    // 최신 tracks/videoIds를 effect 의존성 없이 읽기 위한 ref
    const latestRef = useRef({ tracks, videoIds, validSongIds });
    latestRef.current = { tracks, videoIds, validSongIds };

    useEffect(() => {
        if (open) {
            setTitle('');
            setTitleError(false);
        }
    }, [open]);

    useEffect(() => {
        if (!open || !recommendationId || !songIdsKey) {
            requestRef.current = null;
            return;
        }

        let cancelled = false;

        async function loadPreview() {
            setLoading(true);
            setError('');
            setPreview(null);
            setChoices({});
            setPlayingId(null);

            try {
                // Share a request during a single opening only. Recheck the channel on reopen.
                if (requestRef.current?.key !== previewKey) {
                    const { validSongIds: currentIds } = latestRef.current;
                    requestRef.current = {
                        key: previewKey, promise: previewExport(recommendationId, currentIds)
                    };
                }
                const result = await requestRef.current.promise;
                if (cancelled) return;

                setPreview(result);

                // 과거 코드와 동일: 썸네일에 나오던 영상(후보에 있으면), 없으면 서버 추천 영상
                const { tracks: currentTracks, videoIds: currentVideoIds } = latestRef.current;
                const initialChoices = {};

                for (const item of result.review_tracks ?? []) {
                    const track = currentTracks.find(
                        (t) => Number(t.songId ?? t.id) === item.song_id
                    );
                    const shown =
                        currentVideoIds[item.song_id] ??
                        currentVideoIds[String(item.song_id)] ??
                        track?.videoId;
                    const inList = (item.candidates ?? []).some((c) => c.video_id === shown);

                    initialChoices[item.song_id] = inList
                        ? shown
                        : item.suggested_video_id ?? null;
                }

                setChoices(initialChoices);
            } catch (e) {
                if (!cancelled) {
                    setError(e.message || '영상 정보를 불러오지 못했어요.');
                }
            } finally {
                if (!cancelled) {
                    setLoading(false);
                }
            }
        }

        loadPreview();

        return () => {
            cancelled = true;
        };
    }, [open, recommendationId, previewKey, songIdsKey]);

    const reviewTracks = preview?.review_tracks ?? [];
    const autoTracks = preview?.savable_tracks ?? [];
    const excludedTracks = preview?.excluded_tracks ?? [];

    const selectedCount =
        autoTracks.length + Object.values(choices).filter(Boolean).length;

    function handleChoice(songId, videoId) {
        setChoices((current) => ({
            ...current,
            [songId]: videoId,
        }));

        setPlayingId(null);

        if (videoId) {
            onPick?.(songId, videoId);
        }
    }

    async function handleSave() {
        if (!preview || saving || selectedCount === 0) return;
        if (!title.trim()) {
            setTitleError(true);
            return;
        }

        setSaving(true);
        setError('');

        try {
            let confirmedPreview = preview;

            if (reviewTracks.length > 0) {
                confirmedPreview = await confirmExportPreview(
                    preview.preview_id,
                    false,
                    choices
                );
            }

            const result = await saveExportPlaylist(
                recommendationId,
                confirmedPreview.preview_id,
                title.trim() || '나의 추천 플레이리스트'
            );

            if (!result.playlist_url) {
                throw new Error('플레이리스트 저장 결과를 확인할 수 없어요.');
            }

            onSaved?.({
                result,
                title: title.trim() || '나의 추천 플레이리스트',
            });
        } catch (e) {
            setPreview(null);
            setError(e.message || '플레이리스트 저장에 실패했어요.');
        } finally {
            setSaving(false);
        }
    }

    return (
        <Modal
            open={open}
            onClose={onClose}
            title="플레이리스트 만들기"
            className="save-playlist-modal"
            footer={
                <div className="save-modal-footer">
                    {titleError && !title.trim() && (
                        <p className="save-title-error" role="alert">
                            플레이리스트 제목을 입력해주세요
                        </p>
                    )}
                    <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={onClose}
                        disabled={saving}
                    >
                        취소
                    </button>

                    <button
                        type="button"
                        className="btn btn-primary"
                        onClick={handleSave}
                        disabled={loading || saving || !preview || selectedCount === 0}
                    >
                        {saving
                            ? '저장 중...'
                            : `YouTube에 저장 (${selectedCount}곡)`}
                    </button>
                </div>
            }
        >
            <div className="save-playlist-content">
                {preview?.channel_title && (
                    <p style={{ overflowWrap: 'anywhere', lineHeight: 1.6 }}>
                        YouTube 채널 <strong>{preview.channel_title}</strong>에
                        {' '}<strong>비공개</strong> 재생목록으로 저장해요.
                    </p>
                )}
                <div className="save-title-field">
                    {/* <label htmlFor="save-playlist-title">플레이리스트 제목</label> */}
                    <input
                        id="save-playlist-title"
                        className="save-title-input"
                        value={title}
                        onChange={(e) => setTitle(e.target.value)}
                        placeholder="플레이리스트 제목을 입력하세요"
                    />
                </div>

                {loading && (
                    <div className="save-status-box">
                        <span className="save-spinner" aria-hidden="true" />
                        <span>영상 정보를 불러오는 중...</span>
                    </div>
                )}

                {error && (
                    <div className="error-message save-error-box" role="alert">
                        {error}
                    </div>
                )}

                {preview && (
                    <>
                        <div className="save-summary-bar">
                            <div className="save-summary-badges">
                                <span className="save-badge save-badge--auto">
                                    자동 매칭 {autoTracks.length}곡
                                </span>
                                <span className="save-badge save-badge--review">
                                    영상 선택 필요 {reviewTracks.length}곡
                                </span>
                                {excludedTracks.length > 0 && (
                                    <span className="save-badge save-badge--excluded">
                                        제외 {excludedTracks.length}곡
                                    </span>
                                )}
                            </div>
                            <span className="save-summary-total">
                                총 {selectedCount}곡 저장 예정
                            </span>
                        </div>

                        <div className="save-track-list">
                            {tracks.map((track) => {
                                const songId = Number(track.songId ?? track.id);

                                const review = reviewTracks.find(
                                    (item) => item.song_id === songId
                                );
                                const auto = autoTracks.find(
                                    (item) => item.song_id === songId
                                );
                                const excluded = excludedTracks.find(
                                    (item) => item.song_id === songId
                                );

                                const currentVideoId = review
                                    ? choices[songId]
                                    : (videoIds[songId] ?? videoIds[String(songId)] ?? track.videoId ?? null);

                                const isExcludedChoice =
                                    Boolean(review) && choices[songId] === null;

                                const candidates = [
                                    ...new Map(
                                        (review?.candidates ?? []).map((candidate) => [
                                            candidate.video_id,
                                            candidate,
                                        ])
                                    ).values(),
                                ];

                                return (
                                    <article
                                        className={`save-track ${isExcludedChoice || excluded ? 'is-excluded' : ''}`}
                                        key={track.id ?? songId}
                                    >
                                        {/* 좌측: 곡 제목/아티스트 + 영상 썸네일 */}
                                        <div className="save-track-media">
                                            <div className="save-track-info">
                                                <strong className="save-track-title">
                                                    {track.title}
                                                </strong>
                                                <span className="save-track-artist">
                                                    {track.artist}
                                                </span>
                                            </div>

                                            {!excluded ? (
                                                <div className="save-thumb-box">
                                                    <Thumb
                                                        videoId={currentVideoId}
                                                        playing={playingId === songId}
                                                        onPlay={() => setPlayingId(songId)}
                                                    />
                                                </div>
                                            ) : (
                                                <div className="save-thumb-empty">제외된 곡</div>
                                            )}
                                        </div>

                                        {/* 우측: 영상 썸네일 바로 옆 저장 영상 선택 리스트 */}
                                        <div className="save-track-choices" style={{ minWidth: 0 }}>
                                            {review ? (
                                                <div className="video-candidates">
                                                    <div className="video-candidates-header">
                                                        <p className="video-candidates-guide">
                                                            저장할 영상을 선택해 주세요.
                                                        </p>
                                                        <span
                                                            className={`save-selection-state ${choices[songId] ? 'is-picked' : 'is-skipped'
                                                                }`}
                                                        >
                                                            {choices[songId] ? '영상 선택됨' : '제외 선택됨'}
                                                        </span>
                                                    </div>

                                                    <div className="video-candidate-list">
                                                        {candidates.map((candidate) => {
                                                            const isSelected =
                                                                choices[songId] === candidate.video_id;
                                                            const isSuggested =
                                                                candidate.video_id ===
                                                                review.suggested_video_id;

                                                            return (
                                                                <label
                                                                    className={`video-candidate ${isSelected ? 'is-selected' : ''
                                                                        }`}
                                                                    key={candidate.video_id}
                                                                >
                                                                    <input
                                                                        type="radio"
                                                                        name={`video-${songId}`}
                                                                        checked={isSelected}
                                                                        onChange={() =>
                                                                            handleChoice(songId, candidate.video_id)
                                                                        }
                                                                    />

                                                                    <div className="video-candidate-body">
                                                                        <div className="video-candidate-top">
                                                                            <span className="video-candidate-title">
                                                                                {candidate.title ?? candidate.video_id}
                                                                            </span>
                                                                            {isSuggested && (
                                                                                <span className="video-suggested-badge">
                                                                                    추천
                                                                                </span>
                                                                            )}
                                                                        </div>

                                                                        <div className="video-candidate-meta">
                                                                            {candidate.channel && (
                                                                                <span>{candidate.channel}</span>
                                                                            )}
                                                                            {candidate.channel &&
                                                                                candidate.view_count != null && (
                                                                                    <span aria-hidden="true">·</span>
                                                                                )}
                                                                            {candidate.view_count != null && (
                                                                                <span>
                                                                                    조회수{' '}
                                                                                    {Number(
                                                                                        candidate.view_count
                                                                                    ).toLocaleString()}
                                                                                </span>
                                                                            )}
                                                                        </div>
                                                                    </div>
                                                                </label>
                                                            );
                                                        })}

                                                        <label
                                                            className={`video-candidate video-candidate--exclude ${isExcludedChoice ? 'is-selected' : ''
                                                                }`}
                                                        >
                                                            <input
                                                                type="radio"
                                                                name={`video-${songId}`}
                                                                checked={isExcludedChoice}
                                                                onChange={() => handleChoice(songId, null)}
                                                            />
                                                            <span className="video-candidate-exclude-text">
                                                                이 곡은 플레이리스트에서 제외
                                                            </span>
                                                        </label>
                                                    </div>
                                                </div>
                                            ) : auto ? (
                                                <div className="track-status-wrap">
                                                    <span className="track-status track-status--auto">
                                                        영상 자동 매칭 완료
                                                    </span>
                                                </div>
                                            ) : excluded ? (
                                                <div className="track-status-wrap">
                                                    <span className="track-status track-status--excluded">
                                                        저장 대상에서 제외
                                                    </span>
                                                </div>
                                            ) : null}
                                        </div>
                                    </article>
                                );
                            })}
                        </div>
                    </>
                )}
            </div>
        </Modal>
    );
}
