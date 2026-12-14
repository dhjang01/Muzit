import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useApp } from '../context/AppContext.jsx';

export default function LogoutModal({ open, onClose }) {
  const { logoutYoutube } = useApp();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (open) setError('');
  }, [open]);

  // ESC로 닫기
  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const handleLogout = async () => {
    setLoading(true);
    setError('');
    try {
      await logoutYoutube();
      onClose();
    } catch {
      setError('로그아웃 중 오류가 발생했어요.');
    } finally {
      setLoading(false);
    }
  };

  return createPortal(
    <div className="modal-backdrop" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        className="modal-box"
        onClick={(e) => e.stopPropagation()}
      >
        <h2>로그아웃</h2>
        <p className="modal-desc">
          로그아웃하면 뮤짓에서 이 세션의 YouTube 인증 정보를 삭제해요.
          앱 권한은 <a style={{color: 'inherit'}} href="https://myaccount.google.com/connections" target="_blank" rel="noopener noreferrer">Google 계정 연결 관리</a>에서 철회할 수 있어요.
        </p>

        {error && <p className="modal-error">{error}</p>}

        <button className="btn primary" onClick={handleLogout} disabled={loading}>
          {loading ? '로그아웃 중…' : '로그아웃'}
        </button>
        <button className="btn" onClick={onClose} disabled={loading}>취소</button>
      </div>
    </div>,
    document.body
  );
}
