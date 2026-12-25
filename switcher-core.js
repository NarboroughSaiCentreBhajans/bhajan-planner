/* Narborough Road Sai Centre Bhajan Planner - slide switcher shared helpers.
   Reads a weekly deck's public PowerPoint export (no sign-in needed: the weekly decks are viewable by link),
   finds the slides (Home, Gayatri Mantra, bhajans, Swami's bhajan, Aarti), and passes commands between the
   controller (switcher.html) and the projector page (screen.html). No private data is used here. */
(function (root) {
  'use strict';

  // ---------- tiny ZIP reader (deflate via the browser's DecompressionStream) ----------
  async function inflateRaw(u8) {
    var ds = new DecompressionStream('deflate-raw');
    var stream = new Blob([u8]).stream().pipeThrough(ds);
    return new Uint8Array(await new Response(stream).arrayBuffer());
  }
  async function unzip(buf) {
    var u8 = new Uint8Array(buf), dv = new DataView(buf), n = u8.length;
    var eocd = -1;
    for (var i = n - 22; i >= Math.max(0, n - 22 - 65535); i--) { if (dv.getUint32(i, true) === 0x06054b50) { eocd = i; break; } }
    if (eocd < 0) { throw new Error('Not a PowerPoint file'); }
    var count = dv.getUint16(eocd + 10, true), cd = dv.getUint32(eocd + 16, true);
    var entries = {}, p = cd, dec = new TextDecoder();
    for (var k = 0; k < count; k++) {
      if (dv.getUint32(p, true) !== 0x02014b50) { break; }
      var method = dv.getUint16(p + 10, true), csize = dv.getUint32(p + 20, true);
      var nlen = dv.getUint16(p + 28, true), xlen = dv.getUint16(p + 30, true), clen = dv.getUint16(p + 32, true);
      var lho = dv.getUint32(p + 42, true);
      var name = dec.decode(u8.subarray(p + 46, p + 46 + nlen));
      entries[name] = { method: method, csize: csize, lho: lho };
      p += 46 + nlen + xlen + clen;
    }
    return {
      has: function (name) { return !!entries[name]; },
      names: function () { return Object.keys(entries); },
      text: async function (name) {
        var e = entries[name];
        if (!e) { return ''; }
        var ln = dv.getUint16(e.lho + 26, true), lx = dv.getUint16(e.lho + 28, true);
        var start = e.lho + 30 + ln + lx;
        var data = u8.subarray(start, start + e.csize);
        if (e.method === 0) { return dec.decode(data); }
        if (e.method !== 8) { throw new Error('Unsupported compression'); }
        return dec.decode(await inflateRaw(data));
      }
    };
  }

  // ---------- deck download ----------
  function deckIdFrom(s) {
    s = String(s || '').trim();
    var m = /\/d\/e\/([A-Za-z0-9_-]{15,})/.exec(s);
    if (m) { return 'e/' + m[1]; }
    m = /\/d\/([A-Za-z0-9_-]{15,})/.exec(s) || /[?&]id=([A-Za-z0-9_-]{15,})/.exec(s);
    if (m) { return m[1]; }
    return /^[A-Za-z0-9_-]{15,}$/.test(s) ? s : '';
  }
  async function fetchDeck(id) {
    var res;
    try { res = await fetch('https://docs.google.com/presentation/d/' + id + '/export/pptx', { cache: 'no-store' }); }
    catch (e) { throw new Error('Could not read this deck. Check the internet connection, and that the deck is shared so anyone with the link can view it.'); }
    if (!res.ok) { throw new Error('This deck cannot be read (Google answered ' + res.status + '). It must be shared as "Anyone with the link can view".'); }
    var buf = await res.arrayBuffer();
    var head = new Uint8Array(buf.slice(0, 2));
    if (!(head[0] === 0x50 && head[1] === 0x4b)) { throw new Error('This deck cannot be read. It must be shared as "Anyone with the link can view".'); }
    return buf;
  }

  // ---------- slide parsing ----------
  function decodeXml(s) {
    return s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'")
      .replace(/&#(\d+);/g, function (_, d) { return String.fromCodePoint(Number(d)); })
      .replace(/&#x([0-9a-fA-F]+);/g, function (_, h) { return String.fromCodePoint(parseInt(h, 16)); })
      .replace(/&amp;/g, '&');
  }
  function slideText(xml) {
    // paragraph by paragraph, runs joined
    var paras = xml.match(/<a:p\b[\s\S]*?<\/a:p>/g) || [];
    return paras.map(function (pp) {
      var t = '', re = /<a:t>([\s\S]*?)<\/a:t>/g, m;
      while ((m = re.exec(pp))) { t += decodeXml(m[1]); }
      return t;
    }).filter(function (t) { return t.replace(/\s|\u2039#\u203a/g, '') !== ''; }).join('\n');
  }
  function norm(s) { return String(s || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, ''); }

  async function readSlides(buf) {
    var z = await unzip(buf);
    var pres = await z.text('ppt/presentation.xml');
    var rels = await z.text('ppt/_rels/presentation.xml.rels');
    var rel = {};
    (rels.match(/<Relationship\b[^>]*>/g) || []).forEach(function (r) {
      var id = /\bId="([^"]+)"/.exec(r), t = /\bTarget="([^"]+)"/.exec(r);
      if (id && t) { rel[id[1]] = t[1].replace(/^\/?ppt\//, '').replace(/^\.\.\//, ''); }
    });
    var order = [];
    (pres.match(/<p:sldId\b[^>]*>/g) || []).forEach(function (s) {
      var rid = /r:id="([^"]+)"/.exec(s);
      if (rid && rel[rid[1]]) { order.push(rel[rid[1]]); }
    });
    var slides = [];
    for (var i = 0; i < order.length; i++) {
      var path = 'ppt/' + order[i];
      var xml = await z.text(path);
      var rp = path.replace(/slides\//, 'slides/_rels/') + '.rels';
      var rr = z.has(rp) ? await z.text(rp) : '';
      var yt = /youtube(?:-nocookie)?\.com\/(?:embed\/|watch\?v=)([A-Za-z0-9_-]{6,})/.exec(rr);
      slides.push({ n: i + 1, text: slideText(xml), video: yt ? yt[1] : '', hidden: /<p:sld\b[^>]*\bshow="0"/.test(xml) });
    }
    return slides;
  }

  // ---------- find the special slides ----------
  var isTitle = function (s) { return /narborough\s*road\s*sai\s*centre\s*bhajans/i.test(s.text); };
  var isGayatri = function (s) { return /bhuvah\s*suvaha/i.test(s.text) || /divine power which illuminates the great sun/i.test(s.text); };
  var isOmShanti = function (s) { return /shanti/i.test(s.text) && /shanti/i.test(s.text.replace(/shanti/i, '')) && norm(s.text).length < 40; };
  var isAarti = function (s) { return /mangala\s*aa?rathi|mangala\s*aa?rati|om\s*jai\s*jagadeesha/i.test(s.text); };

  function analyse(slides, items) {
    var N = slides.length, out = { count: N, home: 1, gayatri: 0, aarti: 0, bhajans: [], swami: 0, notes: [] };
    for (var i = 0; i < N; i++) { if (isGayatri(slides[i])) { out.gayatri = i + 1; break; } }
    if (!out.gayatri) { out.gayatri = Math.min(2, N); out.notes.push('Gayatri Mantra slide not recognised; using slide ' + out.gayatri + '.'); }
    var shanti = -1;
    // (the "Om Shanti" slide that follows the bhajans; the prayer slides near the start can also end with Om Shanti, so only look after slide 17)
    for (var j = Math.max(out.gayatri || 1, 17); j < N; j++) { if (isOmShanti(slides[j])) { shanti = j; break; } }
    for (var a = Math.max(shanti, 0); a < N; a++) { if (isAarti(slides[a])) { out.aarti = a + 1; break; } }
    if (!out.aarti) { for (var a2 = 0; a2 < N; a2++) { if (isAarti(slides[a2])) { out.aarti = a2 + 1; break; } } }

    // bhajan block: after the last title slide before Om Shanti, up to Om Shanti (or up to the Aarti block)
    var end = shanti >= 0 ? shanti : (out.aarti ? out.aarti - 1 : N);
    while (end > 1 && isTitle(slides[end - 1])) { end--; }   // a title slide sometimes sits between Swami's bhajan and Om Shanti
    var start = -1;
    for (var t = end - 1; t > (out.gayatri || 1) - 1; t--) { if (isTitle(slides[t])) { start = t + 1; break; } }
    if (start < 0) { start = Math.min(18, end); out.notes.push('Could not find the title slide before the bhajans; assuming the bhajans start at slide ' + (start + 1) + '.'); }
    var block = [];
    for (var b = start; b < end; b++) { if (!slides[b].hidden && !isTitle(slides[b])) { block.push(b); } }

    items = (items || []).filter(function (x) { return x && (x.title || x.lyrics); });
    var groups = [];
    if (items.length) {
      // walk the block in order; a slide starts the next bhajan when its text matches that bhajan's lyrics / title
      var bi = 0;
      var matches = function (slide, it) {
        var st = norm(slide.text), ly = norm(it.lyrics), ti = norm(it.title);
        if (slide.video && it.video && slide.video === it.video) { return true; }
        if (ly.length >= 8 && st.indexOf(ly.slice(0, 18)) >= 0) { return true; }
        if (ly.length >= 8 && ly.indexOf(st.slice(0, 18)) >= 0 && st.length >= 8) { return true; }
        if (ti.length >= 6 && st.indexOf(ti.slice(0, 14)) >= 0) { return true; }
        return false;
      };
      block.forEach(function (si, idx) {
        var s = slides[si];
        if (!groups.length) { groups.push({ item: items[0], slides: [si] }); bi = 0; return; }
        if (bi + 1 < items.length && matches(s, items[bi + 1]) && !matches(s, items[bi])) { bi++; groups.push({ item: items[bi], slides: [si] }); return; }
        // Swami's bhajan video slide: the list's video id
        if (bi + 1 < items.length && s.video && items[bi + 1].video && s.video === items[bi + 1].video) { bi++; groups.push({ item: items[bi], slides: [si] }); return; }
        groups[groups.length - 1].slides.push(si);
      });
      if (groups.length !== items.length) { out.notes.push('Found ' + groups.length + ' bhajan(s) on the slides but the list has ' + items.length + '.'); }
    }
    if (!groups.length) {
      // no list (deck link pasted): one button per slide in the bhajan block, labelled with its first line
      block.forEach(function (si) { groups.push({ item: null, slides: [si] }); });
    }
    out.bhajans = groups.map(function (g, k) {
      var first = slides[g.slides[0]];
      var title = g.item ? g.item.title : (first.text.split('\n')[0] || (first.video ? 'Video' : 'Slide ' + first.n));
      return { num: k + 1, title: title, slide: first.n, slides: g.slides.map(function (x) { return x + 1; }), swami: !!(g.item && g.item.role === 'swami'), video: g.slides.some(function (x) { return !!slides[x].video; }) };
    });
    if (out.bhajans.length) {
      var last = out.bhajans[out.bhajans.length - 1];
      var sw = out.bhajans.filter(function (x) { return x.swami; })[0] || last;
      out.swami = sw.slide;
      sw.swami = true;
    }
    out.slides = slides.map(function (s) { return { n: s.n, first: (s.text.split('\n')[0] || '').slice(0, 60), video: !!s.video }; });
    return out;
  }

  // ---------- messages between controller and projector ----------
  var CH = 'nrsc-switcher';
  function channel() {
    var bc = null;
    try { bc = new BroadcastChannel(CH); } catch (e) { bc = null; }
    var listeners = [];
    // each message travels by BroadcastChannel and by localStorage; deliver it only once
    var seen = [];
    function deliver(d) {
      if (d && d.t) { var id = d.t + ':' + d.r; if (seen.indexOf(id) >= 0) { return; } seen.push(id); if (seen.length > 50) { seen.shift(); } }
      listeners.forEach(function (f) { f(d); });
    }
    if (bc) { bc.onmessage = function (e) { deliver(e.data); }; }
    window.addEventListener('storage', function (e) {
      if (e.key === CH + '-msg' && e.newValue) { try { var d = JSON.parse(e.newValue); deliver(d); } catch (x) { /* ignore */ } }
    });
    return {
      send: function (msg) {
        msg = Object.assign({ t: Date.now(), r: Math.random() }, msg);
        if (bc) { bc.postMessage(msg); }
        try { localStorage.setItem(CH + '-msg', JSON.stringify(msg)); } catch (e) { /* ignore */ }
      },
      on: function (f) { listeners.push(f); }
    };
  }
  function saveState(s) { try { localStorage.setItem(CH + '-state', JSON.stringify(s)); } catch (e) { /* ignore */ } }
  function loadState() { try { return JSON.parse(localStorage.getItem(CH + '-state') || 'null'); } catch (e) { return null; } }

  function embedUrl(deck, n) {
    return 'https://docs.google.com/presentation/d/' + deck + '/embed?rm=minimal&slide=' + Math.max(1, n | 0);
  }


  // ---------- slides made from the bhajan library (added in the switcher, shown on the projector) ----------
  // Same look as the weekly deck's bhajan slides: #555555 background, white bold Georgia, centred, 115% line spacing,
  // slight letter spacing and shadow, the two emblems at the top right (assets/slide-emblems.png). No key, singer, footer or slide number.
  var LIB_CSS = '' +
    '.nrsc-lib{position:absolute;inset:0;overflow:hidden;background:#555;z-index:3;container-type:size;}' +
    '.nrsc-lib .ls{position:absolute;left:0;top:0;width:960px;height:540px;transform-origin:0 0;background:#555;color:#fff;font-family:Georgia,"Times New Roman",serif;overflow:hidden;}' +
    '.nrsc-lib .ls-emb{position:absolute;left:808.33px;top:0;width:151.67px;height:79px;}' +
    '.nrsc-lib .ls-title{font-weight:700;line-height:1.15;letter-spacing:.075em;text-align:center;width:100%;color:#fff;text-shadow:0 1.5px 4.5px rgba(0,0,0,.5);}' +
    '.nrsc-lib .ls-body{position:absolute;left:16px;right:16px;top:80px;bottom:16px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;overflow:hidden;}' +
    '.nrsc-lib .ls-ly{font-weight:700;line-height:1.15;letter-spacing:.075em;text-shadow:0 1.5px 4.5px rgba(0,0,0,.5);width:100%;}' +
    '.nrsc-lib .ls-ly div{white-space:pre-wrap;}' +
    '.nrsc-lib .ls-mean{font-weight:400;line-height:1.15;width:92%;margin-top:.9em;}';
  var libCssDone = false;
  function libCss() {
    if (libCssDone) { return; }
    libCssDone = true;
    var st = document.createElement('style'); st.textContent = LIB_CSS; document.head.appendChild(st);
  }
  function cleanText(s) {
    // no Om symbol in any text (the word "Om" is fine)
    return String(s == null ? '' : s).replace(/\u0950|\u0BD0|\u0AD0|\u0A74|\u1F549\uFE0F?/g, 'Om');
  }
  function lyricLines(text) {
    return cleanText(text).replace(/\r/g, '').split('\n').map(function (l) { return l.replace(/\s+/g, ' ').trim(); }).filter(Boolean);
  }
  function normLine(s) { return String(s || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, ''); }

  function libSlideEl(slide) {
    libCss();
    var box = document.createElement('div');
    box.className = 'nrsc-lib';
    var ls = document.createElement('div'); ls.className = 'ls';
    var emb = document.createElement('img'); emb.className = 'ls-emb'; emb.src = 'assets/slide-emblems.png'; emb.alt = '';
    var ti = document.createElement('div'); ti.className = 'ls-title';
    var body = document.createElement('div'); body.className = 'ls-body';
    var ly = document.createElement('div'); ly.className = 'ls-ly';
    ls.appendChild(emb); ls.appendChild(body); body.appendChild(ti); body.appendChild(ly);
    box.appendChild(ls);
    fillLibSlide(box, slide);
    if (root.SwitcherCore_observe) { root.SwitcherCore_observe(box); }
    return box;
  }
  function fillLibSlide(box, slide) {
    slide = slide || {};
    var ti = box.querySelector('.ls-title'), body = box.querySelector('.ls-body'), ly = box.querySelector('.ls-ly');
    var old = box.querySelector('.ls-mean'); if (old) { old.remove(); }
    var title = cleanText(slide.title || '');
    if (slide.pages > 1 && slide.page > 1) { title = ''; }
    ti.textContent = title;
    ti.style.display = title ? '' : 'none';
    ti.style.marginBottom = '0';
    ti.style.fontSize = '30px';
    ly.textContent = '';
    (slide.lines || []).forEach(function (l) { var d = document.createElement('div'); d.textContent = cleanText(l); ly.appendChild(d); });
    if (slide.meaning) {
      var m = document.createElement('div'); m.className = 'ls-mean'; m.textContent = cleanText(slide.meaning); body.appendChild(m);
    }
    box._slide = slide;
    layoutLibSlide(box);
  }
  function scaleLib(box) {
    var ls = box.querySelector('.ls');
    var w = box.clientWidth, h = box.clientHeight;
    if (!w || !h) { return; }
    var s = Math.min(w / 960, h / 540);
    ls.style.transform = 'scale(' + s + ')';
    ls.style.left = ((w - 960 * s) / 2) + 'px';
    ls.style.top = ((h - 540 * s) / 2) + 'px';
  }
  function layoutLibSlide(box) {
    if (!box.querySelector('.ls')) { return; }
    scaleLib(box);
    var ti = box.querySelector('.ls-title'), body = box.querySelector('.ls-body'), ly = box.querySelector('.ls-ly'), m = box.querySelector('.ls-mean');
    var H = body.clientHeight, W = body.clientWidth;
    function fits(size) {
      ly.style.fontSize = size + 'px';
      ti.style.fontSize = size + 'px';
      if (m) { m.style.fontSize = Math.max(11, Math.round(size * 0.58)) + 'px'; }
      if (ti.scrollWidth > W + 1) { return false; }
      for (var i = 0; i < ly.children.length; i++) { if (ly.children[i].scrollWidth > W + 1) { return false; } }
      return body.scrollHeight <= H + 1;
    }
    var hi = 46, lo = 7, best = lo;
    if (fits(hi)) { best = hi; }
    else {
      while (hi - lo > 0.5) { var mid = (hi + lo) / 2; if (fits(mid)) { lo = mid; } else { hi = mid; } }
      best = lo;
    }
    fits(best);
    ly.style.fontSize = (Math.floor(best * 10) / 10) + 'px';
    if (m) { m.style.fontSize = Math.max(11, Math.round(best * 0.58)) + 'px'; }
    box._size = best;
  }
  // Split a bhajan into as few slides as possible while keeping the lyrics at a readable size.
  var measureBox = null;
  function libPaginate(title, lyrics, meaning) {
    libCss();
    if (!measureBox) {
      measureBox = document.createElement('div');
      measureBox.style.cssText = 'position:fixed;left:-20000px;top:0;width:960px;height:540px;visibility:hidden;';
      document.body.appendChild(measureBox);
    }
    function trial(ls, mean, pages) {
      measureBox.textContent = '';
      var el = libSlideEl({ title: title, lines: ls, meaning: mean || '', page: 1, pages: pages || 1 });
      measureBox.appendChild(el);
      layoutLibSlide(el);
      return el._size;
    }
    var lines = lyricLines(lyrics);
    title = cleanText(title || '').trim();
    if (lines.length > 1 && normLine(lines[0]) === normLine(title)) { lines = lines.slice(1); }
    meaning = cleanText(meaning || '').replace(/\s+/g, ' ').trim();
    var MIN = 25;
    var pages = [];
    if (!lines.length) { pages = [[]]; }
    else if (trial(lines, meaning, 1) >= MIN) { pages = [lines]; }
    else if (trial(lines, '', 1) >= MIN) { pages = [lines]; meaning = ''; }
    else {
      meaning = '';
      var rest = lines.slice();
      while (rest.length) {
        var take = 1;
        while (take < rest.length && trial(rest.slice(0, take + 1), '', 2) >= MIN) { take++; }
        pages.push(rest.slice(0, take));
        rest = rest.slice(take);
      }
      var k = pages.length, per = Math.ceil(lines.length / k), even = [];
      for (var i = 0; i < lines.length; i += per) { even.push(lines.slice(i, i + per)); }
      if (even.length === k && even.every(function (p) { return trial(p, '', even.length) >= MIN - 2; })) { pages = even; }
    }
    measureBox.textContent = '';
    return pages.map(function (p, i) { return { title: title, lines: p, meaning: pages.length === 1 ? meaning : '', page: i + 1, pages: pages.length }; });
  }
  function libKey(slide) { return slide ? JSON.stringify([slide.title, slide.lines, slide.meaning || '', slide.page, slide.pages]) : ''; }

  if (typeof ResizeObserver !== 'undefined') {
    var ro = new ResizeObserver(function (es) { es.forEach(function (e) { if (e.target.classList && e.target.classList.contains('nrsc-lib')) { layoutLibSlide(e.target); } }); });
    root.SwitcherCore_observe = function (box) { ro.observe(box); };
  }

  root.SwitcherCore = { libSlideEl: libSlideEl, fillLibSlide: fillLibSlide, layoutLibSlide: layoutLibSlide, libPaginate: libPaginate, libKey: libKey, lyricLines: lyricLines, unzip: unzip, deckIdFrom: deckIdFrom, fetchDeck: fetchDeck, readSlides: readSlides, analyse: analyse, channel: channel, saveState: saveState, loadState: loadState, embedUrl: embedUrl, norm: norm };
})(window);
