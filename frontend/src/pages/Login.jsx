// import { useEffect, useState } from 'react';
// import PageHeader from '../components/PageHeader.jsx';
// import LoginModal from '../components/LoginModal.jsx';
// import { useApp } from '../context/AppContext.jsx';

// export default function Login() {
//   const { youtubeConnected, loginPending, refreshYoutubeStatus, logoutYoutube } = useApp();
//   const [open, setOpen] = useState(true);

//   // 페이지 진입 시 현재 연결 상태 한 번 확인
//   useEffect(() => {
//     refreshYoutubeStatus();
//     // eslint-disable-next-line react-hooks/exhaustive-deps
//   }, []);

//   // 이미 연결된 상태로 들어왔다면 모달을 자동으로 띄우지 않기
//   useEffect(() => {
//     if (youtubeConnected) setOpen(false);
//   }, [youtubeConnected]);

//   return (
//     <div className="page">
//       <PageHeader
//         label="로그인"
//         title="로그인"
//         desc="Google 계정으로 로그인하면 유튜브 계정에 플레이리스트를 저장할 수 있어요."
//       />
//       <section className="section">
//         <p style={{ marginBottom: '12px' }}>
//           연결 상태:{' '}
//           <strong>
//             {youtubeConnected ? '연결됨' : loginPending ? '인증 대기 중' : '미연결'}
//           </strong>
//         </p>

//         <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
//           {youtubeConnected ? (
//             <button type="button" className="btn" onClick={logoutYoutube}>
//               연결 해제
//             </button>
//           ) : (
//             <button type="button" className="btn primary" onClick={() => setOpen(true)}>
//               로그인 창 열기
//             </button>
//           )}
//           <button type="button" className="btn" onClick={refreshYoutubeStatus}>
//             연결 상태 확인
//           </button>
//         </div>
//       </section>

//       <LoginModal open={open} onClose={() => setOpen(false)} />
//     </div>
//   );
// }


import { useEffect, useState } from 'react';
import PageHeader from '../components/PageHeader.jsx';
import LoginModal from '../components/LoginModal.jsx';
import { useApp } from '../context/AppContext.jsx';

export default function Login() {
  const { youtubeConnected, loginPending, refreshYoutubeStatus, logoutYoutube } = useApp();
  const [open, setOpen] = useState(true);

  // 페이지 진입 시 현재 연결 상태 한 번 확인
  useEffect(() => {
    refreshYoutubeStatus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 이미 연결된 상태로 들어왔다면 모달을 자동으로 띄우지 않기
  useEffect(() => {
    if (youtubeConnected) setOpen(false);
  }, [youtubeConnected]);

  return (
    <div className="page">
      <PageHeader
        label="로그인"
        title="로그인"
        desc="Google 계정으로 로그인하면 유튜브 계정에 플레이리스트를 저장할 수 있어요."
      />
      <section className="section">
        <p style={{ marginBottom: '12px' }}>
          연결 상태:{' '}
          <strong>
            {youtubeConnected ? '연결됨' : loginPending ? '인증 대기 중' : '미연결'}
          </strong>
        </p>

        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
          {youtubeConnected ? (
            <button type="button" className="btn soft-hover" onClick={logoutYoutube}>
              연결 해제
            </button>
          ) : (
            <button
              type="button"
              className="btn primary soft-hover"
              onClick={() => setOpen(true)}
            >
              로그인 창 열기
            </button>
          )}
          <button type="button" className="btn soft-hover" onClick={refreshYoutubeStatus}>
            연결 상태 확인
          </button>
        </div>
      </section>

      <LoginModal open={open} onClose={() => setOpen(false)} />
    </div>
  );
}