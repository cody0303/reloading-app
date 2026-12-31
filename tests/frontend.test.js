// Frontend tests: checks the page script compiles, then runs its pure functions on real data.
// Needs only Node (no packages):   node tests/frontend.test.js
//
// Functions are lifted out of static/index.html by name, so the page itself is never executed.

// Real data from the 2026-08-15 range session ("C" string, 600 yd, 22 shots) and its Garmin file.
const GARMIN_TIMES = ['10:32:44','10:33:36','10:35:22','10:36:00','10:36:32','10:37:06','10:38:12','10:38:44','10:39:24','10:40:17','10:40:56','10:41:26','10:41:55','10:42:29','10:43:11','10:43:46','10:44:14','10:44:50','10:45:14','10:45:42','10:46:24','10:47:08','10:58:29','10:59:20','10:59:42','11:00:17'];
const GARMIN_FPS = [2623.3,2613.5,2599.6,2594.2,2586.3,2601.7,2613.1,2612.0,2629.1,2640.4,2591.0,2631.1,2599.4,2589.9,2603.4,2621.7,2599.3,2615.6,2636.7,2616.1,2612.1,2596.5,2622.0,2608.4,2600.2,2601.3];
const SM_TS = [1786803860075,1786803912425,1786804018185,1786804055598,1786804087939,1786804121741,1786804187525,1786804219850,1786804260121,1786804313115,1786804352347,1786804382102,1786804410449,1786804444644,1786804487004,1786804521867,1786804549151,1786804585986,1786804610219,1786804637970,1786804679816,1786804723694];
const SM_FPS = [1421,1405,1390,1380,1377,1388,1402,1405,1410,1425,1402,1422,1405,1326,1398,1422,1409,1364,1380,1406,1389,1391];
// Scores exactly as ShotMarker shows them (S1, S2 are sighters), total 191-5X
const SM_SCORES = ['7','7','9','X','8','X','10','10','X','10','10','X','10','8','10','10','10','X','10','9','8','9'];

function runTests(scripts) {
  const log = [];
  let passed = 0, failed = 0;
  const check = (name, cond, extra) => {
    if (cond) passed++; else failed++;
    log.push((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra !== undefined ? '  -> ' + JSON.stringify(extra) : ''));
  };

  // 1. Every inline script in the page has to compile (the page has more than one)
  const list = [].concat(scripts);
  list.forEach((s, i) => {
    try { new Function(s); check('page script ' + (i + 1) + ' of ' + list.length + ' compiles', true); }
    catch (e) { check('page script ' + (i + 1) + ' of ' + list.length + ' compiles', false, String(e)); }
  });
  if (failed) return { log, passed, failed, total: passed + failed };
  const js = list.join('\n');

  // Pull a function out of the source by name (matching its braces)
  function grab(name) {
    const m = new RegExp('(?:async\\s+)?function\\s+' + name + '\\s*\\(').exec(js);
    if (!m) throw new Error('function not found in page: ' + name);
    let i = m.index + m[0].length, depth = 1;
    while (depth && i < js.length) { const ch = js[i++]; if (ch === '(') depth++; else if (ch === ')') depth--; }
    i = js.indexOf('{', i); depth = 0;
    for (; i < js.length; i++) {
      if (js[i] === '{') depth++;
      else if (js[i] === '}') { depth--; if (!depth) { i++; break; } }
    }
    return js.slice(m.index, i);
  }
  function load(names) {
    const body = 'let pfSmSelected=null, pfChrono=null;\n' +
      'const SM_FACES={NRA_MR1:{score:[10,"X"]},IFX600y:{score:[6,"X"]},IF600y:{score:[5,"V"]},ISSFC200:{score:[10]},TRD:{score:[1]},' +
      'TRD_OLD:{score:[5,"V"]}};\nconst TIMING_TIP="tip";\n' + names.map(grab).join('\n') +
      '\nreturn {' + names.join(',') + ', set(sm,ch){pfSmSelected=sm;pfChrono=ch;}};';
    return new Function(body)();
  }
  const f = load(['getFace', 'scoreOf', 'parseTwist', 'hmsToSec', 'mmToAngular', 'shotShort', 'shotName', 'pearson',
                  'pfPlanFromOffset', 'pfChronoBestOffset', 'pfChronoTimeMatch', 'pfChronoRecommend', 'pfTimingDisagrees', 'escHtml', 'chronoStats', 'importScore',
                   'groupCenter', 'centerText', 'stringTiming', 'fmtSec', 'timingVerdict', 'timingSpans', 'timingNote', 'timesOver', 'fmtLimit', 'limitField', 'limitText']);

  // Group center: where the middle of the ticked shots sits against the point of aim
  const gc = f.groupCenter([{ x_mm: 10, y_mm: -20 }, { x_mm: 30, y_mm: -40 }, { x_mm: null, y_mm: 5 }]);
  check('group center is the average position of the shots that have one', gc && gc.x === 20 && gc.y === -30 && gc.n === 2, gc);
  check('one shot (or none) has no group center', f.groupCenter([{ x_mm: 1, y_mm: 1 }]) === null && f.groupCenter([]) === null);
  const ct = f.centerText({ x: 20, y: -30 }, 600, 'MOA');
  check('center text says how far low and right in MOA', /^\d\.\d\d MOA low · \d\.\d\d MOA right$/.test(ct), ct);
  check('center text reads high and left for the other signs, and in mil', /high/.test(f.centerText({ x: -20, y: 30 }, 600, 'MOA')) && /left/.test(f.centerText({ x: -20, y: 30 }, 600, 'MOA'))
        && /mil low/.test(f.centerText({ x: 20, y: -30 }, 600, 'mil')));
  check('a center on the aiming point reads on center, and no distance gives nothing', f.centerText({ x: 0.01, y: -0.01 }, 600, 'MOA') === 'on center' && f.centerText({ x: 20, y: 20 }, 0, 'MOA') === '' && f.centerText(null, 600, 'MOA') === '');
  const bigX = Number(/(\d\.\d\d) MOA right/.exec(f.centerText({ x: 100, y: -30 }, 100, 'MOA'))[1]);
  check('center in MOA matches the angular conversion (100 mm at 100 yd is about 3.76 MOA)', Math.abs(bigX - 3.76) < 0.01, bigX);

  // String timing runs first shot to last shot: the start command is not recorded
  const tmg = f.stringTiming([{ ts: 1010000 }, { ts: 1000000, sighter: true }, { ts: 1004000 }, { ts: 1000500 }]);
  check('string timing is first to last record shot, sighters left out, in any order',
        tmg && tmg.n === 3 && tmg.seconds === 9.5 && tmg.gaps.join() === '3.5,6' && tmg.avg === 4.75 && tmg.min === 3.5 && tmg.max === 6, tmg);
  check('timing needs two shots with times', f.stringTiming([{ ts: 5 }]) === null && f.stringTiming([{ ts: null }, { ts: undefined }]) === null && f.stringTiming([]) === null);
  const real = f.stringTiming(SM_TS.map((ts, i) => ({ ts, sighter: i < 2 })));
  check('the real 20-shot string took about 705 s first to last (a slow-fire string)', real && real.n === 20 && Math.abs(real.seconds - 705.509) < 0.001, real && real.seconds);
  check('times read as seconds, or minutes and seconds from two minutes', f.fmtSec(54.24) === '54.2 s' && f.fmtSec(125) === '2 m 05 s' && f.fmtSec(119.9) === '119.9 s');
  const v2 = f.timingVerdict(63.1, 60);
  check('only going over the limit is stated; being under it proves nothing',
        f.timingVerdict(54.2, 60) === null && v2.over && Math.abs(v2.by - 3.1) < 1e-9 && f.timingVerdict(60, 60) === null && f.timingVerdict(50, null) === null);
  check('a stage line states first to last and the limit, never "within the limit"',
        f.timingNote(54.2, 60) === '54.2 s first to last shot · limit 60 s' && f.timingNote(63.1, 60) === '63.1 s first to last shot · over the 60 s limit'
        && f.timingNote(54.2, null) === '54.2 s first to last shot' && f.timingNote(null, 60) === 'Limit 60 s' && f.timingNote(null, null) === '');
  const t10 = f.stringTiming([{ ts: 0 }, { ts: 54200 }]), tOver = f.stringTiming([{ ts: 0 }, { ts: 63100 }]);
  const sp = f.timingSpans(t10, 60, 2), spOver = f.timingSpans(tOver, 60, 2), spShort = f.timingSpans(t10, 60, 10);
  check('the timing row shows the plain limit under it, flags going over, and flags a short string',
        /First to last shot/.test(sp) && /Stage limit <b>60 s<\/b>/.test(sp) && !/had to come|Over the|recorded/.test(sp)
        && /Over the 60 s limit by 3\.1 s before counting/.test(spOver) && /2 of 10 shots recorded/.test(spShort) && !/recorded/.test(f.timingSpans(t10, 60)));
  check('no limit means no limit text in the timing row', !/Limit|Over the/.test(f.timingSpans(f.stringTiming([{ ts: 0 }, { ts: 54200 }]), null)) && f.timingSpans(null, 60) === '');

  // Rapid fire: two strings of five with a magazine change between, each against the stage limit
  const numbered = xs => xs.map((x, i) => ({ ts: x * 1000, string: i < 5 ? 0 : 1 }));
  const rapid = [0, 3, 6, 9, 12, 52, 55, 58, 61, 64].map(x => ({ ts: x * 1000 }));
  const flat = f.stringTiming(rapid), two = f.stringTiming(numbered([0, 3, 6, 9, 12, 52, 55, 58, 61, 64]));
  check('shots with no string number are one string, so a magazine change looks like one long string over the limit',
        flat.strings.length === 1 && flat.seconds === 64 && f.timingVerdict(flat.seconds, 60).over);
  check('shots numbered into two strings are timed one string at a time, and gap figures leave the break out',
        two.strings.length === 2 && two.strings[0].seconds === 12 && two.strings[1].seconds === 12 && two.strings[1].n === 5
        && two.avg === 3 && two.max === 3 && two.min === 3 && two.gaps.length === 8, two);
  const slow = numbered([0, 3, 6, 9, 12, 52, 66, 80, 94, 114]);
  const spTwo = f.timingSpans(two, 60, 10), spSlow = f.timingSpans(f.stringTiming(slow), 60, 10);
  check('each string is judged against the limit alone: both fine reads a per-string limit, one over names that string',
        /String 1 <b>12\.0 s<\/b> \(5 shots\)/.test(spTwo) && /String 2/.test(spTwo) && /Stage limit <b>60 s<\/b> per string/.test(spTwo) && !/over/i.test(spTwo)
        && /String 2 over the 60 s limit by 2\.0 s/.test(spSlow) && !/String 1 over/.test(spSlow));
  check('a lone shot in a string is allowed, and no gaps inside any string leaves gap figures out',
        f.stringTiming([{ ts: 0, string: 0 }, { ts: 60000, string: 1 }]).avg === null && !/Gap avg/.test(f.timingSpans(f.stringTiming([{ ts: 0, string: 0 }, { ts: 60000, string: 1 }]), 70)));
  check('a stage line lists the string times and goes red when any one is over',
        f.timingNote([12, 12], 60) === '12.0 s + 12.0 s per string, first to last shot · limit 60 s' && /over the 60 s limit/.test(f.timingNote([12, 63], 60))
        && f.timesOver([12, 63], 60) && !f.timesOver([12, 60], 60) && !f.timesOver([99], null) && f.timingNote([], 60) === 'Limit 60 s');

  check('limits read the way people say them: seconds, whole minutes, or minutes and seconds',
        f.fmtLimit(60) === '60 s' && f.fmtLimit(90) === '90 s' && f.fmtLimit(1200) === '20 min' && f.fmtLimit(125) === '2 m 05 s' && f.fmtLimit(190) === '3 m 10 s');
  check('the limit box always shows a unit: whole minutes as "20 min", anything else as seconds, and leaves typed text alone',
        f.limitField(1200) === '20 min' && f.limitField(60) === '60 s' && f.limitField(125) === '125 s' && f.limitField(null) === '' && f.limitField('20m') === '20m'
        && f.limitText(1200) === '20 min' && f.limitText('1:30') === '1:30' && f.limitText('') === '');
  check('a 20 minute stage names its limit in minutes in the timing row', /Stage limit <b>20 min<\/b>/.test(f.timingSpans(f.stringTiming([{ ts: 0 }, { ts: 54200 }]), 1200)));

  // Import screens: the device's own score next to a total for the ticked shots, sighters never counted
  const imp = { face_id: 'NRA_MR1', group_text: '191-5X', shots: SM_SCORES.map((s, i) => ({ score: s, sighter: i < 2 })) };
  const impAll = f.importScore(imp, imp.shots);
  check('import score: SM score and the checked total agree when everything is ticked', impAll.all === '191-5X' && impAll.checked === '191-5X', impAll);
  const impTicked = f.importScore(imp, imp.shots.slice(2, 12));
  check('import score: the checked total follows the ticked shots', impTicked.all === '191-5X' && impTicked.checked === '97-4X', impTicked);
  const impSighters = f.importScore(imp, imp.shots.slice(0, 2));
  check('import score: sighters ticked on their own score nothing', impSighters.all === '191-5X' && impSighters.checked === null, impSighters);
  check('import score: ticking the sighters too does not change the total', f.importScore(imp, imp.shots).checked === f.importScore(imp, imp.shots.slice(2)).checked);
  check('import score: without the device text it is worked out from the shots', f.importScore({ ...imp, group_text: '' }, imp.shots).all === '191-5X');
  check('import score: nothing to show without scores or a session', f.importScore({ face_id: 'NRA_MR1', shots: [{ score: '' }] }, []) === null && f.importScore(null, []) === null);

  // Garmin-only viewer maths: population SD like the Garmin's own summary
  const cs = f.chronoStats([2, 4, 4, 4, 5, 5, 7, 9]);
  check('chronograph stats: avg 5, population SD 2, ES 7', cs.avg === 5 && cs.sd === 2 && cs.es === 7, cs);
  const cs22 = f.chronoStats(GARMIN_FPS.slice(0, 22));
  check('chronograph stats on the real string are sane', cs22.avg > 2600 && cs22.avg < 2620 && cs22.sd > 10 && cs22.sd < 20, cs22);

  // Escaping: text from the database must never reach innerHTML raw
  check('escHtml neutralises tags, quotes and ampersands',
        f.escHtml('<b onclick="x()">Tom\'s & co</b>') === '&lt;b onclick=&quot;x()&quot;&gt;Tom&#39;s &amp; co&lt;/b&gt;', f.escHtml('<b>'));
  // (table and c.key are fixed names from the page itself, not database text)
  const handlerRe = /on(click|change)="[^"]*'\$\{(?!table\}|c\.key\})[^}]*\}/;
  check('no inline handler splices data inside quotes (use data-* instead)', !handlerRe.test(js), (handlerRe.exec(js) || [])[0]);
  // snack() and textContent assignments are safe, so only template strings that become HTML are checked
  const rawRe = /\$\{(item|r|f)\.(name|brand|notes|lot_number|manufacturer|firearm_name)\}/;
  const rawLine = js.split('\n').find((l) => rawRe.test(l) && !/textContent/.test(l));
  check('names, brands and lots are escaped where cards and tables render them', !rawLine, rawLine && rawLine.trim());

  // 2. Scoring: same rules as the server
  const shots = SM_SCORES.map((s, i) => ({ score: s, sighter: i < 2 }));
  check('score of the real string is 191-5X', f.scoreOf(shots, 'NRA_MR1') === '191-5X', f.scoreOf(shots, 'NRA_MR1'));
  check('sighters never count', f.scoreOf([{ score: '10', sighter: true }, { score: '9', sighter: false }], 'NRA_MR1') === '9-0X');
  check('X is worth 6 on F-Class X faces', f.scoreOf([{ score: 'X' }, { score: '5' }], 'IFX600y') === '11-1X');
  check('V counts 5 and is labelled V', f.scoreOf([{ score: 'V' }, { score: '4' }], 'IF600y') === '9-1V');
  check('no scores gives null', f.scoreOf([{ score: '' }], 'NRA_MR1') === null);
  check('a face with no X or V shows just the total (Target Rifle D/F, ISSF C200)',
        f.scoreOf([{ score: '1' }, { score: '1' }, { score: '0' }], 'TRD') === '2' && f.scoreOf([{ score: '10' }, { score: '9' }], 'ISSFC200') === '19');
  check('faces with an X or V keep the 191-5X style', f.scoreOf([{ score: 'X' }, { score: '9' }], 'NRA_MR1') === '19-1X' && f.scoreOf([{ score: 'V' }, { score: '4' }], 'TRD_OLD') === '9-1V');

  // 3. Twist, time and angle helpers
  const tw = (s) => f.parseTwist(s);
  check('twist: 1:10 -> 10', tw('1:10') === '10');
  check('twist: 1-8 -> 8', tw('1-8') === '8');
  check('twist: "1 in 10" -> 10', tw('1 in 10') === '10');
  check('twist: 1:7.5 -> 7.5', tw('1:7.5') === '7.5');
  check('twist: text without a number -> empty', tw('fast') === '' && tw('') === '' && tw(null) === '');
  check('hh:mm:ss to seconds', f.hmsToSec('10:32:44') === 37964 && f.hmsToSec('nope') === null);
  const mil = f.mmToAngular(100, 100, 'mil'), moa = f.mmToAngular(100, 100, 'MOA');
  check('angle unit "mil" (lowercase) really gives mil', Math.abs(mil - 1.094) < 0.002 && Math.abs(f.mmToAngular(100, 100, 'Mil') - mil) < 1e-9, mil);
  check('angle unit MOA', Math.abs(moa - 3.76) < 0.01, moa);
  check('sighters keep the S1 shorthand and "Sighter 1" long form',
    f.shotShort({ label: 'S1', sighter: true }, 0) === 'S1' && f.shotName({ label: 'S1', sighter: true }, 0) === 'Sighter 1');
  check('record shots read "Shot 3"', f.shotName({ label: '3' }, 2) === 'Shot 3' && f.shotShort({ label: '3' }, 2) === '3');
  check('an unlabelled sighter still gets an S', f.shotShort({ sighter: true }, 0) === 'S1');

  // 4. Aligning a chronograph file with a ShotMarker string, on the real session
  const garmin = (n) => ({ shots: GARMIN_TIMES.slice(0, n).map((t, i) => ({ idx: i + 1, time: t, speed_fps: GARMIN_FPS[i], sm_idx: null, unpaired: false })) });
  const sm = (pick) => ({ shots: pick.map((k, j) => ({ idx: j, label: String(j), v_fps: SM_FPS[k], ts: SM_TS[k] })) });
  const all22 = Array.from({ length: 22 }, (_, k) => k);

  f.set(sm(all22), garmin(26));
  let tm = f.pfChronoTimeMatch();
  check('timing: all 22 ShotMarker shots matched', tm && tm.matched === 22, tm && tm.matched);
  check('timing: the 4 shots after the string are left out', tm && tm.outside === 4 && tm.insideUnmatched === 0 && [...tm.plan.outside].join() === '22,23,24,25', tm && [...tm.plan.outside]);
  check('timing: judged strong', tm && tm.strong === true);
  check('timing pairs shot i with shot i', tm && tm.plan.map.slice(0, 22).every((v, i) => v === i));

  const missing = all22.filter((k) => k !== 8 && k !== 15);               // two shots ShotMarker dropped
  f.set(sm(missing), garmin(26));
  tm = f.pfChronoTimeMatch();
  check('timing copes with two shots missing mid-string', tm && tm.matched === 20 && tm.insideUnmatched === 2 && tm.outside === 4 && tm.strong, tm && [tm.matched, tm.insideUnmatched, tm.outside]);

  // Equal counts: shot order is trusted unless timing is convincing and disagrees
  f.set(sm(all22), garmin(22));
  check('equal counts, same order: timing agrees, no warning', !f.pfTimingDisagrees(f.pfChronoTimeMatch()));
  const shifted = { shots: GARMIN_TIMES.slice(4, 26).map((t, i) => ({ idx: i + 1, time: t, speed_fps: GARMIN_FPS[i + 4], sm_idx: null, unpaired: false })) };
  f.set(sm(all22), shifted);
  tm = f.pfChronoTimeMatch();
  check('equal counts, but the Garmin string is shifted by 4: timing disagrees', f.pfTimingDisagrees(tm), tm && [tm.matched, tm.strong]);
  f.set({ shots: sm(all22).shots.map((s) => ({ ...s, ts: null })) }, garmin(22));
  check('equal counts without timestamps: no warning', !f.pfTimingDisagrees(f.pfChronoTimeMatch()));
  check('no timing result: no warning', !f.pfTimingDisagrees(null));

  f.set({ shots: sm(all22).shots.map((s) => ({ ...s, ts: null })) }, garmin(26));
  check('no ShotMarker timestamps: no timing result', f.pfChronoTimeMatch() === null);

  f.set(sm(all22), garmin(26));
  const vel = f.pfChronoBestOffset();
  check('velocity pattern also finds offset 0 on the real data', vel && vel.offset === 0 && Math.abs(vel.r - 0.52) < 0.03, vel);
  const rec = f.pfChronoRecommend(vel, f.pfChronoTimeMatch());
  check('timing is recommended when it is convincing', rec && rec.source === 'timing' && !rec.weak, rec && rec.source);

  const plan = f.pfPlanFromOffset(3);                                   // 26 chronograph shots, 22 ShotMarker shots
  check('start/end plan: shifted pairing and outside shots', plan.map[3] === 0 && plan.map[24] === 21 && plan.map[25] == null && [...plan.outside].join() === '0,1,2,25', [plan.map[3], plan.map[24], [...plan.outside]]);

  // The same pairing on strings passed in, with no import form open (View file uses it this way)
  f.set(null, null);
  tm = f.pfChronoTimeMatch(sm(all22).shots, garmin(26).shots);
  check('timing on strings passed in: same result as the import form', tm && tm.matched === 22 && tm.outside === 4 && tm.strong, tm && [tm.matched, tm.outside]);
  const vel2 = f.pfChronoBestOffset(sm(all22).shots, garmin(26).shots);
  check('velocity pattern on strings passed in finds offset 0', vel2 && vel2.offset === 0, vel2);
  const rec2 = f.pfChronoRecommend(vel2, null, 26, 22);
  check('velocity recommendation plans with the counts passed in', rec2 && rec2.source === 'velocity' && JSON.stringify(rec2.plan.map) === JSON.stringify(f.pfPlanFromOffset(0, 26, 22).map), rec2 && rec2.source);

  // Import sessions: which Garmin session goes with which string, when the clocks differ by a time zone
  const fm = load(['hmsToSec', 'pfChronoTimeMatch', 'pfPlanFromOffset', 'pfChronoBestOffset', 'pfChronoRecommend', 'pearson', 'pfTimingDisagrees',
                   'matchTabsToStrings', 'autoChronoPlan', 'chronoClockOffset', 'splitPointsFromTabs']);
  const hmsToSecT = (t) => { const [h, m, x] = t.split(':').map(Number); return h * 3600 + m * 60 + x; };
  const hms = (sec) => [Math.floor(sec / 3600) % 24, Math.floor(sec / 60) % 60, sec % 60].map((v) => String(v).padStart(2, '0')).join(':');
  const T0 = Date.UTC(2026, 11, 19, 18, 20, 0);                              // 12:20 PM in a UTC-6 time zone
  const mkString = (startSec, gaps) => { let t = startSec; return gaps.map((g, j) => ({ idx: j, v_fps: 2700 + j, ts: T0 + (t += g) * 1000 })); };
  const mkTab = (str, drift, extra = []) => str.map((x) => ({ time: hms(Math.round((x.ts - T0) / 1000) + 12 * 3600 + 20 * 60 + drift), speed_fps: 2800 }))
    .concat(extra.map((t) => ({ time: t, speed_fps: 2800 })));
  const strA = mkString(0, [0, 20, 15, 15, 16]), strB = mkString(300, [0, 36, 24, 34, 13]), strC = mkString(600, [0, 27, 17, 13, 15]);
  const tabs = [mkTab(strC, 1), mkTab(strA, 1), mkTab(strB, 2, ['13:30:00'])];  // listed out of order, a second or two of drift
  const asg = fm.matchTabsToStrings([strA, strB, strC], tabs);
  check('import: each Garmin session goes to its own string across a time zone', JSON.stringify(asg) === '[1,2,0]', asg);
  check('import: a string with no Garmin session gets none', JSON.stringify(fm.matchTabsToStrings([strA, strB], [tabs[1]])) === '[0,-1]');
  check('import: no Garmin sessions, no matches', JSON.stringify(fm.matchTabsToStrings([strA], [])) === '[-1]');
  // One Garmin session left running across all three strings (warm-up shots between them)
  const long = mkTab(strA, 1).concat([{ time: '12:23:00', speed_fps: 2800 }], mkTab(strB, 1), mkTab(strC, 2));
  check('import: one long Garmin session goes to every string it covers', JSON.stringify(fm.matchTabsToStrings([strA, strB, strC], [long])) === '[0,0,0]',
    fm.matchTabsToStrings([strA, strB, strC], [long]));
  const pa = fm.autoChronoPlan(strB, long);
  check('import: each string takes only its own stretch of the long session', pa.plan.map.filter((j) => j != null).length === 5 && pa.plan.outside.size === 11, pa.plan);
  check('import: two strings can\'t both take the same Garmin shots', JSON.stringify(fm.matchTabsToStrings([strA, strA.map((x) => ({ ...x }))], [tabs[1]])) === '[0,-1]');
  // Re-scoring on another face in the page: the same answers as ring_score in app.py (cases worked out by app.py)
  const facesSrc = require('fs').readFileSync(require('path').join(__dirname, '..', 'static', 'faces.js'), 'utf8');
  const rs = new Function(facesSrc + '\n' + ['getFace', 'ringScore', 'hitsPoly', 'rescoreOn'].map(grab).join('\n') + '\nreturn {ringScore, rescoreOn, getFace, SM_FACES};')();
  const RS_CASES = [["NRA_MR1", -209.6, 35.4, "9"], ["NRA_MR1", -104.0, 83.1, "10"], ["NRA_MR1", 100.6, -347.6, "7"], ["NRA_MR1", -389.5, 270.0, "6"], ["NRA_MR1", -192.5, -212.5, "8"], ["NRA_MR1", 396.5, -23.8, "7"], ["NRA_MR1", 269.2, -18.9, "8"], ["NRA_MR1", 111.3, -279.5, "8"], ["NRA_MR1", 107.9, 294.4, "7"], ["NRA_MR1", 18.5, 193.0, "9"], ["NRA_MR1", 137.1, -348.8, "7"], ["NRA_MR1", 206.6, 72.9, "9"], ["NRA_MR1FC", -159.0, -375.2, "6"], ["NRA_MR1FC", 292.4, -21.8, "7"], ["NRA_MR1FC", 175.1, 303.1, "6"], ["NRA_MR1FC", 171.3, 336.9, "6"], ["NRA_MR1FC", -84.0, 240.7, "7"], ["NRA_MR1FC", -44.3, 348.5, "6"], ["NRA_MR1FC", 303.1, -322.0, "6"], ["NRA_MR1FC", -291.2, -226.4, "6"], ["NRA_MR1FC", 372.4, -51.1, "6"], ["NRA_MR1FC", 101.3, -159.2, "8"], ["NRA_MR1FC", 5.8, -91.3, "9"], ["NRA_MR1FC", -119.3, 68.1, "9"], ["NRA_SR3", 67.4, 323.4, "6"], ["NRA_SR3", 145.6, 343.2, "6"], ["NRA_SR3", 285.1, 392.8, "0"], ["NRA_SR3", 137.0, -269.5, "7"], ["NRA_SR3", 288.5, 371.7, "5"], ["NRA_SR3", 323.8, 55.3, "6"], ["NRA_SR3", 171.1, -231.1, "7"], ["NRA_SR3", 265.3, 58.8, "7"], ["NRA_SR3", -172.0, -349.2, "6"], ["NRA_SR3", 283.2, 391.8, "0"], ["NRA_SR3", -329.2, 240.5, "5"], ["NRA_SR3", -71.6, -279.4, "7"], ["TRD", -164.9, 215.0, "0"], ["TRD", 298.2, -364.6, "0"], ["TRD", 91.6, -364.0, "0"], ["TRD", 174.8, -135.2, "1"], ["TRD", 304.7, 384.5, "0"], ["TRD", 4.3, 398.8, "0"], ["TRD", -152.3, -338.4, "0"], ["TRD", 79.8, -374.9, "0"], ["TRD", -242.1, -73.7, "1"], ["TRD", 88.4, -275.0, "0"], ["TRD", -366.1, 294.2, "0"], ["TRD", -148.9, 366.9, "0"], ["TRD_OLD", 317.3, -97.8, "3"], ["TRD_OLD", -31.7, 16.1, "V"], ["TRD_OLD", 115.1, 76.5, "4"], ["TRD_OLD", 47.4, 96.1, "5"], ["TRD_OLD", 352.5, 5.6, "3"], ["TRD_OLD", -55.0, 176.2, "4"], ["TRD_OLD", -209.9, -159.1, "3"], ["TRD_OLD", 382.2, 16.9, "3"], ["TRD_OLD", 38.7, -390.8, "0"], ["TRD_OLD", -67.8, 64.0, "5"], ["TRD_OLD", -384.0, 92.6, "0"], ["TRD_OLD", 105.7, -351.9, "0"]];
  const dv = rs.getFace('NRA_SR@0.5r0.308');
  check('faces: a printed target\'s scaled face has the reduced rings (SR at half size, reduced = SR-1)',
    dv && dv.rings.slice(0, 3).map((r) => (2 * r.r / 25.4).toFixed(2)).join() === '1.35,3.35,6.35' && rs.getFace('NRA_SR@0.5').rings[0].r === 38.1 / 2 &&
    rs.getFace('NRA_SR@x') === null && rs.getFace('NOPE@0.5') === null && rs.getFace('NRA_SR1') === rs.SM_FACES.NRA_SR1, dv && dv.rings[0]);
  const bad = RS_CASES.filter(([f, x, y, want]) => rs.ringScore(x, y, 7.82, rs.SM_FACES[f]) !== want);
  check('re-score: ring scores match the server on rings and shapes', !bad.length, bad.slice(0, 3));
  const rsShots = [{ x_mm: 5, y_mm: 5, bullet_d_mm: 7.82, score: 'X' }];
  check('re-score: the shots keep ShotMarker\'s score and gain the new face\'s', rs.rescoreOn(rsShots, 'NRA_MR1FC', 'NRA_MR1')[0].score === 'X' && rs.rescoreOn(rsShots, 'NRA_MR1FC', 'NRA_MR1')[0].rescore != null);
  check('re-score: nothing to do on the face they came on', rs.rescoreOn(rsShots, 'NRA_MR1', 'NRA_MR1') === rsShots);
  // Printed targets: the face's own distance from its name, and the same printed rings as target_layout in app.py
  const tg = new Function(facesSrc + '\n' + grab('tgtFaceDist') + '\n' + grab('tgtCalc') + '\n' + grab('tgtEquivalent') +
    '\nconst TGT_PAPER={letter:[8.5,11]},TGT_MARGIN=0.4,TGT_TOP=1.45,TGT_BOTTOM=1.0;\nreturn {tgtFaceDist, tgtCalc, tgtEquivalent, SM_FACES};')();
  const fd = (n) => JSON.stringify(tg.tgtFaceDist(n));
  check('target: face distances read from their names',
    fd('SR-1 (100)') === '{"d":100,"u":"yd"}' && fd('C-1 (300m)') === '{"d":300,"u":"m"}' && fd('C-2 (200y)') === '{"d":200,"u":"yd"}' &&
    fd('LR (800-1000)') === '{"d":1000,"u":"yd"}' && fd('FC 600m/700y') === '{"d":600,"u":"m"}' && fd('IBS 600 BR') === '{"d":600,"u":"yd"}' &&
    fd('MR-1 x2/3') === 'null' && fd('ISSF C50') === 'null', [fd('SR-1 (100)'), fd('MR-1 x2/3')]);
  const tc = tg.tgtCalc(tg.SM_FACES.NRA_SR, 100, 'yd', 200, 'yd', true, 0.308, 'letter');
  check('target: SR at 100 yd with the NRA reduction is an SR-1', tc.rings.slice(0, 3).map((r) => (2 * r.r / 25.4).toFixed(2)).join() === '1.35,3.35,6.35' && !tc.error);
  const eqOf = (f, d, fd, nra, cal) => tg.tgtEquivalent(tg.tgtCalc(tg.SM_FACES[f], d, 'yd', fd, 'yd', nra, cal, 'letter').rings);
  check('target: NRA/CMP equivalent matches the server', eqOf('NRA_SR', 100, 200, true, 0.308) === 'SR-1' && eqOf('NRA_MR1', 100, 600, true, 0.308) === 'MR-31' &&
    eqOf('NRA_SR', 100, 200, false, 0.308) === null && eqOf('NRA_SR', 100, 200, true, 0.224) === null, eqOf('NRA_SR', 100, 200, true, 0.308));
  check('target: meters and yards mix', Math.abs(tg.tgtCalc(tg.SM_FACES.NRA_SR, 100, 'm', 200, 'yd', false, 0.308, 'letter').scale - 100 / 182.88) < 1e-9);
  check('target: a black too big for the paper is an error', /doesn't fit/.test(tg.tgtCalc(tg.SM_FACES.NRA_MR1, 600, 'yd', 600, 'yd', true, 0.308, 'letter').error || ''));
  // Load development: one string, a Garmin session per load. The string splits where each session starts.
  const ld = mkString(0, [0, 20, 16, 15, 14, 57, 54, 13, 12, 19, 53, 35, 24, 34, 13, 45, 27, 17, 13, 15]);
  const ldTabs = [ld.slice(15), ld.slice(10, 15), ld.slice(5, 10), ld.slice(0, 5)].map((p) => mkTab(p, 1));   // newest first, like the xlsx
  check('split: a Garmin session per load splits the string at each one', fm.splitPointsFromTabs(ld, ldTabs).join() === '5,10,15', fm.splitPointsFromTabs(ld, ldTabs));
  check('split: one Garmin session suggests no split', fm.splitPointsFromTabs(ld, [mkTab(ld, 1)]).length === 0);
  check('split: sessions from another time of day suggest no split', fm.splitPointsFromTabs(strA, ldTabs.map((t) => t.map((x) => ({ ...x, time: hms(hmsToSecT(x.time) + 7200) })))).length === 0);
  // Upload sessions: what a row saves. Shots left out aren't saved; their chrono shots go too; stats follow
  const um = new Function('let miTabs=[]; const settingsCache={perf_angle:"MOA"}; const SM_FACES={NRA_MR1:{score:[10,"X"]}};\n' +
    ['getFace', 'miShots', 'miSel', 'miChronoFor', 'miStats', 'miDist', 'miUnit', 'miFace', 'miSmUnit', 'mmToAngular', 'scoreOf', 'rescoreOn', 'ringScore', 'hitsPoly',
     'autoChronoPlan', 'hmsToSec', 'pfChronoTimeMatch', 'pfPlanFromOffset', 'pfChronoBestOffset', 'pfChronoRecommend', 'pearson', 'pfTimingDisagrees'].map(grab).join('\n') +
    '\nreturn {miSel, miChronoFor, miStats, setTabs(t){miTabs=t;}};')();
  const upStr = { face_id: 'NRA_MR1', distance: 600, dist_unit: 'y', shots: ld.slice(0, 5).map((x, k) => ({ ...x, label: k < 1 ? 'S1' : String(k), sighter: k < 1, saved: k === 4, score: '10', x_mm: k * 10, y_mm: 0 })) };
  const upRow = { excl: new Set([2]), sighters: false, tab: 0, dist: '', unit: '', face: '' };
  um.setTabs([{ shots: mkTab(ld.slice(0, 5), 1) }]);
  const sel = um.miSel(upStr, upRow);
  check('upload: a row saves its unsaved shots less those left out', sel.map((x) => x.idx).join() === '0,1,3', sel.map((x) => x.idx));
  const ch = um.miChronoFor(upStr, upRow);
  check('upload: the chrono shot paired with a left-out shot is left out too', ch.length === 3 && !ch.some((c) => c.sm_idx === 2), ch.map((c) => c.sm_idx));
  const st = um.miStats(upStr, upRow);
  check('upload: stats count record shots only (sighters kept but not counted)', st.n === 2 && st.score === '20-0X', st);
  const partRow = { ...upRow, sighters: true }, partStr = { ...upStr, part: 1 };
  check('upload: a split part can count its sighters as record shots', um.miSel(partStr, partRow).every((x) => !x.sighter) && um.miStats(partStr, partRow).n === 3);

  // Compare → Load development: rows in charge order, steps between neighbors, vertical center
  const ldm = new Function('let cmpLdX="charge"; const CMP_COLORS=["a","b","c","d"];\n' + ['cmpLoadDevRows', 'mmToAngular'].map(grab).join('\n') +
    '\nreturn {rows:cmpLoadDevRows, setX(x){cmpLdX=x;}};')();
  const ldSess = [2714, 2843, 2737].map((v, i) => ({ id: i, lot_number: 'L' + i, distance: 600, distance_unit: 'yd', group_unit: 'MOA', muzzle_avg_velocity: v, muzzle_std_dev: 10, group_size: 1 }));
  const ldLoads = [{ powder_weight: 41.0 }, { powder_weight: 41.6 }, { powder_weight: 41.3 }];
  const ldShots = [[{ y_mm: 159.6 }, { y_mm: 159.6 }], [{ y_mm: -159.6 }], [{ y_mm: 0, sighter: true }, { y_mm: 0 }]];
  const r1 = ldm.rows(ldSess, ldLoads, ldShots);
  check('load dev: rows go in charge order', r1.byCharge && r1.rows.map((r) => r.name).join() === 'L0,L2,L1', r1.rows.map((r) => r.name));
  check('load dev: each step is the change from the load before', r1.rows.map((r) => r.step).join() === ',23,106', r1.rows.map((r) => r.step));
  check('load dev: vertical center in MOA from the record shots', Math.abs(r1.rows[0].y - 1) < 0.01 && Math.abs(r1.rows[2].y + 1) < 0.01, r1.rows.map((r) => r.y));
  const r2 = ldm.rows(ldSess, [{ powder_weight: 41 }, {}, { powder_weight: 41.3 }], ldShots);
  check('load dev: a missing charge falls back to load order', !r2.allCharges && !r2.byCharge && r2.rows.map((r) => r.name).join() === 'L0,L1,L2');

  const ap = fm.autoChronoPlan(strB, tabs[2]);
  check('import: a stray shot after the string is left out without asking', ap.plan.outside.has(5) && ap.plan.map.slice(0, 5).join() === '0,1,2,3,4' && ap.how === 'timing', ap);

  // Help: the manual's Markdown, read by the page's own small reader
  const md = load(['escHtml', 'mdSlug', 'mdToHtml']);
  const h = md.mdToHtml([
    '# Title', '', '## 1. Getting around', '', 'A **bold** `code` [here](#1-getting-around) and [readme](../README.md).', '',
    '1. First', '   - nested a', '   - nested b', '2. Second', '', '> **Note.** a quote', '', '---',
    '<img src="images/loads.png" alt="Loads" width="300">', '<img src="https://evil.example/x.png" alt="x">', '<script>alert(1)</script>',
  ].join('\n'));
  check('help: headings get GitHub-style ids', h.includes('<h2 id="1-getting-around">1. Getting around</h2>') && h.includes('<h1 id="title">'), h);
  check('help: bold, code and links', h.includes('<strong>bold</strong>') && h.includes('<code>code</code>') && h.includes('<a href="#1-getting-around">here</a>')
    && h.includes('href="https://github.com/cody0303/reloading-app/blob/main/README.md" target="_blank"'), h);
  check('help: a numbered list with a list inside an item', /<ol>\n<li>First\n<ul>\n<li>nested a\n<\/li>\n<li>nested b\n<\/li><\/ul>\n<\/li>\n<li>Second\n<\/li><\/ol>/.test(h), h);
  check('help: a > note and a rule', h.includes('<blockquote><p><strong>Note.</strong> a quote</p></blockquote>') && h.includes('<hr>'));
  check('help: screenshots load from the app, other images and HTML do not', h.includes('<img src="/docs/images/loads.png" alt="Loads"') && !h.includes('evil.example') && !h.includes('<script>') && h.includes('&lt;script&gt;'), h);

  // 5. Matches: totals, session suggestions, automatic linking, personal bests
  const mt = load(['parseXCount', 'matchTotals', 'dayNum', 'sameDist', 'sessionSuggestions', 'autoAssignSessions', 'stageKey', 'stageRank', 'fmtScore', 'computeRecords', 'lifeStatus', 'fmtN',
                   'sessionMatchScore', 'sessionScoreText', 'shotScoreLabel']);
  // Re-scored sessions: ShotMarker's score stays, the re-score is shown beside it and used for matches
  const dev = { score_total: 191, score_text: '191-5X', use_score: 1 };
  check('a match stage takes ShotMarker\'s score when there is no re-score', JSON.stringify(mt.sessionMatchScore(dev)) === '{"score":191,"x":5}');
  check('a match stage takes the re-score when the face was changed',
        JSON.stringify(mt.sessionMatchScore({ ...dev, rescore_total: 188, rescore_text: '188-4X' })) === '{"score":188,"x":4}');
  check('the re-score is used even when ShotMarker\'s score was switched off',
        mt.sessionMatchScore({ ...dev, use_score: 0, rescore_total: 188, rescore_text: '188-4X' }).score === 188);
  check('a switched-off score with no re-score gives nothing to copy', mt.sessionMatchScore({ ...dev, use_score: 0 }) === null && mt.sessionMatchScore({}) === null);
  check('session pickers mark a re-score only when it differs',
        mt.sessionScoreText({ ...dev, rescore_text: '188-4X' }) === '188-4X (re-scored)' && mt.sessionScoreText({ ...dev, rescore_text: '191-5X' }) === '191-5X'
        && mt.sessionScoreText(dev) === '191-5X' && mt.sessionScoreText({}) === '');
  check('a shot shows ShotMarker\'s score, then the re-score after an arrow when it differs',
        mt.shotScoreLabel('10', '9', true) === '10 → 9' && mt.shotScoreLabel('X', '10', true) === 'X → 10'
        && mt.shotScoreLabel('10', '10', true) === '10' && mt.shotScoreLabel('10', null, true) === '10' && mt.shotScoreLabel('10', '', true) === '10');
  check('with the score switched off a shot shows only its re-score',
        mt.shotScoreLabel('10', '9', false) === '9' && mt.shotScoreLabel('10', null, false) === '' && mt.shotScoreLabel('', null, true) === '');
  check('barrel life: under 80% is fine, 80% warns, 100% and over is an error',
        mt.lifeStatus(1000, 3000).level === '' && mt.lifeStatus(2400, 3000).level === 'warn' && mt.lifeStatus(2999, 3000).level === 'warn'
        && mt.lifeStatus(3000, 3000).level === 'err' && mt.lifeStatus(3500, 3000).level === 'err');
  check('barrel life: the percentage used', Math.abs(mt.lifeStatus(750, 3000).pct - 25) < 1e-9);
  check('barrel life: with no expected life there is nothing to warn about', mt.lifeStatus(9999, null).pct === null && mt.lifeStatus(9999, 0).level === '');
  check('round counts get thousands separators', mt.fmtN(1234) === '1,234' && mt.fmtN(0) === '0' && mt.fmtN(null) === '0');
  check('scores read like ShotMarker: 95 points and 3 X is 95-3X', mt.fmtScore(95, 3) === '95-3X' && mt.fmtScore(194, 12) === '194-12X');
  check('a missing or empty X count reads 0X', mt.fmtScore(88, null) === '88-0X' && mt.fmtScore(88, '') === '88-0X' && mt.fmtScore(88, 0) === '88-0X');
  check('X count read from a ShotMarker score', mt.parseXCount('191-5X') === 5 && mt.parseXCount('37-1V') === 1 && mt.parseXCount('95-0X') === 0);
  check('X count: anything else gives null', mt.parseXCount('') === null && mt.parseXCount(null) === null && mt.parseXCount('95') === null && mt.parseXCount('abc') === null);
  const part = mt.matchTotals({ stages: [{ shots: 10, score: 95, x_count: 3 }, { shots: 10, score: '', x_count: '' }, { shots: 20, score: 188, x_count: 6 }] });
  check('match totals only count scored stages', part.score === 283 && part.max === 300 && part.x === 9 && part.scored === 2 && !part.complete && Math.abs(part.pct - 94.333) < 0.01, part);
  const full = mt.matchTotals({ stages: [{ shots: 10, score: 0, x_count: 0 }, { shots: 20, score: 200, x_count: 20 }] });
  check('a zero score still counts as scored', full.complete && full.score === 200 && full.max === 300 && full.x === 20, full);
  check('an empty match has no percent', mt.matchTotals({ stages: [] }).pct === null && !mt.matchTotals({ stages: [] }).complete);

  const sess = [
    { id: 1, date: '2026-09-05', distance: 200, distance_unit: 'yd' },
    { id: 2, date: '2026-09-05', distance: 600, distance_unit: 'yd' },
    { id: 3, date: '2026-09-06', distance: 600, distance_unit: 'yd' },
    { id: 4, date: '2026-08-01', distance: 600, distance_unit: 'yd' },
    { id: 5, date: '2026-09-05', distance: 600, distance_unit: 'yd' },
  ];
  const sg = mt.sessionSuggestions(sess, '2026-09-05', new Set([5]), { distance: 600, distance_unit: 'yd' });
  check('suggestions: within a day of the match, same distance first, taken sessions left out',
        sg.suggested.map((p) => p.id).join() === '2,1,3' && sg.other.map((p) => p.id).join() === '4', [sg.suggested.map((p) => p.id), sg.other.map((p) => p.id)]);
  check('suggestions: no match date means no suggestions', mt.sessionSuggestions(sess, '', new Set()).suggested.length === 0);
  const stg = (d, u) => ({ distance: d, distance_unit: u || 'yd', performance_id: null });
  const nmcAssign = mt.autoAssignSessions([stg(200), stg(200), stg(300), stg(600)], [
    { id: 11, date: '2026-09-05', distance: 600, distance_unit: 'yd' }, { id: 12, date: '2026-09-05', distance: 200, distance_unit: 'yd' },
    { id: 13, date: '2026-09-05', distance: 300, distance_unit: 'yd' }, { id: 14, date: '2026-09-05', distance: 200, distance_unit: 'yd' }], new Set());
  check('auto-link pairs each stage with a session at its own distance, earliest first', nmcAssign.join() === '12,14,13,11', nmcAssign);
  const three = mt.autoAssignSessions([stg(600), stg(600), stg(600)], [
    { id: 22, date: '2026-09-05', distance: 600, distance_unit: 'yd' }, { id: 21, date: '2026-09-05', distance: 600, distance_unit: 'yd' }], new Set());
  check('auto-link leaves a stage empty when no session fits', three.join() === '21,22,' && three[2] === null, three);
  const keep = mt.autoAssignSessions([{ ...stg(600), performance_id: 21 }, stg(600)], [
    { id: 21, date: '2026-09-05', distance: 600, distance_unit: 'yd' }, { id: 22, date: '2026-09-05', distance: 600, distance_unit: 'yd' }], new Set());
  check('auto-link keeps existing links and does not reuse them', keep.join() === '21,22', keep);
  check('auto-link skips sessions already in another match', mt.autoAssignSessions([stg(600)], [{ id: 31, date: '2026-09-05', distance: 600, distance_unit: 'yd' }], new Set([31]))[0] === null);

  const stage = (name, d, shots, score, x) => ({ name, distance: d, distance_unit: 'yd', shots, score, x_count: x });
  const mk = (id, date, course, stages) => ({ id, name: 'M' + id, date, course_name: course, stages });
  const recs = mt.computeRecords([
    mk(1, '2026-06-01', 'National Match Course', [stage('SFS', 200, 10, 90, 2), stage('SFP', 600, 20, 180, 5)]),
    mk(2, '2026-07-01', 'National Match Course', [stage('SFS', 200, 10, 95, 3), stage('SFP', 600, 20, 188, 6)]),
    mk(3, '2026-08-01', 'President\'s Rifle Course', [stage('SFP', 600, 10, 99, 4), stage('SFS', 200, 10, 95, 5)]),
    mk(4, '2026-08-15', 'National Match Course', [stage('SFS', 200, 10, 70, 0), stage('SFP', 600, 20, '', '')]),
  ]);
  const byKey = (n, d, sh) => recs.stages.find((s) => s.name === n && s.distance === d && s.shots === sh);
  check('stage records: best score keeps its match', byKey('SFS', 200, 10).best.score === 95 && byKey('SFS', 200, 10).best.x === 5 && byKey('SFS', 200, 10).best.matchName === 'M3', byKey('SFS', 200, 10));
  check('stage records: equal scores are split by X count', byKey('SFS', 200, 10).best.x === 5);
  check('stage records: 20-shot and 10-shot 600 yd stages are kept apart', byKey('SFP', 600, 20).count === 2 && byKey('SFP', 600, 10).count === 1);
  check('stage records: average, last and series', Math.abs(byKey('SFP', 600, 20).avg - 184) < 1e-9 && byKey('SFP', 600, 20).last.score === 188 && byKey('SFP', 600, 20).series.length === 2);
  check('stage records: unscored stages are ignored', byKey('SFS', 200, 10).count === 4 && recs.stages.every((s) => s.count > 0));
  const linked = mt.computeRecords([
    mk(1, '2026-06-01', 'NMC', [{ ...stage('SFP', 600, 20, 180, 5), performance_id: 41 }]),
    mk(2, '2026-07-01', 'NMC', [{ ...stage('SFP', 600, 20, 185, 5), performance_id: null }]),   // typed in by hand
  ]).stages[0];
  check('stage records remember the session a best came from', linked.best.score === 185 && linked.best.pid === null && linked.series.length === 2);
  check('a best that came from a saved session carries its id', mt.computeRecords([mk(1, '2026-06-01', 'NMC', [{ ...stage('SFP', 600, 20, 190, 6), performance_id: 41 }])]).stages[0].best.pid === 41);
  const firing = mt.computeRecords([mk(1, '2026-06-01', 'NMC', [
    stage('Slow Fire Prone', 600, 20, 180, 5), stage('Rapid Fire Prone', 300, 10, 95, 2), stage('Rapid Fire Sitting', 200, 10, 94, 2),
    stage('Slow Fire Standing', 200, 10, 90, 1), stage('Slow Fire Prone', 300, 10, 96, 3)])]).stages.map((s) => s.distance + ' ' + s.name);
  check('stage records: shortest distance first, then firing order (standing, sitting, rapid, slow)',
        firing.join('|') === '200 Slow Fire Standing|200 Rapid Fire Sitting|300 Rapid Fire Prone|300 Slow Fire Prone|600 Slow Fire Prone', firing);
  check('stage rank: unknown stage names go last', mt.stageRank('Offhand') === 4 && mt.stageRank('Standing') === 0 && mt.stageRank('Kneeling') === 1);
  const nm = recs.courses.find((c) => c.name === 'National Match Course');
  check('course records: only fully scored matches count', nm.count === 2 && nm.best.matchName === 'M2' && Math.abs(nm.best.pct - 94.333) < 0.01, nm);
  check('course records: average and best X', Math.abs(nm.avgPct - ((270 / 300 * 100) + (283 / 300 * 100)) / 2) < 1e-9 && nm.avgX === 8, nm);

  // 6. Linking sessions fills in the match form (the page's globals and form fields are stood in for)
  const field = (v) => ({ value: v || '' });
  const sync = (stages, perf, date, gun) => {
    const fields = { 'mg-date': field(date), 'mg-firearm': field(gun) }, warns = [];
    new Function('matchStages', 'allPerf', 'document', 'snack', grab('mgSyncFromSessions') + '\nmgSyncFromSessions();')(
      stages, perf, { getElementById: (id) => fields[id] }, (msg, type) => warns.push(type));
    return { date: fields['mg-date'].value, gun: fields['mg-firearm'].value, warns };
  };
  const mgSess = (id, date, gun) => ({ id, date, firearm_id: gun });
  const link = (...ids) => ids.map((id) => ({ performance_id: id }));
  let sy = sync(link(1), [mgSess(1, '2026-09-05', 7)], '', '');
  check('linking a session fills the match date and rifle', sy.date === '2026-09-05' && sy.gun === '7' && !sy.warns.length, sy);
  check('several sessions: the match takes the earliest date', sync(link(1, 2), [mgSess(1, '2026-09-06', 7), mgSess(2, '2026-09-05', 7)], '', '').date === '2026-09-05');
  sy = sync(link(1), [mgSess(1, '2026-09-05', 7)], '2026-08-01', '3');
  check('a date and rifle already on the match are kept', sy.date === '2026-08-01' && sy.gun === '3', sy);
  sy = sync(link(1, 2), [mgSess(1, '2026-09-05', 7), mgSess(2, '2026-09-05', 8)], '', '');
  check('sessions fired with different rifles leave the rifle empty and warn', sy.gun === '' && sy.warns.join() === 'warn', sy);
  sy = sync([{ performance_id: null }, { performance_id: 99 }], [mgSess(1, '2026-09-05', 7)], '', '');
  check('stages with no session, or a session that is not loaded, change nothing', sy.date === '' && sy.gun === '' && !sy.warns.length, sy);

  // Sessions already used elsewhere are not offered again
  const tk = (except, editId, matches, stages) => new Function('allMatches', 'matchEditId', 'matchStages',
    grab('takenSessionIds') + '\nreturn takenSessionIds(' + except + ');')(matches, editId, stages);
  const others = [{ id: 1, stages: link(11, 12) }, { id: 2, stages: link(21) }];
  check('sessions in other matches are taken', [...tk(-1, 2, others, [])].sort().join() === '11,12');
  check('the match being edited is read from the form, not its saved copy', [...tk(-1, 1, others, link(31))].sort().join() === '21,31');
  check('the stage being picked for does not block its own session', [...tk(0, 2, others, link(31, 32))].sort().join() === '11,12,32');

  return { log, passed, failed, total: passed + failed };
}

if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const fs = require('fs'), path = require('path');
  const html = fs.readFileSync(path.join(__dirname, '..', 'static', 'index.html'), 'utf8');
  const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
  if (!scripts.length) { console.error('could not find any inline script in static/index.html'); process.exit(1); }
  const res = runTests(scripts);
  // Two elements with one id: getElementById finds only the first, so the other silently stops working (the lands
  // form's COAL box once shared "ld-coal" with a label setting button and never cleared). Ids that appear twice in
  // alternative templates, only one of which is ever on the page, are listed.
  const alt = new Set(['cmp-canvas-ov', 'sm-file-input']);
  const ids = [...html.matchAll(/ id="([\w-]+)"/g)].map((m) => m[1]);
  const dup = [...new Set(ids.filter((id, i) => ids.indexOf(id) !== i && !alt.has(id)))];
  res.total++; if (dup.length) { res.failed++; res.log.push('FAIL no id is used twice ' + dup.join(', ')); } else { res.passed++; res.log.push('PASS no id is used twice'); }
  // Two functions with one name: the later silently replaces the earlier (the string arrows once called the shot arrows)
  const fns = [...html.matchAll(/^(?:async )?function (\w+)\(/gm)].map((m) => m[1]);
  const twice = [...new Set(fns.filter((f, i) => fns.indexOf(f) !== i))];
  res.total++; if (twice.length) { res.failed++; res.log.push('FAIL no function is defined twice ' + twice.join(', ')); } else { res.passed++; res.log.push('PASS no function is defined twice'); }
  res.log.forEach((l) => console.log(l));
  console.log('\n' + res.passed + '/' + res.total + ' passed');
  process.exit(res.failed ? 1 : 0);
}
