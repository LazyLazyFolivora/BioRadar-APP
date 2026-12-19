'use strict';

// Shared by the mobile shell and the standalone dashboard.
function choiceButton(title, options, initial, className = '') {
  const trigger = document.createElement('button');
  trigger.type = 'button';
  trigger.className = ('choice-trigger ' + className).trim();
  trigger.setAttribute('aria-label', title);
  trigger.setAttribute('aria-haspopup', 'dialog');
  trigger.setAttribute('aria-expanded', 'false');
  const caption = document.createElement('span');
  trigger.append(caption);
  const items = options.map(([key, label]) => [String(key), String(label)]);
  trigger.setChoice = value => {
    const item = items.find(([key]) => key === String(value)) || items[0];
    trigger.value = item?.[0] ?? '';
    caption.textContent = item?.[1] ?? '';
    trigger.setAttribute('aria-description', caption.textContent);
  };
  trigger.disabled = !items.length;
  trigger.setChoice(initial);
  trigger.addEventListener('click', () => {
    if (trigger.getAttribute('aria-expanded') === 'true') return;
    const sheet = document.createElement('dialog');
    sheet.className = 'choice-sheet';
    sheet.setAttribute('aria-label', title);
    const panel = document.createElement('div');
    panel.className = 'choice-panel';
    const heading = document.createElement('h2');
    heading.textContent = title;
    const list = document.createElement('div');
    list.className = 'choice-list';
    const cancel = document.createElement('button');
    cancel.type = 'button';
    cancel.className = 'choice-cancel';
    cancel.textContent = '取消';
    panel.append(heading);
    const rows = items.map(([key, label]) => {
      const row = document.createElement('button');
      row.type = 'button';
      row.value = key;
      row.textContent = label;
      row.setAttribute('aria-pressed', String(key === trigger.value));
      row.onclick = () => {
        sheet.close();
        if (!trigger.isConnected || key === trigger.value) return;
        trigger.setChoice(key);
        trigger.dispatchEvent(new Event('change', {bubbles:true}));
      };
      list.append(row);
      return row;
    });
    if (rows.length > 10) {
      const search = document.createElement('input');
      search.type = 'search';
      search.placeholder = '搜索选项';
      search.setAttribute('aria-label', search.placeholder);
      const empty = document.createElement('p');
      empty.textContent = '没有匹配的选项';
      empty.setAttribute('role', 'status');
      empty.hidden = true;
      list.append(empty);
      search.oninput = () => {
        const term = search.value.trim().toLowerCase();
        for (const row of rows) row.hidden = !row.textContent.toLowerCase().includes(term);
        empty.hidden = rows.some(row => !row.hidden);
        list.scrollTop = 0;
      };
      panel.append(search);
    }
    panel.append(list, cancel);
    sheet.append(panel);
    cancel.onclick = () => sheet.close();
    sheet.onclick = e => { if (e.target === sheet) sheet.close(); };
    sheet.onkeydown = e => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        sheet.close();
      }
    };
    sheet.onclose = () => {
      trigger.setAttribute('aria-expanded', 'false');
      sheet.remove();
    };
    const selected = rows.find(row => row.value === trigger.value);
    selected.autofocus = true;
    trigger.setAttribute('aria-expanded', 'true');
    document.body.append(sheet);
    sheet.showModal();
    selected.scrollIntoView({block:'nearest'});
  });
  return trigger;
}
