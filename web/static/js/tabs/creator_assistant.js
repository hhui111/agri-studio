/*
 * 短视频运营助手 · 前端交互（v1.0）
 *
 * 三张卡：诊断 / 选题 / 送生产
 * 五区块：今日助手 / 流量急诊室 / 选题参谋 / 发布复盘 / 账号档案
 *
 * 不改动 creator.js 已有 API，只挂在 window.* 上供 HTML onclick 调用。
 */

(function () {
  const state = {
    lastDiagnose: null,
    lastTopics: null,
    selectedTopicIndex: 0,
    reviews: [],
  };

  function esc(s) {
    if (s == null) return '';
    return String(s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  // 复用 core.js 的 creatorApi（如果存在），否则自己发起 fetch
  async function callApi(action, data) {
    if (typeof creatorApi === 'function') {
      return await creatorApi(action, data || {});
    }
    const resp = await fetch('/api', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, ...data }),
    });
    return await resp.json();
  }

  const accountFallbackNames = {
    douyin_1: '🎵 芋灵辉·农业信息咨询中心',
    douyin_2: '🎵 芋灵辉:农业信息',
    douyin_3: '🎵 芋灵辉·农业信息咨询',
    wechat_1: '💚 芋灵辉.农业信息咨询中心',
    wechat_2: '💚 芋灵辉农业信息',
    wechat_3: '💚 芋灵辉.农业信息咨询',
  };

  function currentSelection() {
    if (typeof window.getCurrentCreatorSelection === 'function') {
      return window.getCurrentCreatorSelection();
    }
    return { platform: 'douyin', accountId: '1', accountKey: 'douyin_1', name: '芋灵辉·农业信息咨询中心', health: {} };
  }

  function updateCurrentAccountUI(selection) {
    const s = selection || currentSelection();
    const key = s.accountKey || `${s.platform}_${s.accountId}`;
    const rawName = String(s.name || accountFallbackNames[key] || key).replace(/^(🎵|💚)\s*/, '');
    const label = `${s.platform === 'wechat' ? '💚' : '🎵'} ${rawName}`;
    const current = document.getElementById('assist-current-account');
    const health = document.getElementById('assist-current-account-health');
    const topicSummary = document.getElementById('assist-topic-summary');
    const topicAccount = document.getElementById('assist-topic-account');
    if (current) current.textContent = label;
    if (topicAccount) topicAccount.textContent = label;
    if (topicSummary && !state.lastTopics) topicSummary.textContent = `当前：${label}`;
    if (health) {
      const risk = s.health?.risk || 'unknown';
      health.textContent = risk === 'high' ? '高风险' : risk === 'medium' ? '需关注' : risk === 'low' ? '正常' : '等待数据';
      health.className = `status ${risk === 'high' ? 'error' : risk === 'medium' ? 'warning' : risk === 'low' ? 'success' : 'info'}`;
      health.style.cssText = 'margin:0;font-size:10px;';
    }
  }

  function openResultDrawer(id) {
    const drawer = document.getElementById(id);
    if (drawer) drawer.open = true;
  }

  window.assistantOpenAccountArchive = function () {
    const archive = document.getElementById('creator-account-archive');
    if (!archive) return;
    archive.open = true;
    archive.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  window.assistantOpenPushMechanismDrawer = function () {
    const archive = document.getElementById('creator-account-archive');
    if (archive) archive.open = true;
    const pm = document.getElementById('creator-push-mechanism-drawer');
    if (pm) {
      pm.open = true;
      pm.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  // ============ 卡1：诊断 ============
  window.assistantRunDiagnose = async function () {
    const spin = document.getElementById('assist-diag-spinner');
    const sum = document.getElementById('assist-diag-summary');
    const panel = document.getElementById('assist-diagnose-panel');
    if (spin) spin.style.display = 'inline-block';
    if (sum) sum.textContent = '诊断中...';
    try {
      const r = await callApi('creator_diagnose_recent3', {});
      if (!r || !r.accounts) {
        if (sum) sum.textContent = '❌ 诊断失败：' + (r && r.error ? r.error : '无数据');
        return;
      }
      state.lastDiagnose = r;
      renderDiagnosePanel(r);
      openResultDrawer('assist-diagnose-results');
      const cnt = Object.values(r.accounts).filter((a) => a.success).length;
      const bad = Object.values(r.accounts).filter(
        (a) => a.success && (a.primary_verdict?.severity || 0) >= 2
      ).length;
      if (sum)
        safeSetHTML(sum, `✅ 已诊断 <b>${cnt}</b>/6 个号 · <span style="color:${bad ? 'var(--danger)' : 'var(--success)'};">${bad} 个需紧急处理</span>`);
    } catch (e) {
      if (sum) sum.textContent = '❌ 诊断异常：' + e.message;
    } finally {
      if (spin) spin.style.display = 'none';
    }
  };

  function renderDiagnosePanel(r) {
    const panel = document.getElementById('assist-diagnose-panel');
    if (!panel) return;
    const accs = r.accounts || {};
    const order = ['douyin_1', 'douyin_2', 'douyin_3', 'wechat_1', 'wechat_2', 'wechat_3'];
    const cards = order
      .map((key) => {
        const acc = accs[key];
        if (!acc) return '';
        return renderDiagnoseCard(key, acc);
      })
      .join('');
    safeSetHTML(
      panel,
      cards || '<div style="text-align:center;color:var(--dim);padding:20px;">暂无诊断结果</div>'
    );
  }

  function renderDiagnoseCard(key, acc) {
    const platform = key.split('_')[0];
    const aid = key.split('_')[1];
    const platLabel = platform === 'douyin' ? '🎵 抖音' : '💚 视频号';
    // 优先用后端返回的真实 account_name，其次 fallback map（不带 emoji），最后 key
    const fallback = (accountFallbackNames[key] || key).replace(/^(🎵|💚)\s*/, '');
    const name = acc?.account_name || fallback;
    const verdicts = acc.verdicts || [];
    const score = acc.total_score || 0;
    const dims = acc.five_dims || {};
    const bl = acc.business_layers || {};
    const snap = acc.metrics_snapshot || {};
    const tops = acc.top_videos || [];

    // 颜色带
    const bandColor = (s) => (s >= 70 ? 'var(--success)' : s >= 40 ? 'var(--warning)' : 'var(--danger)');
    const dimHtml = Object.entries(dims)
      .map(
        ([n, d]) => `
        <div style="text-align:center;">
          <div style="font-size:10px; color:var(--dim);">${esc(n)}</div>
          <div style="font-size:18px; font-weight:bold; color:${bandColor(d.score)};">${d.score}</div>
          <div style="font-size:9px; color:var(--dim);">${esc(d.metric)}</div>
        </div>`
      )
      .join('');

    const verdictHtml = verdicts
      .map((v) => {
        const colorMap = {
          danger: 'rgba(248,113,113,0.15)',
          warning: 'rgba(251,191,36,0.15)',
          info: 'rgba(56,189,248,0.15)',
          success: 'rgba(74,222,128,0.15)',
          muted: 'rgba(148,163,184,0.15)',
        };
        const bg = colorMap[v.color] || 'rgba(148,163,184,0.10)';
        const actions = (v.actions || []).map((a) => `<li>${esc(a)}</li>`).join('');
        return `
          <div style="background:${bg}; border-radius:8px; padding:10px 12px; margin-top:8px;">
            <div style="font-size:13px; font-weight:600; margin-bottom:4px;">${esc(v.label)}</div>
            <div style="font-size:11px; color:var(--dim); margin-bottom:6px;">证据：${esc(v.evidence)}</div>
            <ul style="margin:4px 0 0 18px; padding:0; font-size:11px; line-height:1.6;">${actions}</ul>
          </div>`;
      })
      .join('');

    const topsHtml =
      tops.length === 0
        ? '<div style="font-size:11px;color:var(--dim);">暂无 TOP 作品数据</div>'
        : tops
            .map(
              (t) => `<div style="font-size:11px; padding:4px 0; border-bottom:1px dashed var(--border);">🎬 ${esc(t.title)}</div>`
            )
            .join('');

    const ap = acc.algo_prescription || {};
    const apMetrics = (ap.focus_metrics || [])
      .map(
        (m) =>
          `<span style="font-size:10px; padding:1px 6px; border-radius:4px; background:rgba(45,212,191,0.15); color:#2dd4bf; border:1px solid rgba(45,212,191,0.35);">${esc(m)}</span>`
      )
      .join('');
    const apActions = (ap.algo_actions || [])
      .map((a) => `<li style="margin-bottom:3px;">${esc(a)}</li>`)
      .join('');
    const algoPrescHtml = ap.core_formula
      ? `
        <div style="background:rgba(45,212,191,0.07); border:1px solid rgba(45,212,191,0.28); border-radius:8px; padding:10px 12px; margin-top:8px;">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; margin-bottom:4px;">
            <span style="font-size:12px; font-weight:700; color:#2dd4bf;">📡 平台最新推荐算法专属处方（${esc(ap.platform_title || '')} · 基线 ${esc(ap.updated_at || '最新')}）</span>
            <div style="display:flex; gap:4px; flex-wrap:wrap;">${apMetrics}</div>
          </div>
          <div style="font-size:11px; color:#cbd5e1; margin-bottom:4px;"><b>算法机理诊断：</b>${esc(ap.diagnosis_insight || ap.core_formula)}</div>
          <ul style="margin:4px 0 0 18px; padding:0; font-size:11px; color:#e2e8f0; line-height:1.55;">${apActions}</ul>
        </div>`
      : '';

    const businessHtml = Object.entries(bl)
      .map(
        ([k, v]) => `
        <div style="font-size:10px; padding:4px 6px; background:var(--card2); border-radius:4px;">
          <span style="color:var(--accent);">${esc(k.split('_')[0])}</span> ${esc(v.label)}: 
          <b>${esc((v.metrics || []).join(' / '))}</b>
          ${v.note ? `<span style="color:${(v.note || '').includes('✅') ? '#4ade80' : 'var(--warning)'};"> ${esc(v.note)}</span>` : ''}
        </div>`
      )
      .join('');

    const primaryColor = bandColor(score);

    return `
      <div class="step" style="margin:0; padding:14px; border-left:4px solid ${primaryColor};">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:10px;">
          <div>
            <span style="font-size:14px; font-weight:600;">${platLabel} · ${esc(name)}</span>
            <span style="font-size:11px; color:var(--dim); margin-left:8px;">总分 <b style="color:${primaryColor};">${score}</b>/100</span>
          </div>
          <div style="display:flex; gap:6px;">
            <button class="btn btn-secondary btn-small" onclick="selectCreatorAccount('${platform}','${aid}')" style="font-size:10px;padding:2px 8px;">查看档案</button>
            <button class="btn btn-primary btn-small" onclick="assistantProposeTopicsFor('${platform}','${aid}')" style="font-size:10px;padding:2px 8px;">🎯 出题</button>
            <button class="btn btn-secondary btn-small" onclick="assistantToggleTrend('${platform}','${aid}')" style="font-size:10px;padding:2px 8px;" title="14 天分数走势">📈 走势</button>
          </div>
        </div>

        <!-- Q: 分数走势图（默认隐藏） -->
        <div id="trend-${platform}-${aid}" style="display:none; margin-bottom:8px; padding:6px; background:var(--card2); border-radius:6px;">
          <img src="" alt="走势" style="max-width:100%; display:block;" />
        </div>

        <!-- 五维评分 -->
        <div style="display:grid; grid-template-columns:repeat(5,1fr); gap:6px; padding:8px; background:var(--card2); border-radius:6px; margin-bottom:8px;">
          ${dimHtml}
        </div>

        <!-- 业务转化三层 -->
        <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:8px;">
          ${businessHtml}
        </div>

        <!-- 诊断结论 -->
        ${verdictHtml}

        <!-- 平台最新算法专属处方 -->
        ${algoPrescHtml}

        <!-- TOP 作品 -->
        <details style="margin-top:8px;">
          <summary style="cursor:pointer; font-size:11px; color:var(--dim);">📽️ TOP 作品参考</summary>
          <div style="margin-top:6px;">${topsHtml}</div>
        </details>
      </div>
    `;
  }

  // ============ 卡2：选题参谋 ============
  window.assistantProposeTopics = async function () {
    const selection = currentSelection();
    await assistantProposeTopicsFor(selection.platform, selection.accountId);
  };

  window.assistantProposeTopicsFor = async function (platform, aid, ylhId) {
    const spin = document.getElementById('assist-topic-spinner');
    const sum = document.getElementById('assist-topic-summary');
    const acctEl = document.getElementById('assist-topic-account');
    if (acctEl) {
      acctEl.textContent = accountFallbackNames[`${platform}_${aid}`] || `${platform}_${aid}`;
    }
    if (spin) spin.style.display = 'inline-block';
    if (sum) sum.textContent = '生成中...';
    try {
      const targetYlh = ylhId || (window.STUDIO_FOCUS && (window.STUDIO_FOCUS.ylh_id || window.STUDIO_FOCUS.target_ylh)) || '';
      const r = await callApi('creator_topic_propose3', { platform, account_id: aid, ylh_id: targetYlh });
      if (!r || !r.success) {
        if (sum) sum.textContent = '❌ ' + (r?.error || '生成失败');
        return;
      }
      r.platform = platform;
      r.account_id = aid;
      r.ylh_id = targetYlh;
      state.lastTopics = r;
      state.selectedTopicIndex = 0;
      renderTopicPanel(r);
      openResultDrawer('assist-topic-results');
      safeSetHTML(sum, `✅ 已生成 <b>${r.candidates.length}</b> 条候选，核心话题：<b>${esc(r.core_topic)}</b>`);
      const btn = document.getElementById('btn-assist-send');
      if (btn) {
        btn.disabled = false;
        btn.textContent = '🚀 送第 1 条到生产';
      }
    } catch (e) {
      if (sum) sum.textContent = '❌ 异常：' + e.message;
    } finally {
      if (spin) spin.style.display = 'none';
    }
  };

  function renderTopicPanel(r) {
    const panel = document.getElementById('assist-topic-panel');
    if (!panel) return;
    const cands = r.candidates || [];
    if (!cands.length) {
      safeSetHTML(panel, '<div style="text-align:center;color:var(--dim);padding:20px;">暂无候选</div>');
      return;
    }
    const html = cands
      .map(
        (c, i) => `
      <div class="step" style="margin:0; padding:12px; ${i === state.selectedTopicIndex ? 'border-color:var(--accent); background:rgba(74,222,128,0.06);' : ''}">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:10px;">
          <div style="flex:1;">
            <div style="font-size:14px; font-weight:600; margin-bottom:6px;">
              #${c.rank} ${esc(c.title)}
              ${c.creative_angle === 'reverse_sourcing' ? '<span style="display:inline-block; font-size:10px; padding:1px 6px; border-radius:4px; background:rgba(245,158,11,0.18); color:#f59e0b; border:1px solid rgba(245,158,11,0.35); margin-left:6px; font-weight:normal;">🧭 反向寻源</span>' : ''}
              ${c.creative_angle === 'competitor_intercept' ? '<span style="display:inline-block; font-size:10px; padding:1px 6px; border-radius:4px; background:rgba(239,68,68,0.18); color:#ef4444; border:1px solid rgba(239,68,68,0.35); margin-left:6px; font-weight:normal;">🎯 截流痛点</span>' : ''}
              ${c.creative_angle === 'community_faq' ? '<span style="display:inline-block; font-size:10px; padding:1px 6px; border-radius:4px; background:rgba(59,130,246,0.18); color:#60a5fa; border:1px solid rgba(59,130,246,0.35); margin-left:6px; font-weight:normal;">💬 老乡实答</span>' : ''}
              ${c.ylh_id ? `<span style="display:inline-block; font-size:10px; font-family:monospace; padding:1px 6px; border-radius:4px; background:rgba(34,197,94,0.15); color:#22c55e; border:1px solid rgba(34,197,94,0.35); margin-left:6px; font-weight:normal;">🏷️ ${esc(c.ylh_id)}</span>` : ''}
            </div>
            <div style="font-size:11px; color:var(--dim); line-height:1.7;">
              <div>🎬 <b>钩子(前3s)：</b>${esc(c.hook_first3s)}</div>
              <div>📐 <b>结构：</b>${esc(c.structure)}</div>
              <div>🎯 <b>解决：</b>${esc(c.solves)}</div>
              <div>💡 <b>理由：</b>${esc(c.reason)}</div>
              <div style="color:var(--warning);">🩺 <b>命中：</b>${esc(c.source_signal || '')}</div>
              ${
                c.algo_guidance
                  ? `<div style="margin-top:6px; padding:8px 10px; border-radius:6px; background:rgba(45,212,191,0.08); border:1px solid rgba(45,212,191,0.28); color:#e2e8f0;">
                      <div style="font-weight:700; color:#2dd4bf; margin-bottom:3px;">📡 平台最新推荐算法与推流规范指导（${esc(c.algo_updated_at || '实时生效')}）</div>
                      <div>⚡ <b>主攻加权指标：</b>${(c.target_algo_metrics || []).map((m) => `<span style="display:inline-block;padding:0 5px;margin-right:4px;border-radius:3px;background:rgba(45,212,191,0.18);color:#5eead4;font-size:10px;">${esc(m)}</span>`).join('')}</div>
                      ${(c.seo_keywords || []).length ? `<div>🔍 <b>必埋搜索/垂直词：</b>${(c.seo_keywords || []).map((k) => `<code style="font-size:10px;padding:0 4px;margin-right:4px;background:rgba(59,130,246,0.18);color:#93c5fd;border-radius:3px;">#${esc(k)}</code>`).join('')}</div>` : ''}
                      <div>🧭 <b>推流动作要求：</b>${esc(c.algo_guidance)}</div>
                      ${c.compliance_redline ? `<div style="color:#fca5a5;font-size:10px;margin-top:2px;">🛡️ <b>合规红线：</b>${esc(c.compliance_redline)}</div>` : ''}
                    </div>`
                  : ''
              }
            </div>
          </div>
          <div style="display:flex; flex-direction:column; gap:4px;">
            <button class="btn btn-secondary btn-small" style="font-size:10px;padding:2px 8px;" onclick="assistantSelectTopic(${i})">${i === state.selectedTopicIndex ? '✓ 已选' : '选它'}</button>
            <button id="btn-inline-send-${i}" class="btn btn-primary btn-small" style="font-size:10px;padding:2px 8px;" onclick="assistantSendTopic(${i})">🚀 送生产</button>
          </div>
        </div>
      </div>`
      )
      .join('');
    safeSetHTML(panel, html);
  }

  window.assistantSelectTopic = function (i) {
    state.selectedTopicIndex = i;
    if (state.lastTopics) renderTopicPanel(state.lastTopics);
    const btn = document.getElementById('btn-assist-send');
    if (btn) btn.textContent = `🚀 送第 ${i + 1} 条到生产`;
  };

  // ============ 卡3：送生产 ============
  window.assistantSendTopSelected = async function () {
    await assistantSendTopic(state.selectedTopicIndex);
  };

  window.assistantSendTopic = async function (i) {
    if (!state.lastTopics || !state.lastTopics.candidates[i]) {
      alert('先生成选题');
      return;
    }
    const c = state.lastTopics.candidates[i];
    const sum = document.getElementById('assist-send-summary');
    const sendBtn = document.getElementById('btn-assist-send');
    const inlineBtn = document.getElementById('btn-inline-send-' + i);
    let sent = false;
    if (sum) sum.textContent = '发送中...';
    if (sendBtn) sendBtn.disabled = true;
    if (inlineBtn) { inlineBtn.disabled = true; inlineBtn.textContent = '发送中...'; }
    try {
      const r = await callApi('creator_send_topic_to_production', {
        platform: state.lastTopics.platform,
        account_id: state.lastTopics.account_id,
        title: c.title,
        hook_first3s: c.hook_first3s,
        structure: c.structure,
        solves: c.solves,
        ylh_id: (c && c.ylh_id) || (state.lastTopics && state.lastTopics.ylh_id) || '',
        verdict_id: (state.lastTopics && state.lastTopics.verdict_id) || '',
        algo_guidance: c.algo_guidance || '',
        target_algo_metrics: c.target_algo_metrics || [],
        seo_keywords: c.seo_keywords || [],
        compliance_redline: c.compliance_redline || '',
      });
      if (r && r.success) {
        sent = true;
        if (sum)
          safeSetHTML(sum, `✅ 已入队 · <span style="font-size:11px;">${esc(r.topic_id)}</span><br><span style="font-size:11px;color:var(--dim);">下一步：在【今日运营驾驶舱】触发编排消费</span>`);
        if (sendBtn) sendBtn.textContent = '✅ 已送入生产队列';
        if (inlineBtn) { inlineBtn.textContent = '✅ 已入队'; }
        alert(`✅ 选题《${esc(c.title || '')}》已入队\n下一步：在【今日运营驾驶舱】触发编排消费`);
      } else {
        if (sum) sum.textContent = '❌ ' + (r?.error || '发送失败');
        if (inlineBtn) { inlineBtn.disabled = false; inlineBtn.textContent = '🚀 送生产'; }
        alert('❌ 送生产失败：' + (r?.error || r?.message || '未知错误'));
      }
    } catch (e) {
      if (sum) sum.textContent = '❌ ' + (e?.message || '送生产异常');
      if (inlineBtn) { inlineBtn.disabled = false; inlineBtn.textContent = '🚀 送生产'; }
      alert('❌ 送生产异常：' + (e?.message || '未知错误'));
    } finally {
      if (sendBtn) sendBtn.disabled = sent;
    }
  };

  // ============ 复盘队列 ============
  window.assistantLoadReviews = async function () {
    const panel = document.getElementById('assist-review-panel');
    if (!panel) return;
    safeSetHTML(panel, '<div style="text-align:center;color:var(--dim);padding:12px;">加载中...</div>');
    try {
      const r = await callApi('creator_list_scheduled_reviews', {});
      const entries = (r && r.entries) || [];
      state.reviews = entries;
      if (!entries.length) {
        safeSetHTML(
          panel,
          '<div style="text-align:center;color:var(--dim);padding:16px;">暂无发布复盘任务。发布视频后可在此登记 2h/24h/72h 三次自动回访。</div>'
        );
        return;
      }
      const html = entries
        .map((e) => {
          const iconOK = (v) => (v ? '✅' : '⏳');
          const r2 = e.reviews?.['2h'];
          const r24 = e.reviews?.['24h'];
          const r72 = e.reviews?.['72h'];
          return `
          <div class="step" style="margin:0; padding:10px;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
              <div style="font-size:12px;">
                <b>${esc(e.platform)}·${esc(e.account_id)}</b> · ${esc(e.video_title || e.video_id || '未命名')}
                ${e.ylh_id ? `<span style="display:inline-block; font-size:10px; font-family:monospace; padding:1px 5px; border-radius:3px; background:rgba(34,197,94,0.15); color:#22c55e; border:1px solid rgba(34,197,94,0.3); margin-left:4px;">🏷️ ${esc(e.ylh_id)}</span>` : ''}
                <div style="font-size:10px; color:var(--dim);">发布于 ${esc(e.published_at)}</div>
              </div>
              <div style="font-size:10px; display:flex; gap:6px;">
                <span title="${esc(e.review_2h_at)}">${iconOK(r2)} 2h${r2 ? `(${r2.total_score}分)` : ''}</span>
                <span title="${esc(e.review_24h_at)}">${iconOK(r24)} 24h${r24 ? `(${r24.total_score}分)` : ''}</span>
                <span title="${esc(e.review_72h_at)}">${iconOK(r72)} 72h${r72 ? `(${r72.total_score}分)` : ''}</span>
              </div>
            </div>
            ${
              r72
                ? `<div style="font-size:10px; color:var(--dim); margin-top:6px;">📝 ${esc(r72.note)}</div>`
                : r24
                ? `<div style="font-size:10px; color:var(--dim); margin-top:6px;">📝 ${esc(r24.note)}</div>`
                : r2
                ? `<div style="font-size:10px; color:var(--dim); margin-top:6px;">📝 ${esc(r2.note)}</div>`
                : ''
            }
          </div>`;
        })
        .join('');
      safeSetHTML(panel, html);
    } catch (e) {
      panel.textContent = '❌ ' + (e?.message || '加载失败');
    }
  };

  window.assistantRunDueReviews = async function () {
    try {
      const r = await callApi('creator_run_due_reviews', {});
      if (r && r.success) {
        alert(`✅ 已跑 ${r.processed} 条到期复盘（总计队列 ${r.total_scheduled} 条）`);
        window.assistantLoadReviews();
      } else {
        alert('❌ ' + (r?.error || '失败'));
      }
    } catch (e) {
      alert('❌ ' + e.message);
    }
  };

  // 首次进入 tab 时自动加载复盘队列与选题看板
  const _origInit = window.initCreatorTab;
  window.initCreatorTab = async function () {
    if (typeof _origInit === 'function') await _origInit();
    try {
      await window.assistantLoadReviews();
    } catch (e) {
      /* ignore */
    }
    try {
      await window.assistantLoadTopicBoard();
    } catch (e) {
      /* ignore */
    }
  };

  // ============ J: UUID→slot 映射管理 ============
  window.assistantSlotMapLoad = async function () {
    const box = document.getElementById('slot-map-list');
    if (!box) return;
    safeSetHTML(box, '<div style="color:var(--dim);padding:8px;">加载中...</div>');
    try {
      const r = await callApi('creator_slot_map_get', {});
      if (!r || !r.success) {
        safeSetHTML(box, `<div style="color:var(--danger);">❌ ${r?.error || '加载失败'}</div>`);
        return;
      }
      const mapping = r.data?.mapping || {};
      const rows = Object.entries(mapping)
        .filter(([k]) => !k.startsWith('_')) // 过滤示例条目
        .map(([uuid, info]) => {
          const emoji = info.platform === 'douyin' ? '🎵' : '💚';
          return `
          <div style="display:flex; align-items:center; gap:8px; padding:6px 8px; border-bottom:1px dashed var(--border);">
            <code style="flex:2; font-size:10px; word-break:break-all;">${esc(uuid)}</code>
            <span style="flex:1;">${emoji} ${esc(info.platform)}·${esc(info.slot)}</span>
            <span style="flex:1; color:var(--dim); font-size:10px;">${esc(info.note || '')}</span>
            <button class="btn btn-secondary btn-small" onclick="assistantSlotMapDelete('${esc(uuid)}')" style="font-size:10px;padding:2px 8px;">🗑️</button>
          </div>`;
        })
        .join('');
      const fallback = r.data?.fallback_rule || '';
      safeSetHTML(
        box,
        rows || '<div style="color:var(--dim);padding:8px;">暂无映射 · 未配置时按【' + esc(fallback) + '】兜底</div>'
      );
    } catch (e) {
      box.textContent = '❌ ' + (e?.message || '加载失败');
    }
  };

  window.assistantSlotMapSave = async function () {
    const uuid = (document.getElementById('slot-uuid')?.value || '').trim();
    const platform = document.getElementById('slot-platform')?.value || 'douyin';
    const slot = document.getElementById('slot-num')?.value || '1';
    const note = (document.getElementById('slot-note')?.value || '').trim();
    const msg = document.getElementById('slot-map-msg');
    if (!uuid) {
      safeSetHTML(msg, '<span style="color:var(--danger);">❌ 请填写 UUID</span>');
      return;
    }
    if (msg) msg.textContent = '保存中...';
    try {
      const r = await callApi('creator_slot_map_upsert', { uuid, platform, slot, note });
      if (r?.success) {
        safeSetHTML(msg, `<span style="color:var(--success);">✅ ${esc(r.message || '已保存')}</span>`);
        // 清空表单
        ['slot-uuid', 'slot-note'].forEach((id) => {
          const el = document.getElementById(id);
          if (el) el.value = '';
        });
        await window.assistantSlotMapLoad();
      } else {
        safeSetHTML(msg, `<span style="color:var(--danger);">❌ ${esc(r?.error || '保存失败')}</span>`);
      }
    } catch (e) {
      if (msg) msg.textContent = '❌ ' + (e?.message || '操作失败');
    }
  };

  window.assistantSlotMapDelete = async function (uuid) {
    if (!await confirm(`确定删除映射 ${uuid} ?`)) return;
    try {
      const r = await callApi('creator_slot_map_delete', { uuid });
      if (r?.success) {
        await window.assistantSlotMapLoad();
      } else {
        alert('❌ ' + (r?.error || '删除失败'));
      }
    } catch (e) {
      alert('❌ ' + e.message);
    }
  };

  window.assistantSlotMapSyncFromMatrix = async function () {
    const msg = document.getElementById('slot-map-msg');
    if (msg) msg.textContent = '⏳ 从矩阵账号列表同步中...';
    try {
      const r = await callApi('creator_slot_map_sync_from_matrix', {});
      if (r?.success) {
        safeSetHTML(msg, `<span style="color:var(--success);">✅ ${esc(r.message)} · 矩阵共 ${r.total_matrix_accounts} 号</span>`);
        await window.assistantSlotMapLoad();
      } else {
        safeSetHTML(msg, `<span style="color:var(--danger);">❌ ${esc(r?.error || '同步失败')}</span>`);
      }
    } catch (e) {
      if (msg) msg.textContent = '❌ ' + (e?.message || '操作失败');
    }
  };

  // Q: 走势图 toggle
  window.assistantToggleTrend = function (platform, aid) {
    const box = document.getElementById(`trend-${platform}-${aid}`);
    if (!box) return;
    const img = box.querySelector('img');
    if (box.style.display === 'none') {
      // 加时间戳防缓存
      img.src = `/creator/trend.svg?platform=${encodeURIComponent(platform)}&account_id=${encodeURIComponent(aid)}&days=14&_ts=${Date.now()}`;
      box.style.display = 'block';
    } else {
      box.style.display = 'none';
    }
  };

  // BB: 热点趋势预测
  window.assistantOpenTrendForecast = async function () {
    try {
      const r = await callApi('creator_trend_forecast', { days: 14 });
      const rising = (r?.rising || []).map(t => `  ${t.trend} ${t.keyword} (近${t.count_late}条, 均赞${t.avg_digg_late})`).join('\n');
      const declining = (r?.declining || []).map(t => `  ${t.trend} ${t.keyword} (近${t.count_late}条)`).join('\n');
      const all = (r?.trends || []).slice(0, 15).map(t => `  ${t.trend} ${t.keyword}: 前${t.count_early}→后${t.count_late}, 均赞 ${t.avg_digg_early}→${t.avg_digg_late}`).join('\n');
      const html = `
<div id="trend-modal" style="position:fixed;top:0;left:0;width:100vw;height:100vh;background:rgba(0,0,0,0.7);z-index:9999;display:flex;align-items:center;justify-content:center;" onclick="if(event.target.id==='trend-modal')this.remove();">
  <div style="background:#1a1a2e;color:#eee;padding:20px;max-width:800px;width:90%;max-height:90vh;overflow:auto;border-radius:8px;border:1px solid #444;">
    <h2 style="margin-top:0;">🔮 热点趋势预测 · 近 ${r?.window_days || 14} 天</h2>
    <h3 style="color:#4caf50;">🚀 上升 / 🌊 新起（Top 5）</h3>
    <pre style="background:#111;padding:10px;border-radius:4px;white-space:pre-wrap;">${rising || '(无)'}</pre>
    <h3 style="color:#f44336;">📉 下降（Top 5）</h3>
    <pre style="background:#111;padding:10px;border-radius:4px;white-space:pre-wrap;">${declining || '(无)'}</pre>
    <h3 style="color:#888;">全部话题</h3>
    <pre style="background:#111;padding:10px;border-radius:4px;white-space:pre-wrap;font-size:11px;">${all || '(无)'}</pre>
    <p style="color:#888;font-size:12px;margin-top:12px;">数据源：scraped_videos.jsonl · 前 ${Math.floor((r?.window_days||14)/2)} 天 vs 后 ${Math.floor((r?.window_days||14)/2)} 天窗口对比</p>
    <button onclick="document.getElementById('trend-modal').remove()" style="margin-top:8px;padding:6px 16px;">关闭</button>
  </div>
</div>`;
      document.body.insertAdjacentHTML('beforeend', html);
    } catch (e) {
      alert('趋势预测失败: ' + e.message);
    }
  };

  // CC: 一键成组
  window.assistantBatchSendAll = async function () {
    if (!await confirm('确定为 6 号各自出 1 题送生产？\n（去重后自动挑 top1，共 6 条选题入队）')) return;
    try {
      const r = await callApi('creator_batch_send_all', { force: false });
      const results = r?.results || [];
      const succeed = r?.succeed || 0;
      const detail = results.map(x => {
        const icon = x.success ? '✅' : '❌';
        const name = x.account_name || `${x.platform}·${x.account_id}`;
        return `${icon} ${name}: ${x.title || x.reason || x.error || '-'}`;
      }).join('\n');
      alert(`🚀 一键成组完成\n\n成功: ${succeed}/6\n\n${detail}`);
    } catch (e) {
      alert('一键成组失败: ' + e.message);
    }
  };

  // T: 立即刷数 · 调 douyin-creator-cn/scripts/scrape_*.sh
  window.assistantRefreshDataNow = async function () {
    if (!await confirm('立即在后台触发抖音+视频号采集？\n每号约 30-60s，全部 6 号约 3-6 分钟。')) return;
    try {
      const r = await callApi('creator_refresh_data_now', { platform: 'both' });
      if (r?.success) {
        alert(`✅ ${r.message}\n\n已后台启动 ${r.started.length} 个采集任务。日志见 output/assistant/scrape_*.log`);
      } else {
        alert('❌ ' + (r?.error || '触发失败'));
      }
    } catch (e) {
      alert('❌ ' + e.message);
    }
  };

  // R: 总控指挥台
  window.assistantOpenCommandCenter = async function () {
    let modal = document.getElementById('cc-modal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'cc-modal';
      modal.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.75);z-index:9999;display:flex;align-items:flex-start;justify-content:center;padding:40px 20px;overflow-y:auto;';
      safeSetHTML(modal, `
        <div style="background:var(--card);border:1px solid var(--border);border-radius:12px;max-width:900px;width:100%;padding:20px;position:relative;">
          <button onclick="document.getElementById('cc-modal').remove()" style="position:absolute;top:10px;right:10px;background:transparent;border:0;color:var(--text);font-size:20px;cursor:pointer;">✕</button>
          <div id="cc-content" style="color:var(--text);"><div style="text-align:center;padding:40px;color:var(--dim);">⏳ 加载指挥台...</div></div>
        </div>`);
      document.body.appendChild(modal);
    }
    const content = modal.querySelector('#cc-content');
    try {
      const r = await callApi('creator_command_center', {});
      if (!r?.success) {
        safeSetHTML(content, `<div style="color:var(--danger);">❌ ${esc(r?.error || '加载失败')}</div>`);
        return;
      }
      const bandColor = (s) => (s >= 70 ? 'var(--success)' : s >= 40 ? 'var(--warning)' : 'var(--danger)');
      const accHtml = (r.accounts || []).map(a => {
        const emoji = a.account_key.startsWith('douyin') ? '🎵' : '💚';
        return `<div style="display:flex;justify-content:space-between;align-items:center;padding:8px;border-bottom:1px dashed var(--border);">
          <span>${emoji} ${esc(a.account_name)}</span>
          <span style="color:${bandColor(a.score)};font-weight:bold;">${a.score}/100  ${esc(a.verdict_label || '')}</span>
        </div>`;
      }).join('');
      const eventsHtml = (r.events_24h || []).length === 0
        ? '<div style="color:var(--dim);padding:8px;">24h 内暂无事件</div>'
        : r.events_24h.map(e => `<div style="font-size:11px;padding:4px 8px;border-bottom:1px dashed var(--border);">
            <span style="color:var(--dim);">${esc((e.ts || '').slice(11, 16))}</span>
            <span style="color:var(--accent);margin-left:8px;">${esc(e.stage)}</span>
            <span style="margin-left:8px;">${esc(e.title || e.topic_id || '')}</span>
          </div>`).join('');
      const q = r.queue || {};
      const cronRows = (r.cron_jobs && r.cron_jobs.length) ? r.cron_jobs : Object.entries(r.cron_jobs_map || {}).map(([id, name]) => ({
        id, name, verdict: 'unknown', verdict_label: '未知', last_run_at: '', reasons: ['无实时状态'],
      }));
      const cronMark = (verdict) => {
        if (verdict === 'ok') return { icon: '●', color: '#34d399' };
        if (verdict === 'false_success' || verdict === 'narrative') return { icon: '●', color: '#fb923c' };
        if (verdict === 'failed') return { icon: '●', color: '#f87171' };
        if (verdict === 'stale') return { icon: '●', color: '#fbbf24' };
        return { icon: '○', color: '#94a3b8' };
      };
      const cronHtml = cronRows.map(job => {
        const mark = cronMark(job.verdict);
        const why = (job.reasons && job.reasons[0]) ? ` · ${esc(job.reasons[0])}` : '';
        return `<div style="font-size:11px;padding:4px 0;color:${mark.color}">${mark.icon} ${esc(job.verdict_label || job.verdict || '')} ${esc(job.name || '')} <code style="color:var(--dim);font-size:10px;">${esc(job.id || '')}</code><span style="color:var(--dim)">${job.last_run_at ? ' · ' + esc(String(job.last_run_at).slice(0, 16)) : ''}${why}</span></div>`;
      }).join('');
      const anomHtml = (r.anomaly?.alerts || []).length === 0
        ? `<div style="color:var(--dim);padding:8px;">${esc(r.anomaly?.history_size < 3 ? '预警需 3 天历史，当前 ' + r.anomaly?.history_size + ' 天' : '无异常')}</div>`
        : r.anomaly.alerts.map(a => `<div style="padding:8px;background:rgba(248,113,113,0.15);border-radius:6px;margin-bottom:6px;">
            <b>[${esc(a.type)}]</b> ${esc(a.account_key)} · ${a.current_score}分 · ${esc(a.message)}
          </div>`).join('');

      safeSetHTML(content, `
        <h2 style="margin:0 0 16px;font-size:18px;">🎯 矩阵快照</h2>
        <div style="font-size:11px;color:var(--dim);margin-bottom:16px;">生成时间：${esc(r.generated_at)}</div>

        <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;">
          <div>
            <h3 style="font-size:13px;color:var(--dim);margin:0 0 8px;">🎬 6 号健康度（按分排序）</h3>
            ${accHtml}
          </div>
          <div>
            <h3 style="font-size:13px;color:var(--dim);margin:0 0 8px;">📊 队列深度</h3>
            <div style="padding:8px;background:var(--card2);border-radius:6px;">
              <div>选题待消费：<b>${q.topic_pending || 0}</b> / 已消费：${q.topic_consumed || 0}</div>
              <div style="margin-top:6px;">复盘待执行：<b>${q.reviews_pending || 0}</b> / 已完成：${q.reviews_done || 0}</div>
              <div style="margin-top:6px;color:var(--dim);font-size:11px;">24h 事件：${r.events_24h_count || 0} 条</div>
            </div>
            <h3 style="font-size:13px;color:var(--dim);margin:16px 0 8px;">🕐 5 个 cron 任务</h3>
            ${cronHtml}
          </div>
        </div>

        <h3 style="font-size:13px;color:var(--dim);margin:16px 0 8px;">🚨 主动预警</h3>
        ${anomHtml}

        <h3 style="font-size:13px;color:var(--dim);margin:16px 0 8px;">🌊 24h 事件流（最近 20 条）</h3>
        <div style="max-height:250px;overflow-y:auto;background:var(--card2);border-radius:6px;">${eventsHtml}</div>

        <div style="margin-top:16px;text-align:center;">
          <button class="btn btn-primary btn-small" onclick="assistantOpenCommandCenter()">🔄 刷新</button>
        </div>`);
    } catch (e) {
      safeSetHTML(content, `<div style="color:var(--danger);padding:20px;">❌ ${esc(e.message)}</div>`);
    }
  };

  // ============ 周度经营 ROI 报表弹窗 ============
  window.assistantOpenWeeklyRoiModal = async function () {
    const modal = document.getElementById('assist-weekly-roi-modal');
    const body = document.getElementById('assist-weekly-roi-body');
    if (modal) modal.style.display = 'flex';
    if (body) {
      safeSetHTML(
        body,
        '<div style="text-align:center;color:var(--dim);padding:30px;"><span class="spinner" style="display:inline-block;"></span> 加载周度 ROI 报表中...</div>'
      );
    }
    try {
      const r = await callApi('creator_weekly_roi', { days: 7 });
      if (!r || !r.success) {
        if (body) {
          safeSetHTML(
            body,
            `<div style="color:var(--danger);padding:20px;">❌ 加载失败：${esc(r?.error || r?.message || '无数据')}</div>`
          );
        }
        return;
      }
      const stg = r.stages_count || {};
      const roi = r.roi_stages || {};
      const accList = r.by_account || [];
      const days = r.window_days || 7;

      const created = stg.topic_created || 0;
      const consumed = stg.topic_consumed || 0;
      const published = stg.publish_success || 0;
      const reviewed = stg.review_completed || 0;

      const e2ePct = Math.round((roi.e2e_rate || 0) * 100);
      const consumePct = Math.round((roi.consumed_rate || 0) * 100);
      const pubPct = Math.round((roi.publish_rate || 0) * 100);

      const rows = accList
        .map(
          (a) => `
        <tr>
          <td style="padding:8px 10px;"><b>${esc(a.account_name || a.account_key)}</b></td>
          <td style="padding:8px 10px;text-align:center;"><code>${esc(a.account_key)}</code></td>
          <td style="padding:8px 10px;text-align:right;">${esc(a.created || 0)}</td>
          <td style="padding:8px 10px;text-align:right;">${esc(a.consumed || 0)}</td>
          <td style="padding:8px 10px;text-align:right;color:var(--success);font-weight:bold;">${esc(a.published || 0)}</td>
          <td style="padding:8px 10px;text-align:right;">${a.created ? Math.round(((a.published || 0) / a.created) * 100) + '%' : '0%'}</td>
        </tr>`
        )
        .join('');

      const html = `
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:10px; margin-bottom:16px;">
          <div style="background:var(--card2); padding:10px 12px; border-radius:8px; border:1px solid var(--border);">
            <div style="color:var(--dim); font-size:11px;">近 ${days} 天生成选题</div>
            <div style="font-size:20px; font-weight:bold; color:var(--text); margin-top:4px;">${created} 条</div>
            <div style="color:var(--dim); font-size:10px; margin-top:2px;">独立主题 ${r.unique_topics || 0} 个</div>
          </div>
          <div style="background:var(--card2); padding:10px 12px; border-radius:8px; border:1px solid var(--border);">
            <div style="color:var(--dim); font-size:11px;">已进入视频制作</div>
            <div style="font-size:20px; font-weight:bold; color:var(--accent); margin-top:4px;">${consumed} 条</div>
            <div style="color:var(--dim); font-size:10px; margin-top:2px;">选题转化率 ${consumePct}%</div>
          </div>
          <div style="background:var(--card2); padding:10px 12px; border-radius:8px; border:1px solid var(--border);">
            <div style="color:var(--dim); font-size:11px;">矩阵发布成功</div>
            <div style="font-size:20px; font-weight:bold; color:var(--success); margin-top:4px;">${published} 篇</div>
            <div style="color:var(--dim); font-size:10px; margin-top:2px;">成片发布率 ${pubPct}%</div>
          </div>
          <div style="background:var(--card2); padding:10px 12px; border-radius:8px; border:1px solid var(--border);">
            <div style="color:var(--dim); font-size:11px;">全链路闭环转化率</div>
            <div style="font-size:20px; font-weight:bold; color:var(--accent2); margin-top:4px;">${e2ePct}%</div>
            <div style="color:var(--dim); font-size:10px; margin-top:2px;">完成复盘 ${reviewed} 篇</div>
          </div>
        </div>

        <div style="margin-bottom:10px; font-weight:600; font-size:13px; display:flex; justify-content:space-between; align-items:center;">
          <span>📱 各矩阵账号内容产出与转化明细</span>
          <span style="font-size:11px; color:var(--dim); font-weight:normal;">统计截至：${esc((r.timestamp || '').slice(0, 19).replace('T', ' '))}</span>
        </div>
        <div class="table-wrap" style="max-height:260px; overflow-y:auto; border:1px solid var(--border); border-radius:8px;">
          <table class="matrix-table" style="width:100%; font-size:11px; border-collapse:collapse;">
            <thead>
              <tr style="background:var(--card2);">
                <th style="padding:8px 10px; text-align:left;">账号名称</th>
                <th style="padding:8px 10px; text-align:center;">槽位</th>
                <th style="padding:8px 10px; text-align:right;">提报选题</th>
                <th style="padding:8px 10px; text-align:right;">进入制作</th>
                <th style="padding:8px 10px; text-align:right;">发布成功</th>
                <th style="padding:8px 10px; text-align:right;">完片发布率</th>
              </tr>
            </thead>
            <tbody>
              ${rows || '<tr><td colspan="6" style="text-align:center;color:var(--dim);padding:16px;">近7天暂无全链路流通数据</td></tr>'}
            </tbody>
          </table>
        </div>
        <div style="font-size:11px; color:var(--dim); margin-top:12px; background:var(--card2); padding:8px 12px; border-radius:6px; border-left:3px solid var(--accent);">
          💡 <b>经营流转策略</b>：持续推进 YLH 资产与精准账号槽位定向绑定，提高《发布复盘》回访覆盖率，形成从地块到视频全链路数据驱动闭环。
        </div>
      `;
      if (body) safeSetHTML(body, html);
    } catch (e) {
      if (body) {
        safeSetHTML(
          body,
          `<div style="color:var(--danger);padding:20px;">❌ 加载异常：${esc(e.message)}</div>`
        );
      }
    }
  };

  // ============ 选题分发与生产承接看板 ============
  window.assistantLoadTopicBoard = async function () {
    const panel = document.getElementById('assist-topic-board-panel');
    if (!panel) return;

    const platSelect = document.getElementById('board-filter-platform');
    const statSelect = document.getElementById('board-filter-status');
    const platFilter = platSelect ? platSelect.value : 'all';
    const statFilter = statSelect ? statSelect.value : 'all';

    const pillTotal = document.getElementById('board-pill-total');
    const pillQueued = document.getElementById('board-pill-queued');
    const pillConsumed = document.getElementById('board-pill-consumed');
    const pillHeld = document.getElementById('board-pill-held');

    try {
      const params = { limit: 100 };
      if (platFilter !== 'all') params.platform = platFilter;
      if (statFilter !== 'all') params.status = statFilter;

      const r = await callApi('creator_list_topic_queue', params);
      if (!r || !r.success) {
        safeSetHTML(
          panel,
          `<div style="text-align:center;color:var(--danger);padding:16px;">❌ 获取选题看板失败：${esc(r?.error || '无数据')}</div>`
        );
        return;
      }

      const st = r.status_counts || {};
      if (pillTotal) pillTotal.textContent = `队列总量: ${r.total || 0}`;
      if (pillQueued) pillQueued.textContent = `⏳ 待生产: ${st.queued || 0}`;
      if (pillConsumed) pillConsumed.textContent = `✅ 已投产: ${st.consumed || 0}`;
      if (pillHeld) pillHeld.textContent = `⏸️ 缺素材: ${st.held_no_media || 0}`;

      const items = r.items || [];
      if (items.length === 0) {
        safeSetHTML(
          panel,
          '<div style="text-align:center;color:var(--dim);padding:24px;background:rgba(255,255,255,0.02);border-radius:6px;border:1px dashed var(--border);">当前筛选条件下暂无分发选题记录</div>'
        );
        return;
      }

      const rows = items
        .map((t) => {
          const pEmoji = t.platform === 'wechat' ? '💚' : '🎵';
          const pLabel = t.platform === 'wechat' ? '视频号' : '抖音';
          const statusMap = {
            queued: { label: '⏳ 待生产', color: '#eab308', bg: 'rgba(234,179,8,0.1)' },
            consumed: { label: '✅ 已投产', color: '#22c55e', bg: 'rgba(34,197,94,0.1)' },
            held_no_media: { label: '⏸️ 缺实拍', color: '#ef4444', bg: 'rgba(239,68,68,0.1)' },
          };
          const sInfo = statusMap[t.status] || {
            label: esc(t.status),
            color: 'var(--text)',
            bg: 'rgba(255,255,255,0.05)',
          };

          let actionBtn = '';
          if (t.status === 'consumed' || t.status === 'held_no_media') {
            actionBtn = `<button class="btn btn-secondary btn-small" style="font-size:10px;padding:2px 6px;" onclick="assistantRequeueTopic('${esc(t.topic_id)}')">🔄 重置待产</button>`;
          } else {
            actionBtn = `<span style="font-size:10px;color:var(--dim);">排队中</span>`;
          }

          const dateStr = (t.created_at || '').slice(0, 16).replace('T', ' ');
          const details =
            t.status === 'consumed'
              ? `<span style="color:var(--dim);font-size:10px;">投产批次: <code>${esc((t.consumed_batch_id || '').slice(0, 16) || '自动')}</code><br>时间: ${(t.consumed_at || '').slice(11, 16)}</span>`
              : t.status === 'held_no_media'
              ? `<span style="color:#ef4444;font-size:10px;">挂起: ${esc(t.held_reason || '暂无实拍素材')}</span>`
              : `<span style="color:var(--dim);font-size:10px;">等待日更消费</span>`;

          return `
          <tr style="border-bottom:1px solid var(--border);">
            <td style="padding:8px 10px;vertical-align:top;font-size:11px;">
              <code style="font-size:10px;color:var(--dim);">${esc(t.topic_id ? t.topic_id.slice(-8) : '--')}</code>
              <div style="color:var(--dim);font-size:10px;margin-top:2px;">${esc(dateStr)}</div>
            </td>
            <td style="padding:8px 10px;vertical-align:top;font-size:11px;white-space:nowrap;">
              <span>${pEmoji} ${pLabel}</span><br>
              <span style="font-size:10px;color:var(--dim);">槽位 ${esc(t.account_id || '1')}</span>
            </td>
            <td style="padding:8px 10px;vertical-align:top;font-size:12px;">
              <div style="font-weight:600;color:var(--text);">${esc(t.topic_name || t.topic || '未命名选题')}</div>
              <div style="color:var(--dim);font-size:11px;margin-top:3px;display:flex;gap:6px;flex-wrap:wrap;">
                <span class="badge" style="font-size:9px;padding:1px 4px;background:rgba(255,255,255,0.06);">${esc(t.category || '通用')}</span>
                <span class="badge" style="font-size:9px;padding:1px 4px;background:rgba(255,255,255,0.06);">${esc(t.angle || '行业痛点')}</span>
                ${t.plot_id ? `<span class="badge" style="font-size:9px;padding:1px 4px;background:rgba(59,130,246,0.1);color:#60a5fa;">地块:${esc(t.plot_id)}</span>` : ''}
                ${(t.target_algo_metrics || []).length ? `<span class="badge" style="font-size:9px;padding:1px 5px;background:rgba(45,212,191,0.14);color:#2dd4bf;border:1px solid rgba(45,212,191,0.3);">📡 算法主攻:${esc((t.target_algo_metrics || []).slice(0, 2).join('/'))}</span>` : ''}
              </div>
              ${t.hook ? `<div style="font-size:10px;color:var(--dim);margin-top:4px;font-style:italic;">前3秒: "${esc(t.hook)}"</div>` : ''}
              ${t.algo_guidance ? `<div style="font-size:10px;color:#5eead4;margin-top:3px;">🧭 ${esc(t.algo_guidance.slice(0, 88))}${t.algo_guidance.length > 88 ? '…' : ''}</div>` : ''}
            </td>
            <td style="padding:8px 10px;vertical-align:top;text-align:center;white-space:nowrap;">
              <span class="badge" style="font-size:10px;padding:3px 8px;background:${sInfo.bg};color:${sInfo.color};border:1px solid ${sInfo.color}33;">${sInfo.label}</span>
            </td>
            <td style="padding:8px 10px;vertical-align:top;">
              ${details}
            </td>
            <td style="padding:8px 10px;vertical-align:top;text-align:center;white-space:nowrap;">
              ${actionBtn}
            </td>
          </tr>`;
        })
        .join('');

      const tableHtml = `
        <div class="table-wrap" style="max-height:420px; overflow-y:auto; border:1px solid var(--border); border-radius:6px;">
          <table class="matrix-table" style="width:100%; font-size:11px; border-collapse:collapse;">
            <thead>
              <tr style="background:var(--card2); position:sticky; top:0; z-index:1;">
                <th style="padding:8px 10px; text-align:left; width:90px;">选题 / 时间</th>
                <th style="padding:8px 10px; text-align:left; width:95px;">平台 / 槽位</th>
                <th style="padding:8px 10px; text-align:left;">选题标题与角度</th>
                <th style="padding:8px 10px; text-align:center; width:90px;">流转状态</th>
                <th style="padding:8px 10px; text-align:left; width:120px;">投产详情</th>
                <th style="padding:8px 10px; text-align:center; width:85px;">操作</th>
              </tr>
            </thead>
            <tbody>
              ${rows}
            </tbody>
          </table>
        </div>`;

      safeSetHTML(panel, tableHtml);
    } catch (e) {
      safeSetHTML(
        panel,
        `<div style="text-align:center;color:var(--danger);padding:16px;">❌ 看板加载异常：${esc(e.message)}</div>`
      );
    }
  };

  window.assistantRequeueTopic = async function (topicId) {
    if (!topicId) return;
    try {
      const r = await callApi('creator_requeue_topic', { topic_id: topicId });
      if (r && r.success) {
        await window.assistantLoadTopicBoard();
      } else {
        alert('❌ 重置失败：' + (r?.error || r?.message || '未知错误'));
      }
    } catch (e) {
      alert('❌ 重置异常：' + e.message);
    }
  };

  window.addEventListener('creator:account-changed', (event) => {
    state.lastTopics = null;
    state.selectedTopicIndex = 0;
    const sendBtn = document.getElementById('btn-assist-send');
    const sendSummary = document.getElementById('assist-send-summary');
    if (sendBtn) {
      sendBtn.disabled = true;
      sendBtn.textContent = '先生成选题';
    }
    if (sendSummary) sendSummary.textContent = '等待选择';
    updateCurrentAccountUI(event.detail);
  });
})();
