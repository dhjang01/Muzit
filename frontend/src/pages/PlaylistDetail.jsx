import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ChevronRight, ExternalLink, Star, ThumbsDown } from 'lucide-react';
import AlbumCover from '../components/AlbumCover.jsx';
import { useApp } from '../context/AppContext.jsx';
import { getSavedPlaylists, savePlaylistFeedback } from '../api/client.js';
import '../styles/TrackFeedback.css';

// 유튜브 URL에서 list= 값만 뽑아 비교 (주소 형식이 조금 달라도 매칭되도록)
function listId(url) {
  try {
    return new URL(url).searchParams.get('list') || url;
  } catch {
    return url;
  }
}

function artistText(t) {
  const a = t.artists ?? t.artist;
  return Array.isArray(a) ? a.join(', ') : a || '';
}

export default function PlaylistDetail() {
  const { id } = useParams();
  const { playlists, updatePlaylist } = useApp();
  const playlist = playlists.find((p) => p.id === id);

  const [rating, setRating] = useState(playlist?.rating ?? 0);
  const [review, setReview] = useState(playlist?.review ?? '');
  const [savedMsg, setSavedMsg] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  // 서버에 저장된 같은 플레이리스트 (평가 API는 이 review_id로 호출)
  const [entry, setEntry] = useState(null);
  const [loadState, setLoadState] = useState('loading'); // loading | ready | unavailable
  const [marks, setMarks] = useState({}); // { [song_id]: 'song' | 'context' }

  useEffect(() => {
    if (!playlist) return;
    let alive = true;
    setLoadState('loading');
    getSavedPlaylists()
      .then((list) => {
        if (!alive) return;
        const target = listId(playlist.youtubeUrl);
        const found = (list || []).find((e) => listId(e.url) === target);
        if (!found) {
          setEntry(null);
          setLoadState('unavailable');
          return;
        }
        setEntry(found);
        if (found.rating) setRating(found.rating);
        setMarks(Object.fromEntries((found.dislikes || []).map((d) => [d.song_id, d.reason])));
        setLoadState('ready');
      })
      .catch(() => alive && setLoadState('unavailable'));
    return () => {
      alive = false;
    };
  }, [playlist?.youtubeUrl]);

  if (!playlist) {
    return <div className="page"><p className="muted">플레이리스트를 찾을 수 없어요.</p></div>;
  }

  const toggleMark = (songId, reason) =>
    setMarks((prev) => {
      const next = { ...prev };
      if (next[songId] === reason) delete next[songId];
      else next[songId] = reason;
      return next;
    });

  const saveReview = async () => {
    setError('');

    if (!entry) {
      setError('현재 연결된 YouTube 계정으로 저장한 플레이리스트만 추천에 반영돼요.');
      return;
    }
    if (rating < 1) {
      setError('별점을 선택해 주세요.');
      return;
    }

    setSaving(true);
    try {
      const dislikes = Object.entries(marks).map(([songId, reason]) => ({
        song_id: Number(songId),
        reason,
      }));
      await savePlaylistFeedback(entry.review_id, rating, dislikes);
      updatePlaylist(id, { rating, review });
      setSavedMsg(true);
      setTimeout(() => setSavedMsg(false), 1500);
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const tracks = entry ? entry.tracks : playlist.tracks;
  const canRate = loadState === 'ready';
  const hasContext = !!entry?.has_context_tags;

  return (
    <div className="page wide">
      <nav className="breadcrumb">
        <Link to="/playlists">내 플레이리스트</Link>
        <ChevronRight size={14} />
        <span>{playlist.title}</span>
      </nav>

      <div className="detail-grid">
        <section className="detail-left">
          <div className="detail-cover">
            <AlbumCover
              size="100%"
              labels={playlist.labels ?? []}
              aiLabels={playlist.aiLabels ?? []}
            />
          </div>

          <div className="card">
            <h3>플레이리스트 평가</h3>
            <div className="stars">
              {[1, 2, 3, 4, 5].map((n) => (
                <button key={n} className="icon-btn" aria-pressed={n === rating} onClick={() => setRating(n)} aria-label={`${n}점`}>
                  <Star size={26} className={n <= rating ? 'star on' : 'star'} />
                </button>
              ))}
            </div>
            <textarea
              className="input"
              rows={4}
              placeholder="이 플레이리스트는 어땠나요?"
              value={review}
              onChange={(e) => setReview(e.target.value)}
            />
            {error && <p className="fb-error">{error}</p>}
            <div className="end">
              <button className="btn primary" onClick={saveReview} disabled={saving}>
                {saving ? '저장 중…' : savedMsg ? '저장됨' : '평가 저장'}
              </button>
            </div>
          </div>
        </section>

        <section className="detail-right">
          <h1 className="detail-title">{playlist.title}</h1>
          <div className="detail-meta">
            <span className="muted">{tracks.length}곡</span>
            <a className="yt-link" href={playlist.youtubeUrl} target="_blank" rel="noopener noreferrer">
              유튜브에서 듣기 <ExternalLink size={14} />
            </a>
          </div>

          {/* [변경] 곡 평가 안내를 곡 목록 쪽으로 이동 */}
          {loadState === 'unavailable' && (
            <p className="fb-note">
              현재 연결된 YouTube 계정으로 저장한 플레이리스트가 아니라서 곡별 평가를 할 수 없어요.<br />
              (계정을 다시 연결하면 이전 플레이리스트는 평가 대상에서 빠져요.)
            </p>
          )}
          {canRate && !hasContext && (
            <p className="fb-note">
              이 플레이리스트는 활동·분위기 조건이 반영되지 않아서 '곡이 마음에 들지 않아요' 평가만 할 수 있어요.
            </p>
          )}

          <table className="track-table">
            <thead>
              <tr>
                <th>#</th>
                <th>제목</th>
                <th>아티스트</th>
                {canRate && <th>이 곡은 별로예요</th>}
              </tr>
            </thead>
            <tbody>
              {tracks.map((t, i) => {
                const songId = t.song_id ?? t.id;
                const mark = marks[songId];
                return (
                  <tr key={songId} className={mark ? 'fb-row-marked' : ''}>
                    <td className="no">{i + 1}</td>
                    <td>{t.title}</td>
                    <td className="muted">{artistText(t)}</td>
                    {canRate && (
                      <td>
                        <div className="fb-btns">
                          <button
                            type="button"
                            className={`fb-btn ${mark === 'song' ? 'on-song' : ''}`}
                            aria-pressed={mark === 'song'}
                            onClick={() => toggleMark(songId, 'song')}
                            title="곡이 마음에 들지 않아요 (앞으로 추천에서 제외)"
                          >
                            <ThumbsDown size={14} /> 곡이 마음에 들지 않아요
                          </button>
                          <button
                            type="button"
                            className={`fb-btn ${mark === 'context' ? 'on-context' : ''}`}
                            aria-pressed={mark === 'context'}
                            onClick={() => hasContext && toggleMark(songId, 'context')}
                            disabled={!hasContext}
                            title={
                              hasContext
                                ? '곡은 괜찮지만 이 상황·분위기엔 안 맞아요'
                                : '추천에 반영된 상황·분위기 태그가 없는 플레이리스트라 사용할 수 없어요'
                            }
                          >
                            분위기엔 안 맞아요
                          </button>
                        </div>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      </div>
    </div>
  );
}
