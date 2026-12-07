'use strict';

const generatedFeed = { mine: false, cursors: [null] };

async function renderGeneratedFeed() {
  $('digestScopeTag').textContent = generatedFeed.mine ? '仅本人可见' : '平台快讯';
  const serial = nextSerial('generated-feed');
  const target = $('pulseSignalList');
  target.replaceChildren(notice('加载内容…'));
  $('pulseTickerBar').replaceChildren(notice('统计数据待接入'));
  try {
    const [feed, topics] = await Promise.all([
      mobileApi.request(generatedFeed.mine ? '/articles/mine' : '/feed', {
        params: { limit: 20, ...(generatedFeed.cursors.at(-1) ? { cursor: generatedFeed.cursors.at(-1) } : {}) }
      }),
      mobileApi.request('/topics')
    ]);
    if (!current('generated-feed', serial)) return;
    topicStrip('homeQuickTopics', list(topics.data?.live_topics).filter(t => t.pin_to_home));
    const toolbar = node('div', 'form-row content-actions',
      button(generatedFeed.mine ? '平台快讯' : '我的快讯', () => {
        generatedFeed.mine = !generatedFeed.mine; generatedFeed.cursors = [null]; renderGeneratedFeed();
      }),
      button('定制快讯', openBriefComposer),
      button('任务记录', openContentJobs));
    const items = list(feed.data?.items).map(item => generatedArticleCard(item));
    target.replaceChildren(toolbar,
      ...[overlapStatus(feed), ...items, !items.length && notice(feed.message === 'ok' ? '暂无已生成内容。' : feed.message)].filter(Boolean));
    const controls = node('div', 'form-row content-actions');
    if (generatedFeed.cursors.length > 1) controls.append(button('上一页', () => {
      generatedFeed.cursors.pop(); renderGeneratedFeed();
    }));
    if (feed.data?.next_cursor) controls.append(button('下一页', () => {
      generatedFeed.cursors.push(feed.data.next_cursor); renderGeneratedFeed();
    }));
    target.append(controls);
  } catch (error) {
    if (current('generated-feed', serial)) target.replaceChildren(notice(message(error), '', renderGeneratedFeed));
  }
}

function generatedArticleCard(item) {
  return node('article', 'card content-article',
    button(item.title, () => openGeneratedArticle(item.id, item.kind === 'topic_report'), 'text-button content-title'),
    node('p', '', item.summary),
    node('div', 'form-row', item.is_demo && pill('合成测试', 'clue'),
      ...list(item.tags).map(t => pill(t))),
    node('div', 'inline-status', item.published_at ? new Date(item.published_at).toLocaleString() : ''));
}

function openContentPanel(title) {
  nextSerial('content');
  $('contentTitle').textContent = title;
  $('contentBody').replaceChildren();
  openLayer('contentOverlay');
  return state.serials.get('content');
}

function closeContentPanel() {
  nextSerial('content');
  closeLayer('contentOverlay');
}

function readerProse(value) {
  // Compatibility for articles created before the editorial output rules.
  return String(value || '')
    .replace(/has_results\s*(?:为|[:=])\s*false/gi, '该来源未收录结果信息')
    .replace(/has_results\s*(?:为|[:=])\s*true/gi, '该来源已收录结果信息')
    .replace(/类别为\s*OTHER\b/g, '类别为其他类型');
}

async function openGeneratedArticle(id, report = false) {
  const serial = openContentPanel(report ? '专题简报' : '快讯正文');
  const target = $('contentBody');
  target.replaceChildren(notice('加载正文…'));
  try {
    const response = await mobileApi.request((report ? '/reports/' : '/articles/') + encodeURIComponent(id));
    if (!current('content', serial)) return;
    const article = response.data;
    const references = [], byKey = new Map(), byCard = new Map();
    for (const citation of list(article.citations)) {
      const sources = list(citation.reader_sources);
      const numbers = [];
      for (const source of sources.length ? sources : [{ name: '参考资料' }]) {
        const key = source.url ? source.url + '|' + (source.published_at || '')
          : [source.name, source.title || ''].join('|');
        if (!byKey.has(key)) {
          const ref = { ...source, number: references.length + 1 };
          references.push(ref); byKey.set(key, ref);
        }
        numbers.push(byKey.get(key).number);
      }
      byCard.set(citation.card_id, numbers);
    }
    const sections = list(article.sections).map(section => {
      const numbers = [...new Set(list(section.citation_ids).flatMap(id => byCard.get(id) || []))];
      return node('section', 'article-section',
        report && node('h3', '', section.heading),
        ...String(section.text || '').split(/\n+/).filter(text => text.trim())
          .map(text => node('p', 'content-paragraph', readerProse(text))),
        node('div', 'article-footnotes', ...numbers.map(number => {
          const link = button('[' + number + ']', () => {
            const source = $('citation-' + number);
            source.open = true;
            source.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
          }, 'text-button article-footnote');
          link.setAttribute('aria-label', '查看来源 ' + number);
          return link;
        })));
    });
    const citations = references.map(source => {
      const detail = node('details', 'content-citation',
        node('summary', '', '[' + source.number + '] ' + (source.name || '参考资料')),
        source.title && node('p', '', source.title),
        !source.title && !source.url && node('p', '', '本文依据所引用的研究资料整理。'),
        source.published_at && node('p', 'article-source-date', '资料发布日期：' + source.published_at));
      try {
        const url = new URL(source.url);
        if (['https:', 'http:'].includes(url.protocol) && !url.username && !url.password) {
          const link = node('a', 'article-source-link', '阅读原文 ↗');
          link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
          detail.append(link);
        }
      } catch (_) { /* Sources without a public URL remain named references. */ }
      detail.id = 'citation-' + source.number;
      return detail;
    });
    const body = node('article', 'reader-article' + (report ? ' reader-report' : ''),
      node('div', 'article-kicker', report ? '专题研究' : '药研快讯'),
      node('h2', '', article.title),
      ...(article.is_demo ? [notice('合成测试内容，用于验收流程，不代表真实行业事件。', 'coverage')] : []),
      node('div', 'article-meta', article.published_at ? '发布于 ' + new Date(article.published_at).toLocaleDateString('zh-CN') : ''),
      node('p', 'content-summary', readerProse(article.summary)),
      ...(list(article.coverage?.gaps).length ? [node('p', 'article-limitation', '本文依据已取得的资料整理，部分问题尚需更多资料支持。')] : []),
      ...sections, node('footer', 'article-sources', node('h3', '', '参考来源'), ...citations));
    target.replaceChildren(body);
  } catch (error) {
    if (current('content', serial)) target.replaceChildren(notice(message(error), '', () => openGeneratedArticle(id, report)));
  }
}

async function waitForContentJob(id, active, update) {
  for (let attempt = 0; attempt < 240; attempt++) {
    if (!active()) return null;
    const response = await mobileApi.request('/jobs/' + encodeURIComponent(id));
    if (!active()) return null;
    const job = response.data;
    if (job.status === 'succeeded') return job;
    if (job.status === 'failed') throw new Error(job.error_message || '生成失败，详见任务记录。');
    update(job.status === 'queued' ? '任务已排队，可稍后在任务记录查看。' : '正在查询资料并生成内容…');
    await new Promise(resolve => setTimeout(resolve, 2000));
  }
  throw new Error('任务仍在后台处理，可从首页的任务记录继续查看。');
}

function openBriefComposer() {
  const serial = openContentPanel('定制快讯');
  const input = node('textarea', 'form-field');
  input.id = 'briefPrompt';
  input.rows = 5;
  input.maxLength = 4000;
  input.placeholder = '例如：核对某项目最近的监管进展，说明已经确认和仍待核实的事项。';
  const label = node('label', 'form-label', '你希望了解什么？');
  label.htmlFor = input.id;
  const status = node('div', 'notice');
  status.setAttribute('role', 'status');
  const submit = button('生成快讯', async () => {
    const prompt = input.value.trim();
    if (prompt.length < 2) { status.textContent = '请填写需要研究的问题。'; return; }
    submit.disabled = true;
    try {
      const response = await mobileApi.request('/articles/generate', { body: { prompt } });
      const job = await waitForContentJob(response.data.job_id, () => current('content', serial),
        text => { status.textContent = text; });
      if (job) openGeneratedArticle(job.result_id);
    } catch (error) {
      if (current('content', serial)) {
        status.textContent = message(error); status.classList.add('content-failure'); submit.disabled = false;
      }
    }
  }, 'primary-btn');
  $('contentBody').replaceChildren(label, input, submit, status,
    notice('生成结果只保存在你的历史内容中。关闭此页不会取消已提交任务。'));
}

async function generateTopicReport(id) {
  const serial = openContentPanel('运行专题');
  const status = notice('提交专题任务…');
  $('contentBody').replaceChildren(status);
  try {
    const response = await mobileApi.request('/topics/' + encodeURIComponent(id) + '/runs', { body: {} });
    const job = await waitForContentJob(response.data.job_id, () => current('content', serial),
      text => { status.textContent = text; });
    if (job) openGeneratedArticle(job.result_id, true);
  } catch (error) {
    if (current('content', serial)) { status.textContent = message(error); status.classList.add('content-failure'); }
  }
}

async function openContentJobs() {
  const serial = openContentPanel('任务记录');
  const target = $('contentBody');
  target.replaceChildren(notice('加载任务…'));
  try {
    const response = await mobileApi.request('/jobs');
    if (!current('content', serial)) return;
    const rows = list(response.data).map(job => node('article', 'card content-article',
      node('strong', '', ({ compile: '专题编译', brief: '快讯生成', topic_report: '专题运行' })[job.kind] || job.kind),
      node('p', '', ({ queued: '排队中', running: '处理中', succeeded: '已完成', failed: '未生成' })[job.status]),
      node('div', 'inline-status', job.error_message || new Date(job.created_at).toLocaleString()),
      job.result_id && button('查看内容', () => openGeneratedArticle(job.result_id, job.kind === 'topic_report')),
      job.kind === 'compile' && job.status === 'succeeded' && button('继续保存专题', () => resumeCompiledTopic(job.job_id))));
    target.replaceChildren(button('刷新', openContentJobs), ...rows, ...(!rows.length ? [notice('暂无任务。')] : []));
  } catch (error) {
    if (current('content', serial)) target.replaceChildren(notice(message(error), '', openContentJobs));
  }
}

async function resumeCompiledTopic(id) {
  const response = await mobileApi.request('/jobs/' + encodeURIComponent(id));
  const recipe = response.data?.result;
  if (!recipe?.recipe_id) return toast('配方尚未就绪');
  closeContentPanel();
  openMcpBuilder(recipe.recipe.objective);
  state.recipe = recipe;
  state.recipePrompt = $('mcpPromptInput').value.trim();
  $('topicName').value = recipe.suggested_topic_name;
  $('mcpRecipeBox').replaceChildren(...list(recipe.recipe.questions).map(question => node('div', 'recipe-item', question)));
  $('mcpPreviewText').textContent = recipe.dry_run_preview.status === 'normal'
    ? '已找到相关资料，可以保存专题并开始撰写。' : '已形成研究提纲，部分问题的资料仍需补充。';
  $('createTopicButton').disabled = false;
}
