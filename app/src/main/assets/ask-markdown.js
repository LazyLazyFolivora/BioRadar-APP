'use strict';

// Build DOM from parser tokens only. Model HTML and remote images stay inert.
const askParser = window.markdownit({html:false, breaks:true, maxNesting:32});
function askMarkdown(value, numbers = [], source) {
  const root = node('div', 'ask-md');
  const used = new Set();
  function append(parent, tokens) {
    const stack = [parent];
    for (const t of tokens) {
      const target = stack[stack.length - 1];
      if (t.nesting < 0) { stack.pop(); continue; }
      if (t.nesting > 0) {
        let el = t.type === 'link_open' ? socialSource(t.attrGet('href')) || node('span') : node(t.tag);
        if (t.type === 'link_open') { el.className = ''; el.textContent = ''; }
        if (t.tag === 'ol' && t.attrGet('start')) el.start = Number(t.attrGet('start'));
        if (t.tag === 'table') {
          const scroll = node('div','ask-table',el);
          scroll.tabIndex = 0;
          target.append(scroll);
        } else target.append(el);
        stack.push(el);
      } else if (t.type === 'inline') append(target, t.children);
      else if (t.type === 'fence' || t.type === 'code_block') target.append(node('pre','',node('code','',t.content)));
      else if (t.type === 'code_inline') target.append(node('code','',t.content));
      else if (t.type === 'hr') target.append(node('hr'));
      else if (t.type === 'hardbreak' || t.type === 'softbreak') target.append(node('br'));
      else if (t.type === 'text' && numbers.length && !stack.some(el => el.tagName === 'A')) {
        for (const part of t.content.split(/(\[\d{1,4}\])/)) {
          const n = Number(part.slice(1,-1));
          if (part.startsWith('[') && part.endsWith(']') && numbers.includes(n)) {
            target.append(source(n)); used.add(n);
          } else target.append(part);
        }
      } else target.append(t.content);
    }
  }
  append(root, askParser.parse(String(value ?? ''), {}));
  const extra = numbers.filter(n => !used.has(n));
  if (extra.length) root.append(node('div','ask-refs', '来源', extra.map(source)));
  return root;
}

function askSources(citations, source) {
  const rows = citations.map((item, i) => {
    const action = source(i + 1);
    const labels = [item.title, item.label].filter(Boolean);
    const url = socialSource(item.source_url || item.url) || labels.map(socialSource).find(Boolean);
    const tail = url?.pathname.split('/').filter(Boolean).pop();
    const hint = tail ? ' · ' + (tail.length > 15 ? tail.slice(0,6) + '…' + tail.slice(-5) : tail) : '';
    const title = labels.find(s => !/^https?:\/\//i.test(s)) ||
      (url ? url.hostname + hint : '来源 ' + (i+1));
    action.className = 'ask-source';
    action.replaceChildren(node('span','ask-number',String(i+1)),node('span','ask-title', title));
    if (action.matches('button,a')) action.append(node('span','ask-arrow','›'));
    return action;
  });
  return node('details','ask-sources',node('summary','', '参考来源 · ' + rows.length), rows);
}
