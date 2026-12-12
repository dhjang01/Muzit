// 노래 추천 받기
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Play, ArrowUp, Loader2, ChevronUp, ChevronDown, TriangleAlert } from 'lucide-react';
import { useApp } from '../context/AppContext.jsx';
import { analyzeLabels, getLabelCatalog, getRecommendations } from '../api/client.js';


const SITUATIONS = [
  { label: '집중', value: 'focus' },
  { label: '운동', value: 'exercise' },
  { label: '휴식', value: 'rest' },
  { label: '이동', value: 'commute' },
];

const MOODS = [
  { label: '슬픈', value: 'sad' },
  { label: '신나는', value: 'energetic' },
  { label: '차분한', value: 'calm' },
];

const basicTags = [...SITUATIONS, ...MOODS].map(({ label, value }) => ({ label, id: value }));

function TagGroup({ title, options, selectedIds, onSelect }) {
  return (
    <div className="tag-group">
      <h3 className="tag-group-title">{title}</h3>
      <div className="tags">
        {options.map((option) => {
          const isSelected = selectedIds.includes(option.id);
          return (
            <button
              key={option.id}
              type="button"
              className={'tag' + (isSelected ? ' on' : '')}
              disabled={option.applicable === false}
              aria-pressed={isSelected}
              onClick={() => onSelect(option)}
            >
              #{option.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

// 백엔드 분석 응답 → [{ id, label }] 형태로 통일
function toLabelItems(res) {
  const raw = res?.labels ?? res?.label_ids ?? [];
  return raw.map((item) =>
    typeof item === 'string'
      ? { id: item, label: item }
      : { id: item.id, label: item.label ?? item.id }
  );
}

export default function Recommend() {
  const navigate = useNavigate();
  const { addResult } = useApp();

  const [prompt, setPrompt] = useState('');
  const [count, setCount] = useState(10);
  const [manual, setManual] = useState([]);
  const [alternatives, setAlternatives] = useState([]);
  const [replacements, setReplacements] = useState([]);
  const [replacementPicks, setReplacementPicks] = useState({});
  const [expanded, setExpanded] = useState(false);
  const [catalog, setCatalog] = useState(null);
  const [catalogError, setCatalogError] = useState('');

  useEffect(() => {
    if (!expanded || catalog) return;
    let active = true;
    setCatalogError('');
    getLabelCatalog().then(rows => { if (active) setCatalog(rows); })
      .catch(err => { if (active) setCatalogError(err.message); });
    return () => { active = false; };
  }, [expanded, catalog]);

  const [analyzing, setAnalyzing] = useState(false);
  const [suggested, setSuggested] = useState([]);   // AI가 분석한 태그
  const [pickedIds, setPickedIds] = useState([]);   // 그중 선택된 태그 id

  const [submitting, setSubmitting] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [error, setError] = useState('');
  const promptRef = useRef(null);
  const analysisVersion = useRef(0);
  const activeAnalysis = useRef(null);
  const [manualOnly, setManualOnly] = useState(false);
  useEffect(() => () => {
    analysisVersion.current += 1;
    activeAnalysis.current?.abort();
  }, []);
  const [analyzedText, setAnalyzedText] = useState(null);
  const [unsupported, setUnsupported] = useState([]);

  function editPrompt(value) {
    analysisVersion.current += 1;
    activeAnalysis.current?.abort();
    setManualOnly(false);
    setPrompt(value);
    setAnalyzedText(null);
    setAnalyzing(false);
    setSuggested([]);
    setAlternatives([]);
    setReplacements([]);
    setReplacementPicks({});
    setPickedIds([]);
    setUnsupported([]);
    setError('');
  }

// 내용에 맞춰 입력칸 높이 조절
useEffect(() => {
  const el = promptRef.current;
  if (!el) return;
  const resize = () => {
    el.style.height = 'auto';
    const border = el.offsetHeight - el.clientHeight;
    el.style.height = `${el.scrollHeight + border}px`;
  };
  resize();
  window.addEventListener('resize', resize);
  return () => window.removeEventListener('resize', resize);
}, [prompt]);

  const hasText = prompt.trim().length > 0;
  const selectedAi = suggested.filter(row => pickedIds.includes(row.id));
  const substitutes = replacements.flatMap(group =>
    group.options.filter(option => replacementPicks[group.id] === option.id));
  const selected = [...new Map([...manual, ...selectedAi, ...substitutes].map(row => [row.id, row])).values()];
  const selectedIds = selected.map(row => row.id);
  const otherUnsupported = unsupported.filter(label => !replacements.some(group => group.label === label));
  const hasSelection = selected.length > 0;
  const extraGroups = {};
  for (const row of catalog ?? []) {
    if (!basicTags.some(basic => basic.id === row.id)) (extraGroups[row.dimension] ??= []).push(row);
  }
  const canSubmit = hasSelection && (!hasText || manualOnly || analyzedText === prompt.trim()) && !analyzing;
  const countError = count !== '' && Number(count) < 1;

  function toggleTag(row) {
    if (selectedIds.includes(row.id)) {
      setManual(prev => prev.filter(item => item.id !== row.id));
      setPickedIds(prev => prev.filter(id => id !== row.id));
      setReplacementPicks(prev => Object.fromEntries(Object.entries(prev).filter(([, id]) => id !== row.id)));
      return;
    }
    const peers = [SITUATIONS, MOODS].find(group => group.some(item => item.value === row.id));
    const keep = id => !peers?.some(peer => peer.value === id);
    const fromAnalysis = suggested.some(tag => tag.id === row.id);
    setManual(prev => [...prev.filter(item => keep(item.id)), ...(fromAnalysis ? [] : [row])]);
    setPickedIds(prev => [...prev.filter(keep), ...(fromAnalysis ? [row.id] : [])]);
  }

  // ---------- AI 태그 분석 ----------
  const analyze = async () => {
    if (!prompt.trim() || analyzing) return;
    const version = ++analysisVersion.current;
    setAnalyzedText(null);
    setAnalyzing(true);
    setManualOnly(false);
    const controller = new AbortController();
    activeAnalysis.current = controller;
    // Allow a small network margin beyond the backend's 20 second budget.
    const timer = setTimeout(() => controller.abort(), 23000);
    setError('');
    try {
      const response = await analyzeLabels(prompt.trim(), controller.signal);
      if (version !== analysisVersion.current) return;
      const items = toLabelItems(response).filter(item => response.applicable_label_ids.includes(item.id));
      setUnsupported(response.unsupported_conditions);
      setAlternatives(response.alternatives ?? []);
      setReplacements(response.replacements ?? []);
      // Preselect each group's default so a recognized condition is not dropped unless the user removes it.
      setReplacementPicks(Object.fromEntries((response.replacements ?? [])
        .filter(group => group.default).map(group => [group.id, group.default])));
      setAnalyzedText(prompt.trim());
      setSuggested(items);
      setPickedIds(items.map((item) => item.id));
    } catch (e) {
      if (version !== analysisVersion.current) return;
      setSuggested([]);
      setPickedIds([]);
      setReplacements([]);
      setReplacementPicks({});
      setAlternatives([]);
      setUnsupported([]);
      setManualOnly(true);
      setError(controller.signal.aborted || e.status === 504
        ? '분석 시간이 초과됐어요.'
        : e.message || '태그 분석에 실패했습니다.');
    } finally {
      clearTimeout(timer);
      if (version === analysisVersion.current) {
        activeAnalysis.current = null;
        setAnalyzing(false);
      }
    }
  };

  // ---------- 추천 요청 ----------
  const submit = async () => {
    if (leaving || submitting || !canSubmit || countError) return;
    setError('');

    const n = Math.min(30, Math.max(1, Number(count) || 10));
    setSubmitting(true);

    try {
      const result = await getRecommendations({
        favorite_song_ids: [],
        activity: SITUATIONS.find(item => selectedIds.includes(item.value))?.value,
        mood: MOODS.find(item => selectedIds.includes(item.value))?.value,
        favorite_mode: 'mix',
        label_ids: selectedIds,
        limit: n,
      });

      const id = result.recommendation_id;

      // 선택값 → 표시용 라벨
      const selectedLabels = selected.map(row => row.label);
      const selectedAiLabels = selectedAi.map(row => row.label);

      // 제목: 입력한 프롬프트 > 선택한 태그 > 기본값
      const title = prompt.trim() && !unsupported.length && pickedIds.length
        ? prompt.trim()
        : selectedLabels.length > 0
          ? selectedLabels.join(' · ')
          : '새 추천';

      addResult({
        id,
        label: title,
        title,
        prompt,
        tags: selectedLabels,
        labels: selected.filter(row => !pickedIds.includes(row.id)).map(row => row.label),
        aiLabels: selectedAiLabels,
        count: n,
        tracks: result.tracks.map((t) => ({
          id: String(t.song_id),
          songId: t.song_id,
          title: t.title,
          artist: Array.isArray(t.artists) ? t.artists.join(', ') : t.artists,
          score: t.score,
          reason: t.recommendation_reason,
          videoId: t.video_id || '',
        })),
        backendRecommendationId: result.recommendation_id,
        createdAt: Date.now(),
      });

      setLeaving(true);
      setTimeout(() => navigate(`/result/${id}`), 450);
    } catch (e) {
      console.error('추천 요청 실패:', e);
      setError(e.message || '노래 추천을 가져오지 못했습니다.');
      setSubmitting(false);
    }
  };

  // // 곡 수 보정 (포커스가 빠질 때)
  // const normalizeCount = () =>
  //   setCount(Math.min(30, Math.max(1, Number(count) || 10)));

  const normalizeCount = () => {
    if (countError) return;
    setCount(Math.min(30, Math.max(1, Number(count) || 10)));
  };


  // 곡 수 위/아래 버튼 증감 (1 ~ 30)
  const stepCount = (delta) => {
    setCount((prev) => {
      const parsed = Number(prev);
      const base = prev === '' ? 10 : Number(prev);
      return Math.min(30, Math.max(1, base + delta));
    });
  };
const numericCount = count === '' ? 10 : Number(count);

  const handlePromptKeyDown = (e) => {
    // Don't fire while composing Korean (IME), or the last syllable gets submitted twice
    if (e.nativeEvent.isComposing) return;

    // Enter = analyze, Shift+Enter = new line
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      analyze();
    }
  };

  return (
    <div className={'page' + (leaving ? ' slide-out-up' : '')}>
      {/* Section 1: 배너 */}
      <header className="hero" style={{ '--hero-h': 260 }}>
        <div className="hero-text">
          <h1 className="hero-title">노래 추천 받기</h1>
          <p className="hero-desc">
            지금 상황이나 기분을 적거나 아래 태그를 골라보세요. 원하는 곡 수를 정하면 플레이리스트 후보를 만들어드려요.
          </p>
        </div>  
      </header>

      {/* Section 2: 프롬프트 + 분석하기 + 곡 수, 그 아래 AI 분석 태그 */}
      <section className="section">
        <div className="prompt-box">
          <textarea
            ref={promptRef}
            className="input prompt-input"
            aria-label="추천받고 싶은 음악"
            rows={1}
            placeholder="예) 잠자기 전 듣기 좋은 잔잔한 노래"
            value={prompt}
            onChange={(e) => editPrompt(e.target.value)}
            onKeyDown={handlePromptKeyDown}
          />
          <button
            type="button"
            className={'prompt-send' + (hasText ? ' active' : '')}
            onClick={analyze}
            disabled={!hasText || analyzing}
            aria-label="태그 분석하기"
            title="태그 분석 (Enter)"
          >
            {analyzing ? <Loader2 size={18} className="spin" /> : <ArrowUp size={18} />}
          </button>
        </div>
        {/* <p className="prompt-hint muted">Enter로 태그 분석 · Shift+Enter로 줄바꿈</p> */}
        {analyzedText !== null && (unsupported.length > 0 || !suggested.length) && (
          <div className="prompt-notice" role="status">
            {otherUnsupported.length > 0 && (
              <p className="prompt-warning">
                <TriangleAlert size={20} aria-hidden="true" />
                <span>다음 조건은 적용할 수 없어요: {otherUnsupported.join(' · ')}</span>
              </p>
            )}
            {replacements.length > 0 && selectedAi.length > 0 && (
              <p>그대로 반영할 조건 {selectedAi.map(row => '#' + row.label).join(' · ')}</p>
            )}
            {replacements.map(group => (
              <div className="replacement-group" key={group.id}>
                <p className="prompt-warning"><TriangleAlert size={20} aria-hidden="true" />{group.label} 조건은 직접 적용하기 어려워요.</p>
                {group.options.length > 0 ? <>
                  <h3 className="tag-group-title">{group.question}</h3>
                  <div className="tags">
                    {group.options.map(option => (
                      <button type="button" key={option.id}
                        aria-pressed={replacementPicks[group.id] === option.id}
                        className={'tag' + (replacementPicks[group.id] === option.id ? ' on' : '')}
                        onClick={() => setReplacementPicks(prev => ({...prev, [group.id]: prev[group.id] === option.id ? undefined : option.id}))}>
                        {option.caption}
                      </button>
                    ))}
                    <button type="button" className={'tag' + (replacementPicks[group.id] === null ? ' on' : '')}
                      aria-pressed={replacementPicks[group.id] === null}
                      onClick={() => setReplacementPicks(prev => ({...prev, [group.id]: null}))}>
                      {group.label} 조건 빼기
                    </button>
                  </div>
                </> : <p>아래에서 선택한 태그만으로 추천받을 수 있어요.</p>}
              </div>
            ))}
            {!replacements.length && (!suggested.length ? (
              <TagGroup title="어떤 느낌의 음악을 듣고 싶으세요?"
                options={alternatives.length ? alternatives : basicTags.slice(SITUATIONS.length)}
                selectedIds={selectedIds} onSelect={toggleTag} />
            ) : hasSelection && <p>선택한 태그만으로 추천받을까요?</p>)}
            <button type="button" className="btn accent" onClick={() => {
              editPrompt('');
              promptRef.current?.focus();
            }}>다시 입력</button>
          </div>
        )}
        {hasText && analyzedText === null && !manualOnly && !analyzing && !error && <p>화살표나 Enter를 눌러 태그를 먼저 분석해 주세요.</p>}
        {error && <p className="form-error" role="alert">{error}</p>}
        {manualOnly && <p role="status">입력한 문장은 반영되지 않아요. 아래 태그를 직접 고르거나 위 화살표로 다시 시도해 주세요.</p>}
        {suggested.length > 0 && (
          <div className="ai-tags">
            <h3 className="tag-group-title">
              AI 분석 태그
              <small className="muted ai-tags-desc">분석된 태그를 선택하거나 해제할 수 있어요.</small>
            </h3>
            <div className="tags">
              {suggested.map((tag) => (
                <button
                  key={tag.id}
                  type="button"
                  className={'tag' + (selectedIds.includes(tag.id) ? ' on' : '')}
                  aria-pressed={selectedIds.includes(tag.id)}
                  onClick={() => toggleTag(tag)}
                >
                  #{tag.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Section 3: 태그 선택 */}
      <section className="section">
        <TagGroup title="상황" options={basicTags.slice(0, SITUATIONS.length)} selectedIds={selectedIds} onSelect={toggleTag} />
        <TagGroup title="분위기" options={basicTags.slice(SITUATIONS.length)} selectedIds={selectedIds} onSelect={toggleTag} />
        <button type="button" className="btn catalog-toggle" aria-expanded={expanded} aria-controls="label-catalog"
          onClick={() => setExpanded(value => !value)}>
          {expanded ? '라벨 접기' : '전체 라벨 더보기'} {expanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>
        <div id="label-catalog" hidden={!expanded}>
          {catalogError ? <p role="alert">{catalogError}</p> : !catalog ? <p>라벨을 불러오는 중…</p> : <>
            <p className="muted catalog-note">흐리게 표시된 라벨은 아직 추천에 적용할 곡 데이터가 없어요.</p>
            {Object.entries(extraGroups).map(([dimension, rows]) => (
              <TagGroup key={dimension} title={dimension} options={rows} selectedIds={selectedIds} onSelect={toggleTag} />
            ))}
          </>}
        </div>
        {!expanded && manual.some(row => !basicTags.some(tag => tag.id === row.id)) && (
          <TagGroup title="선택한 추가 라벨" options={manual.filter(row => !basicTags.some(tag => tag.id === row.id))}
            selectedIds={selectedIds} onSelect={toggleTag} />
        )}
      </section>

      {/* Section 4: 하단 플로팅 바 */}
      <div className="floating-bar compact">
        {countError && (
          <p className="count-error" role="alert">1곡 이상 선택해 주세요</p>
        )}
        <div className="count-field">
          <span className="mobile-count-label muted">곡 수</span>
          <div className="count-stepper">
            <input
              className="input count-input"
              type="number"
              inputMode="numeric"
              min={1}
              max={30}
              value={count}
              onChange={(e) => setCount(e.target.value)}
              onBlur={normalizeCount}
              aria-label="추천 받을 곡 수"
            />
            <div className="count-btns">
              <button
                type="button"
                className="count-step-btn"
                onClick={() => stepCount(1)}
                disabled={numericCount >= 30}
                aria-label="곡 수 1 증가"
              >
                <ChevronUp size={14} />
              </button>
              <button
                type="button"
                className="count-step-btn"
                onClick={() => stepCount(-1)}
                disabled={numericCount <= 1}
                aria-label="곡 수 1 감소"
              >
                <ChevronDown size={14} />
              </button>
            </div>
          </div>
        </div>

        <button
          type="button"
          className="btn go"
          onClick={submit}
          disabled={submitting || !canSubmit || countError}
        >
          <Play size={16} color="#fff" fill="#fff" aria-hidden="true" />
          <span>{submitting ? '추천 중...' : unsupported.length && hasSelection ? '이대로 추천받기' : '추천받기'}</span>
        </button>
      </div>





    </div>
  );
}
