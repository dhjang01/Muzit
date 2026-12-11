// 취향 입력
import { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { useApp } from '../context/AppContext.jsx';

function formatArtistLabel(artists) {
  if (!Array.isArray(artists) || artists.length === 0) return '';
  return artists.join(', ');
}

// 순서와 상관없이 비교하기 위한 문자열
function makeTasteKey(songIds, artists) {
  return JSON.stringify([
    songIds.map(Number).sort((a, b) => a - b),
    [...artists].sort(),
  ]);
}



export default function Taste() {
  const {
    apiFetch,
    tasteProfile,
    saveTasteToServer,
    resetTasteOnServer,
  } = useApp();

  const [selectedSongs, setSelectedSongs] = useState([]);
  const [selectedArtists, setSelectedArtists] = useState([]);
  const [query, setQuery] = useState('');
  const [searchResults, setSearchResults] = useState([]);
  const [loadingTaste, setLoadingTaste] = useState(true);
  const [errorMsg, setErrorMsg] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    const songIds = tasteProfile?.song_ids || [];
    const artists = tasteProfile?.artists || [];
    setSelectedArtists(artists);

    if (songIds.length === 0) {
      setSelectedSongs([]);
      setLoadingTaste(false);
      return () => {
        active = false;
      };
    }
    setLoadingTaste(true);  

    (async () => {
      try {
        const res = await apiFetch('/preferences/lookup', {
          method: 'POST',
          body: JSON.stringify(songIds),
        });
        if (!res.ok || !active) return;
        const rows = await res.json();
        const byId = new Map(rows.map((row) => [row.song_id, row]));
        const hydrated = songIds
          .map((id) => {
            const row = byId.get(id);
            if (!row) return null;
            return {
              id: row.song_id,
              title: row.title,
              artist: formatArtistLabel(row.artist),
            };
          })
          .filter(Boolean);
        if (active) {
          setSelectedSongs(hydrated);
          setLoadingTaste(false); 
        }
      } catch {
        /* ignore lookup failure */
      }
    })();

    return () => {
      active = false;
    };
  }, [apiFetch, tasteProfile]);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setSearchResults([]);
      return;
    }

    let active = true;
    const timer = setTimeout(async () => {
      try {
        const res = await apiFetch(`/preferences/search?q=${encodeURIComponent(trimmed)}`);
        if (!res.ok || !active) return;
        const data = await res.json();
        if (!active) return;

        const chosenSongIds = new Set(selectedSongs.map((s) => s.id));
        const chosenArtists = new Set(selectedArtists);

        const filtered = (Array.isArray(data) ? data : [])
          .filter((item) => {
            if (typeof item.key === 'string' && item.key.startsWith('s:')) {
              const sid = Number(item.key.slice(2));
              return Number.isFinite(sid) && !chosenSongIds.has(sid);
            }
            if (typeof item.key === 'string' && item.key.startsWith('a:')) {
              return !chosenArtists.has(item.name);
            }
            return false;
          })
          .slice(0, 6);

        setSearchResults(filtered);
      } catch {
        if (active) setSearchResults([]);
      }
    }, 150);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [query, apiFetch, selectedSongs, selectedArtists]);

  const handleSelectResult = (item) => {
    setErrorMsg('');
    if (typeof item.key === 'string' && item.key.startsWith('s:')) {
      const sid = Number(item.key.slice(2));
      if (!Number.isFinite(sid)) return;
      setSelectedSongs((prev) =>
        prev.some((s) => s.id === sid)
          ? prev
          : [...prev, { id: sid, title: item.name, artist: formatArtistLabel(item.artists) }]
      );
    } else if (typeof item.key === 'string' && item.key.startsWith('a:')) {
      setSelectedArtists((prev) => (prev.includes(item.name) ? prev : [...prev, item.name]));
    }
    setQuery('');
    setSearchResults([]);
  };

  const removeSong = (id) => {
    setErrorMsg('');
    setSelectedSongs((prev) => prev.filter((s) => s.id !== id));
  };

  const removeArtist = (artistName) => {
    setErrorMsg('');
    setSelectedArtists((prev) => prev.filter((a) => a !== artistName));
  };

  const save = async () => {
    setErrorMsg('');
    setSubmitting(true);
    try {
      await saveTasteToServer({
        song_ids: selectedSongs.map((s) => s.id),
        artists: selectedArtists,
      });

    } catch (err) {
      setErrorMsg(err.message || '취향 저장에 실패했습니다.');
    } finally {
      setSubmitting(false);
    }
  };

  const reset = async () => {
    setErrorMsg('');
    setSubmitting(true);
    try {
      await resetTasteOnServer();
      setSelectedSongs([]);
      setSelectedArtists([]);
      setQuery('');
      setSearchResults([]);
    } catch (err) {
      setErrorMsg(err.message || '취향 초기화에 실패했습니다.');
    } finally {
      setSubmitting(false);
    }
  };

  const hasAnyItem = selectedSongs.length > 0 || selectedArtists.length > 0;
  const savedSongIds = tasteProfile?.song_ids || [];
  const savedArtists = tasteProfile?.artists || [];

  const hasSaved = savedSongIds.length > 0 || savedArtists.length > 0;
  const isDirty =
    !loadingTaste &&
    makeTasteKey(selectedSongs.map((s) => s.id), selectedArtists) !==
      makeTasteKey(savedSongIds, savedArtists);

  return (
    <div className="page">


      {/* Section 1: 배너 */}
      <header className="hero" style={{ '--hero-h': 340 }}>
        <div className="hero-text">
          <h1 className="hero-title">내 취향</h1>
          <p className="hero-desc">좋아하는 곡이나 가수를 검색해서 취향을 저장해 보세요.</p>
        </div>
      </header>




      {/* 검색창 + 버튼 한 줄 */}
      <section className="section taste-search-row">
        <div className="search">
          <input
            className="input"
            placeholder="곡이나 가수를 검색하세요"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {searchResults.length > 0 && (
            <ul className="search-results">
              {searchResults.map((item) => {
                const isArtist = typeof item.key === 'string' && item.key.startsWith('a:');
                const subLabel = isArtist ? '아티스트' : formatArtistLabel(item.artists);
                return (
                  <li key={item.key}>
                    <button type="button" onClick={() => handleSelectResult(item)}>
                      <strong>{item.name}</strong>
                      {subLabel && <span className="muted"> {subLabel}</span>}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
        <button
          className="btn primary taste-btn"
          onClick={save}
          disabled={submitting || !isDirty}
        >
          {!isDirty && hasSaved ? '저장됨' : '취향 저장'}
        </button>
        <button className="btn taste-btn" onClick={reset} disabled={submitting}>
          취향 초기화
        </button>

      </section>

      {errorMsg && <p className="empty">{errorMsg}</p>}

      {/* Section 2: 해시태그 형식 (썸네일 없음) */}
      <section className="section">
        {!hasAnyItem ? (
          <p className="empty">선택한 취향이 없습니다</p>
        ) : (
          <ul className="tags">
            {selectedSongs.map((t) => (
              <li key={`song-${t.id}`} className="tag on taste-chip">
                <span>#{t.title}</span>
                {t.artist && <span className="chip-artist">{t.artist}</span>}
                <button
                  type="button"
                  className="chip-x"
                  onClick={() => removeSong(t.id)}
                  aria-label="삭제"
                >
                  <X size={14} />
                </button>
              </li>
            ))}
            {selectedArtists.map((artistName) => (
              <li key={`artist-${artistName}`} className="tag on taste-chip">
                <span>#{artistName}</span>
                <span className="chip-artist">아티스트</span>
                <button
                  type="button"
                  className="chip-x"
                  onClick={() => removeArtist(artistName)}
                  aria-label="삭제"
                >
                  <X size={14} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}