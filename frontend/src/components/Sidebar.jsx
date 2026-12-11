import { useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { MENUS } from '../data/menus.js';
import { useApp } from '../context/AppContext.jsx';
import {
  ChevronDown, ChevronRight, PanelLeftClose, PanelLeftOpen, X, UserCircle,
} from 'lucide-react';
import LogoutModal from './LogoutModal.jsx';

const MIN = 180;
const MAX = 360;
const COLLAPSED_W = 64;
const HISTORY_LIMIT = 5; // 처음에 보여줄 추천 기록 개수

export default function Sidebar() {
  const {
    results, removeResult, sidebarWidth, setSidebarWidth,
    collapsed, setCollapsed, youtubeConnected, openLogin,
  } = useApp();
  const [historyOpen, setHistoryOpen] = useState(true);
  const [showAll, setShowAll] = useState(false);
  const [logoutOpen, setLogoutOpen] = useState(false);
  const { pathname } = useLocation();
  const navigate = useNavigate();
  // 추천 섹션 = 노래 추천 받기 페이지 + 추천 결과 페이지들
  const inRecommendSection = pathname === '/recommend' || pathname.startsWith('/result/');

  const hiddenCount = Math.max(0, results.length - HISTORY_LIMIT);
  const visibleResults = showAll ? results : results.slice(0, HISTORY_LIMIT);

  const handleRemove = (id) => {
    // 지금 보고 있는 결과를 지우면 추천 받기 화면으로 이동
    if (pathname === `/result/${id}`) navigate('/recommend');
    removeResult(id);
  };

  // 하단 계정 버튼: 미연결이면 추천 페이지로 이동 + 로그인 팝업, 연결됐으면 로그아웃 팝업
  const handleAuthClick = () => {
    if (youtubeConnected) {
      setLogoutOpen(true);
      return;
    }
    navigate('/recommend');
    openLogin();
  };

  const startResize = (e) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = sidebarWidth;
    document.body.classList.add('resizing');
    const move = (ev) =>
      setSidebarWidth(Math.min(MAX, Math.max(MIN, startW + ev.clientX - startX)));
    const up = () => {
      document.body.classList.remove('resizing');
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  return (
    <aside
      className={'sidebar' + (collapsed ? ' collapsed' : '')}
      style={{ width: collapsed ? COLLAPSED_W : sidebarWidth }}
    >
      <div className="sidebar-head">
        {!collapsed && <span className="brand">Muzit</span>}
        <button
          className="icon-btn"
          onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? '사이드바 열기' : '사이드바 접기'}
        >
          {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
        </button>
      </div>

      <nav className="sidebar-nav">
        {/* 로그인/로그아웃(auth) 항목은 사이드바 상단에서 제외 (하단 계정 버튼이 대신함) */}
        {MENUS.filter((m) => !m.auth).map((m) => {
          const Icon = m.icon;
          const isRecommend = m.to === '/recommend';
          const hasHistory = isRecommend && results.length > 0;
          return (
            <div key={m.to}>
              <NavLink
                to={m.to}
                title={m.label}
                className={({ isActive }) => 'side-item' + (isActive ? ' active' : '')}
                onClick={() => {
                  if (!isRecommend || collapsed) return;
                  // 다른 섹션에서 들어올 때는 펼친 상태 유지, 이미 추천 섹션 안일 때만 토글
                  if (inRecommendSection) setHistoryOpen((o) => !o);
                  else setHistoryOpen(true);
                }}
              >
                <Icon size={18} />
                {!collapsed && <span className="side-label">{m.label}</span>}
                {!collapsed && hasHistory && (historyOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />)}
              </NavLink>

              {!collapsed && hasHistory && historyOpen && (
                <ul className="history">
                  {visibleResults.map((r) => (
                    <li key={r.id} className="history-row">
                      <NavLink
                        to={`/result/${r.id}`}
                        className={({ isActive }) => 'history-item' + (isActive ? ' active' : '')}
                        title={r.title}
                      >
                        {r.title}
                      </NavLink>
                      <button
                        type="button"
                        className="history-delete"
                        onClick={() => handleRemove(r.id)}
                        aria-label={`${r.title} 삭제`}
                        title="삭제"
                      >
                        <X size={14} />
                      </button>
                    </li>
                  ))}

                  {hiddenCount > 0 && (
                    <li>
                      <button
                        type="button"
                        className="history-more"
                        onClick={() => setShowAll((v) => !v)}
                      >
                        {showAll ? '접기' : `더 보기 (${hiddenCount}개)`}
                      </button>
                    </li>
                  )}
                </ul>
              )}
            </div>
          );
        })}
      </nav>

      <div className="sidebar-footer">
        <button
          type="button"
          className="account-btn"
          onClick={handleAuthClick}
          title={youtubeConnected ? '로그아웃' : '로그인'}
        >
          <span className="account-icon">
            <UserCircle size={22} />
            {youtubeConnected && <span className="status-dot" aria-label="연결됨" />}
          </span>
          {!collapsed && (
            <span className="account-label">
              {youtubeConnected ? '로그아웃' : '로그인'}
            </span>
          )}
        </button>
      </div>

      {!collapsed && <div className="resize-handle" onPointerDown={startResize} />}

      <LogoutModal open={logoutOpen} onClose={() => setLogoutOpen(false)} />
    </aside>
  );
}