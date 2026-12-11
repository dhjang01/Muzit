// 노래 추천 받기
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Play, ArrowUp, Loader2, ChevronUp, ChevronDown } from 'lucide-react';
import { useApp } from '../context/AppContext.jsx';
import { analyzeLabels, getRecommendations } from '../api/client.js';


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

// 해시태그 칩 그룹 (단일 선택, 다시 누르면 해제)
function TagGroup({ title, options, selected, onSelect }) {
  return (
    <div className="tag-group">
      <h3 className="tag-group-title">{title}</h3>
      <div className="tags">
        {options.map((option) => {
          const isSelected = selected === option.value;
          return (
            <button
              key={option.value}
              type="button"
              className={'tag' + (isSelected ? ' on' : '')}
              onClick={() => onSelect(isSelected ? null : option.value)}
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
  const [activity, setActivity] = useState(null);
  const [mood, setMood] = useState(null);

  const [analyzing, setAnalyzing] = useState(false);
  const [suggested, setSuggested] = useState([]);   // AI가 분석한 태그
  const [pickedIds, setPickedIds] = useState([]);   // 그중 선택된 태그 id

  const [submitting, setSubmitting] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [error, setError] = useState('');
  const promptRef = useRef(null);

// 내용에 맞춰 입력칸 높이 조절
useEffect(() => {
  const el = promptRef.current;
  if (!el) return;
  el.style.height = 'auto';
  const border = el.offsetHeight - el.clientHeight;
  el.style.height = `${el.scrollHeight + border}px`;
}, [prompt]);

  const hasText = prompt.trim().length > 0;
  const canSubmit = hasText || activity || mood || pickedIds.length > 0;
  const countError = count !== '' && Number(count) < 1;

  const togglePicked = (tagId) =>
    setPickedIds((prev) =>
      prev.includes(tagId) ? prev.filter((id) => id !== tagId) : [...prev, tagId]
    );

  // ---------- AI 태그 분석 ----------
  const analyze = async () => {
    if (!prompt.trim() || analyzing) return;
    setAnalyzing(true);
    setError('');
    try {
      const response = await analyzeLabels(prompt.trim());
      const items = toLabelItems(response);
      setSuggested(items);
      setPickedIds(items.map((item) => item.id));
      if (items.length === 0) {
        setError('일치하는 태그를 찾지 못했어요. 다른 표현으로 써보세요.');
      }
    } catch (e) {
      console.error('태그 분석 실패:', e);
      setError(e.message || '태그 분석에 실패했습니다.');
    } finally {
      setAnalyzing(false);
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
        activity,
        mood,
        favorite_mode: 'mix',
        label_ids: pickedIds,
        limit: n,
      });

      const id = result.recommendation_id;

      // 선택값 → 표시용 라벨
      const activityLabel = SITUATIONS.find((item) => item.value === activity)?.label;
      const moodLabel = MOODS.find((item) => item.value === mood)?.label;
      const selectedAiLabels = suggested
        .filter((item) => pickedIds.includes(item.id))
        .map((item) => item.label);

      const selectedLabels = [activityLabel, moodLabel, ...selectedAiLabels].filter(Boolean);

      // 제목: 입력한 프롬프트 > 선택한 태그 > 기본값
      const title = prompt.trim()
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
        labels: [activityLabel, moodLabel].filter(Boolean),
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
            rows={1}
            placeholder="예) 잠자기 전 듣기 좋은 잔잔한 노래"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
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
        {error && <p className="form-error" role="alert">{error}</p>}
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
                  className={'tag' + (pickedIds.includes(tag.id) ? ' on' : '')}
                  onClick={() => togglePicked(tag.id)}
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
        <TagGroup title="상황" options={SITUATIONS} selected={activity} onSelect={setActivity} />
        <TagGroup title="분위기" options={MOODS} selected={mood} onSelect={setMood} />
      </section>

      {/* Section 4 */}
      <section className="section end">
        <div className="submit-row">
          <div className="count-field">
            <span className={countError ? 'form-error' : 'muted'} aria-live="polite">
              {countError ? '1곡 이상 입력해주세요' : '곡 수'}
            </span>
            <div className="count-stepper">
              <input
                className="input count-input"
                type="number"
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
              <span>{submitting ? '추천 중...' : '추천받기'}</span>
          </button>

        </div>
      </section>
    </div>
  );
}