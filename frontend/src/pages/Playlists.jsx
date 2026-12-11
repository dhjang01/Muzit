import { useNavigate, useSearchParams } from 'react-router-dom';
import { CirclePlay } from 'lucide-react';
import AlbumCover from '../components/AlbumCover.jsx';
import { useApp } from '../context/AppContext.jsx';

export default function Playlists() {
  const { playlists } = useApp();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const highlight = params.get('highlight');

  return (
    <div className="page">
      {/* 배너 */}
      <header className="hero hero--playlist">
        <div className="hero-text">
          <h1 className="hero-title">내 플레이리스트</h1>
          <p className="hero-desc">추천받아 만든 플레이리스트를 한곳에서 확인해 보세요.</p>
        </div>
      </header>

      {playlists.length === 0 ? (
        <p className="empty">아직 생성한 플레이리스트가 없습니다. 추천을 받아 생성해보세요.</p>
      ) : (

        <ul className="grid">
          {playlists.map((p) => {
            const url = p.youtubeUrl ?? p.url;
            const openDetail = () => navigate(`/playlists/${p.id}`);

            return (
              <li
                key={p.id}
                role="link"
                tabIndex={0}
                className={'pl-card' + (p.id === highlight ? ' highlight' : '')}
                onClick={openDetail}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') openDetail();
                }}
              >
                {/* 앨범 커버 */}
                <div className="pl-cover">
                  <AlbumCover
                    size="100%"
                    labels={p.labels ?? []}
                    aiLabels={p.aiLabels ?? []}
                  />

                  {/* 우측 하단 재생 버튼 (유튜브 링크가 있을 때만) */}
                  {url && (
                    <button
                      type="button"
                      className="play-fab"
                      title="YouTube에서 열기"
                      aria-label={`${p.title} YouTube에서 열기`}
                      onClick={(e) => {
                        e.stopPropagation();
                        window.open(url, '_blank', 'noopener,noreferrer');
                      }}
                    >
                      <CirclePlay size={28} strokeWidth={2} />
                    </button>
                  )}
                </div>

                {/* 제목 + 평가 */}
                <p className="pl-title">{p.title}</p>
                <p className="pl-rating">
                  {Number(p.rating) ? `★ ${p.rating}/5` : '평가 전'}
                </p>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}