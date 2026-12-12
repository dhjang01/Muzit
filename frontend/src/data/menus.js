import { LogIn, Sparkles, ListMusic, Heart, BarChart3 } from 'lucide-react';

export const MENUS = [
  { to: '/login', label: '로그인', icon: LogIn }, // 로그인로그아웃 나중에추가
  { to: '/recommend', label: '노래 추천 받기', icon: Sparkles },
  { to: '/playlists', label: '내 플레이리스트', icon: ListMusic },
  { to: '/taste', label: '취향 입력', icon: Heart },
  { to: '/report', label: '리포트', icon: BarChart3 },
];
