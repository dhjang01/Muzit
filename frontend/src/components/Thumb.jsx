export default function Thumb({ videoId, playing, onPlay }) {
  // 영상 ID 조회 전
  if (!videoId) {
    return <div className="thumb" />;
  }

  // 영상 재생 중
  if (playing) {
    return (
      <iframe
        className="thumb"
        src={`https://www.youtube.com/embed/${videoId}?autoplay=1`}
        title="YouTube 영상 플레이어"
        allow="autoplay; encrypted-media; fullscreen"
        allowFullScreen
        style={{ border: 0 }}
      />
    );
  }

  // 썸네일 표시
  return (
    <button
      type="button"
      onClick={onPlay}
      aria-label="영상 재생"
      className="thumb thumb-btn"
    >
      <img
        src={`https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`}
        alt="YouTube 영상 썸네일"
        loading="lazy"
      />
      <span className="thumb-play">▶</span>
    </button>
  );
}