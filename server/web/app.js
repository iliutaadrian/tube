// Tube web app. Plain JS, no build step. Hash routes, state lives on the server.
// Every visit is a page object with its own root element. A page writes only into its own root and draws its videos
// whole from its data: a late answer never lands on a newer page, and Back shows the very same page again.
import { ago, calm, chapters, clock, count, dayGroup, esc, linkify, many, mins, seenOn, uploadDate, videoIn } from "./text.js";

const view = document.getElementById("view");
const nav = document.getElementById("nav");
const searchBox = document.getElementById("q");
const recentBox = document.getElementById("recent");
const veil = document.getElementById("veil");
const noteBox = document.getElementById("note");
const TOKEN_KEY = "tube.token";

// A button that waits is aria-disabled, never disabled: that would take the keyboard's place from it.
const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const waitHtml = (words) => `<p class="wait" role="status">${words}</p>`;
const headHtml = (title, button = "") => `<div class="head"><h1>${esc(title)}</h1>${button}</div>`;
const facts = (...parts) => parts.filter(Boolean).join(" · ");

// ---------- the server ----------
const token = () => { try { return localStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; } };

async function api(path, { method = "GET", body } = {}) {
  let res, data;
  try {
    res = await fetch("/api/" + path, {
      method,
      headers: { Authorization: "Bearer " + token(), ...(body && { "Content-Type": "application/json" }) },
      body: body && JSON.stringify(body),
    });
    data = await res.json();
  } catch { /* no answer, or the proxy's instead of Tube's */ }
  if (res?.ok && data) return data;
  if (res?.status === 401) askToken();
  const reason = data?.error || (navigator.onLine ? "The home server is not answering." : "No connection on this device.");
  throw Object.assign(new Error(reason), { status: res?.status });
}

function askToken() {
  if (document.getElementById("tokenForm")) return;  // more requests are refused, and what M types in it must stay
  shown.leave?.();
  view.innerHTML = `<div class="narrow">${headHtml("Token")}
    <p class="meta">Paste the app token from tube.json. It is stored only in this browser.</p>
    ${token() ? '<p class="error" role="alert">That token was not accepted.</p>' : ""}
    <form class="add" id="tokenForm" style="margin-top:12px"><input type="password" required pattern="[ -~]+" title="Letters, digits and signs without accents"
      placeholder="App token" autocomplete="off" aria-label="App token"><button class="btn">Save</button></form></div>`;
  document.getElementById("tokenForm").addEventListener("submit", (e) => {
    e.preventDefault();
    try { localStorage.setItem(TOKEN_KEY, e.target.querySelector("input").value.trim()); } catch { /* private mode */ }
    visit();
  });
}

// ---------- the note ----------
let noteTimer;

function note(words, button, act) {
  clearTimeout(noteTimer);
  noteTimer = setTimeout(() => noteBox.replaceChildren(), 8000);
  noteBox.innerHTML = `<span class="grow">${esc(words)}</span>${button ? `<button>${button}</button>` : ""}`;
  noteBox.querySelector("button")?.addEventListener("click", () => { noteBox.replaceChildren(); act(); });
}
const fail = (err) => { if (err.status !== 401) note(err.message); };

// ---------- which page is on the screen ----------
const ROUTES = {
  home: { draw: homePage, tab: "home", kept: true },
  subs: { draw: (page) => followedPage(page, CHANNELS), tab: "subs", kept: true },
  foryou: { draw: (page) => followedPage(page, INTERESTS), tab: "foryou", kept: true },
  later: { draw: laterPage, tab: "later", kept: true },
  history: { draw: historyPage, tab: "history", kept: true },
  search: { draw: searchPage, tab: "search", kept: true },
  watch: { draw: watchPage },
  channels: { draw: (page) => editPage(page, CHANNELS), tab: "subs" },
  interests: { draw: (page) => editPage(page, INTERESTS), tab: "foryou" },
};
const kept = new Map();  // the 12 newest lists, by the key of their history entry
let shown;               // the page on the screen

const here = () => location.hash || "#/";

// A page for the open history entry, not loaded yet.
function newPage() {
  const [path, query] = here().replace(/^#\/?/, "").split("?");
  let section, args = [];
  try { [section = "home", ...args] = path.split("/").filter(Boolean).map(decodeURIComponent); } catch { /* no such page */ }
  return {
    ...history.state, args, route: Object.hasOwn(ROUTES, section) ? ROUTES[section] : { draw: missingPage },
    q: section === "watch" ? history.state.q : (new URLSearchParams(query).get("q") || "").trim(),
    root: document.createElement("div"), name: "Home", title: "Tube", y: 0, videos: [],
  };
}

function entitle(page, name, title = name) {
  page.name = name;
  page.title = title + " · Tube";
  if (page === shown) document.title = page.title;
}

// What a new history entry remembers: the words in the search box, and the list M came from with the steps back to it.
function cameFrom(left) {
  if (left?.route.kept) return { q: left.q, list: left.name, steps: 1 };
  if (left?.list) return { q: left.q, list: left.list, steps: left.steps + 1 };
  return { q: "" };
}

function visit() {
  const left = shown;
  if (left) { left.y = scrollY; left.leave?.(); }
  closeRecent();
  // A random key, because a counter starts again after a reload while the older entries keep theirs.
  if (!history.state) history.replaceState({ key: Math.random(), ...cameFrom(left) }, "");
  const old = kept.get(history.state.key), page = old || newPage();
  keep(page);
  show(page);
  if (!old) load(page);
  else if (page.route === ROUTES.home) refresh(page);
}

// Opens the address. The one that is already open loads fresh, from the top.
function go(hash) {
  if (hash !== here()) { location.hash = hash; return; }
  kept.delete(shown.key);
  visit();
}

function keep(page) {
  if (!page.route.kept) return;
  kept.delete(page.key);
  kept.set(page.key, page);
  if (kept.size > 12) kept.delete(kept.keys().next().value);
}

function show(page) {
  shown = page;
  view.replaceChildren(page.root);
  document.title = page.title;
  searchBox.value = page.q;
  nav.dataset.on = page.route.tab || "";
  for (const item of nav.children) item.ariaCurrent = item.dataset.nav === page.route.tab ? "page" : null;
  scrollTo(0, page.y);
}

async function load(page) {
  page.root.innerHTML = waitHtml("Loading…");
  try {
    await writes;
    await page.route.draw(page);
  } catch (err) {
    if (kept.get(page.key) === page) kept.delete(page.key);  // Back to it tries again
    page.root.innerHTML = `<div class="empty"><p class="error" role="alert">${esc(err.message)}</p><button class="btn" data-again>Try again</button></div>`;
  }
}

// Draws the page again where nobody sees it, and swaps once that is complete, still wanted and different.
async function refresh(page) {
  const fresh = newPage(), before = writes;
  try {
    await before;
    await fresh.route.draw(fresh);
  } catch (err) {
    if (page === shown) fail(err);
    return;
  }
  if (page !== shown || before !== writes || fresh.root.innerHTML === page.root.innerHTML) return;
  shown = fresh;
  keep(fresh);
  swap(view, fresh.root);
  document.title = fresh.title;
}

// Puts `next` into the element. Loaded pictures move along, or they would blink, and the keyboard keeps its place.
function swap(el, next) {
  const reached = ":is(a, button, input, summary):not([tabindex])";
  const loaded = new Map([...el.querySelectorAll("img")].map((img) => [img.src, img]));
  for (const img of next.querySelectorAll("img")) {
    const same = loaded.get(img.src);
    if (loaded.delete(img.src)) img.replaceWith(same);
  }
  const at = [...el.querySelectorAll(reached)].indexOf(el.querySelector(":focus-visible"));
  el.replaceChildren(next);
  el.querySelectorAll(reached)[at]?.focus({ preventScroll: true });
}

// Draws the html in the element. Nothing happens when it is there already, so a press that is under way is not lost.
function fill(el, html) {
  if (el.drawn === html) return;
  el.drawn = html;
  const next = document.createElement("template");
  next.innerHTML = html;
  swap(el, next.content);
}

function missingPage(page) {
  entitle(page, "Page not found");
  page.root.innerHTML = '<div class="empty">Page not found.<br><a class="btn" href="#/">Go to Home</a></div>';
}

// ---------- what M does with a video ----------
let writes = Promise.resolve();  // one after the other, in the order they were made

// Stores the change, then every page that shows the video draws the new state, also the ones Back leads to.
function setState(vid, change) {
  const write = writes.then(() => api("state", { method: "POST", body: { vid, ...change } })).then((now) => {
    delete now.seen_at;  // a card in History stays under its day until the list is loaded again
    for (const page of new Set([shown, ...kept.values()])) {
      const same = page.videos.filter((v) => v.vid === vid);
      same.forEach((v) => Object.assign(v, now));
      if (same.length) page.draw();
    }
  });
  // One that hangs must not hold up the next, nor the pages that wait for it.
  writes = Promise.race([write.catch(() => {}), new Promise((done) => setTimeout(done, 5000))]);
  return write;
}

// ---------- cards ----------
// A card is drawn by the kind of list it stands in. These kinds hold a video by its state, so a card can leave while
// the list is on the screen. `off` is what the × on it sends, `back` what Undo sends.
const STARTED = {
  holds: (v) => v.place > 0 && !v.watched && !v.hidden,
  x: "Remove from Continue watching", off: { hidden: true }, back: { hidden: false },
};
const BY_STATE = {
  continue: STARTED,
  unfinished: STARTED,
  later: { holds: (v) => v.later, x: "Remove from Watch later", off: { later: false }, back: { later: true } },
  liked: { holds: (v) => v.liked },
};
const held = (videos, kind) => BY_STATE[kind] ? videos.filter(BY_STATE[kind].holds) : videos;
const byDay = (kind) => kind === "history" || kind === "unfinished";

const picture = (vid) => `https://i.ytimg.com/vi/${esc(vid)}/hqdefault.jpg`;
const lengthOf = (v) => v.seen_duration || v.duration;
const channelHtml = (v) => v.channel_id ? `<a href="#/subs/${esc(v.channel_id)}">${esc(v.channel)}</a>` : esc(v.channel);

function badgeHtml(v) {
  const length = lengthOf(v);
  if (v.watched) return `<span class="badge done">${icon("check")}Watched</span>`;
  if (!length) return "";
  if (!v.place) return `<span class="badge">${mins(length)}</span>`;
  return `<span class="bar"><i style="width:${Math.round(v.place / length * 100)}%"></i></span><span class="badge">${mins(length - v.place)} left</span>`;
}

function cardHtml(v, kind) {
  const link = "#/watch/" + esc(v.vid), x = BY_STATE[kind]?.x;
  const channel = kind !== "channel" && kind !== "more" && channelHtml(v);
  const line = byDay(kind) ? seenOn(v.seen_at)
    : v.place && !v.watched ? ""
    : facts(ago(v.published), kind === "youtube" && v.views !== null && many(count(v.views), "view"));
  return `<article class="card${v.watched ? " watched" : ""}" data-vid="${esc(v.vid)}">
    <a class="thumb" href="${link}" tabindex="-1" aria-hidden="true"><img loading="lazy" alt="" src="${picture(v.vid)}">${badgeHtml(v)}</a>
    <div class="words"><h3><a href="${link}">${esc(calm(v.title))}</a></h3>
      ${channel ? `<div class="meta">${channel}</div>` : ""}${line ? `<div class="meta">${line}</div>` : ""}</div>
    ${x ? `<button class="x" data-off="${kind}" aria-label="${x}" title="${x}">${icon("close")}</button>`
      : `<button class="save" data-later aria-pressed="${v.later}" aria-label="Watch later" title="Watch later">${icon(v.later ? "check" : "plus")}</button>`}
  </article>`;
}

const gridHtml = (videos, kind) => `<div class="grid">${videos.map((v) => cardHtml(v, kind)).join("")}</div>`;
const sectionHtml = (title, body, link) => `<section class="shelf"><div class="shelf-head"><h2>${esc(title)}</h2>${
  link ? `<a href="${esc(link)}">See all</a>` : ""}</div>${body}</section>`;

// A heading with its videos, or nothing at all without one.
function shelfHtml(title, videos, kind, link) {
  const cards = held(videos, kind);
  return cards.length ? sectionHtml(title, gridHtml(cards, kind), link) : "";
}

// Gives the keyboard a place when its button went away, not when M has moved on with it.
function catchFocus(el) {
  if (document.activeElement === document.body) el?.focus({ preventScroll: true });
}

// The keyboard goes from "Undo", which is gone, to the card that came back.
function putBack(vid, list) {
  setState(vid, list.back).then(() => catchFocus(view.querySelector(`.card[data-vid="${vid}"]:has(.x) h3 a`)), fail);
}

view.addEventListener("click", (e) => {
  if (e.target.closest("[data-again]")) go(here());
  const button = e.target.closest("[data-later], [data-off]");
  if (!button) return;
  const { vid } = button.closest(".card").dataset, list = BY_STATE[button.dataset.off];
  if (list) setState(vid, list.off).then(() => note("Removed", "Undo", () => putBack(vid, list)), fail);
  else setState(vid, { later: button.ariaPressed !== "true" }).catch(fail);
});

// ---------- lists ----------
async function homePage(page) {
  const { shelves } = await api("home");
  page.videos = shelves.flatMap((s) => s.videos);
  page.draw = () => fill(page.root, '<h1 class="sr">Home</h1>' + (shelves.map((s) => shelfHtml(s.title, s.videos, s.id, s.link)).join("")
    || '<div class="empty">Nothing here yet.<br><a class="btn" href="#/channels">Edit channels</a> <a class="btn" href="#/interests">Edit interests</a></div>'));
  page.draw();
}

const joined = (videos, more) => {
  const have = new Set(videos.map((v) => v.vid));  // a video that came or was played since moves the list on, so one can come again
  return [...videos, ...more.filter((v) => !have.has(v.vid))];
};

// The "Show more" button of a page. `grow` loads the next videos, and the button says how that goes.
function moreButton(page, grow) {
  let words = "Show more";
  return {
    html: () => `<button class="btn more"${words === "Loading…" ? ' aria-disabled="true"' : ""}>${words}</button>`,
    async press() {
      if (words === "Loading…") return;
      words = "Loading…";
      page.draw();
      try {
        await grow();
        words = "Show more";
      } catch {
        words = "Could not load. Try again";
      }
      page.draw();
    },
  };
}

// The videos of a list, below its head. It grows only when asked: one "Show more" button, no endless scroll.
function drawList(page, head, { path, kind, empty }, { videos, next }) {
  const more = moreButton(page, async () => {
    const gone = page.videos.length - held(page.videos, kind).length;  // the server's list is shorter by these
    const data = await api(`${path}&offset=${next - gone}`);
    page.videos = joined(page.videos, data.videos);
    next = data.next === null ? null : data.next + gone;
  });
  page.root.innerHTML = head + "<div></div>";
  page.videos = videos;
  page.draw = () => {
    const cards = held(page.videos, kind);
    const grids = !byDay(kind) ? gridHtml(cards, kind)
      : [...Map.groupBy(cards, (v) => dayGroup(v.seen_at))].map(([day, some]) => `<h2 class="day">${day}</h2>${gridHtml(some, kind)}`).join("");
    fill(page.root.lastChild, next === null ? (cards.length ? grids : `<p class="empty">${empty}</p>`) : grids + more.html());
  };
  page.root.addEventListener("click", (e) => { if (e.target.closest(".more")) more.press(); });
  page.draw();
}

const chipHtml = (link, name, on) => `<a class="chip" href="${esc(link)}"${on ? ' aria-current="page"' : ""}>${esc(name)}</a>`;

async function laterPage(page) {
  entitle(page, "Watch later");
  const list = { path: "list?kind=later", kind: "later", empty: "Nothing saved. “Watch later” on a video puts it here." };
  drawList(page, headHtml("Watch later"), list, await api(list.path));
}

const HISTORY = {
  history: { chip: "All", name: "History", link: "#/history", empty: "Nothing watched. Every video you play comes here." },
  unfinished: { chip: "Unfinished", name: "Unfinished", link: "#/history/unfinished", empty: "Nothing unfinished. A video you stop half way comes here." },
  liked: { chip: "Liked", name: "Liked", link: "#/history/liked", empty: "Nothing liked. “Like” is under “More” on a video." },
};

async function historyPage(page) {
  const [kind = "history"] = page.args;
  if (!Object.hasOwn(HISTORY, kind)) return missingPage(page);
  const { name, empty } = HISTORY[kind], list = { path: "list?kind=" + kind, kind, empty };
  entitle(page, name);
  const chips = Object.values(HISTORY).map((h) => chipHtml(h.link, h.chip, h.name === name)).join("");
  drawList(page, `${headHtml("History")}<div class="chips">${chips}</div>`, list, await api(list.path));
}

// ---------- channels and interests ----------
const CHANNELS = {
  api: "channels", one: "channel", title: "Channels", link: "#/subs", path: "subs?channel=", choose: "Choose a channel",
  none: "No channels yet. “Edit channels” adds them.", empty: "No videos yet. The first load of a channel can take a minute.",
  field: "url", label: "Channel to add", hint: "Address or @name of a channel", busy: "Reading channel…", checked: "checked",
  ask: (name) => `Remove ${name}? What you watched stays in History.`,
};
const INTERESTS = {
  api: "interests", one: "interest", title: "For you", link: "#/foryou", path: "foryou?interest=",
  none: "No interests yet. “Edit interests” adds them.", empty: "Nothing new. YouTube is searched again once a day.",
  field: "name", label: "Interest to add", hint: "e.g. woodworking jigs", busy: "Searching YouTube…", checked: "searched",
  ask: (name) => `Remove “${name}”?`,
};

// The videos of all that M follows, or of the one in the address.
async function followedPage(page, group) {
  const [id = ""] = page.args, path = group.path + encodeURIComponent(id);
  entitle(page, group.title);
  const [{ [group.api]: all }, first] = await Promise.all([api(group.api), api(path)]);
  const one = all.find((g) => String(g.id) === id);
  if (id && !one) return missingPage(page);
  if (one) entitle(page, one.name);
  const chips = all.length < 2 ? "" : `${group.choose
    ? `<button class="btn choose" aria-expanded="false" aria-controls="chips">${group.choose}${icon("down")}</button>` : ""}
    <div class="chips" id="chips">${chipHtml(group.link, "All", !id)}${all.map((g) => chipHtml(`${group.link}/${g.id}`, g.name, g === one)).join("")}</div>`;
  const head = headHtml(page.name, `<a class="btn" href="#/${group.api}">${icon("edit")}Edit ${group.api}</a>`) + chips;
  drawList(page, head, { path, kind: one && group === CHANNELS ? "channel" : group.api, empty: all.length ? group.empty : group.none }, first);
  page.root.querySelector(".choose")?.addEventListener("click", ({ currentTarget: button }) => {
    button.ariaExpanded = button.ariaExpanded !== "true";
  });
}

async function editPage(page, group) {
  entitle(page, "Edit " + group.api);
  const { [group.api]: all } = await api(group.api);
  const checked = ago(Math.min(...all.map((g) => g.refreshed_at)));
  page.root.innerHTML = `<div class="narrow">${headHtml(page.name)}
    <div class="chips">${chipHtml("#/channels", "Channels", group === CHANNELS)}${chipHtml("#/interests", "Interests", group === INTERESTS)}</div>
    <form class="add"><input placeholder="${group.hint}" aria-label="${group.label}" autocomplete="off"><button class="btn">Add</button></form>
    ${all.length ? `<p class="meta" style="margin-bottom:12px">${many(all.length, group.one)}${checked && `, ${group.checked} ${checked}`}</p>
    <div class="rows">${all.map((g) => `<div class="row"><a class="grow" href="${group.link}/${esc(g.id)}"><strong>${esc(g.name)}</strong>
      <span class="meta">${many(g.videos, "video")}</span>${g.error ? `<span class="meta error">${esc(g.error)}</span>` : ""}</a>
      <button class="btn remove" data-id="${esc(g.id)}">Remove</button></div>`).join("")}</div>`
      : `<p class="empty">No ${group.api} yet.</p>`}</div>`;

  // Back would show the lists of these tabs as they were.
  const changed = (...tabs) => {
    for (const [key, list] of kept) if (tabs.includes(list.route.tab) && list !== shown) kept.delete(key);
    if (page === shown) refresh(page);
  };
  page.root.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const [input, button] = e.target.children;
    if (button.ariaDisabled) return;
    button.focus();  // off the field, or the phone's keyboard covers the answer
    button.ariaDisabled = "true";
    button.textContent = group.busy;
    try {
      const added = await api(group.api, { method: "POST", body: { [group.field]: input.value } });
      note(`${added.name} added${added.videos ? ", " + many(added.videos, "video") : ""}`);
      changed(page.route.tab);
    } catch (err) { fail(err); }
    button.ariaDisabled = null;
    button.textContent = "Add";
  });
  page.root.addEventListener("click", async (e) => {
    const { id } = e.target.closest(".remove")?.dataset || {};
    if (!id || !confirm(group.ask(all.find((g) => String(g.id) === id).name))) return;
    try {
      await api(`${group.api}/${encodeURIComponent(id)}`, { method: "DELETE" });
      changed(page.route.tab, group === CHANNELS && "search");  // a search goes on by offset, and would skip matches
    } catch (err) { fail(err); }
  });
}

// ---------- search ----------
async function searchPage(page) {
  const { q } = page, query = "q=" + encodeURIComponent(q);
  if (!q) return missingPage(page);
  entitle(page, `“${q}”`, `“${q}” · Search`);
  // M's own channels answer at once, YouTube after seconds. Asked together, drawn as they come.
  const asked = api("search?" + query).then(
    ({ youtube, error }) => ({ youtube, problem: error && "YouTube did not answer this search.", said: error }),
    (err) => ({ youtube: [], problem: err.message }));
  const own = "search?in=channels&" + query;
  let { subs, next } = await api(own), answer = null;
  let folded = Math.max(0, subs.length - 4);  // the ones behind the button, already here
  const more = moreButton(page, async () => {
    const data = await api(`${own}&offset=${next}`);
    subs = joined(subs, data.subs);
    next = data.next;
  });
  page.root.innerHTML = `<h1 class="sr">Results for ${esc(q)}</h1><div></div><div></div>`;
  const youtubeHtml = (above) => {
    if (!answer) return sectionHtml("YouTube", waitHtml("Searching YouTube, a few seconds…"));
    if (answer.problem) return sectionHtml("YouTube", `<p class="error" role="alert">${esc(answer.problem)}</p>
      <p style="margin:12px 0"><button class="btn" data-again>${icon("again")}Search again</button></p>
      ${answer.said ? `<details class="narrow"><summary>What YouTube said</summary><div class="text"><p class="meta">${esc(answer.said)}</p></div></details>` : ""}`);
    if (!subs.length && !answer.youtube.length) return `<p class="empty">No matches for “${esc(q)}”.</p>`;
    return shelfHtml("YouTube", answer.youtube.filter((v) => !above.includes(v.vid)), "youtube");
  };
  page.draw = () => {
    page.videos = [...subs, ...(answer?.youtube || [])];
    const above = subs.slice(0, subs.length - folded);
    fill(page.root.children[1], shelfHtml("Your channels", above, "own")
      + (folded ? `<button class="btn more">Show ${folded} more</button>` : next === null ? "" : more.html()));
    fill(page.root.children[2], youtubeHtml(above.map((v) => v.vid)));
  };
  page.root.addEventListener("click", (e) => {
    if (e.target.closest(".more")) {
      if (folded) { folded = 0; page.draw(); } else more.press();
    }
    // Words are remembered once they led somewhere, so a typing mistake never is.
    if (e.target.closest('a[href^="#/watch/"]')) api("searches", { method: "POST", body: { q } }).then(setSearches, () => {});
  });
  page.draw();
  answer = await asked;
  page.draw();
}

// ---------- words searched before ----------
let searches = [];
let filter = null;  // the words that contain this text are shown. null: the panel is closed

function drawRecent() {
  const rows = filter === null ? [] : searches.filter((q) => q.toLowerCase().includes(filter));
  fill(recentBox, rows.map((q) => `<div class="row">
    <a class="grow" href="#/search?q=${encodeURIComponent(q)}">${icon("history")}<span>${esc(q)}</span></a>
    <button type="button" class="x" data-q="${esc(q)}" aria-label="Forget “${esc(q)}”">${icon("close")}</button></div>`).join(""));
  recentBox.hidden = veil.hidden = !rows.length;
}
function setSearches(answer) { searches = answer.searches; drawRecent(); }
function setFilter(text) { filter = text; drawRecent(); }

// The field gives up the focus as well, so the next tap on it opens the panel again.
function closeRecent() { searchBox.blur(); setFilter(null); }

function startSearch() { searchBox.focus(); searchBox.select(); }

searchBox.addEventListener("focus", () => { setFilter(""); api("searches").then(setSearches, () => {}); });
searchBox.addEventListener("input", () => setFilter(searchBox.value.trim().toLowerCase()));
veil.addEventListener("click", closeRecent);
nav.querySelector("[data-nav=search]").addEventListener("click", startSearch);
recentBox.addEventListener("mousedown", (e) => e.preventDefault());  // the field keeps the focus
recentBox.addEventListener("click", (e) => {
  const { q } = e.target.closest(".x")?.dataset || {};
  if (q) api("searches?q=" + encodeURIComponent(q), { method: "DELETE" }).then(setSearches, fail);
});
document.getElementById("search").addEventListener("submit", (e) => {
  e.preventDefault();
  const words = searchBox.value.trim(), vid = videoIn(words);
  if (words) go(vid ? "#/watch/" + vid : "#/search?q=" + encodeURIComponent(words));
});

// ---------- the video page ----------
const DOWNLOAD = { queued: "Queued", running: "Downloading…", done: "On Plex", failed: "Try again" };
const tileHtml = (name, words, attrs = "") => `<button class="tile" data-do="${name}" ${attrs}>${icon(name)}<span>${words}</span></button>`;
const rowHtml = (name, words, attrs = "") => `<button class="row" data-do="${name}" ${attrs}>${icon(name)}<span class="grow">${words}</span></button>`;
const pressed = (on) => `aria-pressed="${on}"`;

async function watchPage(page) {
  const [vid] = page.args;
  if (!vid) return missingPage(page);
  const { video: v, more, related, download } = await api("video/" + encodeURIComponent(vid));
  if (page !== shown) return;
  const title = calm(v.title), onYouTube = `href="https://www.youtube.com/watch?v=${esc(vid)}" target="_blank" rel="noopener"`;
  const part = (css) => page.root.querySelector(css);
  let stopped = v.place;  // the place line says where M was, it does not count along
  let before = null;      // the state a mark by hand replaced. As long as it is set nothing is reported
  entitle(page, title);
  page.videos = [v, ...more, ...related];
  page.root.innerHTML = `<div class="watch">
    <div class="player"></div>
    <h1>${esc(title)}</h1>
    <div class="meta">${facts(channelHtml(v), ago(v.published), v.duration && mins(v.duration))}</div>
    <div class="place"></div>
    <div class="tiles"></div>
    <p class="meta note-line" role="status"></p>
    <div class="rows" id="more" hidden></div>
    <details id="about"><summary>Description</summary><div class="text"><p class="meta">Loading…</p></div></details>
    <div id="next"></div></div>`;

  page.draw = () => {
    const job = jobs.get(vid), wished = wishes.has(vid), length = lengthOf(v);
    if (!v.place) stopped = 0;
    part(".place").hidden = !stopped;
    fill(part(".place"), stopped ? `<span>${length ? mins(length - stopped) + " left, you" : "You"} stopped at ${clock(stopped)}</span>
      <button class="link" data-do="restart">Start over</button>` : "");
    fill(part(".tiles"), tileHtml("later", v.later ? "Saved" : "Watch later", pressed(v.later))
      + tileHtml("watched", v.watched ? "Watched" : "Mark watched", pressed(v.watched))
      + (download.enabled ? tileHtml("download", DOWNLOAD[job.status] || "Download",
        job.status === "done" ? 'aria-disabled="true" ' + pressed(true) : isBusy(job) ? 'aria-disabled="true"' : "") : "")
      + tileHtml("more", "More", `aria-expanded="${!part("#more").hidden}" aria-controls="more"`));
    fill(part(".note-line"), [job.status === "failed" && esc(job.error),
      job.ahead && `${many(job.ahead, "other download")} ${job.ahead > 1 ? "go" : "goes"} first.`,
      wished && "Saves to this device when it is ready."].filter(Boolean).join(" "));
    fill(part("#more"), (download.enabled ? rowHtml("device", "Save to device", pressed(wished)) : "")
      + rowHtml("like", v.liked ? "Liked" : "Like", pressed(v.liked))
      + rowHtml("hide", v.hidden ? "Put back on Home" : "Remove from Home", pressed(v.hidden))
      + `<a class="row" ${onYouTube}>${icon("open")}<span class="grow">Open on YouTube</span></a>`);
    fill(part("#next"), shelfHtml("More from " + v.channel, more, "more", "#/subs/" + v.channel_id) + shelfHtml("More in For you", related, "related"));
  };

  // What stands in the place of the player: the dimmed picture, a few words and two ways on.
  const message = (words, main, quiet, attrs = "") => {
    part(".player").innerHTML = `<div class="message" ${attrs}><img alt="" src="${picture(vid)}"><h2>${words}</h2>${main}${quiet}</div>`;
  };
  const player = playback(part(".player"), v, {
    report: (progress, duration) => { if (!before) setState(vid, { progress, duration }).catch(() => {}); },
    ended: () => message("Finished", page.list
      ? `<button class="btn main" data-do="back">${icon("back")}<span>Back to ${esc(page.list)}</span></button>`
      : `<a class="btn main" href="#/">${icon("home")}<span>Go to Home</span></a>`,
      '<button class="btn quiet" data-do="again">Watch again</button>'),
    refused: (code) => message(code === 100 ? "This video is gone from YouTube" : "YouTube does not play this video here",
      `<a class="btn main" ${onYouTube}>${icon("open")}<span>Open on YouTube</span></a>`,
      '<button class="btn quiet" data-do="retry">Try again</button>', 'role="alert"'),
  });
  page.leave = player.leave;
  page.keys = player.keys;

  const toggle = (flag) => setState(vid, { [flag]: !v[flag] }).catch(fail);
  const actions = {
    later: () => toggle("later"),
    like: () => toggle("liked"),
    hide: () => toggle("hidden"),
    // Taking a mark back brings back the place and Watch later as they were.
    watched: async () => {
      const replaced = before, { place, later } = before || v;
      before = v.watched ? null : { place: v.place, later: v.later };
      try {
        await setState(vid, v.watched ? { watched: false, progress: place, later } : { watched: true });
        stopped = v.place;
        page.draw();
      } catch (err) { before = replaced; fail(err); }
    },
    download: () => askDownload(vid),
    device: () => {
      if (jobs.get(vid).status === "done") return saveFile(vid);
      if (wishes.delete(vid)) return page.draw();
      wishes.set(vid, title);
      askDownload(vid);
    },
    more: () => { part("#more").hidden = !part("#more").hidden; page.draw(); },
    restart: () => { stopped = 0; page.draw(); player.jump(0); },
    chapter: ({ at }) => { player.jump(Number(at)); scrollTo(0, 0); },
    back: () => history.go(-page.steps),
    again: () => { before = null; player.load(0); },
    retry: () => player.load(v.place),
  };
  page.root.addEventListener("click", (e) => {
    if (e.detail) e.target.closest("a, button, summary")?.blur();  // a mouse press, or Space would press it again
    const button = e.target.closest("[data-do]:not([aria-disabled])");
    if (!button) return;
    actions[button.dataset.do](button.dataset);
    // "Start over" and "Watch again" go with their press. From here Tab leads to the video page, Space to the player.
    if (!e.detail) catchFocus(view);
  });

  setJob(vid, download);
  player.load(v.place);
  describe(part("#about"), vid);
}

// The uploader's description, and the chapters in it.
async function describe(about, vid) {
  const box = about.querySelector(".text");
  try {
    const { text, upload_date, views } = await api("description/" + encodeURIComponent(vid));
    const date = uploadDate(upload_date), marks = chapters(text);
    const line = facts(date && "Uploaded " + date, views !== null && many(views, "view"), !text.trim() && "No description.");
    box.innerHTML = `<p class="meta">${line}</p><div>${linkify(text)}</div>`;
    if (!marks.length) return;
    const rows = marks.map(({ at, name }) => `<button class="row" data-do="chapter" data-at="${at}">
      <span class="time">${clock(at)}</span><span class="grow">${esc(name)}</span></button>`).join("");
    about.insertAdjacentHTML("beforebegin", `<details><summary>Chapters (${marks.length})</summary><div class="rows">${rows}</div></details>`);
  } catch (err) {
    box.innerHTML = `<p class="meta">${esc(err.message)}</p>`;
  }
}

// ---------- the player ----------
let playerScript = null;

// YouTube's player script. When it could not be loaded, the next video asks for it again.
function loadPlayerScript() {
  playerScript ??= new Promise((done) => {
    window.onYouTubeIframeAPIReady = done;
    const tag = document.createElement("script");
    tag.src = "https://www.youtube.com/iframe_api";
    tag.addEventListener("error", () => { playerScript = null; });
    document.head.append(tag);
  });
  return playerScript;
}

// Plays the video in the box, and tells how far it is, when it has ended and when YouTube refuses it.
function playback(box, v, { report, ended, refused }) {
  let player = null;  // YouTube's
  let ticker = null;  // runs from play to pause, also while the video buffers
  let begun = false;  // M started it in this frame. Before that, phones ignore a play that does not come from the frame
  const ready = () => player?.seekTo;  // its methods come with the first answer of the frame

  const tell = () => {
    const at = player.getCurrentTime(), total = player.getDuration(), vid = videoIn(player.getVideoUrl());
    if (total && at >= 5 && (!vid || vid === v.vid)) report(at, total);  // M can open another video inside the frame
  };
  const playing = () => { begun = true; ticker ??= setInterval(tell, 15000); };
  const rest = () => { clearInterval(ticker); ticker = null; };
  const stop = () => {
    rest();
    try { player?.destroy(); } catch { /* frame already gone */ }
    player = null;
    begun = false;
  };

  async function load(start) {
    stop();
    // The plain youtube.com embed, not youtube-nocookie: it can use the browser's YouTube sign-in,
    // which YouTube asks for when it takes the network for a bot.
    const src = "https://www.youtube.com/embed/" + encodeURIComponent(v.vid) + "?" + new URLSearchParams({
      enablejsapi: 1, rel: 0, playsinline: 1, origin: location.origin, ...(start && { start: Math.floor(start) }) });
    box.innerHTML = `<iframe id="frame" src="${esc(src)}" title="${esc(v.title)}" allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
      allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>`;
    const frame = box.firstChild;
    await loadPlayerScript();
    if (!frame.isConnected) return;  // M has left, or a newer frame is there
    let captionsSet = false;
    // No embed parameter turns captions off. Only once per video, so the CC button still works.
    const captionsOff = () => {
      if (captionsSet || !player.getOptions().includes("captions")) return;
      captionsSet = true;
      player.setOption("captions", "track", {});
    };
    player = new YT.Player("frame", { events: {
      // M can press play before the script is there, and YouTube tells only changes.
      onReady: ({ target }) => { if (target.getPlayerState() === YT.PlayerState.PLAYING) playing(); },
      onApiChange: captionsOff,
      onError: (e) => { stop(); refused(e.data); },
      onStateChange: ({ data }) => {
        if (data === YT.PlayerState.PLAYING) playing();
        if (data === YT.PlayerState.PAUSED) { rest(); tell(); }
        if (data === YT.PlayerState.ENDED) { tell(); stop(); ended(); }
      },
    } });
  }

  function jump(at) {
    if (!ready()) load(at);
    else if (begun) { player.seekTo(at, true); player.playVideo(); }
    else player.cueVideoById({ videoId: v.vid, startSeconds: at });
  }

  function keys(e) {
    const seek = (seconds) => player.seekTo(Math.max(0, player.getCurrentTime() + seconds), true);
    const play = () => ticker ? player.pauseVideo() : player.playVideo();
    const act = {
      " ": play, k: play, arrowleft: () => seek(-5), arrowright: () => seek(5),
      f: () => document.fullscreenElement ? document.exitFullscreen() : box.firstChild.requestFullscreen(),
    }[e.key.toLowerCase()];
    if (!act || !ready() || e.shiftKey || (e.key === " " && e.target.closest("a, button, summary"))) return;
    e.preventDefault();
    act();
  }

  return { load, jump, keys, leave() { if (ticker) tell(); stop(); } };
}

// ---------- downloads ----------
// One push sends the video to the homelab's Plex folder. "Save to device" hands that same file to this phone or laptop:
// if it is not there yet, that is a wish, kept until the file lands, on whatever page M is then.
const jobs = new Map();    // by video: the last known state of its download
const wishes = new Map();  // by video: its title
const isBusy = (job) => job.status === "queued" || job.status === "running";
const isOpen = (vid) => shown.args[0] === vid;

function setJob(vid, job) {
  const title = wishes.get(vid);
  jobs.set(vid, job);
  const landed = !isBusy(job) && wishes.delete(vid), done = job.status === "done";
  if (isOpen(vid)) {
    if (landed && done) saveFile(vid);
    shown.draw?.();
  } else if (landed) {
    if (done) note(title + " is ready", "Save", () => saveFile(vid));
    else note(title + " could not be downloaded");
  }
}

function askDownload(vid) {
  api("download", { method: "POST", body: { vid } }).then((job) => setJob(vid, job), (err) => {
    setJob(vid, jobs.get(vid));
    fail(err);
  });
}

function saveFile(vid) { location.assign(`/file/${encodeURIComponent(vid)}?token=${encodeURIComponent(token())}`); }

setInterval(() => {
  for (const [vid, job] of jobs) {
    if (isBusy(job) && (isOpen(vid) || wishes.has(vid))) api("download/" + encodeURIComponent(vid)).then((now) => setJob(vid, now), () => {});
  }
}, 5000);

// ---------- start ----------
document.addEventListener("click", (e) => {
  const link = e.target.closest('a[href^="#/"]');
  if (!link || e.metaKey || e.ctrlKey || e.shiftKey) return;
  e.preventDefault();
  go(link.getAttribute("href"));
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && filter !== null) { e.preventDefault(); closeRecent(); }
  if (e.metaKey || e.ctrlKey || e.altKey || e.target.closest("input")) return;
  if (e.key === "/") { e.preventDefault(); startSearch(); }
  else shown.keys?.(e);
});

let hiddenAt = Date.now();
document.addEventListener("visibilitychange", () => {
  if (document.hidden) { hiddenAt = Date.now(); return; }
  // Search results stay: they would cost another search on YouTube.
  const list = shown.route.kept && shown.route !== ROUTES.search;
  if (list && scrollY < 200 && Date.now() - hiddenAt > 600_000) refresh(shown);
});

history.scrollRestoration = "manual";
window.addEventListener("hashchange", visit);
visit();
// Installed-app support. Service workers need HTTPS (or localhost); on plain HTTP this is skipped.
if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("sw.js").catch(() => {});
