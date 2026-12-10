'use strict';

function libraryBody(target, ...children) { target.replaceChildren(...children.filter(Boolean)); }

async function openBriefChannels(offset = 0) {
  readerRoute('channels:' + offset, () => openBriefChannels(offset));
  const serial = openContentPanel('定制快讯'), body = $('contentBody');
  body.replaceChildren(notice('加载定制快讯…'));
  try {
    const response = await mobileApi.request('/brief-channels', { params: { offset, limit: 20 } });
    if (!current('content', serial)) return;
    libraryBody(body, node('div', 'form-row content-actions',
      button('新建快讯', () => openResearchComposer('brief'), 'primary-btn'), button('从推荐主题选择', () => openTopicLibrary('brief'))),
      notice('保存关注的问题，之后直接生成，也可以设置每天或每周定时生成。'),
      ...list(response.data.items).map(item => node('article', 'card content-article',
        button(item.title, () => openBriefChannel(item.topic_id), 'text-button content-title'),
        node('p', 'content-preview', item.prompt), node('p', 'inline-status', topicScheduleLabel(item.schedule)),
        button('查看与设置', () => openBriefChannel(item.topic_id)))),
      !list(response.data.items).length && notice('还没有定制快讯，可以新建或采用推荐主题。'),
      node('div', 'form-row content-actions', offset > 0 && button('上一页', () => openBriefChannels(Math.max(0, offset - 20))),
        response.data.next_offset != null && button('下一页', () => openBriefChannels(response.data.next_offset))));
  } catch (error) { if (current('content', serial)) body.replaceChildren(notice(message(error), '', () => openBriefChannels(offset))); }
}

function libraryField(label, input, id) {
  input.id = id;
  const caption = node('label', 'form-label', label); caption.htmlFor = id;
  return node('div', '', caption, input);
}

function editBriefChannel(existing = {}) {
  readerRoute('edit-channel:' + (existing.topic_id || ''), () => editBriefChannel(existing));
  const serial = openContentPanel(existing.topic_id ? '编辑定制快讯' : '新建定制快讯');
  const title = node('input', 'form-field'); title.maxLength = 200; title.value = existing.title || '';
  title.placeholder = '例如：ADC 监管动态';
  const prompt = node('textarea', 'form-field'); prompt.rows = 5; prompt.maxLength = 4000; prompt.value = existing.prompt || '';
  prompt.placeholder = '关注哪些对象、哪些变化，希望快讯回答什么问题？';
  const days = node('input', 'form-field'); days.type = 'number'; days.min = 1; days.max = 365; days.value = existing.lookback_days || 7;
  const status = node('div', 'notice content-form-status'); status.setAttribute('role', 'status');
  const save = button('保存定制快讯', async () => {
    const lookback = Number(days.value);
    if (!title.value.trim() || prompt.value.trim().length < 2 || !Number.isInteger(lookback) || lookback < 1 || lookback > 365) {
      status.textContent = '请填写名称和关注问题，最近天数为 1～365 天。'; return;
    }
    save.disabled = true; save.classList.add('is-working');
    try {
      const response = await mobileApi.request('/brief-channels' + (existing.topic_id ? '/' + encodeURIComponent(existing.topic_id) : ''), { body: {
        title: title.value.trim(), prompt: prompt.value.trim(), lookback_days: lookback, scope: existing.scope || {},
        ...(existing.topic_id ? { expected_revision: existing.config_revision } : {})
      }});
      if (current('content', serial)) openBriefChannel(response.data.topic_id);
    } catch (error) {
      if (current('content', serial)) { status.textContent = message(error); save.disabled = false; save.classList.remove('is-working'); }
    }
  }, 'primary-btn');
  $('contentBody').replaceChildren(libraryField('名称', title, 'channelTitle'), libraryField('关注的问题', prompt, 'channelPrompt'),
    libraryField('手动生成时查询最近多少天', days, 'channelLookback'),
    notice('保存后不会立即生成。定时生成可在下一页单独开启；定时使用它自己的日期范围。'), save, status);
}

async function openBriefChannel(id, cursors = [null]) {
  readerRoute('channel:' + id + ':' + cursors.length, () => openBriefChannel(id, cursors));
  const serial = openContentPanel('定制快讯'), body = $('contentBody');
  body.replaceChildren(notice('加载定制快讯…'));
  try {
    const response = await mobileApi.request('/brief-channels/' + encodeURIComponent(id), { params: cursors.at(-1) ? { cursor: cursors.at(-1) } : {} });
    if (!current('content', serial)) return;
    const item = response.data;
    libraryBody(body, button('← 关注与自动更新', () => openMySubscriptions('brief')), node('h2', '', item.title),
      node('p', 'content-paragraph', item.prompt), node('p', 'inline-status', '手动生成查询最近 ' + item.lookback_days + ' 天'),
      node('div', 'form-row content-actions', button('生成新快讯', () => generateTopicReport(id, 'brief'), 'primary-btn'),
        button('自动更新设置', () => openTopicSchedule(id, 'brief')), button('修改需求', () => editBriefChannel(item))),
      node('p', 'inline-status', topicScheduleLabel(item.schedule)),
      item.origin_topic_id && button('查看来源主题的已有内容', () => openLibraryTopic(item.origin_topic_id)),
      node('h3', '', '已生成的快讯'), ...list(item.reports?.items).map(generatedArticleCard),
      !list(item.reports?.items).length && notice('尚未生成。点击“生成新快讯”，或开启自动更新。'),
      node('div', 'form-row content-actions', cursors.length > 1 && button('上一页', () => openBriefChannel(id, cursors.slice(0, -1))),
        item.reports?.next_cursor && button('下一页', () => openBriefChannel(id, [...cursors, item.reports.next_cursor]))));
  } catch (error) { if (current('content', serial)) body.replaceChildren(notice(message(error), '', () => openBriefChannel(id, cursors))); }
}

async function openTopicLibrary(kind = 'brief', query = '', offset = 0) {
  readerRoute('library:' + kind + ':' + query + ':' + offset, () => openTopicLibrary(kind, query, offset));
  const serial = openContentPanel(kind === 'brief' ? '推荐快讯主题' : '推荐专题'), body = $('contentBody');
  const search = node('input', 'form-field'); search.value = query; search.maxLength = 100; search.placeholder = '按对象或主题关键词查找';
  const form = node('form', '', libraryField('查找主题', search, 'libraryQuery'), button('查找', () => openTopicLibrary(kind, search.value.trim())));
  form.onsubmit = event => { event.preventDefault(); openTopicLibrary(kind, search.value.trim()); };
  body.replaceChildren(form, notice('加载推荐主题…'));
  try {
    const response = await mobileApi.request('/topic-library', { params: { kind, q: query, offset, limit: 20 } });
    if (!current('content', serial)) return;
    libraryBody(body, form, notice('点开主题直接阅读，关注后接收新文章提醒。'),
      ...list(response.data.items).map(item => node('article', 'card content-article',
        button(item.title, () => openLibraryTopic(item.topic_id), 'text-button content-title'),
        node('p', 'content-preview', item.prompt), node('p', 'inline-status', item.recommendation_reason),
        item.latest_published_at && node('p', 'inline-status', '最近发布：' + readerTime(item.latest_published_at)),
        button('查看主题与已有内容', () => openLibraryTopic(item.topic_id)))),
      !list(response.data.items).length && notice('暂无匹配的推荐主题。'),
      node('div', 'form-row content-actions', offset > 0 && button('上一页', () => openTopicLibrary(kind, query, Math.max(0, offset - 20))),
        response.data.next_offset != null && button('下一页', () => openTopicLibrary(kind, query, response.data.next_offset))));
  } catch (error) { if (current('content', serial)) body.replaceChildren(form, notice(message(error), '', () => openTopicLibrary(kind, query, offset))); }
}

async function adoptLibraryTopic(id, active = () => true) {
  const response = await mobileApi.request('/topic-library/' + encodeURIComponent(id) + '/adopt', { body: {} });
  if (!active()) return;
  toast(response.data.schedule?.enabled ? '已在我的定制中，可查看生成计划。' : '已加入我的定制，可按需开启定时生成。');
  if (response.data.kind === 'brief') openBriefChannel(response.data.topic_id);
  else { closeContentPanel(); selectTopic(response.data.topic_id); }
}

async function openLibraryTopic(id, cursors = [null]) {
  readerRoute('library-topic:' + id + ':' + cursors.length, () => openLibraryTopic(id, cursors));
  const serial = openContentPanel('推荐主题'), body = $('contentBody');
  body.replaceChildren(notice('加载主题内容…'));
  try {
    const response = await mobileApi.request('/topics/' + encodeURIComponent(id), { params: { limit: 20, ...(cursors.at(-1) ? { cursor: cursors.at(-1) } : {}) } });
    if (!current('content', serial)) return;
    const item = response.data;
    if (item.source !== 'platform') { body.replaceChildren(notice('该主题不在推荐池中。')); return; }
    const customize = button('按我的需求生成', () => openResearchComposer(item.kind, item));
    const follow = button(item.subscribed ? '已关注 · 取消' : '关注', async () => {
      follow.disabled = true;
      try {
        await mobileApi.request('/topics/' + encodeURIComponent(id) + '/subscribe', { body: { push: !item.subscribed } });
        if (current('content', serial)) openLibraryTopic(id, cursors);
      } catch (error) { if (current('content', serial)) { toast(message(error)); follow.disabled = false; } }
    }, 'primary-btn');
    libraryBody(body, node('h2', '', item.title), node('p', 'content-paragraph', item.prompt),
      item.status === 'active' ? node('div', 'form-row content-actions', follow, customize) : notice('此主题已停止推荐。'),
      notice('下方文章可以直接阅读。关注后在“我的”中查看更新；需要调整问题时，选择“按我的需求生成”。'),
      ...list(item.reports?.items).map(generatedArticleCard), !list(item.reports?.items).length && notice('暂无已发布的内容。'),
      node('div', 'form-row content-actions', cursors.length > 1 && button('上一页', () => openLibraryTopic(id, cursors.slice(0, -1))),
        item.reports?.next_cursor && button('下一页', () => openLibraryTopic(id, [...cursors, item.reports.next_cursor]))));
  } catch (error) { if (current('content', serial)) body.replaceChildren(notice(message(error), '', () => openLibraryTopic(id, cursors))); }
}
