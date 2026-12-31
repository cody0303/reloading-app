// Screenshots for docs/USER_MANUAL.md, taken at iPad size (the device the app is used on most) from made-up demo data.
//
// 1. Start the app on an EMPTY database (this script adds the demo data to it):
//      DB_PATH=/tmp/demo.db python app.py
// 2. With Playwright installed somewhere Node can find it (npm i playwright && npx playwright install chromium):
//      node tools/screenshots.js http://localhost:5000 docs/images
//
// Nothing here is real: the rifle, components, loads and shots are invented, so the pictures show no one's records.
const { chromium, devices } = require('playwright');
const path = require('path');

const BASE = (process.argv[2] || 'http://localhost:5000').replace(/\/$/, '');
const OUT = process.argv[3] || 'docs/images';

async function api(method, url, body) {
  const r = await fetch(BASE + url, { method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${url}: ${r.status} ${await r.text()}`);
  return r.json();
}

// Small repeatable random numbers, so the demo group looks the same every time
let seed = 7;
const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const gauss = () => Math.sqrt(-2 * Math.log(rand() || 1e-9)) * Math.cos(2 * Math.PI * rand());

// Score a shot on the MR-1 (600 yd) face the way ShotMarker does: the first ring its bullet reaches
const MR1 = [[76.2, 'X'], [152.4, '10'], [228.6, '9'], [304.8, '8'], [457.2, '7'], [609.6, '6'], [762.0, '5']];
const score = (x, y, d) => { const r = Math.hypot(x, y); const ring = MR1.find(([rr]) => r < rr + d / 2); return ring ? ring[1] : '0'; };

async function seedDemo() {
  if ((await api('GET', '/api/firearms')).length) throw new Error('The database is not empty: start the app on a new DB_PATH');
  const gun = await api('POST', '/api/firearms', { name: 'Demo 6.5 CM', caliber: '6.5 Creedmoor', manufacturer: 'Demo',
    barrel_length: 26, barrel_length_unit: 'in', twist_rate: '1:8', start_rounds: 400, life_rounds: 3000 });
  for (const it of [
    { category: 'Bullets', name: 'ELD-M', brand: 'Hornady', unit: 'count', quantity: 400, caliber: '6.5mm', weight_grains: 140, avg_cost: 0.62 },
    { category: 'Primers', name: 'BR2', brand: 'CCI', unit: 'count', quantity: 800, avg_cost: 0.10 },
    { category: 'Powder', name: 'H4350', brand: 'Hodgdon', unit: 'lb', quantity: 6.5, avg_cost: 48 },
    { category: 'Brass/Cases', name: 'Lapua 6.5 CM', brand: 'Lapua', unit: 'count', quantity: 200, caliber: '6.5 Creedmoor', avg_cost: 1.25 },
  ]) await api('POST', '/api/inventory', it);
  const recipe = { cartridge: '6.5 Creedmoor', bullet_manufacturer: 'Hornady', bullet_type: 'ELD-M', bullet_weight: 140,
    case_type: 'Lapua 6.5 CM', primer: 'BR2', powder_type: 'H4350', cartridge_length: 2.840, brass_length: 1.910, number_of_loads: 2, annealed: 'Yes' };
  await api('POST', '/api/loads', { ...recipe, lot_number: 'DEMO-A', date: '2026-12-01', powder_weight: 41.5, base_to_ogive: 2.230, rounds_made: 50 });
  await api('POST', '/api/loads', { ...recipe, lot_number: 'DEMO-B', date: '2026-12-01', powder_weight: 42.0, base_to_ogive: 2.215, rounds_made: 50 });
  await api('POST', `/api/firearms/${gun.id}/lands`, { bullet_manufacturer: 'Hornady', bullet_type: 'ELD-M', bullet_weight: 140, touch_cbto: 2.250, touch_coal: 2.880 });

  // One 600 yd string: 2 sighters and 10 record shots, with muzzle velocities from a "Garmin"
  const perf = await api('POST', '/api/performance', { lot_number: 'DEMO-A', firearm_id: gun.id, date: '2026-12-05',
    distance: 600, distance_unit: 'yd', position: 'Prone, sling supported', group_unit: 'MOA' });
  const t0 = Date.UTC(2026, 11, 5, 15, 2, 0), bullet = 6.71, shots = [], chrono = [];
  let t = t0;
  for (let i = 0; i < 12; i++) {
    t += (40 + rand() * 30) * 1000;
    const sighter = i < 2, x = 25 + gauss() * 55, y = 15 + gauss() * 70, label = sighter ? 'S' + (i + 1) : String(i - 1);
    shots.push({ idx: i, label, sighter, x_mm: +x.toFixed(1), y_mm: +y.toFixed(1), score: score(x, y, bullet), v_fps: Math.round(2090 + gauss() * 9), ts: t });
    const d = new Date(t);
    chrono.push({ idx: i + 1, speed_fps: +(2705 + gauss() * 8).toFixed(1), time: d.toISOString().slice(11, 19), sm_idx: i });
  }
  await api('POST', `/api/performance/${perf.id}/shots`, { shots, face_id: 'NRA_MR1', distance: 600, dist_unit: 'y', bullet_d_mm: bullet });
  await api('POST', `/api/performance/${perf.id}/chrono`, { shots: chrono });

  // A second string with the 42.0 gr load, a little faster and higher, for Compare and Load development
  const perfB = await api('POST', '/api/performance', { lot_number: 'DEMO-B', firearm_id: gun.id, date: '2026-12-05',
    distance: 600, distance_unit: 'yd', position: 'Prone, sling supported', group_unit: 'MOA' });
  const shotsB = [], chronoB = [];
  t = Date.UTC(2026, 11, 5, 15, 30, 0);
  for (let i = 0; i < 12; i++) {
    t += (40 + rand() * 30) * 1000;
    const sighter = i < 2, x = 10 + gauss() * 45, y = 60 + gauss() * 55, label = sighter ? 'S' + (i + 1) : String(i - 1);
    shotsB.push({ idx: i, label, sighter, x_mm: +x.toFixed(1), y_mm: +y.toFixed(1), score: score(x, y, bullet), v_fps: Math.round(2112 + gauss() * 7), ts: t });
    chronoB.push({ idx: i + 1, speed_fps: +(2731 + gauss() * 6).toFixed(1), time: new Date(t).toISOString().slice(11, 19), sm_idx: i });
  }
  await api('POST', `/api/performance/${perfB.id}/shots`, { shots: shotsB, face_id: 'NRA_MR1', distance: 600, dist_unit: 'y', bullet_d_mm: bullet });
  await api('POST', `/api/performance/${perfB.id}/chrono`, { shots: chronoB });
  return { perfId: perf.id, perfB: perfB.id, gunId: gun.id };
}

(async () => {
  const demo = await seedDemo();
  const { defaultBrowserType, ...tablet } = devices['iPad (gen 7)'];
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...tablet, deviceScaleFactor: 1.5, colorScheme: 'light' });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const shot = async (name) => { await page.waitForTimeout(500); await page.screenshot({ path: path.join(OUT, name + '.png') }); console.log('saved', name); };
  const go = async (tab) => { await page.evaluate((t) => navigate(t), tab); await page.waitForTimeout(600); };

  await page.goto(BASE + '/'); await page.waitForTimeout(1000);
  await go('loads'); await shot('loads');
  await go('inventory'); await shot('inventory');
  await page.evaluate(() => openStock(allInventory.find((i) => i.category === 'Bullets').id));
  await page.fill('#stock-amt', '100'); await page.fill('#stock-price', '70'); await page.evaluate(() => stockPreview());
  await shot('add-stock');
  await page.evaluate(() => closeModal('stock-overlay'));
  await go('firearms');
  await page.evaluate((id) => openLands(id), demo.gunId); await shot('lands');
  await page.evaluate(() => closeModal('lands-overlay'));
  await go('performance');
  await page.evaluate((id) => openShotViewer(id), demo.perfId); await page.waitForTimeout(800); await shot('viewer');
  await page.evaluate(() => closeModal('sm-view-overlay'));

  // Upload sessions with one string open in its editor. The string is the demo one, handed to the dialog as if its
  // ShotMarker and Garmin files had just been loaded (the demo data has no files)
  await page.evaluate(async (id) => {
    const shots = (await api('GET', `/api/performance/${id}/shots`)).map((x) => ({ ...x, saved: false }));
    const chrono = await api('GET', `/api/performance/${id}/chrono`);
    openMultiImport();
    miSource = [{ name: '12-05-2026 600y', face_id: 'NRA_MR1', distance: 600, dist_unit: 'y', bullet_d_mm: 6.71, group_text: '96-3X', shots, saved: null }];
    miTabs = [{ tab: 'Rifle session', title: 'Rifle session', shots: chrono.map((c) => ({ ...c, sm_idx: null })) }];
    document.getElementById('mi-sm-status').textContent = 'SM_export_demo.tar · 1 string';
    document.getElementById('mi-ch-status').textContent = 'Sessions_demo.xlsx · 1 session';
    document.getElementById('mi-lot').value = 'DEMO-A';
    miRowState = { '0:0': miNewRow(true) }; miBuild(); miAutoMatch();
    miRows[0].open = true; miRows[0].excl.add(shots[2].idx); miRender();
  }, demo.perfId);
  await shot('upload');
  await page.evaluate(() => closeModal('mi-overlay'));

  // Compare, then its Load development view
  await page.evaluate((ids) => { perfSelected = new Set(ids); openCompare(); }, [demo.perfId, demo.perfB]);
  await page.waitForTimeout(1000); await shot('compare');
  await page.evaluate(() => setCmpMode('loaddev')); await page.waitForTimeout(800); await shot('loaddev');

  await browser.close();
  if (errors.length) { console.error('page errors:', errors); process.exit(1); }
})().catch((e) => { console.error(e.message); process.exit(1); });
