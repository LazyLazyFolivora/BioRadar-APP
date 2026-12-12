// The application reads through this adapter. The backend may map its own source
// schema to this view contract without changing the presentation.
const statuses = new Set(['normal', 'partial_coverage', 'unresolved', 'ambiguous']);

function validate(response, key) {
  if (!response || !statuses.has(response.status) || !(key in response)) {
    throw new Error('服务返回了无法识别的数据格式。');
  }
  return response;
}

export function createDailyApi(gateway) {
  async function get(path, signal) {
    const response = await gateway.request(path, { signal });
    return { ...response.data, status: response.status, coverageStatement: response.coverage_statement };
  }

  return {
    async journals(signal) {
      const envelope = validate(await get('daily/journals', signal), 'issues');
      if (!Array.isArray(envelope.issues) || !envelope.issues.every(item =>
        typeof item?.id === 'string' && /^[\w-]+$/.test(item.id) &&
        /^\d{4}-(0[1-9]|1[0-2])$/.test(item.month) && typeof item.title === 'string')) {
        throw new Error('智库月报目录格式不正确。');
      }
      return envelope;
    },
    async journalPdf(id, signal) {
      if (!/^[\w-]+$/.test(id)) throw new Error('月报编号无效。');
      const pdf = await gateway.request('daily/journals/' + encodeURIComponent(id) + '/pdf', { signal, binary: true });
      if (pdf.type !== 'application/pdf' || !(await pdf.slice(0, 5).text()).startsWith('%PDF-')) {
        throw new Error('服务未返回有效的 PDF。');
      }
      return pdf;
    },
    async issues(signal) {
      const envelope = validate(await get('daily/issues', signal), 'issues');
      if (!Array.isArray(envelope.issues)) throw new Error('日报索引格式不正确。');
      return envelope;
    },
    async issue(date, signal) {
      const envelope = validate(await get('daily/issues/' + encodeURIComponent(date), signal), 'issue');
      if (envelope.issue && (envelope.issue.date !== date || !Array.isArray(envelope.issue.sections))) {
        throw new Error('日报日期或栏目格式不正确。');
      }
      return envelope;
    },
    async evidence(id, signal) {
      const envelope = validate(await get('daily/evidence/' + encodeURIComponent(id), signal), 'evidence');
      if (envelope.evidence && envelope.evidence.id !== id) throw new Error('证据版本编号与请求不一致。');
      return envelope;
    }
  };
}
