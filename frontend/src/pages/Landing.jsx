import { useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
// import { Disc3 } from 'lucide-react';
const LOGO_SRC = `${import.meta.env.BASE_URL}intro_logo_white.png`;
import { MENUS } from '../data/menus.js';
import Splash from '../components/Splash.jsx';
import LogoutModal from '../components/LogoutModal.jsx';
import { useApp } from '../context/AppContext.jsx';
import { PolicyLinks } from '../components/ServiceNotice.jsx';

let splashPlayed = false; // 새로고침 전까지 한 번만 재생

export default function Landing() {
  const [stage, setStage] = useState('intro'); // 'intro' | 'main'
  const [exit, setExit] = useState(null); // null | 'list' | 'cd'
  const [coverOut, setCoverOut] = useState(false);
  const navigate = useNavigate();

  const [splash, setSplash] = useState(!splashPlayed);
  const logoRef = useRef(null);

  const { youtubeConnected } = useApp();
  const [logoutOpen, setLogoutOpen] = useState(false);

  const finishSplash = () => {
    splashPlayed = true;
    setSplash(false);
  };

  const go = (to) => {
    if (exit) return;
    setExit('list');                           // 1) 메뉴 페이드 아웃 (0.5초)
    setTimeout(() => setExit('cd'), 500);      // 2) CD가 앨범 안으로 (0.8초)
    setTimeout(() => setCoverOut(true), 1300); // 3) 앨범 커버 페이드 아웃 (0.6초)
    setTimeout(() => {                         // 4) 페이지 이동 + (필요하면) 로그인 팝업
      navigate(to, { state: { fromMenu: true } });
    }, 1900);
  };

  const handleMenu = (m) => {
    if (m.auth) {
      if (youtubeConnected) {
        setLogoutOpen(true);          // 연결됨 → 메뉴 화면 위에 로그아웃 팝업
      } else {
        go('/login');
      }
      return;
    }
    go(m.to);
  };

  return (
    <div
      className="landing"
      data-stage={stage}
      data-exit={exit ?? undefined}
      data-cover-out={coverOut || undefined}
      data-splash={splash || undefined}
    >
      {splash && <Splash targetRef={logoRef} onDone={finishSplash} />}
      <div
        className="lc-wrap"
        onClick={stage === 'intro' ? () => setStage('main') : undefined}
        role={stage === 'intro' ? 'button' : undefined}
        tabIndex={stage === 'intro' ? 0 : undefined}
        onKeyDown={stage === 'intro' ? (event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            setStage('main');
          }
        } : undefined}
        aria-label="시작하기"
      >
        <div className="lc-cd">
          <div className="lc-lp">
            <div className="lc-lp-grooves" />
            <div className="lc-lp-sheen" />
            <div className="lc-lp-label">
            </div>
            <div className="lc-lp-hole" />
          </div>
        </div>
        {/* 나중에 로고 이미지로 교체 */}
        <div className="lc-cover">
          <img src={LOGO_SRC} alt="" draggable={false} className="lc-cover-logo" />
          <span ref={logoRef}>Muzit</span>
          {/* <Disc3 size="50%" strokeWidth={1.2} />
          <span ref={logoRef}>Muzit</span> */}
        </div>
      </div>

      {stage === 'intro' && !splash && (
        <footer className="intro-footer">
          <p>앨범을 눌러 시작하세요</p>
          <p><strong>YouTube</strong>로 추천곡을 듣고 재생목록에 저장하세요.</p>
          <PolicyLinks />
        </footer>
      )}

      <nav className="tracklist" inert={stage === 'intro' ? '' : undefined}>
        <h2>Tracks</h2>
        <ol>
          {MENUS.map((m, i) => (
            <li key={m.to}>
              <button onClick={() => handleMenu(m)}>
                <span className="tl-no">{i + 1}</span>
                <span className="tl-title">
                  {m.auth && youtubeConnected ? '로그아웃' : m.label}
                </span>
              </button>
            </li>
          ))}
        </ol>
        {stage === 'main' && <PolicyLinks />}
      </nav>

      <LogoutModal open={logoutOpen} onClose={() => setLogoutOpen(false)} />
    </div>
  );
}
