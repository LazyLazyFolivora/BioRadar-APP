'use strict';

const generatedFeed = { column: '', label: '', recent: [] };
function selectFeedColumn(column = '') {
  Object.assign(generatedFeed, { column, label: '' });
}
const readerColumns = { frontline: '一线', regulatory: '监管', clinical: '临床', research: '科研', pharmacy: '药学', industry: '产业' };

function entityTagChips(tags) {
  return node('div', 'entity-tags', ...list(tags).map(tag => button(tag.label || '相关内容', () => openTagPage(tag.tag_id), 'entity-tag')));
}

function socialSource(url) {
  try {
    const parsed = new URL(url);
    if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) return null;
    const link = node('a', 'article-source-link', '查看原帖 ↗');
    link.href = parsed.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
    return link;
  } catch (_) { return null; }
}

function readerDate(value) {
  if (!value) return null;
  const text = String(value).trim();
  // Contract timestamps without an offset are already in Beijing time.
  const local = /^\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?$/.test(text);
  const normalized = local ? text.replace(' ', 'T') + (text.length === 10 ? 'T00:00:00' : '') + '+08:00' : text;
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
}

function readerTime(value, dateOnly = false) {
  const date = value instanceof Date ? value : readerDate(value);
  if (!date || Number.isNaN(date.getTime())) return '';
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
  }).formatToParts(date).map(part => [part.type, part.value]));
  const day = `${parts.year}-${parts.month}-${parts.day}`;
  return dateOnly || /^\d{4}-\d{2}-\d{2}$/.test(String(value)) ? day : `${day} ${parts.hour}:${parts.minute}`;
}

function eventWindowLabel(window) {
  const start = readerDate(window?.start), end = readerDate(window?.end);
  if (!start || !end || start >= end) return '时间范围待确认';
  const midnight = date => (date.getTime() + 8 * 3600000) % 86400000 === 0;
  if (midnight(start) && midnight(end)) {
    const first = readerTime(start, true), last = readerTime(new Date(end.getTime() - 1), true);
    return first === last ? `${first}（北京时间）` : `${first} 至 ${last}（北京时间，含首尾日期）`;
  }
  return `${readerTime(start)} 至 ${readerTime(end)}（北京时间，不含结束时刻）`;
}

function commentaryTime(value) {
  const time = readerTime(value);
  return time ? time + '（北京时间）' : '';
}

async function openTagPage(tagId, column = '', overview) {
  const serial = openContentPanel('相关内容');
  const target = $('contentBody');
  const base = '/tags/' + encodeURIComponent(tagId);
  const params = {page_size: 20, ...(column ? {column} : {})};
  let filters, feed;
  target.replaceChildren(notice('加载标签内容…'));
  try {
    feed = await mobileApi.request(base + '/feed', {signal:readSignal(), params: {...params, page: 1}});
    if (!current('content', serial)) return;
    filters = node('div', 'entity-tags', ...Object.entries(readerColumns).map(([code, label]) => {
      const control = button(label, () => openTagPage(tagId, column === code ? '' : code, overview), 'entity-tag');
      control.setAttribute('aria-pressed', String(code === column)); return control;
    }));
    const controls = pageTail(serial, base + '/feed', params, feed.data.next_page, item => generatedArticleCard(item, {column}));
    const heading = node('h2', '', feed.data.tag?.label || '相关内容');
    const items = list(feed.data.items);
    if (!items.length) {
      target.replaceChildren(heading, filters, notice('该标签下暂无可见内容。'), ...[controls].filter(Boolean));
      return;
    }
    target.replaceChildren(...[heading, feed.mock && notice('演示数据', 'coverage'), filters,
      ...items.map(item => generatedArticleCard(item, {column})), controls].filter(Boolean));
  } catch (error) {
    if (current('content', serial)) target.replaceChildren(notice(message(error), '', () => openTagPage(tagId, column, overview)));
    return;
  }
  // The overview covers all columns and lives only while this tag is open.
  try {
    overview ??= mobileApi.request(base + '/summary');
    const summary = await overview;
    if (!current('content', serial)) return;
    filters.before(...[
      !feed.mock && summary.mock && notice('演示数据', 'coverage'),
      summary.status === 'summary_unavailable' ? notice('暂无概况。' + (summary.coverage_statement || ''), 'coverage') : overlapStatus(summary),
      ...renderDocumentBlocks({ blocks: summary.data.blocks }),
      summary.status === 'normal' && summary.coverage_statement && node('p', 'article-limitation', summary.coverage_statement),
    ].filter(Boolean));
  } catch {
    overview = null;
    console.warn('标签概况加载失败');
  }
}

function documentNotices(article) {
  const changes = list(article.corrections).slice();
  if (article.withdrawn && !changes.some(change => change.type === 'withdrawal')) {
    changes.push({type:'withdrawal', summary:'此报告已撤回，保留正文供核对，不应继续作为当前结论引用。'});
  }
  return changes.reverse().map(change => node('aside',
    'document-change ' + (change.type === 'withdrawal' ? 'withdrawal-notice' : ''),
    node('strong', '', (change.type === 'withdrawal' ? (article.withdrawn ? '本文已撤回' : '历史撤回记录') : ({ terminal_closure: '事项已结案', correction: '内容已更正' })[change.type]) || '内容更新'),
    change.at && node('small', '', readerTime(change.at)),
    node('p', '', change.summary || change.reason),
    ...(change.before || change.after ? [node('details', '', node('summary', '', '查看变更'),
      change.before && node('p', '', '此前：' + change.before), change.after && node('p', '', '现在：' + change.after))] : [])));
}

function judgmentBox(item) {
  if (!item) return null;
  const states = { open: '待跟踪', tracking: '跟踪中', confirmed: '已有确认', refuted: '已证伪', expired: '已到期',
    corrected: '已更正', corroborated: '已有旁证', retracted: '已撤回', closed: '已结案', decayed: '已到期' };
  return node('aside', 'document-judgment', pill('研判预警','judgment'), node('strong', '', states[item.state] || '状态待确认'),
    node('p', '', item.claim), item.why_flagged && node('p', '', item.why_flagged),
    list(item.alternatives).length > 0 && node('h4', '', '其他可能的解释'), ...list(item.alternatives).map(text => node('p', '', text)),
    list(item.falsifiers).length > 0 && node('h4', '', '证伪条件'), ...list(item.falsifiers).map(text => node('p', '', text)),
    item.review_by && node('p', 'inline-status', '复看日期：' + item.review_by),
    ...list(item.state_history).map(h => node('p', 'inline-status', [h.at, states[h.state] || '状态更新', h.note].filter(Boolean).join(' · '))));
}

function sourceButton(number) {
  const link = button('[' + number + ']', () => {
    const source = $('citation-' + number);
    if (source) {
      const references = source.closest('details.article-sources');
      if (references) references.open = true;
      source.open = true;
      source.querySelector('summary')?.focus({ preventScroll: true });
      source.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    }
  }, 'text-button article-footnote');
  link.setAttribute('aria-label', '查看来源 ' + number);
  return link;
}

function citationNumbers(ids, byCard) {
  return [...new Set(list(ids).flatMap(id => byCard.get(id) || []))];
}

function citationGroup(numbers, source = sourceButton) {
  const wrap = node('span', 'article-block-sources');
  if (numbers.length <= 2) {
    wrap.append('来源 ', ...numbers.map(source));
    return wrap;
  }
  wrap.classList.add('article-cite-fold');
  const list = node('span', 'article-cite-list', ...numbers.map(source));
  list.hidden = true;
  const toggle = button('依据 ' + numbers.length + ' 条', () => {
    const open = list.hidden;
    list.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
  }, 'article-cite-toggle');
  toggle.setAttribute('aria-expanded', 'false');
  wrap.append(toggle, list);
  return wrap;
}

function citedProse(value, ids, byCard, byNumber, source = sourceButton, citationState = null) {
  const text = readerProse(value);
  const allowed = new Set(citationNumbers(ids, byCard));
  if (!allowed.size) {
    if (citationState) citationState.signature = '';
    return [text];
  }
  const used = new Set();
  const parts = [];
  let start = 0;
  for (const match of text.matchAll(/\[(\d{1,4})\]/g)) {
    const numbers = (byNumber.get(Number(match[1])) || []).filter(number => allowed.has(number));
    if (!numbers.length) continue;
    parts.push(text.slice(start, match.index));
    for (const number of numbers) {
      if (!used.has(number)) parts.push(source(number));
      used.add(number);
    }
    start = match.index + match[0].length;
  }
  parts.push(text.slice(start));
  const unplaced = [...allowed].filter(number => !used.has(number));
  if (unplaced.length) {
    const signature = [...unplaced].sort((a, b) => a - b).join(',');
    if (!citationState || citationState.signature !== signature) {
      if (citationState) citationState.signature = signature;
      parts.unshift(citationGroup(unplaced, source));
    }
  } else if (citationState) citationState.signature = '';
  return parts;
}

function renderDocumentBlocks(article, byCard = new Map(), byNumber = new Map(), source = sourceButton) {
  const citations = new Map(list(article.citations).map(c => [c.id, c]));
  function supportNotes(ids) {
    const result = new Set();
    for (const id of list(ids)) {
      const citation = citations.get(id);
      if (citation?.support_level && citation.support_level !== 'stated_done' && citation.support_note) {
        result.add(citation.support_note);
      }
    }
    return [...result].map(text => node('span', 'article-support-note article-limitation', text));
  }
  const citationState = { signature: '' };
  function prose(text, ids) {
    if (article.ask) return [askMarkdown(text, citationNumbers(ids, byCard), source), ...supportNotes(ids)];
    return [...citedProse(text, ids, byCard, byNumber, source, citationState), ...supportNotes(ids)];
  }
  function footnotes(ids) {
    return node('span', 'article-footnotes', ...citationNumbers(ids, byCard).map(source), ...supportNotes(ids));
  }
  return list(article.blocks).flatMap(block => {
    let element;
    if (block.type === 'heading') citationState.signature = '';
    if (article.ask && ['paragraph','markdown','text'].includes(block.type)) {
      return [node('div','ask-section', ...prose(block.text ?? block.markdown ?? block.content, block.citation_ids))];
    }
    const natureClass = value => value === 'fact' ? '' : ' document-inference';
    switch (block.type) {
      case 'heading': element = node('h' + Math.min(5, Math.max(3, Number(block.level || 1) + 2)), '', block.text); break;
      case 'paragraph': element = node('p', 'content-paragraph' + natureClass(block.nature), ...prose(block.text, block.citation_ids)); break;
      case 'bullet_list': element = node('ul', 'document-list', ...list(block.items).map(i => node('li', natureClass(i.nature), ...prose(i.text, i.citation_ids)))); break;
      case 'stat_row': element = node('div', 'document-stats', ...list(block.items).map(i => node('div', '',
        node('span', '', i.label), node('strong', '', String(i.value ?? '—') + (i.unit || '')), node('small', '', i.subtext), footnotes(i.citation_ids)))); break;
      case 'table': element = node('div', 'document-table', node('table', '',
        node('caption', '', block.caption), node('thead', '', node('tr', '', ...list(block.columns).map(c => node('th', '', c)))),
        node('tbody', '', ...list(block.rows).map(row => node('tr', '', ...list(row).map(c => node('td', '', String(c ?? '—'))))))), footnotes(block.citation_ids)); break;
      case 'figure': {
        const media = node('article-cover');
        element = node('figure', 'article-figure', media, node('figcaption', '', block.caption),
          (block.license || block.attribution) && node('p', 'article-image-credit',
            [block.license, block.attribution].filter(Boolean).join(' · ')), footnotes([block.citation_id]));
        const chart = block.kind === 'data_chart';
        const handle = chart ? block.image_url : block.media_handle || block.media_sha256;
        if (!handle || (chart && (!block.image_proof || !/^\/custom-topics\/charts\/[0-9a-f]{64}\.png$/.test(handle)))) return [];
        Object.assign(media, {handle, caption:block.caption || '资料配图', chartProof:chart && block.image_proof});
        break;
      }
      case 'callout': element = node('aside', 'document-change', block.text); break;
      case 'coverage_note': element = node('p', 'article-limitation', block.text); break;
      case 'judgment_box': element = judgmentBox(article.judgment); break;
      case 'expert_commentary': element = node('aside', 'expert-commentary',
        node('div', 'form-row', node('strong', '', block.author_name || '评议'), pill(({ support: '支持', question: '质疑', supplement: '补充' })[block.stance] || '补充', 'clue')),
        node('small', '', [block.author_handle, ({ x: 'X', bluesky: 'Bluesky' })[block.platform] || block.platform,
          ({ official_fast: '官方快讯', media: '媒体', expert: '专家' })[block.account_tier] || block.account_tier, commentaryTime(block.posted_at)].filter(Boolean).join(' · ')),
        node('p', 'article-limitation', '观点摘录，未核实'), node('blockquote', '', block.quote_original),
        node('ul', '', ...list(block.points_zh).map(point => node('li', '', point))),
        block.has_image_unread && node('p', 'article-limitation', '原帖带图，以上要点未包含图片内容。'), socialSource(block.source_url)); break;
      case 'lead_notice': element = node('aside', 'lead-notice', node('strong', '', '社媒线索'),
        node('p', '', block.unverified_note || '未经官方证实'), node('p', '', block.claim_zh),
        block.claimed_by && node('p', 'inline-status', '消息来自：' + block.claimed_by),
        ...list(block.alternatives).map(text => node('p', '', '其他解释：' + text)),
        block.confirm_if && node('p', '', '证实条件：' + block.confirm_if),
        block.refute_if && node('p', '', '证伪条件：' + block.refute_if),
        block.promoted_to_card_id && node('p', '', '后续已有官方来源证实' + (Number.isInteger(block.lead_days) ? '，比官方早 ' + block.lead_days + ' 天。' : '。'))); break;
      default: return [];
    }
    if (!element) return [];
    element.id = 'block-' + block.block_id;
    return [element];
  });
}

function documentConfidence(article) {
  if (!list(article.confidence_parts).length) return null;
  return node('details', 'document-confidence', node('summary', '', '资料与依据说明'),
    ...article.confidence_parts.map(part => node('p', '', node('strong', '', part.label + '：'), part.text)));
}

async function saveDocumentFeedback(article, mark) {
  const response = await mobileApi.request('/docs/' + encodeURIComponent(article.doc_id || article.id) + '/feedback',
    { body: { mark: article.my_mark === mark ? null : mark } });
  article.my_mark = response.data.my_mark;
  const panel = $('contentBody');
  if (!panel.querySelector('.reader-article') || panel.querySelector('.reader-article').dataset.documentId !== (article.doc_id || article.id)) return;
  (panel.querySelector('.document-feedback') || $('articleActionBar').querySelector('.document-feedback'))?.replaceWith(documentFeedback(article));
  const useful = $('contentOverlay').querySelector('[data-useful]');
  useful?.setAttribute('aria-pressed', String(article.my_mark === 'useful'));
}

function documentFeedback(article) {
  const group = node('div', 'form-row content-actions document-feedback');
  for (const [mark, label] of [['useful', '有帮助'], ['useless', '帮助不大'], ['known', '已了解']]) {
    const control = button(label, async () => {
      control.disabled = true;
      try { await saveDocumentFeedback(article, mark); }
      catch (error) { toast(message(error)); }
      finally { control.disabled = false; }
    });
    if ($('contentOverlay').classList.contains('report-detail')) {
      control.prepend(lineIcon(mark === 'known' ? 'M4 12l5 5L20 6' :
        'M7 21H3V10h4m0 11h11l3-11h-6l.5-5L13 4l-6 8z'));
    }
    control.setAttribute('aria-pressed', String(article.my_mark === mark));
    group.append(control);
  }
  return group;
}

function noticeStorageKey() {
  return 'noticeDeletes.' + JSON.stringify([mobileApi.serverOrigin, mobileApi.accountId]);
}

function pendingNoticeIds(key) {
  return new Set(list(mobileApi.readLocal(key, [])));
}

async function deleteNotice(id) {
  const response = await mobileApi.request('/notifications/' + encodeURIComponent(id) + '/dismiss', {body:{}});
  if (response.code === 404 && response.status === 'unresolved') return;
  if (response.data?.deleted !== true) throw new Error('未能确认删除，请重试。');
}

const syncingNoticeKeys = new Set();
// An older server can mark notices read but cannot delete them. Keep only IDs
// locally until the authenticated list advertises support for dismissal.
async function syncNoticeDeletes(key, ids, canDismiss, unread) {
  if (!ids.size || key !== noticeStorageKey() || syncingNoticeKeys.has(key)) return;
  syncingNoticeKeys.add(key);
  try {
    if (!canDismiss) {
      const hidden = unread.filter(item => ids.has(item.notice_id)).map(item => item.notice_id);
      if (hidden.length) await mobileApi.request('/notifications/read', {body:{notice_ids:hidden}});
      return;
    }
    const notice_ids = [...ids].slice(0, 100);
    const response = await mobileApi.request('/notifications/dismiss', {body:{notice_ids}});
    if (key !== noticeStorageKey() || !response.data?.deleted) return;
    const pending = pendingNoticeIds(key);
    for (const id of notice_ids) pending.delete(id);
    mobileApi.writeLocal(key, [...pending]);
  } catch {
    // Keep unsynced IDs for the next visible refresh. Never undo a local dismissal.
  } finally {
    syncingNoticeKeys.delete(key);
  }
}

let noticeDeleteFocus = null;
// WebView may retarget the release click from the original long press to the
// newly opened sheet. Only a new press or a keyboard activation can act on it.
let noticeSheetPressed = false;
document.getElementById('noticeDeleteSheet').addEventListener('pointerdown', () => {
  noticeSheetPressed = true;
}, true);
document.getElementById('noticeDeleteSheet').addEventListener('click', event => {
  if (!noticeSheetPressed && event.detail !== 0) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }
  noticeSheetPressed = false;
}, true);

function closeNoticeDelete() {
  if (!$('noticeDeleteSheet').classList.contains('open')) return;
  closeLayer('noticeDeleteSheet');
  $('noticeRemove').onclick = null;
  $('noticeDeleteSummary').textContent = '';
  $('contentOverlay').inert = false;
  if (noticeDeleteFocus?.isConnected) noticeDeleteFocus.focus({preventScroll:true});
  noticeDeleteFocus = null;
}

function showNoticeDelete(row, item, serial, canDismiss) {
  if (!current('content',serial) || row.inert || !row.isConnected || $('noticeDeleteSheet').classList.contains('open')) return;
  const key = noticeStorageKey();
  noticeSheetPressed = false;
  noticeDeleteFocus = row.querySelector('button');
  $('noticeDeleteSummary').textContent = item.title;
  $('noticeKeep').onclick = closeNoticeDelete;
  $('noticeDeleteSheet').onclick = event => {
    if (event.target === $('noticeDeleteSheet')) closeNoticeDelete();
  };
  $('noticeRemove').onclick = async () => {
    closeNoticeDelete();
    if (!current('content',serial) || key !== noticeStorageKey() || !row.isConnected) return;
    row.inert = true;
    try {
      if (canDismiss) {
        await deleteNotice(item.notice_id);
      } else {
        const pending = pendingNoticeIds(key);
        pending.add(item.notice_id);
        mobileApi.writeLocal(key,[...pending]);
      }
    } catch (error) {
      row.inert = false;
      if (key === noticeStorageKey()) toast(message(error));
      return;
    }
    if (key !== noticeStorageKey()) return;
    resetInAppNotifications();
    if (!current('content',serial)) {
      if ($('contentOverlay').classList.contains('notifications-open')) void openNotifications();
      return;
    }
    row.remove();
    const body = $('contentBody');
    if (!body.querySelector('.document-notification')) {
      body.replaceChildren(notice('暂无通知。'));
      if (body.dataset.moreNotices === 'yes') void openNotifications();
    }
    toast('已删除');
  };
  openLayer('noticeDeleteSheet');
  $('noticeKeep').focus({preventScroll:true});
  $('contentOverlay').inert = true;
}

function dismissibleNotice(row, item, serial, canDismiss) {
  let origin, timer, held = false;
  function stop() {
    clearTimeout(timer);
    origin = null;
  }
  const dismiss = () => showNoticeDelete(row, item, serial, canDismiss);
  row.addEventListener('pointerdown', event => {
    stop();
    held = false;
    if (!event.isPrimary || event.button !== 0) return;
    origin = [event.clientX, event.clientY];
    timer = setTimeout(() => { held = true; stop(); dismiss(); }, 550);
  });
  row.addEventListener('pointermove', event => {
    if (origin && Math.hypot(event.clientX - origin[0], event.clientY - origin[1]) > 10) stop();
  });
  for (const type of ['pointerup','pointercancel','pointerleave']) row.addEventListener(type, stop);
  row.addEventListener('touchend', event => {
    if (held && event.cancelable) event.preventDefault();
  }, {passive:false});
  row.addEventListener('contextmenu', event => {
    event.preventDefault();
    if (origin || event.button === 2) { held = true; stop(); dismiss(); }
  });
  row.addEventListener('click', event => {
    if (held) { event.stopImmediatePropagation(); event.preventDefault(); held = false; }
  }, true);
  row.addEventListener('keydown', event => {
    if (event.key === 'Delete' && !event.repeat) dismiss();
  });
  return row;
}

async function openNotifications() {
  const serial = openContentPanel('通知', {refreshOnClose:false});
  const target = $('contentBody');
  const key = noticeStorageKey();
  let canDismiss = false;
  $('contentOverlay').classList.add('notifications-open');
  contentRefreshCleanup = () => {
    closeNoticeDelete();
    $('contentOverlay').classList.remove('notifications-open');
    delete target.dataset.moreNotices;
  };
  async function fetchNotices(next) {
    while (current('content',serial) && key === noticeStorageKey()) {
      // Older servers return a page number. New ones anchor on the last row,
      // so a deletion on the previous page cannot skip an unread message.
      const position = typeof next === 'string' ? {after_id:next} : {page:next};
      const {data} = await mobileApi.request('/notifications', {signal:readSignal(), params:{...position,page_size:20}});
      if (!current('content',serial) || key !== noticeStorageKey()) break;
      canDismiss = data.can_dismiss === true;
      const hidden = pendingNoticeIds(key);
      const items = list(data.items).filter(item=>!hidden.has(item.notice_id));
      const following = data.next_after_id || data.next_page;
      if (!following || following === next) {
        target.dataset.moreNotices = 'no';
        return {items, next:null};
      }
      target.dataset.moreNotices = 'yes';
      if (items.length) return {items, next:following};
      next = following;
    }
    return {items:[]};
  }
  target.replaceChildren(notice('加载通知…'));
  try {
    const response = await fetchNotices(1);
    if (!current('content', serial)) return;
    const notificationRow = item => dismissibleNotice(node('article', 'card document-notification' +
      (['correction', 'withdrawal', 'terminal_closure'].includes(item.type) ? ' important-notice' : ''),
      node('strong', '', (item.read ? '' : '● ') + item.title), node('p', '', item.summary),
      ...list(item.field_diffs).map(d => node('p', '', d.label + '：' + String(d.before ?? '—') + ' → ' + String(d.after ?? '—'))),
      node('p', 'inline-status', readerTime(item.created_at)),
      button('查看内容', async () => {
        try {
          await mobileApi.request('/notifications/read', { body: { notice_ids: [item.notice_id] } });
          if (key === noticeStorageKey()) resetInAppNotifications();
          if (current('content', serial) && item.calendar_date) {
            closeContentPanel();
            state.month = item.calendar_date.slice(0,7);
            state.calendarDay = item.calendar_date;
            state.calendarType = 'all';
            calendarFilter.setChoice('all');
            switchTab('calendar');
          } else if (current('content', serial) && item.doc_id) openGeneratedArticle(item.doc_id, item.doc_type === 'report');
        } catch (error) { toast(message(error)); }
      })), item, serial, canDismiss);
    const rows = response.items.map(notificationRow);
    const readAll = button('全部标为已读', async () => {
      readAll.disabled = true;
      try {
        await mobileApi.request('/notifications/read', { body: { all: true } });
        if (key === noticeStorageKey()) resetInAppNotifications();
        if (current('content', serial)) openNotifications();
      }
      catch (error) { if (current('content', serial)) { toast(message(error)); readAll.disabled = false; } }
    });
    $('contentHeaderActions').replaceChildren(readAll);
    target.replaceChildren(...[...rows, !rows.length && notice('暂无通知。'),
      listTail(response.next, fetchNotices, notificationRow, () => current('content',serial))].filter(Boolean));
  } catch (error) { if (current('content', serial)) target.replaceChildren(notice(message(error), '', openNotifications)); }
}

async function openDataInfo() {
  const serial = openContentPanel('数据说明');
  $('contentBody').replaceChildren(notice('正在获取来源说明…'));
  try {
    const result = await mobileApi.request('/meta', {signal:readSignal()});
    if (!current('content', serial)) return;
    $('contentBody').replaceChildren(notice(result.coverage_statement || '来源覆盖范围'),
      ...list(result.data.sources).map(s => node('p', 'content-paragraph', s.name + (s.fresh_to ? ' · 更新至 ' + s.fresh_to : ''))),
      ...list(result.data.not_connected).map(s => node('p', 'article-limitation', s.name + '：' + s.note)),
      ...(!list(result.data.sources).length ? [notice('暂未取得各来源的最新更新时间，请以文章中的资料日期为准。')] : []));
  } catch (error) { if (current('content', serial)) $('contentBody').replaceChildren(notice(message(error), '', openDataInfo)); }
}

// Poll only while visible and connected; a background tab must not accumulate requests.
function canRefreshFeed() {
  return !document.hidden && mobileApi.contentBackend && state.tab === 'pulse'
    && $('appBody').scrollTop <= 0 && !document.querySelector('.overlay-page.open')
    && !$('pulseSignalList').querySelector('list-tail[data-paged]');
}
setInterval(() => { if (canRefreshFeed()) void renderGeneratedFeed(true); }, 300000);

let noticeTimer, noticeDelay = 15000, lastNoticeSignature;
let noticePending = null;
let dismissedNotices = '';
function resetInAppNotifications() {
  clearTimeout(noticeTimer);
  noticePending?.abort();
  noticePending = null;
  lastNoticeSignature = undefined;
  noticeDelay = 15000;
  dismissedNotices = '';
  updateNotificationBadge(0);
  $('inAppNotice').hidden = true;
  $('inAppNotice').replaceChildren();
  void refreshInAppNotifications();
}

function updateNotificationBadge(total) {
  $('notificationDot').hidden = total <= 0;
  $('headerNotifications').setAttribute('aria-label', total > 0 ? '通知，' + total + ' 条未读' : '通知');
}

async function refreshInAppNotifications() {
  if (document.hidden || !mobileApi.connected || !mobileApi.contentBackend || noticePending !== null) return;
  clearTimeout(noticeTimer);
  noticePending = new AbortController();
  const {signal} = noticePending;
  try {
    const key = noticeStorageKey();
    const pending = pendingNoticeIds(key);
    const response = await mobileApi.request('/notifications', {
      signal, params: { unread_only:true, page_size:Math.min(100, pending.size + 1) }
    });
    if (signal.aborted) return;
    const unread = list(response.data?.items);
    const visible = unread.filter(n=>!pending.has(n.notice_id));
    const total = Math.max(0, Number(response.total || 0) - (unread.length - visible.length));
    const item = visible[0];
    void syncNoticeDeletes(key, pending, response.data?.can_dismiss === true, unread);
    const signature = item ? item.notice_id + ':' + total : '';
    noticeDelay = signature === lastNoticeSignature ? Math.min(120000, noticeDelay * 2) : 15000;
    lastNoticeSignature = signature;
    const banner = $('inAppNotice');
    banner.hidden = !item || signature === dismissedNotices;
    if (item) banner.replaceChildren(
      button(total === 1 ? item.title + ' · 查看' : '你有 ' + total + ' 条未读通知 · 查看', () => {
        dismissedNotices = signature; banner.hidden = true;
        closeProvenance(); closeObjectPage(); closeSearch(); closeMcpBuilder(); closeSettings(); closeScopePanel();
        openNotifications();
      }, 'text-button'),
      button('稍后', () => { dismissedNotices = signature; banner.hidden = true; }, 'text-button'));
    updateNotificationBadge(total);
  } catch (_) {
    if (!signal.aborted) noticeDelay = Math.min(120000, noticeDelay * 2);
  } finally {
    if (!signal.aborted) {
      noticePending = null;
      if (!document.hidden) noticeTimer = setTimeout(refreshInAppNotifications, noticeDelay);
    }
  }
}
document.addEventListener('visibilitychange', () => {
  clearTimeout(noticeTimer);
  if (!document.hidden) void refreshInAppNotifications();
});

let homeViews, readingTimer;
function sendActivities(ids, kind, dwell_ms) {
  if (!mobileApi.connected || mobileApi.demo) return;
  for (let i = 0; i < ids.length; i += 50) {
    const events = ids.slice(i, i + 50).map(doc_id => ({event_id:requestUuid(), doc_id, kind, dwell_ms}));
    void mobileApi.request('/me/events', {body:{events}}).catch(() => console.warn('未能记录阅读行为'));
  }
}
function sendActivity(id, kind, dwell_ms) {
  if (id) sendActivities([id], kind, dwell_ms);
}
function finishReading() {
  if (!readingTimer) return;
  const {id,start,account}=readingTimer;
  readingTimer=null;
  const ms=Math.min(3600000,Math.round(performance.now()-start));
  if (ms>=1000 && account===mobileApi.accountId)sendActivity(id,'dwell',ms);
}
document.addEventListener('visibilitychange',()=>{
  if(document.hidden) finishReading();
  else if ($('contentOverlay').classList.contains('open')) {
    const id=$('contentBody').querySelector('[data-document-id]:not(.withdrawn-document)')?.dataset.documentId;
    if (id) readingTimer={id,start:performance.now(),account:mobileApi.accountId};
  }
});
function stopGeneratedFeed() {
  homeViews?.disconnect();
  homeViews = null;
  return nextSerial('generated-feed');
}
let feedPending;
function renderGeneratedFeed(background = false) {
  if (state.tab !== 'pulse') return;
  const key = JSON.stringify([mobileApi.accountId, generatedFeed.column, generatedFeed.label]);
  if (feedPending?.key === key && current('generated-feed', feedPending.serial)) return feedPending.promise;
  const promise = loadGeneratedFeed(background).finally(() => {
    if (feedPending?.promise === promise) feedPending = null;
  });
  feedPending = {key, promise, serial:state.serials.get('generated-feed')};
  return promise;
}
async function loadGeneratedFeed(background) {
  const silent = background === true;
  let serial = silent ? state.serials.get('generated-feed') : stopGeneratedFeed();
  const target = $('pulseSignalList');
  const columns = Object.entries(readerColumns).map(([column_code, label]) => ({
    column_code, label, labels: mobileApi.homeColumns?.find(item => item.column_code === column_code)?.labels
  }));
  const selectedColumn = columns.find(item => item.column_code === generatedFeed.column);
  const columnNav = node('nav', 'reader-tabs home-columns', ...columns.map(item => {
    const selected = selectedColumn === item;
    const control = button(item.label, () => {
      selectFeedColumn(selected ? '' : item.column_code);
      renderGeneratedFeed();
    }, selected ? 'active' : '');
    control.setAttribute('aria-pressed', String(selected));
    return control;
  }));
  columnNav.setAttribute('aria-label', '首页栏目');
  const labels = node('div', 'entity-tags reader-filter-list', ...list(selectedColumn?.labels).map(label => {
    const selected = generatedFeed.label === label;
    const control = button(label, () => {
      generatedFeed.label = selected ? '' : label;
      renderGeneratedFeed();
    }, selected ? 'chip-filter active' : 'chip-filter');
    control.setAttribute('aria-pressed', String(selected));
    return control;
  }));
  const showHighlights = !selectedColumn;
  if (!silent) {
    $('pulseColumns').replaceChildren(columnNav);
    $('pulseHighlightsCard').hidden = true;
    target.replaceChildren(notice('加载快讯…'));
  }
  try {
    const params = { limit: 20 };
    if (selectedColumn) params.column = selectedColumn.column_code;
    if (selectedColumn && generatedFeed.label) params.label = generatedFeed.label;
    const feed = await mobileApi.request('/feed', {signal:readSignal('generated-feed'), params});
    if (!current('generated-feed', serial)) return;
    if (silent) {
      if (!canRefreshFeed() || !Array.isArray(feed.data?.items) || !statusHasDetails(feed)) return;
      serial = stopGeneratedFeed();
      $('pulseColumns').replaceChildren(columnNav);
    }
    if (Array.isArray(feed.data?.available_labels)) {
      for (const chip of [...labels.children]) {
        if (!feed.data.available_labels.includes(chip.textContent)) chip.remove();
      }
    }
    if (labels.childElementCount) $('pulseColumns').append(labels);
    const articles = list(feed.data?.items);
    if (showHighlights) {
      generatedFeed.recent = articles;
      renderPulseHighlights(articles);
    }
    const empty = selectedColumn && feed.status === 'normal'
      ? (generatedFeed.label || selectedColumn.label) + '暂无已发布的快讯。'
      : feed.message && feed.message !== 'ok' ? feed.message : '暂时没有可阅读的快讯。';
    const seen = new Set();
    function articleRow(item) {
      const id = item.doc_id || item.id;
      if (id && seen.has(id)) return null;
      const row = generatedArticleCard(item, {column: params.column});
      if (id) {
        seen.add(id);
        row.dataset.impressionId = id;
        homeViews?.observe(row);
      }
      return row;
    }
    if (window.IntersectionObserver && mobileApi.connected && !mobileApi.demo) {
      homeViews = new IntersectionObserver((entries, observer) => {
        if (document.hidden || !current('generated-feed', serial)) return;
        const ids = [];
        for (const entry of entries) {
          if (entry.intersectionRatio < 0.5) continue;
          observer.unobserve(entry.target);
          ids.push(entry.target.dataset.impressionId);
        }
        sendActivities(ids, 'impression');
      },{threshold:0.5});
    }
    const tail = listTail(feed.data?.next_cursor, async cursor => {
      tail.dataset.paged = 'true';
      const {data} = await mobileApi.request('/feed', {signal:readSignal('generated-feed'), params:{...params, cursor}});
      return {items:data.items, next:data.next_cursor};
    }, articleRow, () => current('generated-feed',serial));
    target.replaceChildren(...[
      feed.mock && notice('演示数据', 'coverage'),
      articles.length || tail ? node('div', 'card home-articles' + (selectedColumn ? ' filtered-articles' : ''),
        articles.map(articleRow), tail) : notice(empty),
      feed.data?.deferred_notice && notice(feed.data.deferred_notice, 'coverage')
    ].filter(Boolean));
  } catch (error) {
    if (!silent && current('generated-feed', serial)) target.replaceChildren(notice(message(error), '', renderGeneratedFeed));
  }
}

function briefFailureText(job) {
  if (job.error_code === 'evidence_insufficient') return '所选日期内的资料不足。可以扩大日期范围再试。';
  if (job.error_code === 'mcp_unavailable') return '暂时无法获取资料，请稍后重试。';
  if (job.error_code === 'task_timeout') return '这次生成用时过长，请重试或缩小问题范围。';
  return '这次没有生成快讯。你可以调整需求和日期后重试。';
}

function renderPulseHighlights(items) {
  const highlights = $('pulseHighlights');
  highlights.replaceChildren(...['regulatory', 'clinical'].map(column => {
    const story = items.find(item => item.column_code === column);
    if (!story) return null;
    const control = button('', () => openGeneratedArticle(story.doc_id || story.id), 'pulse-highlight');
    const count = discovery?.weekly_counts?.[column];
    const label = column === 'regulatory' ? '审评动态' : '研发进展';
    control.append(node('strong', '', count ? label + ' · 近七天' + count + '篇' : label), node('span', '', story.lead || story.summary || story.title));
    return control;
  }).filter(Boolean));
  $('pulseHighlightsCard').hidden = !!generatedFeed.column || !highlights.childElementCount;
}

// Keep one of the three bridge workers available for navigation and data requests.
const waitingImages = new Set();
let activeImages = 0;
function drainImages() {
  while (activeImages < 2 && waitingImages.size) {
    const target = waitingImages.values().next().value;
    waitingImages.delete(target);
    if (!target.isConnected) continue;
    activeImages++;
    target.load().finally(() => {
      activeImages--;
      drainImages();
    });
  }
}
const coverObserver = new IntersectionObserver(entries => {
  for (const {target, isIntersecting} of entries) {
    if (isIntersecting) target.enqueue();
    else if (!target.printing) waitingImages.delete(target);
  }
}, {rootMargin:'180px'});

customElements.define('article-cover', class extends HTMLElement {
  connectedCallback() {
    if (!this.ready && (this.handle || this.loadChart)) coverObserver.observe(this);
  }
  enqueue(printing = false) {
    if (this.ready || this.controller || !this.isConnected || !(this.handle || this.loadChart)) return;
    if (printing) this.printing = true;
    waitingImages.add(this);
    drainImages();
  }
  async load() {
    coverObserver.unobserve(this);
    this.controller = new AbortController();
    const {signal} = this.controller;
    try {
      if (this.loadChart) await this.loadChart(signal);
      else await loadMedia(this, this.handle, this.caption, {
        hideOnError: !this.showError, chartProof: this.chartProof, signal
      });
    } finally {
      if (!signal.aborted) {
        this.ready = true;
        this.controller = null;
      }
    }
  }
  disconnectedCallback() {
    coverObserver.unobserve(this);
    waitingImages.delete(this);
    this.controller?.abort();
    this.controller = null;
    this.printing = false;
  }
});

function generatedArticleCard(item, {column, searchPosition = 0} = {}) {
  const category = readerColumns[item.column_code];
  const selected = readerColumns[column];
  const image = item.cover_media;
  const chart = image?.kind === 'data_chart' && image.image_proof &&
    /^\/custom-topics\/charts\/[0-9a-f]{64}\.png$/.test(image.image_url);
  const handle = chart ? image.image_url : image?.handle || item.cover_media_sha256;
  const cover = handle ? Object.assign(node('article-cover', 'article-cover'), {
    handle, caption: image?.caption || '来源配图', chartProof: chart && image.image_proof
  }) : null;
  const open = button('', () => {
    if (searchPosition) closeSearch();
    openGeneratedArticle(item.doc_id || item.id, item.doc_type === 'report' || item.kind === 'topic_report');
  }, 'feed-article-button');
  open.setAttribute('aria-label', item.title);
  if (searchPosition) {
    const rank = node('span', 'search-recent-number', String(searchPosition));
    rank.setAttribute('aria-hidden', 'true');
    open.append(rank);
  }
  open.append(node('span', 'feed-article-text',
    node('strong', 'content-title', item.title),
    node('span', 'content-preview', item.lead || item.summary),
    node('span', 'content-tags', item.pinned && !item.withdrawn && pill('置顶', 'navy'),
      item.withdrawn ? pill('已撤回', 'clue') : item.has_correction && pill('已更正', 'clue'), item.is_demo && pill('合成测试', 'clue'),
      item.backfill && pill('近 14 天回补 '+(item.original_event_date||'')), item.verify_status === 'supported' ? pill('核验支持', 'fact') : checkBadge(item.verify_status),
      (item.card_kind === 'judgment' || item.kind === 'judgment') && pill('研判预警','judgment'),
      category && category !== selected && pill(category), item.card_kind === 'lead' && pill('前沿线索', 'clue'),
      item.preprint_notice && pill('预印本', 'clue'),
      ...list(item.tags).filter(t => t !== category && t !== selected &&
        !(item.preprint_notice && (t === '预印本' || t === item.preprint_notice))).slice(0,3).map(t => pill(t))),
    node('span', 'brief-card-meta inline-status',
      [item.byline || item.source_name || (searchPosition && readerColumns[item.column_code]), readerTime(item.published_at)].filter(Boolean).join(' · '))), cover || '');
  const card = node('article', 'card content-article feed-article', open);
  return card;
}

let contentRefreshCleanup = null;
function stopContentRefresh() {
  contentBackHandler = null;
  contentRefreshCleanup?.();
  contentRefreshCleanup = null;
}

// One visible screen owns one refresh loop; never overlap requests or keep polling a closed screen.
function refreshWhileVisible(active, refresh, {interval = 3000, immediate = true} = {}) {
  const controller = new AbortController();
  const {signal} = controller;
  let busy = false, timer, delay = interval;
  const tick = async () => {
    clearTimeout(timer);
    if (signal.aborted || busy || !active() || document.hidden) return;
    busy = true;
    try {
      // A transient failure backs off until the next successful refresh.
      delay = await refresh(signal) === false ? Math.min(60000, delay * 2) : interval;
    }
    finally {
      busy = false;
      if (!signal.aborted && active() && !document.hidden) timer = setTimeout(tick, delay);
    }
  };
  const resume = () => { if (document.hidden) clearTimeout(timer); else void tick(); };
  document.addEventListener('visibilitychange', resume);
  if (immediate) void tick();
  else if (!document.hidden) timer = setTimeout(tick, interval);
  return () => { controller.abort(); clearTimeout(timer); document.removeEventListener('visibilitychange', resume); };
}

let refreshListOnClose = true;
function openContentPanel(title, {refreshOnClose = true} = {}) {
  refreshListOnClose = refreshOnClose;
  finishReading();
  if (!readerRoutePending) readerTrail = [];
  readerRoutePending = false;
  stopContentRefresh();
  nextSerial('content');
  $('contentOverlay').classList.remove('brief-detail', 'report-detail');
  $('contentTitle').textContent = title;
  $('contentHeaderActions').replaceChildren();
  $('articleActionBar').hidden = true;
  $('articleActionBar').replaceChildren();
  $('contentBody').replaceChildren();
  $('contentBody').scrollTop = 0;
  openLayer('contentOverlay');
  return state.serials.get('content');
}

function closeContentPanel() {
  finishReading();
  const wasOpen = $('contentOverlay').classList.contains('open');
  const readBrief = $('contentOverlay').classList.contains('brief-detail') &&
    $('contentBody').querySelector('.reader-article:not(.withdrawn-document)');
  readerTrail = []; readerRoutePending = false;
  stopContentRefresh();
  nextSerial('content');
  closeLayer('contentOverlay');
  $('contentBody').replaceChildren();
  if (wasOpen && refreshListOnClose && mobileApi.contentBackend) {
    if (state.tab === 'pulse' && !readBrief) void renderGeneratedFeed();
    if (state.tab === 'topics') void renderReports();
  }
}

function readerProse(value) {
  // Compatibility for articles created before the editorial output rules.
  return String(value || '')
    .replace(/has_results\s*(?:为|[:=])\s*false/gi, '该来源未收录结果信息')
    .replace(/has_results\s*(?:为|[:=])\s*true/gi, '该来源已收录结果信息')
    .replace(/类别为\s*OTHER\b/g, '类别为其他类型');
}

function localArticles(kind) {
  return list(mobileApi.readLocal(profileKey(kind), []));
}

function saveLocalArticle(kind, item, keep = true) {
  const others = localArticles(kind).filter(record => record.id !== item.id || record.report !== item.report);
  mobileApi.writeLocal(profileKey(kind), (keep ? [item, ...others] : others).slice(0, 100));
}

async function openSavedArticles(kind, page = 1) {
  readerRoute('saved:' + kind, () => openSavedArticles(kind, page));
  const favorites = kind === 'favorites';
  const serial = openContentPanel(favorites ? '我的收藏' : kind === 'likes' ? '我的点赞' : '浏览历史');
  if (mobileApi.readerActions) {
    const target = $('contentBody');
    target.replaceChildren(notice('正在加载…'));
    try {
      const {data} = await mobileApi.request('/me/reading/' + kind, {signal:readSignal(), params:{page, limit:20}});
      if (!current('content', serial)) return;
      if (page > 1 && !data.items.length) return openSavedArticles(kind, page - 1);
      target.replaceChildren();
      let previousDate;
      const savedRow = item => {
        const day = readerTime(item.saved_at, true);
        const heading = kind === 'history' && day && day !== previousDate && node('h3', '', day);
        previousDate = day;
        return [heading, generatedArticleCard(item)].filter(Boolean);
      };
      target.append(...data.items.flatMap(savedRow));
      if (!data.items.length) target.append(notice(favorites ? '还没有收藏的资讯。' : kind === 'likes' ? '还没有点赞的资讯。' : '还没有浏览记录。'));
      const legacy = favorites ? localArticles('favorites') : [];
      if (legacy.length) {
        const migrate = button('导入本机收藏（' + legacy.length + '）', async () => {
          migrate.disabled = true;
          try {
            const result = await mobileApi.request('/me/favorites/import', {body:{ids:legacy.map(item => item.id)}});
            if (!current('content', serial)) return;
            const synced = new Set(result.data.ids);
            mobileApi.writeLocal(profileKey('favorites'), legacy.filter(item => !synced.has(item.id)));
            toast('已同步 ' + synced.size + ' 篇，无法访问的内容保留在本机');
            openSavedArticles('favorites');
          } catch (error) { toast(message(error)); migrate.disabled = false; }
        });
        target.prepend(migrate);
      }
      if (data.has_more) target.append(listTail(page+1, async page => {
        const {data} = await mobileApi.request('/me/reading/' + kind, {signal:readSignal(), params:{page,limit:20}});
        return {items:data.items, next:data.has_more ? page+1 : null};
      }, savedRow, () => current('content',serial)));
      if (kind === 'history' && data.items.length) $('contentHeaderActions').append(button('清空', async () => {
        try {
          await mobileApi.request('/me/history/clear', {body:{}});
          if (current('content', serial)) {
            mobileApi.writeLocal(profileKey('history'), []);
            openSavedArticles(kind);
          }
        } catch (error) { toast(message(error)); }
      }));
    } catch (error) {
      if (current('content', serial)) target.replaceChildren(notice(message(error), '', () => openSavedArticles(kind, page)));
    }
    return;
  }
  const records = localArticles(kind);
  const content = $('contentBody');
  content.append(notice('仅保存在当前设备。'),
    ...records.map(item => generatedArticleCard({ ...item, doc_type: item.report ? 'report' : 'article' })),
    !records.length ? notice(favorites ? '还没有收藏的资讯。' : '还没有浏览记录。') : '');
  if (records.length && !favorites) $('contentHeaderActions').append(button('清空', () => {
    try { mobileApi.writeLocal(profileKey(kind), []); openSavedArticles(kind); }
    catch (error) { toast(message(error)); }
  }));
}

async function shareArticle(article) {
  let text = [article.title, article.lead || article.summary].filter(Boolean).join('\n\n');
  if (mobileApi.readerTools && article.source === 'platform' && !article.withdrawn && !article.is_demo) {
    const serial = state.serials.get('content');
    try {
      const id = encodeURIComponent(article.doc_id || article.id);
      const {data} = await mobileApi.request('/docs/' + id + '/share', {body:{}});
      if (!current('content', serial)) return;
      text = text.slice(0, 12000) + '\n\n' + new URL(data.path, mobileApi.serverOrigin).href + '\n链接 7 天内有效';
    } catch (error) { toast(message(error)); return; }
  }
  try {
    if (window.AndroidMobile?.shareSummary && text.length <= 16000) {
      AndroidMobile.shareSummary(text);
      sendActivity(article.doc_id || article.id,'share');
      return;
    }
    if (typeof navigator.share === 'function') {
      await navigator.share({ title: article.title, text });
      sendActivity(article.doc_id || article.id,'share');
      return;
    }
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(text);
      toast('已复制分享内容');
      sendActivity(article.doc_id || article.id,'share');
      return;
    }
  } catch (error) { if (error.name === 'AbortError') return; }
  openShareText(article.doc_id || article.id, text);
}

function openShareText(id, text) {
  readerRoute('share:' + id, () => openShareText(id, text));
  openContentPanel('分享资讯');
  const copy = node('textarea', 'share-copy');
  copy.value = text;
  copy.readOnly = true;
  copy.setAttribute('aria-label', '标题和摘要');
  $('contentBody').append(notice('长按文字可复制标题和摘要。'), copy);
}

function renderArticleActions(article, item) {
  const sync = mobileApi.readerActions;
  async function update(control, kind, key) {
    control.disabled = true;
    try {
      const {data} = await mobileApi.request('/docs/' + encodeURIComponent(item.id) + '/' + kind + '/state',
        {body:{enabled: !article[key]}});
      article[key] = data.enabled;
      control.setAttribute('aria-pressed', String(data.enabled));
      if (key === 'favorited') syncFavorite();
    } catch (error) { toast(message(error)); }
    finally { control.disabled = false; }
  }
  const useful = button('', async () => {
    if (sync) return update(useful, 'likes', 'liked');
    useful.disabled = true;
    try { await saveDocumentFeedback(article, 'useful'); }
    catch (error) { toast(message(error)); }
    finally { useful.disabled = false; }
  });
  if (!sync) useful.dataset.useful = '';
  useful.setAttribute('aria-label', sync ? '点赞' : '有用');
  useful.replaceChildren(lineIcon('M7 21H3V10h4m0 11h11a2 2 0 0 0 2-1.6l1.5-7A2 2 0 0 0 19.5 10H15l.5-4A2 2 0 0 0 13 4l-6 8z'));
  useful.setAttribute('aria-pressed', String(sync ? article.liked : article.my_mark === 'useful'));
  const isSaved = () => sync ? article.favorited : localArticles('favorites').some(record => record.id === item.id && record.report === item.report);
  const favorite = button('', () => {
    if (sync) return update(favorite, 'favorites', 'favorited');
    try { saveLocalArticle('favorites', item, !isSaved()); syncFavorite(); }
    catch (error) { toast(message(error)); }
  });
  function syncFavorite() {
    const saved = isSaved();
    favorite.setAttribute('aria-label', saved ? '已收藏' : '收藏');
    favorite.setAttribute('aria-pressed', String(saved));
  }
  favorite.append(lineIcon('m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9z'));
  syncFavorite();
  const bar = $('articleActionBar');
  const feedback = button('反馈', () => {
    const panel = $('contentBody').querySelector('.document-feedback');
    panel?.scrollIntoView({ block: 'center' });
    panel?.querySelector('button')?.focus({ preventScroll: true });
  });
  feedback.setAttribute('aria-label', '反馈');
  feedback.replaceChildren(lineIcon('M20 11a8 8 0 0 1-8 8H8l-5 2 1.5-4A8 8 0 1 1 20 11ZM10 8a2 2 0 1 1 3 2c-.8.5-1 1-1 2m0 3h.01'));
  if (item.report) {
    const menu = node('details','report-menu');
    const trigger = node('summary','','•••');
    trigger.setAttribute('aria-label','更多操作');
    menu.append(trigger, node('div','report-menu-list', useful, favorite));
    menu.addEventListener('focusout', event => {
      if (event.relatedTarget && !menu.contains(event.relatedTarget)) menu.open = false;
    });
    $('contentHeaderActions').append(menu);
    bar.replaceChildren(documentFeedback(article));
  } else bar.replaceChildren(useful, favorite, feedback);
  bar.hidden = false;
}

function authorPublication(article, id, serial) {
  const publication = article.own_publication;
  if (!publication || article.withdrawn) return null;
  if (publication.status === 'withdrawn') return node('p', 'article-limitation', '已撤回公开快讯，私人原稿已保留。');
  if (publication.status !== 'published') return null;
  const account = mobileApi.accountId;
  const withdraw = button('撤回公开快讯', async () => {
    if (withdraw.disabled || account !== mobileApi.accountId || !current('content', serial)) return;
    if (!confirm('撤回《' + article.title + '》？\n快讯将从公开列表下架，私人原稿会保留。已读用户仍可查看标有撤回提示的历史正文。')) return;
    withdraw.disabled = true;
    withdraw.textContent = '撤回中…';
    try {
      const result = await mobileApi.request('/articles/' + encodeURIComponent(publication.id) + '/withdraw',
        {body:{expected_revision:publication.revision}});
      if (result.data?.status !== 'withdrawn') throw new Error('未能确认撤回结果，请刷新后查看。');
    } catch (error) {
      withdraw.disabled = false;
      withdraw.textContent = '撤回公开快讯';
      if (current('content', serial)) toast(message(error));
      return;
    }
    if (account !== mobileApi.accountId) return;
    toast('已撤回公开快讯，私人原稿已保留。');
    if (current('content', serial)) void openGeneratedArticle(id);
    if (state.tab === 'pulse') void refreshPulse();
  }, 'text-button');
  return node('div', 'author-publication', node('span', '', '你生成的快讯 · 已公开'), withdraw);
}

function briefParagraphs(block) {
  const text = String(block.text ?? block.markdown ?? '');
  if (block.type === 'markdown' || /\*\*|__/.test(text)) {
    const formatted = askMarkdown(text);
    formatted.querySelectorAll('p').forEach(p => p.classList.add('content-paragraph'));
    return [formatted];
  }
  // Some upstream cards contain the entire story in a single unformatted field.
  const paragraphs = [];
  for (const line of text.split(/\r?\n+/)) {
    if (!line.trim()) continue;
    let start = 0;
    for (const end of line.matchAll(/[。！？]+[”’」』）]*/g)) {
      const next = end.index + end[0].length;
      if (next - start < 80 || line.length - next < 40) continue;
      paragraphs.push(line.slice(start, next));
      start = next;
    }
    paragraphs.push(line.slice(start));
  }
  return paragraphs.map(part => node('p', 'content-paragraph', part));
}

async function openGeneratedArticle(id, report = false) {
  readerRoute('article:' + id, () => openGeneratedArticle(id, report));
  const serial = openContentPanel(report ? '专题报告' : '资讯详情');
  $('contentOverlay').classList.toggle('brief-detail', !report);
  $('contentOverlay').classList.toggle('report-detail', report);
  const target = $('contentBody');
  target.replaceChildren(notice('加载正文…'));
  try {
    const response = await mobileApi.request((report ? '/reports/' : '/articles/') + encodeURIComponent(id), {signal:readSignal()});
    if (!current('content', serial)) return;
    const article = response.data;
    const saved = { id, report, title: article.title, published_at: article.published_at };
    const references = [], byKey = new Map(), byCard = new Map(), byNumber = new Map();
    for (const citation of list(article.citations)) {
      const sources = list(citation.reader_sources);
      const numbers = [];
      for (const source of sources.length ? sources : [{ name: citation.label || '参考资料', version_id: citation.version_id }]) {
        const key = [source.url || source.name, source.version_id || source.published_at || '',
          source.url ? '' : source.title || ''].join('|');
        if (!byKey.has(key)) {
          const ref = { ...source, number: references.length + 1 };
          references.push(ref); byKey.set(key, ref);
        }
        numbers.push(byKey.get(key).number);
      }
      byCard.set(citation.card_id, numbers);
      if (citation.id) byCard.set(citation.id, numbers);
      const originalNumber = Number(citation.citation_no || /^c(\d+)$/.exec(citation.id || '')?.[1]);
      if (originalNumber) byNumber.set(originalNumber, [...new Set(numbers)]);
    }
    const clean = !report && article.evidence_sections?.length > 0;
    const sections = clean ? [] : Array.isArray(article.blocks) ? renderDocumentBlocks(article, byCard, byNumber) : list(article.sections).map(section => {
      const citationState = { signature: '' };
      return node('section', 'article-section',
        section.heading && node('h3', '', section.heading),
        ...String(section.text || '').split(/\n+/).filter(text => text.trim())
          .map(text => node('p', 'content-paragraph',
            ...citedProse(text, section.citation_ids, byCard, byNumber, sourceButton, citationState))));
    });
    const citations = references.map(source => {
      const detail = node('details', 'content-citation',
        node('summary', '', '[' + source.number + '] ' + (source.name || '参考资料')),
        source.title && node('p', '', source.title),
        !source.title && !source.url && node('p', '', '本文依据所引用的研究资料整理。'),
        source.published_at && node('p', 'article-source-date', '资料发布日期：' + readerTime(source.published_at)));
      try {
        const url = new URL(source.url);
        if (['https:', 'http:'].includes(url.protocol) && !url.username && !url.password) {
          const link = node('a', 'article-source-link', '阅读原文 ↗');
          link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
          detail.append(link);
        }
      } catch (_) { /* Sources without a public URL remain named references. */ }
      if (source.version_id) detail.append(button('查看来源资料', () => openProvenance(source.version_id)));
      detail.id = 'citation-' + source.number;
      return detail;
    });
    const mentions = list(article.unlinked_mentions), omitted = article.commentary_stats?.folded_mention_count || 0;
    const hasNotes = mentions.length || omitted > 0 || list(article.entity_tags).length || list(article.confidence_parts).length;
    const sources = citations.length ? node(report ? 'details' : 'footer', 'article-sources',
      node(report ? 'summary' : 'h3', '', '参考文献'), ...citations) : null;
    const related = article.column_code && generatedFeed.recent
      .filter(item => (item.doc_id || item.id) !== id && item.column_code === article.column_code).slice(0, 2);
    const feedback = documentFeedback(article);
    function showEvidence() {
      if (target.querySelector('.brief-evidence')) return;
      sendActivity(id,'evidence');
      const dialog = node('dialog', 'brief-evidence');
      const layer = node('div', 'brief-evidence-layer', dialog);
      dialog.setAttribute('aria-label','查看证据');
      dialog.append(...article.evidence_sections.filter(group => group.title !== '联网出处' || !list(article.citations).some(c=>c.evidence?.web_references?.length)).map(group => node('section','article-section',
          node('h3','',group.title),...list(group.lines).map(line => node('p','content-paragraph',line)))));
      for (const citation of list(article.citations)) {
        for (const ref of list(citation.evidence?.web_references)) {
          const link=socialSource(ref.url);
          if (!link) continue;
          link.textContent=ref.label+' · '+new URL(ref.url).hostname+' ↗';
          dialog.append(node('section','article-section',link,
            ref.quote && node('p','content-paragraph',ref.quote)));
        }
      }
      for(const ref of list(article.citations).filter(c=>c.card_id?.startsWith('crd_'))) {
        dialog.append(button('事实报错 · '+ref.label+' ['+ref.citation_no+']',async event=>{
          const control=event.currentTarget;
          control.disabled=true;
          try {
            await mobileApi.request('/docs/'+encodeURIComponent(id)+'/feedback',
              {body:{mark:'wrong',card_id:ref.card_id}});
            control.textContent='已提交核查';
          } catch(error) { control.disabled=false; toast(message(error)); }
        },'text-button'));
      }
      if (sources) dialog.append(sources);
      const trigger = document.activeElement;
      const dismiss = () => {
        if (contentBackHandler === dismiss) contentBackHandler = null;
        layer.remove();
        trigger?.focus({preventScroll:true});
        return true;
      };
      layer.addEventListener('click', event => {
        if (event.target === layer) dismiss();
      });
      contentBackHandler = dismiss;
      // show() can scroll to the first focusable link or feedback action far below the first evidence.
      dialog.open = true;
      target.append(layer);
      dialog.focus({preventScroll:true});
      dialog.scrollTop = 0;
    }
    const body = node('article', 'reader-article' + (report ? ' reader-report' : '') + (article.withdrawn ? ' withdrawn-document' : ''),
      report && node('div', 'article-kicker', '专题研究'),
      node('h2', '', article.title),
      ...(article.is_demo || response.mock ? [notice('演示数据：用于验收流程，不代表真实行业事件。', 'coverage')] : []),
      node('div', 'article-meta',
        !report && readerColumns[article.column_code] && pill(readerColumns[article.column_code], 'navy'),
        article.preprint_notice && pill('预印本', 'clue'),
        article.published_at && (report ? '发布于 ' + readerTime(article.published_at) + '（北京时间）' : readerTime(article.published_at))),
      !report && authorPublication(article, id, serial),
      !report && article.byline && !article.withdrawn && node('div', 'article-meta',
        '原作者 · ' + article.byline, socialSource(article.original_url)),
      ...documentNotices(article),
      !clean && (article.lead || article.summary) && node('p', 'content-summary', readerProse(article.lead || article.summary)),
      ...(list(article.coverage?.gaps).length && !list(article.blocks).some(block => block.type === 'coverage_note')
        ? [node('p', 'article-limitation', '部分问题尚需更多资料支持，请结合现有证据阅读。')] : []),
      ...(list(article.toc).length ? [node('details', 'reader-options article-toc', node('summary', '', '目录'), ...article.toc.map(t => button(t.text, () => document.getElementById('block-' + t.block_id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 'text-button')))] : []),
      ...(clean ? list(article.blocks).flatMap(block =>
        ['paragraph','markdown'].includes(block.type) ? briefParagraphs(block) :
          ['figure','judgment_box'].includes(block.type) ? renderDocumentBlocks({ ...article, blocks: [block] }, byCard, byNumber) : []) : sections),
      !clean && sources,
      !clean && hasNotes > 0 && node('details','article-reading-notes',node('summary','','补充资料'),
        mentions.length > 0 && node('p','article-limitation','文中另提及 ' + mentions.join('、')),
        omitted > 0 && node('p','article-limitation','另有 ' + omitted + ' 位提及。评议人数不代表事实可靠程度。'),
        entityTagChips(article.entity_tags),documentConfidence(article)),
      !report && related?.length > 0 && node('section', 'article-related', node('h3', '', '相关推荐'),
        ...related.map(item => generatedArticleCard(item))),
      !report && feedback,
      mobileApi.readerTools && !article.withdrawn && button('文字反馈', () => openTextFeedback(article.doc_id || article.id)),
      button('↑ 返回顶部', () => target.scrollTo({ top: 0 }), 'text-button article-back-top'),
      ...(report ? list(article.exportable_formats).filter(f => ['md', 'docx'].includes(f)).map(format => button('导出 ' + format.toUpperCase(), async () => {
        try { await mobileApi.request('/reports/' + encodeURIComponent(id) + '/export', { params: { format } }); toast('已导出，请在下载目录查看。'); }
        catch (error) { toast(message(error)); }
      })) : []));
    body.dataset.documentId = article.doc_id || article.id;
    if (report) {
      const toc = body.querySelector('.article-toc');
      if (toc) toc.open = true;
    }
    if (!report && references.length === 1) {
      for (const link of body.querySelectorAll('.content-paragraph .article-footnote')) {
        if (!link.closest('.article-block-sources')) link.textContent = '来源';
      }
    }
    target.replaceChildren(body);
    if (!document.hidden && !article.withdrawn) readingTimer={id,start:performance.now(),account:mobileApi.accountId};
    if (!report && mobileApi.readerActions && article.column_code) {
      const section = node('section', 'article-related', node('h3', '', '同栏目快讯'));
      const loadMore = async page => {
        const {data} = await mobileApi.request('/docs/' + encodeURIComponent(id) + '/related', {signal:readSignal(), params:{page}});
        if (!current('content', serial) || !data.items.length) return;
        if (page === 1) {
          body.querySelector('.article-related')?.remove();
          feedback.before(section);
        }
        section.append(...data.items.map(item => generatedArticleCard(item)));
        if (data.has_more) {
          const more = button('更多相关快讯', async () => {
            more.disabled = true;
            try { await loadMore(page + 1); more.remove(); }
            catch (error) { more.disabled = false; if (current('content', serial)) toast(message(error)); }
          });
          section.append(more);
        }
      };
      loadMore(1).catch(() => { /* Keep the feed recommendations on failure. */ });
    }
    try { if (!mobileApi.readerActions) saveLocalArticle('history', saved); }
    catch (error) { toast(message(error)); }
    {
      const actions = $('contentHeaderActions');
      function addAction(label, path, action) {
        const control = button('', action);
        control.setAttribute('aria-label', label);
        control.append(lineIcon(path));
        actions.append(control);
      }
      if (report) ReportPdf.addHeaderAction(actions, {title:article.title, root:body});
      if (clean || sources) addAction(clean ? '查看证据' : '参考文献', 'M6 3h8l5 5v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1Zm8 0v6h5M8 13h8m-8 4h8', () => {
        if (clean) return showEvidence();
        if (report) sources.open = true;
        sources.scrollIntoView({ block: 'start' });
      });
      addAction('分享', 'm14 4 7 7-7 7v-5c-5 0-8 2-11 6 0-7 4-11 11-11z', () => shareArticle(article));
    }
    renderArticleActions(article, saved);
  } catch (error) {
    if (current('content', serial)) target.replaceChildren(notice(message(error), '', () => openGeneratedArticle(id, report)));
  }
}

function requestJobStage(id, signal) {
  return mobileApi.request('/jobs/' + encodeURIComponent(id) + '/status', {signal, params:{stage_only:true}});
}

async function waitForContentJob(id, signal, update) {
  while (!signal.aborted) {
    if (document.hidden) { await new Promise(resolve => setTimeout(resolve, 2000)); continue; }
    let response;
    try { response = await requestJobStage(id, signal); }
    catch (error) {
      if (signal.aborted) return null;
      if (error.retryable === false) throw error;
      update('暂时无法更新进度，正在重新连接；任务不会因此取消。');
      await new Promise(resolve => setTimeout(resolve, 5000));
      continue;
    }
    if (signal.aborted) return null;
    const job = response.data;
    if (job.status === 'succeeded') return (await mobileApi.request('/jobs/' + encodeURIComponent(id), {signal})).data;
    if (job.status === 'failed') throw new Error(job.error_message || '生成失败，详见任务记录。');
    update(jobStageLabel(job));
    await new Promise(resolve => setTimeout(resolve, 2000));
  }
  return null;
}

function jobStageLabel(job) {
  if (job.status === 'queued') return '正在排队，等待开始处理';
  return ({ starting:'正在准备研究任务', planning:'正在整理研究问题', research:'正在检索相关资料',
    prepare:'正在整理研究材料', draft:'正在撰写正文', review:'正在检查内容与引用', persist:'正在保存结果'
  })[job.progress?.stage] || '正在处理资料，请稍候';
}

function processingStatus(text) {
  const spinner = node('span', 'processing-spinner'); spinner.setAttribute('aria-hidden', 'true');
  return node('div', 'processing-line', spinner, node('span', '', text));
}

function showTaskSubmitted(job = {}, kind = 'brief') {
  stopContentRefresh();
  const serial = state.serials.get('content');
  const heading = node('strong', 'processing-heading', '任务已提交');
  const line = processingStatus(jobStageLabel(job));
  line.setAttribute('role', 'status');
  const hint = node('p', 'inline-status', '进度会自动更新，查询资料可能需要一些时间。');
  const actions = node('div', 'form-row content-actions', button(kind === 'brief' ? '返回快讯' : '返回我的专题', () => goToMyContent(kind), 'primary-btn'),
    button('查看任务记录', openContentJobs));
  const card = node('section', 'card processing-card', heading, line, hint);
  $('contentBody').replaceChildren(card,
    notice('任务已提交。你可以先浏览其他内容，生成成功后会在应用内通知你。'), actions);
  if (!job.job_id) return;
  let finished = false;
  contentRefreshCleanup = refreshWhileVisible(() => current('content', serial) && !finished, async signal => {
    try {
      const response = await requestJobStage(job.job_id, signal);
      if (signal.aborted || !current('content', serial)) return;
      const latest = response.data;
      finished = ['succeeded', 'failed'].includes(latest.status);
      card.classList.toggle('processing-failed', latest.status === 'failed');
      if (finished) {
        line.replaceChildren(node('span', 'processing-result', latest.status === 'succeeded' ? '✓' : '!'),
          node('span', '', latest.status === 'succeeded' ? '内容已生成，可以阅读了' : '本次任务未生成内容'));
        heading.textContent = latest.status === 'succeeded' ? '已完成' : '未生成';
        hint.textContent = latest.status === 'failed'
          ? kind === 'brief' ? briefFailureText(latest) : latest.error_message || '请到任务记录查看原因。'
          : '结果已保存，也可稍后从通知或任务记录查看。';
        if (kind === 'compile' && latest.status === 'succeeded') actions.replaceChildren(
          resumeTopicButton(job.job_id, signal, 'primary-btn'), button('先去浏览', closeContentPanel));
        else if (latest.result_id && latest.status === 'succeeded') actions.replaceChildren(
          button('查看内容', () => openGeneratedArticle(latest.result_id, kind === 'topic_report'), 'primary-btn'),
          button('先去浏览', closeContentPanel));
        void refreshInAppNotifications();
      } else {
        heading.textContent = latest.status === 'queued' ? '等待处理' : '正在生成';
        line.lastChild.textContent = jobStageLabel(latest);
        hint.textContent = '正在自动更新进度，无需重复提交；你也可以先去浏览。';
      }
    } catch (error) {
      if (signal.aborted || !current('content', serial)) return;
      if (error.retryable === false) {
        finished = true;
        card.replaceChildren(node('strong', 'processing-heading', '无法查询任务进度'), notice(message(error)));
      } else hint.textContent = '暂时无法更新进度，正在重新连接；任务不会因此取消。';
    }
  });
}

async function generateTopicReport(id) {
  const serial = openContentPanel('运行专题');
  const status = processingStatus('正在提交任务…');
  $('contentBody').replaceChildren(status);
  try {
    const response = await mobileApi.request('/topics/' + encodeURIComponent(id) + '/runs', { body: {} });
    if (current('content', serial)) {
      showTaskSubmitted(response.data, 'topic_report');
    }
  } catch (error) {
    if (current('content', serial)) { status.textContent = message(error); status.classList.add('content-failure'); }
  }
}

function topicScheduleLabel(schedule = {}) {
  if (schedule.last_status === 'invalid_skill') return '定时生成已暂停，研究配置需要管理员更新。';
  if (!schedule.enabled) return '定时生成未开启；可手动运行专题。';
  const frequency = schedule.frequency === 'daily' ? '每天' : '每周' + '一二三四五六日'[schedule.weekday ?? 0];
  const time = String(schedule.hour ?? 9).padStart(2, '0') + ':' + String(schedule.minute ?? 0).padStart(2, '0');
  const waiting = ({waiting_previous:'上一轮仍在处理，完成后再安排。',waiting_capacity:'任务较多，正在等待提交。'})[schedule.last_status] || '';
  return frequency + ' ' + time + '（北京时间），查询最近 ' + (schedule.lookback_days || 7) + ' 天。' +
    (waiting || (schedule.next_run_at ? '下次计划：' + readerTime(schedule.next_run_at) + '。' : ''));
}

async function openTopicSchedule(id) {
  readerRoute('schedule:' + id, () => openTopicSchedule(id));
  const base = '/topics/' + encodeURIComponent(id);
  const serial = openContentPanel('定时生成');
  const target = $('contentBody');
  target.replaceChildren(notice('正在加载定时设置…'));
  try {
    const response = await mobileApi.request(base, {signal:readSignal(), params: {limit:1} });
    if (!current('content', serial)) return;
    if (response.data.source !== 'user') { target.replaceChildren(notice('平台专题的生成计划由管理员设置。')); return; }
    const schedule = response.data.schedule || {};
    const enabled = node('input'); enabled.type = 'checkbox'; enabled.checked = Boolean(schedule.enabled);
    const frequency = choiceButton('执行频率', [['daily','每天'],['weekly','每周']], schedule.frequency || 'weekly', 'form-field');
    frequency.id = 'scheduleFrequency';
    const weekday = choiceButton('星期', [...'一二三四五六日'].map((day, index) => [index, '星期' + day]),
      schedule.weekday ?? 0, 'form-field');
    weekday.id = 'scheduleWeekday';
    const time = node('input', 'form-field'); time.type = 'time'; time.id = 'scheduleTime';
    time.value = String(schedule.hour ?? 9).padStart(2,'0') + ':' + String(schedule.minute ?? 0).padStart(2,'0');
    const lookback = node('input', 'form-field'); lookback.type = 'number'; lookback.min = '1'; lookback.max = '365';
    lookback.id = 'scheduleLookback'; lookback.value = String(schedule.lookback_days || response.data.lookback_days || 7);
    const field = (label, input) => { const el = node('label', 'form-label', label); el.htmlFor = input.id; return node('div', '', el, input); };
    const dayField = field('星期', weekday);
    frequency.onchange = () => { dayField.hidden = frequency.value !== 'weekly'; };
    frequency.onchange();
    const status = node('div', 'notice content-form-status'); status.setAttribute('role', 'status');
    const save = button('保存定时设置', async () => {
      const days = Number(lookback.value);
      if (!/^\d{2}:\d{2}$/.test(time.value) || !Number.isInteger(days) || days < 1 || days > 365) {
        status.textContent = '请选择有效时间，查询范围为 1～365 天。'; return;
      }
      const [hour, minute] = time.value.split(':').map(Number);
      save.disabled = true; status.textContent = '正在保存…';
      try {
        const result = await mobileApi.request(base + '/schedule', {body:{
          enabled:enabled.checked, frequency:frequency.value, weekday:Number(weekday.value), hour, minute, lookback_days:days
        }});
        if (!current('content', serial)) return;
        target.replaceChildren(notice('已保存。' + topicScheduleLabel(result.data.schedule)),
          button('返回专题', () => {
            closeContentPanel(); selectTopic(id);
          }, 'primary-btn'));
      } catch (error) {
        if (current('content', serial)) { status.textContent = message(error); save.disabled = false; }
      }
    }, 'primary-btn');
    target.replaceChildren(node('h3', '', response.data.label),
      node('label', 'form-label', enabled, ' 开启定时生成'), field('执行频率', frequency), dayField,
      field('提交时间（北京时间）', time), field('每次查询最近多少天', lookback),
      notice('到点后自动提交，完成时间取决于排队和资料量。每次按这里的最近天数查询，替代原需求中的日期范围；成功生成后通过应用内通知提醒。'),
      notice('上一轮尚未完成时会等待；服务恢复后只安排最近一期。关闭定时不会取消已提交的任务。'),
      save, status);
  } catch (error) {
    if (current('content', serial)) target.replaceChildren(notice(message(error), '', () => openTopicSchedule(id)));
  }
}

async function openContentJobs() {
  const serial = openContentPanel('任务记录', {refreshOnClose:false});
  const target = $('contentBody');
  const status = node('div', 'inline-status', '正在加载任务…');
  status.setAttribute('role', 'status');
  const container = node('div', 'job-list');
  const cache = new Map();
  let stopped = false;
  target.replaceChildren(status, container);
  contentRefreshCleanup = refreshWhileVisible(() => current('content', serial) && !stopped, async signal => {
    try {
      const response = await mobileApi.request('/jobs', {signal});
      if (signal.aborted || !current('content', serial)) return;
      const jobs = list(response.data), keep = new Set();
      const hasPending = jobs.some(job => job.status === 'queued' || job.status === 'running');
      jobs.forEach((job, index) => {
        keep.add(job.job_id);
        const snapshot = JSON.stringify([job.kind, job.status, job.window, job.error_message, job.created_at, job.result_id]);
        let entry = cache.get(job.job_id);
        if (!entry || entry.snapshot !== snapshot) {
          const pending = ['queued', 'running'].includes(job.status);
          const label = ({ queued: '排队中', running: '处理中', succeeded: '已完成', failed: '未生成' })[job.status] || '状态待更新';
          const row = node('article', 'card content-article',
            node('strong', '', ({ compile: '专题编译', brief: '快讯生成', topic_report: '专题运行' })[job.kind] || job.kind),
            pending ? processingStatus(label) : node('p', '', label),
            job.window && node('p', 'job-window', '事件范围：' + eventWindowLabel(job.window)),
            node('div', 'inline-status', job.error_message || commentaryTime(job.created_at)),
            pending && button('查看进度', () => { openContentPanel('任务进度', {refreshOnClose:false}); showTaskSubmitted(job, job.kind); }),
            job.result_id && button('查看内容', () => openGeneratedArticle(job.result_id, job.kind === 'topic_report')),
            job.kind === 'compile' && job.status === 'succeeded' && resumeTopicButton(job.job_id, signal));
          if (entry) entry.row.replaceWith(row);
          entry = { snapshot, row }; cache.set(job.job_id, entry);
        }
        // Keep unchanged rows in place so refreshing does not reset focus or animations.
        if (container.children[index] !== entry.row) container.insertBefore(entry.row, container.children[index] || null);
      });
      for (const [id, entry] of cache) if (!keep.has(id)) { entry.row.remove(); cache.delete(id); }
      status.textContent = hasPending ? '有任务正在处理，状态会自动更新。' : jobs.length ? '' : '暂无任务。';
      // Failed, cancelled, and completed rows are terminal: refresh once and then stop
      // instead of keeping a failed job on a background timer.
      if (!hasPending) stopped = true;
    } catch (error) {
      if (signal.aborted || !current('content', serial)) return;
      if (error.retryable === false) {
        stopped = true;
        container.replaceChildren();
        status.replaceChildren(notice(message(error), '', openContentJobs));
      } else status.textContent = '暂时无法更新任务，正在重新连接；任务不会因此取消。';
    }
  }, {interval:5000});
}

function resumeTopicButton(id, signal, css) {
  const control = button('继续保存专题', async () => {
    if (control.disabled || signal.aborted) return;
    control.disabled = true;
    try {
      const response = await mobileApi.request('/jobs/' + encodeURIComponent(id), {signal});
      if (signal.aborted || !control.isConnected) return;
      const recipe = response.data?.result;
      if (!recipe?.recipe_id || !recipe.recipe?.objective?.trim()) return toast('配方尚未就绪');
      closeContentPanel();
      openMcpBuilder(recipe.recipe.objective);
      renderRecipePreview(recipe, $('mcpPromptInput').value.trim(), response);
    } catch (error) {
      if (!signal.aborted && control.isConnected) toast(message(error));
    } finally {
      control.disabled = false;
    }
  }, css);
  return control;
}
