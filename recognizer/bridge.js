// Bridge between the Python macro and the PS99 recognition engine.
// core.js is the calculator's engine, unmodified; recognise.js is its page's decisions (update: tools/update_recognizer.py).
// One JSON request per line on stdin, one JSON reply per line on stdout. Images travel as raw RGBA bytes, base64 in
// the request ("b64"; or a file path in "raw").
//   {"cmd":"recognise","b64":"...","width":W,"height":H}
//   {"cmd":"add","name":"Gargantuan Foo","raw":..,"width":..,"height":..,"graw"?:..,"gwidth"?:..,"gheight"?:..,"allowed"?:[..]}
//   {"cmd":"names"}
const fs = require('fs'), path = require('path'), readline = require('readline');
const C = require('./core.js'), R = require('./recognise.js')(C);
// argv: <library that new pets are saved to> [<the icons shipped with the app>]. With two files, the first holds only
// the user's own pets (they win over a shipped pet with the same name).
const LIB = process.argv[2] || path.join(__dirname, 'library.json'), SHIPPED = process.argv[3];
const key = (n) => n.toLowerCase().split(/\s+/).join(' ').trim();
const load = (f) => (f && fs.existsSync(f) ? R.unpackPets(fs.readFileSync(f, 'utf8')) : []);
const own = load(LIB), ownNames = new Set(own.map((p) => key(p.name)));
let pets = load(SHIPPED).filter((p) => !ownNames.has(key(p.name))).concat(own);
const rgba = (src, w, h) => { const b = src.b64 ? Buffer.from(src.b64, 'base64') : fs.readFileSync(src.raw); return { data: new Uint8ClampedArray(b.buffer, b.byteOffset, b.length), width: w, height: h }; };

async function handle(q) {
  if (q.cmd === 'names') return { ok: true, names: pets.map((p) => p.name) };
  if (q.cmd === 'recognise') {
    const t = Date.now(), r = R.recognise(rgba(q, q.width, q.height), pets, { tiers: ['Gargantuan', 'Titanic'] });
    return { ok: true, ms: Date.now() - t, pets: r.pets, others: r.skipped.concat(r.huges.map((h) => ({ tier: 'Huge', box: h.box }))) };
  }
  if (q.cmd === 'identify') {
    // read ONE tile whose place the macro already knows (from its price tag), skipping the engine's own tile search
    // (a booth tile's crown is hidden behind the booth sign, and a black icon melts into its frame - the search misses those)
    const t = Date.now(), img = rgba(q, q.width, q.height), g = q.box;
    const b = C.refineBox(img, g.x + g.size / 2, g.y + g.size / 2, g.size, 110) || g;
    const sane = b !== g && Math.abs(b.size - g.size) < 0.25 * g.size;
    const outer = sane ? b : g, inset = Math.max(2, Math.round(0.045 * outer.size));
    const slot = { outer: { x: outer.x, y: outer.y, size: outer.size }, x: outer.x + inset, y: outer.y + inset, size: outer.size - 2 * inset };
    const tier = /^titanic$/i.test(q.tier || '') ? 'titanic' : 'gargantuan';      // which pets to compare it with
    const C1 = Object.assign({}, C, { findSlots: () => ({ slots: [slot] }), crownTier: () => ({ tier }) });
    const r = require('./recognise.js')(C1).recognise(img, pets, { tiers: [tier[0].toUpperCase() + tier.slice(1)] });
    return { ok: true, ms: Date.now() - t, refined: sane, box: { x: Math.round(outer.x), y: Math.round(outer.y), size: Math.round(outer.size) }, pet: r.pets[0] || null };
  }
  if (q.cmd === 'add') {
    const pet = { name: q.name, tier: /^titanic /i.test(q.name) ? 'Titanic' : 'Gargantuan', icon: rgba(q, q.width, q.height) };
    if (q.gb64 || q.graw) pet.goldenIcon = rgba({ b64: q.gb64, raw: q.graw }, q.gwidth, q.gheight);
    if (q.allowed) pet.allowed = q.allowed;
    await R.addPet(pets, pet);
    ownNames.add(key(pet.name));
    fs.writeFileSync(LIB + '.tmp', R.packPets(SHIPPED ? pets.filter((p) => ownNames.has(key(p.name))) : pets));
    fs.renameSync(LIB + '.tmp', LIB);
    return { ok: true, count: pets.length };
  }
  return { ok: false, error: 'unknown cmd ' + q.cmd };
}
let chain = Promise.resolve();
readline.createInterface({ input: process.stdin }).on('line', (line) => {
  chain = chain.then(async () => {
    let out;
    try { out = await handle(JSON.parse(line)); } catch (e) { out = { ok: false, error: String((e && e.message) || e) }; }
    process.stdout.write(JSON.stringify(out) + '\n');
  });
});
process.stdout.write(JSON.stringify({ ready: true, pets: pets.length }) + '\n');
