from pathlib import Path

import streamlit as st


ASSETS = Path(__file__).parent
render_search = st.components.v2.component(
    "taste_search",
    html="""
        <section class="picker" aria-label="선호곡과 가수 선택">
            <label for="taste-query">곡 또는 가수 검색</label>
            <div class="field">
                <span aria-hidden="true">⌕</span>
                <input id="taste-query" type="text" autocomplete="off"
                       placeholder="어떤 곡이나 가수를 좋아하세요?" enterkeyhint="search">
                <button class="clear" aria-label="검색어 지우기" hidden>×</button>
            </div>
            <div class="results"></div>
            <section class="basket" aria-label="취향 장바구니">
                <div class="basket-title">취향 장바구니 <span class="count"></span></div>
                <div class="chips"></div>
            </section>
            <span class="sr" role="status"></span>
        </section>
    """,
    css=(ASSETS / "taste_search.css").read_text(encoding="utf-8"),
    js=(ASSETS / "taste_search.js").read_text(encoding="utf-8"),
)
