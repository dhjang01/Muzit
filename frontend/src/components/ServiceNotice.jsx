import { useState } from 'react';
import { useLocation, Link } from 'react-router-dom';

const key = 'muzit_notice_20261215';

export function PolicyLinks() {
  return (
    <div className="policy-links">
      <a href="/privacy-policy.html" target="_blank" rel="noopener noreferrer">개인정보처리방침</a>
      <a href="/terms" target="_blank" rel="noopener noreferrer">이용약관</a>
      <a href="https://www.youtube.com/t/terms" target="_blank" rel="noopener noreferrer">YouTube 약관</a>
    </div>
  );
}

export default function ServiceNotice({ children }) {
  const { pathname } = useLocation();
  const [agreed, setAgreed] = useState(() => {
    try { return sessionStorage.getItem(key) === 'yes'; } catch { return false; }
  });
  if (agreed || pathname === '/') return children;
  return (
    <main className="modal-backdrop">
      <section className="modal-box service-notice">
        <h2>뮤짓을 시작하기 전에</h2>
        <p>뮤짓은 YouTube API로 추천곡의 영상을 찾아요. 계정을 연결하면 내 재생목록을 불러오거나 추천곡을 비공개로 저장할 수 있어요.</p>
        <p>이 기기에 취향과 추천 기록이 남을 수 있어요. 아래 문서를 확인한 뒤 뮤짓과 YouTube 약관, 개인정보처리방침에 동의해 주세요.</p>
        <PolicyLinks />
        <button className="btn primary" onClick={() => {
          try { sessionStorage.setItem(key, 'yes'); } catch { /* In-memory consent only. */ }
          setAgreed(true);
        }}>동의하고 계속하기</button>
        <Link to="/" style={{color:'inherit', textAlign:'center'}}>처음으로 돌아가기</Link>
      </section>
    </main>
  );
}
