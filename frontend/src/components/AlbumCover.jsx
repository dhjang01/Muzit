const hash = (s) => [...String(s)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);

// 커버에 크게 보여줄 태그 수 (모든 화면에서 같아야 같은 커버가 나옴)
const MAX_TAGS = 3;

// 라벨 → [색1, 색2, 글자색]
// 그룹 순서가 곧 색 결정 우선순위 (위에 있는 그룹의 태그가 먼저 색을 정함)
const PALETTE_GROUPS = [
  // 분위기
  {
    '신나는': ['#FF8A00', '#FFD93D', '#2B1600'],
    '슬픈': ['#0F1B5C', '#6A3FB5', '#FFFFFF'],
    '차분한': ['#1FA37A', '#A6E3C8', '#06281D'],
    '감성적인': ['#6D28D9', '#F472B6', '#FFFFFF'],
    '설레는': ['#FF5F8F', '#FFB3C7', '#3A0A1B'],
    '몽환적인': ['#7C3AED', '#67E8F9', '#FFFFFF'],
    '청량한': ['#0EA5E9', '#A7F3D0', '#06283D'],
    '따뜻한': ['#F97316', '#FDE68A', '#2B1600'],
    '편안한': ['#86EFAC', '#FDE68A', '#06281D'],
  },
  // 테마
  {
    '사랑': ['#E11D48', '#FB7185', '#FFFFFF'],
    '이별': ['#334155', '#94A3B8', '#FFFFFF'],
    '추억·회상': ['#A16207', '#FDE68A', '#2B1600'],
  },
  // 날씨
  {
    '비 오는 날': ['#334E68', '#7FA6C9', '#FFFFFF'],
  },
  // 시간대
  {
    '새벽': ['#0B1026', '#3B3F8F', '#FFFFFF'],
    '밤': ['#111827', '#4338CA', '#FFFFFF'],
    '저녁': ['#F97316', '#7C3AED', '#FFFFFF'],
    '오후': ['#FBBF24', '#FB923C', '#2B1600'],
    '아침': ['#FDBA74', '#FEF08A', '#2B1600'],
  },
  // 계절
  {
    '봄': ['#F9A8D4', '#BBF7D0', '#3A0A1B'],
    '여름': ['#06B6D4', '#FDE047', '#06283D'],
    '가을': ['#B45309', '#DC2626', '#FFFFFF'],
    '겨울': ['#BFDBFE', '#E0E7FF', '#1E2A4A'],
  },
  // 활동
  {
    '운동': ['#E01E1E', '#111111', '#FFFFFF'],
    '공부': ['#2B3A9E', '#8FB2FF', '#FFFFFF'],
    '작업': ['#374151', '#9CA3AF', '#FFFFFF'],
    '산책': ['#16A34A', '#BEF264', '#052E16'],
    '휴식': ['#F58FB0', '#FFE3B3', '#3A0A1B'],
    '드라이브': ['#0094FF', '#6BE0FF', '#001F33'],
    '여행': ['#0D9488', '#FDE68A', '#042F2E'],
    '수면': ['#1E1B4B', '#4C1D95', '#FFFFFF'],
    '독서': ['#78350F', '#D6B98C', '#FFFFFF'],
    '이동': ['#475569', '#38BDF8', '#FFFFFF'],
  },
  // 목적
  {
    '집중': ['#1D4ED8', '#93C5FD', '#FFFFFF'],
    '기분전환': ['#F59E0B', '#EC4899', '#FFFFFF'],
    '위로·힐링': ['#FDA4AF', '#FDE68A', '#3A0A1B'],
    '스트레스 해소': ['#10B981', '#06B6D4', '#04261E'],
  },
  // 장르
  {
    '발라드': ['#4C1D95', '#C4B5FD', '#FFFFFF'],
    '팝': ['#EC4899', '#FACC15', '#2B1600'],
    '힙합': ['#111111', '#F59E0B', '#FFFFFF'],
    '록': ['#7F1D1D', '#18181B', '#FFFFFF'],
    '재즈': ['#7C2D12', '#1E3A8A', '#FFFFFF'],
    '알앤비': ['#5B21B6', '#F472B6', '#FFFFFF'],
    '클래식': ['#E7E5E4', '#A8A29E', '#1C1917'],
    '일렉트로닉': ['#06B6D4', '#A21CAF', '#FFFFFF'],
    '뉴에이지': ['#A7F3D0', '#BAE6FD', '#06283D'],
    '댄스': ['#F43F5E', '#FB923C', '#FFFFFF'],
    '소울': ['#B45309', '#7C2D12', '#FFFFFF'],
  },
  // 장소
  {
    '카페': ['#92400E', '#FCD9A8', '#2B1600'],
    '매장': ['#64748B', '#E2E8F0', '#0F172A'],
  },
  // 악기 · 음악 특성
  {
    '피아노': ['#27272A', '#D4D4D8', '#FFFFFF'],
    '연주곡': ['#475569', '#CBD5E1', '#FFFFFF'],
    '어쿠스틱': ['#A16207', '#FEF3C7', '#2B1600'],
    '인디': ['#84CC16', '#FDE68A', '#1A2E05'],
    'OST': ['#1E293B', '#F59E0B', '#FFFFFF'],
  },
];

const DEFAULT_PALETTE = ['#4B5563', '#111827', '#FFFFFF'];

const clean = (t) => String(t ?? '').replace(/^#/, '').trim();

// 그룹 우선순위 → 같은 그룹 안에서는 태그 순서대로 처음 매칭되는 팔레트 사용
export function pickPalette(tags) {
  for (const group of PALETTE_GROUPS) {
    for (const tag of tags) {
      if (group[tag]) return group[tag];
    }
  }
  // 사전에 없는 태그는 태그 해시로 색 결정 → 같은 태그면 항상 같은 색
  if (tags.length > 0) {
    const h = hash(tags.join('|')) % 360;
    return [`hsl(${h} 70% 55%)`, `hsl(${(h + 45) % 360} 70% 32%)`, '#FFFFFF'];
  }
  return DEFAULT_PALETTE;
}

// 타이포그래피 중심 미니멀 커버: 이미지 없이 그라데이션 + 해시태그 텍스트
// seed 등 나머지 props는 받아도 사용하지 않음 (태그만으로 결정)
// export default function AlbumCover({
//   size = 140,
//   labels = [],
//   aiLabels = [],
//   className = '',
// }) {
//   const tags = [...(labels ?? []), ...(aiLabels ?? [])].map(clean).filter(Boolean);
//   const shown = tags.slice(0, MAX_TAGS);
//   const hidden = tags.length - shown.length;
//   const [c1, c2, text] = pickPalette(tags);
//   const big = shown.length <= 2 ? '15cqw' : '11.5cqw';

//   return (
//     <div
//       className={`album ${className}`}
//       style={{
//         width: size,
//         height: size,
//         background: `linear-gradient(145deg, ${c1}, ${c2})`,
//         color: text,
//         position: 'relative',
//         overflow: 'hidden',
//         boxSizing: 'border-box',
//         padding: '9%',
//         display: 'flex',
//         flexDirection: 'column',
//         justifyContent: 'space-between',
//         containerType: 'inline-size', // 커버 크기에 비례해 글자 크기 조절 (cqw)
//       }}
//     >
//       <div style={{ display: 'flex', flexDirection: 'column', gap: '2cqw' }}>
//         {shown.map((t) => (
//           <span
//             key={t}
//             style={{
//               fontSize: big,
//               fontWeight: 800,
//               lineHeight: 1.1,
//               letterSpacing: '-0.02em',
//               wordBreak: 'keep-all',
//               overflowWrap: 'anywhere',
//             }}
//           >
//             #{t}
//           </span>
//         ))}
//       </div>

//       <div
//         style={{
//           display: 'flex',
//           justifyContent: 'space-between',
//           fontSize: '5cqw',
//           fontWeight: 600,
//           opacity: 0.75,
//           letterSpacing: '0.08em',
//         }}
//       >
//         <span>PLAYLIST</span>
//         {hidden > 0 && <span>+{hidden}</span>}
//       </div>
//     </div>
//   );
// }
// const LOGO_SRC = `${import.meta.env.BASE_URL}logo.png`; // public/logo.png

// export default function AlbumCover({
//   size = 140,
//   labels = [],
//   aiLabels = [],
//   variant = 'corner', // 'corner' = 좌측 상단 작은 로고 / 'center' = 정중앙 꽉 찬 로고
//   className = '',
// }) {
//   const tags = [...(labels ?? []), ...(aiLabels ?? [])].map(clean).filter(Boolean);
//   const shown = tags.slice(0, MAX_TAGS);
//   const hidden = tags.length - shown.length;
//   const [c1, c2, text] = pickPalette(tags);
//   const big = shown.length <= 2 ? '15cqw' : '11.5cqw';
//   const isCenter = variant === 'center';

//   return (
//     <div
//       className={`album ${className}`}
//       style={{
//         width: size,
//         height: size,
//         background: `linear-gradient(145deg, ${c1}, ${c2})`,
//         color: text,
//         position: 'relative',
//         overflow: 'hidden',
//         boxSizing: 'border-box',
//         padding: '9%',
//         display: 'flex',
//         flexDirection: 'column',
//         justifyContent: 'space-between',
//         containerType: 'inline-size', // 커버 크기에 비례해 글자 크기 조절 (cqw)
//       }}
//     >
//       {isCenter ? (
//         // Result: 정중앙에 로고 꽉 차게 (태그 텍스트는 표시하지 않음)
//         <img
//           src={LOGO_SRC}
//           alt=""
//           draggable={false}
//           style={{
//             position: 'absolute',
//             inset: 0,
//             width: '100%',
//             height: '100%',
//             objectFit: 'contain',
//             padding: '9%',
//             boxSizing: 'border-box',
//           }}
//         />
//       ) : (
//         <>
//           <div style={{ display: 'flex', flexDirection: 'column', gap: '2cqw' }}>
//             {/* 좌측 상단 작은 로고 */}
//             <img
//               src={LOGO_SRC}
//               alt=""
//               draggable={false}
//               style={{
//                 width: '16cqw',
//                 height: '16cqw',
//                 objectFit: 'contain',
//                 marginBottom: '4cqw',
//               }}
//             />
//             {shown.map((t) => (
//               <span
//                 key={t}
//                 style={{
//                   fontSize: big,
//                   fontWeight: 800,
//                   lineHeight: 1.1,
//                   letterSpacing: '-0.02em',
//                   wordBreak: 'keep-all',
//                   overflowWrap: 'anywhere',
//                 }}
//               >
//                 #{t}
//               </span>
//             ))}
//           </div>

//           {hidden > 0 && (
//             <div
//               style={{
//                 display: 'flex',
//                 justifyContent: 'flex-end',
//                 fontSize: '5cqw',
//                 fontWeight: 600,
//                 opacity: 0.75,
//                 letterSpacing: '0.08em',
//               }}
//             >
//               <span>+{hidden}</span>
//             </div>
//           )}
//         </>
//       )}
//     </div>
//   );
// }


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
  const [c1, c2, text] = pickPalette(tags);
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