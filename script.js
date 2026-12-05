const menuGrid = document.querySelector("#menuGrid");
const filters = document.querySelector("#filters");
const status = document.querySelector("#status");
const sheet = document.querySelector("#sheet");
const sImg = document.querySelector("#sImg");
const $ = id => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)");

// ticker: repeat the text until one track is wider than any screen, then clone it for a seamless loop
const tickerTrack = document.querySelector(".ticker-track");
tickerTrack.innerHTML = tickerTrack.innerHTML.repeat(6);
tickerTrack.after(tickerTrack.cloneNode(true));

// Fixed display order of categories (tabs and the "همه" list). Others go last, in CSV order.
const CATEGORY_ORDER = ["صبحانه", "رژیمی", "ساندویچ", "کته", "خوراک", "سالاد", "پیتزا", "نوشیدنی", "سرویس اضافه", "سس"];
const normCat = c => c.replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/\s+/g, " ").trim();
const catRank = c => {
    const i = CATEGORY_ORDER.indexOf(normCat(c));
    return i < 0 ? CATEGORY_ORDER.length : i;
};

let items = [];
let cats = [];
let cat = "همه";

function parseCSV(text) {
    const rows = [];
    let row = [];
    let value = "";
    let inQuotes = false;

    for (let i = 0; i < text.length; i++) {
        const char = text[i];
        const next = text[i + 1];

        if (char === '"' && inQuotes && next === '"') {
            value += '"';
            i++;
        } else if (char === '"') {
            inQuotes = !inQuotes;
        } else if (char === "," && !inQuotes) {
            row.push(value.trim());
            value = "";
        } else if ((char === "\n" || char === "\r") && !inQuotes) {
            if (char === "\r" && next === "\n") i++;
            row.push(value.trim());
            if (row.some(cell => cell !== "")) rows.push(row);
            row = [];
            value = "";
        } else {
            value += char;
        }
    }

    if (value.length || row.length) {
        row.push(value.trim());
        if (row.some(cell => cell !== "")) rows.push(row);
    }

    if (rows.length < 2) return [];

    const headers = rows[0].map(header => header.replace(/^\uFEFF/, "").trim().toLowerCase());

    return rows.slice(1).map(columns => {
        const item = {};
        headers.forEach((header, index) => { item[header] = columns[index] || ""; });
        return item;
    });
}

function escapeHTML(value = "") {
    return String(value).replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
    })[char]);
}

// `available` column: "0" = not on Snappfood right now; "1" (or missing/empty) = available
function isUnavailable(item) {
    return String(item.available || "").trim() === "0";
}

const PLACEHOLDER = "assets/placeholder.svg";
const imgSrc = item => (!item.image || item.image.includes("placeholder-images") ? PLACEHOLDER : item.image);
// a broken photo falls back to our own placeholder
addEventListener("error", e => {
    const img = e.target;
    if (img.tagName === "IMG" && !img.src.endsWith(PLACEHOLDER)) img.src = PLACEHOLDER;
}, true);

const money = p => (Number.isFinite(Number(p)) ? Number(p).toLocaleString("fa-IR") : String(p));
const label = item => (isUnavailable(item) ? "فعلاً موجود نیست" : "موجود");

// "همه": grouped by category in tab order; inside a category available items come first, CSV order kept
function visible() {
    const list = cat === "همه" ? items : items.filter(item => item.category === cat);
    const rank = item => cats.indexOf(item.category);
    return [...list].sort((a, b) => rank(a) - rank(b) || isUnavailable(a) - isUnavailable(b));
}

function renderMenu() {
    const list = visible();
    menuGrid.innerHTML = list.map(item => `
    <button class="card${isUnavailable(item) ? " off" : ""}" type="button" data-id="${item.id}"
        aria-label="${escapeHTML(item.name)}، ${label(item)}">
        <div class="ph"><img src="${escapeHTML(imgSrc(item))}" alt="" loading="lazy" decoding="async" /></div>
        <h3 class="nm">${escapeHTML(item.name)}</h3>
        <p class="ds">${escapeHTML(item.description)}</p>
        <p class="pr"><i class="st${isUnavailable(item) ? "" : " on"}"></i><span>${escapeHTML(money(item.price))} <small>تومان</small></span></p>
    </button>`).join("");
    status.hidden = list.length > 0;
    if (!list.length) status.textContent = "در این دسته هنوز موردی ثبت نشده است.";
}

function setCat(next) {
    if (next === cat) return;
    const apply = () => {
        cat = next;
        filters.querySelectorAll("button").forEach(b => {
            const on = b.dataset.cat === cat;
            b.classList.toggle("on", on);
            b.setAttribute("aria-pressed", on);
            if (on) b.scrollIntoView({ inline: "center", block: "nearest", behavior: calm.matches ? "auto" : "smooth" });
        });
        renderMenu();
        if (scrollY > filters.offsetTop) scrollTo(0, filters.offsetTop);
    };
    if (document.startViewTransition && !calm.matches) document.startViewTransition(apply);
    else apply();
}

function renderFilters() {
    cats = ["همه", ...[...new Set(items.map(item => item.category))].sort((a, b) => catRank(a) - catRank(b))];
    filters.innerHTML = cats.map(c => `
    <button type="button" data-cat="${escapeHTML(c)}" class="${c === cat ? "on" : ""}" aria-pressed="${c === cat}">${escapeHTML(c)}</button>`).join("");
}

filters.addEventListener("click", e => {
    const b = e.target.closest("button");
    if (b) setCat(b.dataset.cat);
});

// swipe sideways to move between categories (RTL: swipe left = next)
let sx = 0, sy = 0;
menuGrid.addEventListener("touchstart", e => { sx = e.touches[0].clientX; sy = e.touches[0].clientY; }, { passive: true });
menuGrid.addEventListener("touchend", e => {
    const dx = e.changedTouches[0].clientX - sx;
    const dy = e.changedTouches[0].clientY - sy;
    if (Math.abs(dx) < 70 || Math.abs(dy) > 50) return;
    const i = cats.indexOf(cat) + (dx < 0 ? 1 : -1);
    if (cats[i]) setCat(cats[i]);
}, { passive: true });

// item detail: a sheet inside the same page; #i<id> makes back button and shared links work
menuGrid.addEventListener("click", e => {
    const card = e.target.closest(".card");
    if (card) location.hash = "i" + card.dataset.id;
});

function openItem(id) {
    const item = items[id];
    if (!item) return;
    const off = isUnavailable(item);
    sheet.classList.toggle("off", off);
    sheet.classList.remove("out");
    sheet.style.transform = "";
    sImg.src = imgSrc(item);
    sImg.alt = item.name;
    $("sName").textContent = item.name;
    $("sDesc").textContent = item.description;
    $("sPrice").textContent = money(item.price);
    $("sDot").classList.toggle("on", !off);
    $("sLab").textContent = label(item);
    if (!sheet.open) sheet.showModal();
    sheet.scrollTop = 0;
}

// slide out first, then close; every way of closing goes through here
function dismiss() {
    if (!sheet.open || sheet.classList.contains("out")) return;
    sheet.style.transform = "";
    sheet.classList.add("out");
    setTimeout(() => {
        sheet.close();
        sheet.classList.remove("out");
    }, calm.matches ? 0 : 230);
}

function route() {
    const m = /^#i(\d+)$/.exec(location.hash);
    if (m) openItem(+m[1]);
    else dismiss();
}

sheet.addEventListener("click", e => {
    const r = sheet.getBoundingClientRect();
    const outside = e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    if (outside || e.target.closest("[data-close]")) dismiss();
});
sheet.addEventListener("cancel", e => { e.preventDefault(); dismiss(); });
sheet.addEventListener("close", () => {
    if (/^#i\d+$/.test(location.hash)) history.back();
});

// drag down on the handle or the photo to close
let drag = null;
sheet.addEventListener("pointerdown", e => {
    if (!e.target.closest(".grab, .ph") || sheet.scrollTop > 0) return;
    drag = { y: e.clientY, t: e.timeStamp, dy: 0, on: false };
});
sheet.addEventListener("pointermove", e => {
    if (!drag) return;
    drag.dy = Math.max(0, e.clientY - drag.y);
    if (!drag.on) {
        if (drag.dy < 6) return;
        drag.on = true;
        sheet.setPointerCapture(e.pointerId);
        sheet.style.transition = "none";
    }
    sheet.style.transform = `translateY(${drag.dy}px)`;
});
function endDrag(e) {
    if (!drag) return;
    const { dy, t, on } = drag;
    drag = null;
    if (!on) return;
    sheet.style.transition = "";
    if (dy > 110 || (dy > 30 && dy / (e.timeStamp - t) > .6)) dismiss();
    else sheet.style.transform = "";
}
sheet.addEventListener("pointerup", endDrag);
sheet.addEventListener("pointercancel", endDrag);
addEventListener("hashchange", route);

async function loadMenu() {
    try {
        const response = await fetch("./menu.csv", { cache: "no-store" });
        if (!response.ok) throw new Error("فایل منو پیدا نشد.");

        const text = await response.text();
        items = parseCSV(text)
            .filter(item => item.name && item.category && item.price)
            .map((item, id) => ({ ...item, id }));

        if (!items.length) throw new Error("در فایل CSV غذای کاملی ثبت نشده است.");

        renderFilters();
        renderMenu();
        route();
    } catch (error) {
        status.hidden = false;
        status.textContent = "منو بارگذاری نشد. اتصال اینترنت را بررسی کنید و دوباره تلاش کنید.";
        console.error(error);
    }
}

loadMenu();
