import streamlit as st


EXAMPLES = (
    ("집중 공부 플리", [428052, 350676, 247655]),
    ("운동 텐션 업", [613077, 341031, 205726]),
    ("새벽 휴식 플리", [154649, 141269, 80801]),
    ("작업용 잔잔한 BGM", [154649, 350676, 428052, 141269]),
)


def render_library(songs, api_request):
    st.title("내 플레이리스트")
    try:
        entries = api_request("GET", "/playlists")
    except RuntimeError as exc:
        st.error(f"저장한 목록을 불러올 수 없어요. {exc}")
        return
    library = {entry["url"]: entry for entry in entries}
    catalog = {song["song_id"]: song for song in songs}
    examples = {f"demo_{i}": {"title": title, "tracks": [catalog[s] for s in ids if s in catalog]}
                for i, (title, ids) in enumerate(EXAMPLES)}
    key = st.session_state.get("view_playlist_id")
    playlist = library.get(key) or examples.get(key)
    ratings = st.session_state.setdefault("playlist_ratings", {})
    disliked = st.session_state.setdefault("playlist_disliked", {})
    if playlist is None:
        if not library:
            st.write("아직 저장한 플레이리스트가 없어요.")
        for group, entries in (("저장한 목록", library), ("예시 플레이리스트", examples)):
            if not entries:
                continue
            st.subheader(group)
            for pid, entry in entries.items():
                score = entry.get("rating") if pid in library else ratings.get(pid)
                summary = f"★ {score}/5" if score else "평가 전"
                if st.button(f"{entry['title']} · {len(entry['tracks'])}곡 · {summary}", key=f"open_pl_{pid}",
                             width="stretch"):
                    st.session_state.view_playlist_id = pid
                    st.rerun()
        return
    if st.button("목록으로 돌아가기"):
        st.session_state.pop("view_playlist_id", None)
        st.rerun()
    st.subheader(playlist["title"])
    titles = {}
    for index, track in enumerate(playlist["tracks"], 1):
        title = f"{track['title']} — {', '.join(track.get('artists', track.get('artist', [])))}"
        titles[track["song_id"]] = title
        st.write(f"{index}. {title}")
    if playlist.get("url"):
        st.link_button("YouTube 재생목록 열기", playlist["url"])
    st.write("이 플레이리스트, 마음에 드셨나요?")
    rating_key = f"rating_{key}"
    rating = playlist.get("rating") if key in library else ratings.get(key)
    if rating_key not in st.session_state and rating:
        st.session_state[rating_key] = rating - 1
    stars = st.feedback("stars", key=rating_key)
    if stars is None:
        return
    st.caption(f"내 점수 {stars + 1}/5")
    dislike_key = f"disliked_{key}"
    if dislike_key not in st.session_state:
        st.session_state[dislike_key] = ([d["song_id"] for d in playlist["dislikes"] if d["reason"] == "song"]
                                        if key in library else disliked.get(key, []))
    selected = st.multiselect("곡 자체가 마음에 들지 않아요", list(titles), format_func=titles.get, key=dislike_key)
    context_key = f"context_{key}"
    if context_key not in st.session_state:
        st.session_state[context_key] = [d["song_id"] for d in playlist.get("dislikes", []) if d["reason"] == "context"]
    context = []
    if playlist.get("has_context_tags"):
        context = st.multiselect("이번 분위기에 어울리지 않은 곡", list(titles),
                                 format_func=titles.get, key=context_key)
    context_ratings = {}
    stored_context_ratings = {d["song_id"]: d.get("rating", 1) for d in playlist.get("dislikes", [])}
    for sid in context:
        context_ratings[sid] = st.radio(
            f"{titles[sid]} · 이번 분위기에 얼마나 맞았나요?", [1, 2], horizontal=True,
            format_func=lambda n: "전혀 안 맞아요" if n == 1 else "조금 안 맞아요",
            index=stored_context_ratings.get(sid, 1) - 1, key=f"context_rating_{key}_{sid}")
    if set(selected) & set(context):
        st.info("곡마다 이유를 하나만 골라 주세요.")
        return
    if st.button("평가 저장"):
        if review_id := playlist.get("review_id"):
            flags = ([{"song_id": i, "reason": "song"} for i in selected]
                     + [{"song_id": i, "reason": "context", "rating": context_ratings[i]} for i in context])
            try:
                api_request("PUT", f"/playlists/{review_id}/feedback", json={"rating": stars + 1, "dislikes": flags})
            except RuntimeError as exc:
                st.error(str(exc))
                return
        ratings[key] = stars + 1
        disliked[key] = list(selected)
        st.success("다음 추천에 평가를 반영해요." if playlist.get("review_id") else "이 목록의 평가를 현재 세션에 저장했어요.")
