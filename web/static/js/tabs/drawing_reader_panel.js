/* ============================================================================
 * drawing_reader_panel.js — 8900 两层工程识图与红绿照妖镜独立工作区
 * 核心原则：在 8900 内可看、可测试、持久化、可独立运行（零硬编码）
 * ============================================================================ */
(function () {
  'use strict';

  const STATE = {
    initialized: false,
    runs: [],
    presets: [],
    activeRunId: null,
    activeDetail: null,
    activeReview: null,
    manualVerify: {}, // 当前任务的人工核验记录：item_id -> {actual_value, note, reviewer, reviewed_at}
    activeSubTab: 'layer1', // 'layer1' | 'layer2' | 'review' | 'gtjverify'
    clauseFilterRel: 'COST_CRITICAL',
    clauseFilterSheet: 'ALL',
    clauseFilterQuery: '',
    tableFilterRel: 'ALL',
    tableFilterSheet: 'ALL',
    sheetFilterDisc: 'ALL',
    pollTimer: null,
    pollInFlight: false,
    pollFailCount: 0,
    pollRunId: null,
    loadedScriptVersion: '',
    versionCheckAt: 0,
    staleVersionNotified: false,
    loadingDetail: false,
    loadingReview: false,
    gtjVerifyMounted: false,
    gtjVerifyResult: null,
    gtjVerifyLoading: false,
    logRunId: null,
    logEntries: [], // [{ at: 'YYYY-MM-DD HH:MM:SS', kind: 'loading'|'success'|'error'|'info', msg: string }]
  };

  function getToken() {
    return window.COST_STUDIO_TOKEN || window.__COST_STUDIO_TOKEN__ || '';
  }

  function authHeaders(extra) {
    return Object.assign({ 'X-CostStudio-Token': getToken() }, extra || {});
  }

  function withToken(url) {
    if (!url) return '';
    const tok = encodeURIComponent(getToken());
    return url.indexOf('?') >= 0 ? `${url}&token=${tok}` : `${url}?token=${tok}`;
  }

  function escHtml(val) {
    return String(val == null ? '' : val)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function fmtTime(val, mode) {
    if (typeof window.fmtCostTime === 'function') return window.fmtCostTime(val, mode);
    if (val == null) return '';
    const s = String(val).trim().replace(/(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?/g, '$1 $2');
    if (mode === 'date') return s.slice(0, 10);
    if (mode === 'minute') return s.slice(0, 16);
    if (mode === 'short') return s.length >= 16 ? s.slice(5, 16) : s;
    return s;
  }

  // 人工核验记录主键，与后端 manual_verify_key 保持一致
  function manualVerifyKey(a) {
    return `${a.sheet_id || a.sheet_no || ''}#${a.clause_index}#${String(a.matched_fragment || '').replace(/\s+/g, '')}`;
  }

  // 人工核实：录入原图实际内容 → 采用为实际值并标注人工核验（actualValue 传空为撤销）
  async function saveManualVerify(itemId, actualValue, note) {
    const runId = STATE.activeRunId;
    if (!runId || !itemId) return;
    try {
      const resp = await apiJson(`/api/drawing_reader/runs/${encodeURIComponent(runId)}/manual_verifications`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ item_id: itemId, actual_value: actualValue, note: note || '' }),
      });
      STATE.manualVerify = resp.items || {};
      const det = STATE.activeDetail;
      const l1 = det && det.layer1;
      if (l1) {
        const cba = ((l1.qa_defenses || {}).clause_blank_audit) || {};
        const anomalies = cba.anomalies || [];
        let verified = 0;
        anomalies.forEach((a) => {
          const rec = STATE.manualVerify[manualVerifyKey(a)];
          a.verified_by_human = Boolean(rec);
          a.manual_review = rec || null;
          if (rec) verified += 1;
        });
        const total = Number(cba.anomaly_count || anomalies.length);
        cba.verified_count = verified;
        cba.pending_count = Math.max(0, total - verified);
        if (verified > 0) {
          cba.passed = cba.pending_count === 0;
          cba.status = cba.passed ? 'PASS' : 'WARN';
        }
      }
      renderLayer1(l1, (det && det.artifacts) || {});
    } catch (e) {
      window.alert(`人工核验保存失败：${e.message || e}`);
    }
  }

  async function apiJson(url, opts) {
    const o = Object.assign({ headers: authHeaders() }, opts || {});
    o.headers = authHeaders(opts && opts.headers);
    const resp = await fetch(url, o);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const err = new Error(data.message || `HTTP ${resp.status}`);
      err.httpStatus = resp.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function detectLoadedScriptVersion() {
    try {
      const scripts = document.querySelectorAll('script[src*="drawing_reader_panel.js"]');
      for (let i = 0; i < scripts.length; i += 1) {
        const m = String(scripts[i].getAttribute('src') || '').match(/[?&]v=([^&#]+)/);
        if (m && m[1]) return m[1];
      }
    } catch (_e) {
      // ignore
    }
    return '';
  }

  async function checkFrontendVersionUpdate(force) {
    if (!STATE.loadedScriptVersion) {
      STATE.loadedScriptVersion = detectLoadedScriptVersion();
    }
    if (!STATE.loadedScriptVersion) return false;
    const now = Date.now();
    if (!force && (STATE.staleVersionNotified || (now - STATE.versionCheckAt) < 120000)) {
      return STATE.staleVersionNotified;
    }
    STATE.versionCheckAt = now;
    try {
      const resp = await fetch('/', { cache: 'no-store' });
      if (!resp.ok) return false;
      const html = await resp.text();
      const m = html.match(/drawing_reader_panel\.js\?v=([^"'&#\s>]+)/);
      if (m && m[1] && m[1] !== STATE.loadedScriptVersion) {
        STATE.staleVersionNotified = true;
        return true;
      }
    } catch (_e) {
      // ignore network errors during passive version check
    }
    return false;
  }

  function safeRenderPane(paneId, label, renderFn) {
    try {
      renderFn();
      return true;
    } catch (e) {
      console.error(`[drawing_reader] ${label} render failed:`, e);
      const pane = document.getElementById(paneId);
      if (pane) {
        pane.innerHTML = `
          <div class="cs-card" style="padding:18px 20px;border-left:4px solid #f59e0b;background:#fffbeb;color:#92400e;">
            <div style="font-size:13.5px;font-weight:800;margin-bottom:6px;">⚠️ ${escHtml(label)}前端渲染异常（后台识图成果不受影响）</div>
            <div style="font-size:12px;color:#78350f;margin-bottom:8px;">错误信息：<code>${escHtml(e && e.message ? e.message : String(e))}</code></div>
            <div style="font-size:12px;color:#92400e;">后台识图数据与 Excel 均已安全落盘，你仍可直接点击上方按钮下载成果；若刚更新过 8900 代码，请按 <b>Cmd + Shift + R</b> 强制刷新页面加载最新版前端。</div>
          </div>
        `;
      }
      checkFrontendVersionUpdate(true).then((isStale) => {
        if (isStale) {
          setStatusBanner('info', '🔄 检测到 8900 前端代码已更新，请按 Cmd + Shift + R 强制刷新页面以加载最新版', { log: false });
        }
      });
      return false;
    }
  }

  function statusBadge(st) {
    const map = {
      PASS: { bg: '#dcfce7', fg: '#166534', text: 'PASS' },
      WARN: { bg: '#fef9c3', fg: '#854d0e', text: 'WARN' },
      FAIL: { bg: '#fee2e2', fg: '#991b1b', text: 'FAIL' },
      done: { bg: '#dcfce7', fg: '#166534', text: '已完成' },
      running_layer1: { bg: '#dbeafe', fg: '#1d4ed8', text: '运行第一层...' },
      running_layer2: { bg: '#e0e7ff', fg: '#4338ca', text: '运行第二层...' },
      running_pdf_export: { bg: '#e0f2fe', fg: '#0369a1', text: '按图框转PDF中...' },
      error: { bg: '#fee2e2', fg: '#991b1b', text: '失败' },
      interrupted: { bg: '#fef3c7', fg: '#92400e', text: '已中断' },
      draft: { bg: '#f1f5f9', fg: '#475569', text: '📝 AI初识草稿' },
      l1_approved: { bg: '#dbeafe', fg: '#1d4ed8', text: '① 一审已过' },
      l2_approved: { bg: '#ede9fe', fg: '#6d28d9', text: '② 二审已过' },
      fuse_tripped: { bg: '#fee2e2', fg: '#991b1b', text: '🛑 熔断打回' },
      locked_baseline: { bg: '#dcfce7', fg: '#166534', text: '🔒 三审锁定基准' },
    };
    const cfg = map[st] || { bg: '#f1f5f9', fg: '#334155', text: String(st || '-') };
    return `<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:${cfg.bg};color:${cfg.fg};white-space:nowrap;">${escHtml(cfg.text)}</span>`;
  }

  function runStageBadge(runObj, l2Obj) {
    const r = runObj || {};
    if (r.status && r.status !== 'done') {
      return statusBadge(r.status);
    }
    const revSt = String(r.review_status || 'draft');
    if (revSt === 'locked_baseline') {
      return `<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:#dcfce7;color:#166534;white-space:nowrap;">🔒 人工确认·三审已锁版</span>`;
    }
    if (revSt === 'fuse_tripped') {
      return `<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:#fee2e2;color:#991b1b;white-space:nowrap;">🛑 熔断/打回修复</span>`;
    }
    let s2 = null;
    try {
      s2 = (l2Obj && l2Obj.summary) || null;
    } catch (_e) {
      s2 = null;
    }
    if (!s2) {
      return `<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:#e2e8f0;color:#334155;white-space:nowrap;">⚙️ 脚本跑完·待二层与复核</span>`;
    }
    const fails = Number(s2.cross_checks_fail || 0) + Number(s2.cross_val_fail || 0);
    const warns = Number(s2.cross_checks_warn || 0) + Number(s2.cross_val_warn || 0);
    if (fails > 0) {
      return `<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:#fee2e2;color:#991b1b;white-space:nowrap;">⚠️ 脚本跑完·门禁阻断(${fails})</span>`;
    }
    if (warns > 0) {
      return `<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:#fef3c7;color:#92400e;white-space:nowrap;">🛡️ 脚本跑完·门禁含告警(${warns})·待人工复核</span>`;
    }
    return `<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:#e0f2fe;color:#0369a1;white-space:nowrap;">🛡️ 门禁通过·待人工复核</span>`;
  }

  function nowStdTime() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  }

  function renderLogBox() {
    const wrap = document.getElementById('dr-log-wrap');
    const linesEl = document.getElementById('dr-log-lines');
    const cntEl = document.getElementById('dr-log-count');
    if (!wrap || !linesEl) return;
    const entries = STATE.logEntries || [];
    if (!entries.length) {
      wrap.style.display = 'none';
      linesEl.innerHTML = '';
      if (cntEl) cntEl.textContent = '0';
      return;
    }
    const wasAtBottom = (linesEl.scrollHeight - linesEl.scrollTop - linesEl.clientHeight) <= 24;
    wrap.style.display = 'block';
    if (cntEl) cntEl.textContent = String(entries.length);
    const total = entries.length;
    linesEl.innerHTML = entries.map((it, idx) => {
      const isLast = idx === total - 1;
      const dotColor = it.kind === 'error' ? '#dc2626' : (it.kind === 'success' ? '#16a34a' : (it.kind === 'loading' ? '#0284c7' : '#64748b'));
      const textColor = it.kind === 'error' ? '#991b1b' : (isLast ? '#0f172a' : '#475569');
      const fw = isLast ? '700' : '500';
      const ts = fmtTime(it.at || '') || nowStdTime();
      return `<div title="${escHtml(ts + ' ' + (it.msg || ''))}" style="display:flex;align-items:center;gap:7px;height:20px;line-height:20px;font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
        <span style="width:6px;height:6px;border-radius:50%;background:${dotColor};flex-shrink:0;"></span>
        <span style="font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11px;color:#64748b;flex-shrink:0;">${escHtml(ts)}</span>
        <span style="color:${textColor};font-weight:${fw};overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;flex:1;">${escHtml(it.msg || '')}</span>
      </div>`;
    }).join('');
    if (wasAtBottom || total <= 3) {
      linesEl.scrollTop = linesEl.scrollHeight;
    }
  }

  function appendLogEntry(kind, msg, atStr) {
    const clean = String(msg || '').trim();
    if (!clean) return;
    const ts = fmtTime(atStr || '') || nowStdTime();
    const list = STATE.logEntries || (STATE.logEntries = []);
    const last = list[list.length - 1];
    if (last && last.msg === clean) {
      if (atStr) last.at = ts;
      last.kind = kind || last.kind;
      renderLogBox();
      return;
    }
    list.push({ at: ts, kind: kind || 'info', msg: clean });
    if (list.length > 200) list.splice(0, list.length - 200);
    renderLogBox();
  }

  function syncRunProgressLogs(run) {
    if (!run) return;
    const rid = run.run_id || null;
    if (rid && STATE.logRunId !== rid) {
      STATE.logRunId = rid;
      STATE.logEntries = [];
    }
    const serverLogs = Array.isArray(run.progress_logs) ? run.progress_logs : [];
    if (serverLogs.length) {
      const normalized = serverLogs.map((x) => ({
        at: fmtTime(x.at || run.updated_at || '') || nowStdTime(),
        kind: x.level || (run.status === 'error' ? 'error' : (run.status === 'done' ? 'success' : 'loading')),
        msg: String(x.msg || '').trim(),
      })).filter((x) => x.msg);
      // 仅保留本轮前端已追加、时间不早于服务端首条日志且后端尚未落盘的临时提示，避免上一轮旧错误日志倒挂夹杂
      const firstServerAt = normalized.length ? normalized[0].at : '';
      const prev = STATE.logEntries || [];
      const seen = new Set(normalized.map((x) => `${x.at}|${x.msg}`));
      const extra = prev.filter((x) => {
        if (!x || !x.msg) return false;
        if (firstServerAt && x.at && x.at < firstServerAt) return false;
        if (seen.has(`${x.at}|${x.msg}`) || normalized.some((n) => n.msg === x.msg)) return false;
        return x.kind === 'loading';
      });
      STATE.logEntries = normalized.concat(extra).slice(-200);
      renderLogBox();
      return;
    }
    // 兼容旧进程尚无 progress_logs 字段时的实时流记录
    if (run.progress_msg) {
      const kind = run.status === 'error' ? 'error' : (run.status === 'done' ? 'success' : 'loading');
      appendLogEntry(kind, `[${run.project_name || rid}] ${run.progress_msg}`, run.updated_at || '');
    }
  }

  function setStatusBanner(kind, msg, opts) {
    const el = document.getElementById('dr-exec-status');
    if (!el) return;
    if (!msg) {
      el.style.display = 'none';
      el.textContent = '';
      return;
    }
    el.style.display = 'flex';
    el.className = `cs-inspect-status ${kind || 'loading'}`;
    el.textContent = msg;
    if (!opts || opts.log !== false) {
      appendLogEntry(kind || 'loading', msg, opts && opts.at);
    }
  }

  const POLL_MAX_TRANSIENT_FAILS = 5;

  function stopPolling() {
    if (STATE.pollTimer) {
      clearInterval(STATE.pollTimer);
      STATE.pollTimer = null;
    }
    STATE.pollInFlight = false;
    STATE.pollFailCount = 0;
    STATE.pollRunId = null;
  }

  function isRetryablePollError(e) {
    const status = e && typeof e.httpStatus === 'number' ? e.httpStatus : 0;
    // 4xx（如 401/403/404）属于明确业务/鉴权错误，无需无意义重试；网络中断(status=0)与 5xx 均允许重试
    if (status >= 400 && status < 500) return false;
    return true;
  }

  async function pollOnce(runId) {
    if (STATE.pollInFlight || STATE.pollRunId !== runId) return;
    STATE.pollInFlight = true;
    let det = null;
    try {
      det = await apiJson(`/api/drawing_reader/runs/${encodeURIComponent(runId)}`);
      STATE.pollFailCount = 0;
    } catch (e) {
      STATE.pollInFlight = false;
      if (STATE.pollRunId !== runId) return;
      if (!isRetryablePollError(e)) {
        stopPolling();
        setStatusBanner('error', `轮询状态失败（HTTP ${e.httpStatus}）：${e.message}`);
        return;
      }
      STATE.pollFailCount += 1;
      if (STATE.pollFailCount < POLL_MAX_TRANSIENT_FAILS) {
        setStatusBanner(
          'loading',
          `⏳ 8900 状态同步短暂波动，正在自动重试（${STATE.pollFailCount}/${POLL_MAX_TRANSIENT_FAILS}，后台任务不受影响）...`,
          { log: false }
        );
        return;
      }
      stopPolling();
      setStatusBanner(
        'error',
        `⚠️ 连续 ${POLL_MAX_TRANSIENT_FAILS} 次无法连接 8900 状态接口（${e.message}）。后台任务可能仍在运行，请稍后刷新页面查看最新进度。`
      );
      return;
    }

    try {
      if (STATE.pollRunId !== runId) return;
      const runObj = (det && det.run) || {};
      const st = runObj.status;
      if (STATE.activeRunId === runId) {
        STATE.activeDetail = det;
        try {
          renderDetail();
        } catch (renderErr) {
          console.error('[drawing_reader] renderDetail failed during poll:', renderErr);
        }
      }
      try {
        syncRunProgressLogs(runObj);
      } catch (logErr) {
        console.warn('[drawing_reader] syncRunProgressLogs failed:', logErr);
      }
      if (st && String(st).startsWith('running')) {
        setStatusBanner('loading', `⏳ [${runObj.project_name || runId}] ${runObj.progress_msg || st}`, { log: false });
      } else {
        stopPolling();
        await loadRuns(false).catch((err) => console.warn('[drawing_reader] loadRuns after poll failed:', err));
        await loadPresets().catch((err) => console.warn('[drawing_reader] loadPresets after poll failed:', err));
        if (st === 'done' && !runObj.error) {
          setStatusBanner('success', `✅ [${runObj.project_name || runId}] ${runObj.progress_msg || '识图完成'}`, { log: false });
          // 流水线自动衔接：若当前正停留在「③ 三级复核」页签且一、二层均已完结，自动加载三级复核与切片
          if (STATE.activeRunId === runId && STATE.activeSubTab === 'review' && isReviewReady(runObj) && !STATE.activeReview && !STATE.loadingReview) {
            loadReview(false);
          }
        } else {
          setStatusBanner('error', `❌ [${runObj.project_name || runId}] ${runObj.error || runObj.progress_msg || '执行异常'}`, { log: false });
        }
      }
    } finally {
      STATE.pollInFlight = false;
    }
  }

  function startPolling(runId) {
    stopPolling();
    STATE.pollRunId = runId;
    STATE.pollFailCount = 0;
    STATE.pollInFlight = false;
    STATE.pollTimer = setInterval(() => {
      pollOnce(runId);
    }, 1500);
  }

  async function loadPresets() {
    try {
      const data = await apiJson('/api/drawing_reader/presets');
      STATE.presets = data.presets || [];
      renderPresets();
    } catch (e) {
      console.warn('[drawing_reader] loadPresets failed:', e);
    }
  }

  function renderPresets() {
    const box = document.getElementById('dr-presets-bar');
    if (!box) return;
    if (!STATE.presets.length) {
      box.innerHTML = '<span style="font-size:11.5px;color:#64748b;">暂无本地快速目录预设，可直接粘贴任意图纸目录路径运行</span>';
      return;
    }
    box.innerHTML = '<span style="font-size:11.5px;color:#475569;font-weight:700;">快速填入目录：</span>' +
      STATE.presets.map((p, idx) => {
        const ico = p.origin === 'history' ? '🗂️' : '📁';
        return `<button type="button" class="cs-quick-btn" data-dr-preset="${idx}" title="${escHtml(p.source_dir)}">${ico} ${escHtml(p.label)}</button>`;
      }).join('');
    box.querySelectorAll('[data-dr-preset]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const p = STATE.presets[Number(btn.dataset.drPreset)];
        if (!p) return;
        const srcEl = document.getElementById('dr-input-source-dir');
        const nameEl = document.getElementById('dr-input-project-name');
        if (srcEl) srcEl.value = p.source_dir || '';
        if (nameEl) nameEl.value = p.project_name || '';
      });
    });
  }

  async function loadRuns(autoSelect) {
    const listEl = document.getElementById('dr-runs-list');
    try {
      const data = await apiJson('/api/drawing_reader/runs');
      STATE.runs = data.runs || [];
      renderRunsList();
      if (autoSelect && STATE.runs.length && !STATE.activeRunId) {
        await selectRun(STATE.runs[0].run_id);
      } else if (STATE.activeRunId && !STATE.activeDetail) {
        await selectRun(STATE.activeRunId);
      } else if (!STATE.runs.length) {
        renderDetail();
      }
    } catch (e) {
      if (listEl) {
        listEl.innerHTML = `<div style="color:#b91c1c;font-size:12px;padding:8px;">加载识图历史失败：${escHtml(e.message)}</div>`;
      }
    }
  }

  function renderRunsList() {
    const listEl = document.getElementById('dr-runs-list');
    const countEl = document.getElementById('dr-runs-count');
    const railCountEl = document.getElementById('dr-rail-count');
    if (countEl) countEl.textContent = `${STATE.runs.length}`;
    if (railCountEl) railCountEl.textContent = `${STATE.runs.length}`;
    if (!listEl) return;
    if (!STATE.runs.length) {
      listEl.innerHTML = '<div style="font-size:11.5px;color:#64748b;padding:8px 4px;text-align:center;">暂无记录<br/>选目录点一键全跑</div>';
      return;
    }
    listEl.innerHTML = STATE.runs.map((r) => {
      const active = r.run_id === STATE.activeRunId;
      const k = r.kpi || {};
      const border = active ? '2px solid #0f766e' : '1px solid #e2e8f0';
      const bg = active ? '#f0fdf4' : '#ffffff';
      const catPct = k.catalog_acceptance_rate_pct != null ? `${k.catalog_acceptance_rate_pct}%` : '-';
      return `
        <div class="dr-run-card" data-dr-run="${escHtml(r.run_id)}" style="cursor:pointer;border:${border};background:${bg};border-radius:8px;padding:7px 8px;transition:all 0.15s;" title="${escHtml(r.project_name)}&#10;${escHtml(r.source_dir)}&#10;${escHtml(r.run_id)}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;margin-bottom:3px;">
            <div style="font-size:12.5px;font-weight:800;color:#0f172a;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:0;">${escHtml(r.project_name)}</div>
            <button type="button" data-dr-del-run="${escHtml(r.run_id)}" data-dr-del-name="${escHtml(r.project_name)}" data-dr-del-locked="${r.review_status === 'locked_baseline' ? '1' : '0'}" title="删除此识图记录及全部成果文件" style="border:1px solid #fecaca;background:#fff5f5;color:#b91c1c;border-radius:5px;padding:0px 4px;font-size:10.5px;cursor:pointer;line-height:1.4;flex-shrink:0;">🗑️</button>
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;margin-bottom:3px;">
            ${statusBadge(r.review_status || 'draft')}
            <span style="font-size:10px;color:#475569;font-family:monospace;white-space:nowrap;">${r.has_layer1 ? 'L1✓' : 'L1-'} ${r.has_layer2 ? 'L2✓' : 'L2-'}</span>
          </div>
          <div style="font-size:10.5px;color:#475569;display:flex;justify-content:space-between;gap:4px;white-space:nowrap;overflow:hidden;">
            <span>${k.total_frames || 0}框·${escHtml(catPct)}</span>
            <span style="color:#64748b;">${escHtml(fmtTime(r.updated_at, 'short'))}</span>
          </div>
        </div>
      `;
    }).join('');
    listEl.querySelectorAll('[data-dr-run]').forEach((card) => {
      card.addEventListener('click', () => {
        selectRun(card.dataset.drRun);
      });
    });
    listEl.querySelectorAll('[data-dr-del-run]').forEach((btn) => {
      btn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        deleteRun(btn.dataset.drDelRun, btn.dataset.drDelName, btn.dataset.drDelLocked === '1');
      });
    });
  }

  async function deleteRun(runId, projectName, isLocked) {
    if (!runId) return;
    const label = projectName || runId;
    const lockWarn = isLocked ? '\n⚠️ 注意：该任务已三审锁定为基准版本！' : '';
    const ok = window.confirm(
      `确认彻底删除已保存识图任务「${label}」（${runId}）？${lockWarn}\n\n` +
      `将立即清空该任务全部成果文件（第一层/第二层 JSON、Excel、红绿照妖镜 PNG、三级复核记录与原图切片），且不可恢复！\n` +
      `（不会删除你本地的原始 CAD 图纸目录）`
    );
    if (!ok) return;
    setStatusBanner('loading', `⏳ 正在彻底删除「${label}」及其全部成果文件...`);
    try {
      const res = await apiJson(`/api/drawing_reader/runs/${encodeURIComponent(runId)}`, {
        method: 'DELETE',
      });
      if (STATE.activeRunId === runId) {
        stopPolling();
        STATE.activeRunId = null;
        STATE.activeDetail = null;
        STATE.activeReview = null;
      }
      await loadRuns(true);
      setStatusBanner(
        'success',
        `🗑️ 已彻底删除「${res.project_name || label}」（清除 ${res.deleted_files_count || 0} 个成果文件，释放 ${res.freed_kb || 0} KB）`
      );
    } catch (e) {
      setStatusBanner('error', `删除失败：${e.message}`);
    }
  }

  async function selectRun(runId) {
    if (!runId) return;
    STATE.activeRunId = runId;
    STATE.activeReview = null;
    STATE.sheetFilterDisc = 'ALL';
    STATE.clauseFilterSheet = 'ALL';
    STATE.clauseFilterQuery = '';
    renderRunsList();
    STATE.loadingDetail = true;
    let det = null;
    try {
      det = await apiJson(`/api/drawing_reader/runs/${encodeURIComponent(runId)}`);
    } catch (e) {
      STATE.loadingDetail = false;
      setStatusBanner('error', `读取任务详情失败：${e.message}`);
      return;
    }
    STATE.activeDetail = det;
    STATE.loadingDetail = false;
    // 自动同步输入框方便重跑/复测
    const srcEl = document.getElementById('dr-input-source-dir');
    const nameEl = document.getElementById('dr-input-project-name');
    if (srcEl && det.run && det.run.source_dir) srcEl.value = det.run.source_dir;
    if (nameEl && det.run && det.run.project_name) nameEl.value = det.run.project_name;

    try {
      renderDetail();
    } catch (renderErr) {
      console.error('[drawing_reader] renderDetail failed in selectRun:', renderErr);
    }
    try {
      syncRunProgressLogs(det.run);
    } catch (logErr) {
      console.warn('[drawing_reader] syncRunProgressLogs failed in selectRun:', logErr);
    }
    if (STATE.activeSubTab === 'review') {
      if (isReviewReady(det.run)) {
        loadReview(false);
      } else {
        renderReviewWaitingPlaceholder(det.run);
      }
    }
    if (det.run && det.run.status && det.run.status.startsWith('running')) {
      setStatusBanner('loading', `⏳ [${det.run.project_name}] ${det.run.progress_msg || '后台执行中...'}`, { log: false });
      startPolling(runId);
    } else {
      stopPolling();
    }
  }

  async function executeRun(mode, reuseActiveRunId) {
    const srcEl = document.getElementById('dr-input-source-dir');
    const nameEl = document.getElementById('dr-input-project-name');
    const source_dir = (srcEl && srcEl.value || '').trim();
    const project_name = (nameEl && nameEl.value || '').trim();
    if (!source_dir) {
      setStatusBanner('error', '请先输入或点选本地图纸目录路径');
      return;
    }
    const modeLabel = mode === 'layer1' ? '第一层识图' : (mode === 'layer2' ? '第二层识图' : '一键全跑（两层+照妖镜）');
    setStatusBanner('loading', `⏳ 正在提交【${modeLabel}】任务...`);
    try {
      const body = { source_dir, project_name, mode };
      const normIn = source_dir.replace(/\/+$/, '');
      const activeRun = STATE.activeDetail && STATE.activeDetail.run;
      const activeSrc = (activeRun && activeRun.source_dir || '').replace(/\/+$/, '');
      const sameSourceAsActive = Boolean(STATE.activeRunId && activeSrc && activeSrc === normIn && activeRun.review_status !== 'locked_baseline');
      if (reuseActiveRunId && sameSourceAsActive) {
        body.run_id = STATE.activeRunId;
      }
      const res = await apiJson('/api/drawing_reader/runs/execute', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      STATE.activeRunId = res.run_id;
      STATE.activeReview = null;
      if (mode === 'layer2') {
        STATE.activeSubTab = 'layer2';
      } else if (mode === 'layer1') {
        STATE.activeSubTab = 'layer1';
      }
      await loadRuns(false);
      await selectRun(res.run_id);
      startPolling(res.run_id);
    } catch (e) {
      setStatusBanner('error', `启动识图失败：${e.message}`);
    }
  }

  async function triggerThreeLevelReview() {
    const srcEl = document.getElementById('dr-input-source-dir');
    const normIn = ((srcEl && srcEl.value) || '').trim().replace(/\/+$/, '');
    let targetRun = (STATE.activeDetail && STATE.activeDetail.run) || null;
    if (normIn && (!targetRun || (targetRun.source_dir || '').replace(/\/+$/, '') !== normIn)) {
      const matched = (STATE.runs || []).find((r) => (r.source_dir || '').replace(/\/+$/, '') === normIn);
      if (matched) {
        await selectRun(matched.run_id);
        targetRun = (STATE.activeDetail && STATE.activeDetail.run) || matched;
      }
    }
    if (!targetRun) {
      setStatusBanner('error', '请先运行【① 仅跑第一层】和【② 仅跑第二层】（或【一键全跑】），再发起三级复核');
      return;
    }
    if (targetRun.status && String(targetRun.status).startsWith('running')) {
      setStatusBanner('loading', `⏳ 任务「${targetRun.project_name}」仍在识图执行中，请等待完成后再进入三级复核`);
      return;
    }
    if (!targetRun.has_layer1 && !targetRun.has_layer2) {
      setStatusBanner('error', '当前任务尚无一、二层识图成果，请先运行识图');
      return;
    }
    if (targetRun.has_layer1 && !targetRun.has_layer2) {
      const go = window.confirm(
        `任务「${targetRun.project_name}」仅完成了【① 第一层】，尚未运行【② 第二层】（缺少构件几何与红绿照妖镜）。\n\n建议先点击【② 仅跑第二层】在同一任务中补齐第二层后再做三级复核。\n\n确定仍要仅基于第一层直接进入三级复核吗？`
      );
      if (!go) {
        setStatusBanner('success', '💡 请点击【② 仅跑第二层】，系统将自动复用当前任务补齐第二层成果');
        return;
      }
    } else if (!targetRun.has_layer1 && targetRun.has_layer2) {
      const go = window.confirm(
        `任务「${targetRun.project_name}」仅完成了【② 第二层】，尚未运行【① 第一层】（缺少目录验收与计量计价说明）。\n\n建议先点击【① 仅跑第一层】在同一任务中补齐第一层。\n\n确定仍要直接进入三级复核吗？`
      );
      if (!go) {
        setStatusBanner('success', '💡 请点击【① 仅跑第一层】，系统将自动复用当前任务补齐第一层成果');
        return;
      }
    }
    switchSubTab('review');
    if (!STATE.activeReview && !STATE.loadingReview) {
      await loadReview(false);
    }
    setStatusBanner('success', `⚖️ 已进入「${targetRun.project_name}」三级复核签审台（一级残差核销 → 二级原图切片盲抽 → 三级终审锁版）`);
    const revPane = document.getElementById('dr-pane-review');
    if (revPane) {
      revPane.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function switchSubTab(sub) {
    STATE.activeSubTab = sub;
    document.querySelectorAll('#cs-ws-drawing_reader .dr-sub-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.drSub === sub);
    });
    const l1Pane = document.getElementById('dr-pane-layer1');
    const l2Pane = document.getElementById('dr-pane-layer2');
    const revPane = document.getElementById('dr-pane-review');
    const gvPane = document.getElementById('dr-pane-gtjverify');
    if (l1Pane) l1Pane.style.display = sub === 'layer1' ? 'block' : 'none';
    if (l2Pane) l2Pane.style.display = sub === 'layer2' ? 'block' : 'none';
    if (revPane) revPane.style.display = sub === 'review' ? 'block' : 'none';
    if (gvPane) gvPane.style.display = sub === 'gtjverify' ? 'block' : 'none';
    if (sub === 'review' && STATE.activeRunId && !STATE.activeReview && !STATE.loadingReview) {
      const activeRun = STATE.activeDetail && STATE.activeDetail.run;
      if (isReviewReady(activeRun)) {
        loadReview(false);
      } else {
        renderReviewWaitingPlaceholder(activeRun);
      }
    }
    if (sub === 'gtjverify' && !STATE.gtjVerifyMounted) {
      renderGtjVerifyPane();
    }
  }

  function openLightbox(imgUrl, title, subtitle) {
    let modal = document.getElementById('dr-lightbox-modal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'dr-lightbox-modal';
      modal.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,0.85);z-index:10050;display:none;flex-direction:column;padding:18px;backdrop-filter:blur(3px);';
      modal.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;color:#f8fafc;margin-bottom:10px;gap:12px;">
          <div style="min-width:0;">
            <div id="dr-lb-title" style="font-size:15px;font-weight:800;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"></div>
            <div id="dr-lb-sub" style="font-size:12px;color:#cbd5e1;margin-top:2px;"></div>
          </div>
          <div style="display:flex;gap:8px;flex-shrink:0;">
            <a id="dr-lb-open" target="_blank" rel="noopener" style="padding:6px 12px;border-radius:6px;background:#0f766e;color:#fff;font-size:12px;font-weight:700;text-decoration:none;">新标签打开原图</a>
            <a id="dr-lb-dl" download style="padding:6px 12px;border-radius:6px;background:#334155;color:#fff;font-size:12px;font-weight:700;text-decoration:none;">下载 PNG</a>
            <button type="button" id="dr-lb-close" style="padding:6px 12px;border-radius:6px;background:#dc2626;color:#fff;border:none;font-size:12px;font-weight:700;cursor:pointer;">✕ 关闭 (Esc)</button>
          </div>
        </div>
        <div id="dr-lb-stage" style="flex:1;overflow:auto;display:flex;align-items:center;justify-content:center;background:#0b1120;border-radius:10px;border:1px solid rgba(255,255,255,0.15);padding:12px;">
          <img id="dr-lb-img" alt="红绿叠加验收大图" style="max-width:100%;max-height:100%;object-fit:contain;border-radius:6px;background:#fff;" />
        </div>
      `;
      document.body.appendChild(modal);
      modal.addEventListener('click', (e) => {
        if (e.target === modal || e.target.id === 'dr-lb-close' || e.target.id === 'dr-lb-stage') {
          modal.style.display = 'none';
        }
      });
      window.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && modal.style.display !== 'none') {
          modal.style.display = 'none';
        }
      });
    }
    document.getElementById('dr-lb-title').textContent = title || '红绿叠加验收图';
    document.getElementById('dr-lb-sub').textContent = subtitle || '灰=原始CAD底图 | 绿=已识别入账构件 | 红=未识别/未配对残差';
    const fullUrl = withToken(imgUrl);
    const dlUrl = withToken(imgUrl + (imgUrl.indexOf('?') >= 0 ? '&download=1' : '?download=1'));
    document.getElementById('dr-lb-img').src = fullUrl;
    document.getElementById('dr-lb-open').href = fullUrl;
    document.getElementById('dr-lb-dl').href = dlUrl;
    modal.style.display = 'flex';
  }

  function renderXlsxActionButtons(xlsxArt, previewLabel, accentColor, dlLabel) {
    if (!xlsxArt) return '';
    const prevUrl = xlsxArt.preview_url || (xlsxArt.url ? xlsxArt.url.replace('/file/', '/preview_xlsx/') : '');
    const dlUrl = xlsxArt.download_url || '';
    const title = xlsxArt.name || previewLabel || 'Excel 成果文件';
    const bg = accentColor || '#0f766e';
    const dlTxt = dlLabel || '⬇️ 下载';
    return `
      <span style="display:inline-flex;align-items:center;gap:4px;">
        <button type="button" class="cs-quick-btn dr-xlsx-preview-btn"
          data-preview-url="${escHtml(prevUrl)}"
          data-download-url="${escHtml(dlUrl)}"
          data-title="${escHtml(title)}"
          style="background:${bg};color:#fff;border-color:${bg};font-weight:700;cursor:pointer;"
          title="点击在线预览所有工作表内容">${escHtml(previewLabel)} (${xlsxArt.size_kb}KB)</button>
        <a class="cs-quick-btn" href="${escHtml(withToken(dlUrl))}" download
          style="background:#fff;color:${bg};border-color:${bg};text-decoration:none;font-weight:700;"
          title="下载原版 Excel 文件">${escHtml(dlTxt)}</a>
      </span>
    `;
  }

  function bindXlsxPreviewButtons(container) {
    if (!container) return;
    container.querySelectorAll('.dr-xlsx-preview-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        openXlsxPreview({
          preview_url: btn.dataset.previewUrl || '',
          download_url: btn.dataset.downloadUrl || '',
          name: btn.dataset.title || '',
        }, btn.dataset.title || 'Excel 成果预览');
      });
    });
  }

  async function openXlsxPreview(xlsxArt, titleLabel) {
    let modal = document.getElementById('dr-xlsx-preview-modal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'dr-xlsx-preview-modal';
      modal.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,0.72);z-index:10060;display:none;align-items:center;justify-content:center;padding:18px;backdrop-filter:blur(3px);';
      modal.innerHTML = `
        <div style="background:#fff;border-radius:12px;width:min(1300px,96vw);height:min(88vh,920px);display:flex;flex-direction:column;overflow:hidden;box-shadow:0 24px 60px rgba(15,23,42,0.35);">
          <div style="padding:12px 16px;background:#0f172a;color:#f8fafc;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
            <div style="min-width:0;flex:1;">
              <div id="dr-xp-title" style="font-size:15px;font-weight:800;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">📊 Excel 在线预览</div>
              <div id="dr-xp-meta" style="font-size:11.5px;color:#cbd5e1;margin-top:2px;">加载中...</div>
            </div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;flex-shrink:0;">
              <input type="text" id="dr-xp-search" placeholder="🔍 当前工作表内搜索..." style="padding:5px 10px;border-radius:6px;border:1px solid #475569;background:#1e293b;color:#f8fafc;font-size:12px;width:200px;" />
              <a id="dr-xp-dl" download style="padding:6px 12px;border-radius:6px;background:#0f766e;color:#fff;font-size:12px;font-weight:700;text-decoration:none;">⬇️ 下载 Excel</a>
              <button type="button" id="dr-xp-close" style="padding:6px 12px;border-radius:6px;background:#dc2626;color:#fff;border:none;font-size:12px;font-weight:700;cursor:pointer;">✕ 关闭 (Esc)</button>
            </div>
          </div>
          <div id="dr-xp-tabs" style="padding:8px 14px;background:#f1f5f9;border-bottom:1px solid #cbd5e1;display:flex;gap:6px;overflow-x:auto;flex-shrink:0;"></div>
          <div id="dr-xp-body" style="flex:1;min-height:0;display:flex;flex-direction:column;gap:8px;overflow:hidden;padding:12px 16px;background:#fff;"></div>
          <div id="dr-xp-footer" style="padding:7px 16px;background:#f8fafc;border-top:1px solid #e2e8f0;font-size:11.5px;color:#475569;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-shrink:0;"></div>
        </div>
      `;
      document.body.appendChild(modal);
      modal.addEventListener('click', (e) => {
        if (e.target === modal || e.target.id === 'dr-xp-close') {
          modal.style.display = 'none';
        }
      });
      window.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && modal.style.display !== 'none') {
          modal.style.display = 'none';
        }
      });
    }

    const titleEl = document.getElementById('dr-xp-title');
    const metaEl = document.getElementById('dr-xp-meta');
    const tabsEl = document.getElementById('dr-xp-tabs');
    const bodyEl = document.getElementById('dr-xp-body');
    const footerEl = document.getElementById('dr-xp-footer');
    const searchEl = document.getElementById('dr-xp-search');
    const dlEl = document.getElementById('dr-xp-dl');

    titleEl.textContent = `📊 ${titleLabel || xlsxArt.name || 'Excel 成果预览'}`;
    metaEl.textContent = '⏳ 正在解析工作簿内容...';
    tabsEl.innerHTML = '';
    bodyEl.innerHTML = '<div style="padding:36px;text-align:center;color:#64748b;font-size:13px;">⏳ 正在读取工作表数据，请稍候...</div>';
    footerEl.textContent = '';
    if (searchEl) searchEl.value = '';
    if (dlEl && xlsxArt.download_url) dlEl.href = withToken(xlsxArt.download_url);
    modal.style.display = 'flex';

    try {
      const data = await apiJson(xlsxArt.preview_url);
      const sheets = data.sheets || [];
      metaEl.textContent = `${data.file_name || ''} · 共 ${data.sheet_count || sheets.length} 个工作表 · ${data.size_kb || 0} KB`;
      if (dlEl && data.download_url) dlEl.href = withToken(data.download_url);

      let activeIdx = 0;
      let activePage = 0;
      const PAGE_SIZE = 150;
      function renderActiveSheet() {
        tabsEl.innerHTML = sheets.map((sh, i) => `
          <button type="button" data-xp-tab="${i}" style="padding:5px 11px;border-radius:6px;border:1px solid ${i === activeIdx ? '#0f766e' : '#cbd5e1'};background:${i === activeIdx ? '#0f766e' : '#fff'};color:${i === activeIdx ? '#fff' : '#334155'};font-size:12px;font-weight:700;cursor:pointer;white-space:nowrap;">
            ${escHtml(sh.name)} <span style="opacity:0.78;font-weight:500;">(${sh.total_rows || 0})</span>
          </button>
        `).join('');
        tabsEl.querySelectorAll('[data-xp-tab]').forEach((b) => {
          b.addEventListener('click', () => {
            activeIdx = Number(b.dataset.xpTab);
            activePage = 0;
            renderActiveSheet();
          });
        });

        const sh = sheets[activeIdx];
        if (!sh || !(sh.rows || []).length) {
          bodyEl.innerHTML = '<div style="padding:32px;text-align:center;color:#94a3b8;">该工作表为空</div>';
          footerEl.textContent = '';
          return;
        }
        const q = ((searchEl && searchEl.value) || '').trim().toLowerCase();
        const hIdx = Number(sh.header_row_idx || 0);
        const bannerRows = sh.rows.slice(0, hIdx).filter((r) => r.some((c) => String(c || '').trim()));
        const headerRow = sh.rows[hIdx] || [];
        const dataRows = sh.rows.slice(hIdx + 1);
        const filteredRows = q
          ? dataRows.filter((r) => r.some((c) => String(c || '').toLowerCase().indexOf(q) >= 0))
          : dataRows;
        const totalPages = Math.max(1, Math.ceil(filteredRows.length / PAGE_SIZE));
        if (activePage >= totalPages) activePage = totalPages - 1;
        const pageStart = activePage * PAGE_SIZE;
        const pageRows = filteredRows.slice(pageStart, pageStart + PAGE_SIZE);

        function visualLen(str) {
          const s = String(str || '');
          let n = 0;
          for (let i = 0; i < s.length; i += 1) {
            n += s.charCodeAt(i) > 127 ? 2 : 1;
          }
          return n;
        }

        function computeColMeta(hdr, rowsSample) {
          const numRe = /^-?\d+(?:\.\d+)?%?$/;
          return hdr.map((h, ci) => {
            const hLen = visualLen(h);
            let nonEmpty = 0;
            let numHits = 0;
            let maxValLen = 0;
            const limit = Math.min(rowsSample.length, 80);
            for (let ri = 0; ri < limit; ri += 1) {
              const row = rowsSample[ri] || [];
              const filledInRow = row.filter((c) => String(c || '').trim()).length;
              if (filledInRow <= 1) continue;
              const raw = String(row[ci] || '').trim();
              if (!raw) continue;
              nonEmpty += 1;
              if (numRe.test(raw)) numHits += 1;
              const lineMax = raw.split(/\r?\n/).reduce((mx, ln) => Math.max(mx, visualLen(ln)), 0);
              if (lineMax > maxValLen) maxValLen = lineMax;
            }
            const isNumeric = nonEmpty > 0 && (numHits / nonEmpty) >= 0.75;
            const headerMin = Math.min(240, Math.max(68, Math.round(hLen * 7.8) + 26));
            let minPx = headerMin;
            let maxPx = 360;
            let align = 'left';
            let nowrap = false;
            if (isNumeric) {
              minPx = Math.max(headerMin, Math.min(160, Math.round(maxValLen * 8) + 24));
              maxPx = 180;
              align = 'right';
              nowrap = true;
            } else if (maxValLen <= 16) {
              minPx = Math.max(headerMin, Math.min(200, Math.round(maxValLen * 8) + 24));
              maxPx = 220;
              nowrap = maxValLen <= 12;
            } else if (maxValLen <= 40) {
              minPx = Math.max(headerMin, Math.min(260, Math.round(maxValLen * 7.2) + 24));
              maxPx = 320;
            } else {
              minPx = Math.max(headerMin, 240);
              maxPx = 480;
            }
            return { minPx, maxPx, align, nowrap, isNumeric };
          });
        }

        const colMeta = computeColMeta(headerRow, dataRows);

        const bannerHtml = bannerRows.length
          ? `<div style="flex-shrink:0;display:flex;flex-direction:column;gap:6px;">${bannerRows.map((r) => {
            const parts = r.map((c) => String(c || '').trim()).filter(Boolean);
            const txt = parts.join('   ·   ');
            let bg = '#f8fafc';
            let bd = '#cbd5e1';
            let fg = '#0f172a';
            if (txt.includes('❌') || txt.includes('FAIL') || txt.includes('未闭合')) {
              bg = '#fef2f2'; bd = '#fecaca'; fg = '#991b1b';
            } else if (txt.includes('⚠️')) {
              bg = '#fffbeb'; bd = '#fde68a'; fg = '#92400e';
            } else if (txt.includes('PASS') || txt.includes('✅')) {
              bg = '#f0fdf4'; bd = '#bbf7d0'; fg = '#166534';
            }
            return `<div style="padding:7px 12px;border-radius:6px;background:${bg};border:1px solid ${bd};color:${fg};font-size:12.5px;font-weight:700;line-height:1.5;word-break:break-word;overflow-wrap:anywhere;">${escHtml(txt)}</div>`;
          }).join('')}</div>`
          : '';

        const thHtml = `<th style="width:46px;min-width:46px;text-align:center;background:#f1f5f9;position:sticky;top:0;left:0;z-index:4;color:#64748b;padding:9px 8px;border-bottom:2px solid #cbd5e1;border-right:1px solid #cbd5e1;font-size:12px;">#</th>` +
          headerRow.map((h, ci) => {
            const m = colMeta[ci] || { minPx: 80, align: 'left' };
            return `<th style="background:#f1f5f9;position:sticky;top:0;z-index:3;white-space:nowrap;font-weight:800;color:#0f172a;padding:9px 12px;border-bottom:2px solid #cbd5e1;border-right:1px solid #e2e8f0;text-align:${m.align};min-width:${m.minPx}px;font-size:12.5px;">${escHtml(h || '')}</th>`;
          }).join('');

        const tbodyHtml = pageRows.map((r, idxInPage) => {
          const rIdx = pageStart + idxInPage;
          const isEmpty = !r.some((c) => String(c || '').trim());
          if (isEmpty) {
            return `<tr><td colspan="${headerRow.length + 1}" style="height:10px;padding:0;background:#f1f5f9;border-bottom:1px solid #e2e8f0;"></td></tr>`;
          }
          const nonEmptyCount = r.filter((c) => String(c || '').trim()).length;
          const isSubSection = nonEmptyCount === 1 && String(r[0] || '').trim().length > 0 && headerRow.length >= 3;
          if (isSubSection) {
            const txt0 = String(r[0] || '');
            const isWarn = txt0.includes('⚠️') || txt0.includes('❌');
            const rowBg = isWarn ? '#fef2f2' : '#e2e8f0';
            const rowFg = isWarn ? '#991b1b' : '#0f172a';
            return `<tr style="background:${rowBg};"><td style="text-align:center;color:#64748b;font-size:11px;padding:7px 8px;border-bottom:1px solid #cbd5e1;border-right:1px solid #cbd5e1;background:${rowBg};position:sticky;left:0;z-index:1;">${rIdx + 1}</td><td colspan="${headerRow.length}" style="font-weight:800;color:${rowFg};font-size:12px;padding:7px 12px;border-bottom:1px solid #cbd5e1;word-break:break-word;">${escHtml(txt0)}</td></tr>`;
          }
          const prevRow = rIdx > 0 ? filteredRows[rIdx - 1] : null;
          const prevWasEmpty = prevRow && !prevRow.some((c) => String(c || '').trim());
          const isSubHeader = prevWasEmpty && nonEmptyCount >= 2;
          const rowBg = isSubHeader ? '#e2e8f0' : (rIdx % 2 === 1 ? '#f8fafc' : '#fff');
          const rowBorder = isSubHeader ? '#cbd5e1' : '#f1f5f9';
          return `
            <tr style="background:${rowBg};">
              <td style="text-align:center;color:#94a3b8;font-size:11px;user-select:none;padding:8px 8px;border-bottom:1px solid ${rowBorder};border-right:1px solid #e2e8f0;background:${rowBg};position:sticky;left:0;z-index:1;">${rIdx + 1}</td>
              ${headerRow.map((_, ci) => {
                const c = r[ci] !== undefined ? r[ci] : '';
                const m = colMeta[ci] || { minPx: 80, maxPx: 360, align: 'left', nowrap: false, isNumeric: false };
                const cellAlign = isSubHeader ? 'left' : m.align;
                const cellWs = (isSubHeader || m.nowrap) ? 'nowrap' : 'pre-wrap';
                const cellBreak = (isSubHeader || m.nowrap) ? 'normal' : 'break-word';
                const cellWeight = isSubHeader ? '800' : '400';
                const cellColor = isSubHeader ? '#0f172a' : '#1e293b';
                const numStyle = (!isSubHeader && m.isNumeric) ? 'font-variant-numeric:tabular-nums;' : '';
                return `<td style="font-size:12px;line-height:1.5;font-weight:${cellWeight};color:${cellColor};padding:8px 12px;min-width:${m.minPx}px;max-width:${m.maxPx}px;text-align:${cellAlign};white-space:${cellWs};word-break:${cellBreak};vertical-align:top;border-bottom:1px solid ${rowBorder};border-right:1px solid #f1f5f9;${numStyle}">${escHtml(c || '')}</td>`;
              }).join('')}
            </tr>
          `;
        }).join('') || `<tr><td colspan="${headerRow.length + 1}" style="text-align:center;padding:24px;color:#94a3b8;">当前筛选条件下无匹配数据</td></tr>`;

        bodyEl.innerHTML = `
          ${bannerHtml}
          <div class="dr-xp-table-wrap" style="flex:1;min-height:0;border:1px solid #cbd5e1;border-radius:8px;overflow:auto;background:#fff;">
            <table class="cs-table" style="margin:0;border-collapse:separate;border-spacing:0;width:max-content;min-width:100%;">
              <thead><tr>${thHtml}</tr></thead>
              <tbody>${tbodyHtml}</tbody>
            </table>
          </div>
        `;
        const wrapEl = bodyEl.querySelector('.dr-xp-table-wrap');
        if (wrapEl) {
          wrapEl.scrollTop = 0;
          wrapEl.scrollLeft = 0;
        }
        const pagerHtml = totalPages > 1
          ? `<span style="display:inline-flex;align-items:center;gap:6px;">
              <button type="button" id="dr-xp-prev" ${activePage <= 0 ? 'disabled' : ''} style="padding:2px 8px;border-radius:5px;border:1px solid #cbd5e1;background:#fff;cursor:${activePage <= 0 ? 'not-allowed' : 'pointer'};font-size:11.5px;">◀ 上一页</button>
              <span>第 <b>${activePage + 1}</b> / ${totalPages} 页</span>
              <button type="button" id="dr-xp-next" ${activePage >= totalPages - 1 ? 'disabled' : ''} style="padding:2px 8px;border-radius:5px;border:1px solid #cbd5e1;background:#fff;cursor:${activePage >= totalPages - 1 ? 'not-allowed' : 'pointer'};font-size:11.5px;">下一页 ▶</button>
            </span>`
          : '';
        footerEl.innerHTML = `
          <span>当前工作表：<b>${escHtml(sh.name)}</b> · 第 ${filteredRows.length ? pageStart + 1 : 0}-${Math.min(pageStart + PAGE_SIZE, filteredRows.length)} / ${filteredRows.length} 条（共 ${dataRows.length} 行 · ${sh.total_cols} 列）</span>
          ${pagerHtml}
          <span>${sh.truncated ? '⚠️ 预览已截断至前 ' + sh.shown_rows + ' 行，全量请点击右上角【下载 Excel】' : '✅ 完整工作表数据'}</span>
        `;
        const prevBtn = document.getElementById('dr-xp-prev');
        const nextBtn = document.getElementById('dr-xp-next');
        if (prevBtn) prevBtn.addEventListener('click', () => { if (activePage > 0) { activePage -= 1; renderActiveSheet(); } });
        if (nextBtn) nextBtn.addEventListener('click', () => { if (activePage < totalPages - 1) { activePage += 1; renderActiveSheet(); } });
      }

      if (searchEl) {
        searchEl.oninput = () => {
          activePage = 0;
          renderActiveSheet();
        };
      }
      renderActiveSheet();
    } catch (e) {
      metaEl.textContent = '加载失败';
      bodyEl.innerHTML = `<div style="padding:28px;color:#b91c1c;text-align:center;">❌ Excel 在线预览加载失败：${escHtml(e.message)}（可点击右上角【下载 Excel】直接本地打开）</div>`;
    }
  }

  async function openGlodonKbChunkModal(chunkId, fallbackTitle) {
    if (!chunkId) return;
    let modal = document.getElementById('dr-kb-chunk-modal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'dr-kb-chunk-modal';
      modal.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,0.68);z-index:10070;display:none;align-items:center;justify-content:center;padding:18px;backdrop-filter:blur(2px);';
      modal.innerHTML = `
        <div style="background:#fff;border-radius:12px;width:min(860px,95vw);max-height:84vh;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 24px 60px rgba(15,23,42,0.35);">
          <div style="padding:12px 16px;background:#0f172a;color:#f8fafc;display:flex;justify-content:space-between;align-items:center;gap:12px;">
            <div style="min-width:0;flex:1;">
              <div id="dr-kb-title" style="font-size:14.5px;font-weight:800;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">📖 广联达官方操作手册原文</div>
              <div id="dr-kb-meta" style="font-size:11.5px;color:#cbd5e1;margin-top:2px;">加载中...</div>
            </div>
            <button type="button" id="dr-kb-close" style="padding:5px 12px;border-radius:6px;background:#dc2626;color:#fff;border:none;font-size:12px;font-weight:700;cursor:pointer;flex-shrink:0;">✕ 关闭 (Esc)</button>
          </div>
          <div id="dr-kb-body" style="flex:1;overflow:auto;padding:16px 18px;font-size:13px;line-height:1.72;color:#1e293b;white-space:pre-wrap;word-break:break-word;background:#fff;"></div>
        </div>
      `;
      document.body.appendChild(modal);
      modal.addEventListener('click', (e) => {
        if (e.target === modal || e.target.id === 'dr-kb-close') {
          modal.style.display = 'none';
        }
      });
      window.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && modal.style.display !== 'none') {
          modal.style.display = 'none';
        }
      });
    }
    const titleEl = document.getElementById('dr-kb-title');
    const metaEl = document.getElementById('dr-kb-meta');
    const bodyEl = document.getElementById('dr-kb-body');
    titleEl.textContent = `📖 ${fallbackTitle || '广联达官方操作手册'}`;
    metaEl.textContent = '⏳ 正在从 software_manuals_kb.db 读取官方手册原文章节...';
    bodyEl.textContent = '';
    modal.style.display = 'flex';
    try {
      const data = await apiJson(`/api/drawing_reader/manual_kb/chunk/${encodeURIComponent(chunkId)}`);
      const ch = data.chunk || {};
      titleEl.textContent = `📖 ${ch.software || '广联达'} · ${ch.chapter_path || fallbackTitle || ''}`;
      metaEl.textContent = `知识库来源：官方完整操作手册 (software_manuals_kb.db #${ch.id || chunkId}) · 模块：${ch.module_cat || '-'} · 阶段：${ch.sop_step || '-'}`;
      bodyEl.textContent = ch.content || '（该章节暂无正文内容）';
    } catch (e) {
      metaEl.textContent = '加载失败';
      bodyEl.textContent = `❌ 无法加载官方手册章节：${e.message}`;
    }
  }

  function showWinUnavailablePdfDialog(winReason) {
    return new Promise((resolve) => {
      if (typeof document === 'undefined' || !document.body) {
        const msg =
          `未检测到已开启的 Windows 天正节点，无法采用天正内转 PDF。\n` +
          `原因：${winReason || 'Windows 工作站离线'}\n\n` +
          `点击【确定】改用 Mac 本地纯代码矢量渲染链路；点击【取消】放弃本次操作（先打开 Windows 后重试）。`;
        resolve(typeof window !== 'undefined' && typeof window.confirm === 'function' ? window.confirm(msg) : false);
        return;
      }
      const existing = document.getElementById('dr-win-pdf-modal');
      if (existing) existing.remove();

      const overlay = document.createElement('div');
      overlay.id = 'dr-win-pdf-modal';
      overlay.style.cssText =
        'position:fixed;inset:0;z-index:99999;background:rgba(15,23,42,0.55);' +
        'display:flex;align-items:center;justify-content:center;padding:16px;';
      overlay.innerHTML = `
        <div style="background:#fff;border-radius:12px;max-width:480px;width:100%;padding:20px 22px;box-shadow:0 20px 45px rgba(15,23,42,0.28);border:1px solid #fed7aa;">
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:10px;">
            <span style="font-size:20px;">⚠️</span>
            <h4 style="margin:0;font-size:15.5px;color:#9a3412;">Windows 未打开，无法使用天正内转 PDF</h4>
          </div>
          <p style="margin:0 0 10px;font-size:13px;color:#334155;line-height:1.6;">
            两层识图默认优先调用 <b>Windows AutoCAD + 天正建筑</b> 原生按图框导出矢量 PDF，但当前未检测到在线的 Windows 工作站。
          </p>
          <div style="background:#fff7ed;border:1px solid #fdba74;border-radius:8px;padding:8px 10px;margin-bottom:16px;font-size:11.5px;color:#9a3412;word-break:break-all;">
            <b>检测详情：</b>${escHtml(winReason || 'Windows 工作站未开启或 SSH 不可达')}
          </div>
          <div style="display:flex;justify-content:flex-end;gap:10px;flex-wrap:wrap;">
            <button type="button" id="dr-win-pdf-cancel" class="cs-quick-btn" style="background:#f8fafc;color:#334155;border-color:#cbd5e1;font-weight:600;">取消（先开 Windows 后重试）</button>
            <button type="button" id="dr-win-pdf-mac" class="cs-quick-btn" style="background:#0284c7;color:#fff;border-color:#0284c7;font-weight:700;">采用 Mac 本地矢量渲染</button>
          </div>
        </div>
      `;
      document.body.appendChild(overlay);

      const close = (useMac) => {
        overlay.remove();
        resolve(Boolean(useMac));
      };
      const cancelBtn = document.getElementById('dr-win-pdf-cancel');
      const macBtn = document.getElementById('dr-win-pdf-mac');
      if (cancelBtn) cancelBtn.addEventListener('click', () => close(false));
      if (macBtn) macBtn.addEventListener('click', () => close(true));
      overlay.addEventListener('click', (ev) => {
        if (ev.target === overlay) close(false);
      });
    });
  }

  async function triggerExportFramePdfs(runId, btnEl, engine = 'win_tarch') {
    if (!runId) return;
    const isMacFallback = engine === 'mac_vector';
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = isMacFallback ? '⏳ Mac本地转PDF中...' : '⏳ 检测天正节点...';
    }
    setStatusBanner(
      'loading',
      isMacFallback
        ? '⏳ 正在提交【Mac 本地纯代码矢量渲染】按图框转存 PDF 至原文件夹 pdf 子目录...'
        : '⏳ 正在检测 Windows 天正节点，优先采用【天正内转 PDF】...'
    );
    try {
      const res = await apiJson(`/api/drawing_reader/runs/${encodeURIComponent(runId)}/export_pdf`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ engine }),
      });
      if (res && res.status === 'win_unavailable') {
        if (btnEl) {
          btnEl.disabled = false;
          btnEl.textContent = '📄 按图框转存 PDF';
        }
        setStatusBanner(
          'error',
          `⚠️ 未检测到已开启的 Windows 天正节点（${res.win_reason || '离线'}），请选择取消或改用 Mac 本地矢量渲染。`
        );
        const useMac = await showWinUnavailablePdfDialog(res.win_reason || res.message);
        if (useMac) {
          return triggerExportFramePdfs(runId, btnEl, 'mac_vector');
        }
        setStatusBanner('info', '已取消转存 PDF：请先打开 Windows 工作站后再点击【按图框转存 PDF】使用天正内转。');
        return;
      }
      const engLabel = (res && res.engine_label) || (isMacFallback ? 'Mac 本地矢量渲染' : 'Windows 天正内转 PDF');
      if (btnEl) {
        btnEl.textContent = '⏳ 按图框转存PDF中...';
      }
      setStatusBanner('loading', `⏳ 已启动【${engLabel}】按图框导出 PDF → ${res.pdf_dir || '原目录/pdf'}`, { log: true });
      startPolling(runId);
    } catch (e) {
      if (e && e.data && e.data.status === 'win_unavailable') {
        const res = e.data;
        if (btnEl) {
          btnEl.disabled = false;
          btnEl.textContent = '📄 按图框转存 PDF';
        }
        setStatusBanner(
          'error',
          `⚠️ 未检测到已开启的 Windows 天正节点（${res.win_reason || '离线'}），请选择取消或改用 Mac 本地矢量渲染。`
        );
        const useMac = await showWinUnavailablePdfDialog(res.win_reason || res.message);
        if (useMac) {
          return triggerExportFramePdfs(runId, btnEl, 'mac_vector');
        }
        setStatusBanner('info', '已取消转存 PDF：请先打开 Windows 工作站后再点击【按图框转存 PDF】使用天正内转。');
        return;
      }
      setStatusBanner('error', `按图框转存 PDF 失败：${e.message}`);
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.textContent = '📄 按图框转存 PDF';
      }
    }
  }

  function renderDetail() {
    const emptyEl = document.getElementById('dr-detail-empty');
    const bodyEl = document.getElementById('dr-detail-body');
    if (!STATE.activeDetail || !STATE.activeDetail.run) {
      if (emptyEl) emptyEl.style.display = 'block';
      if (bodyEl) bodyEl.style.display = 'none';
      return;
    }
    if (emptyEl) emptyEl.style.display = 'none';
    if (bodyEl) bodyEl.style.display = 'block';

    const det = STATE.activeDetail;
    const run = det.run;
    const hdr = document.getElementById('dr-active-header');
    if (hdr) {
      const isRunning = Boolean(run.status && String(run.status).startsWith('running'));
      const pdfExp = run.pdf_export || null;
      const pdfBtnText = run.status === 'running_pdf_export'
        ? '⏳ 按图框转存PDF中...'
        : (pdfExp && pdfExp.exported_count ? `📄 重新按图框转 PDF (${pdfExp.exported_count}份)` : '📄 按图框转存 PDF');
      hdr.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
          <div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <h3 style="margin:0;font-size:16px;color:#0f172a;">📐 ${escHtml(run.project_name)}</h3>
              ${runStageBadge(run, det.layer2)}
              <span style="font-size:11.5px;color:#64748b;font-family:monospace;">${escHtml(run.run_id)}</span>
            </div>
            <div style="font-size:12px;color:#64748b;margin-top:3px;">
              源目录：<code>${escHtml(run.source_dir)}</code> · 更新：${escHtml(fmtTime(run.updated_at))}${run.elapsed_sec != null ? ` · 耗时 ${run.elapsed_sec}s` : ''}
            </div>
            ${pdfExp && pdfExp.exported_count ? `
              <div style="font-size:11.5px;color:#0369a1;margin-top:3px;font-weight:600;">
                📄 已按图框导出 <b>${pdfExp.exported_count}/${pdfExp.total_frames || pdfExp.exported_count}</b> 份高清矢量 PDF${pdfExp.engine_label ? `（${escHtml(pdfExp.engine_label)}）` : ''}（耗时 ${pdfExp.elapsed_s || '-'}s）→ <code>${escHtml(pdfExp.pdf_dir)}</code>
              </div>
            ` : ''}
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
            ${run.has_layer1 ? `<button type="button" id="dr-btn-export-pdf" class="cs-quick-btn" ${isRunning ? 'disabled' : ''} title="在原图纸文件夹下创建 pdf 子目录，并按实拆图框逐张保存为高清矢量 PDF" style="background:#0284c7;color:#fff;border-color:#0284c7;font-weight:700;cursor:${isRunning ? 'not-allowed' : 'pointer'};opacity:${isRunning ? '0.65' : '1'};">${escHtml(pdfBtnText)}</button>` : ''}
            ${det.artifacts && det.artifacts.layer1 && det.artifacts.layer1.xlsx ? renderXlsxActionButtons(det.artifacts.layer1.xlsx, '👁️ 预览第一层 6-Sheet Excel', '#0f766e', '⬇️ 下载') : ''}
            ${det.artifacts && det.artifacts.layer2 && det.artifacts.layer2.xlsx ? renderXlsxActionButtons(det.artifacts.layer2.xlsx, '👁️ 预览第二层 9-Sheet 构件表', '#1d4ed8', '⬇️ 下载') : ''}
            <button type="button" id="dr-btn-delete-active" class="cs-quick-btn" style="background:#fff5f5;color:#b91c1c;border-color:#fca5a5;font-weight:700;">🗑️ 删除识别及成果</button>
          </div>
        </div>
      `;
      bindXlsxPreviewButtons(hdr);
      const exportPdfBtn = document.getElementById('dr-btn-export-pdf');
      if (exportPdfBtn) {
        exportPdfBtn.addEventListener('click', () => {
          triggerExportFramePdfs(run.run_id, exportPdfBtn);
        });
      }
      const delActiveBtn = document.getElementById('dr-btn-delete-active');
      if (delActiveBtn) {
        delActiveBtn.addEventListener('click', () => {
          deleteRun(run.run_id, run.project_name, run.review_status === 'locked_baseline');
        });
      }
    }

    STATE.manualVerify = det.manual_verifications || {};
    safeRenderPane('dr-pane-layer1', '第一层识图面板', () => renderLayer1(det.layer1, det.artifacts || {}));
    safeRenderPane('dr-pane-layer2', '第二层识图面板', () => renderLayer2(det.layer2, det.artifacts || {}));
    const revBadge = document.getElementById('dr-review-tab-badge');
    if (revBadge) revBadge.innerHTML = statusBadge(run.review_status || 'draft');
    const revTopBtn = document.getElementById('dr-btn-run-review');
    if (revTopBtn) {
      const ready = Boolean(run.has_layer1 && run.has_layer2 && !(run.status && String(run.status).startsWith('running')));
      revTopBtn.textContent = ready ? '③ 三级复核 ✓' : '③ 三级复核';
      revTopBtn.style.background = ready ? '#6d28d9' : '#f5f3ff';
      revTopBtn.style.color = ready ? '#fff' : '#6d28d9';
      revTopBtn.style.borderColor = '#7c3aed';
    }
    const revPane = document.getElementById('dr-pane-review');
    if (revPane && STATE.activeReview) {
      safeRenderPane('dr-pane-review', '三级复核面板', () => renderReview());
    }
    switchSubTab(STATE.activeSubTab);
  }

  function isReviewReady(runObj) {
    if (!runObj) return false;
    const st = String(runObj.status || '');
    if (st.startsWith('running')) return false;
    return Boolean(runObj.has_layer1 && runObj.has_layer2);
  }

  function renderReviewWaitingPlaceholder(runObj) {
    const root = document.getElementById('dr-pane-review');
    if (!root) return;
    const st = String((runObj && runObj.status) || '');
    if (st.startsWith('running')) {
      const stage = st === 'running_layer1'
        ? '第一层识图'
        : (st === 'running_layer2' ? '第二层识图' : (st === 'running_pdf_export' ? '按图框导出 PDF' : '后台识图任务'));
      const msg = (runObj && runObj.progress_msg) ? `（${escHtml(runObj.progress_msg)}）` : '';
      root.innerHTML = `
        <div class="cs-card" style="padding:26px;text-align:center;border-left:4px solid #0284c7;background:#f0f9ff;color:#0c4a6e;">
          <div style="font-size:14px;font-weight:800;margin-bottom:6px;">⏳ 流水线顺次执行中：正在运行【${escHtml(stage)}】${msg}</div>
          <div style="font-size:12px;color:#0369a1;">三级复核严格在第一层 + 第二层全部完成后自动触发，不会与识图并发冲突；请稍候，完成后将自动加载残差清单与原图盲抽切片。</div>
        </div>
      `;
    } else {
      root.innerHTML = `
        <div class="cs-card" style="padding:24px;text-align:center;color:#64748b;">
          当前任务尚未同时完成第一层与第二层识图，请先完成两层识图后再进入三级复核。
        </div>
      `;
    }
  }

  async function loadReview(resample) {
    if (!STATE.activeRunId) return;
    const activeRun = STATE.activeDetail && STATE.activeDetail.run;
    if (!isReviewReady(activeRun)) {
      renderReviewWaitingPlaceholder(activeRun);
      return;
    }
    const root = document.getElementById('dr-pane-review');
    STATE.loadingReview = true;
    if (root) {
      root.innerHTML = `<div class="cs-card" style="padding:28px;text-align:center;color:#0f766e;font-weight:700;">⏳ ${resample ? '正在从原 CAD 重新随机盲抽并裁切原图局部高清切片...' : '正在加载三级复核档案与原图局部切片（首次进入自动从原 DXF 裁图）...'}</div>`;
    }
    try {
      const url = resample
        ? `/api/drawing_reader/runs/${encodeURIComponent(STATE.activeRunId)}/review/resample`
        : `/api/drawing_reader/runs/${encodeURIComponent(STATE.activeRunId)}/review`;
      const data = await apiJson(url, resample ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' } : undefined);
      STATE.activeReview = data.review;
      STATE.loadingReview = false;
      renderReview();
      loadRuns(false);
    } catch (e) {
      STATE.loadingReview = false;
      if (root) {
        root.innerHTML = `<div class="cs-card" style="padding:20px;color:#b91c1c;">加载三级复核失败：${escHtml(e.message)}</div>`;
      }
    }
  }

  async function postReviewAction(endpoint, payload, okTip) {
    if (!STATE.activeRunId) return;
    try {
      const data = await apiJson(
        `/api/drawing_reader/runs/${encodeURIComponent(STATE.activeRunId)}/review/${endpoint}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload || {}),
        }
      );
      STATE.activeReview = data.review;
      renderReview();
      loadRuns(false);
      if (okTip) setStatusBanner('success', okTip);
    } catch (e) {
      setStatusBanner('error', `🛑 门禁拦截：${e.message}`);
    }
  }

  function renderReview() {
    const root = document.getElementById('dr-pane-review');
    if (!root) return;
    const rev = STATE.activeReview;
    if (!rev) {
      root.innerHTML = '<div class="cs-card" style="padding:24px;text-align:center;color:#64748b;">点击刷新加载三级复核工作台</div>';
      return;
    }

    const l1 = rev.level1 || {};
    const l2 = rev.level2 || {};
    const l3 = rev.level3 || {};
    const st1 = l1.stats || {};
    const st2 = l2.stats || {};
    const sm = l3.sanity_metrics || {};
    const chk = l3.checklist || {};
    const locked = !!l3.locked;
    const overall = rev.overall_status || 'draft';

    // 更新页签实时状态角标
    const badgeEl = document.getElementById('dr-review-tab-badge');
    if (badgeEl) badgeEl.innerHTML = statusBadge(overall);

    const bannerCfg = locked
      ? { bg: '#f0fdf4', bd: '#16a34a', fg: '#166534', title: `🔒 已三审锁定为法定识图基准（终审人：${l3.reviewer} · ${l3.locked_at} · SHA256: ${l3.locked_digest}）`, desc: '该版本两层识图成果已通过残差核销、原图切片盲抽与终审签字，可作为下游 GTJ2026 建模与独立复核基准。' }
      : (overall === 'fuse_tripped'
        ? { bg: '#fef2f2', bd: '#dc2626', fg: '#991b1b', title: '🛑 已触发二级熔断 / 一级打回 —— 禁止放行！', desc: '人工抽检发现系统性解析错误或残差打回。严禁手工涂改数字糊弄，请先修复解析规则后重跑两层识图再复核。' }
        : { bg: '#fffbeb', bd: '#d97706', fg: '#92400e', title: `📝 当前状态：${rev.overall_label || 'AI初识草稿'}（未锁版，严禁直接作为 GTJ 复核基准）`, desc: '反 AI 自嗨铁律：必须完成「一级残差核销 → 二级原图切片盲抽（零系统性错误）→ 三级人工签字锁版」后才放行。' });

    const l1Items = l1.items || [];
    const l2Items = l2.items || [];
    const l3CheckDefs = [
      ['boundary_and_missing_clear', '1. 缺图与跨专业边界已核实清楚，缺失专业/图纸已列入《甲方澄清与补图清单》'],
      ['sanity_metrics_reasonable', '2. 轴网包络面积、单层柱密度、剪力墙线密度及构件体量符合本业态常识区间（无比例错10倍或重图双算）'],
      ['l1_l2_issues_closed', '3. 一级残差红灯与二级原图盲抽偏差已全部闭环处理，无未解释异常'],
      ['ready_as_gtj_baseline', '4. 同意将本次两层识图成果正式锁定为下游 GTJ2026 建模与独立复核基准'],
    ];

    const l1StatusLabels = {
      pending: { bg: '#fef3c7', fg: '#92400e', text: '待核查' },
      confirmed_non_component: { bg: '#dcfce7', fg: '#166534', text: '已核销·非主体图元' },
      confirmed_missing_client: { bg: '#dbeafe', fg: '#1e40af', text: '已核销·甲方缺图' },
      rejected_parser_bug: { bg: '#fee2e2', fg: '#991b1b', text: '打回·解析漏认' },
    };

    const l2VerdictLabels = {
      pending: { bg: '#f1f5f9', fg: '#475569', text: '待对照原图核对' },
      pass: { bg: '#dcfce7', fg: '#166534', text: '✓ 对照原图准确' },
      fail_minor: { bg: '#fef9c3', fg: '#854d0e', text: '⚠️ 轻微偏差' },
      fail_systemic: { bg: '#fee2e2', fg: '#991b1b', text: '🛑 系统性错误（触发熔断）' },
    };

    root.innerHTML = `
      <!-- 顶层状态与 3 级进度条 -->
      <div class="cs-card" style="padding:12px 14px;margin-bottom:12px;background:${bannerCfg.bg};border-left:4px solid ${bannerCfg.bd};">
        <div style="font-size:13.5px;font-weight:800;color:${bannerCfg.fg};">${escHtml(bannerCfg.title)}</div>
        <div style="font-size:12px;color:${bannerCfg.fg};opacity:0.9;margin-top:3px;">${escHtml(bannerCfg.desc)}</div>
        <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:10px;">
          <div style="background:#fff;border:1px solid ${l1.decision === 'approved' ? '#16a34a' : '#cbd5e1'};border-radius:8px;padding:8px 10px;">
            <div style="font-size:11.5px;font-weight:800;color:#0f172a;">① 一级复核 · 残差核销 ${l1.decision === 'approved' ? '✅' : ''}</div>
            <div style="font-size:11px;color:#475569;margin-top:2px;">共 ${st1.total || 0} 项 · 已核销 ${st1.resolved || 0} · 待查 ${st1.pending || 0} · 打回 ${st1.rejected || 0}</div>
            ${l1.reviewer ? `<div style="font-size:10.5px;color:#166534;margin-top:2px;">签审：${escHtml(l1.reviewer)} (${escHtml(fmtTime(l1.signed_at, 'short'))})</div>` : ''}
          </div>
          <div style="background:#fff;border:1px solid ${st2.fuse_tripped ? '#dc2626' : (l2.decision === 'approved' ? '#16a34a' : '#cbd5e1')};border-radius:8px;padding:8px 10px;">
            <div style="font-size:11.5px;font-weight:800;color:#0f172a;">② 二级复核 · 原图切片盲抽 ${st2.fuse_tripped ? '🛑' : (l2.decision === 'approved' ? '✅' : '')}</div>
            <div style="font-size:11px;color:#475569;margin-top:2px;">已抽检 ${st2.checked || 0}/${st2.total || 0} · 准确 ${st2.pass || 0} · 实测准确率 <b>${st2.accuracy_pct != null ? st2.accuracy_pct + '%' : '未开始'}</b></div>
            ${l2.reviewer ? `<div style="font-size:10.5px;color:#166534;margin-top:2px;">签审：${escHtml(l2.reviewer)} (${escHtml(fmtTime(l2.signed_at, 'short'))})</div>` : ''}
          </div>
          <div style="background:#fff;border:1px solid ${locked ? '#16a34a' : '#cbd5e1'};border-radius:8px;padding:8px 10px;">
            <div style="font-size:11.5px;font-weight:800;color:#0f172a;">③ 三级终审 · 人工签字锁版 ${locked ? '🔒' : ''}</div>
            <div style="font-size:11px;color:#475569;margin-top:2px;">${locked ? `已锁定基准 (${escHtml(l3.reviewer)})` : (l3.can_lock ? '已满足锁版条件，待总工签字' : `尚缺 ${(l3.blockers || []).length} 项门禁条件`)}</div>
          </div>
        </div>
      </div>

      <!-- ==================== SECTION ① 一级复核 ==================== -->
      <div class="cs-card" style="padding:14px;margin-bottom:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
          <div>
            <div style="font-size:14px;font-weight:800;color:#0f172a;">① 一级复核 · 机器硬守恒与残差待办核销（防漏拆 / 乱码 / 漏认）</div>
            <div style="font-size:11.5px;color:#64748b;">不看 AI 认出了多少，只审 AI 没认出来的每一条残差红灯；未全部核销前，系统硬锁禁止一级通过。</div>
          </div>
          <span style="font-size:12px;font-weight:700;color:${st1.can_approve ? '#166534' : '#b45309'};">${st1.total === 0 ? '✅ 零残差，可直接签字通过' : `待核查 ${st1.pending} / 共 ${st1.total} 项`}</span>
        </div>

        ${l1Items.length ? `
          <div style="display:flex;flex-direction:column;gap:8px;margin-bottom:10px;">
            ${l1Items.map((it) => {
              const sc = l1StatusLabels[it.status] || l1StatusLabels.pending;
              const sevColor = it.severity === 'FAIL' ? '#dc2626' : '#d97706';
              return `
                <div style="border:1px solid #e2e8f0;border-left:4px solid ${sevColor};border-radius:8px;padding:10px 12px;background:#fff;">
                  <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap;">
                    <div style="min-width:0;flex:1;">
                      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                        <span style="font-family:monospace;font-size:11px;font-weight:800;color:#475569;">${escHtml(it.item_id)}</span>
                        <span style="font-size:13px;font-weight:800;color:#0f172a;">${escHtml(it.title)}</span>
                        <span style="padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:700;background:${sc.bg};color:${sc.fg};">${escHtml(sc.text)}</span>
                      </div>
                      <div style="font-size:12px;color:#475569;margin-top:4px;line-height:1.5;">${escHtml(it.detail)}</div>
                    </div>
                    ${it.linked_overlay_url ? `<button type="button" class="cs-quick-btn dr-rev-open-ov" data-ov-url="${escHtml(it.linked_overlay_url)}" data-ov-title="${escHtml(it.title)}" style="background:#0f766e;color:#fff;border-color:#0f766e;">🔎 查看照妖镜</button>` : ''}
                  </div>
                  <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:8px;">
                    <button type="button" class="cs-quick-btn dr-l1-act" data-id="${escHtml(it.item_id)}" data-st="confirmed_non_component" ${locked ? 'disabled' : ''} style="${it.status === 'confirmed_non_component' ? 'background:#166534;color:#fff;border-color:#166534;' : ''}">✓ 核销:非主体图元</button>
                    <button type="button" class="cs-quick-btn dr-l1-act" data-id="${escHtml(it.item_id)}" data-st="confirmed_missing_client" ${locked ? 'disabled' : ''} style="${it.status === 'confirmed_missing_client' ? 'background:#1d4ed8;color:#fff;border-color:#1d4ed8;' : ''}">📋 核销:甲方缺图</button>
                    <button type="button" class="cs-quick-btn dr-l1-act" data-id="${escHtml(it.item_id)}" data-st="rejected_parser_bug" ${locked ? 'disabled' : ''} style="${it.status === 'rejected_parser_bug' ? 'background:#dc2626;color:#fff;border-color:#dc2626;' : ''}">🛑 打回:解析漏认</button>
                    <input type="text" class="dr-l1-note" data-id="${escHtml(it.item_id)}" value="${escHtml(it.note || '')}" placeholder="核销/打回说明（选填）" ${locked ? 'disabled' : ''} style="flex:1;min-width:160px;padding:4px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:11.5px;" />
                  </div>
                </div>
              `;
            }).join('')}
          </div>
        ` : '<div style="padding:12px;background:#f0fdf4;border:1px solid #bbf7d0;border-radius:8px;color:#166534;font-size:12.5px;margin-bottom:10px;">🎉 本次两层识图所有目录、字库及几何守恒均无待办残差，可直接执行一级签字通过。</div>'}

        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding-top:10px;border-top:1px dashed #cbd5e1;">
          <input type="text" id="dr-l1-reviewer" value="${escHtml(l1.reviewer || '')}" placeholder="一级复核人姓名（如：编制人/造价员）" ${locked ? 'disabled' : ''} style="padding:6px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;width:250px;" />
          <input type="text" id="dr-l1-sign-note" value="${escHtml(l1.note || '')}" placeholder="一级复核意见（选填）" ${locked ? 'disabled' : ''} style="flex:1;min-width:180px;padding:6px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;" />
          <button type="button" id="dr-l1-approve-btn" class="cs-btn-primary" ${(locked || !st1.can_approve) ? 'disabled' : ''} title="${st1.can_approve ? '点击提交一级复核签字通过' : '尚有未核销残差，核销全部一级待办后方可签字通过'}" style="padding:7px 14px;border-radius:6px;border:none;cursor:${(locked || !st1.can_approve) ? 'not-allowed' : 'pointer'};opacity:${(locked || !st1.can_approve) ? '0.65' : '1'};font-weight:700;background:${st1.can_approve ? '#0f766e' : '#94a3b8'};">① 一级签字通过</button>
          <button type="button" id="dr-l1-reject-btn" class="cs-quick-btn" ${locked ? 'disabled' : ''} style="color:#dc2626;border-color:#fca5a5;">打回重跑</button>
        </div>
      </div>

      <!-- ==================== SECTION ② 二级复核 ==================== -->
      <div class="cs-card" style="padding:14px;margin-bottom:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
          <div>
            <div style="font-size:14px;font-weight:800;color:#0f172a;">② 二级复核 · 80/20 造价大头原图局部高清切片盲抽（防认错 / 熔断红线）</div>
            <div style="font-size:11.5px;color:#64748b;">左侧直接从原始 DXF 真实坐标裁切原图矢量与原始文字（不经过 AI 加工），右侧为 AI 提取结论；只要出现 ≥1 处系统性错误立即熔断！</div>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <span style="font-size:12px;font-weight:700;color:#0f172a;">随机种子 <code>${escHtml(l2.seed || '-')}</code> · 实测准确率 <b style="color:${st2.fuse_tripped ? '#dc2626' : '#0f766e'};">${st2.accuracy_pct != null ? st2.accuracy_pct + '%' : '待抽检'}</b> (${st2.pass || 0}/${st2.checked || 0})</span>
            <button type="button" id="dr-l2-resample-btn" class="cs-quick-btn" ${locked ? 'disabled' : ''}>🎲 重新随机盲抽</button>
          </div>
        </div>

        ${st2.fuse_tripped ? `
          <div style="padding:10px 12px;background:#fef2f2;border:1px solid #f87171;border-radius:8px;color:#991b1b;font-size:12.5px;font-weight:700;margin-bottom:10px;">
            🛑 熔断红线已触发：检测到 ${st2.fail_systemic} 处「系统性解析错误」，系统已禁止二级通过与三级锁版！请据此缺陷修复解析器后重新运行两层识图。
          </div>
        ` : ''}

        <div style="display:flex;flex-direction:column;gap:12px;margin-bottom:12px;">
          ${l2Items.map((it, idx) => {
            const vc = l2VerdictLabels[it.verdict] || l2VerdictLabels.pending;
            const bdCol = it.verdict === 'pass' ? '#86efac' : (it.verdict === 'fail_systemic' ? '#f87171' : (it.verdict === 'fail_minor' ? '#fcd34d' : '#cbd5e1'));
            return `
              <div style="border:1.5px solid ${bdCol};border-radius:10px;overflow:hidden;background:#fff;">
                <div style="padding:8px 12px;background:#f8fafc;border-bottom:1px solid #e2e8f0;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">
                  <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                    <span style="padding:2px 7px;border-radius:4px;background:#0f766e;color:#fff;font-size:11px;font-weight:700;">${escHtml(it.item_id)} · ${escHtml(it.category)}</span>
                    <b style="font-size:13px;color:#0f172a;">${escHtml(it.title)}</b>
                    <span style="font-size:11px;color:#64748b;font-family:monospace;">${escHtml(it.sheet_id || it.parent_file || '')}</span>
                  </div>
                  <span style="padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:${vc.bg};color:${vc.fg};">${escHtml(vc.text)}</span>
                </div>
                <div style="display:grid;grid-template-columns:minmax(300px,1.25fr) minmax(260px,1fr);gap:12px;padding:12px;align-items:start;">
                  <div>
                    ${it.crop_png_url ? `
                      <div class="dr-l2-crop-box" data-crop-idx="${idx}" style="cursor:pointer;border:1px solid #334155;border-radius:8px;overflow:hidden;background:#0e141e;" title="点击全屏放大原图切片">
                        <img src="${escHtml(withToken(it.crop_png_url))}" alt="${escHtml(it.title)}" style="width:100%;height:240px;object-fit:contain;display:block;background:#0e141e;" loading="lazy" />
                        <div style="padding:4px 8px;background:#162131;color:#cbd5e1;font-size:10.5px;display:flex;justify-content:space-between;">
                          <span>🎯 原图坐标直读切片（点击高清放大）</span>
                          <span>${it.center_xy ? `(${it.center_xy[0]}, ${it.center_xy[1]}) mm` : ''}</span>
                        </div>
                      </div>
                    ` : `<div style="padding:24px;background:#f8fafc;border:1px dashed #cbd5e1;border-radius:8px;text-align:center;color:#64748b;font-size:12px;">该题源图无 DXF 矢量坐标（如 PDF 扫描件），请对照原 PDF 核对。</div>`}
                  </div>
                  <div style="display:flex;flex-direction:column;gap:8px;">
                    <div style="padding:9px 10px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;">
                      <div style="font-size:11px;font-weight:800;color:#0f766e;margin-bottom:4px;">🤖 AI 提取的参数结论（请与左侧原图逐字对质）</div>
                      <pre style="margin:0;font-family:inherit;font-size:12px;color:#0f172a;white-space:pre-wrap;word-break:break-word;line-height:1.55;">${escHtml(it.ai_extracted || '-')}</pre>
                    </div>
                    <div style="padding:7px 10px;background:#fffbeb;border:1px solid #fde68a;border-radius:8px;font-size:11.5px;color:#92400e;line-height:1.5;">
                      <b>🔍 核对要点：</b>${escHtml(it.check_hint || '')}
                    </div>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;">
                      <button type="button" class="cs-quick-btn dr-l2-act" data-id="${escHtml(it.item_id)}" data-v="pass" ${locked ? 'disabled' : ''} style="${it.verdict === 'pass' ? 'background:#166534;color:#fff;border-color:#166534;' : ''}">✓ 对照原图准确</button>
                      <button type="button" class="cs-quick-btn dr-l2-act" data-id="${escHtml(it.item_id)}" data-v="fail_minor" ${locked ? 'disabled' : ''} style="${it.verdict === 'fail_minor' ? 'background:#b45309;color:#fff;border-color:#b45309;' : ''}">⚠️ 轻微偏差</button>
                      <button type="button" class="cs-quick-btn dr-l2-act" data-id="${escHtml(it.item_id)}" data-v="fail_systemic" ${locked ? 'disabled' : ''} style="${it.verdict === 'fail_systemic' ? 'background:#dc2626;color:#fff;border-color:#dc2626;' : ''}">🛑 系统性错误/熔断</button>
                    </div>
                    <input type="text" class="dr-l2-note" data-id="${escHtml(it.item_id)}" value="${escHtml(it.note || '')}" placeholder="人工核对备注（发现偏差请写明原图真实值）" ${locked ? 'disabled' : ''} style="padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:11.5px;width:100%;" />
                  </div>
                </div>
              </div>
            `;
          }).join('') || '<div style="padding:16px;color:#64748b;text-align:center;">暂无可盲抽题目</div>'}
        </div>

        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding-top:10px;border-top:1px dashed #cbd5e1;">
          <input type="text" id="dr-l2-reviewer" value="${escHtml(l2.reviewer || '')}" placeholder="二级复核人姓名（专业复核人）" ${locked ? 'disabled' : ''} style="padding:6px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;width:230px;" />
          <input type="text" id="dr-l2-sign-note" value="${escHtml(l2.note || '')}" placeholder="二级复核意见（选填）" ${locked ? 'disabled' : ''} style="flex:1;min-width:180px;padding:6px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;" />
          <button type="button" id="dr-l2-approve-btn" class="cs-btn-primary" ${(locked || !st2.can_approve) ? 'disabled' : ''} title="${st2.can_approve ? '点击提交二级抽检签字通过' : '完成全部盲抽题核对且无系统性熔断后方可签字通过'}" style="padding:7px 14px;border-radius:6px;border:none;cursor:${(locked || !st2.can_approve) ? 'not-allowed' : 'pointer'};opacity:${(locked || !st2.can_approve) ? '0.65' : '1'};font-weight:700;background:${st2.can_approve ? '#1d4ed8' : '#94a3b8'};">② 二级签字通过</button>
          <button type="button" id="dr-l2-reject-btn" class="cs-quick-btn" ${locked ? 'disabled' : ''} style="color:#dc2626;border-color:#fca5a5;">打回修解析器</button>
        </div>
      </div>

      <!-- ==================== SECTION ③ 三级终审锁版 ==================== -->
      <div class="cs-card" style="padding:14px;margin-bottom:12px;">
        <div style="font-size:14px;font-weight:800;color:#0f172a;margin-bottom:4px;">③ 三级复核 · 项目负责人 / 总工终审（行业指标体检 + 人工签字锁版）</div>
        <div style="font-size:11.5px;color:#64748b;margin-bottom:10px;">系统绝不自动勾选确认项；仅在一审通过 + 二审通过(零熔断) + 4项全勾 + 终审签字后，才正式锁定为 GTJ 复核法定基准。</div>

        <!-- 行业常识指标卡 -->
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:8px;margin-bottom:12px;">
          <div style="padding:10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
            <div style="font-size:11px;color:#64748b;">主平面轴网包络面积</div>
            <div style="font-size:18px;font-weight:800;color:#0f172a;margin-top:2px;">${sm.envelope_area_m2 ? sm.envelope_area_m2.toLocaleString() + ' m²' : '-'}</div>
            <div style="font-size:10.5px;color:#64748b;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escHtml(sm.envelope_grid_source || '')}">${escHtml(sm.envelope_grid_source || '-')}</div>
          </div>
          <div style="padding:10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
            <div style="font-size:11px;color:#64748b;">单层柱密度（防比例错10倍）</div>
            <div style="font-size:18px;font-weight:800;color:#0f766e;margin-top:2px;">${sm.column_density_per_100m2 != null ? sm.column_density_per_100m2 + ' 根/100m²' : '-'}</div>
            <div style="font-size:10.5px;color:#64748b;">单层最大柱数 ${sm.columns_max_count || 0} 根</div>
          </div>
          <div style="padding:10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
            <div style="font-size:11px;color:#64748b;">剪力墙线密度</div>
            <div style="font-size:18px;font-weight:800;color:#1d4ed8;margin-top:2px;">${sm.wall_density_m_per_100m2 != null ? sm.wall_density_m_per_100m2 + ' m/100m²' : '-'}</div>
            <div style="font-size:10.5px;color:#64748b;">墙总长 ${sm.walls_centerline_m || 0} m</div>
          </div>
          <div style="padding:10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
            <div style="font-size:11px;color:#64748b;">专业边界与目录缺失</div>
            <div style="font-size:15px;font-weight:800;color:${(sm.catalog_missing_count || 0) > 0 ? '#b45309' : '#166534'};margin-top:4px;">${escHtml((sm.disciplines || []).join('/') || '-')} · 缺 ${sm.catalog_missing_count || 0} 图</div>
            <div style="font-size:10.5px;color:#64748b;">风险提醒 ${(sm.risk_alerts || []).length} 条</div>
          </div>
        </div>

        <!-- 4 项人工必勾确认 -->
        <div style="display:flex;flex-direction:column;gap:6px;padding:10px 12px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;margin-bottom:10px;">
          ${l3CheckDefs.map(([k, lbl]) => `
            <label style="display:flex;align-items:flex-start;gap:8px;font-size:12.5px;color:#0f172a;cursor:${locked ? 'default' : 'pointer'};">
              <input type="checkbox" class="dr-l3-chk" data-key="${k}" ${chk[k] ? 'checked' : ''} ${locked ? 'disabled' : ''} style="margin-top:3px;" />
              <span>${escHtml(lbl)}</span>
            </label>
          `).join('')}
        </div>

        ${!locked && (l3.blockers || []).length ? `
          <div style="padding:8px 12px;background:#fff7ed;border:1px solid #fdba74;border-radius:8px;font-size:12px;color:#9a3412;margin-bottom:10px;">
            <b>🔒 尚未满足锁版条件：</b>${escHtml((l3.blockers || []).join('；'))}
          </div>
        ` : ''}

        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
          <input type="text" id="dr-l3-reviewer" value="${escHtml(l3.reviewer || '')}" placeholder="三级终审人/项目负责人（如：辉哥）" style="padding:7px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:12.5px;width:220px;" />
          <input type="text" id="dr-l3-note" value="${escHtml(l3.note || '')}" placeholder="${locked ? '如需解锁，请在此填写必须留痕的解锁原因...' : '终审签发意见（选填）'}" style="flex:1;min-width:200px;padding:7px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:12.5px;" />
          ${!locked
            ? `<button type="button" id="dr-l3-lock-btn" class="cs-btn-primary" ${!l3.can_lock ? 'disabled' : ''} title="${l3.can_lock ? '点击锁定识图法定基准' : '需先完成一审+二审通过且勾选全部4项终审确认项'}" style="padding:8px 16px;border-radius:6px;border:none;cursor:${!l3.can_lock ? 'not-allowed' : 'pointer'};opacity:${!l3.can_lock ? '0.65' : '1'};font-weight:800;background:${l3.can_lock ? '#15803d' : '#94a3b8'};">🔒 三审通过 · 锁定识图基准</button>`
            : `<button type="button" id="dr-l3-unlock-btn" class="cs-quick-btn" style="padding:8px 14px;color:#b45309;border-color:#f59e0b;font-weight:700;">🔓 解除锁定（留痕）</button>`}
        </div>
      </div>

      <!-- 留痕审计日志 -->
      <details class="cs-card" style="padding:10px 14px;">
        <summary style="cursor:pointer;font-size:12.5px;font-weight:700;color:#475569;">📜 三级复核全流程操作留痕（共 ${(rev.history || []).length} 条不可篡改记录）</summary>
        <div style="margin-top:8px;max-height:220px;overflow:auto;font-size:11.5px;color:#475569;line-height:1.6;">
          ${(rev.history || []).slice().reverse().map((h) => `<div><code>${escHtml(fmtTime(h.at))}</code> · <b>[${escHtml(h.action)}]</b> ${escHtml(h.detail)}</div>`).join('')}
        </div>
      </details>
    `;

    // 绑定所有事件
    root.querySelectorAll('.dr-rev-open-ov').forEach((btn) => {
      btn.addEventListener('click', () => {
        openLightbox(btn.dataset.ovUrl, btn.dataset.ovTitle, '灰=原始CAD底图 | 绿=已识别构件 | 红=未识别残差');
      });
    });

    root.querySelectorAll('.dr-l1-act').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.dataset.id;
        const noteEl = root.querySelector(`.dr-l1-note[data-id="${id}"]`);
        postReviewAction('l1_item', { item_id: id, status: btn.dataset.st, note: noteEl ? noteEl.value : '' });
      });
    });

    const l1OkBtn = document.getElementById('dr-l1-approve-btn');
    const l1NoBtn = document.getElementById('dr-l1-reject-btn');
    if (l1OkBtn) l1OkBtn.addEventListener('click', () => {
      postReviewAction('l1_sign', {
        reviewer: (document.getElementById('dr-l1-reviewer') || {}).value || '',
        decision: 'approved',
        note: (document.getElementById('dr-l1-sign-note') || {}).value || '',
      }, '✅ 一级复核已签字通过');
    });
    if (l1NoBtn) l1NoBtn.addEventListener('click', () => {
      postReviewAction('l1_sign', {
        reviewer: (document.getElementById('dr-l1-reviewer') || {}).value || '',
        decision: 'rejected',
        note: (document.getElementById('dr-l1-sign-note') || {}).value || '',
      }, '🛑 一级复核已打回重跑');
    });

    const resampleBtn = document.getElementById('dr-l2-resample-btn');
    if (resampleBtn) resampleBtn.addEventListener('click', () => loadReview(true));

    root.querySelectorAll('.dr-l2-crop-box').forEach((box) => {
      box.addEventListener('click', () => {
        const it = l2Items[Number(box.dataset.cropIdx)];
        if (it && it.crop_png_url) {
          openLightbox(it.crop_png_url, `${it.item_id} ${it.title}`, `原图坐标直读切片（${it.parent_file || ''} · ${it.sheet_id || ''}）`);
        }
      });
    });

    root.querySelectorAll('.dr-l2-act').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.dataset.id;
        const noteEl = root.querySelector(`.dr-l2-note[data-id="${id}"]`);
        postReviewAction('l2_item', { item_id: id, verdict: btn.dataset.v, note: noteEl ? noteEl.value : '' });
      });
    });

    const l2OkBtn = document.getElementById('dr-l2-approve-btn');
    const l2NoBtn = document.getElementById('dr-l2-reject-btn');
    if (l2OkBtn) l2OkBtn.addEventListener('click', () => {
      postReviewAction('l2_sign', {
        reviewer: (document.getElementById('dr-l2-reviewer') || {}).value || '',
        decision: 'approved',
        note: (document.getElementById('dr-l2-sign-note') || {}).value || '',
      }, '✅ 二级原图盲抽复核已签字通过');
    });
    if (l2NoBtn) l2NoBtn.addEventListener('click', () => {
      postReviewAction('l2_sign', {
        reviewer: (document.getElementById('dr-l2-reviewer') || {}).value || '',
        decision: 'rejected',
        note: (document.getElementById('dr-l2-sign-note') || {}).value || '',
      }, '🛑 二级复核已打回修解析器');
    });

    root.querySelectorAll('.dr-l3-chk').forEach((cb) => {
      cb.addEventListener('change', () => {
        const payload = {};
        root.querySelectorAll('.dr-l3-chk').forEach((el) => { payload[el.dataset.key] = !!el.checked; });
        postReviewAction('l3_lock', { action: 'checklist', checklist: payload });
      });
    });

    const l3LockBtn = document.getElementById('dr-l3-lock-btn');
    if (l3LockBtn) l3LockBtn.addEventListener('click', () => {
      const payload = {};
      root.querySelectorAll('.dr-l3-chk').forEach((el) => { payload[el.dataset.key] = !!el.checked; });
      postReviewAction('l3_lock', {
        action: 'lock',
        reviewer: (document.getElementById('dr-l3-reviewer') || {}).value || '',
        checklist: payload,
        note: (document.getElementById('dr-l3-note') || {}).value || '',
      }, '🔒 三级终审已签字锁定识图基准！');
    });

    const l3UnlockBtn = document.getElementById('dr-l3-unlock-btn');
    if (l3UnlockBtn) l3UnlockBtn.addEventListener('click', () => {
      postReviewAction('l3_lock', {
        action: 'unlock',
        reviewer: (document.getElementById('dr-l3-reviewer') || {}).value || '',
        note: (document.getElementById('dr-l3-note') || {}).value || '',
      }, '🔓 已留痕解除基准锁定');
    });
  }

  function renderLayer1(l1, artifacts) {
    const root = document.getElementById('dr-pane-layer1');
    if (!root) return;
    if (!l1) {
      root.innerHTML = `<div class="cs-card" style="text-align:center;padding:28px;color:#64748b;">当前任务尚未生成第一层识图结果，可点击上方【仅跑第一层】或【一键全跑】。</div>`;
      return;
    }

    const s = l1.summary || {};
    const acc = l1.catalog_acceptance || {};
    const qa = l1.qa_defenses || {};
    const fa = qa.unknown_font_audit || { passed: true, unknown_code_types: 0 };
    const t3 = qa.tarch_t3_audit || null;
    const fcList = qa.frame_text_conservation || [];
    const sea = qa.sheet_extraction_audit || { passed: true, anomaly_count: 0, anomalies: [] };
    const cba = qa.clause_blank_audit || { passed: true, anomaly_count: 0, anomalies: [] };
    const cbaAnomalies = cba.anomalies || [];
    const mvVerified = cbaAnomalies.filter((a) => STATE.manualVerify[manualVerifyKey(a)] || a.manual_review).length;
    const mvTotal = Number(cba.anomaly_count || cbaAnomalies.length);
    const mvPending = Math.max(0, mvTotal - mvVerified);
    const tra = qa.table_ref_audit || { passed: true, total_table_refs: 0, matched_table_refs: 0, closure_rate_pct: 100, unresolved_count: 0, unresolved_refs: [] };
    const dea = qa.datum_elevation_audit || null;
    const deaWarn = Boolean(dea && dea.passed === false);
    const l1Ovs = artifacts.layer1_overlays || [];
    const l1Art = artifacts.layer1 || {};
    const t3ConvArtifacts = artifacts.t3_converted || [];
    const alerts = l1.risk_alerts || [];
    const discs = l1.disciplines || [];
    const sheets = l1.sheets || [];

    // 汇总全部条款与说明内结构化表格以便过滤
    const allClauses = [];
    const allTables = [];
    sheets.forEach((sh) => {
      (sh.clauses || []).forEach((cl) => {
        allClauses.push(Object.assign({
          sheet_id: sh.sheet_id,
          discipline: sh.discipline,
          sheet_no: sh.sheet_no,
          sheet_title: sh.sheet_title,
        }, cl));
      });
      (sh.tables || []).forEach((tb) => {
        allTables.push(Object.assign({
          sheet_id: sh.sheet_id,
          discipline: sh.discipline,
          sheet_no: sh.sheet_no || tb.sheet_no,
          sheet_title: sh.sheet_title || tb.sheet_title,
        }, tb));
      });
    });
    const ccTableCount = allTables.filter((t) => (t.relevance || t.cost_relevance) === 'COST_CRITICAL').length;
    const mcTableCount = allTables.filter((t) => (t.relevance || t.cost_relevance) === 'MEASURE_COORD').length;
    const refTableCount = allTables.length - ccTableCount - mcTableCount;
    const needsConfirmCount = allClauses.filter((c) => c.needs_manual_confirm).length;

    const catStatus = acc.status || s.catalog_acceptance_status || 'PASS';
    const catHasMismatch = catStatus === 'WARN_MISMATCH' || (acc.double_key_mismatch_count || 0) > 0 || (acc.frame_no_duplicate_count || 0) > 0 || (acc.catalog_self_duplicate_count || 0) > 0;
    const catColor = catStatus === 'MISSING_SHEETS'
      ? '#991b1b'
      : (catHasMismatch ? '#b45309' : ((s.catalog_acceptance_rate_pct || 0) >= 95 ? '#166534' : '#92400e'));
    const fontBadge = fa.passed ? statusBadge('PASS') : statusBadge('FAIL');
    const t3AutoFiles = (t3 && Array.isArray(t3.auto_converted_files)) ? t3.auto_converted_files : [];
    const t3AutoCnt = Number((t3 && t3.auto_converted_count) || t3AutoFiles.length || 0);
    const t3ElimTotal = Number((t3 && t3.eliminated_entities_total) || 0);
    const t3UnhandledTotal = Number((t3 && t3.total_unhandled_tarch_entities) || 0);
    const t3Badge = !t3
      ? '<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:#e2e8f0;color:#475569;">旧版未检</span>'
      : (t3.passed ? statusBadge('PASS') : statusBadge('FAIL'));
    const t3Headline = !t3
      ? '请点上方【仅跑第一层】补检'
      : (t3.passed
        ? (t3AutoCnt > 0
          ? `⚡ 已自动转 T3 ${t3AutoCnt} 份（0 残余）`
          : `0 个代理对象（已检 ${t3.checked_file_count || 0} 文件）`)
        : `${t3.flagged_file_count || 0} 个文件未转 T3 / 含残余代理`);
    const t3Sub = !t3
      ? '该历史记录生成于防线1（T3检测）上线前'
      : (t3.passed
        ? (t3AutoCnt > 0
          ? `Windows CAD2022+T30 自动消除 ${t3ElimTotal} 个天正实体 · 复验归零`
          : '无未转 T3 实体或代理对象（标准图元）')
        : (t3AutoCnt > 0
          ? `已调用 T30 消除 ${t3ElimTotal} 个 · 仍残余 ${t3UnhandledTotal + (t3.total_proxy_entities || 0)} 个`
          : `未转T3天正实体 ${t3UnhandledTotal} 个 · 代理对象 ${t3.total_proxy_entities || 0} 个`));

    // 异常自动展开判定：无问题默认收起，有问题自动展开并高亮提示
    const fcFailCount = fcList.filter((f) => f.status === 'FAIL').length + (sea.passed ? 0 : (sea.anomaly_count || 1));
    const fcIssueCount = fcList.filter((f) => f.status !== 'PASS').length + (sea.passed ? 0 : (sea.anomaly_count || 1));
    const fcHasIssue = fcIssueCount > 0;
    const l1OvHasIssue = fcList.some((f) => f.status !== 'PASS');

    const ledgerIssueCount = sheets.filter((sh) => {
      const st = String(sh.catalog_match_status || '');
      const vl = String(sh.frame_validity_label || (sh.title_block && sh.title_block.validity_label) || '');
      return st.indexOf('未列') >= 0 || st.indexOf('缺') >= 0 || st.indexOf('重复') >= 0 || st.indexOf('不符') >= 0 || vl.indexOf('缺') >= 0;
    }).length;
    const ledgerHasIssue = Boolean(
      (s.incomplete_title_block_frames || 0) > 0
      || (s.catalog_missing_count || 0) > 0
      || (s.catalog_extra_frames_count || 0) > 0
      || (s.catalog_duplicate_frames_count || 0) > 0
      || catHasMismatch
      || ledgerIssueCount > 0
    );

    const clauseHasIssue = Boolean(!fa.passed || (fa.unknown_code_types || 0) > 0 || allClauses.length === 0);
    const fontCodes = fa.unknown_codes || [];
    const fontHasIssue = Boolean(!fa.passed || fontCodes.length > 0);
    const issuePill = (color, text) => {
      const theme = color === 'red' ? ['#fee2e2', '#991b1b'] : (color === 'green' ? ['#dcfce7', '#166534'] : ['#fef3c7', '#92400e']);
      return `<span style="display:inline-block;margin-left:6px;padding:1px 7px;border-radius:999px;font-size:11px;font-weight:700;background:${theme[0]};color:${theme[1]};">${escHtml(text)}</span>`;
    };
    const highlightUnknownHtml = (txt) => {
      // 先把尚未标记的原始不可见 C1/PUA 字符转为【U+XXXX】
      const pre = String(txt || '').replace(/[\u0080-\u009f\ue000-\uf8ff]/g, (ch) => {
        const hex = ch.charCodeAt(0).toString(16).toUpperCase().padStart(4, '0');
        return `【U+${hex}】`;
      });
      return escHtml(pre).replace(
        /【(U\+[0-9A-F]{4}|%%\d{3})】/g,
        '<span style="display:inline-block;padding:0 4px;margin:0 1px;border-radius:4px;background:#fee2e2;color:#991b1b;font-family:monospace;font-size:11px;font-weight:800;border:1px solid #fca5a5;">$1</span>'
      );
    };
    const renderFontAuditRows = () => {
      if (!fontCodes.length) {
        return '<tr><td colspan="4" style="text-align:center;color:#166534;padding:12px;">✅ 全图零未知字库码，钢筋牌号与特殊符号均已标准映射</td></tr>';
      }
      const rowsHtml = [];
      fontCodes.forEach((uc) => {
        const code = uc.code || '';
        const cnt = uc.count || 0;
        const locs = uc.locations || [];
        if (locs.length) {
          locs.forEach((lc, li) => {
            const sno = lc.sheet_no || lc.sheet_id || '框外';
            const stitle = lc.sheet_title || '';
            const fname = lc.file || '';
            const hasXY = lc.x != null && lc.y != null;
            const xyStr = hasXY ? `X=${lc.x}, Y=${lc.y}` : '无坐标';
            const zoomCmd = lc.cad_zoom_cmd || (hasXY ? `ZOOM C ${lc.x},${lc.y} 3000` : '');
            const findKw = lc.find_keyword || '';
            const extraMeta = [lc.layer ? `图层: ${lc.layer}` : '', lc.block_name ? `块: ${lc.block_name}` : ''].filter(Boolean).join(' · ');
            rowsHtml.push(`
              <tr>
                ${li === 0 ? `<td rowspan="${locs.length}" style="vertical-align:top;white-space:nowrap;background:#fff5f5;border-right:1px solid #fecaca;">
                  <div><code style="display:inline-block;padding:2px 6px;border-radius:4px;background:#fee2e2;color:#991b1b;font-weight:800;border:1px solid #fca5a5;">${escHtml(code)}</code></div>
                  <div style="font-size:11px;color:#991b1b;font-weight:700;margin-top:4px;">共 ${cnt} 处</div>
                  <div style="font-size:10.5px;color:#64748b;margin-top:2px;">展示 ${locs.length} 处典型落点</div>
                </td>` : ''}
                <td style="min-width:170px;vertical-align:top;">
                  <div style="font-weight:700;color:#0f172a;">${escHtml(sno)}${stitle ? ` · <span style="font-weight:500;color:#475569;">${escHtml(stitle)}</span>` : ''}</div>
                  ${fname ? `<div style="font-size:11px;color:#64748b;margin-top:2px;" title="${escHtml(fname)}">📄 ${escHtml(fname)}</div>` : ''}
                </td>
                <td style="min-width:260px;line-height:1.6;vertical-align:top;color:#1e293b;">
                  <div>${highlightUnknownHtml(lc.marked_text || lc.raw_text || '')}</div>
                  ${extraMeta ? `<div style="font-size:10.5px;color:#64748b;margin-top:3px;">${escHtml(extraMeta)}</div>` : ''}
                </td>
                <td style="min-width:195px;vertical-align:top;white-space:nowrap;">
                  <div style="font-family:monospace;font-size:11.5px;font-weight:700;color:#0f172a;">${escHtml(xyStr)}</div>
                  <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:5px;">
                    ${zoomCmd ? `<button type="button" class="cs-quick-btn" data-dr-copy="${escHtml(zoomCmd)}" style="font-size:10.5px;padding:2px 7px;background:#eff6ff;color:#1d4ed8;border-color:#93c5fd;" title="${escHtml(zoomCmd)}">📋 复制 ZOOM</button>` : ''}
                    ${findKw ? `<button type="button" class="cs-quick-btn" data-dr-copy="${escHtml(findKw)}" style="font-size:10.5px;padding:2px 7px;background:#f8fafc;color:#334155;" title="CAD 中按 Ctrl+F 粘贴查找：${escHtml(findKw)}">🔍 复制查找词</button>` : ''}
                  </div>
                </td>
              </tr>
            `);
          });
        } else {
          const sampList = uc.samples_marked || uc.samples || [];
          rowsHtml.push(`
            <tr>
              <td style="vertical-align:top;white-space:nowrap;background:#fff5f5;">
                <code style="display:inline-block;padding:2px 6px;border-radius:4px;background:#fee2e2;color:#991b1b;font-weight:800;border:1px solid #fca5a5;">${escHtml(code)}</code>
                <div style="font-size:11px;color:#991b1b;font-weight:700;margin-top:4px;">共 ${cnt} 处</div>
              </td>
              <td style="color:#64748b;font-size:11.5px;">旧版结果未带图号坐标<br>点【仅跑第一层】可补全</td>
              <td colspan="2" style="line-height:1.6;">${sampList.map((sm) => `<div>• ${highlightUnknownHtml(sm)}</div>`).join('') || '-'}</td>
            </tr>
          `);
        }
      });
      return rowsHtml.join('');
    };

    // 构建首屏置顶「问题出在哪里 & 下一步如何解决」行动指引（让用户不用翻日志/JSON 一眼知道怎么处理）
    const actionGuides = [];
    if (t3 && !t3.passed) {
      const flaggedNames = (t3.flagged_files || []).map((f) => `${f.file}(${f.unhandled_tarch_count || f.total_proxy_count || 0}个实体)`).slice(0, 6);
      const rawWarn = String(t3.win_t3_offline_warning || '');
      const isTimeout = /TimeoutExpired|timed out/i.test(rawWarn);
      const isOffline = /Connection refused|No route|Could not resolve|offline|无法连接/i.test(rawWarn);
      const rootCause = isTimeout
        ? `自动调用 Windows 天正转 T3 时，远程启动计划任务超时（Windows 桌面响应卡顿或刚唤醒），导致 ${t3.flagged_file_count || 0} 份原生天正图未完成转 T3：${flaggedNames.join('、') || '见明细'}。`
        : (isOffline
          ? `Windows 天正工作站当前离线/SSH 不可达，未能自动转换 ${t3.flagged_file_count || 0} 份原生天正图：${flaggedNames.join('、') || '见明细'}。`
          : `检出 ${t3.flagged_file_count || 0} 份图纸含未转 T3 天正实体/代理对象（共 ${(t3.total_unhandled_tarch_entities || 0) + (t3.total_proxy_entities || 0)} 个）：${flaggedNames.join('、') || '见明细'}。${rawWarn ? `详情：${rawWarn.slice(0, 140)}` : ''}`);
      const chainEffect = (catStatus === 'NO_CATALOG_FOUND' || fcFailCount > 0 || !sea.passed)
        ? '连锁影响：未转 T3 的天正文字（TCH_TEXT）无法被本地解析，会直接连带引发「目录 0/0」「防线2守恒失败」「逐图空提红牌」等次生报错，先解决本项即可一并消除。'
        : '影响：直接读原图会静默丢失墙/门窗/轴号/天正文字，不能作为算量依据。';
      const fixSteps = isTimeout
        ? '1）确认 Windows 工作站桌面已唤醒且 AutoCAD 无弹窗阻塞；2）直接重点「① 仅跑第一层」重新触发自动转 T3（已放宽启动超时并支持重试）；3）若仍失败，可在 Windows 天正中手动对上述文件执行【文件布图 → 图形导出 → T3 格式】存为 *_t3.dwg 放回原目录后重跑。'
        : '1）先检查右上角 Windows 工作站/SSH 连通性并确认 AutoCAD 2022 + T30 在线；2）重点「① 仅跑第一层」自动转 T3；或手动在天正中另存为 *_t3.dwg 放回源目录后重跑。';
      actionGuides.push({
        level: 'red',
        tag: '首要根因 · 防线1 未转 T3',
        where: rootCause,
        effect: chainEffect,
        how: fixSteps,
      });
    }
    if (catStatus === 'NO_CATALOG_FOUND') {
      actionGuides.push({
        level: t3 && !t3.passed ? 'amber' : 'red',
        tag: '图纸目录 0/0（未检出目录）',
        where: t3 && !t3.passed
          ? '含《图纸目录》的原生天正 DWG 因未转 T3 未能提取出文字，导致目录页未被识别。'
          : '当前源目录内所有已解析图纸均未识别到《图纸目录》页。',
        effect: '无法自动核对是否缺图、漏图。',
        how: t3 && !t3.passed
          ? '先按上方「防线1」完成转 T3 后重跑第一层，目录会自动恢复识别。'
          : '请确认源目录是否包含《建筑/结构图纸目录》DWG/PDF；如确实无目录，可在核对下方实拆图框清单无误后直接进入下一阶段。',
      });
    } else if (catStatus === 'MISSING_SHEETS') {
      const missList = (acc.missing_from_drawings || []).map((m) => `${m.sheet_no || ''} ${m.sheet_title || ''}`.trim()).slice(0, 5);
      actionGuides.push({
        level: 'red',
        tag: `目录缺图（缺 ${s.catalog_missing_count || 0} 张）`,
        where: `目录列出但实图中未匹配到：${missList.join('、') || '见目录验收表'}。`,
        effect: '可能存在漏图导致后续漏算。',
        how: '请对照原图纸包核查是否漏放图纸文件；若原图已存在但图签/专业分类偏差导致未匹配，可在下方「目录双键验收表」核对具体图框。',
      });
    }
    if (fcFailCount > 0 || !sea.passed) {
      const failFiles = fcList.filter((f) => f.status === 'FAIL').map((f) => `${f.file}(覆盖率${f.coverage_pct}%/框外${f.outside_texts}字)`);
      const emptySheets = (sea.anomalies || []).map((a) => `${a.sheet_no || a.sheet_id} ${a.sheet_title || ''}(${a.physical_total_texts}字)`.trim()).slice(0, 5);
      actionGuides.push({
        level: 'red',
        tag: '防线2 文本守恒 / 空提红牌',
        where: [
          failFiles.length ? `图框守恒未闭合：${failFiles.join('、')}` : '',
          emptySheets.length ? `逐图空提异常（${sea.anomaly_count || emptySheets.length}张）：${emptySheets.join('、')}` : '',
        ].filter(Boolean).join('；'),
        effect: '部分图框正文可能漏提（常见于未转 T3、OLE 嵌入表格或光栅贴图）。',
        how: t3 && !t3.passed
          ? '本项大概率由上方「防线1 未转 T3」引起，请优先完成转 T3 后重跑；若转 T3 后仍报空提，请核对原图是否为图片/OLE表格或缺少外链 PDF 底图。'
          : '请核对上述异常图纸的原图（或点上方「按图框转存 PDF」肉眼抽检），确认是否为图片/OLE 嵌入表或漏拆图框。',
      });
    }
    if (!fa.passed) {
      actionGuides.push({
        level: 'red',
        tag: `防线3 未知私用字库（${fa.unknown_code_types || 0} 种）`,
        where: `检出 ${fa.unknown_code_types || 0} 种未知 %%xxx 字库编码（共 ${fa.unknown_occurrences || 0} 处），可能导致钢筋牌号/直径误读。`,
        effect: '钢筋规格存在误识别风险，门禁阻断。',
        how: '点击上方「防线3 未知字库红牌」卡片定位具体位置，核对原图确认对应符号后补充字库映射。',
      });
    }

    root.innerHTML = `
      <!-- L1 KPI Cards (3列×2行：上排业务统计，下排防线1~3) -->
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:10px;margin-bottom:12px;">
        <div class="cs-card" style="padding:12px;">
          <div style="font-size:11.5px;color:#64748b;">实盘专业 / 实拆图框</div>
          <div style="font-size:20px;font-weight:800;color:#0f172a;margin-top:4px;">${s.discipline_count || 0} 专业 · ${s.total_frames || 0} 图框</div>
          <div style="font-size:11px;color:#475569;margin-top:2px;">${escHtml((s.disciplines || []).join(' / ') || '-')}</div>
        </div>
        <div class="cs-card" style="padding:12px;${catStatus === 'MISSING_SHEETS' ? 'border:1.5px solid #dc2626;background:#fef2f2;' : (catHasMismatch ? 'border:1.5px solid #d97706;background:#fffbeb;' : '')}">
          <div style="font-size:11.5px;color:#64748b;">图纸目录逐张双键验收 ${catHasMismatch ? '<span style="color:#b45309;font-weight:700;">· 检出偏差</span>' : ''}</div>
          <div style="font-size:19px;font-weight:800;color:${catColor};margin-top:4px;">${s.catalog_matched_count || 0}/${s.catalog_table_entries_found || 0} (${s.catalog_acceptance_rate_pct != null ? s.catalog_acceptance_rate_pct + '%' : '无目录'})${catHasMismatch ? ` · 双键 ${acc.double_key_exact_count ?? s.catalog_double_key_exact_count ?? 0}/${s.catalog_table_entries_found || 0}` : ''}</div>
          <div style="font-size:11px;color:${catHasMismatch ? '#92400e' : '#475569'};margin-top:2px;">${catHasMismatch ? `实图重号 ${acc.frame_no_duplicate_count || 0} · 目录重号 ${acc.catalog_self_duplicate_count || 0} · 图号/图名偏差 ${acc.double_key_mismatch_count || 0}` : `缺失 ${s.catalog_missing_count || 0} 张 · 框外多余 ${s.catalog_extra_frames_count || 0} 张`}</div>
        </div>
        <div class="cs-card" style="padding:12px;">
          <div style="font-size:11.5px;color:#64748b;">计量计价强相关说明 / 附表</div>
          <div style="font-size:20px;font-weight:800;color:#0f766e;margin-top:4px;">${s.cost_critical_clauses || 0} 条 · ${allTables.length} 张表</div>
          <div style="font-size:11px;color:#475569;margin-top:2px;">措施 ${s.measure_coord_clauses || 0} · 无关 ${s.irrelevant_clauses || 0} (强相关表 ${ccTableCount} 张)</div>
        </div>
        <div class="cs-card" style="padding:12px;${t3 && !t3.passed ? 'border:1.5px solid #dc2626;background:#fef2f2;' : (t3AutoCnt > 0 ? 'border:1.5px solid #0d9488;background:#f0fdfa;' : '')}">
          <div style="font-size:11.5px;color:#64748b;">防线1 · 天正 T3 / 代理对象 ${t3AutoCnt > 0 ? '<span style="color:#0f766e;font-weight:700;">· T30自动转T3</span>' : ''}</div>
          <div style="display:flex;align-items:center;gap:8px;margin-top:6px;">
            ${t3Badge}
            <span style="font-size:13.5px;font-weight:800;color:${t3 && !t3.passed ? '#991b1b' : (t3AutoCnt > 0 ? '#0f766e' : '#0f172a')};">${escHtml(t3Headline)}</span>
          </div>
          <div style="font-size:11px;color:${t3 && !t3.passed ? '#991b1b' : (t3AutoCnt > 0 ? '#115e59' : '#475569')};margin-top:4px;">${escHtml(t3Sub)}</div>
        </div>
        <div class="cs-card" style="padding:12px;${fcHasIssue ? `border:1.5px solid ${fcFailCount > 0 ? '#dc2626' : '#d97706'};background:${fcFailCount > 0 ? '#fef2f2' : '#fffbeb'};` : ''}">
          <div style="font-size:11.5px;color:#64748b;">防线2 · 图框文本守恒（含嵌套块）</div>
          <div style="display:flex;align-items:center;gap:8px;margin-top:6px;">
            ${statusBadge(fcFailCount > 0 ? 'FAIL' : (fcHasIssue ? 'WARN' : 'PASS'))}
            <span style="font-size:13.5px;font-weight:800;color:${fcHasIssue ? (fcFailCount > 0 ? '#991b1b' : '#92400e') : '#0f172a'};">${fcList.filter((f) => f.status === 'PASS').length}/${fcList.length} 文件闭合</span>
          </div>
          <div style="font-size:11px;color:${fcHasIssue ? (fcFailCount > 0 ? '#991b1b' : '#92400e') : '#475569'};margin-top:4px;">${!sea.passed ? `逐图空提红牌：${sea.anomaly_count || 0} 张异常` : (fcHasIssue ? `存在 ${fcIssueCount} 个文件框外残差异常` : `物理字 ${(s.total_physical_texts || fcList.reduce((a, b) => a + (b.total_texts || 0), 0)).toLocaleString()}（块内 ${(s.total_block_nested_texts || 0).toLocaleString()}）${cba.anomaly_count ? ` · 空值自检 ${cba.anomaly_count} 处` : ''}`)}</div>
        </div>
        <div id="dr-l1-font-kpi-card" class="cs-card" style="padding:12px;cursor:pointer;${!fa.passed ? 'border:1.5px solid #dc2626;background:#fef2f2;' : ''}" title="点击展开并跳转至防线3未知码逐处定位明细">
          <div style="font-size:11.5px;color:#64748b;">防线3 · 未知字库红牌 ${!fa.passed ? '<span style="color:#dc2626;font-weight:700;">· 点击定位 ▾</span>' : ''}</div>
          <div style="display:flex;align-items:center;gap:8px;margin-top:6px;">
            ${fontBadge}
            <span style="font-size:14px;font-weight:800;color:${!fa.passed ? '#991b1b' : '#0f172a'};">${fa.unknown_code_types || 0} 种未知码${fa.unknown_occurrences ? ` (${fa.unknown_occurrences}处)` : ''}</span>
          </div>
          <div style="font-size:11px;color:${!fa.passed ? '#991b1b' : '#475569'};margin-top:4px;">%%284 识别：<code>${escHtml(l1.code_284_grade_detected || 'C')}</code></div>
        </div>
      </div>

      <!-- 首屏置顶：问题出在哪里 & 下一步如何解决（有阻断/异常时自动置顶显示） -->
      ${actionGuides.length ? `
        <div class="cs-card" style="padding:13px 15px;margin-bottom:12px;border:1.5px solid #dc2626;background:linear-gradient(180deg,#fff5f5 0%,#ffffff 100%);">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;">
            <div style="font-size:13.5px;font-weight:800;color:#991b1b;">🧭 异常诊断与下一步处理指引（共 ${actionGuides.length} 项需处理）</div>
            <span style="font-size:11px;color:#b91c1c;background:#fee2e2;padding:2px 8px;border-radius:999px;font-weight:700;">先解决「首要根因」再重跑</span>
          </div>
          <div style="display:flex;flex-direction:column;gap:8px;">
            ${actionGuides.map((g, gi) => `
              <div style="border-left:4px solid ${g.level === 'red' ? '#dc2626' : '#d97706'};background:${g.level === 'red' ? '#fef2f2' : '#fffbeb'};padding:8px 11px;border-radius:6px;font-size:12px;line-height:1.6;">
                <div style="font-weight:800;color:${g.level === 'red' ? '#991b1b' : '#92400e'};margin-bottom:3px;">${gi + 1}. ${escHtml(g.tag)}</div>
                <div style="color:#1e293b;"><b>问题出在哪里：</b>${escHtml(g.where)}</div>
                ${g.effect ? `<div style="color:#9a3412;margin-top:2px;"><b>造成的影响：</b>${escHtml(g.effect)}</div>` : ''}
                <div style="color:#0f766e;margin-top:3px;background:#f0fdfa;border:1px solid #ccfbf1;padding:4px 8px;border-radius:5px;"><b>✅ 如何解决（下一步）：</b>${escHtml(g.how)}</div>
              </div>
            `).join('')}
          </div>
        </div>
      ` : ''}

      <!-- 下载与交付链接 + 专业盘点总览（合并收纳） -->
      <div class="cs-card" style="padding:12px 14px;margin-bottom:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <div style="font-size:13px;font-weight:800;color:#0f172a;">📦 第一层识图成果文件（以图框为最小原子单位）</div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            ${l1Art.xlsx ? renderXlsxActionButtons(l1Art.xlsx, '👁️ 预览 6-Sheet Excel', '#0f766e', '⬇️ 下载 Excel') : ''}
            ${l1Art.json ? `<a class="cs-quick-btn" target="_blank" rel="noopener" style="text-decoration:none;" href="${escHtml(withToken(l1Art.json.url))}">📄 查看 JSON 原始数据 (${l1Art.json.size_kb}KB)</a>` : ''}
          </div>
        </div>
        ${discs.length ? `
          <div style="margin-top:10px;padding-top:10px;border-top:1px solid #e2e8f0;">
            <div style="font-size:12px;font-weight:700;color:#475569;margin-bottom:6px;">🏛️ 专业盘点总览</div>
            <div class="cs-table-wrap">
              <table class="cs-table" style="font-size:12px;">
                <thead><tr><th>专业</th><th>源文件</th><th>实拆图框</th><th>说明总条</th><th>强相关</th><th>措施协同</th></tr></thead>
                <tbody>
                  ${discs.map((d) => `
                    <tr>
                      <td><b>${escHtml(d.discipline)}</b></td>
                      <td>${d.file_count}</td>
                      <td><b>${d.sheet_count}</b></td>
                      <td>${d.clause_count}</td>
                      <td style="color:#0f766e;font-weight:700;">${d.cost_critical_count}</td>
                      <td style="color:#b45309;">${d.measure_coord_count}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          </div>
        ` : ''}
      </div>

      <!-- 风险预警与缺图红牌 -->
      ${alerts.length ? `
        <div class="cs-card" style="padding:12px 14px;margin-bottom:12px;border-left:4px solid #dc2626;background:#fef2f2;">
          <div style="font-size:13px;font-weight:800;color:#991b1b;margin-bottom:6px;">🚨 审图风险与目录验收预警（${alerts.length} 条）</div>
          <ul style="margin:0;padding-left:18px;font-size:12.5px;color:#7f1d1d;line-height:1.65;">
            ${alerts.map((a) => {
              const txt = String(a || '');
              const idx = txt.indexOf(' → 影响：');
              if (idx > 0) {
                const head = txt.slice(0, idx);
                const impact = txt.slice(idx + 3);
                return `<li style="margin-bottom:6px;"><div>${escHtml(head)}</div><div style="font-size:11.5px;color:#9a3412;background:#fff7ed;border-left:3px solid #f59e0b;padding:3px 8px;border-radius:4px;margin-top:3px;">${escHtml(impact)}</div></li>`;
              }
              return `<li style="margin-bottom:4px;">${escHtml(txt)}</li>`;
            }).join('')}
          </ul>
          ${(t3 && !t3.passed && (t3.flagged_files || []).length) ? `
            <div style="margin-top:8px;padding-top:8px;border-top:1px dashed #fca5a5;font-size:12px;color:#991b1b;">
              <b>🚫 疑似未转天正 T3 文件清单（${t3.flagged_files.length} 个）：</b>
              <div style="margin-top:4px;display:flex;flex-direction:column;gap:4px;">
                ${t3.flagged_files.slice(0, 20).map((ff) => `<div style="padding:4px 8px;border-radius:4px;background:#fee2e2;border:1px solid #fca5a5;"><b>${escHtml(ff.file || '')}</b> · ${escHtml(ff.reason || '')}</div>`).join('')}
              </div>
            </div>
          ` : ''}
          ${(acc.missing_from_drawings || []).length ? `
            <div style="margin-top:8px;padding-top:8px;border-top:1px dashed #fca5a5;font-size:12px;color:#991b1b;">
              <b>目录列出但实拆图框缺失明细（${acc.missing_from_drawings.length} 张）：</b>
              ${acc.missing_from_drawings.slice(0, 20).map((m) => `<span style="display:inline-block;margin:2px 4px 2px 0;padding:2px 6px;border-radius:4px;background:#fee2e2;border:1px solid #fca5a5;">${escHtml((m.sheet_no || '') + ' ' + (m.sheet_title || ''))}</span>`).join('')}
            </div>
          ` : ''}
        </div>
      ` : ''}

      <!-- 防线1 天正 T30 自动转换溯源明细与 _t3.dwg 下载（仅当触发自动转换时展示） -->
      ${(t3AutoFiles.length > 0 || t3ConvArtifacts.length > 0) ? `
        <details class="cs-card" open style="padding:10px 14px;margin-bottom:12px;border-left:4px solid ${t3 && t3.passed ? '#0d9488' : '#d97706'};background:${t3 && t3.passed ? '#f0fdfa' : '#fffbeb'};">
          <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
            <span>⚡ 防线1 · Windows AutoCAD 2022 + T30 自动转 T3 溯源（共转 ${t3AutoFiles.length || t3ConvArtifacts.length} 份 · 累计消除 ${t3ElimTotal} 个天正实体/代理对象）</span>
            <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
          </summary>
          <div class="cs-table-wrap" style="margin-top:10px;background:#ffffff;border-radius:6px;">
            <table class="cs-table" style="font-size:12px;">
              <thead>
                <tr>
                  <th>原图纸文件</th>
                  <th>转换引擎</th>
                  <th style="white-space:nowrap;">转换前 (天正/代理)</th>
                  <th style="white-space:nowrap;">转换后 (天正/代理)</th>
                  <th style="white-space:nowrap;">已消除</th>
                  <th style="white-space:nowrap;">耗时/缓存</th>
                  <th style="white-space:nowrap;">复验结论</th>
                  <th style="white-space:nowrap;">T3 成果下载</th>
                </tr>
              </thead>
              <tbody>
                ${t3AutoFiles.map((ac) => {
                  const baseName = String(ac.exported_t3_path || '').split('/').pop() || '';
                  const dlArt = t3ConvArtifacts.find((a) => a.name === baseName) || t3ConvArtifacts.find((a) => String(ac.file || '').indexOf(a.name.replace(/_t3(_reconverted)?\.dwg$/i, '')) >= 0);
                  return `
                    <tr>
                      <td style="font-weight:700;color:#0f172a;">${escHtml(ac.file || '')}</td>
                      <td style="color:#475569;">${escHtml(ac.engine || 'Windows T30天正建筑')}</td>
                      <td>${ac.before_unhandled_tarch || 0} / ${ac.before_proxies || 0}</td>
                      <td style="font-weight:700;color:${ac.passed_after ? '#166534' : '#991b1b'};">${ac.after_unhandled_tarch || 0} / ${ac.after_proxies || 0}</td>
                      <td style="font-weight:800;color:#0f766e;">-${ac.eliminated_entities || 0}</td>
                      <td style="color:#64748b;">${ac.from_cache ? '⚡ 命中缓存' : (ac.elapsed_sec != null ? `${ac.elapsed_sec}s` : '-')}</td>
                      <td>${statusBadge(ac.passed_after ? 'PASS' : 'WARN')}</td>
                      <td>${dlArt ? `<a class="cs-quick-btn" style="text-decoration:none;font-size:11px;padding:2px 8px;background:#ecfdf5;color:#065f46;border-color:#6ee7b7;" href="${escHtml(withToken(dlArt.download_url))}">⬇️ ${escHtml(dlArt.name)} (${dlArt.size_kb}KB)</a>` : '<span style="color:#94a3b8;">已缓存</span>'}</td>
                    </tr>
                  `;
                }).join('')}
              </tbody>
            </table>
          </div>
        </details>
      ` : ''}

      <!-- 防线2 图框文本守恒平账（含嵌套块与逐图空提红牌；无问题默认收起，有问题自动展开） -->
      <details class="cs-card" ${fcHasIssue ? 'open' : ''} style="padding:10px 14px;margin-bottom:12px;${fcHasIssue ? `border-left:4px solid ${fcFailCount > 0 ? '#dc2626' : '#d97706'};` : ''}">
        <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
          <span>🛡️ 防线2 · 图框文本守恒平账与逐图完整度检验（共 ${fcList.length} 个文件 · ${fcList.filter((f) => f.status === 'PASS').length}/${fcList.length} PASS · 逐图完整度 ${sea.passed ? 'PASS' : 'FAIL'}）${fcHasIssue ? issuePill(fcFailCount > 0 ? 'red' : 'amber', `⚠️ ${fcIssueCount} 项异常 · 已自动展开`) : ''}</span>
          <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
        </summary>
        ${!sea.passed && (sea.anomalies || []).length ? `
          <div style="margin-top:8px;padding:8px 10px;border-radius:6px;background:#fef2f2;border:1px solid #fca5a5;color:#991b1b;font-size:12px;">
            <b>🚨 逐张图纸空提/低提取硬红牌（${sea.anomalies.length} 张）：</b>
            <ul style="margin:4px 0 0 18px;padding:0;line-height:1.55;">
              ${sea.anomalies.map((an) => `<li><b>${escHtml(an.sheet_no || an.sheet_id)}</b> ${escHtml(an.sheet_title || '')}：${escHtml(an.reason || '')}</li>`).join('')}
            </ul>
          </div>
        ` : ''}
        <div class="cs-table-wrap" style="max-height:240px;overflow:auto;margin-top:10px;">
          <table class="cs-table">
            <thead><tr><th>图纸文件</th><th style="white-space:nowrap;">实拆图框</th><th style="white-space:nowrap;">物理总字</th><th style="white-space:nowrap;">顶层 / 块内展开(块数)</th><th style="white-space:nowrap;">框外残差</th><th style="white-space:nowrap;">覆盖率</th><th style="white-space:nowrap;">结论</th></tr></thead>
            <tbody>
              ${fcList.map((f) => `
                <tr>
                  <td style="max-width:360px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escHtml(f.file)}">${escHtml(f.file)}</td>
                  <td>${f.frame_count}</td>
                  <td><b>${f.total_texts}</b></td>
                  <td style="font-size:11.5px;color:#334155;white-space:nowrap;">${f.direct_texts != null ? f.direct_texts : f.total_texts} / <b style="color:${(f.block_nested_texts || 0) > 0 ? '#0f766e' : '#94a3b8'};">${f.block_nested_texts || 0}</b>${f.nested_blocks_expanded ? ` (${f.nested_blocks_expanded}块)` : ''}</td>
                  <td>${f.outside_texts} (中文 ${f.outside_zh_texts || 0})</td>
                  <td><b>${f.coverage_pct}%</b></td>
                  <td>${statusBadge(f.status)}</td>
                </tr>
              `).join('') || '<tr><td colspan="7" style="text-align:center;color:#94a3b8;">无数据</td></tr>'}
            </tbody>
          </table>
        </div>
      </details>

      <!-- 防线2 多图框合图拆框守恒总览图（无问题默认收起，有残差异常自动展开） -->
      ${l1Ovs.length ? `
        <details class="cs-card" ${l1OvHasIssue ? 'open' : ''} style="padding:10px 14px;margin-bottom:12px;${l1OvHasIssue ? `border-left:4px solid ${fcFailCount > 0 ? '#dc2626' : '#d97706'};` : ''}">
          <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
            <span>🗺️ 防线2 · 多图框合图拆框守恒总览图（共 ${l1Ovs.length} 张 · 点击展开预览/放大）${l1OvHasIssue ? issuePill(fcFailCount > 0 ? 'red' : 'amber', '⚠️ 有框外残差 · 已自动展开') : ''}</span>
            <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
          </summary>
          <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px;margin-top:10px;">
            ${l1Ovs.map((ov, idx) => `
              <div class="dr-l1-ov-card" data-dr-l1ov="${idx}" style="cursor:pointer;border:1px solid #cbd5e1;border-radius:8px;overflow:hidden;background:#fff;">
                <img src="${escHtml(withToken(ov.url))}" alt="${escHtml(ov.name)}" style="width:100%;height:150px;object-fit:contain;background:#f8fafc;display:block;" loading="lazy" />
                <div style="padding:6px 8px;font-size:11.5px;font-weight:700;color:#1e293b;border-top:1px solid #e2e8f0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escHtml(ov.name)}">${escHtml(ov.name)}</div>
              </div>
            `).join('')}
          </div>
        </details>
      ` : ''}

      <!-- 防线2 扩展：条款参数空值/残缺自检 & 表引用闭合校验 & ±0.000 绝对标高闭合（有问题自动展开） -->
      ${((mvTotal || 0) > 0 || (tra.unresolved_count || 0) > 0 || deaWarn) ? `
        <details class="cs-card" open style="padding:10px 14px;margin-bottom:12px;border-left:4px solid ${mvPending === 0 && (tra.unresolved_count || 0) === 0 && !deaWarn ? '#16a34a' : '#d97706'};">
          <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
            <span>🔎 防线2扩展 · 条款空值/残缺自检（待核对 ${mvPending} 处${mvVerified ? ` · <span style="color:#166534;">已人工核验 ${mvVerified} 处</span>` : ''}）&amp; 表引用闭合（${tra.matched_table_refs || 0}/${tra.total_table_refs || 0} · ${tra.closure_rate_pct ?? 100}%）${dea ? `&amp; ±0.000绝对标高${dea.passed ? '<span style="color:#166534;">已闭合</span>' : '<span style="color:#b45309;">未闭合</span>'}` : ''}${mvPending === 0 && !deaWarn ? issuePill('green', '✅ 全部已核验') : issuePill('amber', '⚠️ 需核对原图')}</span>
            <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
          </summary>
          <div style="margin-top:8px;display:flex;flex-direction:column;gap:8px;">
            ${cbaAnomalies.length ? `
              <div style="font-size:12px;font-weight:700;color:#92400e;">① 疑似参数空值 / 残缺符号（${mvTotal} 处）：</div>
              <div style="padding:7px 10px;border-radius:6px;background:#eff6ff;border:1px solid #bfdbfe;font-size:11.5px;color:#1e3a8a;line-height:1.55;">
                <b>🖐️ 人工核实采用法：</b>先用「🔍 复制查找词」在 CAD 里定位原图，确认设计院实际写的内容后，在<b>「人工核实 / 实际值」</b>列填入实际内容并点<b>「确定采用」</b>，该条即采用为实际值并标注<b>人工核验</b>（记录核验时间，可随时撤销）。核验结果保存在本任务下，重开页面仍在。
              </div>
              <div class="cs-table-wrap" style="max-height:300px;overflow:auto;">
                <table class="cs-table" style="font-size:11.5px;">
                  <thead><tr><th style="width:120px;">图号 / 条款</th><th>原文（标红为疑似空值/残缺处）</th><th style="width:150px;">诊断原因</th><th style="width:96px;">CAD 查找</th><th style="width:230px;">人工核实 / 实际值</th></tr></thead>
                  <tbody>
                    ${cbaAnomalies.map((a) => {
                      const mvKey = manualVerifyKey(a);
                      const rec = STATE.manualVerify[mvKey] || a.manual_review;
                      const verified = Boolean(rec && rec.actual_value);
                      const markedHtml = escHtml(a.marked_text || a.text || '').replace(/【空值\/残缺:([^】]+)】/g, '<span style="background:#fee2e2;color:#991b1b;padding:0 4px;border-radius:4px;font-weight:800;">$1</span>');
                      const effectiveHtml = verified
                        ? escHtml(rec.effective_text || a.text || '').replace(escHtml(rec.actual_value), `<span style="background:#dcfce7;color:#166534;padding:0 4px;border-radius:4px;font-weight:800;">${escHtml(rec.actual_value)}</span>`)
                        : '';
                      return `
                      <tr style="${verified ? 'background:#f0fdf4;' : ''}">
                        <td><b>${escHtml(a.sheet_no || '-')}</b> · 第${a.clause_index || '-'}条<div style="font-size:10.5px;color:#64748b;">${escHtml(a.file || '')}</div></td>
                        <td style="line-height:1.5;">${verified ? effectiveHtml : markedHtml}</td>
                        <td style="color:${verified ? '#166534' : '#92400e'};">${verified ? `已按人工核验值采用（原诊断：${escHtml(a.reason || '')}）` : escHtml(a.reason || '')}</td>
                        <td>${a.find_keyword ? `<button type="button" class="cs-quick-btn" data-dr-copy="${escHtml(a.find_keyword)}" style="font-size:10.5px;padding:2px 7px;">🔍 复制查找词</button>` : '-'}</td>
                        <td>${verified ? `
                          <div style="display:flex;flex-direction:column;gap:3px;">
                            <div><span style="display:inline-block;padding:1px 6px;border-radius:999px;font-size:10px;font-weight:800;background:#dcfce7;color:#166534;">✅ 人工核验</span> <b style="color:#166534;">${escHtml(rec.actual_value)}</b></div>
                            <div style="font-size:10.5px;color:#64748b;">${escHtml(rec.reviewer || '人工核验')} · ${escHtml(fmtTime(rec.reviewed_at))}</div>
                            ${rec.note ? `<div style="font-size:10.5px;color:#475569;">备注：${escHtml(rec.note)}</div>` : ''}
                            <button type="button" class="cs-quick-btn" data-dr-mv-cancel="${escHtml(mvKey)}" style="align-self:flex-start;font-size:10.5px;padding:1px 7px;">撤销核验</button>
                          </div>
                        ` : `
                          <div style="display:flex;flex-direction:column;gap:4px;">
                            <input type="text" data-dr-mv-input="${escHtml(mvKey)}" placeholder="填原图实际内容，如 1.2LaE" style="width:100%;box-sizing:border-box;font-size:11px;padding:3px 6px;border:1px solid #cbd5e1;border-radius:5px;" />
                            <button type="button" class="cs-quick-btn" data-dr-mv-save="${escHtml(mvKey)}" style="align-self:flex-start;font-size:10.5px;padding:1px 9px;background:#166534;color:#fff;border-color:#166534;">确定采用</button>
                          </div>
                        `}</td>
                      </tr>
                    `;
                    }).join('')}
                  </tbody>
                </table>
              </div>
            ` : ''}
            ${(tra.unresolved_refs || []).length ? `
              <div style="font-size:12px;font-weight:700;color:#92400e;">② 条款显式表引用未闭合（${tra.unresolved_count} 处）：</div>
              <div style="display:flex;flex-wrap:wrap;gap:6px;">
                ${(tra.unresolved_refs || []).map((u) => `
                  <div style="padding:5px 8px;border-radius:6px;background:#fffbeb;border:1px solid #fde68a;font-size:11.5px;color:#78350f;">
                    <b>${escHtml(u.sheet_no)} · ${escHtml(u.ref_label)}</b>：${escHtml(String(u.clause_excerpt || '').slice(0, 68))}
                  </div>
                `).join('')}
              </div>
            ` : ''}
            ${dea ? `
              <div style="font-size:12px;font-weight:700;color:${dea.passed ? '#166534' : '#92400e'};">③ ±0.000 绝对标高闭合校验（GTJ 竖向定位前置条件）：</div>
              <div style="padding:7px 10px;border-radius:6px;background:${dea.passed ? '#f0fdf4' : '#fffbeb'};border:1px solid ${dea.passed ? '#bbf7d0' : '#fde68a'};font-size:11.5px;color:${dea.passed ? '#166534' : '#78350f'};line-height:1.6;">
                <b>${dea.passed ? '✅' : '⚠️'}</b> ${escHtml(dea.detail || '')}
                ${(dea.deferred_samples || []).length ? `
                  <div style="margin-top:5px;display:flex;flex-wrap:wrap;gap:6px;">
                    ${(dea.deferred_samples || []).map((x) => `<span style="padding:2px 7px;border-radius:5px;background:rgba(255,255,255,.7);border:1px solid rgba(0,0,0,.08);font-size:11px;">${escHtml(x.sheet_no || '-')} · 第${x.clause_index || '-'}条 → ${escHtml(x.deferred_to || '')}</span>`).join('')}
                  </div>
                ` : ''}
                ${deaWarn ? `
                  <div style="margin-top:6px;font-size:11px;color:#7c2d12;">
                    <b>影响：</b>GTJ 工程设置只能按<b>相对标高</b>（±0.000）建模，与场地、市政、相邻单体的标高接口无法核对；
                    若需绝对标高，须另索取建筑总说明或总平面图取值后手工填入。
                  </div>
                ` : ''}
              </div>
            ` : ''}
          </div>
        </details>
      ` : ''}

      <!-- 防线3 未知字库码逐处定位明细（无问题默认收起，有未知码自动展开并给精确图号+CAD坐标+一键复制ZOOM命令） -->
      <details id="dr-l1-font-audit-card" class="cs-card" ${fontHasIssue ? 'open' : ''} style="padding:10px 14px;margin-bottom:12px;${fontHasIssue ? 'border-left:4px solid #dc2626;' : ''}">
        <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
          <span>🔤 防线3 · 未知字库码逐处定位明细（${fontCodes.length} 种未知码 · 共 ${fa.unknown_occurrences || 0} 处）${fontHasIssue ? issuePill('red', '🚨 存在未映射字库码 · 已自动展开') : ''}</span>
          <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
        </summary>
        ${fontHasIssue ? `
          <div style="margin-top:8px;padding:7px 10px;border-radius:6px;background:#eff6ff;border:1px solid #bfdbfe;font-size:11.5px;color:#1e3a8a;line-height:1.55;">
            <b>🎯 CAD 5 秒核对定位法：</b>打开对应 DWG 后，点右侧 <b>「📋 复制 ZOOM」</b> 粘贴到 CAD 命令行回车即可居中飞到该字符；或点 <b>「🔍 复制查找词」</b> 在 CAD 按 <code>Ctrl+F</code> 查找相邻汉字。核对原图真实符号后即可补入标准字库映射。
          </div>
        ` : ''}
        <div class="cs-table-wrap" style="max-height:380px;overflow:auto;margin-top:10px;">
          <table class="cs-table" style="font-size:12px;">
            <thead>
              <tr>
                <th style="width:110px;">未知码 / 次数</th>
                <th style="width:200px;">所在图纸 / 源文件</th>
                <th>原句上下文（红标为未知码位置）</th>
                <th style="width:210px;">CAD 坐标 &amp; 一键定位</th>
              </tr>
            </thead>
            <tbody>
              ${renderFontAuditRows()}
            </tbody>
          </table>
        </div>
      </details>

      <!-- 实拆图框清单与四要素台账（无问题默认收起，有缺要素/缺图/多余/重复自动展开） -->
      <details class="cs-card" ${ledgerHasIssue ? 'open' : ''} style="padding:10px 14px;margin-bottom:12px;${ledgerHasIssue ? 'border-left:4px solid #d97706;' : ''}">
        <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
          <span>📑 实拆图框目录验收与图签四要素台账（共 ${sheets.length} 个图框 · 完整图签 ${s.complete_title_block_frames || 0} / 封面 ${s.cover_frames_count || 0}${s.incomplete_title_block_frames ? ` / <span style="color:#b45309;">缺要素 ${s.incomplete_title_block_frames}</span>` : ''}）${ledgerHasIssue ? issuePill(((s.catalog_missing_count || 0) > 0 || (s.incomplete_title_block_frames || 0) > 0) ? 'red' : 'amber', '⚠️ 有目录/图签异常 · 已自动展开') : ''}</span>
          <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
        </summary>
        <div style="margin-top:10px;">
          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;" id="dr-l1-disc-chips">
            <button type="button" class="cs-quick-btn ${STATE.sheetFilterDisc === 'ALL' ? 'active' : ''}" data-dr-disc="ALL">全部 (${sheets.length})</button>
            ${discs.map((d) => `<button type="button" class="cs-quick-btn ${STATE.sheetFilterDisc === d.discipline ? 'active' : ''}" data-dr-disc="${escHtml(d.discipline)}">${escHtml(d.discipline)} (${d.sheet_count})</button>`).join('')}
          </div>
          ${(s.project_title_block_meta && (s.project_title_block_meta.project || s.project_title_block_meta.developer || s.project_title_block_meta.design_org)) ? `
            <div style="display:flex;flex-wrap:wrap;gap:12px;padding:7px 10px;margin-bottom:8px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;font-size:11.5px;color:#334155;">
              ${s.project_title_block_meta.project ? `<span>🏗️ <b>项目：</b>${escHtml(s.project_title_block_meta.project)}</span>` : ''}
              ${s.project_title_block_meta.subproject ? `<span>🧩 <b>子项：</b>${escHtml(s.project_title_block_meta.subproject)}</span>` : ''}
              ${s.project_title_block_meta.developer ? `<span>🏢 <b>建设单位：</b>${escHtml(s.project_title_block_meta.developer)}</span>` : ''}
              ${s.project_title_block_meta.design_org ? `<span>📐 <b>设计单位：</b>${escHtml(s.project_title_block_meta.design_org)}</span>` : ''}
              ${(s.project_title_block_meta.revisions || []).length ? `<span>🔖 <b>版次：</b>${escHtml(s.project_title_block_meta.revisions.join(' / '))}</span>` : ''}
              ${(s.project_title_block_meta.dates || []).length ? `<span>📅 <b>出图日期：</b>${escHtml(s.project_title_block_meta.dates.join(' / '))}</span>` : ''}
            </div>
          ` : ''}
          ${catHasMismatch ? `
            <div style="padding:8px 10px;margin-bottom:8px;border-radius:8px;background:#fffbeb;border:1px solid #f59e0b;font-size:11.5px;color:#78350f;line-height:1.55;">
              <div style="font-weight:800;color:#92400e;margin-bottom:4px;">⚠️ 目录双键核对检出设计院图签/编目异常（绝不静默标绿 PASS）：</div>
              ${(acc.frame_no_duplicates || []).map((d) => `<div>• <b>实图重号：</b>${escHtml(d.reason || '')}</div>`).join('')}
              ${(acc.catalog_self_duplicates || []).map((d) => `<div>• <b>目录表自重号：</b>${escHtml(d.reason || '')}</div>`).join('')}
              ${(acc.frame_no_gaps || []).map((g) => `<div>• <b>图号断号：</b>${escHtml(g.range || '')} 缺失 ${escHtml((g.missing_numbers || []).join('、'))}</div>`).join('')}
              ${(acc.double_key_mismatches || []).slice(0, 8).map((m) => `<div>• <b>图签偏差：</b>目录 [${escHtml(m.catalog_no)} ${escHtml(m.catalog_title)}] ↔ 实图签 [${escHtml(m.frame_no)} ${escHtml(m.frame_title)}]</div>`).join('')}
            </div>
          ` : ''}
          <div class="cs-table-wrap" style="max-height:380px;overflow:auto;">
            <table class="cs-table" style="font-size:11.5px;">
              <thead><tr><th style="white-space:nowrap;text-align:center;width:44px;">编号</th><th style="white-space:nowrap;">专业</th><th style="white-space:nowrap;">图框ID</th><th style="white-space:nowrap;">图别</th><th style="white-space:nowrap;">图号</th><th style="white-space:nowrap;">版次</th><th style="white-space:nowrap;">日期</th><th>图名</th><th style="white-space:nowrap;">图签校验</th><th style="white-space:nowrap;">图幅</th><th style="white-space:nowrap;">目录验收</th><th style="white-space:nowrap;">物理字(块内)</th><th style="white-space:nowrap;">附表</th><th style="white-space:nowrap;">强相关</th><th>来源文件</th></tr></thead>
              <tbody id="dr-l1-sheets-tbody"></tbody>
            </table>
          </div>
        </div>
      </details>

      <!-- 说明内结构化表格（广联达表格识别适配） -->
      <details class="cs-card" style="padding:10px 14px;margin-bottom:12px;">
        <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
          <span>📊 说明内结构化表格 · 广联达表格识别适配（共 ${allTables.length} 张 · 🔴造价强相关 ${ccTableCount} · 🟡措施协同 ${mcTableCount} · ⚪参考表 ${refTableCount}）</span>
          <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
        </summary>
        <div style="margin-top:10px;">
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:10px;">
            <button type="button" class="cs-quick-btn" data-dr-trel="ALL">全部表格 (${allTables.length})</button>
            <button type="button" class="cs-quick-btn" data-dr-trel="COST_CRITICAL">🔴 造价强相关 (${ccTableCount})</button>
            <button type="button" class="cs-quick-btn" data-dr-trel="MEASURE_COORD">🟡 措施协同 (${mcTableCount})</button>
            <button type="button" class="cs-quick-btn" data-dr-trel="REFERENCE">⚪ 参考表 (${refTableCount})</button>
            <select id="dr-table-sheet-filter" style="padding:4px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;max-width:250px;background:#fff;color:#0f172a;" title="按图号筛选结构化表格">
              <option value="ALL">全部图号 (${sheets.filter((sh) => (sh.tables || []).length > 0).length} 张含表格)</option>
              ${sheets.filter((sh) => (sh.tables || []).length > 0).map((sh) => {
                const key = sh.sheet_no || sh.sheet_id;
                const label = `${key}${sh.sheet_title ? ' · ' + String(sh.sheet_title).slice(0, 14) : ''} (${(sh.tables || []).length}表)`;
                return `<option value="${escHtml(key)}" ${STATE.tableFilterSheet === key ? 'selected' : ''}>${escHtml(label)}</option>`;
              }).join('')}
            </select>
          </div>
          <div id="dr-l1-tables-container" style="display:block;max-height:680px;overflow-y:auto;padding-right:4px;"></div>
        </div>
      </details>

      <!-- 计量计价说明筛查台账（无问题默认收起，有未知字库红牌或零条款异常自动展开） -->
      <details class="cs-card" ${clauseHasIssue ? 'open' : ''} style="padding:10px 14px;${clauseHasIssue ? 'border-left:4px solid #dc2626;' : ''}">
        <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
          <span>🧾 逐图框图纸文字说明 · 计量计价相关性筛查（强相关 ${s.cost_critical_clauses || 0} · 措施协同 ${s.measure_coord_clauses || 0} · 无关 ${s.irrelevant_clauses || 0} / 共 ${s.total_clauses || 0} 条）${clauseHasIssue ? issuePill('red', allClauses.length === 0 ? '⚠️ 未提取到说明 · 已自动展开' : '⚠️ 有未知字库码 · 已自动展开') : ''}</span>
          <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
        </summary>
        <div style="margin-top:10px;">
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:8px;">
            <button type="button" class="cs-quick-btn" data-dr-rel="COST_CRITICAL">🔴 计量计价强相关 (${s.cost_critical_clauses || 0})</button>
            <button type="button" class="cs-quick-btn" data-dr-rel="MEASURE_COORD">🟡 措施/协同 (${s.measure_coord_clauses || 0})</button>
            ${needsConfirmCount > 0 ? `<button type="button" class="cs-quick-btn" data-dr-rel="NEEDS_CONFIRM" style="border-color:#f59e0b;color:#92400e;">🔎 含定量待确认 (${needsConfirmCount})</button>` : ''}
            <button type="button" class="cs-quick-btn" data-dr-rel="IRRELEVANT">⚪ 无关 (${s.irrelevant_clauses || 0})</button>
            <button type="button" class="cs-quick-btn" data-dr-rel="ALL">全部 (${s.total_clauses || 0})</button>
            <select id="dr-clause-sheet-filter" style="padding:4px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;max-width:240px;background:#fff;color:#0f172a;" title="按图号筛选图纸说明">
              <option value="ALL">全部图号 (${sheets.filter((sh) => (sh.clauses || []).length > 0).length} 张含说明)</option>
              ${sheets.filter((sh) => (sh.clauses || []).length > 0).map((sh) => {
                const key = sh.sheet_no || sh.sheet_id;
                const label = `${key}${sh.sheet_title ? ' · ' + String(sh.sheet_title).slice(0, 14) : ''} (${(sh.clauses || []).length}条)`;
                return `<option value="${escHtml(key)}" ${STATE.clauseFilterSheet === key ? 'selected' : ''}>${escHtml(label)}</option>`;
              }).join('')}
            </select>
            <input type="text" id="dr-clause-search" value="${escHtml(STATE.clauseFilterQuery)}" placeholder="搜索标号/钢筋/抗渗/软件设置..." style="padding:4px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;width:200px;" />
          </div>
          <div class="cs-table-wrap" style="max-height:460px;overflow:auto;">
            <table class="cs-table" style="min-width:980px;width:100%;table-layout:fixed;">
              <thead><tr><th style="width:92px;">分级</th><th style="width:140px;">图框 / 图号</th><th style="min-width:300px;width:34%;">图纸原文条款</th><th style="width:210px;">计量计价维度与动作</th><th style="width:250px;">对应计量软件设置位置（广联达手册库）</th></tr></thead>
              <tbody id="dr-l1-clauses-tbody"></tbody>
            </table>
          </div>
        </div>
      </details>
    `;

    // 绑定 Layer-1 Excel 预览与图框预览点击放大
    bindXlsxPreviewButtons(root);
    root.querySelectorAll('[data-dr-l1ov]').forEach((card) => {
      card.addEventListener('click', () => {
        const ov = l1Ovs[Number(card.dataset.drL1ov)];
        if (ov) openLightbox(ov.url, ov.name, '绿框=实拆图框范围 | 灰青点=顶层字 | 亮绿点=块内展开字 | 红点=图框外残留文字坐标');
      });
    });

    // 渲染过滤后的图框清单
    function renderSheetsRows() {
      const tbody = document.getElementById('dr-l1-sheets-tbody');
      if (!tbody) return;
      const filtered = STATE.sheetFilterDisc === 'ALL'
        ? sheets
        : sheets.filter((x) => x.discipline === STATE.sheetFilterDisc);
      tbody.innerHTML = filtered.map((sh, idx) => {
        const st = sh.catalog_match_status || '-';
        const stColor = (st.indexOf('闭合') >= 0 || st.indexOf('通过') >= 0 || st.indexOf('匹配') >= 0)
          ? '#166534'
          : ((st.indexOf('不符') >= 0 || st.indexOf('未列') >= 0) ? '#b45309' : (st.indexOf('重复') >= 0 ? '#0369a1' : '#475569'));
        const tb = sh.title_block || {};
        const dtype = sh.drawing_type || tb.drawing_type || '-';
        const rev = sh.revision || tb.revision || '-';
        const dt = sh.date || tb.date || '-';
        const vLbl = sh.frame_validity_label || tb.validity_label || '-';
        const vColor = vLbl.indexOf('齐全') >= 0 ? '#166534' : (vLbl.indexOf('缺') >= 0 ? '#b45309' : '#475569');
        const ta = sh.text_accounting || {};
        const physTxt = ta.physical_total_texts != null ? `${ta.physical_total_texts}${ta.block_nested_texts ? ` (块${ta.block_nested_texts})` : ''}` : '-';
        const tblCnt = sh.table_count != null ? sh.table_count : (sh.tables || []).length;
        return `
          <tr>
            <td style="text-align:center;color:#64748b;font-weight:700;font-family:monospace;white-space:nowrap;">${idx + 1}</td>
            <td style="white-space:nowrap;">${escHtml(sh.discipline)}</td>
            <td style="font-family:monospace;font-size:11px;white-space:nowrap;">${escHtml(sh.sheet_id)}</td>
            <td style="white-space:nowrap;"><span style="display:inline-block;padding:1px 5px;border-radius:4px;background:#f1f5f9;color:#0f172a;font-size:10.5px;font-weight:700;">${escHtml(dtype)}</span></td>
            <td style="white-space:nowrap;"><b>${escHtml(sh.sheet_no || '-')}</b></td>
            <td style="font-size:11px;color:#334155;white-space:nowrap;">${escHtml(rev)}</td>
            <td style="font-size:11px;color:#334155;font-family:monospace;white-space:nowrap;">${escHtml(dt)}</td>
            <td style="min-width:140px;">${escHtml(sh.sheet_title || '-')}</td>
            <td style="color:${vColor};font-weight:700;font-size:11px;white-space:nowrap;">${escHtml(vLbl)}</td>
            <td style="font-size:11px;color:#64748b;white-space:nowrap;">${escHtml(sh.frame_size || '-')}</td>
            <td style="color:${stColor};font-weight:700;font-size:11px;white-space:nowrap;">${escHtml(st)}</td>
            <td style="font-size:11px;color:#334155;white-space:nowrap;">${escHtml(physTxt)}</td>
            <td style="font-size:11px;font-weight:700;color:${tblCnt ? '#1d4ed8' : '#94a3b8'};white-space:nowrap;text-align:center;">${tblCnt ? tblCnt + '表' : '-'}</td>
            <td style="font-weight:700;white-space:nowrap;color:${sh.cost_critical_count ? '#0f766e' : '#94a3b8'};">${sh.cost_critical_count || 0}/${sh.clause_count || 0}</td>
            <td style="font-size:11px;color:#64748b;max-width:150px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escHtml(sh.parent_file)}">${escHtml(sh.parent_file)}</td>
          </tr>
        `;
      }).join('') || '<tr><td colspan="15" style="text-align:center;color:#94a3b8;">无匹配图框</td></tr>';
    }

    function renderTablesCards() {
      const box = document.getElementById('dr-l1-tables-container');
      if (!box) return;
      const filtered = allTables.filter((t) => {
        const rel = t.relevance || t.cost_relevance || 'MEASURE_COORD';
        if (STATE.tableFilterRel !== 'ALL' && rel !== STATE.tableFilterRel) return false;
        if (STATE.tableFilterSheet !== 'ALL') {
          const sk = t.sheet_no || t.sheet_id || '';
          if (sk !== STATE.tableFilterSheet) return false;
        }
        return true;
      });
      if (!filtered.length) {
        box.innerHTML = '<div style="padding:20px;text-align:center;color:#94a3b8;font-size:12px;">当前筛选条件下无结构化表格（可切换图号或相关性筛选，或重跑第一层识图提取）</div>';
        return;
      }
      box.innerHTML = filtered.slice(0, 60).map((t, idx) => {
        const rel = t.relevance || t.cost_relevance || 'MEASURE_COORD';
        const relBg = rel === 'COST_CRITICAL' ? '#dcfce7' : (rel === 'MEASURE_COORD' ? '#fef9c3' : '#f1f5f9');
        const relFg = rel === 'COST_CRITICAL' ? '#166534' : (rel === 'MEASURE_COORD' ? '#854d0e' : '#475569');
        const relTxt = t.relevance_label || (rel === 'COST_CRITICAL' ? '计量计价强相关' : (rel === 'MEASURE_COORD' ? '措施/协同' : '设计参考表'));
        const headers = t.headers || [];
        const rows = t.rows || [];
        const previewRows = rows.slice(0, 25);
        return `
          <div style="display:block;flex-shrink:0;margin-bottom:12px;border:1px solid #cbd5e1;border-radius:8px;overflow:hidden;background:#fff;box-shadow:0 1px 2px rgba(15,23,42,0.04);">
            <div style="padding:8px 12px;background:#f8fafc;border-bottom:1px solid #e2e8f0;display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap;">
              <div style="min-width:0;flex:1;">
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;line-height:1.5;">
                  <span style="padding:1px 6px;border-radius:4px;background:#0f172a;color:#fff;font-size:10.5px;font-weight:700;">${escHtml(t.sheet_no || t.sheet_id || '-')}</span>
                  <b style="font-size:12.5px;color:#0f172a;">${escHtml(t.title || t.table_title || `表格 #${idx + 1}`)}</b>
                  <span style="padding:1px 6px;border-radius:999px;font-size:10.5px;font-weight:700;background:${relBg};color:${relFg};">${escHtml(relTxt)}</span>
                  <span style="padding:1px 6px;border-radius:4px;font-size:10.5px;font-weight:700;background:#dbeafe;color:#1e40af;">${escHtml(t.glodon_software || 'GTJ2026')}</span>
                  <span style="font-size:11px;color:#64748b;font-family:monospace;">${rows.length}行×${headers.length}列 · ${escHtml(t.glodon_table_type || t.schema_type || '')}</span>
                </div>
                <div style="font-size:11px;color:#0f766e;margin-top:3px;line-height:1.45;">
                  <b>广联达识别/录入位置：</b>${escHtml(t.glodon_setting_path || '-')}
                </div>
              </div>
            </div>
            <div style="overflow:auto;max-height:300px;">
              <table class="cs-table" style="width:100%;margin:0;font-size:11.5px;border-collapse:collapse;">
                <thead>
                  <tr>
                    <th style="width:34px;text-align:center;background:#f1f5f9;color:#64748b;position:sticky;top:0;z-index:1;">#</th>
                    ${headers.map((h) => `<th style="background:#f1f5f9;white-space:nowrap;position:sticky;top:0;z-index:1;">${escHtml(h)}</th>`).join('')}
                  </tr>
                </thead>
                <tbody>
                  ${previewRows.map((r, ri) => `
                    <tr>
                      <td style="text-align:center;color:#94a3b8;font-size:10.5px;">${ri + 1}</td>
                      ${headers.map((_, ci) => `<td style="white-space:pre-wrap;word-break:break-word;vertical-align:top;max-width:300px;line-height:1.45;">${escHtml((r && r[ci]) || '')}</td>`).join('')}
                    </tr>
                  `).join('')}
                  ${rows.length > previewRows.length ? `<tr><td colspan="${headers.length + 1}" style="text-align:center;color:#64748b;background:#f8fafc;font-size:11px;">仅预览前 ${previewRows.length} 行（共 ${rows.length} 行，全量请看上方 6-Sheet Excel Sheet 3）</td></tr>` : ''}
                </tbody>
              </table>
            </div>
          </div>
        `;
      }).join('');
      if (filtered.length > 60) {
        box.innerHTML += `<div style="text-align:center;font-size:11.5px;color:#64748b;padding:6px;">已展示前 60 张（共 ${filtered.length} 张，完整全量请查看上方 6-Sheet Excel）</div>`;
      }
    }

    function renderClausesRows() {
      const tbody = document.getElementById('dr-l1-clauses-tbody');
      if (!tbody) return;
      const q = (STATE.clauseFilterQuery || '').trim().toLowerCase();
      const filtered = allClauses.filter((c) => {
        if (STATE.clauseFilterRel === 'NEEDS_CONFIRM') {
          if (!c.needs_manual_confirm) return false;
        } else if (STATE.clauseFilterRel !== 'ALL' && c.relevance !== STATE.clauseFilterRel) {
          return false;
        }
        if (STATE.clauseFilterSheet !== 'ALL') {
          const sk = c.sheet_no || c.sheet_id || '';
          if (sk !== STATE.clauseFilterSheet) return false;
        }
        if (q) {
          const sws = c.software_setting || {};
          const hay = `${c.text || ''} ${c.sheet_id || ''} ${c.sheet_no || ''} ${c.sheet_title || ''} ${(c.dimensions || []).join(' ')} ${sws.software || ''} ${sws.location || ''} ${sws.kb_chapter || ''}`.toLowerCase();
          if (hay.indexOf(q) < 0) return false;
        }
        return true;
      });
      const shown = filtered.slice(0, 200);
      const swBadgeStyle = (sw) => {
        const s = String(sw || '');
        if (s.indexOf('GQI') >= 0) return 'background:#e0f2fe;color:#0369a1;border:1px solid #7dd3fc;';
        if (s.indexOf('GDQ') >= 0) return 'background:#fce7f3;color:#9d174d;border:1px solid #f9a8d4;';
        if (s.indexOf('GMA') >= 0) return 'background:#ecfccb;color:#3f6212;border:1px solid #bef264;';
        if (s.indexOf('GCCP') >= 0 || s.indexOf('宏业') >= 0) return 'background:#f3e8ff;color:#6b21a8;border:1px solid #d8b4fe;';
        if (s.indexOf('GTJ') >= 0) return 'background:#dbeafe;color:#1e40af;border:1px solid #93c5fd;';
        return 'background:#f1f5f9;color:#64748b;border:1px solid #cbd5e1;';
      };
      tbody.innerHTML = shown.map((c) => {
        const badgeStyle = c.relevance === 'COST_CRITICAL'
          ? 'background:#dcfce7;color:#166534;'
          : (c.relevance === 'MEASURE_COORD' ? 'background:#fef9c3;color:#854d0e;' : 'background:#f1f5f9;color:#64748b;');
        const dimsHtml = (c.dimensions || []).map((d) => `<span style="display:inline-block;padding:1px 5px;border-radius:4px;background:#e0f2fe;color:#0369a1;font-size:10.5px;margin:0 3px 3px 0;">${escHtml(d)}</span>`).join('');
        const sws = c.software_setting || {};
        const swName = sws.software || '-';
        const swLoc = sws.location || (c.relevance === 'IRRELEVANT' ? '无需计量软件设置' : '-');
        const kbId = sws.kb_chunk_id;
        const kbCh = sws.kb_chapter || '';
        const swCellHtml = swName === '-'
          ? `<span style="color:#94a3b8;font-size:11.5px;">${escHtml(swLoc)}</span>`
          : `
            <div style="margin-bottom:3px;"><span style="display:inline-block;padding:1px 6px;border-radius:4px;font-size:10.5px;font-weight:800;${swBadgeStyle(swName)}">${escHtml(swName)}</span></div>
            <div style="font-size:11.5px;color:#0f172a;line-height:1.45;">${escHtml(swLoc)}</div>
            ${kbId ? `<button type="button" class="dr-kb-chunk-btn" data-kb-id="${kbId}" data-kb-title="${escHtml(kbCh)}" style="margin-top:4px;padding:1px 6px;border-radius:4px;border:1px solid #cbd5e1;background:#f8fafc;color:#0f766e;font-size:10.5px;font-weight:700;cursor:pointer;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;display:inline-block;" title="点击查看广联达官方操作手册原文：${escHtml(kbCh)}">📖 手册：${escHtml(kbCh.replace(/^四、深度使用指南\s*>\s*/, ''))}</button>` : ''}
          `;
        return `
          <tr>
            <td><span style="display:inline-block;padding:2px 6px;border-radius:6px;font-size:11px;font-weight:700;${badgeStyle}">${escHtml(c.relevance_label || c.relevance)}</span></td>
            <td style="font-size:11.5px;"><b>${escHtml(c.sheet_no || c.sheet_id)}</b><div style="color:#64748b;">${escHtml((c.sheet_title || '').slice(0, 20))}</div></td>
            <td style="font-size:12px;line-height:1.55;white-space:pre-wrap;word-break:break-word;">${escHtml(c.text)}</td>
            <td style="font-size:11.5px;line-height:1.45;">${dimsHtml}<div style="color:#475569;">${escHtml(c.action_hint || c.reason || '')}</div></td>
            <td style="font-size:11.5px;line-height:1.45;vertical-align:top;">${swCellHtml}</td>
          </tr>
        `;
      }).join('') || '<tr><td colspan="5" style="text-align:center;color:#94a3b8;">无匹配的说明条款</td></tr>';
      if (filtered.length > shown.length) {
        tbody.innerHTML += `<tr><td colspan="5" style="text-align:center;font-size:11.5px;color:#64748b;background:#f8fafc;">仅展示前 ${shown.length} 条（共命中 ${filtered.length} 条，完整全量请预览或下载上方 6-Sheet Excel）</td></tr>`;
      }
      tbody.querySelectorAll('.dr-kb-chunk-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          openGlodonKbChunkModal(btn.dataset.kbId, btn.dataset.kbTitle || '广联达官方操作手册');
        });
      });
    }

    root.querySelectorAll('[data-dr-disc]').forEach((btn) => {
      btn.addEventListener('click', () => {
        STATE.sheetFilterDisc = btn.dataset.drDisc;
        root.querySelectorAll('[data-dr-disc]').forEach((b) => {
          b.style.background = b.dataset.drDisc === STATE.sheetFilterDisc ? '#0f766e' : '';
          b.style.color = b.dataset.drDisc === STATE.sheetFilterDisc ? '#fff' : '';
        });
        renderSheetsRows();
      });
    });

    root.querySelectorAll('[data-dr-rel]').forEach((btn) => {
      const syncRelStyle = () => {
        root.querySelectorAll('[data-dr-rel]').forEach((b) => {
          const on = b.dataset.drRel === STATE.clauseFilterRel;
          b.style.background = on ? '#0f766e' : '';
          b.style.color = on ? '#fff' : '';
        });
      };
      syncRelStyle();
      btn.addEventListener('click', () => {
        STATE.clauseFilterRel = btn.dataset.drRel;
        syncRelStyle();
        renderClausesRows();
      });
    });

    const sheetSelEl = document.getElementById('dr-clause-sheet-filter');
    if (sheetSelEl) {
      sheetSelEl.addEventListener('change', () => {
        STATE.clauseFilterSheet = sheetSelEl.value || 'ALL';
        renderClausesRows();
      });
    }

    const searchEl = document.getElementById('dr-clause-search');
    if (searchEl) {
      searchEl.addEventListener('input', () => {
        STATE.clauseFilterQuery = searchEl.value || '';
        renderClausesRows();
      });
    }

    const fontKpiCard = document.getElementById('dr-l1-font-kpi-card');
    if (fontKpiCard) {
      fontKpiCard.addEventListener('click', () => {
        const card = document.getElementById('dr-l1-font-audit-card');
        if (card) {
          card.open = true;
          card.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
      });
    }

    root.querySelectorAll('[data-dr-copy]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const text = btn.getAttribute('data-dr-copy') || '';
        if (!text) return;
        let ok = false;
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(text);
            ok = true;
          }
        } catch (_e) {
          ok = false;
        }
        if (!ok) {
          const ta = document.createElement('textarea');
          ta.value = text;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          try { ok = document.execCommand('copy'); } catch (_e2) { ok = false; }
          document.body.removeChild(ta);
        }
        const orig = btn.textContent;
        btn.textContent = ok ? '✅ 已复制' : '复制失败';
        setTimeout(() => { btn.textContent = orig; }, 1400);
      });
    });

    // 人工核验：确定采用 / 回车提交 / 撤销
    const findMvInput = (key) => Array.from(root.querySelectorAll('[data-dr-mv-input]'))
      .find((el) => el.getAttribute('data-dr-mv-input') === key);
    root.querySelectorAll('[data-dr-mv-save]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const key = btn.getAttribute('data-dr-mv-save') || '';
        const input = findMvInput(key);
        const val = ((input && input.value) || '').trim();
        if (!val) {
          window.alert('请先填入在原图上核实到的实际内容，再点「确定采用」。');
          if (input) input.focus();
          return;
        }
        const orig = btn.textContent;
        btn.textContent = '保存中…';
        btn.disabled = true;
        await saveManualVerify(key, val, '');
        if (btn.isConnected) {
          btn.textContent = orig;
          btn.disabled = false;
        }
      });
    });
    root.querySelectorAll('[data-dr-mv-input]').forEach((input) => {
      input.addEventListener('keydown', (ev) => {
        if (ev.key !== 'Enter') return;
        ev.preventDefault();
        const key = input.getAttribute('data-dr-mv-input') || '';
        const btn = Array.from(root.querySelectorAll('[data-dr-mv-save]'))
          .find((b) => b.getAttribute('data-dr-mv-save') === key);
        if (btn) btn.click();
      });
    });
    root.querySelectorAll('[data-dr-mv-cancel]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const key = btn.getAttribute('data-dr-mv-cancel') || '';
        if (!window.confirm('撤销该条人工核验，恢复为「需核对原图」状态？')) return;
        await saveManualVerify(key, '', '');
      });
    });

    root.querySelectorAll('[data-dr-trel]').forEach((btn) => {
      const syncTRel = () => {
        root.querySelectorAll('[data-dr-trel]').forEach((b) => {
          const on = b.dataset.drTrel === STATE.tableFilterRel;
          b.style.background = on ? '#1d4ed8' : '';
          b.style.color = on ? '#fff' : '';
        });
      };
      syncTRel();
      btn.addEventListener('click', () => {
        STATE.tableFilterRel = btn.dataset.drTrel;
        syncTRel();
        renderTablesCards();
      });
    });

    const tblSheetSelEl = document.getElementById('dr-table-sheet-filter');
    if (tblSheetSelEl) {
      tblSheetSelEl.addEventListener('change', () => {
        STATE.tableFilterSheet = tblSheetSelEl.value || 'ALL';
        renderTablesCards();
      });
    }

    renderSheetsRows();
    renderTablesCards();
    renderClausesRows();
  }

  function renderLayer2(l2, artifacts) {
    const root = document.getElementById('dr-pane-layer2');
    if (!root) return;
    if (!l2) {
      root.innerHTML = `<div class="cs-card" style="text-align:center;padding:28px;color:#64748b;">当前任务尚未生成第二层识图结果，可点击上方【仅跑第二层】或【一键全跑（两层+照妖镜）】。</div>`;
      return;
    }

    const s = l2.summary || {};
    const sp = l2.gtj_s2_design_specs || {};
    const checks = l2.cross_frame_checks || [];
    const cvMatrix = l2.cross_validation_matrix || [];
    const comp = l2.merged_gtj_components || {};
    const frames = l2.frames || [];
    const l2Art = artifacts.layer2 || {};
    const overlays = artifacts.layer2_overlays || [];

    const cush = sp.cushion_spec || {};
    const hs = sp.high_strength_rebar || {};
    const fn = comp.foundation || {};
    const col = comp.columns || {};
    const wall = comp.walls || {};
    const bm = comp.beams || {};
    const sl = comp.slabs || {};
    const dw = comp.doors_windows || {};
    const ramps = comp.ramps || [];
    const evM = comp.elevations_and_stories || {};
    const daM = comp.details_and_arch || {};
    const bfb = l2.building_floor_breakdown || {};
    const bfbGroups = bfb.groups || [];
    const stairsM = daM.stairs || {};
    const sumpM = daM.sump_pits || {};
    const capDetlM = daM.pile_cap_details || {};
    const roomsM = daM.arch_rooms || {};
    const nodeTags = daM.node_detail_tags || {};
    const l3T = comp.l3_topology || {};
    const l3Col = l3T.column_instances || {};
    const l3Beam = l3T.beam_instances || {};
    const l3Wall = l3T.wall_net || {};
    const l3Slab = l3T.slab_exact_panels || {};
    const l3Room = l3T.arch_room_polygons || {};
    const l3Fndn = l3T.foundation_deep || {};
    const l3Dim = l3T.section_detail_dims || {};

    const concProj = sp.concrete_grades_project || sp.concrete_grades_mentioned || [];
    const concRef = sp.concrete_grades_reference_tables || [];
    const relElev = sp.relative_elevation_range_m || sp.elevation_range_m || [];
    const absElev = sp.absolute_elevation_range_m || [];
    const elevStr = [
      relElev.length ? `相对 ${relElev.join(' ~ ')}m` : '',
      absElev.length ? `绝对高程 ${absElev.join(' ~ ')}m` : '',
    ].filter(Boolean).join(' | ') || '-';

    const s2Items = [
      ['抗震烈度 / 抗震等级', `${sp.seismic_intensity || '未检出'} / ${sp.seismic_grade || '未检出'}`],
      ['平法图集', (sp.flat_method_atlases || []).join('、') || '未检出'],
      ['高强/特殊钢筋体系', hs.grade ? `${hs.grade} (${hs.standard || '-'})` : '常规 HRB400 / HPB300'],
      ['机械连接起点直径', sp.mech_splice_min_dia_mm ? `d ≥ ${sp.mech_splice_min_dia_mm} mm` : '未检出'],
      ['本工程实配砼标号 / 抗渗', `${concProj.join(', ') || '-'} | 抗渗: ${(sp.waterproof_grades || []).join(', ') || '-'}${concRef.length ? ` (规范/锚固表另含: ${concRef.join(',')})` : ''}`],
      ['基础垫层规格', cush.thickness_mm ? `${cush.thickness_mm}mm ${cush.concrete_grade || ''} 每边宽出 ${cush.extend_mm || '-'}mm` : '未检出'],
      ['未注明默认板厚', sp.default_slab_thickness_mm ? `h = ${sp.default_slab_thickness_mm} mm` : '未检出'],
      ['保护层 / 标高体系', `保护层 ${(sp.cover_thickness_mm_mentions || []).join(', ') || '-'} mm | ${elevStr}`],
    ];

    const cvFailCount = cvMatrix.filter((r) => r.status === 'FAIL').length;
    const cvWarnCount = cvMatrix.filter((r) => r.status === 'WARN').length;
    const cvHasIssue = cvFailCount > 0 || cvWarnCount > 0;

    // 异常自动展开判定：无问题默认收起，有 FAIL/WARN 或照妖镜待复核自动展开
    const l2FailCount = (s.cross_checks_fail || 0) || checks.filter((c) => c.status === 'FAIL').length;
    const l2WarnCount = (s.cross_checks_warn || 0) || checks.filter((c) => c.status === 'WARN').length;
    const l2ChecksHasIssue = l2FailCount > 0 || l2WarnCount > 0 || checks.some((c) => c.status !== 'PASS');
    const l2OvPendingCount = overlays.filter((ov) => !ov.math_verified).length;
    const l2OvHasIssue = l2OvPendingCount > 0;
    const l2IssuePill = (color, text) => {
      const th = color === 'red' ? ['#fee2e2', '#991b1b'] : (color === 'green' ? ['#dcfce7', '#166534'] : ['#fef3c7', '#92400e']);
      return `<span style="display:inline-block;margin-left:6px;padding:1px 7px;border-radius:999px;font-size:11px;font-weight:700;background:${th[0]};color:${th[1]};">${escHtml(text)}</span>`;
    };

    const physFloors = s.physical_floors_count != null ? s.physical_floors_count : (s.building_floor_groups || 0);
    const expStories = s.expanded_stories_count != null ? s.expanded_stories_count : physFloors;
    const auxGroups = s.aux_sheet_groups_count != null ? s.aux_sheet_groups_count : 0;
    const isArchWall = Boolean(s.walls_is_arch_infill);
    const colsExpanded = s.columns_expanded_total != null
      ? s.columns_expanded_total
      : (s.columns_total_expanded != null ? s.columns_total_expanded : (s.columns_max_count || 0));
    const wallTotalM = isArchWall
      ? (s.arch_walls_total_m != null ? s.arch_walls_total_m : (s.walls_centerline_m || 0))
      : (s.shear_walls_total_m != null ? s.shear_walls_total_m : (s.walls_centerline_m || 0));
    const wallMaxFloorM = isArchWall
      ? (s.arch_walls_max_floor_m != null ? s.arch_walls_max_floor_m : (s.walls_centerline_m || 0))
      : (s.walls_centerline_m || 0);
    const beamTotalM = s.beams_total_length_m != null && s.beams_total_length_m > 0 ? s.beams_total_length_m : (s.beams_centerline_m || 0);
    const beamMaxFloorM = s.beams_max_floor_length_m != null && s.beams_max_floor_length_m > 0 ? s.beams_max_floor_length_m : (s.beams_centerline_m || 0);
    const slabTotalM2 = s.slabs_total_enclosed_net_m2 != null && s.slabs_total_enclosed_net_m2 > 0 ? s.slabs_total_enclosed_net_m2 : (s.slabs_est_net_area_m2 || 0);
    const slabMaxFloorM2 = s.slabs_max_floor_enclosed_net_m2 != null && s.slabs_max_floor_enclosed_net_m2 > 0
      ? s.slabs_max_floor_enclosed_net_m2
      : (s.l3_slab_exact_net_area_m2 || s.slabs_est_net_area_m2 || 0);
    const gatePassTotal = Number(s.cross_checks_pass || 0) + Number(s.cross_val_pass || 0);
    const gateWarnTotal = Number(s.cross_checks_warn || 0) + Number(s.cross_val_warn || 0);
    const gateFailTotal = Number(s.cross_checks_fail || 0) + Number(s.cross_val_fail || 0);
    const physFails = (l2.physical_constraint_assertions || []).filter((a) => a.status === 'FAIL');
    const physFailBanner = physFails.length ? `
      <div class="cs-card" style="padding:11px 14px;margin-bottom:12px;border:1.5px solid #fca5a5;background:#fef2f2;">
        <div style="font-size:13px;font-weight:800;color:#991b1b;margin-bottom:4px;">
          🚨 防线 6 物理约束硬门禁阻断（${physFails.length} 项 FAIL，已禁止直接标 READY / 直接出量）
        </div>
        <ul style="margin:4px 0 0 18px;padding:0;font-size:12px;color:#7f1d1d;line-height:1.7;">
          ${physFails.map((a) => `<li><b>${escHtml(a.item)}</b>：${escHtml(a.detail)}</li>`).join('')}
        </ul>
      </div>` : '';

    root.innerHTML = `
      ${physFailBanner}
      <!-- L2 KPI Cards (Dual-Scope: 全楼累计 vs 单层最大/围合) -->
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px;margin-bottom:12px;">
        <div class="cs-card" style="padding:12px;">
          <div style="font-size:11.5px;color:#64748b;">单体分层 / 物理楼层（已剥离辅助图组）</div>
          <div style="font-size:19px;font-weight:800;color:#0f172a;margin-top:4px;">${s.monomers_count || 1} 单体 · ${physFloors} 物理层（展开 ${expStories} 层）</div>
          <div style="font-size:11px;color:#475569;margin-top:3px;">辅助组 ${auxGroups} 个 · 代表 ${s.spatial_3d_total || 0} / 按层展开 ${s.spatial_3d_expanded_total || s.spatial_3d_total || 0} 构件</div>
        </div>
        <div class="cs-card" style="padding:12px;">
          <div style="font-size:11.5px;color:#64748b;">竖向构件（柱 / ${isArchWall ? '建筑砌体墙' : '剪力墙'} · 双口径）</div>
          <div style="font-size:19px;font-weight:800;color:#0f766e;margin-top:4px;">全楼 ${colsExpanded} 柱 · ${wallTotalM}m ${isArchWall ? '砌体墙' : '剪力墙'}</div>
          <div style="font-size:11px;color:#475569;margin-top:3px;">单层最大 ${s.columns_max_count || 0} 柱 / ${wallMaxFloorM}m · 结构剪力墙 ${s.shear_walls_total_m || 0}m</div>
        </div>
        <div class="cs-card" style="padding:12px;">
          <div style="font-size:11.5px;color:#64748b;">水平构件（全楼累计 / 单层围合净板）</div>
          <div style="font-size:19px;font-weight:800;color:#1d4ed8;margin-top:4px;">全楼 ${beamTotalM}m 梁 · ${slabTotalM2}m² 板</div>
          <div style="font-size:11px;color:#475569;margin-top:3px;">单层最大 ${beamMaxFloorM}m 梁 / 围合净板 ${slabMaxFloorM2}m² · 集中 ${s.beams_concentrated || 0}/原位 ${s.beams_insitu_total || 0}</div>
        </div>
        <div class="cs-card" style="padding:12px;">
          <div style="font-size:11.5px;color:#64748b;">跨图+L1↔L2门禁 & 红绿照妖镜</div>
          <div style="font-size:18px;font-weight:800;color:#0f172a;margin-top:4px;">
            <span style="color:#166534;">${gatePassTotal} PASS</span> ·
            <span style="color:#b45309;">${gateWarnTotal} WARN</span> ·
            <span style="color:#dc2626;">${gateFailTotal} FAIL</span>
          </div>
          <div style="font-size:11px;color:#475569;margin-top:3px;">${overlays.length} 照妖镜 · 交叉差集 ${s.cross_val_warn || 0} 告警 · 标高 ${s.story_levels_detected || 0} / 梯${s.stairs_unique_ids || 0}</div>
        </div>
      </div>

      <!-- 下载与交付 -->
      <div class="cs-card" style="padding:10px 14px;margin-bottom:12px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
        <div style="font-size:12.5px;font-weight:700;color:#0f172a;">📦 第二层识图成果文件（直接对齐 GTJ2026 S2 设参 & 逐构件复核标尺）</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          ${l2Art.xlsx ? renderXlsxActionButtons(l2Art.xlsx, '👁️ 预览 9-Sheet 广联达构件表', '#1d4ed8', '⬇️ 下载 Excel') : ''}
          ${l2Art.json ? `<a class="cs-quick-btn" target="_blank" rel="noopener" style="text-decoration:none;" href="${escHtml(withToken(l2Art.json.url))}">📄 查看 JSON 原始数据 (${l2Art.json.size_kb}KB)</a>` : ''}
        </div>
      </div>

      <!-- GTJ S2 设参（全宽） -->
      <div class="cs-card" style="padding:12px;margin-bottom:12px;">
        <div style="font-size:13px;font-weight:800;color:#0f172a;margin-bottom:8px;">⚙️ GTJ2026 S2 工程设置关键参数（从原图独立提取）</div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:8px;">
          ${s2Items.map(([k, v]) => `
            <div style="padding:8px 10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
              <div style="font-size:11px;color:#64748b;">${escHtml(k)}</div>
              <div style="font-size:12.5px;font-weight:700;color:#0f172a;margin-top:2px;word-break:break-word;">${escHtml(v)}</div>
            </div>
          `).join('')}
        </div>
        ${sp.elevation_mixed_warning ? `
          <div style="margin-top:8px;padding:7px 10px;border-radius:6px;background:#fffbeb;border:1px solid #f59e0b;font-size:11.5px;color:#92400e;font-weight:600;">
            ⚠️ ${escHtml(sp.elevation_mixed_warning)}
          </div>
        ` : ''}
      </div>

      <!-- L1 ↔ L1附表 ↔ L2设参 三向交叉验证矩阵 -->
      ${cvMatrix.length ? `
        <details class="cs-card" ${cvHasIssue ? 'open' : ''} style="padding:10px 14px;margin-bottom:12px;${cvHasIssue ? `border-left:4px solid ${cvFailCount > 0 ? '#dc2626' : '#d97706'};` : ''}">
          <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
            <span>🔀 L1 正文 ↔ L1 附表 ↔ L2 设参 · 三向交叉验证矩阵（<span style="color:#166534;">${cvMatrix.filter((r) => r.status === 'PASS').length} PASS</span> · <span style="color:#b45309;">${cvWarnCount} WARN</span> · <span style="color:#dc2626;">${cvFailCount} FAIL</span>）${cvHasIssue ? l2IssuePill(cvFailCount > 0 ? 'red' : 'amber', cvFailCount > 0 ? `🚨 ${cvFailCount} 冲突` : `⚠️ ${cvWarnCount} 需核对`) : ''}</span>
            <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
          </summary>
          <div class="cs-table-wrap" style="max-height:340px;overflow:auto;margin-top:10px;">
            <table class="cs-table" style="font-size:11.5px;">
              <thead><tr><th style="width:155px;">核对参数</th><th style="width:70px;">结论</th><th>L1 说明正文</th><th>L1 结构化附表</th><th>L2 设参 / 几何</th><th>交叉结论与 GTJ 目标</th></tr></thead>
              <tbody>
                ${cvMatrix.map((cv) => `
                  <tr>
                    <td><b>${escHtml(cv.param)}</b></td>
                    <td>${statusBadge(cv.status)}</td>
                    <td style="word-break:break-word;">${escHtml(cv.l1_prose || '-')}</td>
                    <td style="word-break:break-word;">${escHtml(cv.l1_table || '-')}</td>
                    <td style="word-break:break-word;">${escHtml(cv.l2_spec || '-')}</td>
                    <td style="line-height:1.45;">
                      <div>${escHtml(cv.verdict || '')}</div>
                      <div style="font-size:10.5px;color:#0f766e;margin-top:2px;">🎯 ${escHtml(cv.gtj_target || '')}</div>
                    </td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </details>
      ` : ''}

      <!-- 防线 6：本地离线 OCR 视觉异源交叉验证（DXF 矢量 ↔ PDF 视觉像素） -->
      ${(() => {
        const ocv = l2.ocr_cross_validation || null;
        if (!ocv || ocv.status === 'SKIPPED') return '';
        const oChecks = ocv.checks || [];
        const oPdfs = ocv.checked_pdfs || [];
        const oWarn = Number(ocv.warn_count || 0);
        const oPass = Number(ocv.pass_count || 0);
        if (ocv.status === 'NO_PDF') {
          return `
            <div class="cs-card" style="padding:10px 14px;margin-bottom:12px;border-left:4px solid #0284c7;background:#f0f9ff;font-size:12px;color:#0c4a6e;">
              <b>👁️ 防线6 · 本地 OCR 视觉异源交叉验证：</b>${escHtml(ocv.reason || '点击顶部【📄 按图框转存 PDF】后重跑第二层即可启用四源交叉验证。')}
            </div>
          `;
        }
        return `
          <details class="cs-card" open style="padding:10px 14px;margin-bottom:12px;border-left:4px solid ${oWarn > 0 ? '#d97706' : '#0284c7'};">
            <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
              <span>👁️ 防线6 · 本地离线 OCR 视觉异源交叉验证（DXF 矢量 ↔ PDF 像素：<b>${oPass} PASS</b> · <b>${oWarn} WARN</b> · 抽核 ${oPdfs.length} 份 PDF · 识别 ${ocv.ocr_lines_total || 0} 行 · 均置信 ${ocv.avg_confidence || '-'} · 耗时 ${ocv.elapsed_s || '-'}s）</span>
              <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
            </summary>
            <div style="font-size:11.5px;color:#475569;margin-top:6px;">
              引擎：<code>${escHtml(ocv.engine || 'RapidOCR')}</code> · 抽核文件：${escHtml(oPdfs.map((x) => `${x.file}(${x.lines}行/${x.avg_conf})`).join('、') || '-')}
            </div>
            <div class="cs-table-wrap" style="max-height:280px;overflow:auto;margin-top:8px;">
              <table class="cs-table" style="font-size:11.5px;">
                <thead><tr><th style="width:210px;">交叉复核项</th><th style="width:72px;">结论</th><th style="width:220px;">DXF 矢量提取</th><th style="width:240px;">PDF 视觉 OCR 实测</th><th>异源对账结论</th></tr></thead>
                <tbody>
                  ${oChecks.map((ck) => `
                    <tr>
                      <td><b>${escHtml(ck.param)}</b></td>
                      <td>${statusBadge(ck.status)}</td>
                      <td style="word-break:break-word;">${escHtml(ck.dxf_value || '-')}</td>
                      <td style="word-break:break-word;color:#0369a1;font-weight:600;">${escHtml(ck.ocr_value || '-')}</td>
                      <td style="line-height:1.45;">${escHtml(ck.verdict || '')}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
            ${(() => {
              const uRevs = ocv.uncertain_reviews || [];
              if (!uRevs.length) return '';
              return `
                <div style="margin-top:10px;padding:8px 10px;border-radius:8px;background:#f8fafc;border:1px solid #cbd5e1;">
                  <div style="font-size:12px;font-weight:800;color:#0f172a;margin-bottom:6px;">🔍 不确定内容按需 OCR 视觉复判（共 ${uRevs.length} 项）</div>
                  <div style="display:flex;flex-direction:column;gap:5px;font-size:11.5px;">
                    ${uRevs.map((ur) => `
                      <div style="padding:6px 8px;border-radius:6px;background:#fff;border:1px solid ${ur.status === 'RESOLVED_BY_OCR' ? '#bbf7d0' : '#fde68a'};">
                        <span style="font-weight:700;color:${ur.status === 'RESOLVED_BY_OCR' ? '#166534' : '#92400e'};">[${escHtml(ur.kind)} · ${escHtml(ur.target)}]</span>
                        <span style="color:#0f172a;margin-left:6px;">${escHtml(ur.verdict)}</span>
                        <div style="color:#64748b;font-size:11px;margin-top:2px;">📄 ${escHtml(ur.pdf_file || '-')} · OCR 原文：<code>${escHtml(ur.ocr_evidence || '-')}</code></div>
                      </div>
                    `).join('')}
                  </div>
                </div>
              `;
            })()}
          </details>
        `;
      })()}

      <!-- 防线4 构件几何守恒与跨图一致性硬门禁（无问题默认收起，有 WARN/FAIL 自动展开） -->
      <details class="cs-card" ${l2ChecksHasIssue ? 'open' : ''} style="padding:10px 14px;margin-bottom:12px;${l2ChecksHasIssue ? `border-left:4px solid ${l2FailCount > 0 ? '#dc2626' : '#d97706'};` : ''}">
        <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
          <span>🛡️ 防线4 · 构件几何守恒与跨图一致性硬门禁（<span style="color:#166534;">${s.cross_checks_pass || 0} PASS</span> · <span style="color:#b45309;">${s.cross_checks_warn || 0} WARN</span> · <span style="color:#dc2626;">${s.cross_checks_fail || 0} FAIL</span>）${l2ChecksHasIssue ? l2IssuePill(l2FailCount > 0 ? 'red' : 'amber', `⚠️ ${l2FailCount > 0 ? l2FailCount + ' FAIL' : l2WarnCount + ' WARN'} · 已自动展开`) : ''}</span>
          <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
        </summary>
        <div class="cs-table-wrap" style="max-height:320px;overflow:auto;margin-top:10px;">
          <table class="cs-table">
            <thead><tr><th>校验项</th><th>结论</th><th>实测详情</th><th>GTJ 复核动作</th></tr></thead>
            <tbody>
              ${checks.map((c) => {
                const rawCat = String(c.category || '');
                const normCat = rawCat === '防线4·字库编码' ? '防线3·字库编码' : (rawCat === '防线1·实体守恒' ? '防线4·几何守恒' : rawCat);
                return `
                <tr>
                  <td style="font-size:12px;"><b>${escHtml(c.item)}</b><div style="font-size:10.5px;color:#64748b;">${escHtml(normCat)}</div></td>
                  <td>${statusBadge(c.status)}</td>
                  <td style="font-size:11.5px;line-height:1.45;">${escHtml(c.detail)}</td>
                  <td style="font-size:11.5px;color:#475569;line-height:1.45;">${escHtml(c.gtj_action)}</td>
                </tr>
              `;
              }).join('') || '<tr><td colspan="4" style="text-align:center;color:#94a3b8;">无校验项</td></tr>'}
            </tbody>
          </table>
        </div>
      </details>

      <!-- 防线5 红绿叠加验证图画廊（照妖镜 · 无问题默认收起，有待复核自动展开） -->
      <details class="cs-card" ${l2OvHasIssue ? 'open' : ''} style="padding:10px 14px;margin-bottom:12px;${l2OvHasIssue ? 'border-left:4px solid #d97706;' : ''}">
        <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
          <span>🔎 防线5 · 红绿叠加验证图（“照妖镜” · 共 ${overlays.length} 张 · 守恒闭合 ${overlays.filter((ov) => ov.math_verified).length}/${overlays.length}）${l2OvHasIssue ? l2IssuePill('amber', `⚠️ ${l2OvPendingCount} 张待复核 · 已自动展开`) : ''}</span>
          <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
        </summary>
        <div style="margin-top:10px;">
          <div style="font-size:11.5px;color:#64748b;margin-bottom:8px;">图例：灰色=原始 CAD 底图 · 绿色=已识别入账构件 · 红色=未识别/未配对残差（点击任意图片全屏高清放大）</div>
          ${overlays.length ? `
            <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:12px;">
              ${overlays.map((ov, idx) => {
                const colInfo = ov.col_rate_pct != null ? `柱 ${ov.col_recognized} (${ov.col_rate_pct}%, 残差${ov.col_residual})` : '';
                const wallInfo = ov.wall_length_cov_pct != null ? `墙覆盖 ${ov.wall_length_cov_pct}% (${ov.wall_paired_segs}段)` : '';
                const fndnInfo = ov.fndn_recognized ? `基础 ${ov.fndn_recognized} (残差${ov.fndn_residual})` : '';
                const metrics = [colInfo, wallInfo, fndnInfo].filter(Boolean).join(' · ');
                return `
                  <div class="dr-l2-ov-card" data-dr-l2ov="${idx}" style="cursor:pointer;border:1px solid #cbd5e1;border-radius:10px;overflow:hidden;background:#fff;box-shadow:0 1px 4px rgba(15,23,42,0.06);">
                    <div style="position:relative;background:#0f172a;">
                      <img src="${escHtml(withToken(ov.url))}" alt="${escHtml(ov.name)}" style="width:100%;height:190px;object-fit:contain;background:#fff;display:block;" loading="lazy" />
                      <span style="position:absolute;top:6px;right:6px;padding:2px 7px;border-radius:999px;font-size:10.5px;font-weight:700;background:${ov.math_verified ? 'rgba(22,101,52,0.9)' : 'rgba(180,83,9,0.9)'};color:#fff;">${ov.math_verified ? '守恒闭合 ✓' : '待复核'}</span>
                    </div>
                    <div style="padding:8px 10px;border-top:1px solid #e2e8f0;">
                      <div style="font-size:12px;font-weight:800;color:#0f172a;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escHtml(ov.sheet_id || ov.name)}">${escHtml(ov.sheet_id || ov.name)}</div>
                      <div style="font-size:11.5px;color:#475569;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin-top:2px;">${escHtml(ov.sheet_title || '')}</div>
                      ${metrics ? `<div style="font-size:11px;color:#0f766e;font-weight:600;margin-top:4px;">${escHtml(metrics)}</div>` : ''}
                    </div>
                  </div>
                `;
              }).join('')}
            </div>
          ` : '<div style="font-size:12px;color:#64748b;padding:12px;">当前图纸包未生成结构几何红绿叠加图。</div>'}
        </div>
      </details>

      <!-- 广联达三维构件参数汇总 -->
      <div class="cs-card" style="padding:12px;margin-bottom:12px;">
        <div style="font-size:13px;font-weight:800;color:#0f172a;margin-bottom:8px;">🧱 工程级广联达三维构件参数汇总</div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;font-size:12px;">
          <div style="padding:10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
            <div style="font-weight:800;color:#0f172a;margin-bottom:4px;">🏗️ 基础与地下构件</div>
            <div>桩基：<b>${fn.piles_count || 0}</b> 根 · 承台：<b>${fn.pile_caps_count || 0}</b> 个 · 独基：<b>${fn.isolated_fd_count || 0}</b> 个</div>
            <div>独基大样表：<b>${fn.schedule_defined_count || 0}</b> 种 · 承台大样：<b>${capDetlM.count || 0}</b> 种 · 后浇带：<b>${fn.hjd_center_length_m || 0}</b> m</div>
            <div>坡道图框：<b>${ramps.length}</b> 个 · 集水坑：<b>${sumpM.count || 0}</b> 处</div>
          </div>
          <div style="padding:10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
            <div style="font-weight:800;color:#0f172a;margin-bottom:4px;">🏛️ 柱与剪力墙</div>
            <div>单层最大柱数：<b>${col.max_geometry_count || 0}</b> 根（圆 <b>${col.circular_count || 0}</b> · 异形 <b>${col.irregular_count || 0}</b> · 4线 <b>${col.line_formed_count || 0}</b>）</div>
            <div>墙中心线总长：<b>${wall.centerline_total_length_m || 0}</b> m（${wall.paired_segments || 0} 段 · 弧墙 <b>${wall.arc_length_m || 0}</b> m）</div>
            <div style="color:#475569;margin-top:2px;">常见墙厚(mm)：${escHtml(Object.entries(wall.thickness_dist_mm || {}).slice(0, 5).map(([k, v]) => `${k}(${v})`).join(', ') || '-')}</div>
          </div>
          <div style="padding:10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
            <div style="font-weight:800;color:#0f172a;margin-bottom:4px;">📏 梁与现浇板</div>
            <div>梁中心线总长：<b>${bm.centerline_total_length_m || 0}</b> m（${bm.paired_segments || 0} 段）· 集中 <b>${bm.concentrated_annotations || 0}</b> / 原位 <b>${(bm.top_insitu_count || 0) + (bm.bottom_insitu_count || 0)}</b></div>
            <div>板估算净面积：<b>${sl.est_net_area_m2 || 0}</b> m² · 板洞 <b>${sl.openings_count || 0}</b> 个（<b>${sl.opening_area_m2 || 0}</b> m²）</div>
            <div>板块围合：<b>${sl.panel_count || 0}</b> 块 / <b>${sl.panel_total_area_m2 || 0}</b> m²（覆盖建筑轮廓 <b>${sl.panel_coverage_pct || 0}%</b> / ${sl.panel_footprint_area_m2 || 0}m²，异形 ${sl.panel_irregular_count || 0} 块，栅格 ${sl.panel_raster_res_mm || '-'}mm）</div>
            <div style="color:#475569;margin-top:2px;">板筋(负/底)：${sl.top_bar_lines || 0}/${sl.bottom_bar_lines || 0} · 板厚：${escHtml(Object.entries(sl.thickness_dist_mm || {}).slice(0, 4).map(([k, v]) => `${k}(${v})`).join(', ') || '-')}</div>
          </div>
          <div style="padding:10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
            <div style="font-weight:800;color:#0f172a;margin-bottom:4px;">📐 剖面层高 · 大样与建筑房间</div>
            <div>剖面标高：<b>${(evM.story_levels_m || []).length}</b> 级${evM.common_story_height_m ? ` · 标准层高 <b>${evM.common_story_height_m}m</b>` : ''}${evM.building_height_m ? ` · 总高 <b>${evM.building_height_m}m</b>` : ''}</div>
            <div>楼梯编号：<b>${stairsM.count || 0}</b> 种 · 门窗：<b>${dw.types_count || 0}</b> 种 · 房间：<b>${roomsM.total_instances || 0}</b> 处（${roomsM.unique_types || 0} 类）</div>
            <div style="color:#475569;margin-top:2px;">节点大样：${escHtml(Object.keys(nodeTags).slice(0, 6).join('、') || '-')}</div>
          </div>
        </div>
      </div>

      <!-- 单体 × 楼层分层构件汇总（直连 GTJ 楼层表） -->
      ${bfbGroups.length ? `
        <details class="cs-card" open style="padding:10px 14px;margin-bottom:12px;">
          <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
            <span>🏢 单体 × 楼层分层构件汇总（${bfb.monomers_count || 0} 个单体 · ${bfb.groups_count || 0} 个楼层/功能组 · 直连 GTJ 楼层表）</span>
            <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
          </summary>
          <div class="cs-table-wrap" style="max-height:300px;overflow:auto;margin-top:10px;">
            <table class="cs-table" style="font-size:11.5px;">
              <thead>
                <tr>
                  <th>单体</th><th>楼层/功能组</th><th>框数</th><th>主轴网</th><th>柱(圆/异/线)</th><th>墙总长(m)</th><th>梁长(m)</th><th>板净面积(m²)</th><th>板洞</th><th>基础(桩/承/独)</th><th>梯/坑/房</th>
                </tr>
              </thead>
              <tbody>
                ${bfbGroups.map((gr) => `
                  <tr>
                    <td><b>${escHtml(gr.monomer)}</b></td>
                    <td><b>${escHtml(gr.floor_group)}</b></td>
                    <td>${gr.frame_count}</td>
                    <td style="font-size:11px;">${escHtml(gr.grid_summary || '-')}</td>
                    <td>${gr.columns_count ? `<b>${gr.columns_count}</b> (${gr.columns_circular || 0}/${gr.columns_irregular || 0}/${gr.columns_line_formed || 0})` : '-'}</td>
                    <td>${gr.walls_centerline_m ? `${gr.walls_centerline_m}${gr.walls_arc_m ? ` (弧${gr.walls_arc_m})` : ''}` : '-'}</td>
                    <td>${gr.beams_centerline_m || '-'}</td>
                    <td>${gr.slabs_est_net_area_m2 || '-'}</td>
                    <td>${gr.slabs_openings ? `${gr.slabs_openings} (${gr.slabs_opening_area_m2 || 0}m²)` : '-'}</td>
                    <td>${(gr.foundation_piles || gr.foundation_pile_caps || gr.foundation_isolated_fd) ? `${gr.foundation_piles}/${gr.foundation_pile_caps}/${gr.foundation_isolated_fd}` : '-'}</td>
                    <td>${(gr.stairs_count || gr.sump_pits_count || gr.arch_rooms_total) ? `梯${gr.stairs_count || 0}/坑${gr.sump_pits_count || 0}/房${gr.arch_rooms_total || 0}` : '-'}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </details>
      ` : ''}

      <!-- 剖面标高、高频大样与建筑房间清单 -->
      ${((evM.story_levels_m || []).length || stairsM.count || sumpM.count || capDetlM.count || roomsM.total_instances) ? `
        <details class="cs-card" style="padding:10px 14px;margin-bottom:12px;">
          <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
            <span>📐 剖面/立面标高 · 高频大样与建筑房间清单（标高 ${(evM.story_levels_m || []).length} 级 · 楼梯 ${stairsM.count || 0} · 集水坑 ${sumpM.count || 0} · 承台大样 ${capDetlM.count || 0} · 房间 ${roomsM.total_instances || 0}）</span>
            <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
          </summary>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;margin-top:10px;font-size:11.5px;">
            <div style="padding:9px 10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
              <div style="font-weight:800;color:#0f172a;margin-bottom:4px;">📊 剖面/立面楼层标高与层高</div>
              <div>标高序列(m)：${escHtml((evM.story_levels_m || []).slice(0, 16).join(', ') || '未检出剖立面')}</div>
              <div>推算层高(m)：${escHtml((evM.story_heights_m || []).slice(0, 14).join(' / ') || '-')}</div>
              <div>总高：<b>${evM.building_height_m != null ? evM.building_height_m + 'm' : '-'}</b> · 地下埋深：<b>${evM.underground_depth_m != null ? evM.underground_depth_m + 'm' : '-'}</b> · 女儿墙：<b>${evM.parapet_height_m != null ? evM.parapet_height_m + 'm' : '-'}</b></div>
            </div>
            <div style="padding:9px 10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
              <div style="font-weight:800;color:#0f172a;margin-bottom:4px;">🪜 楼梯 / 集水坑 / 承台剖面大样</div>
              <div>楼梯编号：${escHtml((stairsM.unique_ids || []).slice(0, 10).join(', ') || '-')}</div>
              <div>集水坑：${escHtml((sumpM.ids || []).slice(0, 8).join(', ') || '-')} ${sumpM.dims_mm && sumpM.dims_mm.length ? `(${escHtml(sumpM.dims_mm.slice(0, 4).join(', '))})` : ''}</div>
              <div>承台剖面大样：${escHtml(Object.keys(capDetlM.by_code || {}).slice(0, 10).join(', ') || '-')}</div>
            </div>
            <div style="padding:9px 10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
              <div style="font-weight:800;color:#0f172a;margin-bottom:4px;">🏠 建筑平面房间清单（GDQ 装饰映射基数）</div>
              <div style="line-height:1.55;">${escHtml(Object.entries(roomsM.top_rooms || {}).slice(0, 16).map(([k, v]) => `${k}(${v})`).join('、') || '（当前为纯结构图包，无建筑房间标注）')}</div>
            </div>
          </div>
        </details>
      ` : ''}

      <!-- 分楼栋 / 独立地下室建模作业包（大型项目自动拆分，支持按单体分别建 GTJ 工程与复核） -->
      ${(() => {
        const pkgs = l2.monomer_modeling_packages || [];
        if (!pkgs.length) return '';
        const bldgCnt = pkgs.filter((p) => p.monomer_kind === 'building').length;
        const bsmtCnt = pkgs.filter((p) => p.monomer_kind === 'basement').length;
        const auxCnt = pkgs.filter((p) => p.monomer_kind === 'auxiliary').length;
        const readyCnt = pkgs.filter((p) => p.modeling_readiness === 'READY').length;
        const kindBadge = (k, cn) => {
          if (k === 'basement') return `<span style="background:#ede9fe;color:#5b21b6;border:1px solid #c4b5fd;padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:700;">🅿️ ${escHtml(cn || '独立地下室')}</span>`;
          if (k === 'auxiliary') return `<span style="background:#f1f5f9;color:#475569;border:1px solid #cbd5e1;padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:700;">🏗️ ${escHtml(cn || '配套单体')}</span>`;
          return `<span style="background:#e0f2fe;color:#075985;border:1px solid #7dd3fc;padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:700;">🏢 ${escHtml(cn || '主楼单体')}</span>`;
        };
        const readyBadge = (st) => {
          if (st === 'READY') return '<span style="background:#dcfce7;color:#166534;border:1px solid #86efac;padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:800;">🟢 READY 可建 GTJ</span>';
          if (st === 'PARTIAL_REVIEW') return '<span style="background:#fef3c7;color:#92400e;border:1px solid #fcd34d;padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:800;">🟡 需抽审后建</span>';
          return '<span style="background:#fee2e2;color:#991b1b;border:1px solid #fca5a5;padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:800;">🔴 缺标准轴网</span>';
        };
        const runIdEnc = encodeURIComponent(String((STATE.activeDetail && STATE.activeDetail.run && STATE.activeDetail.run.run_id) || STATE.activeRunId || ''));
        return `
        <details class="cs-card" open style="padding:12px 14px;margin-bottom:12px;border-left:4px solid #0d9488;">
          <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
            <span>🏗️ 分楼栋 / 独立地下室建模作业包（自动拆出 <b>${pkgs.length}</b> 个独立单体：主楼 <b>${bldgCnt}</b> · 地下室 <b>${bsmtCnt}</b> · 配套 <b>${auxCnt}</b> · 已就绪 <b>${readyCnt}/${pkgs.length}</b>）</span>
            <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
          </summary>
          <div style="font-size:11.5px;color:#475569;margin-top:6px;">
            公共/通用设计总说明参数已自动广播继承至下方各单体；每个单体具备独立公共轴网基准点、从底到顶楼层标高表与独立三维复核答案卡，可直接分别新建 GTJ2026 工程。
          </div>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:10px;margin-top:10px;font-size:11.5px;">
            ${pkgs.map((p) => {
              const g = p.standard_grid || {};
              const cs = p.components_summary || {};
              const cd = cs.confidence_dist || {};
              const cat = cs.by_category || {};
              const bp = g.benchmark_point || null;
              const stories = (p.story_table || []).filter((s) => Number(s.components_count || 0) > 0);
              const catText = ['柱', '梁', '剪力墙', '建筑墙', '板', '基础', '房间']
                .filter((k) => Number(cat[k] || 0) > 0)
                .map((k) => `${k} ${cat[k]}`)
                .join(' · ') || '暂无空间构件';
              const dlUrl = `/api/drawing_reader/runs/${runIdEnc}/monomer_package?monomer=${encodeURIComponent(String(p.monomer || ''))}`;
              return `
                <div style="padding:10px 12px;border-radius:9px;background:#f8fafc;border:1px solid #cbd5e1;display:flex;flex-direction:column;gap:6px;">
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;">
                    <div style="display:flex;align-items:center;gap:6px;">
                      <span style="font-size:13.5px;font-weight:800;color:#0f172a;">${escHtml(p.monomer)}</span>
                      ${kindBadge(p.monomer_kind, p.monomer_kind_cn)}
                    </div>
                    ${readyBadge(p.modeling_readiness)}
                  </div>
                  <div style="font-size:11px;color:#475569;">GTJ 独立工程名：<code>${escHtml(p.gtj_project_title || p.monomer)}</code></div>
                  <div style="padding:6px 8px;border-radius:6px;background:#eff6ff;border:1px solid #dbeafe;">
                    <div>🧭 公共基准(0,0)：<b>${escHtml(g.origin_axes || '-')}</b>${bp ? `（覆盖 ${bp.covered_grid_frames}/${bp.total_grid_frames} 框 · ${g.std_intersections_count || 0} 交点）` : ''}</div>
                    <div>平面精配：<b>${g.frames_exact_aligned || 0}/${g.frames_total || 0}</b> · 告警 <b>${g.frames_warn || 0}</b></div>
                  </div>
                  <div>
                    <div style="color:#334155;">📦 三维锚点 <b>${cs.total || 0}</b>（HIGH <b style="color:#166534;">${cd.HIGH || 0}</b>/${cs.high_pct || 0}% · MED <b style="color:#92400e;">${cd.MEDIUM || 0}</b> · REV <b style="color:#991b1b;">${cd.REVIEW || 0}</b>）</div>
                    <div style="color:#475569;font-size:11px;margin-top:2px;">${escHtml(catText)}</div>
                    <div style="color:#475569;font-size:11px;margin-top:2px;">砼标号 <b>${cs.concrete_grade_filled || 0}</b> · 平法配筋 <b>${cs.rebar_spec_filled || 0}</b> · Z标高 <b>${cs.z_filled || 0}</b></div>
                  </div>
                  ${stories.length ? `
                    <div style="display:flex;flex-wrap:wrap;gap:4px;">
                      ${stories.slice(0, 12).map((st) => `<span style="background:#ffffff;border:1px solid #e2e8f0;padding:1px 6px;border-radius:4px;font-size:10.5px;color:#334155;">${escHtml(st.floor_group)}${st.z_bottom_m != null && st.z_top_m != null ? ` (${st.z_bottom_m}~${st.z_top_m}m)` : ''}</span>`).join('')}
                    </div>
                  ` : ''}
                  <div style="display:flex;justify-content:flex-end;margin-top:auto;padding-top:4px;">
                    <a href="${dlUrl}" download style="text-decoration:none;background:#0f766e;color:#ffffff;padding:4px 10px;border-radius:6px;font-size:11px;font-weight:700;">⬇️ 下载本单体建模包 JSON</a>
                  </div>
                </div>
              `;
            }).join('')}
          </div>
        </details>
        `;
      })()}

      <!-- 标准三维空间构件锚点库（GTJ 复核答案卡：全楼统一 X/Y/Z 坐标 + 跨图去重 + 三档置信度） -->
      ${(() => {
        const s3d = l2.spatial_3d_registry || {};
        const s3sum = s3d.summary || {};
        const total3d = Number(s3sum.unique_3d_components_total || 0);
        if (!total3d) return '';
        const conf = s3sum.confidence_dist || {};
        const aligns = s3d.monomer_alignments || [];
        const flRows = s3d.floor_summary || [];
        const samples = s3d.components_sample || [];
        const confPill = (cf) => {
          if (cf === 'HIGH') return '<span style="background:#dcfce7;color:#166534;border:1px solid #86efac;padding:1px 6px;border-radius:4px;font-weight:700;font-size:10.5px;">HIGH 高置信</span>';
          if (cf === 'MEDIUM') return '<span style="background:#fef3c7;color:#92400e;border:1px solid #fcd34d;padding:1px 6px;border-radius:4px;font-weight:700;font-size:10.5px;">MEDIUM 抽查</span>';
          return '<span style="background:#fee2e2;color:#991b1b;border:1px solid #fca5a5;padding:1px 6px;border-radius:4px;font-weight:700;font-size:10.5px;">REVIEW 待审</span>';
        };
        return `
        <details class="cs-card" open style="padding:12px 14px;margin-bottom:12px;border-left:4px solid #2563eb;">
          <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
            <span>🌐 标准三维空间构件锚点库 · GTJ 复核答案卡（共 <b>${total3d}</b> 个三维锚点 · 跨图去重 <b>${s3sum.dedup_merged_count || 0}</b> 处 · HIGH <b>${conf.HIGH || 0}</b>(${s3sum.high_confidence_pct || 0}%) · MEDIUM <b>${conf.MEDIUM || 0}</b> · REVIEW <b>${conf.REVIEW || 0}</b>）</span>
            <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
          </summary>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;margin-top:10px;font-size:11.5px;">
            ${aligns.map((al) => `
              <div style="padding:9px 10px;border-radius:8px;background:#eff6ff;border:1px solid #bfdbfe;">
                <div style="font-weight:800;color:#1e3a8a;margin-bottom:3px;">🧭 ${escHtml(al.monomer)} · 公共基准交点配准</div>
                <div>公共基准点(0,0)：<b>${escHtml(al.origin_axes || '-')}</b>${al.benchmark_point ? `（覆盖 ${al.benchmark_point.covered_grid_frames}/${al.benchmark_point.total_grid_frames} 张轴网图 · 共 ${al.std_intersections_count || 0} 个标准交点）` : `（X轴 ${al.x_axes_count || 0} · Y轴 ${al.y_axes_count || 0}）`}</div>
                <div>精确配准图框：<b>${al.frames_exact_aligned || 0}/${al.frames_total || 0}</b> · 告警/未对齐 <b>${al.frames_warn || 0}</b></div>
                <div style="color:#475569;font-size:11px;margin-top:2px;">基准图框：${escHtml(al.ref_sheet_id || '-')} ${escHtml(al.ref_sheet_title || '')}</div>
              </div>
            `).join('')}
          </div>
          ${flRows.length ? `
            <div class="cs-table-wrap" style="overflow:auto;margin-top:10px;">
              <table class="cs-table" style="font-size:11.5px;">
                <thead>
                  <tr>
                    <th>单体 / 楼层</th>
                    <th>标准标高区间 (Z)</th>
                    <th>三维构件数</th>
                    <th>柱 / 梁 / 墙 / 基础</th>
                    <th>去重板块 (块/净m²)</th>
                    <th>去重房间 (间/净m²)</th>
                    <th>置信度 (高 / 中 / 待审)</th>
                  </tr>
                </thead>
                <tbody>
                  ${flRows.map((fr) => `
                    <tr>
                      <td><b>${escHtml(fr.monomer)}</b> · ${escHtml(fr.floor_group)}</td>
                      <td>${fr.z_bottom_m != null && fr.z_top_m != null ? `${fr.z_bottom_m}m ~ ${fr.z_top_m}m` : '-'} <span style="color:#64748b;font-size:10.5px;">(${escHtml(fr.elev_source || '-')})</span></td>
                      <td><b>${fr.total}</b></td>
                      <td>${fr.cols} / ${fr.beams} / ${fr.walls} / ${fr.fndns}</td>
                      <td>${fr.slabs ? `${fr.slabs} 块 / <b>${fr.slab_net_m2} m²</b>` : '-'}</td>
                      <td>${fr.rooms ? `${fr.rooms} 间 / <b>${fr.room_net_m2} m²</b>` : '-'}</td>
                      <td><span style="color:#166534;font-weight:700;">${fr.high}</span> / <span style="color:#92400e;font-weight:700;">${fr.medium}</span> / <span style="color:#991b1b;font-weight:700;">${fr.review}</span></td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          ` : ''}
          ${samples.length ? `
            <details style="margin-top:10px;">
              <summary style="cursor:pointer;font-size:12px;font-weight:700;color:#1d4ed8;user-select:none;">📋 查看三维构件锚点抽样明细（前 ${Math.min(samples.length, 60)} 条，全量见 9-Sheet Excel「2C_三维空间构件锚点台账」） ▾</summary>
              <div class="cs-table-wrap" style="overflow:auto;max-height:360px;margin-top:6px;">
                <table class="cs-table" style="font-size:11px;">
                  <thead>
                    <tr>
                      <th>UID</th>
                      <th>楼层</th>
                      <th>类别</th>
                      <th>编号</th>
                      <th>轴网定位</th>
                      <th>标准坐标 X / Y (mm)</th>
                      <th>标高 Z (m)</th>
                      <th>截面 / 尺寸</th>
                      <th>砼等级</th>
                      <th>置信度</th>
                      <th>跨图</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${samples.slice(0, 60).map((c) => `
                      <tr>
                        <td style="font-family:monospace;font-size:10.5px;">${escHtml(c.uid)}</td>
                        <td>${escHtml(c.floor_group)}</td>
                        <td><b>${escHtml(c.category)}</b></td>
                        <td>${escHtml(c.code || '-')}</td>
                        <td><b>${escHtml(c.grid_anchor || '-')}</b></td>
                        <td style="font-family:monospace;">${c.x_std_mm}, ${c.y_std_mm}</td>
                        <td>${c.z_bottom_m != null && c.z_top_m != null ? `${c.z_bottom_m}~${c.z_top_m}` : '-'}</td>
                        <td>${escHtml(c.section_mm || '-')}${c.area_m2 ? ` (${c.area_m2}m²)` : (c.length_m ? ` (${c.length_m}m)` : '')}</td>
                        <td>${escHtml(c.concrete_grade || '-')}</td>
                        <td>${confPill(c.confidence)}</td>
                        <td style="text-align:center;">${c.cross_sheet_hits || 1}</td>
                      </tr>
                    `).join('')}
                  </tbody>
                </table>
              </div>
            </details>
          ` : ''}
        </details>`;
      })()}

      <!-- L3 实例级绑定 & Shapely 精确多边形拓扑（柱/梁/基础点对点绑定、精确板/房净面积） -->
      ${(l3Col.total_columns || l3Beam.total_segments || l3Slab.panel_count || l3Room.matched_rooms_count || l3Fndn.instances_total || l3Dim.dimension_entities_count) ? `
        <details class="cs-card" open style="padding:10px 14px;margin-bottom:12px;border-left:4px solid #0f766e;">
          <summary style="cursor:pointer;font-size:13px;font-weight:800;color:#0f172a;user-select:none;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none;">
            <span>🎯 L3 实例级坐标绑定 &amp; 精确多边形拓扑（柱绑 ${l3Col.binding_rate_pct || 0}% · 梁支座 ${l3Beam.support_rate_pct || 0}% · 精确板块 ${l3Slab.panel_count || 0} 块/${l3Slab.exact_net_area_m2 || 0}m² · 建筑封闭房 ${l3Room.matched_rooms_count || 0} 间/${l3Room.total_room_area_m2 || 0}m²）</span>
            <span style="font-size:11.5px;font-weight:600;color:#64748b;flex-shrink:0;">展开 / 收起 ▾</span>
          </summary>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;margin-top:10px;font-size:11.5px;">
            <div style="padding:9px 10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
              <div style="font-weight:800;color:#0f172a;margin-bottom:4px;">🏛️ 柱 / 墙实例绑定与净墙长</div>
              <div>柱轮廓↔编号绑定：<b>${l3Col.bound_count || 0}/${l3Col.total_columns || 0}</b>（<b>${l3Col.binding_rate_pct || 0}%</b>）· 配筋挂接 <b>${l3Col.rebar_matched_count || 0}</b></div>
              <div>剪力墙净长（扣门窗洞）：<b>${l3Wall.net_centerline_length_m || 0} m</b>（扣洞 ${l3Wall.opening_deduction_m || 0}m）</div>
              <div style="color:#475569;margin-top:2px;">墙编号：${escHtml(Object.keys(l3Wall.wall_codes_top15 || {}).slice(0, 8).join(', ') || '-')}</div>
            </div>
            <div style="padding:9px 10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
              <div style="font-weight:800;color:#0f172a;margin-bottom:4px;">📏 梁拓扑与 Shapely 精确板块</div>
              <div>梁段↔标注绑定：<b>${l3Beam.bound_count || 0}/${l3Beam.total_segments || 0}</b>（${l3Beam.binding_rate_pct || 0}%）· 双端落支座 <b>${l3Beam.support_rate_pct || 0}%</b></div>
              <div>精确板块净面积：<b>${l3Slab.exact_net_area_m2 || 0} m²</b>（${l3Slab.panel_count || 0} 块，扣洞 ${l3Slab.exact_opening_deducted_m2 || 0}m²）</div>
              <div style="color:#475569;margin-top:2px;">分板厚面积：${escHtml(Object.entries(l3Slab.area_by_thickness_m2 || {}).slice(0, 4).map(([k, v]) => `${k}:${v}m²`).join(' · ') || '-')}</div>
            </div>
            <div style="padding:9px 10px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;">
              <div style="font-weight:800;color:#0f172a;margin-bottom:4px;">🏗️ 基础深度 &amp; 建筑房间净面积(GDQ)</div>
              <div>独基/承台绑定：<b>${l3Fndn.instances_bound || 0}/${l3Fndn.instances_total || 0}</b>（${l3Fndn.binding_rate_pct || 0}%）· 地梁 <b>${l3Fndn.ground_beams_count || 0}</b> · 条基 <b>${Object.keys(l3Fndn.strip_foundation_codes || {}).length}</b></div>
              <div>建筑封闭房间：<b>${l3Room.matched_rooms_count || 0}</b> 间 · 净面积 <b>${l3Room.total_room_area_m2 || 0} m²</b> · 周长 <b>${l3Room.total_room_perimeter_m || 0} m</b></div>
              <div style="color:#475569;margin-top:2px;">剖立面实测 DIMENSION：<b>${l3Dim.dimension_entities_count || 0}</b> 条 · 外立面材质：${escHtml(Object.keys(l3Dim.facade_materials || {}).slice(0, 5).join('、') || '-')}</div>
            </div>
          </div>
        </details>
      ` : ''}

      <!-- 建模能力矩阵：7 类图纸 × 4 级能力（全部由真实提取结果推导） -->
      ${(() => {
        const mc = l2.modeling_capability || {};
        const mcRows = mc.rows || [];
        if (!mcRows.length) return '';
        const lvLabel = mc.levels || { full: '已具备', partial: '部分具备', none: '尚未具备' };
        const lvCell = (lv) => {
          const st = lv === 'full'
            ? 'background:#dcfce7;color:#166534;border:1px solid #86efac;'
            : (lv === 'partial'
              ? 'background:#fef3c7;color:#b45309;border:1px solid #fcd34d;'
              : 'background:#f1f5f9;color:#94a3b8;border:1px solid #e2e8f0;');
          return `<span style="${st}display:inline-block;min-width:64px;text-align:center;padding:3px 8px;border-radius:6px;font-size:11.5px;font-weight:700;">${escHtml(lvLabel[lv] || lv || '-')}</span>`;
        };
        const fullPct = Number(mc.full_pct || 0);
        const allGreen = fullPct >= 99.9;
        const gapRows = mcRows.filter((r) => (r.gaps || []).length);
        return `
        <div class="cs-card" style="padding:12px 14px;margin-bottom:12px;border-left:4px solid ${allGreen ? '#16a34a' : '#d97706'};">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:10px;">
            <div style="font-size:13px;font-weight:800;color:#0f172a;">
              🧱 建模能力矩阵 · 7 类图纸 × 4 级能力
              <span style="font-size:11.5px;font-weight:700;color:${allGreen ? '#166534' : '#b45309'};margin-left:6px;">
                满格 ${mc.full_cells || 0}/${mc.total_cells || 0}（${fullPct}%）
              </span>
              ${allGreen ? l2IssuePill('green', '✅ 全部图纸已达「建模可用」') : l2IssuePill('amber', `⚠️ ${gapRows.length} 类图纸尚未全部达「建模可用」`)}
            </div>
            <div style="font-size:11px;color:#64748b;">文字识别 → 参数清点 → 几何定位 → 建模可用（等级全部由实际提取结果推导，非人工标注）</div>
          </div>
          <div class="cs-table-wrap" style="overflow:auto;">
            <table class="cs-table" style="font-size:12px;">
              <thead>
                <tr>
                  <th style="min-width:150px;">图纸类型</th>
                  <th style="text-align:center;">文字识别</th>
                  <th style="text-align:center;">参数清点</th>
                  <th style="text-align:center;">几何定位</th>
                  <th style="text-align:center;">建模可用</th>
                  <th style="min-width:260px;">依据（实测）</th>
                </tr>
              </thead>
              <tbody>
                ${mcRows.map((r) => `
                  <tr>
                    <td><b>${escHtml(r.type)}</b></td>
                    <td style="text-align:center;">${lvCell(r.text)}</td>
                    <td style="text-align:center;">${lvCell(r.params)}</td>
                    <td style="text-align:center;">${lvCell(r.geom)}</td>
                    <td style="text-align:center;">${lvCell(r.model)}</td>
                    <td style="font-size:11px;line-height:1.45;color:#334155;">${escHtml(r.evidence || '-')}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
          ${gapRows.length ? `
            <div style="margin-top:10px;padding:9px 11px;border-radius:8px;background:#fffbeb;border:1px solid #fde68a;font-size:11.5px;line-height:1.6;">
              <div style="font-weight:800;color:#92400e;margin-bottom:4px;">还差什么才能全部到「建模可用」</div>
              ${gapRows.map((r) => `<div style="color:#78350f;"><b>${escHtml(r.type)}</b>：${escHtml((r.gaps || []).join('；'))}</div>`).join('')}
            </div>
          ` : ''}
        </div>`;
      })()}

      <!-- 逐图框轴网与几何参数表 -->
      <div class="cs-card" style="padding:12px;">
        <div style="font-size:13px;font-weight:800;color:#0f172a;margin-bottom:8px;">📐 逐图框轴网几何与构件参数明细（${frames.length} 个几何图框）</div>
        <div class="cs-table-wrap" style="max-height:360px;overflow:auto;">
          <table class="cs-table">
            <thead>
              <tr>
                <th>单体 / 楼层</th><th>专业</th><th>图号</th><th>图名</th><th>轴网(X×Y)</th><th>包络(m)</th><th>轴号绑定</th><th>轴号→坐标(mm)</th><th>柱轮廓</th><th>墙长(m)</th><th>梁长/集中/原位</th><th>板面积/筋</th><th>门窗/房</th>
              </tr>
            </thead>
            <tbody>
              ${frames.map((fr) => {
                const g = fr.grid || {};
                const gridTxt = g.has_grid ? `${g.x_axis_count}×${g.y_axis_count}` : '-';
                const spanTxt = g.has_grid ? `${g.total_span_x_m}×${g.total_span_y_m}` : '-';
                const b = fr.beams || {};
                const s2 = fr.slabs || {};
                const da = fr.details_and_arch || {};
                const rmCnt = (da.arch_rooms && da.arch_rooms.total_instances) || 0;
                const dwCnt = (fr.doors_windows && fr.doors_windows.types_count) || 0;
                const xa = g.x_axes_labeled || [];
                const ya = g.y_axes_labeled || [];
                const boundN = g.axis_label_bound_count || 0;
                const ratePct = g.axis_label_binding_rate_pct;
                const hasBind = boundN > 0;
                const bindColor = !hasBind ? '#94a3b8' : (ratePct >= 80 ? '#15803d' : '#b45309');
                const bindTxt = hasBind ? `${boundN}轴 · ${ratePct}%` : '-';
                const axesTxt = xa.length || ya.length
                  ? [
                      xa.length ? 'X: ' + xa.slice(0, 8).map((a) => `${a.label}@${Math.round(a.coord_mm)}`).join(', ') + (xa.length > 8 ? ` …+${xa.length - 8}` : '') : '',
                      ya.length ? 'Y: ' + ya.slice(0, 6).map((a) => `${a.label}@${Math.round(a.coord_mm)}`).join(', ') + (ya.length > 6 ? ` …+${ya.length - 6}` : '') : '',
                    ].filter(Boolean).join(' | ')
                  : '-';
                return `
                  <tr>
                    <td style="font-size:11px;"><b>${escHtml(fr.monomer || '-')}</b><div style="color:#64748b;">${escHtml(fr.floor_group || '-')}</div></td>
                    <td>${escHtml(fr.discipline)}</td>
                    <td><b>${escHtml(fr.sheet_no || '-')}</b></td>
                    <td>${escHtml(fr.sheet_title || '-')}</td>
                    <td><b>${escHtml(gridTxt)}</b></td>
                    <td>${escHtml(spanTxt)}</td>
                    <td style="color:${bindColor};font-weight:700;">${escHtml(bindTxt)}</td>
                    <td style="font-family:monospace;font-size:11px;max-width:300px;white-space:normal;line-height:1.4;">${escHtml(axesTxt)}</td>
                    <td>${(fr.columns && fr.columns.geometry_count) || '-'}</td>
                    <td>${(fr.walls && fr.walls.centerline_total_length_m) || '-'}</td>
                    <td>${(b.centerline_total_length_m || b.concentrated_annotations || b.top_insitu_count) ? `${b.centerline_total_length_m || 0}m · ${b.concentrated_annotations}/${(b.top_insitu_count || 0) + (b.bottom_insitu_count || 0)}` : '-'}</td>
                    <td>${(s2.est_net_area_m2 || s2.top_bar_lines || s2.bottom_bar_lines) ? `${s2.est_net_area_m2 ? s2.est_net_area_m2 + 'm² · ' : ''}${s2.top_bar_lines}/${s2.bottom_bar_lines}` : '-'}</td>
                    <td>${(dwCnt || rmCnt) ? `${dwCnt}门/${rmCnt}房` : '-'}</td>
                  </tr>
                `;
              }).join('') || '<tr><td colspan="13" style="text-align:center;color:#94a3b8;">无几何图框</td></tr>'}
            </tbody>
          </table>
        </div>
      </div>
    `;

    // 绑定 Layer-2 Excel 预览与红绿照妖镜点击放大
    bindXlsxPreviewButtons(root);
    root.querySelectorAll('[data-dr-l2ov]').forEach((card) => {
      card.addEventListener('click', () => {
        const ov = overlays[Number(card.dataset.drL2ov)];
        if (!ov) return;
        const sub = `灰=原始CAD底图 | 绿=已识别构件 | 红=未识别残差` +
          (ov.col_rate_pct != null ? ` · 柱识别率 ${ov.col_rate_pct}% (残差 ${ov.col_residual})` : '') +
          (ov.wall_length_cov_pct != null ? ` · 墙长度覆盖 ${ov.wall_length_cov_pct}%` : '');
        openLightbox(ov.url, `${ov.sheet_id || ov.name} ${ov.sheet_title || ''}`.trim(), sub);
      });
    });
  }

  function mountShell() {
    const host = document.getElementById('dr-workspace-mount');
    if (!host) return;
    host.innerHTML = `
      <!-- 顶部独立运行控制条 -->
      <div class="cs-card" style="padding:14px;margin-bottom:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
          <div>
            <h3 class="cs-card-title" style="margin:0;">📐 工程图纸两层独立识图引擎（图框原子拆解 · 五道防线 · 红绿照妖镜）</h3>
            <div class="cs-card-sub" style="margin-top:2px;">独立解析本地 DXF / DWG(自动转码缓存) / PDF 图纸包，第一层验目录、T3 代理对象与计量计价说明，第二层抽轴网与广联达三维构件参数并出红绿叠加验证图</div>
          </div>
          <button type="button" id="dr-btn-refresh" class="cs-quick-btn">🔄 刷新任务列表</button>
        </div>
        <div style="display:grid;grid-template-columns:minmax(320px,2.4fr) minmax(150px,1fr) auto;gap:8px;align-items:center;">
          <div style="display:flex;gap:6px;align-items:center;min-width:0;">
            <input type="text" id="dr-input-source-dir" placeholder="点右侧【选择文件夹】或输入本地图纸目录绝对路径（DXF / DWG / PDF）" style="padding:8px 10px;border:1px solid #cbd5e1;border-radius:8px;font-size:12.5px;font-family:monospace;flex:1;min-width:0;" />
            <button type="button" id="dr-btn-pick-folder" class="cs-quick-btn" style="padding:8px 11px;white-space:nowrap;background:#f0fdf4;border-color:#86efac;color:#166534;font-weight:700;" title="调起系统文件夹选择器（Finder）直接选取目录">📂 选择文件夹</button>
            <button type="button" id="dr-btn-browse-folder" class="cs-quick-btn" style="padding:8px 9px;white-space:nowrap;" title="在网页弹窗中逐级浏览服务器本地目录">🗂️ 浏览</button>
          </div>
          <input type="text" id="dr-input-project-name" placeholder="项目名称（可选，默认取文件夹名）" style="padding:8px 10px;border:1px solid #cbd5e1;border-radius:8px;font-size:12.5px;width:100%;" />
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            <button type="button" id="dr-btn-run-l1" class="cs-quick-btn" style="padding:8px 11px;">① 仅跑第一层</button>
            <button type="button" id="dr-btn-run-l2" class="cs-quick-btn" style="padding:8px 11px;">② 仅跑第二层</button>
            <button type="button" id="dr-btn-run-review" class="cs-quick-btn" style="padding:8px 11px;background:#f5f3ff;border-color:#7c3aed;color:#6d28d9;font-weight:700;" title="一、二层识图完成后，进入三级复核签审台（残差核销 + 原图局部切片盲抽 + 人工锁版）">③ 三级复核</button>
            <button type="button" id="dr-btn-run-both" class="cs-btn-primary" style="padding:8px 13px;border-radius:8px;border:none;cursor:pointer;font-weight:700;">🚀 一键全跑</button>
          </div>
        </div>
        <div id="dr-presets-bar" style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:8px;"></div>
        <div id="dr-exec-status" class="cs-inspect-status" style="display:none;"></div>
        <div id="dr-log-wrap" style="display:none;margin-top:6px;border:1px solid #cbd5e1;border-radius:8px;background:#f8fafc;overflow:hidden;">
          <div style="display:flex;justify-content:space-between;align-items:center;padding:3px 10px;background:#f1f5f9;border-bottom:1px solid #e2e8f0;font-size:11px;color:#475569;">
            <span>📜 <b>实时滚动日志</b>（共 <span id="dr-log-count">0</span> 条 · 固定显示 3 行，滚轮可回看）</span>
            <button type="button" id="dr-btn-clear-logs" style="border:none;background:transparent;color:#64748b;cursor:pointer;font-size:11px;padding:0 4px;">清空视图</button>
          </div>
          <div id="dr-log-lines" style="height:68px;max-height:68px;overflow-y:auto;padding:4px 10px;box-sizing:border-box;"></div>
        </div>
      </div>

      <!-- 网页内嵌文件夹浏览弹窗（当系统 Finder 不可用或远程访问时使用） -->
      <div id="dr-folder-picker-modal" style="display:none;position:fixed;inset:0;background:rgba(15,23,42,0.55);z-index:9999;align-items:center;justify-content:center;padding:16px;">
        <div style="background:#fff;border-radius:12px;width:min(680px,96vw);max-height:82vh;display:flex;flex-direction:column;box-shadow:0 20px 50px rgba(0,0,0,0.28);overflow:hidden;">
          <div style="padding:12px 16px;border-bottom:1px solid #e2e8f0;display:flex;justify-content:space-between;align-items:center;background:#f8fafc;">
            <div style="font-size:14px;font-weight:800;color:#0f172a;">📂 选择本地图纸文件夹</div>
            <button type="button" id="dr-fp-close" class="cs-quick-btn" style="padding:3px 9px;">✕ 关闭</button>
          </div>
          <div style="padding:10px 16px;border-bottom:1px solid #e2e8f0;display:flex;gap:8px;align-items:center;flex-wrap:wrap;background:#fff;">
            <button type="button" id="dr-fp-up" class="cs-quick-btn" style="padding:4px 10px;font-size:12px;">⬆️ 上级目录</button>
            <button type="button" id="dr-fp-home" class="cs-quick-btn" style="padding:4px 10px;font-size:12px;">🏠 常用根目录</button>
            <code id="dr-fp-cur" style="font-size:12px;color:#0f766e;background:#f0fdf4;padding:4px 8px;border-radius:6px;flex:1;min-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"></code>
          </div>
          <div id="dr-fp-list" style="padding:10px 16px;overflow:auto;flex:1;display:flex;flex-direction:column;gap:6px;min-height:220px;"></div>
          <div style="padding:10px 16px;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;gap:8px;background:#f8fafc;">
            <button type="button" id="dr-fp-cancel" class="cs-quick-btn">取消</button>
            <button type="button" id="dr-fp-confirm" class="cs-btn-primary" style="padding:7px 14px;border-radius:8px;border:none;cursor:pointer;font-weight:700;">✅ 选中当前目录</button>
          </div>
        </div>
      </div>

      <!-- 主体双栏：左侧紧凑窄任务栏（支持一键折叠至36px），右侧大宽幅展示两层成果 -->
      <div id="dr-main-split" style="display:grid;grid-template-columns:196px minmax(0,1fr);gap:10px;align-items:start;transition:grid-template-columns 0.15s ease;">
        <div id="dr-sidebar-card" class="cs-card" style="padding:8px;position:sticky;top:64px;max-height:calc(100vh - 96px);overflow:auto;">
          <div id="dr-sidebar-expanded">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;margin-bottom:6px;">
              <div style="font-size:12px;font-weight:800;color:#0f172a;white-space:nowrap;">🗂️ 任务 <span id="dr-runs-count" style="font-size:10.5px;color:#64748b;font-weight:700;background:#f1f5f9;padding:1px 5px;border-radius:999px;">0</span></div>
              <button type="button" id="dr-btn-collapse-sidebar" title="收起左侧任务栏，给右侧留出最大宽度" style="border:1px solid #cbd5e1;background:#f8fafc;color:#475569;border-radius:6px;padding:1px 6px;font-size:11px;cursor:pointer;">◀ 收起</button>
            </div>
            <div id="dr-runs-list" style="display:flex;flex-direction:column;gap:6px;"></div>
          </div>
          <div id="dr-sidebar-collapsed" style="display:none;flex-direction:column;align-items:center;gap:8px;padding:2px 0;">
            <button type="button" id="dr-btn-expand-sidebar" title="展开左侧已保存识图任务列表" style="border:1px solid #cbd5e1;background:#f0fdf4;color:#166534;border-radius:6px;padding:4px 5px;font-size:11px;font-weight:800;cursor:pointer;line-height:1;">▶</button>
            <div style="writing-mode:vertical-rl;font-size:11px;font-weight:700;color:#475569;letter-spacing:2px;cursor:pointer;" id="dr-rail-label" title="点击展开任务列表">任务(<span id="dr-rail-count">0</span>)</div>
          </div>
        </div>

        <div style="min-width:0;">
          <div id="dr-detail-empty" class="cs-card" style="padding:36px;text-align:center;color:#64748b;">
            请从左侧选择一个历史识图任务查看成果，或在顶部填入图纸目录后点击【一键全跑（两层+照妖镜）】。
          </div>
          <div id="dr-detail-body" style="display:none;">
            <div id="dr-active-header" class="cs-card" style="padding:10px 14px;margin-bottom:10px;"></div>
            <div class="cs-subnav-bar" style="margin-bottom:10px;gap:6px;flex-wrap:wrap;">
              <button type="button" class="cs-subnav-btn dr-sub-btn active" data-dr-sub="layer1" style="padding:6px 11px;font-size:12.5px;">① 第一层 · 目录 / 图签 / 造价说明</button>
              <button type="button" class="cs-subnav-btn dr-sub-btn" data-dr-sub="layer2" style="padding:6px 11px;font-size:12.5px;">② 第二层 · 轴网 / 构件 / 照妖镜</button>
              <button type="button" class="cs-subnav-btn dr-sub-btn" data-dr-sub="review" style="padding:6px 11px;font-size:12.5px;">③ 三级复核签审台 <span id="dr-review-tab-badge"></span></button>
              <button type="button" class="cs-subnav-btn dr-sub-btn" data-dr-sub="gtjverify" style="padding:6px 11px;font-size:12.5px;">④ GTJ 模型复核</button>
            </div>
            <div id="dr-pane-layer1"></div>
            <div id="dr-pane-layer2" style="display:none;"></div>
            <div id="dr-pane-review" style="display:none;"></div>
            <div id="dr-pane-gtjverify" style="display:none;"></div>
          </div>
        </div>
      </div>
    `;

    document.getElementById('dr-btn-refresh').addEventListener('click', () => {
      loadRuns(false);
      loadPresets();
      if (STATE.activeRunId) selectRun(STATE.activeRunId);
    });
    const setSidebarCollapsed = (collapsed) => {
      STATE.sidebarCollapsed = !!collapsed;
      const split = document.getElementById('dr-main-split');
      const card = document.getElementById('dr-sidebar-card');
      const expEl = document.getElementById('dr-sidebar-expanded');
      const colEl = document.getElementById('dr-sidebar-collapsed');
      if (split) split.style.gridTemplateColumns = collapsed ? '36px minmax(0,1fr)' : '196px minmax(0,1fr)';
      if (card) card.style.padding = collapsed ? '6px 4px' : '8px';
      if (expEl) expEl.style.display = collapsed ? 'none' : 'block';
      if (colEl) colEl.style.display = collapsed ? 'flex' : 'none';
    };
    const btnCol = document.getElementById('dr-btn-collapse-sidebar');
    const btnExp = document.getElementById('dr-btn-expand-sidebar');
    const railLbl = document.getElementById('dr-rail-label');
    if (btnCol) btnCol.addEventListener('click', () => setSidebarCollapsed(true));
    if (btnExp) btnExp.addEventListener('click', () => setSidebarCollapsed(false));
    if (railLbl) railLbl.addEventListener('click', () => setSidebarCollapsed(false));
    document.getElementById('dr-btn-pick-folder').addEventListener('click', () => pickNativeFolder());
    document.getElementById('dr-btn-browse-folder').addEventListener('click', () => openFolderModal());
    document.getElementById('dr-fp-close').addEventListener('click', () => closeFolderModal());
    document.getElementById('dr-fp-cancel').addEventListener('click', () => closeFolderModal());
    document.getElementById('dr-fp-home').addEventListener('click', () => browseFolderDir(''));
    document.getElementById('dr-fp-up').addEventListener('click', () => {
      if (STATE.fpParentPath) browseFolderDir(STATE.fpParentPath);
    });
    document.getElementById('dr-fp-confirm').addEventListener('click', () => {
      if (STATE.fpCurrentPath) {
        applyPickedFolder(STATE.fpCurrentPath);
        closeFolderModal();
      }
    });
    const fpModal = document.getElementById('dr-folder-picker-modal');
    if (fpModal) {
      fpModal.addEventListener('click', (ev) => {
        if (ev.target === fpModal) closeFolderModal();
      });
    }
    document.getElementById('dr-btn-run-l1').addEventListener('click', () => executeRun('layer1', true));
    document.getElementById('dr-btn-run-l2').addEventListener('click', () => executeRun('layer2', true));
    document.getElementById('dr-btn-run-review').addEventListener('click', () => triggerThreeLevelReview());
    document.getElementById('dr-btn-run-both').addEventListener('click', () => executeRun('both', true));
    const clearLogsBtn = document.getElementById('dr-btn-clear-logs');
    if (clearLogsBtn) {
      clearLogsBtn.addEventListener('click', () => {
        STATE.logEntries = [];
        renderLogBox();
      });
    }

    host.querySelectorAll('.dr-sub-btn').forEach((b) => {
      b.addEventListener('click', () => switchSubTab(b.dataset.drSub));
    });
  }

  function applyPickedFolder(folderPath) {
    const clean = String(folderPath || '').trim().replace(/\/+$/, '');
    if (!clean) return;
    const srcEl = document.getElementById('dr-input-source-dir');
    const nameEl = document.getElementById('dr-input-project-name');
    const prevBase = (srcEl && srcEl.value) ? srcEl.value.trim().replace(/\/+$/, '').split('/').pop() : '';
    const newBase = clean.split('/').pop() || clean;
    if (srcEl) srcEl.value = clean;
    if (nameEl && (!nameEl.value.trim() || nameEl.value.trim() === prevBase)) {
      nameEl.value = newBase;
    }
    setStatusBanner('success', `📂 已选择图纸目录：${clean}（可直接点击【一键全跑（两层+照妖镜）】开始识图）`);
  }

  async function pickNativeFolder() {
    setStatusBanner('loading', '⏳ 正在唤起系统文件夹选择器（Finder），请在弹出窗口中选取图纸文件夹…');
    try {
      const data = await apiJson('/api/budget/ai_eff/choose_folder', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target: 'source' }),
      });
      if (data.status === 'success' && data.folder_path) {
        applyPickedFolder(data.folder_path);
        return;
      }
      if (data.status === 'cancelled') {
        setStatusBanner('', '');
        return;
      }
    } catch (e) {
      console.warn('[drawing_reader] native choose_folder unavailable, opening web folder picker:', e);
    }
    setStatusBanner('', '');
    openFolderModal();
  }

  function openFolderModal() {
    const modal = document.getElementById('dr-folder-picker-modal');
    if (modal) modal.style.display = 'flex';
    const srcEl = document.getElementById('dr-input-source-dir');
    const seed = (srcEl && srcEl.value || '').trim();
    browseFolderDir(seed || '');
  }

  function closeFolderModal() {
    const modal = document.getElementById('dr-folder-picker-modal');
    if (modal) modal.style.display = 'none';
  }

  async function browseFolderDir(dirPath) {
    const listEl = document.getElementById('dr-fp-list');
    const curEl = document.getElementById('dr-fp-cur');
    const upBtn = document.getElementById('dr-fp-up');
    if (listEl) listEl.innerHTML = '<div style="padding:20px;text-align:center;color:#64748b;">正在读取本地目录…</div>';
    try {
      const url = dirPath
        ? `/api/budget/ai_eff/browse_dirs?path=${encodeURIComponent(dirPath)}`
        : '/api/budget/ai_eff/browse_dirs';
      const data = await apiJson(url);
      STATE.fpCurrentPath = data.current_path || '';
      STATE.fpParentPath = data.parent_path || '';
      if (curEl) curEl.textContent = STATE.fpCurrentPath || '常用根目录';
      if (upBtn) upBtn.style.display = STATE.fpParentPath ? 'inline-block' : 'none';
      const dirs = data.directories || [];
      if (!dirs.length) {
        if (listEl) listEl.innerHTML = '<div style="padding:20px;text-align:center;color:#94a3b8;">该目录下无子文件夹，可直接点击右下角【✅ 选中当前目录】</div>';
        return;
      }
      if (listEl) {
        listEl.innerHTML = dirs.map((d, idx) => `
          <div data-dr-fp-open="${idx}" style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:8px 10px;border:1px solid #e2e8f0;border-radius:8px;cursor:pointer;background:#fff;">
            <span style="display:flex;align-items:center;gap:8px;min-width:0;overflow:hidden;">
              <span>📁</span>
              <b style="font-size:13px;color:#0f172a;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escHtml(d.name)}</b>
            </span>
            <button type="button" data-dr-fp-pick="${idx}" class="cs-quick-btn" style="padding:3px 10px;font-size:11.5px;background:#f0fdf4;border-color:#86efac;color:#166534;font-weight:700;flex-shrink:0;">选中</button>
          </div>
        `).join('');
        listEl.querySelectorAll('[data-dr-fp-open]').forEach((row) => {
          row.addEventListener('click', () => {
            const d = dirs[Number(row.dataset.drFpOpen)];
            if (d && d.path) browseFolderDir(d.path);
          });
        });
        listEl.querySelectorAll('[data-dr-fp-pick]').forEach((btn) => {
          btn.addEventListener('click', (ev) => {
            ev.stopPropagation();
            const d = dirs[Number(btn.dataset.drFpPick)];
            if (d && d.path) {
              applyPickedFolder(d.path);
              closeFolderModal();
            }
          });
        });
      }
    } catch (e) {
      if (dirPath) {
        // 输入框路径无效时自动退回常用根目录
        browseFolderDir('');
        return;
      }
      if (listEl) listEl.innerHTML = `<div style="padding:20px;text-align:center;color:#dc2626;">❌ 读取目录失败：${escHtml(e.message)}</div>`;
    }
  }

  // ==========================================================================
  // ④ GTJ 模型复核（逐步骤×逐构件 + GTJ 合法性/云检查双轨门禁）
  // 铁律 4：缺检查证据 = 状态不明 = 一律阻断，界面上必须能提交证据，否则闸门无法满足。
  // ==========================================================================
  const GV_STEP_LABELS = {
    S1: '① 图纸与专业完整性',
    S2: '② 楼层表与工程设置',
    S3: '③ 轴网与定位',
    S4: '④ 构件识别（柱/墙/梁/板/基础）',
    S5: '⑤ 钢筋与平法',
    S6: '⑥ 汇总与工程量',
    S7: '⑦ 图模一致性',
    S8: '⑧ GTJ 合法性检查 / 云检查（铁律 4）',
  };

  function gvLight(status) {
    if (status === 'PASS') return { bg: '#f0fdf4', bd: '#86efac', fg: '#15803d', icon: '🟢' };
    if (status === 'WARN') return { bg: '#fffbeb', bd: '#fde68a', fg: '#b45309', icon: '🟡' };
    return { bg: '#fef2f2', bd: '#fecaca', fg: '#b91c1c', icon: '🔴' };
  }

  function renderGtjVerifyPane() {
    const root = document.getElementById('dr-pane-gtjverify');
    if (!root) return;
    STATE.gtjVerifyMounted = true;

    const activeRunObj = (STATE.activeDetail && STATE.activeDetail.run) || null;
    const runSourceDir = (activeRunObj && activeRunObj.source_dir) || '';
    const revSt = (activeRunObj && activeRunObj.review_status) || 'draft';
    const isLockedBase = revSt === 'locked_baseline';
    const runLabel = STATE.activeRunId
      ? `当前识图任务 #${STATE.activeRunId}（${isLockedBase ? '🔒 三审已锁版基准' : '⚠️ 未锁版草稿基准'}）`
      : '未选择识图任务';

    root.innerHTML = `
      <div class="cs-card" style="margin-bottom:12px;">
        <div class="cs-card-head" style="margin-bottom:10px;">
          <div>
            <h3 class="cs-card-title">⑧ GTJ 模型复核 · 逐步骤 × 逐构件独立验证</h3>
            <div class="cs-card-sub">
              8900 独立读原始 CAD 真值，逐项比对 GTJ 模型；并强制接入 GTJ 合法性检查/云检查门禁（致命错 &gt; 0 一律阻断）。
              当前上下文：${escHtml(runLabel)}
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" id="dr-gv-run-btn" class="cs-btn-primary" style="padding:8px 16px;">▶ 开始逐步骤复核</button>
          </div>
        </div>

        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px;font-size:12.5px;">
          <div>
            <label style="display:block;font-weight:700;color:#334155;margin-bottom:4px;">1. CAD 图纸目录（真值来源，必填）</label>
            <input type="text" id="dr-gv-cad-dir" class="cs-input-mono" style="width:100%;"
              placeholder="含 DXF 的绝对路径，如 /Volumes/.../578_CAD" value="${escHtml(runSourceDir)}" />
          </div>
          <div>
            <label style="display:block;font-weight:700;color:#334155;margin-bottom:4px;">2. GTJ 模型快照（必填）</label>
            <input type="text" id="dr-gv-gtj-path" class="cs-input-mono" style="width:100%;"
              placeholder=".gfc2 快照，或 GTJ 导出的构件明细 .xlsx" />
          </div>
          <div>
            <label style="display:block;font-weight:700;color:#334155;margin-bottom:4px;">3. GTJ 合法性/云检查报告（可选）</label>
            <input type="text" id="dr-gv-legality-path" class="cs-input-mono" style="width:100%;"
              placeholder=".xlsx / .csv / .txt 错误清单路径" />
          </div>
        </div>

        <div style="margin-top:10px;">
          <label style="display:block;font-weight:700;color:#334155;margin-bottom:4px;font-size:12.5px;">
            4. 现场检查文本（Worker 在 F5/云检查 OCR 到的原文，一行一条；无导出文件时用这条通道）
          </label>
          <textarea id="dr-gv-legality-texts" class="cs-textarea" rows="3" style="font-family:monospace;font-size:12px;"
            placeholder="合法性检查成功&#10;或：致命错误：梁KL1未封闭，重叠布置3处"></textarea>
        </div>

        <div style="margin-top:10px;display:grid;grid-template-columns:1fr 1fr;gap:10px;">
          <div>
            <label style="display:block;font-weight:700;color:#334155;margin-bottom:4px;font-size:12.5px;">5. 人工真值工程量 JSON（可选，砼≤3% / 钢筋≤5% 硬对账）</label>
            <textarea id="dr-gv-manual-truth" class="cs-textarea" rows="3" style="font-family:monospace;font-size:12px;"
              placeholder='{"concrete_m3": 7954.025, "rebar_t": 520.1, "formwork_m2": 39718.5}'></textarea>
          </div>
          <div>
            <label style="display:block;font-weight:700;color:#334155;margin-bottom:4px;font-size:12.5px;">6. GTJ 实测量 JSON（可选，不填则从快照读）</label>
            <textarea id="dr-gv-gtj-qty" class="cs-textarea" rows="3" style="font-family:monospace;font-size:12px;"
              placeholder='{"total_concrete_m3": 7954.025, "total_formwork_m2": 39718.499, "rebar_t": 0}'></textarea>
          </div>
        </div>

        <div style="margin-top:10px;padding:8px 12px;background:#fffbeb;border:1px solid #fde68a;border-radius:8px;font-size:12px;color:#92400e;line-height:1.6;">
          ⚠️ 铁律 4：第 3 项与第 4 项<b>必须至少给一项</b>。两样都没有时，S8 会判 FAIL、整体不放行 —— 这是刻意设计，
          避免「没交检查报告」被当成「检查通过」。
        </div>

        <div id="dr-gv-status" class="cs-inspect-status" style="display:none;"></div>
      </div>

      <div id="dr-gv-result"></div>
    `;

    const btn = document.getElementById('dr-gv-run-btn');
    if (btn) btn.addEventListener('click', () => runGtjVerify());
  }

  function gvSetStatus(kind, msg) {
    const el = document.getElementById('dr-gv-status');
    if (!el) return;
    if (!msg) { el.style.display = 'none'; el.textContent = ''; return; }
    el.style.display = 'flex';
    el.className = `cs-inspect-status ${kind || 'loading'}`;
    el.textContent = msg;
  }

  function gvParseJsonField(id, label) {
    const el = document.getElementById(id);
    const raw = el ? String(el.value || '').trim() : '';
    if (!raw) return null;
    try {
      const v = JSON.parse(raw);
      if (!v || typeof v !== 'object' || Array.isArray(v)) throw new Error('必须是 JSON 对象');
      return v;
    } catch (e) {
      throw new Error(`${label} 不是合法 JSON：${e.message}`);
    }
  }

  async function runGtjVerify() {
    if (STATE.gtjVerifyLoading) return;
    const cadDir = (document.getElementById('dr-gv-cad-dir') || {}).value || '';
    const gtjPath = (document.getElementById('dr-gv-gtj-path') || {}).value || '';
    const legalityPath = ((document.getElementById('dr-gv-legality-path') || {}).value || '').trim();
    const textsRaw = (document.getElementById('dr-gv-legality-texts') || {}).value || '';
    const rawTexts = textsRaw.split('\n').map((s) => s.trim()).filter(Boolean);

    if (!cadDir.trim()) { gvSetStatus('error', '请填写 CAD 图纸目录（真值来源）'); return; }
    if (!gtjPath.trim()) { gvSetStatus('error', '请填写 GTJ 模型快照路径'); return; }

    let manualTruth = null;
    let gtjQty = null;
    try {
      manualTruth = gvParseJsonField('dr-gv-manual-truth', '人工真值');
      gtjQty = gvParseJsonField('dr-gv-gtj-qty', 'GTJ 实测量');
    } catch (e) {
      gvSetStatus('error', e.message);
      return;
    }

    const payload = {
      cad_dxf_dir: cadDir.trim(),
      gtj_snapshot_path: gtjPath.trim(),
    };
    if (STATE.activeRunId) payload.run_id = STATE.activeRunId;
    if (legalityPath) payload.legality_report_path = legalityPath;
    if (rawTexts.length) payload.legality_raw_texts = rawTexts;
    if (manualTruth) payload.manual_truth = manualTruth;
    if (gtjQty) payload.gtj_qty = gtjQty;

    STATE.gtjVerifyLoading = true;
    const btn = document.getElementById('dr-gv-run-btn');
    if (btn) { btn.disabled = true; btn.textContent = '⏳ 复核中...'; }
    gvSetStatus('loading', '正在读原始 CAD 真值并逐构件比对 GTJ 模型...');

    try {
      const rep = await apiJson('/api/gtj_verify/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      STATE.gtjVerifyResult = rep;
      gvSetStatus('', '');
      renderGtjVerifyResult(rep);
    } catch (e) {
      gvSetStatus('error', `复核失败：${e.message}`);
    } finally {
      STATE.gtjVerifyLoading = false;
      if (btn) { btn.disabled = false; btn.textContent = '▶ 开始逐步骤复核'; }
    }
  }

  function renderGtjVerifyResult(rep) {
    const root = document.getElementById('dr-gv-result');
    if (!root) return;
    if (!rep || rep.status !== 'success') {
      root.innerHTML = `<div class="cs-card" style="padding:24px;color:#b91c1c;">复核未返回有效结果。</div>`;
      return;
    }

    const sum = rep.summary || {};
    const gate = rep.legality_gate || null;
    const gateOk = !!(gate && gate.gate_passed);
    const overall = rep.overall_passed === true;
    const baseMeta = rep.baseline_meta || null;
    const baseLockCard = baseMeta ? `
      <div class="cs-card" style="margin-bottom:12px;border-color:${baseMeta.is_locked_baseline ? '#86efac' : '#fde68a'};background:${baseMeta.is_locked_baseline ? '#f0fdf4' : '#fffbeb'};">
        <div style="font-size:12.5px;font-weight:800;color:${baseMeta.is_locked_baseline ? '#166534' : '#92400e'};">
          ${baseMeta.is_locked_baseline ? '🔒 已绑定三审锁定识图基准' : '⚠️ 当前使用未锁版识图草稿作为对账基准'}（任务 #${escHtml(baseMeta.run_id || '-')} · 状态：${escHtml(baseMeta.review_label || baseMeta.review_status || 'draft')}）
        </div>
        ${baseMeta.warning ? `<div style="font-size:12px;color:#92400e;margin-top:4px;">${escHtml(baseMeta.warning)}</div>` : ''}
      </div>` : '';

    // ---- 顶部结论横幅 ----
    const bannerBg = overall ? '#f0fdf4' : '#fef2f2';
    const bannerBd = overall ? '#86efac' : '#fecaca';
    const bannerFg = overall ? '#15803d' : '#b91c1c';
    const bannerTitle = overall ? '✅ 双轨门禁全部通过' : '🔴 复核未通过，禁止作为基准';

    // ---- S8 门禁卡 ----
    let gateCard = '';
    if (gate) {
      const g = gvLight(gateOk ? 'PASS' : 'FAIL');
      const fatalTxt = gate.fatal_count === -1 ? '状态不明（未提交证据）' : `${gate.fatal_count} 项`;
      gateCard = `
        <div class="cs-card" style="border-color:${g.bd};background:${g.bg};margin-bottom:12px;">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
            <div>
              <div style="font-size:13px;font-weight:800;color:${g.fg};">
                ${g.icon} S8 GTJ 合法性检查 / 云检查门禁 —— ${gateOk ? '通过' : '阻断'}
              </div>
              <div style="font-size:12px;color:#475569;margin-top:4px;">
                致命错：<b>${escHtml(fatalTxt)}</b>　警告：${escHtml(gate.warning_count == null ? '-' : gate.warning_count)}　来源：${escHtml(gate.source || '未提供')}
              </div>
              ${gate.block_reason ? `<div style="font-size:12px;color:${g.fg};margin-top:6px;line-height:1.6;">阻断原因：${escHtml(gate.block_reason)}</div>` : ''}
            </div>
            <div style="font-size:11px;color:#64748b;max-width:420px;line-height:1.6;">
              铁律 4：致命错 &gt; 0 或未提交检查证据，一律不得放行。修复路径：GTJ 内【合法性检查】+【云检查】清零 →
              导出错误清单或把现场检查文本填到上方第 4 项 → 重新复核。
            </div>
          </div>
          ${(gate.fatal_samples && gate.fatal_samples.length) ? `
            <div style="margin-top:8px;border-top:1px dashed ${g.bd};padding-top:8px;">
              <div style="font-size:11.5px;font-weight:700;color:${g.fg};margin-bottom:4px;">致命项样例（前 ${Math.min(gate.fatal_samples.length, 20)} 条）</div>
              <div style="max-height:160px;overflow:auto;font-size:11.5px;color:#334155;line-height:1.7;">
                ${gate.fatal_samples.map((f) => `· [${escHtml(f.component || '未分类')}] ${escHtml(f.desc || '')}`).join('<br/>')}
              </div>
            </div>` : ''}
        </div>`;
    }

    // ---- 真值对账 ----
    const bm = rep.ground_truth_benchmark;
    let bmCard = '';
    if (bm) {
      const bmStatus = String(bm.status || '').toUpperCase();
      const bmOk = bmStatus === 'PASS';
      const bmNone = bmStatus === 'NO_MANUAL_TRUTH';
      const b = gvLight(bmOk ? 'PASS' : (bmNone ? 'WARN' : 'FAIL'));
      const bmLabel = bmOk ? '达标' : (bmNone ? '尚无人工真值（仅图模核验）' : '超红线');
      const metricRows = Object.keys(bm.metrics || {}).map((k) => {
        const m = bm.metrics[k];
        const L = gvLight(m.passed ? 'PASS' : 'FAIL');
        return `
          <tr>
            <td style="padding:6px 10px;border-bottom:1px solid #f1f5f9;">${escHtml(m.label || k)}</td>
            <td style="padding:6px 10px;border-bottom:1px solid #f1f5f9;text-align:right;">${escHtml(m.manual_truth)}</td>
            <td style="padding:6px 10px;border-bottom:1px solid #f1f5f9;text-align:right;">${escHtml(m.gtj_value)}</td>
            <td style="padding:6px 10px;border-bottom:1px solid #f1f5f9;text-align:right;color:${m.diff < 0 ? '#0369a1' : '#b45309'};">${escHtml(m.diff)}</td>
            <td style="padding:6px 10px;border-bottom:1px solid #f1f5f9;text-align:right;font-weight:700;color:${L.fg};">${escHtml(m.error_pct)}%</td>
            <td style="padding:6px 10px;border-bottom:1px solid #f1f5f9;text-align:right;color:#64748b;">≤${escHtml(m.tolerance_pct)}%</td>
            <td style="padding:6px 10px;border-bottom:1px solid #f1f5f9;text-align:center;color:${L.fg};font-weight:700;">${L.icon}</td>
          </tr>`;
      }).join('');

      bmCard = `
        <div class="cs-card" style="border-color:${b.bd};background:${b.bg};margin-bottom:12px;">
          <div style="font-size:13px;font-weight:800;color:${b.fg};">
            ${b.icon} 人工真值硬对账 —— ${escHtml(bmLabel)}
          </div>
          <div style="font-size:12px;color:#475569;margin-top:4px;line-height:1.7;">${escHtml(bm.message || '')}</div>
          ${metricRows ? `
            <div class="cs-table-wrap" style="margin-top:8px;background:#fff;">
              <table class="cs-table" style="font-size:12px;">
                <thead>
                  <tr>
                    <th>指标</th><th style="text-align:right;">人工真值</th><th style="text-align:right;">GTJ 出量</th>
                    <th style="text-align:right;">差值</th><th style="text-align:right;">误差</th>
                    <th style="text-align:right;">红线</th><th style="text-align:center;">判定</th>
                  </tr>
                </thead>
                <tbody>${metricRows}</tbody>
              </table>
            </div>` : ''}
        </div>`;
    }

    // ---- 逐步骤分组表 ----
    const checks = Array.isArray(rep.checks) ? rep.checks : [];
    const byStep = {};
    checks.forEach((c) => {
      const s = c.step || '其他';
      (byStep[s] = byStep[s] || []).push(c);
    });
    const stepKeys = Object.keys(byStep).sort();

    const stepBlocks = stepKeys.map((sk) => {
      const rows = byStep[sk];
      const failN = rows.filter((r) => r.status === 'FAIL').length;
      const warnN = rows.filter((r) => r.status === 'WARN').length;
      const passN = rows.filter((r) => r.status === 'PASS').length;
      const head = gvLight(failN ? 'FAIL' : (warnN ? 'WARN' : 'PASS'));
      const body = rows.map((r) => {
        const L = gvLight(r.status);
        return `
          <tr>
            <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;">${escHtml(r.component || '')}</td>
            <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;color:#475569;">${escHtml(r.cad_truth || '')}</td>
            <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;color:#475569;">${escHtml(r.gtj_recognized || '')}</td>
            <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;white-space:nowrap;">
              <span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;background:${L.bg};color:${L.fg};">${escHtml(r.status || '')}</span>
            </td>
            <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;color:#64748b;font-size:12px;">${escHtml(r.gap_summary || '')}</td>
            <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;color:#0369a1;font-size:12px;">${escHtml(r.fix_action || '')}</td>
          </tr>`;
      }).join('');

      return `
        <div class="cs-card" style="margin-bottom:10px;border-color:${head.bd};">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
            <div style="font-size:13px;font-weight:800;color:#0f172a;">
              ${head.icon} ${escHtml(GV_STEP_LABELS[sk] || sk)}
            </div>
            <div style="font-size:11.5px;color:#64748b;">
              <span style="color:#15803d;font-weight:700;">PASS ${passN}</span>　
              <span style="color:#b45309;font-weight:700;">WARN ${warnN}</span>　
              <span style="color:#b91c1c;font-weight:700;">FAIL ${failN}</span>
            </div>
          </div>
          <div class="cs-table-wrap">
            <table class="cs-table" style="font-size:12px;">
              <thead>
                <tr>
                  <th style="width:150px;">构件/检查项</th>
                  <th style="width:200px;">CAD 真值</th>
                  <th style="width:220px;">GTJ 已识别</th>
                  <th style="width:78px;">判定</th>
                  <th>差异说明</th>
                  <th style="width:260px;">修复动作</th>
                </tr>
              </thead>
              <tbody>${body}</tbody>
            </table>
          </div>
        </div>`;
    }).join('');

    root.innerHTML = `
      <div class="cs-card" style="background:${bannerBg};border-color:${bannerBd};margin-bottom:12px;">
        <div style="font-size:15px;font-weight:800;color:${bannerFg};">${bannerTitle}</div>
        <div style="display:flex;gap:16px;flex-wrap:wrap;margin-top:8px;font-size:12.5px;color:#334155;">
          <span>检查项 <b>${escHtml(sum.total_checks == null ? checks.length : sum.total_checks)}</b></span>
          <span style="color:#15803d;">PASS <b>${escHtml(sum.pass == null ? '-' : sum.pass)}</b></span>
          <span style="color:#b45309;">WARN <b>${escHtml(sum.warn == null ? '-' : sum.warn)}</b></span>
          <span style="color:#b91c1c;">FAIL <b>${escHtml(sum.fail == null ? '-' : sum.fail)}</b></span>
          <span>通过率 <b>${escHtml(sum.pass_rate_pct == null ? '-' : sum.pass_rate_pct)}%</b></span>
        </div>
      </div>
      ${baseLockCard}
      ${gateCard}
      ${bmCard}
      ${stepBlocks || `<div class="cs-card" style="padding:24px;color:#64748b;">本次复核未产生检查项。</div>`}
    `;
  }

  window.initDrawingReaderWorkspace = function () {
    if (!STATE.loadedScriptVersion) {
      STATE.loadedScriptVersion = detectLoadedScriptVersion();
    }
    if (!STATE.initialized) {
      STATE.initialized = true;
      mountShell();
      window.addEventListener('focus', () => {
        checkFrontendVersionUpdate(false).then((isStale) => {
          if (isStale) {
            setStatusBanner('info', '🔄 检测到 8900 前端代码已更新，请按 Cmd + Shift + R 强制刷新页面以加载最新版', { log: false });
          }
        });
      });
    }
    loadPresets();
    loadRuns(true);
  };

  window.__DR_PANEL_INTERNALS__ = {
    STATE,
    pollOnce,
    startPolling,
    stopPolling,
    selectRun,
    renderDetail,
    safeRenderPane,
    isRetryablePollError,
    checkFrontendVersionUpdate,
    runStageBadge,
  };

  window.drOpenRunAndTab = async function (runId, subTab) {
    if (typeof window.switchCostWorkspace === 'function') {
      window.switchCostWorkspace('drawing_reader');
    }
    if (!STATE.initialized) {
      STATE.initialized = true;
      mountShell();
    }
    await loadRuns(false);
    if (runId) {
      await selectRun(runId);
    }
    if (subTab && typeof switchSubTab === 'function') {
      switchSubTab(subTab);
    }
  };
})();
