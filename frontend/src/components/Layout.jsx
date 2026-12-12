import { Outlet, useLocation } from 'react-router-dom';
import Sidebar from './Sidebar.jsx';

export default function Layout() {
  const location = useLocation();
  const fromMenu = useLocation().state?.fromMenu;
  return (
    <div className={fromMenu ? 'layout from-menu' : 'layout'}>
      <Sidebar />
      <main className="content" key={location.pathname}>
        {/* key가 바뀔 때마다 아래→위 fade-in 애니메이션이 다시 실행됩니다 */}
        <div className="page-enter">
          <Outlet />
        </div>
      </main>
    </div>
  );
}