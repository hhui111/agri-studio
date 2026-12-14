// 风暴 AI · 多AI头脑风暴圆桌 —— 独立 tab JS（不接入任何主业务）
// 圆桌成员 = 网页版免费AI（豆包/Kimi/Gemini...），持久化登录态白嫖。
// 运行历史由后端审计日志持久化，刷新后仍可查看和恢复。
(function () {
  window._brainstormMembers = window._brainstormMembers || [];
  window._brainstormSelected = window._brainstormSelected || {};   // {ai: true}
  window._brainstormThread = window._brainstormThread || [];        // 讨论气泡
  window._brainstormHistory = window._brainstormHistory || [];

  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  function safeUrl(s) {
    const raw = String(s || '').trim();
    return /^https?:\/\//i.test(raw) ? esc(raw) : '';
  }

  function renderSourceLinks(sources, answerUrl) {
    const links = (sources || []).map(src => {
      const url = safeUrl(src && src.url);
      if (!url) return '';
      return `<a href="${url}" target="_blank" rel="noopener noreferrer" style="color:var(--accent2);text-decoration:underline">🔗 ${esc((src && src.title) || '来源')}</a>`;
    }).filter(Boolean);
    const original = safeUrl(answerUrl);
    if (original) {
      links.push(`<a href="${original}" target="_blank" rel="noopener noreferrer" style="color:var(--accent);text-decoration:underline">↗ 打开原回答核实</a>`);
    }
    if (!links.length) {
      return `<div style="margin-top:9px;padding-top:8px;border-top:1px dashed var(--border);font-size:11px;color:#f59e0b">⚠️ 未提取到可点击引用，此内容仅作为模型观点，不视为事实依据。</div>`;
    }
    return `<div style="margin-top:9px;padding-top:8px;border-top:1px dashed var(--border);font-size:11px;display:flex;flex-wrap:wrap;gap:8px"><span style="color:var(--dim)">来源/依据：</span>${links.join('')}</div>`;
  }

  // ---------- 圆桌成员 ----------
  window.brainstormRefreshMembers = async function () {
    const box = document.getElementById('brainstormMembers');
    safeSetHTML(box, '<span style="color:var(--dim); font-size:13px">加载中…</span>');
    try {
      const res = await api('brainstorm_ai_status', {});
      window._brainstormMembers = (res && res.members) || [];
      window._brainstormRouter = (res && res.router) || {};
      // 默认勾选整轮实测通过的稳定成员；其余可用成员仍允许手动勾选。
      window._brainstormMembers.forEach(m => {
        if (window._brainstormSelected[m.ai] === undefined) {
          window._brainstormSelected[m.ai] = !!m.available && !!m.recommended;
        }
      });
      renderMembers();
    } catch (e) {
      safeSetHTML(box, '<span style="color:#f87171; font-size:13px">加载成员失败：' + esc(e) + '</span>');
    }
  };

  function renderMembers() {
    const box = document.getElementById('brainstormMembers');
    if (!box) return;
    const ms = window._brainstormMembers;
    if (!ms || !ms.length) {
      safeSetHTML(box, '<span style="color:var(--dim); font-size:13px">暂无可用成员</span>');
      return;
    }
    safeSetHTML(box, ms.map(m => {
      const sel = !!window._brainstormSelected[m.ai]
      const avail = !!m.available
      const dot = avail ? '🟢' : '⚪'
      const chipBg = sel && avail ? 'rgba(56,189,248,0.15)' : 'rgba(255,255,255,0.04)'
      const chipBorder = sel && avail ? 'rgba(56,189,248,0.5)' : 'var(--border)'
      const loginBtn = avail ? '' :
        `<button class="btn btn-secondary" style="padding:2px 8px; font-size:11px; margin-left:6px" onclick="brainstormLogin('${m.ai}')">🔐 登录</button>`
      const cursor = avail ? 'pointer' : 'not-allowed'
      const opacity = avail ? '1' : '0.6'
      return `<div style="display:flex; align-items:center; gap:6px; padding:7px 12px; border-radius:20px; background:${chipBg}; border:1px solid ${chipBorder}; opacity:${opacity}">
        <label style="display:flex; align-items:center; gap:6px; cursor:${cursor}; font-size:13px">
          <input type="checkbox" ${sel && avail ? 'checked' : ''} ${avail ? '' : 'disabled'} onchange="brainstormToggleMember('${m.ai}', this.checked)">
          <span>${dot} ${esc(m.name)}${m.recommended ? ' · 稳定' : ''}</span>
        </label>${loginBtn}
      </div>`
    }).join(''));
  }

  window.brainstormToggleMember = function (ai, checked) {
    window._brainstormSelected[ai] = checked;
  };

  window.brainstormRefreshHistory = async function () {
    const box = document.getElementById('brainstormHistory');
    safeSetHTML(box, '<span style="color:var(--dim);font-size:12px">加载中…</span>');
    try {
      const res = await api('brainstorm_history', { limit: 30 });
      window._brainstormHistory = (res && res.history) || [];
      renderHistory();
    } catch (e) {
      safeSetHTML(box, '<span style="color:#f87171;font-size:12px">历史加载失败：' + esc(e) + '</span>');
    }
  };

  function renderHistory() {
    const box = document.getElementById('brainstormHistory');
    if (!box) return;
    const rows = window._brainstormHistory || [];
    if (!rows.length) {
      safeSetHTML(box, '<span style="color:var(--dim);font-size:12px">暂无历史记录</span>');
      return;
    }
    safeSetHTML(box, rows.map((row, index) => {
      const ts = esc(String(row.ts || '').replace('T', ' ').slice(0, 19))
      const detail = row.has_full_result ? '可恢复完整回答' : '旧记录仅含运行摘要'
      const results = (row.responses || []).map(r => {
        const color = r.success ? '#34d399' : '#f87171'
        const text = r.success
          ? ((r.answer || '').trim() || `已响应，旧日志只保存了 ${r.answer_chars || 0} 字长度`)
          : (r.error || '未返回有效内容')
        return `<div style="padding:8px 10px;border-radius:8px;background:rgba(255,255,255,.035);border:1px solid var(--border)">
          <div style="font-size:11px;font-weight:700;color:${color}">${r.success ? '🟢' : '🔴'} ${esc(r.name || r.ai)} · ${r.elapsed || '?'}s</div>
          <div style="font-size:11px;color:var(--dim);margin-top:4px;white-space:pre-wrap;word-break:break-word;max-height:130px;overflow:auto">${esc(text)}</div>
        </div>`
      }).join('')
      return `<details style="border:1px solid var(--border);border-radius:10px;background:rgba(255,255,255,.025);padding:10px 12px">
        <summary style="cursor:pointer;list-style:none">
          <div style="display:flex;justify-content:space-between;gap:12px;align-items:flex-start">
            <div style="min-width:0">
              <div style="font-size:13px;color:var(--text);white-space:pre-wrap;word-break:break-word">${esc(row.prompt || '未命名问题')}</div>
              <div style="font-size:10px;color:var(--dim);margin-top:4px">${ts} · ${row.ok_count || 0}/${row.member_count || 0} 响应 · ${detail}</div>
            </div>
            <div style="display:flex;gap:6px;flex:0 0 auto">
              <button class="btn btn-secondary" onclick="event.preventDefault();brainstormOpenHistory(${index})" style="padding:4px 8px;font-size:10px">打开结果</button>
              <button class="btn btn-secondary" onclick="event.preventDefault();brainstormDeleteHistory('${esc(row.id)}')" style="padding:4px 8px;font-size:10px;color:#f87171">删除</button>
            </div>
          </div>
        </summary>
        <div style="margin-top:10px;display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:7px">
          ${results || '<span style="font-size:11px;color:var(--dim)">该旧记录没有成员明细</span>'}
        </div>
        ${row.summary ? `<div style="margin-top:9px;padding:10px;border-radius:8px;background:rgba(56,189,248,.08);font-size:12px;line-height:1.6;white-space:pre-wrap"><b>豆包汇总：</b>\n${esc(row.summary)}</div>` : ''}
      </details>`
    }).join(''));
  }

  window.brainstormDeleteHistory = async function (id) {
    if (!id || !await confirm('确定删除这条 AI 风暴历史？删除记录会进入本地归档，可人工恢复。')) return;
    const res = await api('brainstorm_history_delete', { id: id });
    if (!res || !res.success) {
      alert('删除失败：' + ((res && res.error) || '未知错误'));
      return;
    }
    brainstormRefreshHistory();
  };

  window.brainstormDeleteAllHistory = async function () {
    if (!await confirm('确定清空全部 AI 风暴历史？原始记录会进入本地归档。')) return;
    const res = await api('brainstorm_history_delete', { all: true });
    if (!res || !res.success) {
      alert('清空失败：' + ((res && res.error) || '未知错误'));
      return;
    }
    window._brainstormThread = [];
    renderThread();
    brainstormRefreshHistory();
  };

  window.brainstormOpenHistory = function (index) {
    const row = (window._brainstormHistory || [])[index];
    if (!row) return;
    const responses = (row.responses || []).filter(r => r.success && (r.answer || '').trim());
    window._brainstormThread = [
      { type: 'question', text: row.prompt || '' },
      {
        type: 'round', responses: responses, summary: row.summary || '',
        summary_engine: row.summary_engine || {},
        failures: (row.responses || []).filter(r => !r.success).map(r => ({
          ai: r.ai, name: r.name, error: r.error || '未返回有效内容'
        })),
        verification_sources: row.verification_sources || [],
        basis_ais: responses.map(r => ({ ai: r.ai, name: r.name })),
        member_count: row.member_count || 0, ok_count: row.ok_count || 0,
        elapsed: row.elapsed
      }
    ];
    renderThread();
    const status = document.getElementById('brainstormStatus');
    if (status) status.textContent = row.has_full_result
      ? '已打开历史完整结果'
      : '已打开旧历史；当时只保存运行摘要，完整回答无法恢复';
  };

  window.brainstormLogin = async function (ai) {
    const status = document.getElementById('brainstormStatus');
    if (status) status.textContent = '正在打开 ' + ai + ' 登录窗口…';
    try {
      const res = await api('brainstorm_ai_login', { ai: ai });
      if (res && res.success) {
        if (status) status.textContent = res.message || '登录窗口已打开，完成登录后等待自动刷新…';
        alert((res.message || '登录窗口已在终端打开') + '\n\n完成登录后，本页面会自动刷新成员列表。');
        // 登录完成后，5秒后自动刷新成员（等用户操作完回来状态已经更了）
        setTimeout(() => { brainstormRefreshMembers(); }, 5000);
      } else {
        if (status) status.textContent = '登录启动失败：' + ((res && res.error) || '');
      }
    } catch (e) {
      if (status) status.textContent = '登录启动错误：' + e;
    }
  };

  // ---------- 讨论区 ----------
  function renderThread() {
    const box = document.getElementById('brainstormThread');
    if (!box) return;
    const empty = document.getElementById('brainstormEmpty');
    const th = window._brainstormThread;
    box.querySelectorAll('.bs-item').forEach(el => el.remove());
    if (!th.length) { if (empty) empty.style.display = 'block'; return; }
    if (empty) empty.style.display = 'none';

    th.forEach(item => {
      const wrap = document.createElement('div');
      wrap.className = 'bs-item';
      if (item.type === 'question') {
        wrap.style.cssText = 'display:flex; justify-content:flex-end';
        safeSetHTML(wrap, `<div style="max-width:82%; padding:10px 14px; border-radius:12px; border-bottom-right-radius:4px; background:linear-gradient(135deg,#2563eb,#3b82f6); color:#fff; font-size:14px; line-height:1.6; white-space:pre-wrap; word-break:break-word">
          <div style="font-size:11px; opacity:0.75; margin-bottom:4px">辉哥</div>${esc(item.text)}</div>`);
      } else if (item.type === 'round') {
        // 多AI回答 + 汇总
        const cards = (item.responses || []).filter(r => r.success && (r.answer || '').trim()).map(r => {
          const ok = r.success && (r.answer || '').trim();
          const head = `<div style="font-size:12px; font-weight:700; color:${ok ? 'var(--accent2)' : '#f87171'}; margin-bottom:6px">${ok ? '🟢' : '🔴'} ${esc(r.name || r.ai)}${r.elapsed ? ' · ' + r.elapsed + 's' : ''}</div>`;
          const bodyTxt = esc(r.answer);
          const sourceHtml = renderSourceLinks(r.sources, r.answer_url);
          return `<div style="flex:1 1 260px; min-width:240px; padding:12px; border-radius:10px; background:rgba(255,255,255,0.04); border:1px solid var(--border); font-size:13px; line-height:1.6; white-space:pre-wrap; word-break:break-word; max-height:390px; overflow-y:auto">${head}${bodyTxt}${sourceHtml}</div>`;
        }).join('');
        const failureCards = (item.failures || []).map(r => {
          return `<div style="flex:1 1 260px;min-width:240px;padding:12px;border-radius:10px;background:rgba(248,113,113,.07);border:1px solid rgba(248,113,113,.35);font-size:12px;line-height:1.6;word-break:break-word">
            <div style="font-weight:700;color:#f87171;margin-bottom:5px">🔴 ${esc(r.name || r.ai)} 未产出</div>
            <div style="color:#fca5a5">${esc(r.error || '未返回有效内容')}</div>
          </div>`;
        }).join('');
        let sumHtml = '';
        if (item.summary && item.summary.trim()) {
          const basis = (item.basis_ais || []).map(x => esc(x.name || x.ai)).join('、');
          const verifyLinks = (item.verification_sources || []).map((src, idx) => {
            const url = safeUrl(src && src.url);
            if (!url) return '';
            return `<a href="${url}" target="_blank" rel="noopener noreferrer" style="color:var(--accent2);text-decoration:underline">[来源${idx + 1}] ${esc(src.title || '核实来源')}</a>`;
          }).filter(Boolean).join('<br>');
          const engine = item.summary_engine || {};
          const engineName = (engine.via === 'cliproxyapi' || engine.via === 'omniroute')
            ? `CLIProxyAPI · ${esc(engine.model || engine.requested_model || 'Gemini Flash')}`
            : (engine.via === 'doubao_fallback' ? '豆包兜底' : '智能路由');
          sumHtml = `<div style="margin-top:12px; padding:14px; border-radius:12px; background:rgba(56,189,248,0.08); border:1px solid rgba(56,189,248,0.35); font-size:14px; line-height:1.7; white-space:pre-wrap; word-break:break-word">
            <div style="font-size:12px; font-weight:700; color:var(--accent); margin-bottom:8px">🎯 ${engineName}主持人 · 综合方案</div>${esc(item.summary)}
            <div style="margin-top:10px;padding-top:9px;border-top:1px dashed rgba(56,189,248,0.35);font-size:11px;color:var(--dim)">综合依据 AI：${basis || '未标注'}</div>
            <div style="margin-top:6px;font-size:11px;line-height:1.8">${verifyLinks || '<span style="color:#f59e0b">⚠️ 未检索到可点击外部来源，汇总中的事实需人工复核。</span>'}</div>
          </div>`;
        }
        wrap.style.cssText = 'display:flex; flex-direction:column; gap:0';
        safeSetHTML(wrap, `<div style="font-size:11px; color:var(--dim); margin-bottom:6px">🪑 圆桌讨论（${item.ok_count || 0}/${item.member_count || 0} 位 AI 响应 · 共 ${item.elapsed || '?'}s）</div>
          <div style="display:flex; flex-wrap:wrap; gap:10px">${cards}${failureCards}${(!cards && !failureCards) ? '<span style="color:#f87171;font-size:13px">本轮未收到有效观点</span>' : ''}</div>${sumHtml}`);
      }
      box.appendChild(wrap);
    });
    box.scrollTop = box.scrollHeight;
  }

  window.brainstormRoundtable = async function () {
    const input = document.getElementById('brainstormInput');
    const btn = document.getElementById('brainstormSendBtn');
    const status = document.getElementById('brainstormStatus');
    if (!input) return;
    const prompt = input.value.trim();
    if (!prompt) { input.focus(); return; }

    const ais = window._brainstormMembers.filter(m => window._brainstormSelected[m.ai] && m.available).map(m => m.ai);
    if (!ais.length) { alert('请至少勾选一个可用的圆桌成员（🟢）。'); return; }

    window._brainstormThread.push({ type: 'question', text: prompt });
    renderThread();
    input.value = '';
    if (btn) { btn.disabled = true; btn.textContent = '⏳ 讨论中…'; }
    if (status) status.textContent = ais.length + ' 位 AI 正在并行思考（约 20-70s）…';

    const summarize = !!(document.getElementById('brainstormSummarize') || {}).checked;
    try {
      const res = await api('brainstorm_roundtable', { prompt: prompt, ais: ais, summarize: summarize });
      if (res && res.success) {
        window._brainstormThread.push({
          type: 'round',
          responses: res.responses || [],
          failures: res.failures || [],
          summary: res.summary || '',
          summary_engine: res.summary_engine || {},
          verification_sources: res.verification_sources || [],
          basis_ais: res.basis_ais || [],
          member_count: res.member_count, ok_count: res.ok_count, elapsed: res.elapsed
        });
        if (status) status.textContent = '完成 · ' + (res.ok_count || 0) + '/' + (res.member_count || 0) + ' 响应 · ' + (res.elapsed || '?') + 's';
        brainstormRefreshHistory();
      } else {
        if (status) status.textContent = '出错：' + ((res && res.error) || '');
        alert('圆桌讨论失败：' + ((res && res.error) || '未知错误'));
      }
    } catch (e) {
      if (status) status.textContent = '网络错误：' + e;
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '💥 开始圆桌讨论'; }
      renderThread();
      input.focus();
    }
  };

  window.brainstormClear = function () {
    window._brainstormThread = [];
    renderThread();
    const status = document.getElementById('brainstormStatus');
    if (status) status.textContent = '';
  };

  window.initBrainstormTab = function () {
    renderThread();
    brainstormRefreshMembers();
    brainstormRefreshHistory();
    const input = document.getElementById('brainstormInput');
    if (input && !input._bsBound) {
      input._bsBound = true;
      input.addEventListener('keydown', function (e) {
        if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
          e.preventDefault();
          window.brainstormRoundtable();
        }
      });
    }
    input.focus();
  };
})();
