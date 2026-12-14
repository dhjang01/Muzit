import { useEffect } from 'react';
import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import Layout from './components/Layout.jsx';
import LoginModal from './components/LoginModal.jsx';
import Landing from './pages/Landing.jsx';
import Recommend from './pages/Recommend.jsx';
import Result from './pages/Result.jsx';
import Playlists from './pages/Playlists.jsx';
import PlaylistDetail from './pages/PlaylistDetail.jsx';
import Taste from './pages/Taste.jsx';
import Report from './pages/Report.jsx';
import { useApp } from './context/AppContext.jsx';


// /login 으로 들어오면 추천 페이지로 보내면서 로그인 팝업을 띄움
function LoginRedirect() {
  const { openLogin } = useApp();
  useEffect(() => {
    openLogin();
  }, [openLogin]);
  return <Navigate to="/recommend" replace />;
}


export default function App() {
  const { refreshYoutubeStatus } = useApp();
  const location = useLocation();

  // 다른 창(로그인 팝업)에서 돌아오면 연결 상태 다시 확인
  useEffect(() => {
    const handleSync = () => {
      if (document.visibilityState === 'visible') {
        refreshYoutubeStatus();
      }
    };
    window.addEventListener('focus', handleSync);
    document.addEventListener('visibilitychange', handleSync);
    return () => {
      window.removeEventListener('focus', handleSync);
      document.removeEventListener('visibilitychange', handleSync);
    };
  }, [refreshYoutubeStatus]);

  return (
    <>
      <Routes>
        {/* 첫 화면 메뉴에서 로그아웃해도 앨범을 누르기 전으로 돌아간다. */}
        <Route path="/" element={<Landing key={location.key} />} />
        <Route element={<Layout />}>
          <Route path="/login" element={<LoginRedirect />} />
          <Route path="/recommend" element={<Recommend />} />
          <Route path="/result/:id" element={<Result />} />
          <Route path="/playlists" element={<Playlists />} />
          <Route path="/playlists/:id" element={<PlaylistDetail />} />
          <Route path="/taste" element={<Taste />} />
          <Route path="/report" element={<Report />} />
        </Route>
      </Routes>
      <LoginModal />
    </>
  );
}
