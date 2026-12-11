import { useEffect, useRef, useState } from 'react';

const TEXT = 'Music fits you';

export default function Splash({ targetRef, onDone }) {
  const [count, setCount] = useState(0);
  const [phase, setPhase] = useState('typing');
  const [moveStyle, setMoveStyle] = useState();
  const wordRef = useRef(null);

  useEffect(() => {
    const timers = [];
    const at = (ms, fn) => timers.push(setTimeout(fn, ms));

    for (let i = 1; i <= TEXT.length; i++) {
      at(300 + i * 90, () => setCount(i));
    }
    at(2300, () => setPhase('highlight')); // Music과 fit 강조
    at(3200, () => setPhase('merge'));     // Muzit으로 합치기
    at(4000, () => setPhase('emphasize')); // 강조
    at(4900, () => {                       // 커버 위치로 이동
      const word = wordRef.current;
      const target = targetRef?.current;
      if (!word || !target) return;

      const from = word.getBoundingClientRect();
      const to = target.getBoundingClientRect();
      const toStyle = getComputedStyle(target);
      const scale =
        parseFloat(toStyle.fontSize) / parseFloat(getComputedStyle(word).fontSize);
      const dx = to.left + to.width / 2 - (from.left + from.width / 2);
      const dy = to.top + to.height / 2 - (from.top + from.height / 2);

      setMoveStyle({
        transform: `translate(${dx}px, ${dy}px) scale(${scale})`,
        color: toStyle.color,
        fontFamily: toStyle.fontFamily,
        fontWeight: toStyle.fontWeight,
      });
      setPhase('move');
    });
    at(5800, onDone);

    return () => timers.forEach(clearTimeout);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const merged = ['merge', 'emphasize', 'move'].includes(phase);

  return (
    <div className="splash" data-phase={phase} onClick={onDone}>
      <div
        ref={wordRef}
        className={'splash-word' + (merged ? ' merged' : '')}
        style={moveStyle}
      >
        {phase === 'typing' ? (
          <span className="splash-typing">{TEXT.slice(0, count)}</span>
        ) : (
          <>
            <span className="part pick">Mu</span>
            <span className="part cut drop">sic</span>
            <span className="part cut drop"> </span>
            <span className="part add pick">z</span>
            <span className="part cut drop">f</span>
            <span className="part pick">it</span>
            <span className="part cut drop dim">s you</span>
          </>
        )}
      </div>
    </div>
  );
}