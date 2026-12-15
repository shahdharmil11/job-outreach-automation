(sel) => {
  const out = []; let i = 0;
  for (const c of document.querySelectorAll(sel)) {
    if (c.querySelector(sel)) continue; // use the innermost question boxes
    const labEl = ['legend', '.ashby-application-form-question-title', '.application-label', 'label'].map(q => c.querySelector(q)).find(Boolean);
    let label = (labEl ? labEl.innerText : c.innerText.split('\n')[0]).replace(/\s+/g, ' ').trim();
    label = label.replace(/\s*✱\s*$/, '*');
    const ctl = [...c.querySelectorAll('input:not([type=hidden]), textarea, select')];
    const yesNo = [...c.querySelectorAll('button')].filter(b => /^(yes|no)$/i.test(b.innerText.trim()));
    const file = ctl.find(x => x.type === 'file');
    const radios = ctl.filter(x => x.type === 'radio' || x.type === 'checkbox');
    const sel1 = ctl.find(x => x.tagName === 'SELECT');
    const combo = c.querySelector('[role=combobox], .select__control input');
    const text = ctl.find(x => ['text','email','tel','url','number','search'].includes(x.type) || x.tagName === 'TEXTAREA');
    const req = /\*\s*$/.test(label) || ctl.some(x => x.required || x.getAttribute('aria-required') === 'true')
                || /required/i.test(c.className) || !!(labEl && /required/i.test(labEl.className));
    let kind, options = [], target;
    if (file) { kind = 'file'; target = file; }
    else if (yesNo.length) { kind = 'radio'; options = yesNo.map(b => b.innerText.trim()); target = c; }
    else if (radios.length) {
      kind = radios[0].type === 'checkbox' && radios.length === 1 ? 'checkbox' : 'radio';
      options = radios.map(r => ((r.id && document.querySelector(`label[for="${CSS.escape(r.id)}"]`)) || r.closest('label') || r.parentElement).innerText.trim()); target = c;
    }
    else if (sel1) { kind = 'select'; options = [...sel1.options].map(o => o.text.trim()).filter(Boolean); target = sel1; }
    else if (combo && c.querySelector('.select__control, [aria-haspopup=listbox]')) { kind = 'combobox'; target = combo; }
    else if (text) { kind = text.tagName === 'TEXTAREA' ? 'textarea' : (text.type || 'text'); target = text; }
    else continue;
    target.setAttribute('data-ja', String(i));
    c.setAttribute('data-ja-box', String(i));
    out.push({idx: i, label, kind, options, required: !!req});
    i++;
  }
  return out;
}
