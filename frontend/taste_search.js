const fold = value => value.normalize("NFKC").toLocaleLowerCase().trim();

function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

export default function ({parentElement, data, setStateValue}) {
    const input = parentElement.querySelector("input");
    const clear = parentElement.querySelector(".clear");
    const results = parentElement.querySelector(".results");
    const chips = parentElement.querySelector(".chips");
    const count = parentElement.querySelector(".count");
    const status = parentElement.querySelector('[role="status"]');
    const items = new Map(data.items.map(item => [item.key, item]));
    if (!input.dataset.initialized) {
        input.value = data.query || "";
        input.dataset.initialized = "1";
    }
    function notifyQuery() {
        clearTimeout(input.queryTimer);
        const text = input.value.trim();
        input.queryTimer = setTimeout(() => setStateValue("query", text), 120);
    }
    let selected = [...data.selected];
    let recent = [...data.recent];

    function publish() {
        setStateValue("choices", {selected, recent});
        render();
    }
    function setQuery(value) {
        input.value = value;
        notifyQuery();
        input.focus({preventScroll: true});
        render();
    }
    function select(item) {
        if (selected.includes(item.key) || selected.length >= data.limit) return;
        selected.push(item.key);
        recent = [item.key, ...recent.filter(key => key !== item.key)].slice(0, 10);
        setQuery("");
        publish();
    }
    function heading(text) {
        results.append(element("div", "heading", text));
    }
    function row(title, detail, icon, rounded, tail, action) {
        const line = element("div", "row");
        const button = element("button", "hit");
        const badge = element("span", rounded ? "icon round" : "icon", icon);
        badge.ariaHidden = "true";
        const copy = element("span", "copy");
        copy.append(element("span", "name", title));
        if (detail) copy.append(element("span", "detail", detail));
        button.append(badge, copy, element("span", "tail", tail));
        button.onclick = action;
        line.append(button);
        results.append(line);
        return button;
    }
    function showItem(item, showForget = false) {
        const artist = item.key.startsWith("a:");
        const chosen = selected.includes(item.key);
        const detail = artist ? "가수" : "곡 · " + item.artists.join(", ");
        const button = row(item.name, detail, artist ? Array.from(item.name)[0] : "♪",
            artist, chosen ? "✓" : "+", () => select(item));
        button.disabled = chosen || selected.length >= data.limit;
        button.setAttribute("aria-label", detail + " · " + item.name + (chosen ? " 선택됨" : " 선택"));
        if (showForget) {
            const forget = element("button", "forget", "×");
            forget.setAttribute("aria-label", item.name + " 최근 목록에서 지우기");
            forget.onclick = () => {
                recent = recent.filter(key => key !== item.key);
                input.focus();
                publish();
            };
            button.parentElement.append(forget);
        }
    }
    function render() {
        chips.replaceChildren();
        count.textContent = selected.length + "개";
        if (!selected.length) chips.append(element("span", "empty", "담은 곡이나 가수가 없어요."));
        for (const key of selected) {
            const item = items.get(key);
            if (!item) continue;
            const chip = element("span", "chip");
            const title = key.startsWith("a:") ? "가수 · " + item.name : item.name + " · " + item.artists.join(", ");
            const remove = element("button", "remove", "×");
            remove.setAttribute("aria-label", item.name + " 선택 해제");
            remove.onclick = () => {
                selected = selected.filter(value => value !== key);
                input.focus();
                publish();
            };
            chip.append(element("span", "name", title), remove);
            chips.append(chip);
        }
        results.replaceChildren();
        const query = fold(input.value);
        clear.hidden = !input.value;
        if (!query) {
            if (recent.length) {
                heading("최근 선택");
                recent.filter(key => items.has(key)).forEach(key => showItem(items.get(key), true));
            }
            status.textContent = selected.length + "개 선택됨";
            return;
        }
        if (query !== fold(data.query || "")) {
            status.textContent = "검색 중";
            return;
        }
        const ranked = data.matches.map(key => {
            const item = items.get(key);
            return {item, rank: fold(item.name).includes(query) ? 0 : 3};
        });
        const suggestions = new Set();
        for (const {item, rank} of ranked) {
            if (rank < 3) suggestions.add(item.name);
            if (suggestions.size === 5) break;
        }
        for (const term of suggestions) {
            const button = row(term, "", "⌕", true, "↖", () => setQuery(term));
            button.setAttribute("aria-label", term + " 검색어로 채우기");
        }
        const matches = ranked.slice(0, 10);
        if (matches.length) {
            heading("곡·가수");
            matches.forEach(({item}) => showItem(item));
        } else {
            results.append(element("p", "empty", "일치하는 곡이나 가수가 없어요."));
        }
        status.textContent = "곡·가수 검색 결과 " + matches.length + "개";
    }
    input.maxLength = 200;
    input.oninput = () => { render(); notifyQuery(); };
    clear.onclick = () => setQuery("");
    parentElement.querySelector(".picker").onkeydown = event => {
        if (event.isComposing || event.keyCode === 229) return;
        if (event.key === "Escape") {
            setQuery("");
            return;
        }
        if (!["ArrowDown", "ArrowUp"].includes(event.key)) return;
        const buttons = [...results.querySelectorAll(".hit:not(:disabled)")];
        if (!buttons.length) return;
        event.preventDefault();
        const index = buttons.indexOf(event.target);
        if (event.key === "ArrowUp" && index <= 0) input.focus();
        else buttons[Math.min(buttons.length - 1, index + (event.key === "ArrowDown" ? 1 : -1))].focus();
    };
    render();
}
