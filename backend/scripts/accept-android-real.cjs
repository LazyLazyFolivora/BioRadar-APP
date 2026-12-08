// Exercise the installed Android WebView through its forwarded debugging port.
// Run after: adb -s emulator-5556 forward tcp:18767 localabstract:webview_devtools_remote_<pid>
const fs = require('node:fs');

async function main() {
  const targets = await (await fetch('http://127.0.0.1:18767/json')).json();
  const target = targets.find(t => t.url.includes('appassets.androidplatform.net'));
  if (!target) throw new Error('BioRadar Android WebView is not open');
  const address = new URL(target.webSocketDebuggerUrl);
  address.host = '127.0.0.1:18767';
  const ws = new WebSocket(address);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let sequence = 0;
  const pending = new Map();
  ws.onmessage = event => {
    const message = JSON.parse(event.data);
    const request = pending.get(message.id);
    if (!request) return;
    pending.delete(message.id);
    message.error ? request.reject(new Error(JSON.stringify(message.error))) : request.resolve(message.result);
  };
  function call(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++sequence;
      pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
      setTimeout(() => {
        if (pending.delete(id)) reject(new Error('CDP request timed out: ' + method));
      }, 25000).unref();
    });
  }
  async function evaluate(expression) {
    const result = await call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (result.exceptionDetails) throw new Error('Android page raised an exception');
    return result.result.value;
  }
  try {
    const lines = fs.readFileSync('.local-access.txt', 'utf8').split(/\r?\n/);
    const account = {
      username: lines.find(x => x.startsWith('用户名 ')).slice(4),
      password: lines.find(x => x.startsWith('密码 ')).slice(3),
    };
    const connected = await evaluate(`(async()=>{
      mobileApi.disconnect();
      if (mobileApi.connected) throw new Error('Previous connection was not cleared');
      openSettings();
      document.querySelector('#apiAddress').value='http://10.0.2.2:18765';
      const account=${JSON.stringify(account)};
      document.querySelector('#username').value=account.username;
      document.querySelector('#password').value=account.password;
      await connectApi({preventDefault(){}});
      return mobileApi.connected;
    })()`);
    if (!connected) throw new Error('Android native network login failed');
    const editorial = process.argv.includes('--editorial');
    const state = JSON.parse(fs.readFileSync('artifacts/real-mcp-usable.json', 'utf8'));
    if (editorial) {
      const example = JSON.parse(fs.readFileSync('artifacts/reader-editorial-acceptance.json', 'utf8'));
      if (example.report_status !== 'succeeded' || !example.report_id) throw new Error('Editorial report is not ready');
      state.jobs.platform_brief = { status: 'succeeded', result_id: example.display_brief_id };
      state.jobs.report = { status: 'succeeded', result_id: example.report_id };
    }
    const results = [];
    const names = editorial ? ['platform_brief', 'report']
      : process.argv.includes('--private-only') ? ['private_brief'] : ['platform_brief', 'private_brief', 'report'];
    for (const name of names) {
      const job = state.jobs[name];
      if (job.status !== 'succeeded' || !job.result_id) throw new Error(name + ' is not ready');
      const rendered = await evaluate(`(async()=>{
        await openGeneratedArticle(${JSON.stringify(job.result_id)}, ${name === 'report'});
        const body=document.querySelector('#contentBody');
        return {title:body.querySelector('h2')?.textContent,
          paragraphs:body.querySelectorAll('.reader-article .content-paragraph').length,
          citations:body.querySelectorAll('.content-citation').length};
      })()`);
      if (!rendered.title || rendered.paragraphs < 1 || rendered.citations < 1) {
        throw new Error(name + ' did not render complete content and references');
      }
      const screenshot = await call('Page.captureScreenshot', { format: 'png' });
      fs.writeFileSync(`artifacts/android-${editorial ? 'editorial' : 'real'}-${name}.png`, Buffer.from(screenshot.data, 'base64'));
      const reference = await evaluate(`(()=>{
        const source=document.querySelector('.content-citation');
        source.querySelector('summary').click();
        source.scrollIntoView({block:'start'});
        return {open:source.open, sourceLabel:source.querySelector('summary').textContent,
          textLength:source.innerText.length,
          hasRawMetadata:/snapshot:|version_id|has_results|MCP ·/.test(source.innerText)};
      })()`);
      if (!reference.open || !reference.sourceLabel || reference.hasRawMetadata) throw new Error('Reference expansion failed');
      results.push({ name, ...rendered, reference });
    }
    fs.writeFileSync(`artifacts/android-${editorial ? 'editorial' : 'real'}-acceptance.json`, JSON.stringify({ connected, results }, null, 2));
    if (editorial) await evaluate(`openGeneratedArticle(${JSON.stringify(state.jobs.report.result_id)},true)`);
    if (process.argv.includes('--v11')) {
      const exported = await evaluate(`(async()=>{
        const result = await mobileApi.request('/reports/' + ${JSON.stringify(state.jobs.report.result_id)} + '/export', {params:{format:'docx'}});
        return Boolean(result.data?.exported);
      })()`);
      if (!exported) throw new Error('Android native export did not complete');
      await evaluate(`(async()=>{closeContentPanel();await renderGeneratedFeed();
        const b=[...document.querySelectorAll('#pulseSignalList button')].find(b=>b.textContent.startsWith('通知'));
        if(!b)throw new Error('Notification entry missing'); b.click();})()`);
      let opened = false;
      for (let attempt = 0; attempt < 30 && !opened; attempt++) {
        opened = await evaluate(`document.querySelector('#contentTitle').textContent==='通知' && [...document.querySelectorAll('#contentBody button')].some(b=>b.textContent==='全部标为已读')`);
        if (!opened) await new Promise(resolve => setTimeout(resolve, 100));
      }
      if (!opened) throw new Error('Notification button failed in Android');
      fs.writeFileSync('artifacts/android-v11-acceptance.json', JSON.stringify({nativeDocxExport:exported,notifications:opened}));
      await evaluate(`openGeneratedArticle(${JSON.stringify(state.jobs.report.result_id)},true)`);
    }
    if (process.argv.includes('--v12')) {
      const tags = await evaluate(`(async()=>{
        await openTagPage('unknown:android tag/roundtrip');
        const text=document.querySelector('#contentBody').textContent;
        return {unavailable:text.includes('暂无概况'),empty:text.includes('暂无可见内容')};
      })()`);
      if (!tags.unavailable || !tags.empty) throw new Error('Android tag routing failed');
      const filters = await evaluate(`(async()=>{
        const result=await mobileApi.request('/feed',{params:{column:'clinical',page:1,page_size:2}});
        return {items:Array.isArray(result.data.items),visible:getComputedStyle(document.querySelector('#pulseSubTabs')).display!=='none'};
      })()`);
      if (!filters.items || !filters.visible) throw new Error('Android column filter failed');
      fs.writeFileSync('artifacts/android-v12-acceptance.json',JSON.stringify({tags,filters}));
      await evaluate(`openGeneratedArticle(${JSON.stringify(state.jobs.report.result_id)},true)`);
    }
    console.log(JSON.stringify({ connected, results }, null, 2));
  } finally {
    ws.close();
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
