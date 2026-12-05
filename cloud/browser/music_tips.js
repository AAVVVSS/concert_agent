// Helpers for the music tips run in the built-in browser (browser_repl).
// Paste this whole file as one browser_repl script, then call the functions in
// later scripts. They use the browser's own Instagram login, so nothing secret
// leaves the computer. Signed media URLs are hidden by the browser tool, so the
// run reads media by looking at screenshots (igLook), not by downloading.
//
//   var tab = await igTab();                                  // an Instagram tab (prints the page once)
//   var r = await igFeed(tab, "<collection_id>", seenCodes, 40);
//   console.log(JSON.stringify(r));                          // -> save as browser_posts.json
//   await igLook(tab, "<shortcode>", post.slides);           // every slide, 4 frames per video

var IG_HEADERS_JS = `(() => {
  const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1];
  return {'X-IG-App-ID': '936619743392459', 'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest', 'X-ASBD-ID': '129477'};
})()`;

var igTab = async () => {
  const t = (await browser.tabs.list()).find(x => x.url.includes("instagram.com"));
  const tab = t ? await browser.tabs.get(t.id) : await browser.tabs.create("https://www.instagram.com/");
  if (!(await tab.page.url()).includes("instagram.com")) await tab.page.goto("https://www.instagram.com/");
  return tab;
};

// Pages through the collection (newest saved first), politely, and returns up to
// `limit` posts whose shortcode is not in `seen`, as text only. `done` is true
// when the end of the collection was reached. Call again with `startAt` = the
// returned `next` if the 45 s script limit cut it short (`cut: true`).
var igFeed = async (tab, collectionId, seen, limit = 40, startAt = null, caughtUpStops = false) => {
  const seenSet = new Set(seen || []);
  const t0 = Date.now();
  let next = startAt, posts = [], done = false, cut = false, pages = 0;
  while (posts.length < limit) {
    if (Date.now() - t0 > 30000) { cut = true; break; }
    const page = await tab.page.evaluate(async ({ id, maxId, headersJs }) => {
      const h = eval(headersJs);
      const url = `/api/v1/feed/collection/${id}/posts/` + (maxId ? `?max_id=${encodeURIComponent(maxId)}` : "");
      const r = await fetch(url, { headers: h, credentials: "include" });
      if (!r.ok) return { error: `HTTP ${r.status}` };
      let j;
      try { j = await r.json(); } catch (e) { return { error: "not JSON (logged out?)" }; }
      if (j.status !== "ok") return { error: j.message || "fail" };
      return {
        more: !!j.more_available, next: j.next_max_id || null,
        items: (j.items || []).map(it => {
          const m = it.media || it;
          const mi = (((m.clips_metadata || {}).music_info || {}).music_asset_info) || {};
          return {
            shortcode: m.code, media_type: { 1: "image", 2: "video", 8: "carousel" }[m.media_type] || "other",
            slides: (m.carousel_media || [m]).length,
            videos: (m.carousel_media || [m]).filter(c => (c.video_versions || []).length).length,
            account: (m.user || {}).username || null, taken_at: m.taken_at || null,
            caption: ((m.caption || {}).text || "").slice(0, 2000),
            music: mi.title ? `${mi.display_artist || ""} - ${mi.title}`.replace(/^ - /, "") : null,
          };
        }),
      };
    }, { id: collectionId, maxId: next, headersJs: IG_HEADERS_JS });
    if (page.error) return { error: page.error, posts, next, done, cut };
    pages++;
    const fresh = page.items.filter(p => p.shortcode && !seenSet.has(p.shortcode));
    posts.push(...fresh.slice(0, limit - posts.length));
    if (caughtUpStops && fresh.length === 0) break;
    if (!page.more || !page.next) { done = true; break; }
    next = page.next;
    await tab.page.waitForTimeout(1000);
    await tab.page.waitForTimeout(1000);
  }
  return { posts, next, done, cut, pages };
};

// Shows a post so you can read it: each slide (via ?img_index=N) and, for
// videos, `frames` evenly spaced frames. Pass the `slides` count from igFeed.
// Screenshots are scaled down to save tokens; use tab.zoom for small text. A
// slide that comes out black is a video that hadn't painted yet: call again
// with `from` set to that slide, or read the caption instead.
var igLook = async (tab, shortcode, slides = 1, frames = 4, scale = 0.55, from = 1) => {
  const pick = `(() => [...document.querySelectorAll("video")].filter(el => { const r = el.getBoundingClientRect(); return r.width > 150 && r.left >= -2 && r.right <= innerWidth + 2 && r.bottom > 0 && r.top < innerHeight; })[0] || null)()`;
  for (let s = from; s <= Math.min(slides, 20); s++) {
    await tab.page.goto(`https://www.instagram.com/p/${shortcode}/` + (slides > 1 ? `?img_index=${s}` : ""));
    await tab.page.waitForFunction((pick) => { const v = eval(pick); if (v) return v.readyState >= 2 && isFinite(v.duration);
      return [...document.querySelectorAll("img")].some(i => { const r = i.getBoundingClientRect(); return r.width > 250 && i.complete && i.naturalWidth > 250 && r.left >= -2 && r.right <= innerWidth + 2; }); }, pick, { timeout: 10000 }).catch(() => {});
    const isVideo = await tab.page.evaluate((pick) => { document.querySelectorAll("video").forEach(x => { x.muted = true; }); return !!eval(pick); }, pick);
    const nFrames = isVideo ? frames : 1;
    for (let i = 0; i < nFrames; i++) {
      if (isVideo) {
        await tab.page.evaluate(({ f, pick }) => new Promise(res => {
          const v = eval(pick);
          if (!v || !isFinite(v.duration)) return res();
          v.pause();
          v.addEventListener("seeked", () => requestAnimationFrame(() => requestAnimationFrame(() => res())), { once: true });
          v.currentTime = v.duration * f;
          setTimeout(res, 3000);
        }), { f: (i + 0.5) / frames, pick });
      }
      await tab.page.waitForTimeout(500);
      console.log(`${shortcode} slide ${s}/${slides}` + (isVideo ? ` frame ${i + 1}/${frames}` : ""));
      await tab.screenshot({ scale });
    }
  }
};

// igScan: look through a video post by seeking and copying frames onto an overlay
// canvas, then zooming on that canvas. Element screenshots of the <video> itself
// often come out black, and Instagram pauses playback when the page is hidden, so
// this never plays the video. Only frames that differ from the last one shown are
// returned. Call it again with {start: <returned time>, nav: false} to continue.
// Long talking-head videos still repeat frames: use a larger `every` there.
async function igScan(tab, code, opt = {}) {
  const {every = 3, scale = 0.15, nav = true, start = 0, budget = 38000, diff = 25, maxShots = 12} = opt;
  const t0 = Date.now();
  if (nav) await tab.page.goto(`https://www.instagram.com/p/${code}/`);
  await tab.page.waitForFunction(() => { const v = document.querySelector("video"); return v && v.readyState >= 2 && isFinite(v.duration); }, null, {timeout: 10000}).catch(() => {});
  const d = await tab.page.evaluate((diff) => {
    const v = document.querySelector("video"); if (!v) return 0; v.muted = true; v.pause();
    let c = document.getElementById("__cf");
    if (!c) { c = document.createElement("canvas"); c.id = "__cf"; c.style.cssText = "position:fixed;left:0;top:0;z-index:2147483647;background:#000"; document.body.appendChild(c); }
    const w = 360, h = Math.round(w * v.videoHeight / v.videoWidth) || 640;
    c.width = w; c.height = h; c.style.width = w + "px"; c.style.height = h + "px"; c.style.display = "none";
    window.__sig = null; window.__diff = diff; return v.duration;
  }, diff);
  if (!d) { console.log(code, "no video"); return null; }
  let t = start, shots = 0;
  for (; t < d && Date.now() - t0 < budget && shots < maxShots; t += every) {
    const r = await tab.page.evaluate((t) => new Promise(async res => {
      const v = document.querySelector("video"), c = document.getElementById("__cf"); v.pause();
      await new Promise(r => { v.addEventListener("seeked", r, {once: true}); v.currentTime = t; setTimeout(r, 3000); });
      let k = 0; while (v.readyState < 2 && k++ < 20) await new Promise(r => setTimeout(r, 150));
      await new Promise(r => setTimeout(r, 120));
      c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
      const s = document.createElement("canvas"); s.width = 12; s.height = 20; s.getContext("2d").drawImage(c, 0, 0, 12, 20);
      const p = s.getContext("2d").getImageData(0, 0, 12, 20).data, sig = [];
      for (let i = 0; i < p.length; i += 4) sig.push((p[i] + p[i + 1] + p[i + 2]) / 3);
      let dd = 999;
      if (window.__sig) { dd = 0; for (let i = 0; i < sig.length; i++) dd += Math.abs(sig[i] - window.__sig[i]); dd /= sig.length; }
      if (dd >= window.__diff) window.__sig = sig;
      res({dd, h: c.height});
    }), t);
    if (r.dd >= diff) {
      await tab.page.evaluate(() => { document.getElementById("__cf").style.display = "block"; });
      await tab.zoom([0, 0, 360, r.h], {scale});
      await tab.page.evaluate(() => { document.getElementById("__cf").style.display = "none"; });
      shots++;
    }
  }
  await tab.page.evaluate(() => document.getElementById("__cf")?.remove());
  console.log(code, "dur", Math.round(d), "next", t.toFixed(1), "shots", shots);
  return t < d ? t : null;
}
