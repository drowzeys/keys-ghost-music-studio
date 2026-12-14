"""Shared helpers for the tutorial: a browser on the real app, highlight boxes, captions, screenshots, waiting on the app."""
import asyncio, glob, json, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MEDIA = ROOT / "docs" / "tutorial" / "media"
BASE = "http://127.0.0.1:8790"
EXE = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-1255/*/chrome-headless-shell")))[-1]
STATE = ROOT / "data" / "tutorial" / "state.json"

HL_JS = """([sel, label, pad]) => {
  document.querySelectorAll('.tut-hl').forEach(e => e.remove());
  if (!sel) return false;
  const el = typeof sel === 'string' ? document.querySelector(sel) : null;
  if (!el) return false;
  el.scrollIntoView({block: 'center', inline: 'nearest'});
  const r = el.getBoundingClientRect();
  const box = document.createElement('div'); box.className = 'tut-hl';
  Object.assign(box.style, {position: 'fixed', left: (r.left - pad) + 'px', top: (r.top - pad) + 'px', width: (r.width + 2 * pad) + 'px',
    height: (r.height + 2 * pad) + 'px', border: '3px solid #ffd27a', borderRadius: '12px', boxShadow: '0 0 0 4000px rgba(0,0,0,.35), 0 0 18px #ffd27a',
    zIndex: 99999, pointerEvents: 'none'});
  const host = el.closest("dialog[open]") || document.body; host.append(box);
  if (label) {
    const tag = document.createElement('div'); tag.className = 'tut-hl'; tag.textContent = label;
    const below = r.bottom + 54 < innerHeight;
    const above = r.top - pad - 60 > 0;
    const ty = below ? r.bottom + pad + 10 : above ? r.top - pad - 60 : Math.max(8, r.top) + 12;
    Object.assign(tag.style, {position: 'fixed', left: Math.max(8, Math.min(innerWidth - 300, r.left + (below || above ? 0 : 12))) + 'px', top: ty + 'px',
      background: '#ffd27a', color: '#1b1035', font: '600 15px -apple-system, Segoe UI, sans-serif', padding: '7px 12px', borderRadius: '10px',
      maxWidth: '290px', zIndex: 99999, pointerEvents: 'none', boxShadow: '0 4px 14px rgba(0,0,0,.5)'});
    host.append(tag);
  }
  return true;
}"""

CAPTION_JS = """([title, text]) => {
  let c = document.getElementById('tut-cap');
  if (!c) { c = document.createElement('div'); c.id = 'tut-cap'; document.body.append(c);
    Object.assign(c.style, {position: 'fixed', left: '50%', bottom: '18px', transform: 'translateX(-50%)', maxWidth: '86vw', zIndex: 100000,
      background: 'rgba(12,14,23,.92)', border: '1px solid #9b7bff', borderRadius: '14px', padding: '10px 18px', color: '#e9e6f5',
      font: '17px -apple-system, Segoe UI, sans-serif', textAlign: 'center', boxShadow: '0 6px 24px rgba(0,0,0,.6)', pointerEvents: 'none'}); }
  const dl = [...document.querySelectorAll('dialog[open]')].pop();  // an open dialog is in the top layer, above any z-index
  const host = dl || document.body; if (c.parentNode !== host) host.append(c);
  if (!title && !text) { c.style.display = 'none'; return; }
  c.style.display = 'block';
  c.innerHTML = (title ? '<div style="color:#5cf0ff;font:600 13px ui-monospace,monospace;letter-spacing:.08em;text-transform:uppercase;margin-bottom:3px">' + title + '</div>' : '') + text;
}"""


async def hl(pg, sel, label=None, pad=6):
    ok = await pg.evaluate(HL_JS, [sel, label, pad])
    await pg.wait_for_timeout(250)
    return ok


DEMO_JS = r"""() => {
  // only the tutorial's own demo material on screen: other projects and pictures on this machine stay out of it
  const ok = (t) => /lighthouse|whistles from the tower|signals at dusk|tutorial theme|warm marimba|music box/i.test(t || '');
  document.querySelectorAll('#recent > *, #gallery .tile, #useSong option, #jamList .card, #jamSend option').forEach((e) => {
    const t = e.matches('#jamList .card') ? (e.querySelector('h4') || e).textContent : e.textContent;
    if (!ok(t) && !ok(e.querySelector && e.querySelector('img') && e.querySelector('img').alt)) {
      if (e.tagName === 'OPTION') e.remove(); else e.style.display = 'none';
    }
  });
}"""


async def demo_only(pg):
    await pg.evaluate(DEMO_JS)


async def shot(pg, name, sel=None, label=None, pad=6, full=False):
    await demo_only(pg)
    await pg.wait_for_timeout(150)
    if sel:
        if not await hl(pg, sel, label, pad):
            print("  (highlight target missing:", sel, ")")
    await pg.screenshot(path=str(MEDIA / f"{name}.png"), full_page=full)
    await pg.evaluate(HL_JS, [None, None, 0])
    print("shot", name)


async def caption(pg, title, text, hold=0):
    await pg.evaluate(CAPTION_JS, [title, text])
    if hold:
        await pg.wait_for_timeout(int(hold * 1000))


async def api(pg, path, body=None):
    if body is None:
        return await pg.evaluate("(p) => fetch(p).then(r => r.json())", path)
    return await pg.evaluate("([p, b]) => fetch(p, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}).then(r => r.json())", [path, body])


async def ghost_says(pg, pattern, timeout=600):
    await pg.wait_for_function(
        "(p) => { const l = [...document.querySelectorAll('#lines .line.ghost .bubble')].pop(); return l && new RegExp(p, 'i').test(l.textContent); }",
        arg=pattern, timeout=timeout * 1000)


async def action_btn(pg, label):
    sel = f"#lines .line.ghost:not(.old) .acts button:text-matches('^{label}', 'i')"
    await pg.wait_for_selector(sel, timeout=600_000)
    return sel


async def wait_nodes(pg, pid, cond, timeout=1800):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = await api(pg, f"/api/projects/{pid}")
        got = cond(v)
        if got:
            return v, got
        await asyncio.sleep(4)
    raise TimeoutError("waited too long")


def load_state():
    return json.loads(STATE.read_text()) if STATE.is_file() else {}


def save_state(**kw):
    s = load_state(); s.update(kw); STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(s, indent=1))
