// Words and numbers for the page. No page and no network in here, so `node --test tests/test_text.mjs` proves it.
const DAY = 86400;
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const seconds = () => Date.now() / 1000;
const two = (n) => String(n).padStart(2, "0");

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ---------- numbers ----------
// "1 video", "1,204 videos". Also takes what count() returns.
export const many = (n, word) => n.toLocaleString("en") + " " + word + (String(n) === "1" ? "" : "s");

export const count = (n) => n >= 999500 ? (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M" : n >= 1e3 ? Math.round(n / 1e3) + "K" : String(n);

// ---------- lengths ----------
// A place in a video: "10:12" or "1:02:03".
export function clock(sec) {
  const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60;
  return (h ? h + ":" + two(m) : m) + ":" + two(Math.floor(sec) % 60);
}

// How long something takes: "20 min" or "4 h 1 min".
export function mins(sec) {
  const all = Math.max(1, Math.round(sec / 60)), h = Math.floor(all / 60), m = all % 60;
  return [h && h + " h", m && m + " min"].filter(Boolean).join(" ");
}

// ---------- dates ----------
// YouTube's rounded ages ("2 months ago") arrive as times that are up to half a day off, so days are rounded.
export function ago(ts, now = seconds()) {
  if (!ts) return "";
  const age = now - ts, minutes = Math.round(age / 60), hours = Math.round(age / 3600), days = Math.round(age / DAY);
  if (minutes < 1) return "just now";
  const [n, unit] = minutes < 60 ? [minutes, "minute"]
    : hours < 24 ? [hours, "hour"]
    : days < 7 ? [days, "day"]
    : days < 30 ? [Math.floor(days / 7), "week"]
    // n calendar months are never shorter than 30.6 n - 3 days.
    : days < 365 ? [Math.floor(days / 30.6 + 0.1), "month"]
    : [Math.floor(days / 365), "year"];
  return many(n, unit) + " ago";
}

// Local calendar days between two times. Rounded, because the day the clocks change has 23 or 25 hours.
const daysBack = (ts, now) => Math.round((new Date(now * 1000).setHours(0, 0, 0, 0) - new Date(ts * 1000).setHours(0, 0, 0, 0)) / 1000 / DAY);
const otherYear = (date, now) => date.getFullYear() === new Date(now * 1000).getFullYear() ? "" : " " + date.getFullYear();
const short = (month) => MONTHS[month].slice(0, 3);

// The heading a video stands under in History.
export function dayGroup(ts, now = seconds()) {
  const back = daysBack(ts, now), sinceMonday = (new Date(now * 1000).getDay() + 6) % 7, date = new Date(ts * 1000);
  if (back < 1) return "Today";
  if (back < 2) return "Yesterday";
  if (back <= sinceMonday) return "This week";
  if (back <= sinceMonday + 7) return "Last week";
  return MONTHS[date.getMonth()] + otherYear(date, now);
}

// When M last watched a video: the time for today and yesterday, else the day.
export function seenOn(ts, now = seconds()) {
  const date = new Date(ts * 1000);
  if (daysBack(ts, now) < 2) return two(date.getHours()) + ":" + two(date.getMinutes());
  return `${WEEKDAYS[date.getDay()]} ${date.getDate()} ${short(date.getMonth())}${otherYear(date, now)}`;
}

// YouTube writes an upload date as "20261226". Empty when it gave none.
export function uploadDate(digits) {
  const [, year, month, day] = /^(\d{4})(0[1-9]|1[0-2])(\d\d)$/.exec(digits) || [];
  return year ? `${Number(day)} ${short(month - 1)} ${year}` : "";
}

// ---------- titles and descriptions ----------
// Capitals are the hardest form to read. In a title that is mostly capitals, "WORD" becomes "Word".
export function calm(title) {
  const letters = title.match(/\p{L}/gu) || [], capitals = title.match(/\p{Lu}/gu) || [];
  if (capitals.length <= letters.length * 0.6) return title;
  // A word with a small letter or a digit in it ("iPhone", "PS5", "1ST") stays.
  return title.replace(/[\p{L}\p{M}\p{N}'’]+/gu, (word) => /[\p{Ll}\p{N}]/u.test(word) ? word
    : word.replace(/\p{L}.*/u, (w) => w[0] + w.slice(1).toLowerCase()));
}

const VIDEO = /(?:^|\s)(?:https?:\/\/)?(?:(?:www\.|m\.|music\.)?youtube(?:-nocookie)?\.com\/(?:watch\?(?:[^\s#]*&)?v=|live\/|embed\/)|youtu\.be\/)([\w-]{11})(?![\w-])/i;
// The id in the address of a YouTube video, "" when there is none. Shorts and channels are none.
export const videoIn = (text) => VIDEO.exec(text)?.[1] || "";

// The uploader's text is not to be trusted: every piece is escaped, and only http(s) addresses become links.
export function linkify(text) {
  return text.split(/(https?:\/\/[^\s<>"]+[^\s<>".,;:!?)\]])/).map((piece, i) => {
    if (i % 2 === 0) return esc(piece);
    const vid = videoIn(piece);
    return vid ? `<a class="link" href="#/watch/${vid}">${esc(piece)}</a>`
      : `<a class="link" href="${esc(piece)}" target="_blank" rel="noopener noreferrer">${esc(piece)}</a>`;
  }).join("");
}

// The chapters in a description: 3 or more lines that begin with a time, in rising order.
export function chapters(text) {
  const found = [];
  for (const line of text.split(/\r?\n/)) {
    const [, h = 0, m, s, name] = /^[^\p{L}\p{N}]*(?:(\d{1,2}):)?(\d{1,3}):(\d\d)(?!\d)[\s\-–—:|)\]]*(.*)$/u.exec(line) || [];
    if (m) found.push({ at: h * 3600 + m * 60 + Number(s), name: name.trim() });
  }
  return found.length > 2 && found.every((c, i) => !i || c.at > found[i - 1].at) ? found : [];
}
