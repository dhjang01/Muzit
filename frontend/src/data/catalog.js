// 샘플 데이터 — 나중에 백엔드(/recommendations 등) 응답으로 교체
export const CATALOG = [
  { id: 's1', title: 'Shape of You', artist: 'Ed Sheeran', videoId: 'JGwWNGJdvx8' },
  { id: 's2', title: 'Bohemian Rhapsody', artist: 'Queen', videoId: 'fJ9rUzIMcZQ' },
  { id: 's3', title: 'Uptown Funk', artist: 'Mark Ronson ft. Bruno Mars', videoId: 'OPf0YbXqDm0' },
  { id: 's4', title: 'See You Again', artist: 'Wiz Khalifa ft. Charlie Puth', videoId: 'RgKAFK5djSk' },
  { id: 's5', title: 'Counting Stars', artist: 'OneRepublic', videoId: 'hT_nvWreIhg' },
  { id: 's6', title: 'Faded', artist: 'Alan Walker', videoId: '60ItHLz5WEA' },
  { id: 's7', title: 'Hello', artist: 'Adele', videoId: 'YQHsXMglC9A' },
  { id: 's8', title: 'Roar', artist: 'Katy Perry', videoId: 'CevxZvSJLk8' },
  { id: 's9', title: 'Sugar', artist: 'Maroon 5', videoId: '09R8_2nJtjg' },
  { id: 's10', title: 'Blank Space', artist: 'Taylor Swift', videoId: 'e-ORhEE9VVg' },
  { id: 's11', title: 'Thinking Out Loud', artist: 'Ed Sheeran', videoId: 'lp-EO5I60KA' },
  { id: 's12', title: 'Shake It Off', artist: 'Taylor Swift', videoId: 'nfWlot6h_JM' },
  { id: 's13', title: 'Despacito', artist: 'Luis Fonsi', videoId: 'kJQP7kiw5Fk' },
  { id: 's14', title: 'Gangnam Style', artist: 'PSY', videoId: '9bZkp7q19f0' },
  { id: 's15', title: 'Dark Horse', artist: 'Katy Perry', videoId: '0KSOMA3QBU0' },
  { id: 's16', title: 'Perfect', artist: 'Ed Sheeran', videoId: '2Vv-BfVoq4g' },
  { id: 's17', title: 'Let Her Go', artist: 'Passenger', videoId: 'RBumgq5yVrA' },
];

export const TAGS = [
  'exercise', 'chill', 'study', 'work', 'rest', 'energetic',
  'calm', 'drive', 'party', 'focus', 'rainy', 'night',
];

export const thumb = (videoId) => `https://i.ytimg.com/vi/${videoId}/mqdefault.jpg`;
export const uid = () => Math.random().toString(36).slice(2, 9);

export const shuffle = (arr) => {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
};

export const withScore = (song) => ({
  ...song,
  score: Math.round((0.6 + Math.random() * 0.39) * 100) / 100,
  reason: '플레이리스트 등장 횟수 기준으로 선정', // TODO: 백엔드 응답으로 교체
});

export const makeTracks = (count) => shuffle(CATALOG).slice(0, count).map(withScore);