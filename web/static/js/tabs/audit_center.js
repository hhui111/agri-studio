/* Agri-Studio Audit Center Tab Logic
 * 四个子页签 (audit-qa / audit-recovery / audit-cost / audit-evolution) 共用同一份 HTML，
 * 由本脚本按当前激活的子页签仅显示对应面板 (QA / Recovery / Cost / Evolution)。
 * 注意：本逻辑必须通过 index.html 的 <script src> 加载，
 * 因为经 innerHTML 注入的内联 <script> 不会被浏览器执行。
 */
(function() {
  const SUB_TO_PANEL = {
    'audit-qa':        { key: 'qa',        title: '🛡️ 审计中心 · QA Agent',        desc: '内容合规 · 土地档案 · 视频质检' },
    'audit-video-review': { key: 'videoReview', title: '🎬 审计中心 · 视频统一评审', desc: '脚本 100 + 视觉 100 + 综合门禁 · 落盘可回溯' },
    'audit-recovery':  { key: 'recovery',  title: '🛡️ 审计中心 · Recovery Agent',  desc: '真实探针 · 重试熔断 · 恢复知识库' },
    'audit-cost':      { key: 'cost',      title: '🛡️ 审计中心 · Cost Agent',      desc: 'Token 记账 · 模型路由 · 预算告警' },
    'audit-evolution': { key: 'evolution', title: '🛡️ 审计中心 · Evolution Agent', desc: '数据回收 · 调权建议 · 4 类白名单配置' },
  };

  function currentRoot() {
    // v10.29.5：父容器 id 已从 #audit-center 迁到 #advanced-tools，改用无耦合选择器：
    // 遍历所有 active 子页签容器，找第一个包含 [data-audit-tab-root] 的。
    const activeContainers = document.querySelectorAll('.subtab-content.active');
    for (const el of activeContainers) {
      const root = el.querySelector('[data-audit-tab-root]');
      if (root) return root;
    }
    // 兜底：任意 data-audit-tab-root
    return document.querySelector('[data-audit-tab-root]');
  }
  function currentSubTabId() {
    // v10.29.5：同上，找承载审计中心 root 的 active subtab 容器 id
    const activeContainers = document.querySelectorAll('.subtab-content.active');
    for (const el of activeContainers) {
      if (el.id && el.id.startsWith('audit-') && el.querySelector('[data-audit-tab-root]')) {
        return el.id;
      }
    }
    return 'audit-qa';
  }
  function r$(root, sel) { return root ? root.querySelector(sel) : null; }
  function r$$(root, sel) { return root ? root.querySelectorAll(sel) : []; }
  function set(root, k, v) { const el = r$(root, `[data-audit-metric="${k}"]`); if (el) el.textContent = v; }
  function slot(root, k) { return r$(root, `[data-audit-slot="${k}"]`); }
  function badge(root, k, txt) { const el = r$(root, `[data-audit-badge="${k}"]`); if (el) el.textContent = txt; }

  function applyPanelVisibility(root, subTabId) {
    const cfg = SUB_TO_PANEL[subTabId] || SUB_TO_PANEL['audit-qa'];
    r$$(root, '[data-audit-panel]').forEach(el => {
      el.style.display = (el.getAttribute('data-audit-panel') === cfg.key) ? '' : 'none';
    });
    const t = r$(root, '[data-audit-panel-title]'); if (t) t.textContent = cfg.title;
    const d = r$(root, '[data-audit-panel-desc]'); if (d) d.textContent = cfg.desc;
    return cfg.key;
  }

  // ─── QA ─────
  async function loadQa(root) {
    const [stats, logs] = await Promise.all([api('audit.qa_stats'), api('audit.list_logs', {limit: 20})]);
    if (stats.success) {
      const s = stats.stats || {};
      const rc = s.rule_counts || {};
      set(root, 'qaContentRules', rc.content_safety_rules || 0);
      set(root, 'qaLandChecks', rc.land_profile_checks || 0);
      set(root, 'qaVideoChecks', rc.video_checks || 0);
      set(root, 'qaUnresolved', s.unresolved || 0);
      badge(root, 'qa', `${(rc.content_safety_rules||0) + (rc.land_profile_checks||0) + (rc.video_checks||0)} 条规则 · 未解决 ${s.unresolved || 0}`);
    }
    if (logs.success) {
      const arr = logs.logs || [];
      const cnt = slot(root, 'qaLogCount'); if (cnt) cnt.textContent = `共 ${logs.total || 0} 条，显示最近 ${arr.length}`;
      const rows = arr.length ? arr.map(l => {
        const color = l.level === 'critical' ? '#f87171' : (l.level === 'warn' ? 'var(--warn)' : 'var(--accent)');
        return `<div style="padding:8px 12px; border-bottom:1px solid var(--border); font-size:12px; display:grid; grid-template-columns:150px 90px 1fr auto; gap:10px; align-items:center">
          <span style="color:var(--dim)">${escapeHtml(l.created_at || '')}</span>
          <span style="color:${color}; font-weight:600">${escapeHtml(l.level || '')}</span>
          <span>${escapeHtml(l.title || '')} <span style="color:var(--dim)">(${escapeHtml(l.source || '')})</span></span>
          <span style="color:${l.resolved ? 'var(--accent)' : 'var(--warn)'}">${l.resolved ? '✅' : '⏳'}</span>
        </div>`;
      }).join('') : `<div style="padding:20px; text-align:center; color:var(--dim)">暂无审计日志</div>`;
      const tbl = slot(root, 'qaLogsTable'); if (tbl) tbl.innerHTML = rows;
    }
  }

  async function auditQaCheckContent(btn) {
    const root = btn.closest('[data-audit-tab-root]');
    const text = (r$(root, '[data-audit-input="qaCheckText"]')?.value || '').trim();
    if (!text) return showToast('请输入待检测文本', 'error');
    const res = await api('audit.check_content', {text});
    renderIssueResult(slot(root, 'qaCheckResult'), res, 'issues', 'risk_level');
  }

  async function auditQaCheckLand(btn) {
    const root = btn.closest('[data-audit-tab-root]');
    const raw = (r$(root, '[data-audit-input="qaLandJson"]')?.value || '').trim();
    if (!raw) return showToast('请粘贴土地档案 JSON', 'error');
    let profile;
    try { profile = JSON.parse(raw); } catch (e) { return showToast('JSON 格式错误：' + e.message, 'error'); }
    const res = await api('audit.check_land_profile', {profile});
    renderChecksResult(slot(root, 'qaLandResult'), res);
  }

  async function auditQaCheckVideo(btn) {
    const root = btn.closest('[data-audit-tab-root]');
    const path = (r$(root, '[data-audit-input="qaVideoPath"]')?.value || '').trim();
    if (!path) return showToast('请填视频路径', 'error');
    showToast('运行 ffprobe 检查中（约需 15-30 秒）...', 'info');
    const res = await api('audit.check_video_output', {video_path: path});
    renderChecksResult(slot(root, 'qaVideoResult'), res);
  }

  function renderIssueResult(box, res, key, levelKey) {
    if (!box) return;
    box.style.display = 'block';
    if (!res.success) { box.innerHTML = `<span style="color:#f87171">${escapeHtml(res.error || '检测失败')}</span>`; return; }
    const r = res.result || {};
    const color = r[levelKey] === 'critical' ? '#f87171' : (r[levelKey] === 'warn' ? 'var(--warn)' : 'var(--accent)');
    const label = r[levelKey] === 'critical' ? '🚨 严重风险' : (r[levelKey] === 'warn' ? '⚠️ 警告' : '✅ 内容安全');
    const items = (r[key] || []).map(i => `<li><b style="color:${i.level==='critical'?'#f87171':'var(--warn)'}">${escapeHtml(i.label)}</b>：${escapeHtml((i.matches||[]).join('、'))}</li>`).join('');
    box.innerHTML = `<div style="color:${color}; font-weight:600; margin-bottom:6px">${label}</div>${items ? `<ul style="margin:0; padding-left:20px">${items}</ul>` : `<span style="color:var(--dim)">未检出风险</span>`}`;
  }

  function renderChecksResult(box, res) {
    if (!box) return;
    box.style.display = 'block';
    if (!res.success) { box.innerHTML = `<span style="color:#f87171">${escapeHtml(res.error || '检测失败')}</span>`; return; }
    const r = res.result || {};
    const passed = r.passed;
    const color = passed ? 'var(--accent)' : '#f87171';
    const header = `<div style="color:${color}; font-weight:600; margin-bottom:8px">${passed?'✅ PASS':'❌ FAIL'} · 得分 ${r.score||0}/100 · ${escapeHtml(r.recommendation||'')}</div>`;
    const rows = (r.checks || []).map(c => {
      const lc = c.level === 'critical' ? '#f87171' : (c.level === 'warn' ? 'var(--warn)' : (c.level === 'pass' ? 'var(--accent)' : 'var(--dim)'));
      return `<div style="display:grid; grid-template-columns:100px 80px 1fr; gap:8px; padding:4px 0; border-bottom:1px dashed var(--border); font-size:12px">
        <span style="color:var(--dim)">${escapeHtml(c.item||'')}</span>
        <span style="color:${lc}; font-weight:600">${c.level==='pass'?'✅':(c.level==='critical'?'🚨':'⚠️')} ${escapeHtml(c.level||'')}</span>
        <span>${escapeHtml(c.label||'')}${c.value != null ? ` <span style="color:var(--dim)">(${escapeHtml(String(c.value).slice(0,40))})</span>` : ''}</span>
      </div>`;
    }).join('');
    box.innerHTML = header + rows;
  }

  // ─── Recovery ─────
  async function loadRecovery(root) {
    const [stats, health, knowledge] = await Promise.all([
      api('audit.recovery_stats'),
      api('audit.health_check'),
      api('audit.recovery_knowledge'),
    ]);
    if (stats.success) {
      const s = stats.stats || {};
      set(root, 'recoverySuccess', s.successful || 0);
      set(root, 'recoveryToday', s.today || 0);
      set(root, 'recoveryPlaybooks', s.playbooks_count || 0);
      // 重试预算表
      const budget = s.retry_budget_config || {};
      const rows = Object.entries(budget).map(([k, v]) => `<div style="display:grid; grid-template-columns:200px 1fr; padding:2px 0"><span style="color:var(--dim)">${escapeHtml(k)}</span><span>最多 ${v} 次/小时，超限熔断</span></div>`).join('');
      const rb = slot(root, 'recoveryRetryBudget'); if (rb) rb.innerHTML = rows;
    }
    if (health.success) {
      const checks = health.checks || [];
      const healthyCount = checks.filter(c => c.status === 'healthy').length;
      set(root, 'recoveryHealthy', `${healthyCount}/${checks.length}`);
      badge(root, 'recovery', `${healthyCount}/${checks.length} 组件健康 · ${health.overall || '-'}`);
      const list = slot(root, 'recoveryHealthList');
      if (list) list.innerHTML = checks.map(c => {
        const ok = c.status === 'healthy';
        return `<div style="padding:10px 12px; border:1px solid var(--border); border-radius:8px; background:rgba(255,255,255,0.03)">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px">
            <span style="font-weight:600; font-size:13px">${escapeHtml(c.name)}</span>
            <span style="color:${ok?'var(--accent)':'#f87171'}; font-size:12px">${ok?'✅':'⚠️'} ${escapeHtml(c.status)}</span>
          </div>
          <div style="color:var(--dim); font-size:11px">${escapeHtml(c.message || '')}</div>
          <div style="color:var(--dim); font-size:10px; margin-top:4px">${escapeHtml(c.type)} · ${escapeHtml(c.component)}</div>
        </div>`;
      }).join('');
    }
    if (knowledge.success) {
      const kb = knowledge.knowledge || {};
      const entries = Object.entries(kb);
      const kbHtml = entries.length
        ? entries.map(([err, v]) => `<div style="display:grid; grid-template-columns:200px 80px 80px 80px 1fr; padding:4px 0; border-bottom:1px dashed var(--border)">
            <span><b>${escapeHtml(err)}</b></span>
            <span style="color:var(--dim)">尝试 ${v.attempts||0}</span>
            <span style="color:var(--accent)">成功 ${v.success||0}</span>
            <span style="color:#f87171">失败 ${v.failed||0}</span>
            <span style="color:var(--accent); font-weight:600">${((v.success_rate||0)*100).toFixed(0)}%</span>
          </div>`).join('')
        : `<span style="color:var(--dim)">尚无恢复案例，业务侧调用 attempt_self_heal 后自动积累</span>`;
      const kbSlot = slot(root, 'recoveryKnowledge'); if (kbSlot) kbSlot.innerHTML = kbHtml;
    }
  }

  async function auditRecoveryHealthCheck(btn) {
    const root = btn.closest('[data-audit-tab-root]');
    showToast('运行 10 组件真实探针...', 'info');
    await loadRecovery(root);
    showToast('健康检查已刷新', 'success');
  }

  // ─── Cost ─────
  async function loadCost(root) {
    const stats = await api('audit.cost_stats');
    if (!stats.success) return;
    const s = stats.stats || {};
    const t = s.today || {}, m = s.month || {}, r = s.roi || {}, b = s.budget_status || {};
    set(root, 'costToday', `¥ ${(t.total_cost || 0).toFixed(2)}`);
    set(root, 'costMonth', `¥ ${(m.total_cost || 0).toFixed(2)}`);
    set(root, 'costRoi', r.profitable ? `+${r.roi}x` : (r.roi != null ? `${r.roi}x` : '-'));
    set(root, 'costDailyPct', `${b.daily_percent || 0}%`);
    badge(root, 'cost', `今日 ¥${(t.total_cost || 0).toFixed(2)}/¥${b.daily_limit || 100} (${b.daily_percent || 0}%)`);

    const byTier = t.by_tier || {};
    const tiers = ['cheap', 'normal', 'premium'];
    const tierRows = tiers.map(tier => {
      const c = byTier[tier] || 0;
      const color = tier === 'cheap' ? 'var(--accent)' : (tier === 'normal' ? '#fbbf24' : '#f87171');
      return `<div style="display:flex; justify-content:space-between; padding:4px 0; border-bottom:1px dashed var(--border); font-size:13px">
        <span><span style="color:${color}">●</span> ${tier}</span><span>¥ ${c.toFixed(4)}</span></div>`;
    }).join('');
    const tSlot = slot(root, 'costByTier'); if (tSlot) tSlot.innerHTML = tierRows;

    const alerts = (s.recent_alerts?.alerts) || [];
    const aSlot = slot(root, 'costAlerts');
    if (aSlot) aSlot.innerHTML = alerts.length
      ? alerts.slice(0, 5).map(a => `<div style="padding:4px 0; font-size:12px"><span style="color:${a.level==='critical'?'#f87171':'var(--warn)'}">${a.level==='critical'?'🚨':'⚠️'}</span> ${escapeHtml(a.msg)} <span style="color:var(--dim)">${escapeHtml(a.created_at||'')}</span></div>`).join('')
      : `<span style="color:var(--accent); font-size:13px">✅ 预算健康，无告警</span>`;
  }

  async function auditCostRouteTest(btn) {
    const root = btn.closest('[data-audit-tab-root]');
    const task = r$(root, '[data-audit-input="costTaskType"]')?.value;
    const res = await api('audit.route_task', {task_type: task});
    const box = slot(root, 'costRouteResult'); if (!box) return;
    box.style.display = 'block';
    if (!res.success) { box.innerHTML = `<span style="color:#f87171">${escapeHtml(res.error||'')}</span>`; return; }
    const color = res.allowed ? 'var(--accent)' : '#f87171';
    box.innerHTML = `
      <div style="display:grid; grid-template-columns:100px 1fr; gap:8px; font-size:13px; line-height:1.8">
        <span style="color:var(--dim)">任务类型</span><span><b>${escapeHtml(res.task_type)}</b></span>
        <span style="color:var(--dim)">路由分层</span><span><b style="color:${res.tier==='cheap'?'var(--accent)':(res.tier==='normal'?'#fbbf24':'#f87171')}">${escapeHtml(res.tier)}</b></span>
        <span style="color:var(--dim)">路由模型</span><span><b>${escapeHtml(res.model)}</b></span>
        <span style="color:var(--dim)">后备</span><span>${(res.fallback||[]).map(f=>escapeHtml(f)).join(' → ') || '无'}</span>
        <span style="color:var(--dim)">允许调用</span><span style="color:${color}; font-weight:600">${res.allowed?'✅ 允许':'⛔ 熔断'}</span>
        <span style="color:var(--dim)">决策原因</span><span>${escapeHtml(res.reason||'')}</span>
      </div>`;
  }

  // ─── Evolution ─────
  async function loadEvolution(root) {
    const [stats, configs] = await Promise.all([api('audit.evolution_stats'), api('audit.list_configs')]);
    if (stats.success) {
      const s = stats.stats || {};
      set(root, 'evolVideoMetrics', s.video_metrics_count || 0);
      set(root, 'evolLandDeals', s.land_deals_count || 0);
      set(root, 'evolCustomerDeals', s.customer_deals_count || 0);
      set(root, 'evolConfigs', s.whitelist_configs || 0);
      badge(root, 'evolution', `数据 ${s.video_metrics_count||0}+${s.land_deals_count||0}+${s.customer_deals_count||0} · 配置 ${s.whitelist_configs||0}`);
    }
    if (configs.success) {
      const c = configs.configs || {};
      const cSlot = slot(root, 'evolConfigList');
      if (cSlot) cSlot.innerHTML = Object.entries(c).map(([name, info]) => {
        const status = info.exists ? '<span style="color:var(--accent)">✅ 已初始化</span>' : '<span style="color:var(--dim)">⏳ 空</span>';
        return `<div style="padding:6px 0; border-bottom:1px dashed var(--border)">
          <div style="display:flex; justify-content:space-between; align-items:center">
            <span><b>${escapeHtml(name)}</b>.json ${status}</span>
            <span style="color:var(--dim); font-size:11px">${escapeHtml(info.path)}</span>
          </div>
        </div>`;
      }).join('');
    }
  }

  async function auditEvolAnalyze(kind) {
    const root = currentRoot();
    const map = {
      video: 'audit.analyze_video_topics',
      land: 'audit.analyze_land_area',
      customer: 'audit.analyze_customer_types',
    };
    const res = await api(map[kind]);
    const box = slot(root, 'evolAnalysis'); if (!box) return;
    box.style.display = 'block';
    if (!res.success) { box.innerHTML = `<span style="color:#f87171">${escapeHtml(res.error||'')}</span>`; return; }
    const ranking = res.ranking || [];
    if (!ranking.length) {
      box.innerHTML = `<span style="color:var(--dim)">尚无足够样本（需 ≥ ${res.min_samples_required||3} 条），业务运转后自动积累</span>`;
      return;
    }
    const rows = ranking.map(r => Object.entries(r).map(([k, v]) => `<span style="color:var(--dim)">${escapeHtml(k)}:</span> <b>${escapeHtml(String(v))}</b>`).join(' · ')).join('<br>');
    box.innerHTML = `<div style="font-size:13px; line-height:1.9">${rows}</div>`;
  }

  async function auditEvolGenerateProposals() {
    const root = currentRoot();
    const res = await api('audit.generate_proposals');
    const box = slot(root, 'evolAnalysis'); if (!box) return;
    box.style.display = 'block';
    if (!res.success) { box.innerHTML = `<span style="color:#f87171">${escapeHtml(res.error||'')}</span>`; return; }
    const props = res.proposals || [];
    if (!props.length) {
      box.innerHTML = `<span style="color:var(--dim)">尚未积累足够数据以生成调权建议</span>`;
      return;
    }
    box.innerHTML = props.map(p => `
      <div style="margin-bottom:10px; padding:10px 12px; border:1px solid var(--border); border-radius:8px">
        <div style="font-weight:600; color:var(--accent); margin-bottom:4px">${escapeHtml(p.title)}</div>
        <div style="color:var(--dim); font-size:12px; margin-bottom:6px">${escapeHtml(p.reason)}</div>
        <div style="font-size:12px; margin-bottom:6px"><b>建议权重</b>: <code style="background:rgba(255,255,255,0.05); padding:2px 6px; border-radius:4px">${escapeHtml(JSON.stringify(p.proposed_weights))}</code></div>
        <div style="color:var(--dim); font-size:11px">写入 → ${escapeHtml(p.target_config)}.json · ${escapeHtml(p.target_key)}</div>
      </div>
    `).join('');
  }

  async function loadPanel(root, panelKey) {
    if (panelKey === 'qa') return loadQa(root);
    if (panelKey === 'recovery') return loadRecovery(root);
    if (panelKey === 'cost') return loadCost(root);
    if (panelKey === 'evolution') return loadEvolution(root);
    if (panelKey === 'videoReview') return loadVideoReview(root);
  }

  async function initAuditCenterTab() {
    const root = currentRoot();
    if (!root) return;
    const panelKey = applyPanelVisibility(root, currentSubTabId());
    await loadPanel(root, panelKey);
  }

  async function auditCenterRefreshCurrent(btn) {
    const root = btn ? btn.closest('[data-audit-tab-root]') : currentRoot();
    if (!root) return;
    const panelKey = applyPanelVisibility(root, currentSubTabId());
    await loadPanel(root, panelKey);
    if (typeof showToast === 'function') showToast('本页数据已刷新', 'success');
  }

  window.initAuditCenterTab = initAuditCenterTab;
  window.auditQaCheckContent = auditQaCheckContent;
  window.auditQaCheckLand = auditQaCheckLand;
  window.auditQaCheckVideo = auditQaCheckVideo;
  window.auditRecoveryHealthCheck = auditRecoveryHealthCheck;
  window.auditCostRouteTest = auditCostRouteTest;
  window.auditEvolAnalyze = auditEvolAnalyze;
  window.auditEvolGenerateProposals = auditEvolGenerateProposals;
  window.auditCenterRefreshCurrent = auditCenterRefreshCurrent;

  // ==== 🎬 Video Review (2026-07-15) ====
  function fmtTs(ts) {
    if (!ts) return '-';
    const d = new Date(Number(ts) * 1000);
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
  function scoreColor(s) {
    if (s >= 85) return 'var(--accent)';
    if (s >= 70) return '#f9c74f';
    return '#ff5c5c';
  }
  async function loadVideoReview(root) {
    // 指标
    try {
      const stats = await api('video_review_stats');
      const set = (k, v) => { const el = root.querySelector(`[data-audit-metric="${k}"]`); if (el) el.textContent = v; };
      set('vrTotal', stats.total || 0);
      set('vrPassed', stats.passed || 0);
      set('vrFailed', stats.failed || 0);
      set('vrVetoed', stats.vetoed || 0);
      set('vrAvg', stats.avg_score || 0);
    } catch (e) {}
    await vrRefresh(null, root);
  }
  async function vrRefresh(btn, rootArg) {
    const root = rootArg || (btn ? btn.closest('[data-audit-tab-root]') : document.querySelector('[data-audit-tab-root]'));
    if (!root) return;
    const source = root.querySelector('[data-audit-input="vrFilterSource"]')?.value || '';
    const status_filter = root.querySelector('[data-audit-input="vrFilterStatus"]')?.value || '';
    const res = await api('video_review_list', { limit: 50, source, status_filter });
    const slot = root.querySelector('[data-audit-slot="vrList"]');
    if (!slot) return;
    if (!res.success) { slot.innerHTML = `<div style="padding:12px; color:#ff5c5c">加载失败: ${escapeHtml(res.error||'')}</div>`; return; }
    const items = res.items || [];
    if (!items.length) { slot.innerHTML = `<div style="padding:12px; color:var(--dim)">暂无评审记录</div>`; return; }
    slot.innerHTML = items.map(x => {
      const s = Number(x.score||0);
      const ss = Number((x.script||{}).score || 0);
      const vs = Number((x.visual||{}).score || 0);
      const veto = (x.consolidated||{}).veto ? '<span style="color:#ff5c5c">⛔一票否决</span>' : '';
      const badge = x.success ? '<span style="color:var(--accent)">✅ 通过</span>' : '<span style="color:var(--warn)">⚠️ 拦截</span>';
      const advice = ((x.script||{}).advice || []).slice(0,3).map(a=>`• ${escapeHtml(a)}`).join('<br>');
      return `<div style="padding:10px 12px; border-bottom:1px solid var(--border); font-size:12px">
        <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap">
          <b style="font-size:13px">${escapeHtml((x.title||'').slice(0,60)||'(无标题)')}</b>
          ${badge} ${veto}
          <span style="color:var(--dim)">${escapeHtml(x.source||'')} · 账号${escapeHtml(x.account_id||'-')} · ${escapeHtml(x.platform||'')} · ${fmtTs(x.timestamp)}</span>
          <span style="margin-left:auto; font-size:16px; font-weight:bold; color:${scoreColor(s)}">${s}</span>
        </div>
        <div style="margin-top:4px; color:var(--dim)">脚本:<b style="color:${scoreColor(ss)}">${ss}</b> · 视觉:<b style="color:${scoreColor(vs)}">${vs}</b> · ${escapeHtml(x.status||'')}</div>
        <div style="margin-top:4px; word-break:break-all; color:var(--dim)">📼 ${escapeHtml(x.video_path||'')}</div>
        ${advice? `<div style="margin-top:6px; padding:6px 8px; background:rgba(255,255,255,0.03); border-radius:6px; line-height:1.6">💡 ${advice}</div>` : ''}
        <div style="margin-top:6px"><button class="btn btn-secondary btn-small" data-review-id="${escapeHtml(x.review_id||'')}" onclick="vrRerun(this.dataset.reviewId, this)">🔁 重审</button></div>
      </div>`;
    }).join('');
    // 顺便刷新指标
    try {
      const stats = await api('video_review_stats');
      const set = (k, v) => { const el = root.querySelector(`[data-audit-metric="${k}"]`); if (el) el.textContent = v; };
      set('vrTotal', stats.total || 0);
      set('vrPassed', stats.passed || 0);
      set('vrFailed', stats.failed || 0);
      set('vrVetoed', stats.vetoed || 0);
      set('vrAvg', stats.avg_score || 0);
    } catch (e) {}
  }
  async function vrRunAdHoc(btn) {
    const root = btn.closest('[data-audit-tab-root]');
    const path = root.querySelector('[data-audit-input="vrVideoPath"]').value.trim();
    if (!path) { if (typeof showToast==='function') showToast('请填视频路径','warn'); return; }
    const title = root.querySelector('[data-audit-input="vrTitle"]').value.trim();
    const account_id = root.querySelector('[data-audit-input="vrAccount"]').value;
    const platform = root.querySelector('[data-audit-input="vrPlatform"]').value;
    const script_text = root.querySelector('[data-audit-input="vrScript"]').value;
    const slot = root.querySelector('[data-audit-slot="vrAdHocResult"]');
    slot.style.display = 'block'; slot.innerHTML = '⏳ 评审中...';
    btn.disabled = true;
    try {
      const res = await api('video_review_ad_hoc', { video_path: path, title, account_id, platform, script_text, source: 'ad_hoc' });
      if (res.success && res.review) {
        const r = res.review;
        slot.innerHTML = `<b>${escapeHtml(r.status||'')}</b><br>总分 <b style="color:${scoreColor(Number(r.score||0))}">${Number(r.score||0)}</b> · 脚本 ${Number((r.script||{}).score||0)} · 视觉 ${Number((r.visual||{}).score||0)}<br><span style="color:var(--dim)">review_id: ${escapeHtml(r.review_id||'')}</span>`;
        await vrRefresh(null, root);
      } else {
        slot.innerHTML = `<span style="color:#ff5c5c">评审失败: ${escapeHtml(res.error||'未知')}</span>`;
      }
    } catch (e) {
      slot.innerHTML = `<span style="color:#ff5c5c">评审异常: ${e.message||e}</span>`;
    } finally { btn.disabled = false; }
  }
  async function vrRerun(reviewId, btn) {
    btn.disabled = true;
    try {
      const res = await api('video_review_rerun', { review_id: reviewId });
      if (res.success) {
        if (typeof showToast==='function') showToast('重审完成','success');
        const root = btn.closest('[data-audit-tab-root]');
        await vrRefresh(null, root);
      } else {
        if (typeof showToast==='function') showToast('重审失败: '+(res.error||''),'error');
      }
    } finally { btn.disabled = false; }
  }
  window.vrRefresh = vrRefresh;
  window.vrRunAdHoc = vrRunAdHoc;
  window.vrRerun = vrRerun;
})();
