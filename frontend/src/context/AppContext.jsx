import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { uid } from '../data/catalog.js';

const AppContext = createContext(null);

function usePersistent(key, initial) {
  const [value, setValue] = useState(() => {
    try {
      const saved = localStorage.getItem(key);
      return saved ? JSON.parse(saved) : initial;
    } catch {
      return initial;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      /* ignore */
    }
  }, [key, value]);
  return [value, setValue];
}

function createTeam5SessionToken() {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  let binary = '';
  for (const byte of bytes) {
    binary += String.fromCharCode(byte);
  }
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function AppProvider({ children }) {
  const navigate = useNavigate();
  const [results, setResults] = usePersistent('mp_results', []);
  const [playlists, setPlaylists] = usePersistent('mp_playlists', []);
  const [taste, setTaste] = usePersistent('mp_taste', []);
  const [tasteProfile, setTasteProfile] = usePersistent('mp_taste_profile', {
    song_ids: [],
    artists: [],
  });
  const [sidebarWidth, setSidebarWidth] = usePersistent('mp_sidebar_width', 240);

  const [collapsed, setCollapsed] = useState(false);

  const [sessionToken, setSessionToken] = usePersistent('mp_team5_session', '');

  const [youtubeConnected, setYoutubeConnected] = usePersistent('mp_youtube_connected', false);
  const [loginPending, setLoginPending] = useState(false);

  const [loginOpen, setLoginOpen] = useState(false);
  const openLogin = useCallback(() => setLoginOpen(true), []);
  const closeLogin = useCallback(() => setLoginOpen(false), []);







  // 추천 결과 (사이드바 히스토리) — 최신순
  const addResult = (result) => setResults((prev) => [result, ...prev]);
  const setResultTracks = (id, tracks) =>
    setResults((prev) => prev.map((r) => (r.id === id ? { ...r, tracks } : r)));
  
  const updateResult = (id, patch) =>
    setResults((prev) => prev.map((r) => (r.id === id ? { ...r, ...patch } : r)));

  // 추천 히스토리에서 한 건 삭제
  const removeResult = (id) =>
    setResults((prev) => prev.filter((r) => r.id !== id));

    const addPlaylist = ({
    title,
    tracks,
    youtubeUrl = '',
    reviewId = null,
    labels = [],
    aiLabels = [],
  }) => {
    const playlist = {
      id: uid(),
      title,
      tracks,
      labels,
      aiLabels,
      youtubeUrl,
      reviewId,
      rating: 0,
      review: '',
      createdAt: Date.now(),
    };
    setPlaylists((prev) => [playlist, ...prev]);
    return playlist; // Result.jsx에서 id를 받아 쓰므로 반드시 반환
  };





  const updatePlaylist = (id, patch) =>
    setPlaylists((prev) => prev.map((p) => (p.id === id ? { ...p, ...patch } : p)));

  useEffect(() => {
    if (!sessionToken || !/^[A-Za-z0-9_-]{43}$/.test(sessionToken)) {
      setSessionToken(createTeam5SessionToken());
    }
  }, [sessionToken, setSessionToken]);

  const apiFetch = async (path, options = {}) => {
    const activeToken =
      sessionToken && /^[A-Za-z0-9_-]{43}$/.test(sessionToken)
        ? sessionToken
        : createTeam5SessionToken();
    if (activeToken !== sessionToken) {
      setSessionToken(activeToken);
    }

    const headers = {
      ...(options.headers || {}),
      'X-Team5-Session': activeToken,
    };
    if (options.body && !(options.body instanceof FormData) && !headers['Content-Type']) {
      headers['Content-Type'] = 'application/json';
    }

    return fetch(path, {
      ...options,
      headers,
      credentials: 'include',
    });
  };

  const refreshYoutubeStatus = async () => {
    try {
      const res = await apiFetch('/auth/youtube/status');
      if (!res.ok) {
        return { ok: false, status: res.status };
      }
      const data = await res.json();
      setYoutubeConnected(Boolean(data.connected));
      setLoginPending(Boolean(data.login_pending));
      return { ok: true, data };
    } catch (error) {
      return { ok: false, error };
    }
  };

  const logoutYoutube = async () => {
    const response = await apiFetch('/auth/youtube/logout', { method: 'POST' });
    if (!response.ok) throw new Error('YouTube 연결 해제에 실패했어요.');
    setYoutubeConnected(false);
    setLoginPending(false);
    closeLogin();
    navigate('/', { replace: true });
  };


  const syncTasteFromServer = async () => {
    try {
      const res = await apiFetch('/preferences');
      if (!res.ok) return null;
      const data = await res.json();
      const nextProfile = {
        song_ids: Array.isArray(data.song_ids) ? data.song_ids : [],
        artists: Array.isArray(data.artists) ? data.artists : [],
      };
      setTasteProfile(nextProfile);
      setTaste(nextProfile.song_ids);
      return nextProfile;
    } catch {
      return null;
    }
  };

  const saveTasteToServer = async ({ song_ids = [], artists = [] }) => {
    const hasExisting =
      (tasteProfile?.song_ids?.length || 0) > 0 || (tasteProfile?.artists?.length || 0) > 0;
    const endpoint = hasExisting ? '/preferences' : '/preferences/survey';
    const res = await apiFetch(endpoint, {
      method: 'PUT',
      body: JSON.stringify({ song_ids, artists }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || '취향 저장에 실패했습니다.');
    }
    const nextProfile = {
      song_ids: Array.isArray(data.song_ids) ? data.song_ids : [],
      artists: Array.isArray(data.artists) ? data.artists : [],
    };
    setTasteProfile(nextProfile);
    setTaste(nextProfile.song_ids);
    return nextProfile;
  };

  const resetTasteOnServer = async () => {
    const res = await apiFetch('/preferences', { method: 'DELETE' });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || '취향 초기화에 실패했습니다.');
    }
    const emptyProfile = { song_ids: [], artists: [] };
    setTasteProfile(emptyProfile);
    setTaste([]);
    return emptyProfile;
  };

  useEffect(() => {
    if (sessionToken && /^[A-Za-z0-9_-]{43}$/.test(sessionToken)) {
      refreshYoutubeStatus();
      syncTasteFromServer();
    }
  }, [sessionToken]);

  const value = {
    results, addResult, setResultTracks, updateResult, removeResult,
    playlists, addPlaylist, updatePlaylist,
    taste, setTaste,
    tasteProfile, setTasteProfile,
    syncTasteFromServer,
    saveTasteToServer,
    resetTasteOnServer,
    sidebarWidth, setSidebarWidth,
    collapsed, setCollapsed,
    sessionToken, setSessionToken,
    youtubeConnected, setYoutubeConnected,
    loginPending, setLoginPending,
    loginOpen, openLogin, closeLogin, 
    apiFetch,
    refreshYoutubeStatus,
    logoutYoutube,
  };

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export const useApp = () => useContext(AppContext);
