// 추천 결과

import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Check, Pin, RefreshCw,ListPlus } from 'lucide-react';
import PageHeader from '../components/PageHeader.jsx';
import Modal from '../components/Modal.jsx';
import { useApp } from '../context/AppContext.jsx';
import SavePlaylistModal from '../components/SavePlaylistModal.jsx';

import Thumb from '../components/Thumb.jsx';
import { getVideoId, rerollRecommendations } from '../api/client.js';
import { displayScores } from '../utils/displayScores.js';

const flip = (setter, id) =>
  setter((prev) => {
    const next = new Set(prev);
    next.has(id) ? next.delete(id) : next.add(id);
    return next;
  });

export default function Result() {
  const { id } = useParams();
  return <RecommendationResult key={id} id={id} />;
}

function RecommendationResult({ id }) {
  const navigate = useNavigate();
  const { results, updateResult, addPlaylist } = useApp();
  const result = results.find((r) => r.id === id);

  const [pinned, setPinned] = useState(new Set());
  const [selected, setSelected] = useState(() => new Set(result?.tracks.map((t) => t.id)));
  const [createOpen, setCreateOpen] = useState(false);
  const [doneOpen, setDoneOpen] = useState(false);
  const [title, setTitle] = useState(result?.title ?? '');
  const [saved, setSaved] = useState(null);
  const [regenerating, setRegenerating] = useState(false);

  // 곡별 YouTube 영상 ID
  const [videoIds, setVideoIds] = useState({});
  // 이미 조회를 요청한 곡 (중복 요청 방지)
  const requestedRef = useRef(new Set());

  // 현재 재생 중인 곡 ID
  const [playingId, setPlayingId] = useState(null);

  // 추천 결과의 각 곡에 대해 YouTube 영상 ID 조회
  // - 곡마다 병렬 요청
  // - 응답을 버리는 취소 플래그 없음 (tracks 참조가 바뀌어도 응답이 반영됨)
  useEffect(() => {
    result?.tracks?.forEach((track) => {
      const songId = track.songId ?? track.id;
      const key = String(songId);

      // 서버가 이미 videoId를 줬거나, 이미 요청한 곡은 건너뜀
      if (!songId || track.videoId || requestedRef.current.has(key)) return;
      requestedRef.current.add(key);

      getVideoId(songId)
        .then((vid) => {
          if (vid) {
            setVideoIds((prev) => (prev[key] ? prev : { ...prev, [key]: vid }));
          }
        })
        .catch((error) => {
          // 실패한 곡은 다음 기회에 다시 시도할 수 있게 기록 해제
          requestedRef.current.delete(key);
          console.error(`${track.title} 영상 조회 실패:`, error);
        });
    });
  }, [result?.tracks]);

  if (!result) {
    return <div className="page"><p className="muted">추천 결과를 찾을 수 없어요.</p></div>;
  }

  const selectedTracks = result.tracks.filter((t) => selected.has(t.id));
  const { percentages, relative } = displayScores(result.tracks);
  const allPinned =
  result.tracks.length > 0 && result.tracks.every((t) => pinned.has(t.id));

  // 핀 고정된 곡은 유지하고 나머지만 새로 뽑기
  const regenerate = async () => {
    if (regenerating) return;

    setRegenerating(true);

    try {
      const response = await rerollRecommendations(
        result.backendRecommendationId || id,
        result.tracks
          .filter((t) => pinned.has(t.id))
          .map((t) => t.songId)
      );

      const next = response.tracks.map((t) => ({
        id: String(t.song_id),
        songId: t.song_id,
        title: t.title,
        artist: Array.isArray(t.artists)
          ? t.artists.join(', ')
          : t.artists,
        score: t.score,
        reason: t.recommendation_reason,
        videoId: t.video_id || '',
      }));

      updateResult(id, {
        previous: {
          tracks: result.tracks,
          backendRecommendationId: result.backendRecommendationId || id,
          pinned: [...pinned],
          selected: [...selected],
        },
        backendRecommendationId: response.recommendation_id,
        tracks: next,
      });

      setSelected((prev) => {
        const nextSelected = next
          .filter((t) => !pinned.has(t.id) || prev.has(t.id))
          .map((t) => t.id);

        return new Set(nextSelected);
      });
    } catch (error) {
      console.error('결과 재생성 실패:', error);
      alert(error.message || '추천 결과를 다시 생성하지 못했습니다.');
    } finally {
      setRegenerating(false);
    }
  };

  function handlePlaylistSaved({ result: exportResult, title: savedTitle }) {
    const youtubeUrl = exportResult.playlist_url || '';

    const playlist = addPlaylist({
      title: savedTitle,
      tracks: selectedTracks,
      youtubeUrl,
      reviewId: exportResult.review_id || null,
      labels: result.labels ?? [],
      aiLabels: result.aiLabels ?? [],
    });

    setSaved({
      ...exportResult,
      id: playlist.id,
      title: savedTitle,
      youtubeUrl,
    });

    setCreateOpen(false);
    setDoneOpen(true);
  }

  return (
    <div className="page wide">
      {/* Section 1 */}
      <PageHeader
        label="결과"
        seed={id}
        labels={result.labels ?? []}       
        aiLabels={result.aiLabels ?? []}   
        coverVariant="center" 
        title={result.title}
        actions={
          <>
          {result.previous && <button className="btn" disabled={regenerating} onClick={() => {
            const previous = result.previous;
            updateResult(id, {
              tracks: previous.tracks,
              backendRecommendationId: previous.backendRecommendationId,
              previous: null,
            });
            setPinned(new Set(previous.pinned));
            setSelected(new Set(previous.selected));
            setPlayingId(null);
          }}>이전 결과로 되돌리기</button>}
          <button
            className="btn regen-btn"   // 수정
            onClick={regenerate}
            disabled={regenerating || allPinned}   // 수정
            title={allPinned ? '모든 곡이 고정되어 다시 뽑을 수 없어요.' : undefined}   // 추가
          >
            <RefreshCw size={16} />
            {regenerating ? '재생성 중...' : '결과 재생성'}
          </button>
          </>
        }
      />

      {/* Section 2 */}
      <ul className="tracks">
        {result.tracks.map((t, index) => {
          const percent = percentages[index];
          const key = String(t.songId ?? t.id);
          const thumbVideoId = videoIds[key] || t.videoId || '';

          return (
            <li key={t.id} className={'track' + (selected.has(t.id) ? '' : ' dim')}>
              <Thumb
                videoId={thumbVideoId}
                playing={playingId === key}
                onPlay={() => setPlayingId(key)}
              />
              <div className="track-info">
                <strong>{t.title}</strong>
                <span className="muted">{t.artist}</span>
              </div>
              <div className="score-box">
                <span className="score-text" title={relative ? '이 목록에서 가장 높은 점수를 100%로 표시해요.' : undefined}>
                  {relative ? '상대 점수' : '점수'} {percent}%
                </span>
                <div className="gauge">
                  <div style={{ width: `${percent}%` }} />
                </div>
                <span className="reason">
                  {Array.isArray(t.reason) ? t.reason.join(', ') : t.reason}
                </span>
              </div>
              <button
                className={'icon-btn toggle' + (pinned.has(t.id) ? ' on' : '')}
                onClick={() => flip(setPinned, t.id)}
                aria-label="곡 고정"
                aria-pressed={pinned.has(t.id)}
              >
                <Pin size={18} />
              </button>
              <button
                className={'icon-btn toggle' + (selected.has(t.id) ? ' on' : '')}
                onClick={() => flip(setSelected, t.id)}
                aria-label="곡 선택"
                aria-pressed={selected.has(t.id)}
              >
                <Check size={18} />
              </button>
            </li>
          );
        })}
      </ul>

      {/* Section 3: 하단 플로팅 바 */}
      <div className="floating-bar">
        <span className="selected-count">
          <ListPlus size={30} aria-hidden="true" />
          선택한 곡 {selectedTracks.length}곡
        </span>
        <button
          className="btn accent create-btn"   // 수정
          disabled={selectedTracks.length === 0}
          onClick={() => setTimeout(() => setCreateOpen(true), 200)}
          // onClick={() => setCreateOpen(true)}
        >
          플레이리스트 생성
        </button>
      </div>

      <SavePlaylistModal
        open={createOpen}
        tracks={selectedTracks}
        recommendationId={result.backendRecommendationId}
        initialTitle={title}
        videoIds={videoIds}
        onClose={() => setCreateOpen(false)}
        onSaved={handlePlaylistSaved}
        onPick={(songId, videoId) => {
          const key = String(songId);
          setVideoIds((current) => ({
            ...current,
            [key]: videoId,
          }));
          updateResult(id, {
            tracks: result.tracks.map((t) =>
              String(t.songId ?? t.id) === key ? { ...t, videoId } : t
            ),
          });
        }}
      />

      <Modal
        open={doneOpen}
        onClose={() => setDoneOpen(false)}
        title="플레이리스트가 저장되었습니다"
        footer={
          <>
            <button className="btn done-btn" onClick={() => window.open(saved?.youtubeUrl, '_blank', 'noopener')}>
              유튜브 플레이리스트로 이동
            </button>
            <button className="btn primary done-btn" onClick={() => navigate(`/playlists?highlight=${saved?.id}`)}>
              내 플레이리스트로 이동
            </button>
          </>
        }
      />
    </div>
  );
}
