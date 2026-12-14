'use strict';

function libraryBody(target, ...children) { target.replaceChildren(...children.filter(Boolean)); }

function libraryField(label, input, id) {
  input.id = id;
  const caption = node('label', 'form-label', label); caption.htmlFor = id;
  return node('div', '', caption, input);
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

async function openLibraryTopic(id, cursors = [null]) {
  readerRoute('library-topic:' + id + ':' + cursors.length, () => openLibraryTopic(id, cursors));
  const serial = openContentPanel('推荐主题'), body = $('contentBody');
  body.replaceChildren(notice('加载主题内容…'));
  try {
    const cursor = cursors[cursors.length - 1];
    const response = await mobileApi.request('/topics/' + encodeURIComponent(id), { params: { limit: 20, ...(cursor ? { cursor } : {}) } });
    if (!current('content', serial)) return;
    const item = response.data;
    if (item.source !== 'platform') { body.replaceChildren(notice('该主题不在推荐池中。')); return; }
    const customize = item.kind === 'topic_report' && mobileApi.canGenerate && button('按我的需求生成', () => openResearchComposer(item.kind, item));
    const follow = button(item.subscribed ? '已关注 · 取消' : '关注', async () => {
      follow.disabled = true;
      try {
        await mobileApi.request('/topics/' + encodeURIComponent(id) + '/subscribe', { body: { push: !item.subscribed } });
        if (current('content', serial)) openLibraryTopic(id, cursors);
      } catch (error) { if (current('content', serial)) { toast(message(error)); follow.disabled = false; } }
    }, 'primary-btn');
    libraryBody(body, node('h2', '', item.title), node('p', 'content-paragraph', item.prompt),
      item.status === 'active' ? node('div', 'form-row content-actions', follow, customize) : notice('此主题已停止推荐。'),
      notice('关注后，平台发布新文章时会在应用内通知你。'),
      ...list(item.reports?.items).map(report => generatedArticleCard(report)), !list(item.reports?.items).length && notice('暂无已发布的内容。'),
      node('div', 'form-row content-actions', cursors.length > 1 && button('上一页', () => openLibraryTopic(id, cursors.slice(0, -1))),
        item.reports?.next_cursor && button('下一页', () => openLibraryTopic(id, [...cursors, item.reports.next_cursor]))));
  } catch (error) { if (current('content', serial)) body.replaceChildren(notice(message(error), '', () => openLibraryTopic(id, cursors))); }
}
