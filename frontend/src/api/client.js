const BASE_URL = import.meta.env.VITE_API_BASE_URL || '';

const SESSION_KEY = 'mp_team5_session';

// AppContext와 동일한 localStorage 키(mp_team5_session)로 43자리 세션 토큰 공유
function getSessionToken() {
  let token = null;
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    token = raw ? JSON.parse(raw) : null;
  } catch {
    token = localStorage.getItem(SESSION_KEY);
  }

  if (!token || !/^[A-Za-z0-9_-]{43}$/.test(token)) {
    const bytes = new Uint8Array(32);
    crypto.getRandomValues(bytes);

    const binary = Array.from(bytes)
      .map((byte) => String.fromCharCode(byte))
      .join('');

    token = btoa(binary)
      .replace(/\+/g, '-')
      .replace(/\//g, '_')
      .replace(/=+$/, '');

    localStorage.setItem(SESSION_KEY, JSON.stringify(token));
  }

  return token;
}

// 공통 API 요청
async function request(path, options = {}) {
  const response = await fetch(`${BASE_URL}${path}`, {
    ...options,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      'X-Team5-Session': getSessionToken(),
      ...options.headers,
    },
  });






  
  let data = null;

  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const message =
      typeof data?.detail === 'string'
        ? data.detail
        : data?.detail?.message || data?.message;

    const error = new Error(message || `요청에 실패했습니다. (${response.status})`);
    error.status = response.status;
    throw error;
  }

  return data;
}




// 자연어 문장으로 추천 라벨 분석
export function getLabelCatalog() {
  return request('/recommendations/labels');
}

export function analyzeLabels(text, signal) {
  return request('/recommendations/labels', {
    signal,
    method: 'POST',
    body: JSON.stringify({ text }),
  });
}

// 음악 추천 요청
export function getRecommendations({
  favorite_song_ids = [],
  activity = null,
  mood = null,
  favorite_mode = 'mix',
  label_ids = [],
  limit = 10,
}) {
  return request('/recommendations', {
    method: 'POST',
    body: JSON.stringify({
      favorite_song_ids,
      activity,
      mood,
      favorite_mode,
      label_ids,
      limit,
    }),
  });
}


// 추천 결과 재생성
export function rerollRecommendations(recommendationId, pinnedSongIds = []) {
  return request(`/recommendations/${recommendationId}/reroll`, {
    method: 'POST',
    body: JSON.stringify({
      pinned_song_ids: pinnedSongIds,
    }),
  });
}

// 유튜브 내보내기 미리보기 생성
export function previewExport(recommendationId, selectedSongIds = null) {
  return request('/exports/preview', {
    method: 'POST',
    body: JSON.stringify({
      recommendation_id: recommendationId,
      selected_song_ids: selectedSongIds,
    }),
  });
}

// 유튜브 내보내기 검토 후보 확정
export function confirmExportPreview(previewId, applySuggestions = true, choices = {}) {
  return request('/exports/preview/confirm', {
    method: 'POST',
    body: JSON.stringify({
      preview_id: previewId,
      apply_suggestions: applySuggestions,
      choices,
    }),
  });
}

// 유튜브 재생목록 저장 및 DB 기록
export function saveExportPlaylist(recommendationId, previewId, playlistTitle) {
  return request('/exports/save', {
    method: 'POST',
    body: JSON.stringify({
      recommendation_id: recommendationId,
      preview_id: previewId,
      playlist_title: playlistTitle,
    }),
  });
}

// 취향 리포트 조회 (현재 세션 기준)
export function getTasteReport(scope = 'session') {
  return request(`/report/taste?scope=${encodeURIComponent(scope)}`);
}



// 곡별 YouTube 영상 ID 조회
// 한 번 조회한 영상 ID는 localStorage에 저장
export async function getVideoId(song_id) {
  let cache = {};

  try {
    cache = JSON.parse(localStorage.getItem('video_ids') || '{}');
  } catch {
    cache = {};
  }

  // 이미 저장된 영상 ID가 있으면 재검색하지 않음
  if (cache[song_id]) return cache[song_id];

  const response = await request('/youtube/preview', {
    method: 'POST',
    body: JSON.stringify({ song_id }),
  });

  const videoId = response.video_url
    ? new URL(response.video_url).searchParams.get('v')
    : null;

  if (videoId) {
    cache[song_id] = videoId;
    localStorage.setItem('video_ids', JSON.stringify(cache));
  }

  return videoId;
}

// 사용자가 선택한 영상 ID 저장
export function rememberVideoId(song_id, video_id) {
  let cache = {};

  try {
    cache = JSON.parse(localStorage.getItem('video_ids') || '{}');
  } catch {
    cache = {};
  }

  cache[song_id] = video_id;
  localStorage.setItem('video_ids', JSON.stringify(cache));
}


// 서버에 저장된 내 플레이리스트 목록 (review_id, tracks, has_context_tags, rating, dislikes 포함)
export function getSavedPlaylists() {
  return request('/playlists');
}

// 플레이리스트 평가 저장 → 추천 알고리즘에 반영
// dislikes: [{ song_id, reason: 'song' | 'context' }]
export function savePlaylistFeedback(reviewId, rating, dislikes = []) {
  return request(`/playlists/${encodeURIComponent(reviewId)}/feedback`, {
    method: 'PUT',
    body: JSON.stringify({
      rating,
      dislikes: dislikes.map((d) =>
        d.reason === 'context'
          ? { song_id: d.song_id, reason: 'context', rating: 1 }
          : { song_id: d.song_id, reason: 'song' }
      ),
    }),
  });
}
