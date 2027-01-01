/* recognise.js — screenshot-to-pets wrapper around core.js (PS99 trade calculator's recognition engine).
 * Same decisions as the calculator page, with nothing about values.
 *
 *   const TradeCore = require('./core.js');            // browser: <script src="core.js"></script> then window.TradeCore
 *   const { prepareRefs, recognise } = require('./recognise.js')(TradeCore);   // browser: window.Recognise(TradeCore)
 *   const pets = prepareRefs([{ name: 'Titanic Mucki', tier: 'Titanic', icon: imageData, goldenIcon: imageData?, allowed: [...]? }, ...]);
 *   const { pets: found, huges } = recognise(screenshotImageData, pets);
 *
 * New pets:
 *   await addPet(pets, { name: 'Titanic Foo', icon: fileOrUrlOrImageData, goldenIcon?: ... });   // an icon you upload
 *   await addPetFromApi(pets, 'Titanic Foo');                // icon fetched from the BIG Games API by name
 *   const all = await fetchApiPets();                        // every Titanic and Gargantuan in the API, ready for prepareRefs
 *
 * Images are plain { data: RGBA bytes, width, height } objects (a canvas ImageData works). addPet also takes a File/Blob,
 * an <img>/<canvas>/ImageBitmap or a URL in a browser; in Node pass opts.decode(bytes) -> { data, width, height }. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory;
  else root.Recognise = factory;
})(typeof self !== 'undefined' ? self : this, function (C) {
  'use strict';
  // two pets whose golden icons are identical: always report the preferred one
  const GOLDEN_TWIN = { 'Titanic Capybara': 'Titanic Horseshoe Capybara' };
  // golden cat faces (Easter / Keyboard / Calico / Pineapple / Cat) are pixel-identical: a coin-flip between them goes to Easter Cat (owner's choice)
  const TWIN_PREFER = ['Titanic Easter Cat'];

  // pets: [{ name, tier: 'Titanic' | 'Gargantuan', icon, goldenIcon?, allowed? }]
  //   icon / goldenIcon: the pet's square icon as image data (the BIG Games API icons, any size)
  //   allowed (optional): variant keys the pet exists in ('normal','golden','rainbow','shiny','shinyGolden','shinyRainbow');
  //     a variant outside the list is reported as Normal (and a not-listed shiny as not shiny), like the calculator does
  function prepareRefs(pets) {
    return pets.filter((p) => p.icon).map(prepareOne);
  }
  function prepareOne(p) {
    const tier = p.tier || tierOf(p.name);
    if (tier !== 'Titanic' && tier !== 'Gargantuan') throw new Error(`${p.name}: tier must be Titanic or Gargantuan (start the name with it, or pass tier)`);
    return Object.assign({}, p, { tier, ref: { n: C.prepareRef(p.icon), g: p.goldenIcon ? C.prepareRef(p.goldenIcon) : null } });
  }
  const tierOf = (name) => (/^gargantuan /i.test(name) ? 'Gargantuan' : /^titanic /i.test(name) ? 'Titanic' : null);
  const norm = (s) => String(s).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/['’‘`´]/g, '').replace(/[-_]/g, ' ').replace(/\s+/g, ' ').trim();

  /* ---------- new pets ---------- */
  // Add (or replace) one pet in a prepared list. icon / goldenIcon: image data, a File/Blob, an <img>, <canvas>, ImageBitmap or a URL.
  // name must be the pet's full name ('Titanic Foo' / 'Gargantuan Foo'); tier is read from it unless given.
  async function addPet(pets, pet, opts) {
    const o = opts || {};
    const p = Object.assign({}, pet, { icon: await toImageData(pet.icon, o), goldenIcon: null });
    // the golden icon is optional: without it golden is still detected from the plain icon, a little less surely
    if (pet.goldenIcon) { try { p.goldenIcon = await toImageData(pet.goldenIcon, o); } catch (e) { p.goldenIconError = String(e.message || e); } }
    const ready = prepareOne(p);
    const at = pets.findIndex((x) => norm(x.name) === norm(ready.name));
    if (at >= 0) pets[at] = ready; else pets.push(ready);
    return ready;
  }

  // The BIG Games API: every pet with its icon ids (rbxassetid://123 -> https://ps99.biggamesapi.io/image/123).
  const API_PETS = 'https://ps99.biggamesapi.io/api/collection/Pets', API_IMAGE = 'https://ps99.biggamesapi.io/image/';
  // names the API spells differently from the game (left = API, right = game)
  const ALIASES = { 'Titanic Cowboy Dog': 'Titanic Yee-haw Dog' };
  let apiCache = null;
  // [{ name, tier, iconUrl, goldenIconUrl }] for every Titanic and Gargantuan in the API (Huges are left out)
  async function apiList(opts) {
    const o = opts || {};
    if (apiCache && !o.refresh) return apiCache;
    const f = o.fetch || fetch, res = await f(API_PETS);
    if (!res.ok) throw new Error('BIG Games API: HTTP ' + res.status);
    const j = await res.json(), rows = Array.isArray(j) ? j : j.data || [];
    const asset = (v) => { const m = /(\d+)/.exec(String(v || '')); return m ? API_IMAGE + m[1] : null; };
    apiCache = rows.map((r) => {
      const cfg = r.configData || {}, raw = r.configName || cfg.name || '', name = ALIASES[raw] || raw;
      const tier = cfg.gargantuan ? 'Gargantuan' : cfg.titanic ? 'Titanic' : tierOf(name);
      return tier && !cfg.huge && asset(cfg.thumbnail) ? { name, tier, iconUrl: asset(cfg.thumbnail), goldenIconUrl: asset(cfg.goldenThumbnail) } : null;
    }).filter(Boolean);
    return apiCache;
  }
  // Look a pet up in the API by name (case, accents and hyphens ignored), download its icons and add it.
  async function addPetFromApi(pets, name, opts) {
    const list = await apiList(opts), want = norm(ALIASES[name] || name);
    const hit = list.find((x) => norm(x.name) === want);
    if (!hit) {
      const bare = want.replace(/^(titanic|gargantuan) /, ''), lim = Math.max(1, Math.round(bare.length / 6));
      const close = list.map((x) => ({ x, d: dist(norm(x.name).replace(/^(titanic|gargantuan) /, ''), bare) })).filter((c) => c.d <= lim || norm(c.x.name).includes(bare))
        .sort((p, q) => p.d - q.d).map((c) => c.x.name).slice(0, 5);
      throw new Error(`${name} is not in the BIG Games API` + (close.length ? ` (did you mean: ${close.join(', ')}?)` : ''));
    }
    return addPet(pets, { name: hit.name, tier: hit.tier, icon: hit.iconUrl, goldenIcon: hit.goldenIconUrl, allowed: (opts && opts.allowed) || undefined }, opts);
  }
  // letters to change to turn one name into the other (for "did you mean")
  function dist(a, b) { let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i++) { const cur = [i]; for (let j = 1; j <= b.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)); prev = cur; }
    return prev[b.length]; }
  // Every Titanic and Gargantuan from the API, icons downloaded and prepared (or only opts.names, or only opts.tiers: ['Gargantuan']). Slow: two images per pet.
  async function fetchApiPets(opts) {
    const o = opts || {}, list = await apiList(o), only = o.names ? new Set(o.names.map((n) => norm(ALIASES[n] || n))) : null;
    const todo = list.filter((x) => (!only || only.has(norm(x.name))) && (!o.tiers || o.tiers.includes(x.tier))), pets = [], failed = [];
    let i = 0;
    const worker = async () => { while (i < todo.length) { const x = todo[i++];
      try { await addPet(pets, { name: x.name, tier: x.tier, icon: x.iconUrl, goldenIcon: x.goldenIconUrl }, o); }
      catch (e) { failed.push({ name: x.name, error: String(e.message || e) }); }
      if (o.onProgress) o.onProgress(pets.length + failed.length, todo.length); } };
    await Promise.all(Array.from({ length: o.concurrency || 6 }, worker));
    pets.sort((a, b) => a.name.localeCompare(b.name));
    return { pets, failed };
  }

  /* ---------- saving prepared pets ---------- */
  // Prepared pets as one JSON string (about 20 KB a pet; no icons needed to load it back). Store it in a file, IndexedDB, etc.
  function packPets(pets) {
    const b64 = (f) => { const u = new Uint8Array(f.length); for (let i = 0; i < f.length; i++) u[i] = Math.max(0, Math.min(255, Math.round(f[i]))); return b64enc(u); };
    const one = (r) => r && { rgb: b64(r.rgb), rgb64: b64(r.rgb64) };
    return JSON.stringify({ v: 1, pets: pets.map((p) => ({ name: p.name, tier: p.tier, allowed: p.allowed || undefined, n: one(p.ref.n), g: one(p.ref.g) })) });
  }
  function unpackPets(json) {
    const o = typeof json === 'string' ? JSON.parse(json) : json;
    if (!o || o.v !== 1) throw new Error('not a saved pet list');
    const f32 = (t) => Float32Array.from(b64dec(t));
    const one = (r) => { if (!r) return null; const rgb = f32(r.rgb); return { rgb, desc: C.describe(rgb, Math.round(Math.sqrt(rgb.length / 3))), rgb64: f32(r.rgb64) }; };
    return o.pets.map((p) => ({ name: p.name, tier: p.tier, allowed: p.allowed, ref: { n: one(p.n), g: one(p.g) } }));
  }
  const b64enc = (u) => { if (typeof Buffer !== 'undefined') return Buffer.from(u).toString('base64'); let s = ''; for (let i = 0; i < u.length; i += 32768) s += String.fromCharCode.apply(null, u.subarray(i, i + 32768)); return btoa(s); };
  const b64dec = (t) => (typeof Buffer !== 'undefined' ? new Uint8Array(Buffer.from(t, 'base64')) : Uint8Array.from(atob(t), (c) => c.charCodeAt(0)));

  // anything image-like -> { data, width, height }
  async function toImageData(src, o) {
    o = o || {};
    if (!src) throw new Error('missing icon');
    if (src.data && src.width && src.height) return src;
    if (typeof src === 'string') {
      const res = await (o.fetch || fetch)(src);
      if (!res.ok) throw new Error('icon download failed: HTTP ' + res.status + ' ' + src);
      src = o.decode ? new Uint8Array(await res.arrayBuffer()) : await res.blob();
    }
    if (o.decode && (src instanceof Uint8Array || (typeof ArrayBuffer !== 'undefined' && src instanceof ArrayBuffer))) return o.decode(src);
    if (typeof Blob !== 'undefined' && src instanceof Blob) src = await createImageBitmap(src);
    if (typeof HTMLImageElement !== 'undefined' && src instanceof HTMLImageElement && !src.complete) await new Promise((ok, no) => { src.onload = ok; src.onerror = no; });
    const w = src.naturalWidth || src.width, h = src.naturalHeight || src.height;
    if (!w || !h) throw new Error('could not read the icon image');
    const c = typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(w, h) : Object.assign(document.createElement('canvas'), { width: w, height: h });
    const x = c.getContext('2d', { willReadFrequently: true });
    x.drawImage(src, 0, 0, w, h);
    return x.getImageData(0, 0, w, h);
  }

  // settings: optional overrides of TradeCore.DEFAULTS; enabled: which variants may be detected (all on by default)
  // tiers: which crowns to read, e.g. ['Gargantuan']; by default the tiers of the pets you loaded. Other crowns go to `skipped`, unread.
  function recognise(img, pets, opts) {
    const o = opts || {}, enabled = Object.assign({ golden: true, rainbow: true, shiny: true }, o.enabled || {});
    const tiers = (o.tiers || [...new Set(pets.map((p) => p.tier))]).map((t) => String(t).toLowerCase());
    const { slots } = C.findSlots(img);
    const found = [], huges = [], skipped = [];
    for (const slot of slots) {
      const ct = C.crownTier(img, slot);
      if (ct.tier === 'exclusive') continue;                          // exclusives are never counted
      if (ct.tier === 'huge') { huges.push({ box: box(slot) }); continue; }   // Huges are always skipped
      if (!tiers.includes(ct.tier)) { skipped.push({ tier: ct.tier[0].toUpperCase() + ct.tier.slice(1), box: box(slot) }); continue; }   // a tier you didn't load: not read at all
      const a = C.analyseSlot(img, slot, pets, 12, ct.tier);
      if (!a.cands.length) { found.push({ name: null, tier: ct.tier, variant: null, shiny: false, key: null, status: 'bad', score: 0, box: box(slot) }); continue; }   // no pets of this tier loaded
      const e = { slot, samples: a.samples, cands: a.cands, crown: ct.tier };
      pick(e, a.cands[0].pi, img, pets, o.settings, enabled);
      const p = pets[e.pet];
      // pets whose picture fits this tile just as well (e.g. the golden cat faces): the icon alone can't tell these apart
      const rivals = e.cands.filter((c) => c.pi !== e.pet && c.score >= 0.9 && c.score >= e.score - 0.03).map((c) => pets[c.pi].name);
      found.push({ rivals, name: p.name, tier: p.tier, variant: e.variant, shiny: e.shiny, key: C.variantKey(e.variant, e.shiny),
        status: status(e), score: +e.score.toFixed(3), box: box(slot) });
    }
    return { pets: found, huges, skipped };
  }
  const box = (s) => ({ x: Math.round(s.x), y: Math.round(s.y), size: Math.round(s.size) });

  const SILVER = 110;               // how bright a frame is on a Shiny (a plain one stays under 95)
  function pick(e, pi, img, pets, settings, en) {
    const d = C.decide(img, e.slot, e.samples, pets, pi, settings);
    e.pet = pi; e.score = d.score; e.metrics = d.metrics;
    // rainbow icons: identity from edges and detail only; another pet takes over only when it clearly beats this one
    if (d.variant === 'rainbow' && e.cands) {
      const rs = C.rescoreShape(e.samples, pets, e.cands), mine = rs.find((c) => c.pi === pi);
      if (mine && !e._rainbowSwap && rs[0].pi !== pi && rs[0].score - mine.score >= 0.008) { e._rainbowSwap = true; try { pick(e, rs[0].pi, img, pets, settings, en); } finally { e._rainbowSwap = false; } return; }
      if (mine) { e.score = Math.max(e.score, mine.score); e.cands = rs.map((c) => (c.pi === pi ? Object.assign({}, c, { score: e.score }) : c)); }
    }
    e.autoVariant = d.variant;
    let av = (d.variant === 'golden' && !en.golden) || (d.variant === 'rainbow' && !en.rainbow) ? 'normal' : d.variant;
    let ash = d.shiny && en.shiny;
    if (av === 'golden' && GOLDEN_TWIN[pets[pi].name]) {
      const alt = pets.findIndex((p) => p.name === GOLDEN_TWIN[pets[pi].name]);
      if (alt >= 0 && alt !== pi) { pick(e, alt, img, pets, settings, en); return; }
    }
    const p = pets[pi], listed = (q, v, s) => !q.allowed || q.allowed.includes(C.variantKey(v, s));
    // shiny goes together with every variant, also where the library doesn't list it (yet): a plainly silver frame is a real shiny
    const silver = d.metrics.frame >= SILVER, has = (q, v, s) => listed(q, v, s) || (s && silver && listed(q, v, false)), ok = (v, s) => has(p, v, s);
    // identical-looking twins (a whole family sharing one face): when this pet lacks the variant, or three or more tie on a golden icon,
    // take a twin that has the variant (the preferred one if present; the calculator also breaks ties by lowest value, which needs prices)
    if (e.cands && !e._twinSwap) {
      const me0 = e.cands.find((c) => c.pi === pi);
      const fam = e.cands.filter((c) => c.score >= e.score - 0.03 && (c.pi === pi || !me0 || me0.rank == null || c.rank == null || c.rank >= me0.rank - 0.03) && has(pets[c.pi], av, ash));
      // (no coin-flip when the picked pet's own colours beat every other twin's clearly)
      const clear = me0 && me0.col != null && fam.every((c) => c.pi === pi || c.col == null || me0.col - c.col >= 0.15);
      if ((!ok(av, ash) && av !== 'normal' && fam.length) || (av === 'golden' && !ash && fam.length >= 3 && !clear)) {
        const t = fam.find((c) => TWIN_PREFER.includes(pets[c.pi].name)) || fam[0];
        if (t.pi !== pi) { e._twinSwap = true; try { pick(e, t.pi, img, pets, settings, en); } finally { e._twinSwap = false; } return; }
      }
    }
    if (!ok(av, false) && !ok(av, ash) && av !== 'normal') av = 'normal';
    if (!ok(av, ash)) ash = false;
    e.variant = av; e.shiny = ash;
  }

  // 'ok' = confident; 'check' = probably right but worth a look; 'bad' = not recognised
function status(e) {
    // featureless icons (rainbow / sheen) can match many pets about equally well: ask for a look
    const rival = Math.max(0, ...e.cands.filter((c) => c.pi !== e.pet).map((c) => c.score));
    // rainbow icons have no brightness detail to separate lookalikes, so their (edge-only) scores sit closer together
    if (e.variant === 'rainbow' && e.autoVariant === 'rainbow') {
      if (e.score >= 0.80 && e.score - rival >= 0.01) return 'ok';
      if (e.score >= 0.72 && e.score - rival >= 0.02) return 'ok';
    }
    if (e.score >= 0.80 && !(e.score < 0.90 && e.score - rival < 0.03)) return 'ok';
    if (e.score >= 0.72 && e.score - rival >= 0.12) return 'ok';
    // plain (normal, non-shiny) icons: colour is a real signal. When the colour-aware rank puts this pet clearly ahead of
    // every rival, it is the right one even though flat art makes the shape scores close
    if (e.variant === 'normal' && !e.shiny && e.score >= 0.72) {
      const me = e.cands.find((c) => c.pi === e.pet), rivalRank = Math.max(-9, ...e.cands.filter((c) => c.pi !== e.pet).map((c) => (c.rank == null ? -9 : c.rank)));
      if (me && me.rank != null && me.rank - rivalRank >= 0.05) return 'ok';
    }
    // a shiny sheen washes colour out and drags every score down, but a clear lead over EVERY rival (score and colour-aware rank) is still a clear identification
    if (e.shiny && e.score >= 0.72 && e.score - rival >= 0.08) {
      const me = e.cands.find((c) => c.pi === e.pet), rivalRank = Math.max(-9, ...e.cands.filter((c) => c.pi !== e.pet).map((c) => (c.rank == null ? -9 : c.rank)));
      if (me && me.rank != null && me.rank - rivalRank >= 0.05) return 'ok';
    }
    // a heavy sheen can whiten a dark icon so far that even the right pet only scores ~0.5 (n1 #7 Shiny Grinning Goat: 0.48, next pet 0.36);
    // a silver-framed pet that still leads every other pet by 0.1 is shown for a look rather than left unrecognised
    if (e.score >= 0.55 || (e.shiny && e.score >= 0.45 && e.score - rival >= 0.1)) return 'check';
    return 'bad';
  }

  return { prepareRefs, recognise, addPet, addPetFromApi, fetchApiPets, apiList, packPets, unpackPets, loadImage: toImageData };
});
