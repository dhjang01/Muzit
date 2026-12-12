import { useEffect, useRef, useState } from 'react';
import { useApp } from '../context/AppContext.jsx';

export default function LoginModal() {
  const {
    apiFetch,
    youtubeConnected,
    loginPending,
    refreshYoutubeStatus,
    logoutYoutube,
    loginOpen: open,
    closeLogin: onClose,
  } = useApp();
  
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const startedConnected = useRef(false);
  const popupRef = useRef(null);   // 로그인 시 팝업

  // 모달이 열릴 때 이미 연결돼 있었는지 기록
  useEffect(() => {
    if (open) {
      startedConnected.current = youtubeConnected;
      setError('');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // ESC로 닫기
  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  // 인증 대기 중이면 2초마다 상태 확인
  useEffect(() => {
    if (!open || !loginPending || youtubeConnected) return;
    const timer = setInterval(refreshYoutubeStatus, 2000);
    return () => clearInterval(timer);
  }, [open, loginPending, youtubeConnected, refreshYoutubeStatus]);

  // 모달 안에서 로그인에 성공하면 잠시 후 자동으로 닫기
  useEffect(() => {
    if (!open || !youtubeConnected || startedConnected.current) return;
    const t = setTimeout(onClose, 1200);
    return () => clearTimeout(t);
  }, [open, youtubeConnected, onClose]);

  // 로그인 성공(연결됨) 시 팝업 자동 닫기
  useEffect(() => {
    if (youtubeConnected && popupRef.current && !popupRef.current.closed) {
      popupRef.current.close();
      popupRef.current = null;
    }
  }, [youtubeConnected]);

  if (!open) return null;

  const handleLogin = async () => {
    setError('');

    // 클릭 직후 동기적으로 빈 팝업을 먼저 연다 (await 뒤에 열면 팝업 차단됨)
    const popup = window.open('', 'google-login', 'width=500,height=650');
    if (!popup) {
      setError('팝업이 차단됐어요. 브라우저에서 팝업을 허용해 주세요.');
      return;
    }
    popupRef.current = popup;

    setLoading(true);
    try {
      const res = await apiFetch('/auth/youtube/login');
      const data = await res.json().catch(() => ({}));

      if (!res.ok || !data.auth_url) {
        popup.close();
        popupRef.current = null;
        setError(data.detail || '로그인 URL을 가져오지 못했어요.');
        return;
      }

      popup.location.href = data.auth_url;
      await refreshYoutubeStatus();
    } catch {
      popup.close();
      popupRef.current = null; 
      setError('백엔드 서버와 통신할 수 없어요. FastAPI 서버 실행 여부를 확인해 주세요.');
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = async () => {
    setLoading(true);
    setError('');
    try {
      await logoutYoutube();
    } catch {
      setError('연결 해제 중 오류가 발생했어요.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        className="modal-box"
        onClick={(e) => e.stopPropagation()}
      >
        <h2>나만의 플레이리스트 시작하기</h2>
        <p className="modal-desc">
          Google로 로그인하면 추천받은 곡을 내 YouTube 재생목록으로 저장할 수 있어요.
          로그인하지 않아도 추천까지는 사용할 수 있어요.
        </p>

        <p className="modal-status">
          연결 상태:{' '}
          <strong>
            {youtubeConnected ? '연결됨' : loginPending ? '인증 대기 중...' : '미연결'}
          </strong>
        </p>
        {youtubeConnected && !startedConnected.current && (
          <p className="modal-success">
            로그인이 완료됐어요!
          </p>
        )}
        {error && <p className="modal-error">{error}</p>}

        {youtubeConnected ? (
          <>
            <button className="btn" onClick={handleLogout} disabled={loading}>
              연결 해제
            </button>
            <button className="btn primary" onClick={onClose}>닫기</button>
          </>
        ) : (
          <>
            <button className="btn primary" onClick={handleLogin} disabled={loading || loginPending}>
              {loginPending ? '로그인 창에서 계속해 주세요…' : 'Google로 로그인'}
            </button>
            <button className="btn" onClick={onClose}>나중에 하기</button>
          </>
        )}
      </div>
    </div>
  );
}