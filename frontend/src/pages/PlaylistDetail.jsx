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
    getSavedPlaylists()
      .then((list) => {
        if (!alive) return;
        const target = listId(playlist.youtubeUrl);

        // console.log('[PlaylistDetail] target:', target, 'playlist:', playlist);
        // console.log('[PlaylistDetail] saved list:', list);

        const found = (list || []).find((e) => listId(e.url) === target);
        if (!found) {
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
    updatePlaylist(id, { rating, review }); // 화면용 로컬 저장 (한줄평은 서버에 보내지 않음)

    if (!entry) {
      setError('YouTube에 로그인한 상태에서 저장한 플레이리스트만 추천에 반영돼요.');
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
                <button key={n} className="icon-btn" onClick={() => setRating(n)} aria-label={`${n}점`}>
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
            {loadState === 'unavailable' && (
              <p className="fb-note">
                YouTube 로그인 후 저장한 플레이리스트만 곡별 평가가 추천에 반영돼요.
              </p>
            )}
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
                            onClick={() => toggleMark(songId, 'song')}
                            title="이 곡 자체가 싫어요 (앞으로 추천에서 제외)"
                          >
                            <ThumbsDown size={14} /> 곡이 싫어요
                          </button>
                          {entry.has_context_tags && (
                            <button
                              type="button"
                              className={`fb-btn ${mark === 'context' ? 'on-context' : ''}`}
                              onClick={() => toggleMark(songId, 'context')}
                              title="곡은 괜찮지만 이 상황·분위기엔 안 맞아요"
                            >
                              분위기엔 안 맞아요
                            </button>
                          )}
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