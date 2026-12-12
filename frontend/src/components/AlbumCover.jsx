const hash = (s) => [...String(s)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);

// 커버에 크게 보여줄 태그 수 (모든 화면에서 같아야 같은 커버가 나옴)
const MAX_TAGS = 3;

// 태그 → 색 1개
// 그룹 순서가 곧 색 결정 우선순위 (위에 있는 그룹의 태그가 먼저 뽑힘)
// 순서: 분위기 > 활동 > 시간대 > 계절 > 날씨 > 장르 > 악기·음악 특성 > 목적 > 테마 > 장소
const COLOR_GROUPS = [
  // 분위기
  {
    '신나는': '#FF9F1C',
    '슬픈': '#3F3D9E',
    '차분한': '#2FA67F',
    '감성적인': '#B14FD0',
    '설레는': '#FF6B9A',
    '몽환적인': '#8B5CF6',
    '청량한': '#1CB5E0',
    '따뜻한': '#F97316',
    '편안한': '#86D9A0',
  },
  // 활동
  {
    '운동': '#E01E1E',
    '공부': '#2B4BC4',
    '작업': '#4B5563',
    '산책': '#4CAF50',
    '휴식': '#F8A5C2',
    '드라이브': '#0094FF',
    '여행': '#14B8A6',
    '수면': '#2E1F6B',
    '독서': '#8B5A2B',
    '이동': '#64748B',
  },
  // 시간대
  {
    '새벽': '#1B2250',
    '밤': '#1F2937',
    '저녁': '#E0662C',
    '오후': '#FBBF24',
    '아침': '#FFD27A',
  },
  // 계절
  {
    '봄': '#F9A8D4',
    '여름': '#22C7E0',
    '가을': '#B45309',
    '겨울': '#BFDBFE',
  },
  // 날씨
  {
    '비 오는 날': '#5B7C99',
  },
  // 장르
  {
    '발라드': '#7C5CC4',
    '팝': '#EC4899',
    '힙합': '#3A3A3A',
    '록': '#8B1A1A',
    '재즈': '#1E3A8A',
    '알앤비': '#7E3FD0',
    '클래식': '#D6D3D1',
    '일렉트로닉': '#00C2E0',
    '뉴에이지': '#8EE4CF',
    '댄스': '#F43F5E',
    '소울': '#A0522D',
  },
  // 악기 · 음악 특성
  {
    '피아노': '#3F3F46',
    '연주곡': '#64748B',
    '어쿠스틱': '#C58B2B',
    '인디': '#84CC16',
    'OST': '#334155',
  },
  // 목적
  {
    '집중': '#2563EB',
    '기분전환': '#FF7AC6',
    '위로·힐링': '#FDA4AF',
    '스트레스 해소': '#10B981',
  },
  // 테마
  {
    '사랑': '#E11D48',
    '이별': '#475569',
    '추억·회상': '#C9A227',
  },
  // 장소
  {
    '카페': '#92400E',
    '매장': '#94A3B8',
  },
];

const DEFAULT_COLORS = ['#4B5563', '#111827'];

const clean = (t) => String(t ?? '').replace(/^#/, '').trim();

/* ---------- 색 유틸 ---------- */

const hexToRgb = (hex) => {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};

const rgbToHex = ([r, g, b]) =>
  '#' + [r, g, b].map((v) => v.toString(16).padStart(2, '0')).join('');

// hsl(0~360, 0~100, 0~100) → #rrggbb
function hslToHex(h, s, l) {
  s /= 100;
  l /= 100;
  const k = (n) => (n + h / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n) => l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return rgbToHex([f(0), f(8), f(4)].map((v) => Math.round(v * 255)));
}

// 색을 어둡게 (amount: 0~1)
function darken(hex, amount = 0.35) {
  return rgbToHex(hexToRgb(hex).map((v) => Math.round(v * (1 - amount))));
}

// WCAG 상대 휘도 (0=검정, 1=흰색)
function luminance([r, g, b]) {
  const f = (v) => {
    v /= 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}

// 그라데이션 두 색의 평균 밝기 기준으로, 대비가 더 큰 쪽(흰색/검정) 선택
function pickTextColor(c1, c2) {
  const L = (luminance(hexToRgb(c1)) + luminance(hexToRgb(c2))) / 2;
  const contrastWithWhite = 1.05 / (L + 0.05);
  const contrastWithBlack = (L + 0.05) / 0.05;
  return contrastWithBlack > contrastWithWhite ? '#111111' : '#FFFFFF';
}

/* ---------- 태그 → 그라데이션 색 2개 ---------- */

// 그룹 우선순위 → 같은 그룹 안에서는 태그 순서대로 색을 모음
function collectColors(tags) {
  const colors = [];
  for (const group of COLOR_GROUPS) {
    for (const tag of tags) {
      if (group[tag] && !colors.includes(group[tag])) colors.push(group[tag]);
    }
  }
  return colors;
}

// 1순위, 2순위 태그의 색으로 그라데이션
export function pickColors(tags) {
  const colors = collectColors(tags);

  if (colors.length >= 2) return [colors[0], colors[1]];

  // 색이 1개뿐이면 같은 색을 어둡게 해서 두 번째 색으로 사용
  if (colors.length === 1) return [colors[0], darken(colors[0])];

  // 사전에 없는 태그는 태그 해시로 색 결정 → 같은 태그면 항상 같은 색
  if (tags.length > 0) {
    const h = hash(tags.join('|')) % 360;
    return [hslToHex(h, 70, 55), hslToHex((h + 45) % 360, 70, 32)];
  }

  return DEFAULT_COLORS;
}

// PersonaCover 등 기존 호출부 호환용: [색1, 색2, 글자색] 반환
export function pickPalette(tags) {
  const [c1, c2] = pickColors(tags);
  return [c1, c2, pickTextColor(c1, c2)];
}

const LOGO_SRC = `${import.meta.env.BASE_URL}logo.png`;             // Result (중앙)
const LOGO_WHITE_SRC = `${import.meta.env.BASE_URL}logo_white.png`; // Playlists / PlaylistDetail (좌측 상단)

export default function AlbumCover({
  size = 140,
  labels = [],
  aiLabels = [],
  variant = 'corner', // 'corner' = 좌측 상단 작은 로고 / 'center' = 정중앙 꽉 찬 로고
  className = '',
}) {
  const tags = [...(labels ?? []), ...(aiLabels ?? [])].map(clean).filter(Boolean);
  const shown = tags.slice(0, MAX_TAGS);
  const hidden = tags.length - shown.length;
  const [c1, c2] = pickColors(tags);
  const text = pickTextColor(c1, c2); // 배경에 맞춰 흰색/검정 자동 선택
  const big = shown.length <= 2 ? '15cqw' : '11.5cqw';
  const isCenter = variant === 'center';

  return (
    <div
      className={`album ${className}`}
      style={{
        width: size,
        height: size,
        background: `linear-gradient(145deg, ${c1}, ${c2})`,
        color: text,
        position: 'relative',
        overflow: 'hidden',
        boxSizing: 'border-box',
        padding: '9%',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'flex-end', // 태그는 하단에 배치
        containerType: 'inline-size', // 커버 크기에 비례해 글자 크기 조절 (cqw)
      }}
    >
      {isCenter ? (
        // Result: 정중앙에 로고 꽉 차게 (태그 텍스트는 표시하지 않음)
        <img
          src={LOGO_SRC}
          alt=""
          draggable={false}
          style={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            objectFit: 'contain',
            padding: '9%',
            boxSizing: 'border-box',
          }}
        />
      ) : (
        <>
          {/* 좌측 상단 로고 (흰색) - 태그와 무관하게 모서리에 고정 */}
          <img
            src={LOGO_WHITE_SRC}
            alt=""
            draggable={false}
            style={{
              position: 'absolute',
              top: '4%',
              left: '4%',
              width: '26cqw',
              height: '26cqw',
              objectFit: 'contain',
            }}
          />

          {/* 우측 상단: 표시하지 못한 태그 수 */}
          {hidden > 0 && (
            <span
              style={{
                position: 'absolute',
                top: '9%',
                right: '9%',
                fontSize: '5cqw',
                fontWeight: 600,
                opacity: 0.75,
                letterSpacing: '0.08em',
              }}
            >
              +{hidden}
            </span>
          )}

          {/* 하단 좌측: 해시태그 */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '2cqw' }}>
            {shown.map((t) => (
              <span
                key={t}
                style={{
                  fontSize: big,
                  fontWeight: 800,
                  lineHeight: 1.1,
                  letterSpacing: '-0.02em',
                  wordBreak: 'keep-all',
                  overflowWrap: 'anywhere',
                }}
              >
                #{t}
              </span>
            ))}
          </div>
        </>
      )}
    </div>
  );
}