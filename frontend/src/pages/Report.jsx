import { useEffect, useState } from 'react';
import { getTasteReport } from '../api/client.js';
import AlbumCover from '../components/AlbumCover.jsx';
import PersonaCover from '../components/PersonaCover.jsx';

// { "공부": 3, "운동": 1 } → 횟수 내림차순 막대 목록
function RankBars({ data }) {
  const entries = Object.entries(data ?? {}).sort((a, b) => b[1] - a[1]);
  if (entries.length === 0) return <p className="muted">아직 데이터가 없어요.</p>;
  const max = entries[0][1] || 1;

  return (
    <ul className="rank-bars">
      {entries.map(([name, n]) => (
        <li key={name}>
          <div className="rank-row">
            <span>{name}</span>
            <span className="muted">{n}회</span>
          </div>
          <div className="gauge">
            <div style={{ width: `${(n / max) * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

export default function Report() {
  const [stage, setStage] = useState('intro'); // 'intro' | 'content'
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    getTasteReport()
      .then((data) => !cancelled && setReport(data))
      .catch((e) => !cancelled && setError(e.message || '리포트를 불러오지 못했어요.'))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, []);

  const hasData = report?.has_data === true;
  const canOpen = hasData && stage === 'intro';

  // 인트로 문구
  let headline;
  if (loading) headline = '리포트를 불러오는 중이에요...';
  else if (error) headline = error;
  else if (!hasData) headline = report?.message ?? '아직 리포트를 만들 데이터가 없어요.';
  else headline = report.persona_title;

  const summary = [
    { label: '누적 추천 요청', value: report?.total_recommendations },
    { label: '저장한 플레이리스트', value: report?.total_saved_playlists },
    { label: '저장된 총 곡 수', value: report?.total_saved_songs },
  ];

  const topArtists = report?.top_artists ?? [];
  const topTags = Object.keys(report?.top_tags ?? {});

  return (
    <div className="report" data-stage={stage}>
      <div
        className={'report-cover' + (canOpen ? ' clickable' : '')}
        onClick={canOpen ? () => setStage('content') : undefined}
        role={canOpen ? 'button' : undefined}
        aria-label={canOpen ? '리포트 열기' : undefined}
      >
        {hasData ? (
          <div className="persona-spin-in">
            <PersonaCover activity={report.activity} mood={report.mood} stage={stage} />
          </div>
        ) : (
          <AlbumCover size="100%" />
        )}
      </div>

      <h1 key={loading ? 'loading' : 'ready'} className="report-title">{headline}</h1>
      {stage === 'intro' && hasData && (
        <p className="report-hint muted">앨범을 눌러 리포트를 확인하세요</p>
      )}

      {/* Section 2: 리포트 내용 */}
      {hasData && (
        <section className="report-body">
          <p className="report-desc">{report.persona_desc}</p>
          <div className="report-summary">
            {summary.map((item) => (
              <div key={item.label} className="card stat">
                <span className="muted">{item.label}</span>
                <strong>{item.value ?? 0}</strong>
              </div>
            ))}
          </div>

          <div className="report-cards">
            <div className="card">
              <h3>주로 음악을 듣는 상황</h3>
              <RankBars data={report.activities} />
            </div>

            <div className="card">
              <h3>선호하는 분위기</h3>
              <RankBars data={report.moods} />
            </div>

            <div className="card">
              <h3>{report.total_saved_songs > 0 ? '저장한 곡의 아티스트' : '자주 추천된 아티스트'} TOP 5</h3>
              {topArtists.length === 0 ? (
                <p className="muted">아직 데이터가 없어요.</p>
              ) : (
                <ol className="artist-rank">
                  {topArtists.map((a, i) => (
                    <li key={a['아티스트'] ?? i}>
                      <span className="no">{i + 1}</span>
                      <span className="name">{a['아티스트'] ?? a.name}</span>
                      <span className="muted">{a['선택/저장 횟수'] ?? ''}회</span>
                    </li>
                  ))}
                </ol>
              )}
            </div>

            <div className="card">
              <h3>자주 등장한 음악 태그</h3>
              {topTags.length === 0 ? (
                <p className="muted">아직 데이터가 없어요.</p>
              ) : (
                <ul className="tags">
                  {topTags.map((t) => (
                    <li key={t} className="tag on">#{t}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
