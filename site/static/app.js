// Small enhancements: maths rendering, result filters, paper search, phone table labels.
{
  // Label table cells for the stacked phone layout
  for (const t of document.querySelectorAll('table.stack')) {
    const heads = [...t.querySelectorAll('thead th')].map(th => th.textContent);
    for (const tr of t.querySelectorAll('tbody tr'))
      [...tr.children].forEach((td, i) => { td.dataset.l = heads[i] || ''; });
  }

  // Maths
  if (window.renderMathInElement) {
    renderMathInElement(document.body, {
      delimiters: [{left: '$$', right: '$$', display: true}, {left: '$', right: '$', display: false}],
      throwOnError: false,
      ignoredTags: ['script', 'noscript', 'style', 'textarea', 'pre', 'code', 'input', 'select']
    });
  }

  // Result filters on the front page
  const dataEl = document.getElementById('index-data');
  if (dataEl) {
    const items = JSON.parse(dataEl.textContent);
    const byId = Object.fromEntries(items.map(x => [x.id, x]));
    const rows = [...document.querySelectorAll('#rows .row')];
    const q = document.getElementById('q');
    const tag = document.getElementById('tag');
    const chips = [...document.querySelectorAll('.chip')];
    const count = document.getElementById('count');
    const empty = document.getElementById('empty');

    const test = (it, f) => {
      if (f === 'open') return it.kind === 'open-question' && it.outcome === 'open';
      if (f === 'resolved') return it.outcome === 'proven' || it.outcome === 'disproven';
      if (f.startsWith('kind:')) return it.kind === f.slice(5);
      if (f === 'notices') return it.notices > 0;
      if (f.startsWith('!')) return !it.flags[f.slice(1)];
      return !!it.flags[f];
    };

    const apply = () => {
      const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
      const active = chips.filter(c => c.getAttribute('aria-pressed') === 'true').map(c => c.dataset.f);
      let shown = 0;
      for (const row of rows) {
        const it = byId[row.dataset.id];
        const ok = it && words.every(w => it.text.includes(w)) &&
          (!tag.value || it.tags.includes(tag.value)) &&
          active.every(f => test(it, f));
        row.hidden = !ok;
        if (ok) shown++;
      }
      count.textContent = shown === rows.length ? `${rows.length} entries` : `${shown} of ${rows.length} entries`;
      empty.hidden = shown > 0;
      try { localStorage.setItem('qpv-filters', JSON.stringify({q: q.value, tag: tag.value, active})); } catch (e) {}
    };

    try {
      const saved = JSON.parse(localStorage.getItem('qpv-filters') || 'null');
      if (saved) {
        q.value = saved.q || '';
        if ([...tag.options].some(o => o.value === saved.tag)) tag.value = saved.tag || '';
        for (const c of chips) c.setAttribute('aria-pressed', String((saved.active || []).includes(c.dataset.f)));
      }
    } catch (e) {}

    q.addEventListener('input', apply);
    tag.addEventListener('change', apply);
    for (const c of chips) c.addEventListener('click', () => {
      c.setAttribute('aria-pressed', String(c.getAttribute('aria-pressed') !== 'true'));
      apply();
    });
    apply();
  }

  // Paper search
  const pq = document.getElementById('pq');
  if (pq) {
    const papers = [...document.querySelectorAll('.paper')];
    const years = [...document.querySelectorAll('[data-year]')];
    const text = new Map(papers.map(p => [p, p.textContent.toLowerCase()]));
    pq.addEventListener('input', () => {
      const words = pq.value.toLowerCase().split(/\s+/).filter(Boolean);
      let any = 0;
      for (const p of papers) { p.hidden = !words.every(w => text.get(p).includes(w)); if (!p.hidden) any++; }
      for (const y of years) y.hidden = !y.querySelector('.paper:not([hidden])');
      document.getElementById('pempty').hidden = any > 0;
    });
  }
}
