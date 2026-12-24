'use strict';

// Build a self-contained A4 document from the visible topic report and hand it
// to the native WebView print adapter. The native side renders the PDF, opens
// an in-app preview, and exposes Android's document share sheet.
globalThis.ReportPdf = (() => {
  const MAX_HTML_CHARS = 16 * 1024 * 1024;
  const CHUNK_CHARS = 65536;
  const pending = new Map();

  window.bioPdfEvent = (id, response) => {
    const request = pending.get(id);
    if (!request) return;
    pending.delete(id);
    clearTimeout(request.timer);
    if (response?.status === 'ready') request.resolve(response);
    else request.reject(new Error(response?.message || 'PDF 生成失败，请重试。'));
  };

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, char => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[char]);
  }

  function beijingNow() {
    const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
    }).formatToParts(new Date()).map(part => [part.type, part.value]));
    return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
  }

  const PRINT_CSS = `
@page { size: A4; margin: 15mm 13mm 17mm; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; width: auto; min-width: 0; background: #fff; color: #1d2c3a;
  -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif;
  font-size: 10.2pt; line-height: 1.7; overflow-wrap: anywhere; }
.pdf-brand { display: flex; justify-content: space-between; gap: 12pt; padding-bottom: 5pt; margin-bottom: 14pt;
  border-bottom: 1.6pt solid #143844; color: #143844; font-size: 8.5pt; line-height: 1.45; }
.pdf-brand strong { font-size: 11pt; letter-spacing: .8pt; }
.pdf-brand span { color: #526678; text-align: right; }
.radar-brief, .reader-report { border: 0 !important; box-shadow: none !important; border-radius: 0 !important;
  margin: 0 !important; padding: 0 !important; background: #fff !important; color: #1d2c3a !important;
  font-size: 10.2pt !important; line-height: 1.7 !important; min-width: 0 !important; overflow: visible !important; }
.radar-brief .brief-body { padding: 0 !important; }
.radar-brief .brief-bar { padding: 7pt 10pt !important; border-radius: 3pt; margin-bottom: 13pt; font-size: 8.5pt; }
h2 { color: #143844; font-size: 18pt; line-height: 1.38; margin: 0 0 9pt; padding: 0 0 8pt;
  border-bottom: 1.5pt solid #143844; break-after: avoid; page-break-after: avoid; }
.radar-brief h3, .reader-report h3, .reader-report h4, .reader-report h5 { color: #143844; line-height: 1.42;
  font-size: 12.5pt; margin: 15pt 0 7pt; border-left: 3.5pt solid #68829d; padding-left: 7pt;
  break-after: avoid; page-break-after: avoid; }
.radar-brief .brief-label { display: inline-block; padding: 1pt 7pt; border-radius: 3pt; margin-bottom: 5pt; font-size: 8.5pt; }
.radar-brief p, .reader-report p { margin: 7pt 0; orphans: 3; widows: 3; }
.radar-brief .report-paragraph, .reader-report .content-paragraph { white-space: pre-wrap; text-align: justify; }
.radar-brief blockquote { margin: 11pt 0 !important; padding: 10pt 11pt !important; border: .8pt solid #99c9c1 !important;
  border-left: 3.5pt solid #143844 !important; border-radius: 4pt !important; background: #f1faf8 !important;
  break-inside: avoid; page-break-inside: avoid; }
.radar-brief .table-scroll, .reader-report .document-table, table {
  break-inside: avoid; page-break-inside: avoid; }
.radar-brief .table-scroll { overflow: visible !important; max-width: none !important; margin: 10pt 0 !important; }
table { width: 100% !important; min-width: 0 !important; border-collapse: collapse !important; table-layout: fixed;
  font-size: 8.5pt !important; white-space: normal !important; }
th, td { padding: 5pt 5pt !important; border: .6pt solid #ccd8e3 !important; text-align: left !important;
  vertical-align: top !important; white-space: normal !important; overflow-wrap: anywhere !important;
  word-break: break-word !important; font-variant-numeric: tabular-nums; }
th { background: #e7eff6 !important; color: #143844 !important; font-weight: 700; }
tr { break-inside: avoid; page-break-inside: avoid; }
caption { caption-side: top; text-align: left !important; font-weight: 700; padding: 0 0 5pt !important; }
figure, .report-chart, .article-figure { margin: 11pt 0 !important; padding: 9pt !important;
  border: .8pt solid #d7e1eb !important; border-radius: 4pt !important; background: #f8fbfd !important;
  break-inside: avoid; page-break-inside: avoid; }
.report-chart-slot { overflow: visible !important; max-height: none !important; text-align: center; }
.report-chart-slot button { display: block !important; width: auto !important; margin: 0 auto !important; }
.report-chart-slot img, .article-figure img { display: block; width: auto !important; max-width: 100% !important;
  height: auto !important; max-height: 205mm !important; margin: 0 auto; object-fit: contain; }
.chart-caption, figcaption { color: #42576b; font-size: 9pt; line-height: 1.55; margin-top: 5pt; }
.article-image-credit, .article-limitation, .inline-status { color: #526678; font-size: 8.7pt; }
.brief-cites, .article-footnotes { display: inline-flex; flex-wrap: wrap; gap: 3pt; margin-left: 3pt; }
button.cite-source, button.cite-web, .article-footnote, .cite-btn, .mark, .pill {
  display: inline-block; padding: 1pt 4pt !important; border-radius: 3pt !important; font-size: 8pt !important;
  font-weight: 600; line-height: 1.55; vertical-align: baseline; }
.cite-source, .cite-btn { color: #0b6180 !important; background: #e1f1f8 !important; }
.cite-web { color: #304a88 !important; background: #e8edf8 !important; }
.mark { color: #526678 !important; background: #eef2f6 !important; }
.P0 { color: #a31f1f !important; background: #fff0f0 !important; }
.P1 { color: #854b12 !important; background: #fff7e8 !important; }
a { color: #0a638a; text-decoration: underline; overflow-wrap: anywhere; }
.pdf-expanded { margin-top: 14pt; padding-top: 10pt; border-top: .8pt solid #c9d5e0; }
.pdf-section-title { color: #143844 !important; font-size: 11.5pt !important; border-left: 0 !important;
  padding-left: 0 !important; margin: 10pt 0 6pt !important; }
.article-sources { margin-top: 13pt !important; padding: 9pt !important; border: .8pt solid #d6e1ec !important;
  border-radius: 4pt !important; background: #f7fafc !important; font-size: 8.7pt !important; }
.radar-brief details small, .article-sources small { display: block; margin: 2pt 0 6pt; color: #526678; }
.document-change, .lead-notice, .expert-commentary, .document-judgment, .document-stats {
  break-inside: avoid; page-break-inside: avoid; padding: 8pt 10pt !important; margin: 10pt 0 !important;
  border: .8pt solid #d8e1eb !important; border-radius: 4pt !important; background: #f7f9fb !important; }
.document-stats { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7pt; }
.document-stats > div { padding: 7pt; border: .6pt solid #dce5ee; border-radius: 3pt; background: #fff; }
.document-stats span, .document-stats small { display: block; }
.document-stats strong { display: block; font-size: 14pt; color: #143844; }
.reader-options { display: none !important; }
ul, ol { padding-left: 18pt; margin: 8pt 0; }
li { margin: 3pt 0; }
.pdf-footer { margin-top: 16pt; padding-top: 6pt; border-top: .6pt solid #c9d5e0; color: #66788a;
  font-size: 8pt; line-height: 1.5; text-align: center; }
`;

  function sleep(milliseconds) {
    return new Promise(resolve => setTimeout(resolve, milliseconds));
  }

  async function settleContent(root) {
    const figures = [...root.querySelectorAll('figure article-cover')].filter(slot=>slot.handle || slot.loadChart);
    for (const slot of figures) slot.enqueue(true);
    const until = Date.now() + 30000;
    while (figures.some(slot => slot.isConnected && !slot.ready)) {
      if (!root.isConnected || Date.now() > until) throw new Error('配图尚未加载完成，请稍后重试。');
      await sleep(100);
    }
    const deadline = Date.now() + 4500;
    while (Date.now() < deadline) {
      const loading = [...root.querySelectorAll('.report-chart-slot')].some(slot =>
        slot.textContent.includes('正在加载'));
      if (!loading) break;
      await sleep(100);
    }
    const images = [...root.querySelectorAll('img')].filter(image => !image.complete);
    await Promise.all(images.map(image => new Promise(resolve => {
      const finish = () => resolve();
      image.addEventListener('load', finish, { once: true });
      image.addEventListener('error', finish, { once: true });
      setTimeout(finish, 3500);
    })));
  }

  function safeLink(value) {
    try {
      const url = new URL(value, location.href);
      return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : '';
    } catch {
      return '';
    }
  }

  function sanitizeClone(sourceRoot, document) {
    const clone = document.importNode(sourceRoot, true);
    const remove = [
      '.article-toc', '.article-back-top', '.document-feedback', '.article-related',
      '.brief-evidence', '.report-menu', '.pdf-export-actions', '.chart-retry',
      '.brief-cites-fold', '.article-cite-fold',
      '.article-sources button', '.document-confidence button',
      'script, iframe, object, embed, form, input, textarea, select'
    ];
    for (const selector of remove) clone.querySelectorAll(selector).forEach(element => element.remove());
    for (const child of [...clone.children]) {
      if (child.matches('button, .form-row.content-actions, .document-feedback, .article-action-bar')) child.remove();
    }
    for (const details of [...clone.querySelectorAll('details')]) {
      const section = document.createElement('section');
      section.className = ('pdf-expanded ' + details.className).trim();
      const summary = [...details.children].find(child => child.tagName === 'SUMMARY');
      if (summary) {
        const heading = document.createElement('h3');
        heading.className = 'pdf-section-title';
        heading.textContent = summary.textContent;
        summary.replaceWith(heading);
      }
      section.append(...details.childNodes);
      details.replaceWith(section);
    }
    for (const control of [...clone.querySelectorAll('button')]) {
      const replacement = document.createElement('span');
      replacement.className = control.className;
      replacement.append(...control.childNodes);
      control.replaceWith(replacement);
    }
    for (const element of [clone, ...clone.querySelectorAll('*')]) {
      for (const attribute of [...element.attributes]) {
        if (/^on/i.test(attribute.name)) {
          element.removeAttribute(attribute.name);
          continue;
        }
        if (attribute.name === 'href') {
          const href = safeLink(attribute.value);
          if (href) element.setAttribute('href', href);
          else element.removeAttribute('href');
        }
        if (attribute.name === 'src' && !/^data:image\/(?:png|jpeg|webp|gif);base64,/i.test(attribute.value)) {
          element.removeAttribute('src');
        }
      }
      if (element.tagName === 'IMG' && !element.hasAttribute('src')) element.remove();
    }
    for (const slot of clone.querySelectorAll('.report-chart-slot')) {
      const image = slot.querySelector('img[src^="data:image/"]');
      if (!image) slot.textContent = '图表已加载失败，请返回正文重试。';
    }
    return clone;
  }

  async function buildDocument(title, sourceRoot) {
    if (!(sourceRoot instanceof Element)) throw new Error('未找到可生成的专题正文。');
    await settleContent(sourceRoot);
    const printDocument = document.implementation.createHTMLDocument('BioRadar 专题报告');
    printDocument.documentElement.lang = 'zh-CN';
    const meta = printDocument.createElement('meta');
    meta.setAttribute('charset', 'utf-8');
    const viewport = printDocument.createElement('meta');
    viewport.name = 'viewport';
    viewport.content = 'width=device-width, initial-scale=1';
    const heading = printDocument.createElement('title');
    heading.textContent = String(title || '专题报告');
    const style = printDocument.createElement('style');
    style.textContent = PRINT_CSS;
    printDocument.head.append(meta, viewport, heading, style);

    const wrapper = printDocument.createElement('div');
    wrapper.className = 'pdf-document';
    const brand = printDocument.createElement('header');
    brand.className = 'pdf-brand';
    const product = printDocument.createElement('strong');
    product.textContent = '药研雷达 · 专题报告';
    const generated = printDocument.createElement('span');
    const stamp = beijingNow();
    generated.textContent = `生成时间 ${stamp}（北京时间）`;
    brand.append(product, generated);
    const footer = printDocument.createElement('footer');
    footer.className = 'pdf-footer';
    footer.textContent = `本报告由药研雷达根据专题正文生成 · ${stamp} · 仅供研究参考`;
    wrapper.append(brand, sanitizeClone(sourceRoot, printDocument), footer);
    printDocument.body.append(wrapper);
    return '<!doctype html>\n' + printDocument.documentElement.outerHTML;
  }

  async function exportElement(title, sourceRoot) {
    const bridge = window.AndroidMobile;
    if (!bridge || typeof bridge.beginPdfDocument !== 'function'
      || typeof bridge.appendPdfDocument !== 'function'
      || typeof bridge.finishPdfDocument !== 'function') {
      throw new Error('请在药研雷达 App 中生成 PDF。');
    }
    const safeTitle = String(title || '专题报告').replace(/[\u0000-\u001f]/g, '').trim().slice(0, 160) || '专题报告';
    const html = await buildDocument(safeTitle, sourceRoot);
    if (html.length > MAX_HTML_CHARS) throw new Error('报告图表较多，暂时无法生成 PDF，请稍后重试。');
    const id = requestUuid();
    const ready = new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pending.delete(id);
        bridge.cancelPdfDocument?.(id);
        reject(new Error('PDF 生成超时，请重试。'));
      }, 45000);
      pending.set(id, { resolve, reject, timer });
    });
    try {
      bridge.beginPdfDocument(id, safeTitle);
      for (let offset = 0; offset < html.length; offset += CHUNK_CHARS) {
        bridge.appendPdfDocument(id, html.slice(offset, offset + CHUNK_CHARS));
      }
      bridge.finishPdfDocument(id);
    } catch (error) {
      const request = pending.get(id);
      if (request) {
        pending.delete(id);
        clearTimeout(request.timer);
      }
      bridge.cancelPdfDocument?.(id);
      throw error;
    }
    return ready;
  }

  function addHeaderAction(container, { title, root }) {
    if (!container || !(root instanceof Element)) return null;
    const control = button('PDF', async () => {
      if (control.disabled) return;
      control.disabled = true;
      control.setAttribute('aria-busy', 'true');
      control.textContent = '…';
      try {
        await exportElement(title, root);
      } catch (error) {
        toast(message(error));
      } finally {
        control.disabled = false;
        control.removeAttribute('aria-busy');
        control.textContent = 'PDF';
      }
    }, 'pdf-header-action');
    control.setAttribute('aria-label', '生成并预览 PDF');
    control.title = '生成并预览 PDF';
    container.prepend(control);
    return control;
  }

  return { buildDocument, exportElement, addHeaderAction };
})();
