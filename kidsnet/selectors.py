"""Pick real browser controls without activating them."""

PICKER = r"""kind => {
  window.__kidsPick = null;
  const esc = CSS.escape;
  const css = el => {
    const parts = [];
    while (el && el.nodeType === 1) {
      if (el.id && !/\d{5,}/.test(el.id)) {
        const s = '#' + esc(el.id);
        if (document.querySelectorAll(s).length === 1) {
          parts.unshift(s); break;
        }
      }
      let s = el.tagName.toLowerCase();
      const peers = el.parentElement ? [...el.parentElement.children]
        .filter(x => x.tagName === el.tagName) : [el];
      if (peers.length > 1) s += ':nth-of-type(' + (peers.indexOf(el)+1) + ')';
      parts.unshift(s); el = el.parentElement;
    }
    return parts.join(' > ');
  };
  const banner = document.createElement('div');
  banner.textContent = 'SETUP: click the requested ' + kind + '. This click will NOT activate it. Escape cancels.';
  banner.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483647;background:#174d80;color:white;padding:12px;font:16px sans-serif;pointer-events:none';
  document.body.append(banner);
  function finish(result) {
    window.__kidsPick = result; banner.remove();
    document.removeEventListener('pointerdown', choose, true);
    document.removeEventListener('keydown', cancel, true);
  }
  function cancel(e) { if(e.key === 'Escape') finish({error:'Cancelled'}); }
  function choose(e) {
    e.preventDefault(); e.stopImmediatePropagation();
    // pointerdown also reaches disabled Save buttons. Swallow the subsequent
    // click so teaching an enabled button cannot accidentally activate it.
    const swallow = ev => {ev.preventDefault(); ev.stopImmediatePropagation();};
    document.addEventListener('click', swallow, true);
    setTimeout(() => document.removeEventListener('click', swallow, true), 600);
    let el = e.target;
    const hit = el;
    if(kind === 'switch') {
      let found = el.closest('input[type=checkbox], [role=switch], [role=checkbox]');
      for(let p=el; !found && p && p !== document.body; p=p.parentElement) {
        const boxes=p.querySelectorAll('input[type=checkbox], [role=switch], [role=checkbox]');
        if(boxes.length === 1) found=boxes[0];
        if(boxes.length > 1) break;
      }
      if(!found) { finish({error:'No readable checkbox/switch found. Select the actual switch, not its label.'}); return; }
      el=found;
    } else if(kind === 'button') {
      el=el.closest('button, input[type=button], input[type=submit], a, [role=button]') || el;
    }
    if(el.matches('input[type=password]')) { finish({error:'Password fields cannot be selected'}); return; }
    let result={css:css(el)};
    if(kind === 'switch') result.hit=css(hit);
    // Prefer unique, exact button text over position-based CSS.
    if(kind === 'button' && el.tagName === 'BUTTON') {
      const text=(el.innerText || '').trim();
      if(text && [...document.querySelectorAll('button')].filter(x=>(x.innerText||'').trim()===text).length===1)
        result={button:text};
    }
    finish(result);
  }
  document.addEventListener('pointerdown', choose, true);
  document.addEventListener('keydown', cancel, true);
}"""

READ_STATE = r"""el => {
 if(el.matches('input[type=checkbox]')) return el.checked;
 const a=el.getAttribute('aria-checked');
 if(a==='true') return true; if(a==='false') return false;
 throw Error('Switch does not expose a readable enabled state');
}"""

# Compare only visible names/selected values; no passwords or page contents
# are returned to the application.
MATCH_SELECTED_NAMES = r"""expected => {
  const normalize = value => String(value ?? '').normalize('NFKC').replace(/\s+/g, ' ').trim();
  const visible = el => {
    if (!el.getClientRects().length || el.closest('[hidden], [aria-hidden="true"]')) return false;
    for (let node=el; node; node=node.parentElement) {
      const style=getComputedStyle(node);
      if (style.display === 'none' || style.visibility === 'hidden' ||
          style.visibility === 'collapse' || style.opacity === '0') return false;
    }
    return true;
  };
  const elements = [...document.querySelectorAll('body *')];
  return expected.every(name => {
    name=normalize(name);
    if (!name) return false;
    return elements.some(el => {
      if (['SCRIPT','STYLE','NOSCRIPT','OPTION','DATALIST'].includes(el.tagName)) return false;
      let values;
      if (el.tagName === 'INPUT') {
        if (!['text','search'].includes(el.type)) return false;
        values=[el.value];
      } else if (el.tagName === 'SELECT') {
        values=[...el.selectedOptions].map(option => option.textContent);
      } else {
        // textContent alone would count hidden descendant menu entries.
        values=[el.innerText ?? ''];
      }
      return values.some(value => normalize(value) === name) && visible(el);
    });
  });
}"""
