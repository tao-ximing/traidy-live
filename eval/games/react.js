(K => { const { Game, T, B, O } = K;   // GPT's task: 36 targets, faster every 20 seconds, some turn red
class React_ extends Game {
  constructor(s) { super(s); this.name = 'Green only'; this.len = 60; this.rules = ['Click a green circle as soon as it appears. Never click a red one.', 'A green circle can turn red while you are aiming: then leave it alone.', 'A click on the empty board counts as a mistake as well. It gets faster after 20 and after 40 seconds.', 'Pass: at least 18 of 36 hits and at most 3 mistakes.']; this.hits = this.bad = 0; this.i = -1; this.ok = {}; this.free = o => o.id == 'map' ? [this.int(0, 1280), this.int(60, 720)] : o.id; this.pos = [...Array(36)].map(() => [this.int(80, 1200), this.int(130, 650)]) }
  now() { const i = Math.floor(this.t * 3 / 5), left = this.t - i * 5 / 3; return i < 36 ? { i, green: left < [1.48, .96, .52][Math.min(i / 12 | 0, 2)] } : null }
  tick() { this.score = this.hits; if (this.t >= this.len) this.end(this.hits >= 18 && this.bad <= 3, `${this.hits} of 36 hit, ${this.bad} mistakes`) }
  view() { const n = this.now(), r = [B('map', 0, 50, 1280, 670, '', () => { this.bad++; this.note('miss') }, '#f3f5f8'), T(640, 26, `Hits ${this.hits}    Mistakes ${this.bad}    ${Math.ceil(this.len - this.t)} s left`, 22)]; if (n && !this.ok[n.i]) r.push(O('dot', ...this.pos[n.i], 46, '', () => { if (n.green) { this.ok[n.i] = 1; this.hits++; this.note('hit') } else { this.bad++; this.note('red') } }, n.green ? '#00b465' : '#e43449')); return r }
}
React_.good = g => { const n = g.now(); return n && n.green && !g.ok[n.i] ? 'dot' : null };
K.react = React_; if (typeof module !== 'undefined') module.exports = React_ })(typeof Kit !== 'undefined' ? Kit : require('./kit.js'));
