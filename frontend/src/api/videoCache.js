const key = 'video_ids';
const lifetime = 7 * 24 * 60 * 60 * 1000;

function entries() {
  const raw = JSON.parse(localStorage.getItem(key) || '{}');
  const now = Date.now();
  // Old string entries have no retrieval timestamp and cannot be verified.
  return Object.fromEntries(Object.entries(raw ?? {}).filter(([, item]) =>
    typeof item?.id === 'string' && Number.isFinite(item.at) &&
    item.at <= now && now - item.at < lifetime
  ));
}

export function cachedVideoId(songId) {
  try {
    const cache = entries();
    localStorage.setItem(key, JSON.stringify(cache));
    return cache[songId]?.id || null;
  } catch { return null; }
}

export function rememberVideoId(songId, id) {
  try {
    const cache = entries(); // Merge parallel responses against the latest cache.
    cache[songId] = { id, at: Date.now() };
    localStorage.setItem(key, JSON.stringify(cache));
  } catch { /* Playback still works when local storage is unavailable. */ }
}
