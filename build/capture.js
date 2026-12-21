// PWHL replay clock capture. Run once in the YouTube watch tab (Claude in Chrome javascript_tool),
// after the video has loaded. It plays the replay fast, crops the scoreboard clock from each shown
// frame, keeps one 1-bit picture per change, and hands the result out in text chunks.
//
//   CAP.setCrop(x0, y0, w, h)  crop box in 1280x720 video coordinates (default 555,74,182,17:
//                              period label + clock on the 2026-27 PWHL scorebug. The power-play
//                              layout moves the clock right, so the box is wider than the old
//                              535,74,165,17, which cut the seconds off during power plays)
//   await CAP.fps(2500)        frames per second being delivered (needs ~20+ at 1x: Chrome must be
//                              in front and uncovered, otherwise frames are throttled)
//   await CAP.go(0)            start capturing from t=0 at CAP.rate (8x)
//   CAP.st()                   status line: done, last t, frames, records, gated, ad frames,
//                              gap count, gap seconds, rate, ad showing, paused, hold, re-registers, error
//   CAP.runGaps()              re-read every stretch the main pass skipped (>3 s), at 3x; poll GJ
//   await CAP.pack()           gzip+base64 everything into window.B64; returns [records, chunks]
//   CAP.chunk(i)               put chunk i on the page for get_page_text (markers <<Cr_i>> ... <<Er_i>>)
(() => {
  if (window.CAP) { window.CAP.stop = true; clearInterval(window.CAP.wd); }
  const vid = () => document.querySelector('video');
  const mpl = () => document.getElementById('movie_player');
  const C = window.CAP = {
    recs: [], gaps: [], nF: 0, nAd: 0, nGate: 0, lastT: null, cur: null, done: false, stop: false,
    hold: true, rate: 8, cbs: 0, lastCb: 0, err: null, gen: 0, reg: 0, stopAt: null,
    vid: mpl().getVideoData().video_id, X0: 555, Y0: 74, CW: 182, CH: 17,
  };
  let cv, ctx, N, NB;
  C.setCrop = (x0, y0, w, h) => {
    C.X0 = x0; C.Y0 = y0; C.CW = w; C.CH = h; N = w * h; NB = Math.ceil(N / 8);
    cv = document.createElement('canvas'); cv.width = w; cv.height = h;
    ctx = cv.getContext('2d', { willReadFrequently: true });
  };
  C.setCrop(C.X0, C.Y0, C.CW, C.CH);
  const PC = new Uint8Array(256);
  for (let i = 0; i < 256; i++) { let c = 0, x = i; while (x) { c += x & 1; x >>= 1; } PC[i] = c; }
  // Text is whichever low-saturation class is the minority: dark text on a light panel, or light
  // text on a dark panel. Coloured team panels and the purple penalty box drop out.
  function grab(v) {
    const sx = v.videoWidth / 1280, sy = v.videoHeight / 720;
    ctx.drawImage(v, C.X0 * sx, C.Y0 * sy, C.CW * sx, C.CH * sy, 0, 0, C.CW, C.CH);
    const d = ctx.getImageData(0, 0, C.CW, C.CH).data;
    const dark = new Uint8Array(NB), light = new Uint8Array(NB);
    let nD = 0, nL = 0;
    for (let i = 0, p = 0; i < N; i++, p += 4) {
      const r = d[p], g = d[p + 1], b = d[p + 2];
      const mx = Math.max(r, g, b), mn = Math.min(r, g, b), L = (r * 299 + g * 587 + b * 114) / 1000;
      if (mx - mn < 55 && L < 140) { dark[i >> 3] |= 1 << (i & 7); nD++; }
      else if (mx - mn < 45 && L > 165) { light[i >> 3] |= 1 << (i & 7); nL++; }
    }
    return nL >= nD ? { bits: dark, nT: nD, nB: nL } : { bits: light, nT: nL, nB: nD };
  }
  function ham(a, b) { let s = 0; for (let i = 0; i < NB; i++) s += PC[a[i] ^ b[i]]; return s; }
  function cb(now, meta, g) {
    if (g !== C.gen || C.stop) return;
    C.cbs++; C.lastCb = performance.now();
    const v = vid();
    try {
      const m = mpl();
      if (m.getVideoData().video_id !== C.vid) { C.stop = true; v.pause(); return; }
      if (m.classList.contains('ad-showing')) C.nAd++;
      else if (!C.hold) {
        const t = meta.mediaTime; C.nF++;
        if (C.lastT !== null && t - C.lastT > 2.0) C.gaps.push([+C.lastT.toFixed(2), +t.toFixed(2)]);
        C.lastT = t;
        const q = grab(v);
        if (q.nB > 0.25 * N && q.nT > 0.03 * N && q.nT < 0.45 * N) {
          C.nGate++;
          if (C.cur && C.cur.bits.length === NB && ham(q.bits, C.cur.bits) <= 32) { C.cur.t1 = t; C.cur.n++; }
          else { C.cur = { bits: q.bits, t0: t, t1: t, n: 1 }; C.recs.push(C.cur); }
        } else C.cur = null;
        if (v.playbackRate !== C.rate) v.playbackRate = C.rate;
        if ((C.stopAt && t >= C.stopAt) || t > v.duration - 1.5) { v.pause(); C.done = true; C.hold = true; }
      }
    } catch (e) { C.err = String((e && e.stack) || e).slice(0, 300); }
    vid().requestVideoFrameCallback((n, mm) => cb(n, mm, g));
  }
  C.reg1 = () => { const g = ++C.gen; C.reg++; C.lastCb = performance.now(); vid().requestVideoFrameCallback((n, m) => cb(n, m, g)); };
  // Watchdog: keeps it playing at the set rate and restarts the frame callback chain if it stalls
  // (YouTube drops it after ads). It never touches an ad except to un-pause it.
  C.wd = setInterval(() => {
    const v = vid(), m = mpl();
    if (C.stop || C.done || C.hold) return;
    if (m.classList.contains('ad-showing')) { if (v.paused) v.play().catch(() => {}); return; }
    if (v.paused) v.play().catch(() => {});
    if (performance.now() - C.lastCb > 600) C.reg1();
  }, 200);
  C.seek = async t => {
    const v = vid(); v.pause();
    await Promise.race([
      new Promise(r => { const h = () => { v.removeEventListener('seeked', h); r(); }; v.addEventListener('seeked', h); v.currentTime = t; }),
      new Promise(r => setTimeout(r, 4000)),
    ]);
    await new Promise(r => setTimeout(r, 600));
    return v.currentTime.toFixed(1) + ' ad:' + mpl().classList.contains('ad-showing');
  };
  C.fps = async ms => {
    const v = vid(), wasHold = C.hold; C.hold = true;
    let c = 0, on = true; const f = () => { c++; if (on) v.requestVideoFrameCallback(f); };
    v.requestVideoFrameCallback(f); v.muted = true; v.playbackRate = 1; await v.play().catch(() => {});
    await new Promise(r => setTimeout(r, ms)); on = false; v.pause(); C.hold = wasHold;
    return +(c / (ms / 1000)).toFixed(1);
  };
  C.go = async from => {
    const v = vid();
    C.recs = []; C.gaps = []; C.nF = 0; C.nGate = 0; C.lastT = null; C.cur = null; C.done = false; C.stopAt = null;
    v.muted = true; try { mpl().mute(); mpl().setPlaybackQualityRange('large', 'large'); } catch (e) {}
    await C.seek(from || 0);
    C.hold = false; C.reg1(); v.playbackRate = C.rate; await v.play().catch(() => {});
    return C.st();
  };
  C.st = () => [C.done, C.lastT && C.lastT.toFixed(1), C.nF, C.recs.length, C.nGate, C.nAd, C.gaps.length,
    C.gaps.reduce((s, g) => s + g[1] - g[0], 0).toFixed(0), vid().playbackRate,
    mpl().classList.contains('ad-showing'), vid().paused, C.hold, C.reg, C.err].join(' ');
  C.gapList = () => {
    const gs = C.gaps.filter(g => g[1] - g[0] > 3).sort((a, b) => a[0] - b[0]), m = [];
    for (const g of gs) {
      if (m.length && g[0] - m[m.length - 1][1] < 12) m[m.length - 1][1] = Math.max(m[m.length - 1][1], g[1]);
      else m.push([g[0], g[1]]);
    }
    return m;
  };
  C.runGaps = () => {
    const list = C.gapList(), v = vid();
    window.GJ = { list, i: 0, running: true, newGaps: [], log: [] };
    (async () => {
      for (GJ.i = 0; GJ.i < list.length; GJ.i++) {
        if (!GJ.running) break;
        const [a, b] = list[GJ.i];
        C.hold = true; await C.seek(Math.max(0, a - 2));
        const g0 = C.gaps.length;
        C.stopAt = b + 1; C.done = false; C.lastT = null; C.cur = null; C.rate = 3; C.hold = false; C.reg1();
        v.playbackRate = 3; v.play().catch(() => {});
        const w0 = performance.now();
        while (!C.done && performance.now() - w0 < 120000) await new Promise(r => setTimeout(r, 300));
        GJ.newGaps.push(...C.gaps.slice(g0)); GJ.log.push([a, b, C.done]);
      }
      C.hold = true; C.stopAt = null; C.rate = 8; v.pause(); GJ.running = false;
    })();
    return list.length + ' stretches, ' + list.reduce((s, g) => s + g[1] - g[0], 0).toFixed(0) + ' s';
  };
  window.putX = txt => {
    while (txt.length < 49600) txt += '~'.repeat(200);
    let a = document.getElementById('xfer');
    if (!a) {
      a = document.createElement('article'); a.id = 'xfer';
      a.style.cssText = 'position:fixed;left:0;top:0;width:1px;height:1px;overflow:hidden;opacity:0.01;z-index:-1';
      document.body.appendChild(a);
    }
    a.replaceChildren(); const pre = document.createElement('pre'); pre.textContent = txt; a.appendChild(pre);
    return txt.length;
  };
  // Binary layout: "PW1" + uint16 CW + uint16 CH, then per record float32 t0, float32 t1, uint16 n, bits.
  C.pack = async () => {
    const recs = C.recs, nb = Math.ceil(C.CW * C.CH / 8), size = 7 + recs.length * (10 + nb);
    const buf = new ArrayBuffer(size), dv = new DataView(buf), u8 = new Uint8Array(buf);
    u8.set([80, 87, 49], 0); dv.setUint16(3, C.CW, true); dv.setUint16(5, C.CH, true);
    let o = 7;
    for (const r of recs) {
      dv.setFloat32(o, r.t0, true); dv.setFloat32(o + 4, r.t1, true); dv.setUint16(o + 8, Math.min(r.n, 65535), true);
      u8.set(r.bits, o + 10); o += 10 + nb;
    }
    const cs = new Blob([buf]).stream().pipeThrough(new CompressionStream('gzip'));
    const comp = new Uint8Array(await new Response(cs).arrayBuffer());
    let s = ''; for (let i = 0; i < comp.length; i += 0x8000) s += String.fromCharCode.apply(null, comp.subarray(i, i + 0x8000));
    window.B64 = btoa(s);
    return [recs.length, Math.ceil(B64.length / 48000)];
  };
  C.chunk = i => putX(`<<Cr_${i}>>` + B64.slice(i * 48000, (i + 1) * 48000) + `<<Er_${i}>>`);
  return 'CAP ready for ' + C.vid;
})();
