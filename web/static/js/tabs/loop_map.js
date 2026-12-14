/* Agri-Studio Loop 全景视图 Tab Logic
 * 注意：本逻辑必须通过 index.html 的 <script src> 加载，
 * 因为经 innerHTML 注入的内联 <script> 不会被浏览器执行。
 */
(function() {
  const LOOPS = [
    {
      id: 0, name: '情报输入循环', color: '#f87171', icon: '🔴',
      goal: '外部信号 → 结构化情报 → RAG 库',
      entries: [
        { tab: 'content-acquisition', sub: 'content-planning-hub', label: '② 选题脚本' },
        { tab: 'content-acquisition', sub: 'agri-tech',          label: '🌾 农技科普' },
        { tab: 'foreign-trade-growth', sub: 'ft-selection', label: '🌍 外贸·选品建档' },
      ],
      files: ['api_topic.py', 'api_agri.py', 'asr_rag_script.py'],
      crons: ['956384a7 爆款拆解', '8e34ebb9 农业研究', '3a0be5edcc9b ASR 补库'],
      health: null,
    },
    {
      id: 1, name: '内容生产循环', color: '#fb923c', icon: '🟠',
      goal: '情报 + 素材 → 完整视频',
      entries: [
        { tab: 'content-acquisition', sub: 'promo-workflow', label: '🏡 资源宣传' },
        { tab: 'content-acquisition', sub: 'ai-fast-mix',    label: '④ 成片发布' },
      ],
      files: ['api_video.py', 'api_matrix_publish.py', 'api_transitions.py'],
      crons: [],
      health: null,
    },
    {
      id: 2, name: '曝光互动循环', color: '#fbbf24', icon: '🟡',
      goal: '视频 → 6号矩阵 → 平台曝光 → 反馈回流',
      entries: [
        { tab: 'content-acquisition', sub: 'creator-management',   label: '账号运营' },
        { tab: 'advanced-tools', sub: 'exposure-automation',  label: '🎯 曝光自动化' },
      ],
      files: ['csMVP/douyin_scheduler.py', 'api_social.py', 'api_creator.py'],
      crons: ['4e87567b 07:00 启', '8dacb948 23:00 停'],
      health: null,
    },
    {
      id: 3, name: '客户转化循环', color: '#a3e635', icon: '🟢',
      goal: '互动 → 私信 → 建档 → 成交',
      entries: [
        { tab: 'resource-commodity', sub: 'resource-management', label: '🗂️ 产业资源管理' },
        { tab: 'resource-commodity', sub: 'active-mining',       label: '🎯 主动获客' },
        { tab: 'client-conversion', sub: 'wechat-automation',   label: '💬 微信沟通（半人工）' },
        { tab: 'resource-commodity', sub: 'mini-program',        label: '📱 小程序同步' },
        { tab: 'foreign-trade-growth', sub: 'ft-leads', label: '🌍 外贸·商机提取' },
      ],
      files: ['api_resource_management.py', 'api_wechat.py', 'api_social.py', 'api_foreign_trade.py'],
      crons: [],
      health: null,
    },
    {
      id: 4, name: '知识沉淀循环', color: '#34d399', icon: '🔵',
      goal: '实战数据 → 复盘 → 组织智能',
      entries: [
        { tab: 'advanced-tools', sub: 'knowledge-base', label: '📚 飞书知识库' },
        { tab: 'foreign-trade-growth', sub: 'ft-review', label: '🌍 外贸·经营复盘' },
      ],
      files: ['api_feishu.py', 'api_foreign_trade.py'],
      crons: ['1b869867 深度复盘', 'cac7cef0 军团审计', 'd15ec5fc/42df6b5f/53cc1447/3c7438cf/356ca75b 部门 cron'],
      health: null,
    },
    {
      id: 5, name: '指挥调度循环', color: '#22d3ee', icon: '🟣',
      goal: '辉哥 → 数字员工 → 结果回报',
      entries: [
        { tab: 'daily-ops', sub: 'ops-cockpit', label: '📊 运营驾驶舱' },
        { tab: 'foreign-trade-growth', sub: 'ft-selection', label: '🌍 外贸·选品建档' },
      ],
      files: ['api_daily_ops.py', 'daily_ops_orchestrator.py', 'api_foreign_trade.py'],
      crons: [],
      health: null,
    },
    {
      id: 6, name: '审计中心（横切）', color: '#a78bfa', icon: '🛡️',
      goal: '不做业务，只监督/自愈/记账/进化',
      entries: [
        { tab: 'advanced-tools', sub: 'audit-qa',        label: '✅ QA' },
        { tab: 'advanced-tools', sub: 'audit-recovery',  label: '🔧 Recovery' },
        { tab: 'advanced-tools', sub: 'audit-cost',      label: '💰 Cost' },
        { tab: 'advanced-tools', sub: 'audit-evolution', label: '🧬 Evolution' },
        { tab: 'foreign-trade-growth', sub: 'ft-distribution', label: '🌍 外贸·领英获客' },
      ],
      files: ['audit/qa.py', 'audit/recovery.py', 'audit/cost.py', 'audit/evolution.py'],
      crons: [],
      health: null,
    },
  ];

  function paintLoopHeadline(healthById = {}) {
    const colorByState = { '健康': '#4ade80', '异常': '#f87171', '预警': '#fbbf24' };
    for (let id = 0; id <= 6; id += 1) {
      const live = healthById[String(id)] || {};
      const el = document.querySelector(`[data-loop-score="${id}"]`);
      if (!el) continue;
      const scoreText = Number.isFinite(live.score) ? `${live.score}%` : '待采集';
      el.textContent = scoreText;
      el.style.color = colorByState[live.state] || el.style.color;
    }
  }

  function renderLoops(healthById = {}) {
    paintLoopHeadline(healthById);
    const root = document.querySelector('#loopMapList');
    if (!root) return;
    safeSetHTML(root, LOOPS.map(l => {
      const live = healthById[String(l.id)] || {}
      const scoreText = Number.isFinite(live.score) ? `${live.score}%` : '待采集'
      const stateText = live.state || '待采集'
      const stateColor = stateText === '健康' ? '#4ade80' : (stateText === '异常' ? '#f87171' : '#fbbf24')
      return `
      <div class="section-card" style="border-left:4px solid ${l.color}">
        <div class="section-header" style="align-items:center; gap:10px">
          <span class="section-icon">${l.icon}</span>
          <span class="section-label"><b>Loop ${l.id}</b> · ${escapeHtml(l.name)}</span>
          <span style="color:${stateColor}; font-weight:600; margin-left:auto">${stateText} · ${scoreText}</span>
        </div>
        <div class="section-body" style="display:flex; flex-direction:column; gap:8px">
          <div style="color:var(--dim); font-size:13px">🎯 ${escapeHtml(l.goal)}</div>
          <div style="display:flex; flex-wrap:wrap; gap:8px; align-items:center">
            <span style="color:var(--dim); font-size:12px">入口：</span>
            ${l.entries.map(e => `<button class="btn btn-secondary btn-small" onclick="switchSubTab('${e.tab}','${e.sub}')" style="padding:4px 10px; font-size:12px">${escapeHtml(e.label)} →</button>`).join('')}
          </div>
          ${l.files.length ? `<div style="font-size:12px; color:var(--dim)">📁 关键文件：<code style="background:rgba(255,255,255,0.05); padding:2px 6px; border-radius:4px">${l.files.map(f => escapeHtml(f)).join('</code> <code style="background:rgba(255,255,255,0.05); padding:2px 6px; border-radius:4px">')}</code></div>` : ''}
          ${l.crons.length ? `<div style="font-size:12px; color:var(--dim)">⏰ Cron：${l.crons.map(c => escapeHtml(c)).join(' · ')}</div>` : ''}
        </div>
      </div>
    `
    }).join(''));
  }

  async function initLoopMapTab() {
    renderLoops({});
    try {
      const res = await api('loop_health_status');
      if (res && res.success) renderLoops(res.loops || {});
    } catch (error) {
      console.warn('Loop 实时健康度加载失败', error);
    }
    // 预热 creator tab 数据：避免用户点击进入时再等 1-2s
    // 不阻塞 UI，失败静默
    try {
      if (typeof api === 'function' && !window._creatorTabPreheated) {
        window._creatorTabPreheated = true;
        // 异步预热，不 await
        api('creator_get_data', {}).catch(() => { window._creatorTabPreheated = false; });
      }
    } catch (e) {
      /* ignore */
    }
  }

  function loopMapDownloadDoc() {
    window.open('/loops-doc', '_blank');
  }

  window.initLoopMapTab = initLoopMapTab;
  window.loopMapDownloadDoc = loopMapDownloadDoc;
})();
