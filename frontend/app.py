import os
from secrets import token_urlsafe

import requests
import streamlit as st
from taste_search import render_search
from saved_playlists import EXAMPLES, render_library

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
API_TIMEOUT = 120

st.set_page_config(page_title="나만의 플레이리스트", page_icon="🎧", layout="wide")
restore_session = st.components.v2.component("restore_tab_session", js="""
export default function ({data, setStateValue}) {
    const key = "team5.playlist.session.v1";
    try {
        let token = sessionStorage.getItem(key);
        if (!token || !/^[A-Za-z0-9_-]{43}$/.test(token)) {
            token = data.seed;
            sessionStorage.setItem(key, token);
        }
        setStateValue("token", token);
    } catch {
        setStateValue("blocked", true);
    }
}
""")
def restore_tab_session(pages):
    if st.session_state.get("tab_session_ready"):
        return
    # Preserve an open pre-update session when the app hot-reloads.
    seed = st.session_state.setdefault("test_session_token", token_urlsafe(32))
    restored = restore_session(data={"seed": seed}, key="tab_session",
                               on_token_change=lambda: None, on_blocked_change=lambda: None)
    if restored.get("blocked"):
        st.error("로그인 상태를 유지하려면 브라우저에서 이 사이트의 저장 공간을 허용해 주세요.")
        st.stop()
    if not restored.get("token"):
        # Register the routes during the browser handshake, also on a direct page reload.
        st.navigation(pages, position="hidden")
        st.stop()
    st.session_state.test_session_token = restored.token
    st.session_state.tab_session_ready = True

ACTIVITIES = {"선택 안 함": None, "집중": "focus", "운동": "exercise", "휴식": "rest", "이동": "commute"}
MOODS = {"선택 안 함": None, "슬픈": "sad", "신나는": "energetic", "차분한": "calm"}
FAVORITE_MODES = {"선호곡을 추천에 포함": "mix", "선호곡을 추천에서 제외": "exclude"}
RECOMMENDATION_COUNT = 3


class PlaylistLoginRequired(RuntimeError):
    pass


def api_request(method: str, path: str, *, timeout=API_TIMEOUT, **kwargs):
    try:
        response = requests.request(
            method, f"{API_BASE_URL}{path}", timeout=timeout,
            headers={"X-Team5-Session": st.session_state["test_session_token"]}, **kwargs,
        )
    except requests.ConnectionError as exc:
        raise RuntimeError("백엔드 서버에 연결할 수 없습니다. 백엔드를 먼저 실행해 주세요.") from exc
    except requests.Timeout as exc:
        raise RuntimeError("서버 응답 시간이 초과됐습니다. 잠시 후 다시 시도해 주세요.") from exc
    try:
        data = response.json()
    except ValueError:
        data = {"detail": response.text or "서버에서 올바른 응답을 받지 못했습니다."}
    if not response.ok:
        detail = data.get("detail", data)
        if response.status_code == 401 and isinstance(detail, dict) and detail.get("code") == "playlist_login_required":
            raise PlaylistLoginRequired(detail["message"])
        if isinstance(detail, list):
            detail = ", ".join(str(x.get("msg", x)) for x in detail)
        raise RuntimeError(str(detail))
    return data


def lookup_songs(ids):
    return api_request("POST", "/preferences/lookup", json=list(dict.fromkeys(ids))) if ids else []


def search_matches(query, *, songs_only=False):
    return api_request("GET", "/preferences/search", params={"q": query, "songs_only": songs_only}) if query else []


def artists_of(track):
    artists = track.get("artists", track.get("artist", []))
    if isinstance(artists, str):
        return [artists]
    return artists or []


def label_song(song):
    return f"{song.get('title', '제목 없음')} — {', '.join(artists_of(song))}"


def clear_export_state():
    for key in ("preview", "save_result"):
        st.session_state.pop(key, None)


def clear_playlist_library():
    for key in ("saved_playlists", "playlist_ratings", "playlist_disliked", "view_playlist_id"):
        st.session_state.pop(key, None)


def remember_playlist():
    state = st.session_state
    state.playlist_history.append((state.recommendation, list(state.pinned_ids), list(state.selected_song_ids)))


def render_reroll(result, required):
    state = st.session_state
    fixed = set(state.pinned_ids) | required
    left, right = st.columns(2)
    if left.button("다시 뽑기", disabled=len(fixed) >= len(result["tracks"]), width="stretch"):
        try:
            updated = api_request("POST", f"/recommendations/{result['recommendation_id']}/reroll",
                                  json={"pinned_song_ids": state.pinned_ids})
        except RuntimeError as exc:
            st.error(str(exc))
        else:
            remember_playlist()
            state.recommendation = updated
            state.selected_song_ids = [t["song_id"] for t in updated["tracks"]
                                       if t["song_id"] not in fixed or t["song_id"] in state.selected_song_ids]
            state.playlist_revision += 1
            clear_export_state()
            st.rerun()
    if right.button("↶ 실행 취소", disabled=not state.playlist_history, width="stretch"):
        state.recommendation, state.pinned_ids, state.selected_song_ids = state.playlist_history.pop()
        state.playlist_revision += 1
        clear_export_state()
        st.rerun()


def render_track_video(sid):
    state = st.session_state
    opened = state.setdefault("opened_track_videos", set())
    videos = state.setdefault("track_video_cache", {})
    if st.button("영상 접기" if sid in opened else "▶ 영상 미리보기", key=f"video_btn_{sid}"):
        if sid in opened:
            opened.remove(sid)
        else:
            try:
                if sid not in videos:
                    with st.spinner("YouTube에서 영상을 찾고 있어요…"):
                        videos[sid] = api_request("POST", "/youtube/preview", json={"song_id": sid})
            except RuntimeError as exc:
                st.error(str(exc))
                return
            opened.add(sid)
        st.rerun()
    if sid in opened:
        video = videos[sid]
        if video.get("video_url"):
            st.video(video["video_url"])
        else:
            st.info(video.get("reason") or "재생할 수 있는 영상을 찾지 못했어요.")


def close_youtube_login():
    for key in ("show_youtube_login", "youtube_login_url", "youtube_login_retry", "playlist_login_notice"):
        st.session_state.pop(key, None)


def render_welcome():
    with st.container(horizontal_alignment="center"):
        with st.container(width=440, border=True):
            st.header("나만의 플레이리스트")
            st.write("게스트로 음악을 추천받거나, Google로 로그인해 YouTube에 재생목록을 저장하세요.")
            if st.button("Google로 로그인", key="welcome_login", type="primary", width="stretch"):
                st.session_state.show_youtube_login = True
                st.rerun()
            if st.button("게스트 모드", key="welcome_guest", width="stretch"):
                st.session_state.welcome_complete = True
                st.rerun()


@st.dialog("YouTube 로그인", dismissible=False)
def show_youtube_login():
    st.write(st.session_state.get("playlist_login_notice", "재생목록을 이용할 YouTube 계정으로 로그인해 주세요."))
    login_url = st.session_state.get("youtube_login_url")
    if not login_url and not st.session_state.get("youtube_login_retry"):
        try:
            login = api_request("GET", "/auth/youtube/login", timeout=(2, 5))
        except RuntimeError as exc:
            st.session_state["youtube_login_retry"] = str(exc)
        else:
            login_url = login["auth_url"]
            st.session_state["youtube_login_url"] = login_url
            st.session_state.pop("youtube_login_retry", None)
            st.rerun()

    if login_url:
        st.link_button("Google에서 계속", login_url, type="primary", use_container_width=True)
    elif message := st.session_state.get("youtube_login_retry"):
        st.warning(message)
        if st.button("로그인 링크 다시 받기"):
            st.session_state.pop("youtube_login_retry")
            st.rerun()

    if st.button("취소", key="cancel_youtube_login"):
        if login_url:
            try:
                api_request("POST", "/auth/youtube/logout", timeout=(2, 5))
            except RuntimeError as exc:
                st.session_state["youtube_notice"] = f"로그인 취소 상태를 확인할 수 없습니다. {exc}"
        st.session_state.pop("playlist_retry", None)
        close_youtube_login()
        st.rerun()


def render_youtube_account():
    if notice := st.session_state.pop("youtube_notice", None):
        st.toast(notice)
    try:
        status = api_request("GET", "/auth/youtube/status", timeout=(2, 5))
    except RuntimeError as exc:
        if not st.session_state.get("show_youtube_login"):
            st.toast(f"YouTube 로그인 상태를 확인할 수 없습니다. {exc}")
        status = None

    if status is not None:
        connected = status["connected"]
        if connected:
            st.session_state.welcome_complete = True
        if connected != st.session_state.get("youtube_connected", False):
            clear_playlist_library()
            st.session_state["youtube_connected"] = connected
            clear_export_state()
            st.session_state.pop("taste_preview", None)
            st.session_state.pop("profile_draft", None)
        if connected and st.session_state.get("show_youtube_login"):
            close_youtube_login()
            st.rerun()
        if st.session_state.get("youtube_login_url") and status.get("login_pending") is False:
            st.session_state.pop("youtube_login_url")
            st.session_state["youtube_login_retry"] = "로그인 요청이 만료됐거나 취소됐어요. 새 링크를 받아 다시 시도해 주세요."
            st.rerun()

    connected = st.session_state.get("youtube_connected", False)
    if not st.session_state.get("welcome_complete"):
        return
    with st.container(
        key="youtube_account", horizontal=True, horizontal_alignment="right", vertical_alignment="center",
    ):
        if connected:
            st.markdown('<span class="youtube-account-status" role="status">YouTube 로그인됨</span>', unsafe_allow_html=True)
            if st.button("로그아웃"):
                if status is not None and "login_pending" not in status:
                    st.toast("로그아웃을 사용하려면 통합 백엔드를 재시작해 주세요.")
                    return
                try:
                    api_request("POST", "/auth/youtube/logout", timeout=(2, 5))
                except RuntimeError as exc:
                    st.toast(str(exc))
                else:
                    st.session_state["youtube_connected"] = False
                    clear_playlist_library()
                    st.session_state.pop("taste_preview", None)
                    st.session_state.pop("profile_draft", None)
                    clear_export_state()
                    st.rerun()
        elif st.button("로그인", type="primary", help="YouTube 계정으로 로그인"):
            st.session_state["show_youtube_login"] = True
            st.rerun()


def show_review_form(preview_id, tracks):
    with st.form(f"review_{preview_id}"):
        st.markdown("**영상 후보 확인**")
        choices = {}
        for track in tracks:
            song_id = track["song_id"]
            candidates = {video["video_id"]: video for video in track["candidates"]}
            suggested_id = track.get("suggested_video_id")
            suggested = candidates.get(suggested_id)
            st.markdown(f"**{track['title']}**")
            if suggested:
                st.text(f"추천 영상  {suggested['title']} · {suggested['channel']}")
            else:
                st.caption("기본값은 제외예요. 원하는 영상이 있으면 직접 골라 주세요.")

            options = ["", *candidates]
            labels = {"": "이 곡 제외"}
            labels.update({key: f"{video['title']} · {video['channel']}" for key, video in candidates.items()})
            with st.expander(f"{track['title']}의 다른 후보 보기"):
                selected_id = st.selectbox(
                    "저장할 영상", options,
                    index=options.index(suggested_id) if suggested else 0,
                    format_func=labels.__getitem__, key=f"video_{preview_id}_{song_id}",
                )
            if (selected_id or None) != suggested_id:
                choices[song_id] = selected_id or None

        if st.form_submit_button("후보 한 번에 확정", type="primary", use_container_width=True):
            try:
                st.session_state["preview"] = api_request("POST", "/exports/preview/confirm", json={
                    "preview_id": preview_id,
                    "apply_suggestions": True,
                    "choices": choices,
                })
            except RuntimeError as exc:
                st.error(f"후보 확정 실패: {exc}")
            else:
                st.rerun()


def survey_editor(saved, *, managing=False):
    state = st.session_state
    picker_key = "profile_picker" if managing else "survey_picker"
    draft_key = "profile_draft" if managing else "taste_draft"

    def update_choices():
        choices = state[picker_key].choices
        if choices is not None:
            state[draft_key] = choices["selected"]
            state.taste_recent = choices["recent"]

    if not managing:
        st.markdown("**좋아하는 곡이나 가수를 합쳐 2~3개 골라 주세요.**")
    draft = state.setdefault(draft_key, saved.copy())
    recent = state.get("taste_recent", [])
    keys = list(dict.fromkeys([*draft, *recent]))
    items = [{"key": k, "name": k[2:], "artists": []} for k in keys if k.startswith("a:")]
    search_text = state.get(picker_key + "_query", "")
    try:
        details = lookup_songs([int(k[2:]) for k in keys if k.startswith("s:")])
        items.extend({"key": f"s:{s['song_id']}", "name": s["title"], "artists": s["artist"]} for s in details)
        matches = search_matches(search_text)
    except RuntimeError as exc:
        st.error(str(exc))
        return

    def update_query():
        state[picker_key + "_query"] = state[picker_key].query or ""

    render_search(data={"items": items + matches, "matches": [m["key"] for m in matches],
                        "query": search_text, "selected": draft, "recent": recent,
                        "limit": 1000000 if managing else 3}, key=picker_key,
                  on_query_change=update_query, on_choices_change=update_choices)

    ready = bool(draft) and set(draft) != set(saved) if managing else len(draft) in (2, 3)
    if managing and not draft:
        st.caption("한 개 이상 담아 저장하거나 아래에서 취향을 초기화할 수 있어요.")
    if st.button("변경사항 저장" if managing else "이 취향으로 시작하기",
                 type="primary", disabled=not ready):
        try:
            api_request("PUT", "/preferences" if managing else "/preferences/survey", json={
                "song_ids": [int(k[2:]) for k in draft if k.startswith("s:")],
                "artists": [k[2:] for k in draft if k.startswith("a:")],
            })
        except RuntimeError as exc:
            st.error(str(exc))
        else:
            state.pop(draft_key, None)
            if managing:
                st.toast("내 취향을 저장했어요.")
                st.switch_page(home_page)
            state.recommend_after_survey = True
            clear_export_state()
            st.rerun()


def skip_taste_setup():
    st.session_state.taste_setup_skipped = True


@st.dialog("내 음악 취향", on_dismiss=skip_taste_setup)
def show_taste_setup():
    state = st.session_state
    if "setup_login_link" in state:
        state.setup_playlist_url = state.pop("setup_login_link")
        state.setup_method = "YouTube 링크"
    method = st.radio("취향 등록 방법", ["곡·가수 선택", "YouTube 링크"],
                      horizontal=True, key="setup_method")
    if method == "곡·가수 선택":
        survey_editor([])
    else:
        render_playlist_import(setup=True)
    if st.button("나중에 할게요"):
        skip_taste_setup()
        st.rerun()


def load_preferences():
    try:
        return api_request("GET", "/preferences")
    except RuntimeError as exc:
        st.error(f"취향 설문을 불러올 수 없어요. 통합 백엔드를 재시작한 뒤 확인해 주세요. {exc}")
        st.stop()


def my_taste():
    state = st.session_state
    profile = load_preferences()
    song_ids = dict.fromkeys(profile["song_ids"])
    for playlist in profile["playlists"]:
        song_ids.update(dict.fromkeys(playlist))
    saved = [f"s:{i}" for i in song_ids] + [f"a:{a}" for a in profile["artists"]]
    st.title("내 취향")
    if notice := state.pop("taste_notice", None):
        st.success(notice)
    if saved:
        survey_editor(saved, managing=True)
    else:
        st.write("아직 저장한 곡이나 가수가 없어요.")
        if st.button("곡·가수 등록하기"):
            state.pop("taste_setup_skipped", None)
            st.switch_page(home_page)
    with st.expander("YouTube 플레이리스트로 취향 업데이트"):
        if profile["playlists"]:
            st.caption(f"취향에 반영한 재생목록 {len(profile['playlists'])}개")
        render_playlist_import()
    if not saved:
        return
    st.divider()
    st.caption("초기화하면 담아 둔 곡·가수와 플레이리스트에서 반영한 취향이 지워져요.")
    if st.button("내 취향 초기화"):
        try:
            api_request("DELETE", "/preferences")
        except RuntimeError as exc:
            st.error(str(exc))
        else:
            for key in ("taste_draft", "taste_recent", "taste_preview", "taste_setup_skipped", "recommend_after_survey",
                        "recommendation", "last_taste", "last_payload", "selected_song_ids"):
                state.pop(key, None)
            clear_export_state()
            st.switch_page(home_page)


def render_playlist_import(*, setup=False):
    state = st.session_state
    with st.container():
        if setup:
            st.caption("자주 듣는 플레이리스트를 알려주세요. 목록에서 찾은 곡을 바탕으로 음악 취향을 분석해요.")
        url = st.text_input("YouTube 또는 YouTube Music 재생목록 링크",
                            key="setup_playlist_url" if setup else "profile_playlist_url").strip()
        connected = state.get("youtube_connected", False)
        if not connected:
            st.caption("공개·일부 공개 재생목록은 링크만 넣으면 돼요.")
            with st.container(key="playlist_login_hint", horizontal=True, vertical_alignment="center", gap="xxsmall"):
                st.markdown("비공개 재생목록을 추가하시려면", width="content")
                if st.button("로그인", key="playlist_import_login", type="primary"):
                    if setup:
                        state.setup_login_link = url
                    state.show_youtube_login = True
                    st.rerun()
                st.markdown("해 주세요.", width="content")
        retry = connected and state.get("playlist_retry") == (setup, url)
        if st.button("재생목록 불러오기", disabled=not url) or retry:
            state.pop("playlist_retry", None)
            state.pop("taste_preview", None)
            try:
                with st.spinner("재생목록에서 곡을 찾고 있어요…"):
                    result = api_request("POST", "/preferences/playlist/preview", json={"url": url})
                state.taste_preview = {**result, "url": url}
            except PlaylistLoginRequired as exc:
                if setup:
                    state.setup_login_link = url
                state.playlist_login_notice = str(exc)
                if not connected:
                    state.playlist_retry = (setup, url)
                state.show_youtube_login = True
                st.rerun()
            except RuntimeError as exc:
                st.error(str(exc))
        result = state.get("taste_preview")
        if result and result["url"] == url:
            ids = result["song_ids"]
            st.write(f"영상 {result['total']}개에서 서로 다른 곡 {len(ids)}개를 찾았어요. "
                     f"미확인 {result['unmatched']}개 · 중복 {result['duplicates']}개")
            catalog = {s["song_id"]: s for s in lookup_songs(ids)}
            selected = st.multiselect("취향에 반영할 곡", ids, default=result["default_ids"],
                                      format_func=lambda i: label_song(catalog[i]), key=result["preview_id"])
            if not selected and not setup:
                st.caption("빈 목록을 적용하면 이 링크에서 이전에 반영한 곡도 해제돼요.")
            if st.button(f"{len(selected)}곡을 내 취향에 반영", disabled=setup and not selected):
                try:
                    api_request("PUT", "/preferences/playlist", json={
                        "playlist_id": result["playlist_id"], "preview_id": result["preview_id"], "song_ids": selected,
                    })
                except RuntimeError as exc:
                    st.error(str(exc))
                else:
                    state.pop("taste_preview")
                    state.pop("profile_draft", None)
                    notice = (f"선택한 {len(selected)}곡을 내 취향에 반영했어요." if selected
                              else "이 재생목록에서 반영한 곡을 해제했어요.")
                    if setup:
                        state.pop("taste_draft", None)
                        st.toast(notice)
                    else:
                        state.taste_notice = notice
                    st.rerun()


st.markdown("""
<style>
.block-container {max-width: 1180px; padding-top: 3.8rem; padding-bottom: 3rem;}
[data-testid="stSidebarNavLink"] {
  min-height: 2.6rem; padding-inline: .85rem; border-radius: .65rem;
  gap: .65rem; transition: background-color .12s;
}
[data-testid="stSidebarNavLink"]:hover {background: color-mix(in srgb, currentColor 6%, transparent);}
[data-testid="stSidebarNavLink"][aria-current="page"] {
  background: color-mix(in srgb, currentColor 11%, transparent); font-weight: 600;
}
.st-key-youtube_account {
  position: fixed;
  top: .45rem;
  right: 7.65rem;
  width: max-content;
  max-width: calc(100vw - 9rem);
  /* Sit above Streamlit's opaque toolbar background. */
  z-index: 999991;
}
.st-key-youtube_account button {
  border-radius: 999px;
  padding-inline: 1.15rem;
}
.st-key-playlist_import_login button {
  color: white; background-color: #b7404d; border-color: #b7404d;
  border-radius: 999px; padding-inline: .85rem;
}
.st-key-playlist_import_login button:hover {background-color: #963440; border-color: #963440;}
.youtube-account-status {font-size: .9rem; white-space: nowrap;}
.youtube-account-status::before {content: ""; display: inline-block; width: .48rem;
  height: .48rem; margin-right: .45rem; border-radius: 50%; background: #36b881; vertical-align: .08em;}
.hero {padding:1.45rem 1.7rem; border-radius:18px;
background:linear-gradient(115deg,rgba(105,85,190,.18),rgba(65,145,160,.12));
border:1px solid rgba(130,130,150,.22); margin-bottom:1.1rem;}
.muted {opacity:.68; font-size:.92rem;}
</style>
""", unsafe_allow_html=True)

def rewrite_brief():
    st.session_state.playlist_brief = ""
    for key in ("brief_analysis", "selected_label_ids", "recommend_after_survey"):
        st.session_state.pop(key, None)


def home():
    st.session_state.pop("profile_draft", None)
    st.markdown("""
    <div class="hero">
      <div style="font-size:.85rem;opacity:.7;letter-spacing:.08em;">PERSONAL MUSIC CURATOR</div>
      <h1 style="margin:.25rem 0 .4rem;">🎧 나만의 플레이리스트</h1>
      <div style="opacity:.82;">지금의 활동과 분위기에 어울리는 음악을 추천받고 YouTube에 저장해 보세요.</div>
    </div>
    """, unsafe_allow_html=True)

    profile = load_preferences()
    if not any(profile.values()) and not st.session_state.get("taste_setup_skipped") and not st.session_state.get("show_youtube_login"):
        show_taste_setup()

    with st.container(border=True):
        brief_column, count_column = st.columns([4, 1])
        with brief_column:
            playlist_brief = st.text_input(
                "어떤 플레이리스트를 만들고 싶나요? (선택)",
                placeholder="예: 저녁에 책을 읽으며 들을 차분한 음악",
                key="playlist_brief",
                max_chars=500,
            )
        with count_column:
            target_count = st.number_input(
                "추천 곡 수 (1~30)", min_value=1, max_value=30,
                value=RECOMMENDATION_COUNT, step=1, key="recommendation_count",
            )
        brief = playlist_brief.strip()
        analysis = st.session_state.get("brief_analysis")
        if analysis and analysis["text"] != brief:
            analysis = None
            st.session_state.pop("brief_analysis", None)
            st.session_state.pop("selected_label_ids", None)
        if st.button("AI로 추천 라벨 찾기", disabled=not brief,
                     help="입력한 문장을 OpenAI로 보내 분석해요. 제안된 조건은 직접 바꿀 수 있어요."):
            analysis = None
            st.session_state.pop("brief_analysis", None)
            try:
                with st.spinner("문장에서 추천 조건을 찾고 있어요…"):
                    labels = api_request("POST", "/recommendations/labels", json={"text": brief})
                    if not {"labels", "applicable_label_ids", "unsupported_conditions"} <= labels.keys():
                        raise RuntimeError("추천 조건을 확인하려면 업데이트된 백엔드를 다시 실행해 주세요.")
            except RuntimeError as exc:
                st.warning(str(exc))
            else:
                applicable_ids = labels["applicable_label_ids"]
                analysis = {"text": brief, "labels": [r for r in labels["labels"] if r["id"] in applicable_ids],
                            "unsupported": labels["unsupported_conditions"]}
                st.session_state.brief_analysis = analysis
                st.session_state.selected_label_ids = applicable_ids

        selected_label_ids = []
        activity_label = mood_label = "선택 안 함"
        unsupported = analysis.get("unsupported", []) if analysis else []
        partial_request = False
        if unsupported:
            st.warning("이번 추천에 적용할 수 없는 조건이 있어요.")
            st.text(" · ".join(unsupported))
        if analysis and analysis["labels"]:
            names = {row["id"]: row["label"] for row in analysis["labels"]}
            selected_label_ids = st.multiselect(
                "문장에서 찾은 추천 라벨", list(names), format_func=names.get,
                key="selected_label_ids", help="이번 추천에서 뺄 라벨은 ×를 눌러 주세요.",
            )
        elif not unsupported:
            if analysis:
                st.info("이 문장에서 찾은 라벨이 없어요. 원하는 조건을 직접 고를 수 있어요.")
            activity_column, mood_column = st.columns(2, gap="large")
            if "activity_label" in st.session_state and st.session_state.activity_label not in ACTIVITIES:
                previous = st.session_state.activity_label
                st.session_state.activity_label = {"공부": "집중", "작업": "집중", "드라이브": "이동"}.get(previous, "선택 안 함")
            if "mood_label" in st.session_state and st.session_state.mood_label not in MOODS:
                st.session_state.mood_label = "선택 안 함"
            with activity_column:
                activity_label = st.radio("언제 들을 건가요?", list(ACTIVITIES), horizontal=True, key="activity_label")
            with mood_column:
                mood_label = st.radio("어떤 분위기가 좋나요?", list(MOODS), horizontal=True, key="mood_label")
        if unsupported:
            if selected_label_ids:
                st.caption("선택한 라벨로 추천받거나 요청을 다시 써 주세요.")
                caption = f"{names[selected_label_ids[0]]} 추천받기" if len(selected_label_ids) == 1 else "선택한 조건으로 추천받기"
                partial_request = st.button(caption, type="primary", key="accept_partial")
            else:
                st.info("음악을 들을 상황이나 원하는 분위기를 다시 입력해 주세요. 예: 운동할 때 들을 신나는 곡")
            st.button("다시 쓰기", on_click=rewrite_brief)

    with st.expander("이번 추천에 특정 곡 포함·제외"):
        term = st.text_input("포함·제외할 곡 검색", max_chars=200, placeholder="곡명이나 가수 이름 입력")
        previous_ids = st.session_state.get("favorite_song_ids", [])
        song_by_id = {row["song_id"]: row for row in lookup_songs(previous_ids)}
        for item in search_matches(term.strip(), songs_only=True):
            song_by_id[int(item["key"][2:])] = {"title": item["name"], "artist": item["artists"]}
        favorite_ids = st.multiselect(
            "좋아하는 곡",
            options=list(song_by_id),
            format_func=lambda sid: label_song(song_by_id[sid]),
            key="favorite_song_ids",
            help="포함을 선택하면 고른 곡을 먼저 넣고, 나머지 자리를 추천곡으로 채워요. 제외를 선택하면 고른 곡을 빼고 추천해요.",
        )
        favorite_mode_label = st.radio("선호곡 반영 방식", list(FAVORITE_MODES), key="favorite_mode_label")

    st.session_state.home_inputs = {
        "favorite_song_ids": favorite_ids, "favorite_mode_label": favorite_mode_label,
        "activity_label": activity_label, "mood_label": mood_label, "playlist_brief": playlist_brief,
        "selected_label_ids": selected_label_ids, "recommendation_count": target_count,
    }

    payload = {
        "favorite_song_ids": [int(x) for x in favorite_ids],
        "activity": ACTIVITIES[activity_label],
        "mood": MOODS[mood_label],
        "label_ids": selected_label_ids,
        "favorite_mode": FAVORITE_MODES[favorite_mode_label],
        "limit": target_count,
    }
    selection_error = None
    if payload["favorite_mode"] == "mix" and len(favorite_ids) > target_count:
        selection_error = f"포함할 선호곡은 최대 {target_count}곡까지 선택해 주세요."
    if selection_error:
        st.warning(selection_error)

    recommend_now = st.session_state.pop("recommend_after_survey", False)
    needs_analysis = bool(brief and not analysis)
    if needs_analysis:
        st.caption("입력한 문장을 반영하려면 먼저 ‘AI로 추천 라벨 찾기’를 눌러 주세요.")
    if unsupported:
        submit = partial_request
    else:
        submit = st.button("✨ 음악 추천받기", type="primary", use_container_width=True,
                           disabled=bool(selection_error or needs_analysis)) or recommend_now
    if submit and not selection_error and not needs_analysis:
        clear_export_state()
        with st.spinner("추천 결과를 만들고 있어요..."):
            try:
                result = api_request("POST", "/recommendations", json=payload)
                st.session_state["recommendation"] = result
                st.session_state.playlist_history = []
                st.session_state.pinned_ids = []
                st.session_state.playlist_revision = 0
                st.session_state.opened_track_videos = set()
                st.session_state["selected_song_ids"] = [int(t["song_id"]) for t in result.get("tracks", [])]
                st.session_state["last_payload"] = payload
                st.session_state["last_brief"] = brief
                st.session_state["last_taste"] = profile
            except RuntimeError as exc:
                st.error(f"추천 요청 실패: {exc}")

    result = st.session_state.get("recommendation")
    if needs_analysis or (unsupported and (not selected_label_ids or
                          st.session_state.get("last_brief") != brief or st.session_state.get("last_payload") != payload)):
        st.stop()
    if not result:
        st.info("취향과 상황을 선택한 뒤 음악 추천을 받아보세요.")
        st.stop()
    if st.session_state.get("last_payload") != payload:
        if not selection_error:
            st.info("음악 추천받기를 다시 누르면 바꾼 선택이 반영돼요.")
        st.stop()
    if st.session_state.get("last_taste") != profile:
        st.caption("다음에 음악 추천받기를 누르면 바뀐 취향을 반영해요.")

    tracks = result.get("tracks", [])
    st.divider()
    st.subheader("추천 플레이리스트")
    if result.get("unmatched_labels"):
        st.info("현재 추천 후보에 매칭 데이터가 없어 점수에서 제외한 라벨 · " + ", ".join(result["unmatched_labels"]))
    st.caption(f"추천 ID: {result.get('recommendation_id', '-')}")
    if not tracks:
        st.warning("추천 결과가 비어 있습니다.")
        st.stop()

    st.session_state.setdefault("playlist_history", [])
    st.session_state.setdefault("pinned_ids", [])
    revision = st.session_state.setdefault("playlist_revision", 0)
    required = set(payload["favorite_song_ids"]) if payload["favorite_mode"] == "mix" else set()
    render_reroll(result, required)
    selected = set(st.session_state.get("selected_song_ids", []))
    for idx, track in enumerate(tracks, start=1):
        sid = int(track["song_id"])
        artists = artists_of(track)
        reasons = track.get("recommendation_reason", track.get("reason", []))
        if isinstance(reasons, str):
            reasons = [reasons]
        score = float(track.get("score", 0) or 0)
        with st.container(border=True):
            left, right = st.columns([0.08, 0.92], vertical_alignment="center")
            with left:
                st.markdown(f"### {idx:02d}")
            with right:
                st.markdown(f"**{track.get('title', '제목 없음')}**")
                st.caption(" · ".join(artists))
            c1, c2 = st.columns([1, 1])
            with c1:
                st.progress(max(0.0, min(score, 1.0)), text=f"추천 점수 {score:.0%}")
            with c2:
                include = st.checkbox(
                    "플레이리스트에 포함", value=sid in selected,
                    key=f"choose_{result.get('recommendation_id')}_{revision}_{sid}", on_change=clear_export_state,
                )
                if include:
                    selected.add(sid)
                else:
                    selected.discard(sid)
            pinned = st.session_state.pinned_ids
            pin_label = "📌 고정 해제" if sid in pinned else "📌 고정"
            if sid in required:
                pin_label = "포함할 선호곡 · 고정됨"
            if st.button(pin_label, disabled=sid in required, key=f"pin_{sid}"):
                remember_playlist()
                st.session_state.pinned_ids = [i for i in pinned if i != sid] if sid in pinned else [*pinned, sid]
                st.rerun()
            render_track_video(sid)
            if reasons:
                st.markdown("**추천 이유**")
                for reason in reasons:
                    st.markdown(f"- {reason}")

    st.session_state["selected_song_ids"] = [int(t["song_id"]) for t in tracks if int(t["song_id"]) in selected]
    chosen = [t for t in tracks if int(t["song_id"]) in selected]
    st.markdown(f"**현재 선택한 곡: {len(chosen)}곡**")
    for i, track in enumerate(chosen, start=1):
        st.write(f"{i}. **{track.get('title')}** — {', '.join(artists_of(track))}")

    st.divider()
    st.subheader("YouTube 저장")
    playlist_title = st.text_input("재생목록 제목", value="Team5 추천 재생목록", max_chars=100, key="playlist_title")
    st.session_state.home_inputs["playlist_title"] = playlist_title
    youtube_connected = st.session_state.get("youtube_connected", False)
    if not youtube_connected:
        st.caption("미리보기를 열려면 YouTube 로그인이 필요해요.")
    if st.button("YouTube 저장 전 미리보기", type="primary", use_container_width=True):
        if not youtube_connected:
            st.session_state["show_youtube_login"] = True
            st.rerun()
        clear_export_state()
        try:
            if not chosen:
                raise RuntimeError("미리보기에 포함할 곡을 한 곡 이상 선택해 주세요.")
            with st.spinner("YouTube에서 곡을 확인하고 있어요..."):
                preview = api_request(
                    "POST", "/exports/preview",
                    json={
                        "recommendation_id": result["recommendation_id"],
                        "selected_song_ids": [int(t["song_id"]) for t in chosen],
                    },
                )
            st.session_state["preview"] = preview
        except RuntimeError as exc:
            st.error(f"미리보기 실패: {exc}")

    preview = st.session_state.get("preview")
    if preview:
        st.markdown("#### 저장 전 확인")
        st.caption(f"미리보기 ID: {preview.get('preview_id', '-')}")
        savable = preview.get("savable_tracks", [])
        review_tracks = preview.get("review_tracks", [])
        excluded = preview.get("excluded_tracks", [])
        if review_tracks:
            titles = ", ".join(track["title"] for track in review_tracks)
            st.info(f"영상 후보를 확인할 곡은 {len(review_tracks)}곡이에요. {titles}")
            show_review_form(preview["preview_id"], review_tracks)
        c1, c2 = st.columns(2)
        with c1:
            st.markdown(f"**저장 가능한 곡 ({len(savable)})**")
            if savable:
                for i, track in enumerate(savable, start=1):
                    st.write(f"{i}. {track.get('title')} — {', '.join(artists_of(track))}")
            elif not review_tracks:
                st.info("저장 가능한 곡이 없습니다.")
        with c2:
            st.markdown(f"**제외된 곡 ({len(excluded)})**")
            if excluded:
                for track in excluded:
                    st.write(f"**{track.get('title')}**")
                    st.caption(track.get("reason", "제외 사유 없음"))
            else:
                st.success("제외된 곡이 없습니다.")
        st.warning("미리보기는 30분 동안 유효합니다. 곡 목록을 바꾸면 새 미리보기를 생성해야 합니다.")
        if savable and not review_tracks:
            if st.button("확인한 곡을 비공개 YouTube 재생목록으로 저장", type="primary", use_container_width=True):
                try:
                    with st.spinner("YouTube 재생목록을 생성하고 있어요..."):
                        saved = api_request(
                            "POST", "/exports/save",
                            json={
                                "recommendation_id": result["recommendation_id"],
                                "preview_id": preview["preview_id"],
                                "playlist_title": playlist_title,
                            },
                        )
                    st.session_state["save_result"] = saved
                except RuntimeError as exc:
                    st.error(f"저장 실패: {exc}")

    save_result = st.session_state.get("save_result")
    if save_result:
        st.divider()
        st.subheader("저장 결과")
        status = save_result.get("status")
        if status == "success":
            st.success(f"저장 완료: {save_result.get('saved_count', 0)}곡")
        elif status == "partial_success":
            st.warning(f"일부 곡 저장: {save_result.get('saved_count', 0)}곡")
        else:
            st.error(save_result.get("reason", "YouTube 저장에 실패했습니다."))
        st.write(f"제외된 곡: {save_result.get('excluded_count', 0)}곡")
        if save_result.get("playlist_url"):
            st.link_button("YouTube 재생목록 열기", save_result["playlist_url"])
        for failed in save_result.get("failed_tracks", []):
            st.caption(f"실패한 곡 ID {failed.get('song_id')}: {failed.get('reason')}")


def render_taste_report():
    st.title("취향 리포트")
    with st.container(border=True):
        st.subheader("내 음악 취향 유형")
        st.caption("리포트 준비 중이에요. 추천·저장 기록을 연결하면 여기에 내 취향이 표시돼요.")

    for column, label in zip(st.columns(3), ("누적 추천 요청", "저장한 플레이리스트", "저장된 총 곡 수")):
        column.metric(label, "—")

    for titles in (("주로 음악을 듣는 상황", "선호하는 분위기"), ("선호 아티스트 TOP 5", "자주 등장한 음악 태그")):
        for column, title in zip(st.columns(2), titles):
            with column.container(border=True):
                st.subheader(title)
                st.text("—")


home_page = st.Page(home, title="홈", icon=":material/home:", default=True)
taste_page = st.Page(my_taste, title="내 취향", icon=":material/favorite:", url_path="my-taste")
playlists_page = st.Page(lambda: render_library(lookup_songs([sid for _, ids in EXAMPLES for sid in ids]), api_request), title="내 플레이리스트",
                         icon=":material/queue_music:", url_path="my-playlists")
report_page = st.Page(render_taste_report, title="취향 리포트", icon=":material/bar_chart:", url_path="taste-report")
pages = [home_page, taste_page, playlists_page, report_page]
restore_tab_session(pages)
st.fragment(render_youtube_account, run_every=2 if st.session_state.get("show_youtube_login") else None)()
if st.session_state.get("show_youtube_login"):
    show_youtube_login()
welcome_complete = st.session_state.get("welcome_complete", False)
page = st.navigation(pages, position="sidebar" if welcome_complete else "hidden")
if not welcome_complete:
    if not st.session_state.get("show_youtube_login"):
        render_welcome()
    st.stop()
if page.url_path == home_page.url_path and st.session_state.get("last_page") in (taste_page.url_path, playlists_page.url_path, report_page.url_path):
    for key, value in st.session_state.get("home_inputs", {}).items():
        st.session_state[key] = value
st.session_state.last_page = page.url_path
page.run()
