// The words and numbers of the page. Run: node --test tests/test_text.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { ago, calm, chapters, clock, count, dayGroup, esc, linkify, many, mins, seenOn, uploadDate, videoIn } from "../server/web/text.js";

process.env.TZ = "Europe/Bucharest";  // day groups follow the clock of the device
const at = (text) => new Date(text).getTime() / 1000;
const NOW = at("2026-12-24T21:30:00");  // a Thursday
const DAY = 86400;
const daysAgo = (days, now = NOW) => ago(now - days * DAY, now);

test("esc leaves no character that could open a tag or leave an attribute", () => {
  assert.equal(esc(`<img src=x onerror="a('b')"> & co`), "&lt;img src=x onerror=&quot;a(&#39;b&#39;)&quot;&gt; &amp; co");
  assert.equal(esc(null), "");
  assert.equal(esc(0), "0");
});

test("many uses the singular for one only, and separates thousands", () => {
  assert.equal(many(0, "video"), "0 videos");
  assert.equal(many(1, "video"), "1 video");
  assert.equal(many(2, "video"), "2 videos");
  assert.equal(many(1204, "video"), "1,204 videos");
  assert.equal(many(count(1), "view"), "1 view");
  assert.equal(many(count(462310), "view"), "462K views");
});

test("count shortens thousands and millions", () => {
  assert.equal(count(999), "999");
  assert.equal(count(1000), "1K");
  assert.equal(count(20862), "21K");
  assert.equal(count(1249999), "1.2M");
  assert.equal(count(3000000), "3M");
});

test("count never says 1000K", () => {
  assert.equal(count(999499), "999K");
  assert.equal(count(999500), "1M");
  assert.equal(count(999600), "1M");
});

test("clock shows a place like the player does", () => {
  assert.equal(clock(0), "0:00");
  assert.equal(clock(59.9), "0:59");
  assert.equal(clock(612.7), "10:12");
  assert.equal(clock(3599), "59:59");
  assert.equal(clock(3600), "1:00:00");
  assert.equal(clock(3723), "1:02:03");
});

test("mins rounds to whole minutes and says one at least", () => {
  assert.equal(mins(0), "1 min");
  assert.equal(mins(89), "1 min");
  assert.equal(mins(91), "2 min");
  assert.equal(mins(1210), "20 min");
});

test("mins changes to hours at the full hour", () => {
  assert.equal(mins(59.4 * 60), "59 min");
  assert.equal(mins(59.6 * 60), "1 h");
  assert.equal(mins(61 * 60), "1 h 1 min");
  assert.equal(mins(2 * 3600), "2 h");
  assert.equal(mins(4 * 3600 + 58), "4 h 1 min");
});

test("ago counts minutes and hours for the first day", () => {
  assert.equal(ago(NOW - 29, NOW), "just now");
  assert.equal(ago(NOW - 31, NOW), "1 minute ago");
  assert.equal(ago(NOW - 5 * 60, NOW), "5 minutes ago");
  assert.equal(ago(NOW - 59.4 * 60, NOW), "59 minutes ago");
  assert.equal(ago(NOW - 59.6 * 60, NOW), "1 hour ago");
  assert.equal(ago(NOW - 23.4 * 3600, NOW), "23 hours ago");
  assert.equal(ago(NOW - 23.6 * 3600, NOW), "1 day ago");
});

test("ago gives YouTube's rounded ages back, although they are up to half a day off", () => {
  assert.equal(daysAgo(2.4), "2 days ago");
  assert.equal(daysAgo(2.7), "3 days ago");
  assert.equal(daysAgo(6.4), "6 days ago");
  assert.equal(daysAgo(6.7), "1 week ago");
  assert.equal(daysAgo(13.4), "1 week ago");
  assert.equal(daysAgo(13.7), "2 weeks ago");
  assert.equal(daysAgo(20.7), "3 weeks ago");
  assert.equal(daysAgo(29.4), "4 weeks ago");
  assert.equal(daysAgo(29.7), "1 month ago");
  assert.equal(daysAgo(60.7), "2 months ago");
  assert.equal(daysAgo(302.7), "10 months ago");
  assert.equal(daysAgo(364.4), "11 months ago");
  assert.equal(daysAgo(364.7), "1 year ago");
  assert.equal(daysAgo(729.4), "1 year ago");
  assert.equal(daysAgo(729.7), "2 years ago");
});

test("ago agrees with the calendar for every number of months, from any day", () => {
  for (let day = 0; day < 365; day += 1) {
    const now = NOW + day * DAY;
    for (let months = 2; months < 12; months += 1) {
      const then = new Date(now * 1000);
      if (then.getDate() > 28) continue;  // there is no 30 February to come from
      then.setMonth(then.getMonth() - months);
      assert.equal(ago(then / 1000 + DAY / 2 - 3700, now), months + " months ago", then + " from day " + day);
    }
  }
});

test("ago takes a time in the future as now, and says nothing without a time", () => {
  assert.equal(ago(NOW + 7200, NOW), "just now");
  assert.equal(ago(null, NOW), "");
});

test("dayGroup goes by the calendar, not by 24 hours", () => {
  assert.equal(dayGroup(at("2026-12-24T00:01:00"), NOW), "Today");
  assert.equal(dayGroup(at("2026-12-23T23:59:00"), NOW), "Yesterday");
  assert.equal(dayGroup(at("2026-12-23T00:01:00"), NOW), "Yesterday");
  assert.equal(dayGroup(at("2026-12-22T23:59:00"), NOW), "This week");
});

test("dayGroup begins the week on Monday", () => {
  assert.equal(dayGroup(at("2026-12-21T00:01:00"), NOW), "This week");
  assert.equal(dayGroup(at("2026-12-20T23:59:00"), NOW), "Last week");
  assert.equal(dayGroup(at("2026-12-14T00:01:00"), NOW), "Last week");
  assert.equal(dayGroup(at("2026-12-13T23:59:00"), NOW), "December");
  const sunday = at("2026-12-20T22:00:00"), monday = at("2026-12-21T09:00:00");
  assert.equal(dayGroup(at("2026-12-14T12:00:00"), sunday), "This week");
  assert.equal(dayGroup(at("2026-12-20T12:00:00"), monday), "Yesterday");
  assert.equal(dayGroup(at("2026-12-19T12:00:00"), monday), "Last week");
});

test("dayGroup names the year only when it is another one", () => {
  assert.equal(dayGroup(at("2026-01-01T00:01:00"), NOW), "January");
  assert.equal(dayGroup(at("2025-12-31T23:59:00"), NOW), "December 2025");
});

test("dayGroup is right on the days the clocks change", () => {
  assert.equal(dayGroup(at("2026-03-28T23:50:00"), at("2026-03-30T00:10:00")), "Last week");  // a Sunday of 23 hours between
  assert.equal(dayGroup(at("2026-10-25T00:15:00"), at("2026-10-26T00:30:00")), "Yesterday");  // a Sunday of 25 hours
});

test("seenOn gives the time for today and yesterday, else the day", () => {
  assert.equal(seenOn(at("2026-12-24T09:05:00"), NOW), "09:05");
  assert.equal(seenOn(at("2026-12-23T00:48:00"), NOW), "00:48");
  assert.equal(seenOn(at("2026-12-22T23:59:00"), NOW), "Tue 22 Dec");
  assert.equal(seenOn(at("2025-12-31T23:59:00"), NOW), "Wed 31 Dec 2025");
});

test("ago, dayGroup and seenOn count from this moment when no other is given", () => {
  const justNow = Date.now() / 1000;
  assert.equal(ago(justNow - 2 * 3600), "2 hours ago");
  assert.equal(dayGroup(justNow), "Today");
  assert.match(seenOn(justNow), /^\d\d:\d\d$/);
});

test("uploadDate reads YouTube's digits, and nothing else", () => {
  assert.equal(uploadDate("20261205"), "5 Dec 2026");
  assert.equal(uploadDate("20260131"), "31 Jan 2026");
  assert.equal(uploadDate("20261010"), "10 Oct 2026");
  assert.equal(uploadDate("20261305"), "");
  assert.equal(uploadDate(null), "");
});

test("calm quietens a title that is mostly capitals", () => {
  assert.equal(calm("I SLEPT IN A LIGHTHOUSE, DON'T TRY IT"), "I Slept In A Lighthouse, Don't Try It");
  assert.equal(calm("ȘAPTE ZILE ÎN DELTĂ"), "Șapte Zile În Deltă");
});

test("calm begins above 60 percent of capitals", () => {
  assert.equal(calm("SAWS at"), "Saws at");    // 4 of 6 letters
  assert.equal(calm("SAW at"), "SAW at");      // 3 of 5: exactly 60 percent
  assert.equal(calm("How NASA Finds Water"), "How NASA Finds Water");
});

test("calm leaves names with small letters or digits", () => {
  assert.equal(calm("THE 1ST iPHONE VS PS5 AND 4K TV"), "The 1ST iPHONE Vs PS5 And 4K Tv");
});

test("videoIn finds the id in every address of a video", () => {
  for (const address of ["https://www.youtube.com/watch?v=lamp-Post_1", "https://m.youtube.com/watch?app=desktop&v=lamp-Post_1&t=30s",
    "https://youtu.be/lamp-Post_1?si=x1", "youtube.com/live/lamp-Post_1?feature=share", "https://www.youtube.com/embed/lamp-Post_1",
    "Lighthouses https://youtu.be/lamp-Post_1"]) assert.equal(videoIn(address), "lamp-Post_1", address);
});

test("videoIn takes nothing else for a video", () => {
  for (const text of ["lighthouse", "https://www.youtube.com/shorts/lamp-Post_1", "https://www.youtube.com/@northtrails",
    "https://youtu.be/lamp-Post_", "https://youtu.be/lamp-Post_12", "https://notyoutube.com/watch?v=lamp-Post_1",
    "https://share.example/?u=https://youtu.be/lamp-Post_1", ""]) assert.equal(videoIn(text), "", text);
});

test("linkify opens a YouTube video in Tube", () => {
  assert.equal(linkify("Part two: https://www.youtube.com/watch?list=PL7&v=lamp-Post_1."),
    'Part two: <a class="link" href="#/watch/lamp-Post_1">https://www.youtube.com/watch?list=PL7&amp;v=lamp-Post_1</a>.');
});

test("linkify opens any other address in a new tab", () => {
  assert.equal(linkify("Route (https://example.com/route?a=1&b=2)"),
    'Route (<a class="link" href="https://example.com/route?a=1&amp;b=2" target="_blank" rel="noopener noreferrer">https://example.com/route?a=1&amp;b=2</a>)');
});

test("linkify lets nothing in the text become markup", () => {
  assert.equal(linkify(`<b onclick="x()">https://a.example/"onclick="x() javascript:x()`),
    `&lt;b onclick=&quot;x()&quot;&gt;<a class="link" href="https://a.example/" target="_blank" rel="noopener noreferrer">https://a.example/</a>&quot;onclick=&quot;x() javascript:x()`);
});

test("chapters reads the three ways uploaders write them", () => {
  assert.deepEqual(chapters("We walked 212 km.\n\n0:00 Leaving the coast\r\n• 12:30 - The first storm\n(1:02:03) Home\nThanks!"),
    [{ at: 0, name: "Leaving the coast" }, { at: 750, name: "The first storm" }, { at: 3723, name: "Home" }]);
});

test("chapters needs three times in rising order at the start of their lines", () => {
  assert.deepEqual(chapters("0:00 Coast\n12:30 Storm"), []);
  assert.deepEqual(chapters("0:00 Coast\n12:30 Storm\n12:30 Hut"), []);
  assert.deepEqual(chapters("Coast 0:00\nStorm 12:30\nHome 1:02:03"), []);
  assert.deepEqual(chapters(""), []);
});
