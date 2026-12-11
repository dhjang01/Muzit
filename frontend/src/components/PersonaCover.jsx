import { pickPalette } from './AlbumCover.jsx';

const LOGO_SRC = `${import.meta.env.BASE_URL}logo_white.png`;

const hash = (s) => [...String(s)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);

// 활동 → 도형 구성 (사전에 없으면 해시로 선택)
const SHAPES = ['sun', 'arch', 'split', 'rings', 'bars'];
const ACTIVITY_SHAPE = {
  운동: 'bars',
  집중: 'rings',
  공부: 'rings',
  휴식: 'sun',
  수면: 'arch',
  산책: 'split',
  드라이브: 'split',
};

export default function PersonaCover({ activity = '', mood = '', stage = 'intro' }) {
  const [c1, c2, text] = pickPalette([mood, activity].filter(Boolean));
  const shape = ACTIVITY_SHAPE[activity] ?? SHAPES[hash(activity + mood) % SHAPES.length];

  return (
    <div className="pc" data-stage={stage}>
      {/* LP: 슬리브 뒤에 있다가 호버 시 오른쪽으로 나옴 */}
      <div className="pc-lp">
        <div className="pc-disc">
          <div className="pc-grooves" />
          <div className="pc-sheen" />
          <div className="pc-label">
            <img src={LOGO_SRC} alt="" draggable={false} />
          </div>
          <div className="pc-hole" />
        </div>
      </div>

      {/* 앨범 슬리브: 리스너 유형 색 + 큰 도형 */}
      <div
        className="pc-sleeve"
        data-shape={shape}
        style={{ '--c1': c1, '--c2': c2, '--ink': text }}
        role="img"
        aria-label={`${activity} ${mood} 리스너 앨범`}
      >
        <i className="pc-a" />
        <i className="pc-b" />
      </div>
    </div>
  );
}