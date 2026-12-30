import { ACCOUNT, CHAIN_ID, EXPLORER } from './wots.js';

export function parseExplorerRows(payload) {
  const rows = Array.isArray(payload?.result) ? payload.result : [];
  return rows.map((tx) => ({
    hash: tx.hash,
    block: Number(tx.blockNumber),
    from: (tx.from || '').toLowerCase(),
    to: (tx.to || '').toLowerCase(),
    gasUsed: Number(tx.gasUsed || 0),
    failed: tx.isError === '1' || String(tx.txreceipt_status) === '0',
    timestamp: Number(tx.timeStamp || 0),
  }));
}

export function parseLedger(ledger) {
  const rows = Array.isArray(ledger?.transactions) ? ledger.transactions : [];
  return rows.map((tx) => ({
    hash: tx.hash,
    block: Number(tx.block || 0),
    from: (tx.from || '').toLowerCase(),
    to: (tx.to || '').toLowerCase(),
    gasUsed: Number(tx.gas_used || tx.gasUsed || 0),
    failed: tx.status === 0 || tx.status === '0' || Boolean(tx.failed),
    timestamp: Number(tx.timestamp || 0),
  }));
}

export function summarize(rows) {
  const blocks = rows.map((r) => r.block).filter((n) => Number.isFinite(n) && n > 0);
  return {
    count: rows.length,
    failed: rows.filter((r) => r.failed).length,
    totalGas: rows.reduce((sum, r) => sum + (r.gasUsed || 0), 0),
    latestBlock: blocks.length ? Math.max(...blocks) : 0,
    firstBlock: blocks.length ? Math.min(...blocks) : 0,
  };
}

export function kindFor(tx) {
  if (!tx.to) return 'Deploy';
  return tx.to.toLowerCase() === ACCOUNT.toLowerCase() ? 'Execute' : 'Transaction';
}

export function shortHash(hash, head = 12, tail = 8) {
  if (!hash) return '';
  return hash.length <= head + tail + 2 ? hash : `${hash.slice(0, head)}…${hash.slice(-tail)}`;
}

export function formatTime(ts) {
  if (!ts) return '';
  return new Date(ts * 1000).toISOString().replace('T', ' ').slice(0, 16) + ' UTC';
}

export async function fetchRows() {
  const url = `${EXPLORER}/api?module=account&action=txlist&address=${ACCOUNT}&sort=desc&page=1&offset=100`;
  try {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`explorer HTTP ${res.status}`);
    const rows = parseExplorerRows(await res.json());
    if (rows.length) return { rows, source: 'QMSScan explorer API (live)' };
    throw new Error('explorer returned no transactions');
  } catch (explorerError) {
    const res = await fetch('/history.json', { cache: 'no-store' });
    if (!res.ok) throw new Error(`${explorerError.message}; snapshot HTTP ${res.status}`);
    return { rows: parseLedger(await res.json()), source: 'history.json snapshot' };
  }
}

function renderSummary(summary, source) {
  const el = document.getElementById('history-summary');
  if (!el) return;
  const set = (id, value) => { const node = document.getElementById(id); if (node) node.textContent = value; };
  set('history-account', ACCOUNT);
  set('history-count', summary.count.toLocaleString('en-US'));
  set('history-failed', summary.failed.toLocaleString('en-US'));
  set('history-gas', summary.totalGas.toLocaleString('en-US'));
  set('history-range', summary.count ? `${summary.firstBlock.toLocaleString('en-US')} – ${summary.latestBlock.toLocaleString('en-US')}` : '—');
  set('history-source', source);
  el.hidden = false;
}

function renderRows(rows) {
  const list = document.getElementById('history-list');
  if (!list) return;
  list.textContent = '';
  for (const tx of rows) {
    const li = document.createElement('li');
    const top = document.createElement('div');
    top.className = 'ledger-top';
    const kind = document.createElement('span');
    kind.className = 'ledger-kind';
    kind.textContent = kindFor(tx);
    const gas = document.createElement('span');
    gas.className = 'ledger-gas';
    gas.textContent = `${tx.gasUsed.toLocaleString('en-US')} gas${tx.failed ? ' · failed' : ''}`;
    top.append(kind, gas);
    const a = document.createElement('a');
    a.className = 'mono-wrap ledger-hash';
    a.href = `${EXPLORER}/tx/${tx.hash}`;
    a.rel = 'noopener';
    a.target = '_blank';
    a.textContent = shortHash(tx.hash);
    const note = document.createElement('p');
    note.className = 'ledger-note';
    note.textContent = `Block ${tx.block.toLocaleString('en-US')}${tx.timestamp ? ' · ' + formatTime(tx.timestamp) : ''} · from ${shortHash(tx.from, 8, 4)}`;
    li.append(top, a, note);
    list.append(li);
  }
}

export async function refreshHistory() {
  const status = document.getElementById('history-status');
  const button = document.getElementById('history-refresh');
  if (status) {
    status.classList.remove('is-error');
    status.textContent = 'Reading transaction history…';
  }
  if (button) button.disabled = true;
  try {
    const { rows, source } = await fetchRows();
    const ordered = [...rows].sort((a, b) => b.block - a.block);
    renderSummary(summarize(ordered), source);
    renderRows(ordered);
    if (status) status.textContent = `Loaded ${ordered.length} transactions for chain ${CHAIN_ID}.`;
  } catch (err) {
    if (status) {
      status.classList.add('is-error');
      status.textContent = `Could not load history: ${err.message}. Press Refresh to try again.`;
    }
  } finally {
    if (button) button.disabled = false;
  }
}

export function initHistory() {
  const refresh = document.getElementById('history-refresh');
  if (refresh) refresh.addEventListener('click', refreshHistory);
  refreshHistory();
}
