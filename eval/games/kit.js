// A game is plain logic: tick(dt), view() -> things on a 1280x720 sheet, some with f(x,y,button,ux,uy). The page draws view()
// and passes real mouse and keys; play.js runs the same logic without a screen, thousands of times faster, with bots.
const Kit = (() => {
  class Game {
    constructor(seed) { this.seed = seed; let a = seed * 7919 + 13; this.rnd = () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296 };
      this.t = 0; this.started = false; this.over = false; this.win = false; this.score = 0; this.why = ''; this.log = []; this.clicks = 0 }
    int(a, b) { return a + Math.floor(this.rnd() * (b - a + 1)) }
    pick(l) { return l[Math.floor(this.rnd() * l.length)] }
    mix(l) { l = [...l]; for (let i = l.length - 1; i > 0; i--) { const j = Math.floor(this.rnd() * (i + 1)); [l[i], l[j]] = [l[j], l[i]] } return l }
    note(x) { this.log.push([+this.t.toFixed(1), x]) }
    end(win, why) { if (this.over) return; this.over = true; this.win = !!win; this.why = why; this.note('END ' + why) }
    step(dt) { if (this.started && !this.over) { this.t += dt; this.tick(dt) } }
    all() {
      if (!this.started) return [T(640, 60, this.name, 34, '#123'), ...this.rules.map((r, i) => T(120, 130 + i * 34, r, 20, '#234', 'left')), B('start', 540, 630, 200, 56, 'Start', () => { this.started = true; this.note('start') }, '#2c8f5a', '#fff', 24)];
      if (this.over) return [T(640, 240, this.name + ' is over', 34, '#123'), T(640, 320, this.why, 24, '#234'), T(640, 380, 'Result: ' + Math.round(this.score), 24, '#234')];
      return this.view() }
    down(x, y, button = 0, ux = x, uy = y) { this.clicks++; const l = this.all(); for (let i = l.length - 1; i >= 0; i--) { const o = l[i]; if (o.f && x >= o.x && x <= o.x + o.w && y >= o.y && y <= o.y + o.h) { o.f(x, y, button, ux, uy); return o.id } } return null }
    press(id, button = 0) { const o = this.all().find(o => o.id === id && o.f); if (!o) return false; this.down(o.x + o.w / 2, o.y + o.h / 2, button); return true }
    result() { return { started: this.started, over: this.over, win: this.win, score: this.score, why: this.why, t: this.t, clicks: this.clicks, log: this.log } }
    tick() {} key() {}
  }
  const T = (x, y, t, s = 18, c = '#123', a = 'center') => ({ x, y, t, s, c, a, w: 0, h: 0 });
  const B = (id, x, y, w, h, t, f, bg = '#e4ebf5', c = '#123', s = 18, o = {}) => ({ id, x, y, w, h, t, f, bg, c, s, a: 'center', ...o });
  const O = (id, x, y, r, t, f, bg, c = '#fff', s = 14, o = {}) => ({ id, x: x - r, y: y - r, w: 2 * r, h: 2 * r, round: 1, t, f, bg, c, s, a: 'center', ...o });
  const L = (x1, y1, x2, y2, c = '#789', w = 2) => ({ line: [x1, y1, x2, y2], c, lw: w });
  function mount(g) {
    const cv = document.createElement('canvas'), k = cv.getContext('2d'); document.body.style.cssText = 'margin:0;background:#dde3ea;overflow:hidden'; document.body.append(cv); document.title = g.name; window.G = g; let z = 1, d = null, m = [0, 0], last = performance.now();
    const fit = () => { z = Math.min(innerWidth / 1280, innerHeight / 720); cv.width = 1280 * z * devicePixelRatio; cv.height = 720 * z * devicePixelRatio; cv.style.cssText = `display:block;margin:0 auto;width:${1280 * z}px;height:${720 * z}px` }; addEventListener('resize', fit); fit();
    const at = e => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) / z, (e.clientY - r.top) / z] };
    cv.onmousedown = e => { d = [...at(e), e.button]; e.preventDefault() }; addEventListener('mouseup', e => { if (d) { g.down(d[0], d[1], d[2], ...at(e)); d = null } }); addEventListener('mousemove', e => { m = at(e) }); addEventListener('contextmenu', e => e.preventDefault());
    addEventListener('keydown', e => { if (g.started && !g.over && !e.ctrlKey && !e.altKey) g.key(e.key.toLowerCase(), ...m) });
    const draw = () => { const n = performance.now(); let dt = (n - last) / 1000; last = n; while (dt > 0) { g.step(Math.min(.05, dt)); dt -= .05 }
      k.setTransform(z * devicePixelRatio, 0, 0, z * devicePixelRatio, 0, 0); k.fillStyle = '#f7f9fc'; k.fillRect(0, 0, 1280, 720);
      for (const o of g.all()) {
        if (o.line) { k.strokeStyle = o.c; k.lineWidth = o.lw; k.beginPath(); k.moveTo(o.line[0], o.line[1]); k.lineTo(o.line[2], o.line[3]); k.stroke(); continue }
        if (o.bg) { k.fillStyle = o.bg; k.strokeStyle = o.edge || '#8797a8'; k.lineWidth = o.ew || 1; k.beginPath(); o.round ? k.arc(o.x + o.w / 2, o.y + o.h / 2, o.w / 2, 0, 7) : k.roundRect(o.x, o.y, o.w, o.h, 6); k.fill(); if (o.edge !== 'none') k.stroke() }
        if (o.t != null && o.t !== '') { k.fillStyle = o.c; k.font = `${o.s}px "Segoe UI",sans-serif`; k.textAlign = o.a; k.textBaseline = 'middle'; const ls = String(o.t).split('\n'), x = o.a == 'left' ? o.x + (o.w ? 8 : 0) : o.x + o.w / 2; ls.forEach((t, i) => k.fillText(t, x, o.y + o.h / 2 + (i - (ls.length - 1) / 2) * o.s * 1.3)) } }
      requestAnimationFrame(draw) }; draw() }
  return { Game, T, B, O, L, mount } })();
if (typeof module !== 'undefined') module.exports = Kit;
