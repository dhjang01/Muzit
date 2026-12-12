import { LogIn, Sparkles, ListMusic, Heart, BarChart3 } from 'lucide-react';

export const MENUS = [

  { to: '/login', label: '로그인', icon: LogIn, auth: true },
  { to: '/recommend', label: '노래 추천 받기', shortLabel: '추천', icon: Sparkles },
  { to: '/playlists', label: '내 플레이리스트', shortLabel: '내 플리', icon: ListMusic },
  { to: '/taste', label: '취향 입력', shortLabel: '취향', icon: Heart },
  { to: '/report', label: '리포트', shortLabel: '리포트', icon: BarChart3 },

];
