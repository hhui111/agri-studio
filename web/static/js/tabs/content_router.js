// ===== 内容获客 · 增长总控 =====
// 六账号每日内容循环时间轴（真实状态）+ 保留/核销/回收站/设置
// 数据源：matrix_pipeline_overview + content_loop_status
// 注：装饰性 6 节点 SVG 画布已彻底移除，真实链路一律以时间轴为准。

let CR_OVERVIEW = null;
let CR_LOOP = null;
let CR_LOOP_TIMER = null;

function ensureCrSubtabNavActions() {
  let actions = document.getElementById('crSubtabNavActions');
  const parentNav = document.querySelector('#content-acquisition .sub-tab-nav');
  if (!actions && parentNav) {
    actions = document.createElement('div');
    actions.id = 'crSubtabNavActions';
    actions.style.cssText = 'margin-left:auto; display:flex; gap:6px; background:var(--card2); padding:4px; border-radius:10px; border:1px solid var(--border); flex-shrink:0;';
    actions.innerHTML = `
      <button id="crBtnPipeline" type="button" class="btn" onclick="crSwitchView('pipeline')" style="padding:6px 14px; border-radius:8px; font-size:12px; font-weight:600; background:var(--card); color:var(--text); border:1px solid rgba(139,92,246,0.3); cursor:pointer">📊 总控视图</button>
      <button type="button" class="btn btn-secondary" onclick="crToggleAdvancedPanels()" style="padding:6px 12px; font-size:12px; border-radius:8px; cursor:pointer">⚙️ 高级日志与维护</button>
    `;
    parentNav.appendChild(actions);
  }
  if (actions) {
    actions.style.display = 'flex';
  }
}
window.ensureCrSubtabNavActions = ensureCrSubtabNavActions;

function crSwitchModule(moduleId) {
  const modLoop = document.getElementById('crLoopSection');
  const modA = document.getElementById('sectionPathARealShot');
  const modB = document.getElementById('sectionPathBAiKnowledge');
  const modC = document.getElementById('sectionPathCDemand');

  const btnLoop = document.getElementById('crBtnModule_loop');
  const btnA = document.getElementById('crBtnModule_pathA');
  const btnB = document.getElementById('crBtnModule_pathB');
  const btnC = document.getElementById('crBtnModule_pathC');

  const badgeLoop = document.getElementById('crBadgeModule_loop');
  const badgeA = document.getElementById('crBadgeModule_pathA');
  const badgeB = document.getElementById('crBadgeModule_pathB');
  const badgeC = document.getElementById('crBadgeModule_pathC');

  // 别名统一归一化
  if (moduleId === 'sectionPathARealShot' || moduleId === 'pathA' || moduleId === 'path_a' || moduleId === '2') {
    moduleId = 'pathA';
  } else if (moduleId === 'sectionPathBAiKnowledge' || moduleId === 'pathB' || moduleId === 'path_b' || moduleId === '3') {
    moduleId = 'pathB';
  } else if (moduleId === 'sectionPathCDemand' || moduleId === 'pathC' || moduleId === 'path_c' || moduleId === '4') {
    moduleId = 'pathC';
  } else {
    moduleId = 'loop';
  }

  // 1. 下方只显示对应模块内容，其余完全隐藏
  if (modLoop) modLoop.style.display = (moduleId === 'loop') ? 'block' : 'none';
  if (modA) {
    modA.style.display = (moduleId === 'pathA') ? 'block' : 'none';
    if (moduleId === 'pathA') modA.style.marginTop = '0';
  }
  if (modB) {
    modB.style.display = (moduleId === 'pathB') ? 'block' : 'none';
    if (moduleId === 'pathB') modB.style.marginTop = '0';
  }
  if (modC) {
    modC.style.display = (moduleId === 'pathC') ? 'block' : 'none';
    if (moduleId === 'pathC') modC.style.marginTop = '0';
  }

  // 2. 按钮高亮与发光状态切换
  const baseBtn = 'font-size:12px; padding:6px 14px; cursor:pointer; display:inline-flex; align-items:center; gap:6px; transition:all .2s; border-radius:8px; ';
  if (btnLoop) {
    btnLoop.style.cssText = baseBtn + (moduleId === 'loop'
      ? 'border-color:#10b981; background:rgba(16,185,129,.18); color:#34d399; font-weight:700; box-shadow:0 0 10px rgba(16,185,129,.25)'
      : 'border-color:rgba(16,185,129,.4); background:transparent; color:#34d399; font-weight:600; box-shadow:none');
  }
  if (badgeLoop) {
    badgeLoop.style.background = (moduleId === 'loop') ? 'rgba(16,185,129,.3)' : 'rgba(16,185,129,.2)';
  }

  if (btnA) {
    btnA.style.cssText = baseBtn + (moduleId === 'pathA'
      ? 'border-color:#fb923c; background:rgba(251,146,60,.18); color:#fb923c; font-weight:700; box-shadow:0 0 10px rgba(251,146,60,.25)'
      : 'border-color:rgba(251,146,60,.4); background:transparent; color:#fb923c; font-weight:600; box-shadow:none');
  }
  if (badgeA) {
    badgeA.style.background = (moduleId === 'pathA') ? 'rgba(251,146,60,.3)' : 'rgba(251,146,60,.2)';
  }

  if (btnB) {
    btnB.style.cssText = baseBtn + (moduleId === 'pathB'
      ? 'border-color:#8b5cf6; background:rgba(139,92,246,.18); color:#c4b5fd; font-weight:700; box-shadow:0 0 10px rgba(139,92,246,.25)'
      : 'border-color:rgba(139,92,246,.4); background:transparent; color:#c4b5fd; font-weight:600; box-shadow:none');
  }
  if (badgeB) {
    badgeB.style.background = (moduleId === 'pathB') ? 'rgba(139,92,246,.3)' : 'rgba(139,92,246,.2)';
  }

  if (btnC) {
    btnC.style.cssText = baseBtn + (moduleId === 'pathC'
      ? 'border-color:#06b6d4; background:rgba(6,182,212,.18); color:#22d3ee; font-weight:700; box-shadow:0 0 10px rgba(6,182,212,.25)'
      : 'border-color:rgba(6,182,212,.4); background:transparent; color:#22d3ee; font-weight:600; box-shadow:none');
  }
  if (badgeC) {
    badgeC.style.background = (moduleId === 'pathC') ? 'rgba(6,182,212,.3)' : 'rgba(6,182,212,.2)';
  }

  // 3. 记录会话持久状态并轻量同步 hash
  try {
    sessionStorage.setItem('cr_active_module', moduleId);
    const targetHash = (moduleId === 'pathA')
      ? '#sectionPathARealShot'
      : (moduleId === 'pathB'
        ? '#sectionPathBAiKnowledge'
        : (moduleId === 'pathC' ? '#sectionPathCDemand' : '#crLoopSection'));
    if (window.location.hash !== targetHash) {
      history.replaceState(null, '', targetHash);
    }
  } catch (_) {}

  // 4. 激活对应子面板的数据拉取生命周期
  if (moduleId === 'pathA' && typeof window.initRealShotFourPromosPanel === 'function') {
    try { window.initRealShotFourPromosPanel(); } catch (_) {}
  }
  if (moduleId === 'pathB' && typeof window.initKnowledgeVideoPanel === 'function') {
    try { window.initKnowledgeVideoPanel(); } catch (_) {}
  }
  if (moduleId === 'pathC') {
    if (!window._crDemandProfilesLoaded && typeof window.crDemandLoadProfiles === 'function') {
      try { window.crDemandLoadProfiles(); } catch (_) {}
    }
    if (typeof window.crDemandPoll === 'function') {
      try { window.crDemandPoll(); } catch (_) {}
    }
  }
  try { window.dispatchEvent(new Event('resize')); } catch (_) {}
}
window.crSwitchModule = crSwitchModule;

async function initContentRouterTab() {
  ensureCrSubtabNavActions();
  crSwitchView('pipeline');

  // 根据当前 url hash 或持久化状态决定展示哪个模块
  let initModule = 'loop';
  const hash = window.location.hash;
  if (hash === '#sectionPathARealShot') {
    initModule = 'pathA';
  } else if (hash === '#sectionPathBAiKnowledge') {
    initModule = 'pathB';
  } else if (hash === '#sectionPathCDemand') {
    initModule = 'pathC';
  } else {
    try {
      const saved = sessionStorage.getItem('cr_active_module');
      if (saved && ['loop', 'pathA', 'pathB', 'pathC'].includes(saved)) {
        initModule = saved;
      }
    } catch (_) {}
  }
  crSwitchModule(initModule);

  if (!window.__crHashListenerBound) {
    window.__crHashListenerBound = true;
    window.addEventListener('hashchange', () => {
      if (window.location.hash === '#sectionPathARealShot') crSwitchModule('pathA');
      else if (window.location.hash === '#sectionPathBAiKnowledge') crSwitchModule('pathB');
      else if (window.location.hash === '#sectionPathCDemand') crSwitchModule('pathC');
      else if (window.location.hash === '#crLoopSection') crSwitchModule('loop');
    });
  }

  await Promise.all([
    crRefreshOverview(), 
    crLoopRefresh(),
    loadDailyPathConfig().catch(e => console.warn('[ContentRouter] loadDailyPathConfig failed', e))
  ]);
  // 绑定路径数量输入监听
  ['pathRealCount', 'pathAiCount'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.addEventListener('input', updatePathTotalHint);
  });
  // 初始化路径 A 实拍原片一鱼四吃模块
  if (typeof window.initRealShotFourPromosPanel === 'function') {
    window.initRealShotFourPromosPanel();
  }
  // 初始化路径 B AI 知识视频专属操作面板
  if (typeof window.initKnowledgeVideoPanel === 'function') {
    window.initKnowledgeVideoPanel();
  }
  if (!CR_LOOP_TIMER) {
    CR_LOOP_TIMER = window.setInterval(() => {
      const root = document.getElementById('contentRouterContent');
      if (root && root.offsetParent !== null) {
        crLoopRefresh();
        const modC = document.getElementById('sectionPathCDemand');
        if (modC && modC.style.display !== 'none' && typeof window.crDemandPoll === 'function') {
          window.crDemandPoll();
        }
      }
    }, 5000);
  }
}
window.initContentRouterTab = initContentRouterTab;

// 跨页签跳转至发布看板并平滑定位（自动刷新最新可用成片与待发布任务池）
window.goToPublishingDashboard = async function() {
  if (typeof switchSubTab === 'function') {
    await switchSubTab('content-acquisition', 'ai-fast-mix');
    setTimeout(async () => {
      if (typeof switchFastMixSubTab === 'function') switchFastMixSubTab('publishing');
      if (typeof fastMixLoadPublishSummary === 'function') {
        try { await fastMixLoadPublishSummary(); } catch (_) {}
      }
      if (typeof loadPublishableVideos === 'function') {
        try { await loadPublishableVideos(); } catch (_) {}
      }
      const el = document.getElementById('pub-stage-results');
      if (el) el.scrollIntoView({ behavior: 'smooth' });
    }, 200);
  }
};

// 一键跳转至 ④ 成片与发布 -> AI 素材合格确认面板（#dailyVideoAiMediaReview）
window.goToAiMediaConfirmation = async function() {
  try {
    if (typeof switchSubTab === 'function') {
      await switchSubTab('content-acquisition', 'ai-fast-mix');
    } else if (typeof goMatrixSub === 'function') {
      await goMatrixSub('ai-fast-mix');
    }
    const dailyPanel = document.getElementById('dailyVideoWorkflowPanel');
    if (typeof window.setFastMixMode === 'function' && (!dailyPanel || dailyPanel.style.display === 'none')) {
      await window.setFastMixMode('daily');
    }
    if (typeof window.dailyVideoWorkflowStatus === 'function') {
      await window.dailyVideoWorkflowStatus();
    }
    setTimeout(() => {
      const reviewBox = document.getElementById('dailyVideoAiMediaReview');
      const panel = document.getElementById('dailyVideoWorkflowPanel');
      const target = (reviewBox && reviewBox.style.display !== 'none') ? reviewBox : panel;
      if (target) {
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
      if ((!reviewBox || reviewBox.style.display === 'none') && typeof showToast === 'function') {
        showToast('已跳转到 ④ 成片与发布，当前暂无待人工确认的 AI 素材', 'info');
      }
    }, 200);
  } catch (err) {
    console.warn('goToAiMediaConfirmation failed:', err);
    if (typeof showToast === 'function') {
      showToast('跳转 AI 素材合格确认失败：' + (err.message || err), 'error');
    }
  }
};

// ===== 六账号每日内容增长循环 =====
const CR_LOOP_STATUS = {
  idle:             { label: '待运行', color: 'var(--dim)', bg: 'rgba(148,163,184,.16)' },
  planned:          { label: '① 计划就绪', color: '#22d3ee', bg: 'rgba(34,211,238,.14)' },
  planning:         { label: '① 账号诊断中', color: '#22d3ee', bg: 'rgba(34,211,238,.14)' },
  generating:       { label: '④ AI素材拉取中', color: '#a78bfa', bg: 'rgba(167,139,250,.14)' },
  composing:        { label: '⑤ 混剪合成中', color: '#a78bfa', bg: 'rgba(167,139,250,.14)' },
  awaiting_publish: { label: '⑥ 质检合格待发', color: '#fbbf24', bg: 'rgba(251,191,36,.14)' },
  publishing:       { label: '⑦ 自动发布中', color: '#34d399', bg: 'rgba(52,211,153,.14)' },
  completed:        { label: '⑧ 本轮已完成', color: '#34d399', bg: 'rgba(52,211,153,.14)' },
  partial_completed:{ label: '部分完成', color: '#fb923c', bg: 'rgba(251,146,60,.14)' },
  partial_blocked:  { label: '⑥ 质检拦截', color: '#fb923c', bg: 'rgba(251,146,60,.14)' },
  failed:           { label: '本轮失败', color: '#f87171', bg: 'rgba(248,113,113,.14)' },
  stopped:          { label: '已终止', color: '#94a3b8', bg: 'rgba(148,163,184,.14)' },
  user_stopped:     { label: '已终止', color: '#94a3b8', bg: 'rgba(148,163,184,.14)' },
};

const CR_LOOP_STAGE_INDEX = {
  // 内容循环自身 stage
  account_analysis: 0,
  script_and_ai_media: 3,
  mix_and_quality_gate: 4,
  quality_gate: 5,
  auto_publish: 6,
  archive_and_review: 7,
  // daily_ops 内部 stage（更细）
  accepted: 0,
  start: 0,
  hotspot: 1,
  topic: 1,
  script: 2,
  script_eval: 2,
  verify: 2,
  source: 2,
  cover: 2,
  ai_media: 3,
  confirm: 3,
  compose: 4,
  heartbeat: 4,
  completed: 7,
  failed: 7,
  stopped: 7,
};

// 时间轴 8 列定义（阶段 key + 名称 + 关联的 daily_ops stage 集合，用于按阶段过滤真实日志）
const CR_LOOP_TIMELINE = [
  { key: 'account_analysis',    label: '①账号诊断',   stages: ['account_analysis','accepted','start'] },
  { key: 'topic',               label: '②逐号选题',   stages: ['hotspot','topic'] },
  { key: 'script',              label: '③文案+话题',  stages: ['script','script_eval','verify','source','cover'] },
  { key: 'ai_media',            label: '④AI素材',     stages: ['ai_media','confirm','script_and_ai_media'] },
  { key: 'compose',             label: '⑤混剪合成',   stages: ['compose','mix_and_quality_gate','heartbeat'] },
  { key: 'quality_gate',        label: '⑥质检门禁',   stages: ['quality_gate'] },
  { key: 'auto_publish',        label: '⑦自动发布',   stages: ['auto_publish'] },
  { key: 'archive_and_review',  label: '⑧复盘归档',   stages: ['archive_and_review','completed'] },
];

// 智能核算账号实际进度节点与状态 (Step 1 ~ Step 8)
function crLoopGetAccountStepInfo(account, ctx = {}) {
  const { res = {}, pb = {}, activeCol = -1 } = ctx;
  const state = res.state || {};
  const status = String(account.status || 'planned').toLowerCase();
  const statusText = String(account.status_text || '');
  const rec = ctx.rec || null;

  // 1. 终态发布判定 (Step 8: ⑧复盘归档)
  if (status === 'published' || (rec && ['已发布', '已手动发布'].includes(String(rec.status || ''))) || Boolean(account.published_at)) {
    return {
      stepIndex: 7,
      stepLabel: '第 8 步 · ⑧复盘归档',
      shortLabel: '⑧复盘归档',
      statusText: '已发布 · 正在复盘',
      color: '#047857',
      bg: 'rgba(4,120,87,.12)',
      border: 'rgba(4,120,87,.3)',
      icon: '🏁',
      isPulse: false
    };
  }

  // 2. 自动发布阶段判定 (Step 7: ⑦自动发布)
  if (status === 'publishing' || (rec && String(rec.status) === '发布中')) {
    return {
      stepIndex: 6,
      stepLabel: '第 7 步 · ⑦自动发布',
      shortLabel: '⑦自动发布',
      statusText: '正在提交平台发布...',
      color: '#0284c7',
      bg: 'rgba(2,132,199,.12)',
      border: 'rgba(2,132,199,.3)',
      icon: '🚀',
      isPulse: true
    };
  }
  if (status === 'awaiting_publish' || (rec && ['待发布', '排期待发', '待人工发布'].includes(String(rec.status || '')))) {
    const rScore = account.review_score != null ? account.review_score : (rec && rec.review_score != null ? rec.review_score : 100);
    return {
      stepIndex: 6,
      stepLabel: '第 7 步 · ⑦自动发布',
      shortLabel: '⑦自动发布',
      statusText: `成片质检通过 (${rScore}分) · 待排期发布`,
      color: '#059669',
      bg: 'rgba(5,150,105,.12)',
      border: 'rgba(5,150,105,.3)',
      icon: '🛡️',
      isPulse: false
    };
  }
  if (status === 'publish_failed') {
    return {
      stepIndex: 6,
      stepLabel: '第 7 步 · ⑦自动发布',
      shortLabel: '⑦自动发布',
      statusText: '发布异常 · 可重试',
      color: '#e11d48',
      bg: 'rgba(225,29,72,.12)',
      border: 'rgba(225,29,72,.3)',
      icon: '❌',
      isPulse: false
    };
  }

  // 3. 质检门禁判定 (Step 6: ⑥质检门禁)
  if (status === 'quality_blocked' || (rec && rec.publish_eligible === false)) {
    return {
      stepIndex: 5,
      stepLabel: '第 6 步 · ⑥质检门禁',
      shortLabel: '⑥质检门禁',
      statusText: '质检拦截 · 未达出片标准',
      color: '#d97706',
      bg: 'rgba(217,119,6,.12)',
      border: 'rgba(217,119,6,.3)',
      icon: '🛡️',
      isPulse: false
    };
  }

  // 3.5 质检通过判定 (Step 6: ⑥质检门禁)
  const reviewScore = account.review_score != null ? account.review_score : (rec && rec.review_score != null ? rec.review_score : null);
  const isQualityPassed = (reviewScore !== null && Number(reviewScore) >= 80) || statusText.includes('已质检') || statusText.includes('质检通过') || status === 'quality_passed';
  if (isQualityPassed && status !== 'published' && status !== 'publishing') {
    return {
      stepIndex: 5,
      stepLabel: '第 6 步 · ⑥质检门禁',
      shortLabel: '⑥质检门禁',
      statusText: `成片质检通过 (${reviewScore || 100}分) · 待排期发布`,
      color: '#059669',
      bg: 'rgba(5,150,105,.12)',
      border: 'rgba(5,150,105,.3)',
      icon: '🛡️',
      isPulse: false
    };
  }

  // 4. 检查是否已有成片产出
  const hasVideo = Boolean((rec && (rec.media_id || rec.video_path)) || account.video_path);
  if (hasVideo) {
    if (activeCol === 5 || state.stage === 'quality_gate') {
      return {
        stepIndex: 5,
        stepLabel: '第 6 步 · ⑥质检门禁',
        shortLabel: '⑥质检门禁',
        statusText: '成片已产出 · 画音质检中',
        color: '#0284c7',
        bg: 'rgba(2,132,199,.12)',
        border: 'rgba(2,132,199,.3)',
        icon: '🔍',
        isPulse: true
      };
    }
    return {
      stepIndex: 4,
      stepLabel: '第 5 步 · ⑤混剪合成',
      shortLabel: '⑤混剪合成',
      statusText: '混剪合成完成 · 待质检',
      color: '#059669',
      bg: 'rgba(5,150,105,.12)',
      border: 'rgba(5,150,105,.3)',
      icon: '🎬',
      isPulse: false
    };
  }

  // 5. 混剪合成执行中或失败 (Step 5: ⑤混剪合成)
  if (status === 'failed' && (statusText.includes('合成') || statusText.includes('混剪'))) {
    return {
      stepIndex: 4,
      stepLabel: '第 5 步 · ⑤混剪合成',
      shortLabel: '⑤混剪合成',
      statusText: '混剪合成失败 · 可断点重试',
      color: '#e11d48',
      bg: 'rgba(225,29,72,.12)',
      border: 'rgba(225,29,72,.3)',
      icon: '⚠️',
      isPulse: false
    };
  }
  if (activeCol === 4 || ['compose', 'mix_and_quality_gate', 'heartbeat'].includes(String(state.stage || '')) || statusText.includes('合成')) {
    return {
      stepIndex: 4,
      stepLabel: '第 5 步 · ⑤混剪合成',
      shortLabel: '⑤混剪合成',
      statusText: 'Remotion混剪合成中...',
      color: '#0284c7',
      bg: 'rgba(2,132,199,.12)',
      border: 'rgba(2,132,199,.3)',
      icon: '⚡',
      isPulse: true
    };
  }

  // 6. AI素材阶段 (Step 4: ④AI素材)
  const hasMaterialSlots = Array.isArray(pb.slots) && pb.slots.length > 0;
  const isAwaitingMedia = state.status === 'awaiting_ai_media_confirmation' || statusText.includes('待确认');
  if (isAwaitingMedia) {
    return {
      stepIndex: 3,
      stepLabel: '第 4 步 · ④AI素材',
      shortLabel: '④AI素材',
      statusText: '分镜素材就绪 · 待确认合成',
      color: '#d97706',
      bg: 'rgba(217,119,6,.12)',
      border: 'rgba(217,119,6,.3)',
      icon: '⏸️',
      isPulse: false
    };
  }
  if (hasMaterialSlots && activeCol >= 3) {
    return {
      stepIndex: 3,
      stepLabel: '第 4 步 · ④AI素材',
      shortLabel: '④AI素材',
      statusText: `${pb.slots.length}分镜提示词与素材已齐备`,
      color: '#059669',
      bg: 'rgba(5,150,105,.12)',
      border: 'rgba(5,150,105,.3)',
      icon: '🎨',
      isPulse: false
    };
  }
  if (activeCol === 3 || ['ai_media', 'confirm', 'script_and_ai_media'].includes(String(state.stage || '')) || statusText.includes('素材') || statusText.includes('提示词')) {
    return {
      stepIndex: 3,
      stepLabel: '第 4 步 · ④AI素材',
      shortLabel: '④AI素材',
      statusText: 'API物料匹配与提示词生成中...',
      color: '#0284c7',
      bg: 'rgba(2,132,199,.12)',
      border: 'rgba(2,132,199,.3)',
      icon: '🎨',
      isPulse: true
    };
  }

  // 7. 文案撰写与审证阶段 (Step 3: ③文案+话题)
  const copy = account.copywriting || pb.copywriting || '';
  const auditScore = account.verification_score != null ? account.verification_score : (pb.verification_score != null ? pb.verification_score : null);
  if (copy && copy.length > 10) {
    if (activeCol === 2 || ['script', 'script_eval', 'verify', 'source', 'cover'].includes(String(state.stage || ''))) {
      return {
        stepIndex: 2,
        stepLabel: '第 3 步 · ③文案+话题',
        shortLabel: '③文案+话题',
        statusText: auditScore !== null ? `文案审证 ${auditScore}分 · 待生成素材` : '文案审证与润色中...',
        color: auditScore !== null && Number(auditScore) < 70 ? '#d97706' : '#0284c7',
        bg: 'rgba(2,132,199,.12)',
        border: 'rgba(2,132,199,.3)',
        icon: '📝',
        isPulse: true
      };
    }
    return {
      stepIndex: 2,
      stepLabel: '第 3 步 · ③文案+话题',
      shortLabel: '③文案+话题',
      statusText: auditScore !== null ? `口播脚本就绪 (${auditScore}分)` : '口播脚本已就绪',
      color: '#059669',
      bg: 'rgba(5,150,105,.12)',
      border: 'rgba(5,150,105,.3)',
      icon: '📝',
      isPulse: false
    };
  }
  if (activeCol === 2 || ['script', 'script_eval', 'verify', 'source', 'cover'].includes(String(state.stage || '')) || statusText.includes('文案') || statusText.includes('口播')) {
    return {
      stepIndex: 2,
      stepLabel: '第 3 步 · ③文案+话题',
      shortLabel: '③文案+话题',
      statusText: '差异化口播脚本生成中...',
      color: '#0284c7',
      bg: 'rgba(2,132,199,.12)',
      border: 'rgba(2,132,199,.3)',
      icon: '✍️',
      isPulse: true
    };
  }

  // 8. 逐号选题阶段 (Step 2: ②逐号选题)
  const hasTitle = (account.title && account.title !== '选题生成中') || (pb.title && pb.title !== '选题生成中');
  if (hasTitle) {
    if (activeCol === 1 || ['hotspot', 'topic'].includes(String(state.stage || ''))) {
      return {
        stepIndex: 1,
        stepLabel: '第 2 步 · ②逐号选题',
        shortLabel: '②逐号选题',
        statusText: '选题已选定 · 准备撰写口播',
        color: '#0284c7',
        bg: 'rgba(2,132,199,.12)',
        border: 'rgba(2,132,199,.3)',
        icon: '🎯',
        isPulse: true
      };
    }
    return {
      stepIndex: 1,
      stepLabel: '第 2 步 · ②逐号选题',
      shortLabel: '②逐号选题',
      statusText: '选题已锁定',
      color: '#059669',
      bg: 'rgba(5,150,105,.12)',
      border: 'rgba(5,150,105,.3)',
      icon: '🎯',
      isPulse: false
    };
  }
  if (activeCol === 1 || ['hotspot', 'topic'].includes(String(state.stage || '')) || statusText.includes('选题')) {
    return {
      stepIndex: 1,
      stepLabel: '第 2 步 · ②逐号选题',
      shortLabel: '②逐号选题',
      statusText: '逐号选题匹配中...',
      color: '#0284c7',
      bg: 'rgba(2,132,199,.12)',
      border: 'rgba(2,132,199,.3)',
      icon: '🔍',
      isPulse: true
    };
  }

  // 9. 用户中断 / 暂停状态 (Stopped) 的历史断点自愈展示
  if (status === 'stopped' || state.status === 'stopped') {
    if (hasVideo) {
      return {
        stepIndex: 4,
        stepLabel: '第 5 步 · ⑤混剪合成',
        shortLabel: '⑤混剪合成',
        statusText: '成片已产出 · 循环暂停留存',
        color: '#6366f1',
        bg: 'rgba(99,102,241,.12)',
        border: 'rgba(99,102,241,.3)',
        icon: '⏸️',
        isPulse: false
      };
    }
    if (hasMaterialSlots) {
      return {
        stepIndex: 3,
        stepLabel: '第 4 步 · ④AI素材',
        shortLabel: '④AI素材',
        statusText: '素材已就绪 · 循环暂停留存',
        color: '#6366f1',
        bg: 'rgba(99,102,241,.12)',
        border: 'rgba(99,102,241,.3)',
        icon: '⏸️',
        isPulse: false
      };
    }
    if (copy && copy.length > 10) {
      return {
        stepIndex: 2,
        stepLabel: '第 3 步 · ③文案+话题',
        shortLabel: '③文案+话题',
        statusText: '文案已就绪 · 循环暂停留存',
        color: '#6366f1',
        bg: 'rgba(99,102,241,.12)',
        border: 'rgba(99,102,241,.3)',
        icon: '⏸️',
        isPulse: false
      };
    }
    if (hasTitle) {
      return {
        stepIndex: 1,
        stepLabel: '第 2 步 · ②逐号选题',
        shortLabel: '②逐号选题',
        statusText: '选题已选定 · 循环暂停留存',
        color: '#6366f1',
        bg: 'rgba(99,102,241,.12)',
        border: 'rgba(99,102,241,.3)',
        icon: '⏸️',
        isPulse: false
      };
    }
    return {
      stepIndex: 0,
      stepLabel: '第 1 步 · ①账号诊断',
      shortLabel: '①账号诊断',
      statusText: '诊断已留存 · 待开跑',
      color: '#64748b',
      bg: 'rgba(100,116,139,.12)',
      border: 'rgba(100,116,139,.3)',
      icon: '⏸️',
      isPulse: false
    };
  }

  // 10. 默认初始状态 (Step 1: ①账号诊断)
  return {
    stepIndex: 0,
    stepLabel: '第 1 步 · ①账号诊断',
    shortLabel: '①账号诊断',
    statusText: account.verdict ? `诊断完成 (${account.verdict})` : '账号诊断完成 · 待启动',
    color: '#64748b',
    bg: 'rgba(100,116,139,.12)',
    border: 'rgba(100,116,139,.3)',
    icon: '📊',
    isPulse: false
  };
}

async function crLoopRefresh() {
  try {
    const res = await api('content_loop_status');
    if (!res || !res.success) return;
    CR_LOOP = res;
    crLoopRender(res);
  } catch (e) {
    console.error('crLoopRefresh', e);
  }
}
window.crLoopRefresh = crLoopRefresh;

function crToggleAdvancedPanels() {
  if (typeof switchSubTab === 'function') {
    const parent = document.getElementById('content-acquisition');
    const contentRouter = document.getElementById('content-router');
    if (parent && contentRouter && !contentRouter.classList.contains('active')) {
      switchSubTab('content-acquisition', 'content-router');
    }
  }
  if (typeof crSwitchModule === 'function') {
    crSwitchModule('loop');
  }
  const panels = Array.from(document.querySelectorAll('[data-cr-advanced="1"]'));
  const opening = panels.some(el => el.style.display === 'none' || !el.style.display);
  panels.forEach(el => {
    const shown = el.getAttribute('data-cr-advanced-display') || 'block';
    el.style.display = opening ? shown : 'none';
  });
  const live = document.getElementById('crLoopLiveLog');
  if (live && opening) live.style.display = 'block';
  if (opening) crLoopRenderLive();
}
window.crToggleAdvancedPanels = crToggleAdvancedPanels;

function crLoopRender(res) {
  const state = res.state || {};
  const cfg = res.config || {};
  const runtime = res.runtime || {};
  const dailyState = res.daily_ops_state || {};
  const checkpointState = state.execution_checkpoint || {};
  const isEarlyStage = ['planning', 'planned'].includes(String(state.status || ''));
  const dailyIsStale = isEarlyStage && !['account_analysis', 'accepted', 'start', 'topic'].includes(String(dailyState.stage || ''));
  const dailyUsable = !dailyIsStale && !['', 'idle', 'stopped', 'failed'].includes(String(dailyState.stage || ''));
  const visibleProgress = dailyUsable ? dailyState : checkpointState;
  const accounts = res.accounts || [];
  const counts = state.counts || {};

  const enabled = document.getElementById('crLoopEnabled');
  const startTime = document.getElementById('crLoopStartTime');
  const autoPublish = document.getElementById('crLoopAutoPublish');
  // 防止「正在保存时轮询回填」覆盖用户刚勾选的值；若用户未交互（document 未聚焦）则照常回填
  const cfgDirty = !!window.__crLoopSaving;
  if (enabled && !cfgDirty) enabled.checked = cfg.enabled !== false;
  if (startTime && !cfgDirty && document.activeElement !== startTime) startTime.value = cfg.daily_start_time || '08:30';
  if (autoPublish && !cfgDirty) autoPublish.checked = !!cfg.auto_publish_after_cycle;
  const imageSource = document.getElementById('crLoopImageSource');
  const externalDir = document.getElementById('crLoopExternalDir');
  const videoSource = document.getElementById('crLoopVideoSource');
  const externalVideoDir = document.getElementById('crLoopExternalVideoDir');
  if (imageSource && !cfgDirty) imageSource.value = cfg.image_source_mode || 'hybrid';
  if (externalDir && !cfgDirty && document.activeElement !== externalDir) externalDir.value = cfg.external_image_dir || '';
  if (videoSource && !cfgDirty) videoSource.value = cfg.video_source_mode || 'hybrid';
  if (externalVideoDir && !cfgDirty) externalVideoDir.value = cfg.external_video_dir || '';
  const setText = (id, value) => {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  };
  let effectiveDetail = visibleProgress.detail || runtime.detail || '';
  let effectiveStage = visibleProgress.stage_label || runtime.stage_label || '';
  if (isEarlyStage && (effectiveDetail.includes('混剪') || effectiveDetail.includes('请先添加'))) {
    effectiveDetail = state.message || '正在读取6账号情况并规划选题';
    effectiveStage = '账号诊断';
  }
  const isCompleted = state.status === 'completed' || state.status === 'partial_completed';
  if (isCompleted) {
    effectiveDetail = state.message || '本轮成片已就绪并归档';
    effectiveStage = '复盘归档';
  }

  const activeStates = ['planning', 'generating', 'composing', 'awaiting_publish', 'publishing'];
  const isDailyRunning = String(dailyState.state || '').toLowerCase() === 'running' || !!runtime.running;
  const active = (activeStates.includes(state.status) || isDailyRunning) && !isCompleted;

  // 严格显示当前最新状态，拒绝把已过期的历史报错叠加到当前运行中
  let currentStatus = CR_LOOP_STATUS[state.status] || CR_LOOP_STATUS.idle;
  if (isCompleted) {
    currentStatus = {
      label: '✅ 本轮已完成',
      color: '#34d399',
      bg: 'rgba(52,211,153,.14)'
    };
  } else if (active) {
    let stageName = (effectiveStage || '运行中').replace(/^[①-⑧]\s*/, '').trim();
    if (stageName.endsWith('已完成') || stageName === '完成' || stageName === '已完成') {
      stageName = '就绪';
    }
    currentStatus = {
      label: `⚡ ${stageName}中`,
      color: '#38bdf8',
      bg: 'rgba(56,189,248,.16)'
    };
  } else if (state.status === 'awaiting_ai_media_confirmation') {
    currentStatus = {
      label: '④ AI素材待确认',
      color: '#fbbf24',
      bg: 'rgba(251,191,36,.14)'
    };
  }
  const badge = document.getElementById('crLoopStatusBadge');
  if (badge) {
    badge.textContent = currentStatus.label;
    badge.style.color = currentStatus.color;
    badge.style.background = currentStatus.bg;
  }

  let liveDetail = '';
  if (active) {
    // 正在运行中：只显示当前最新步骤与实时细节，严格去除重复前缀与嵌套
    let cleanDetail = (effectiveDetail || '').trim();
    cleanDetail = cleanDetail.replace(/^【[^】]+】\s*/, '');
    if (effectiveStage) {
      const escapedStage = effectiveStage.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      cleanDetail = cleanDetail.replace(new RegExp(`^(?:${escapedStage}|已完成|完成|运行中)\\s*[·:\\-]\\s*`, 'i'), '');
    }
    const stagePrefix = effectiveStage ? `【${effectiveStage}】` : '';
    liveDetail = cleanDetail
      ? `${stagePrefix}${cleanDetail}`
      : `${stagePrefix}正在执行中...`;
  } else if (isCompleted) {
    let cleanDetail = (effectiveDetail || state.message || '本轮成片已就绪并归档').trim();
    cleanDetail = cleanDetail.replace(/^【[^】]+】\s*/, '').replace(/^(?:已完成|完成)\s*[·:\\-]\\s*/, '');
    liveDetail = `【已完成】${cleanDetail || '本轮成片已就绪并归档'}`;
  } else if (state.status === 'awaiting_ai_media_confirmation') {
    liveDetail = 'AI图片/视频素材已就绪，请人工确认后进入下一步视频合成';
  } else if (['failed', 'interrupted', 'stopped'].includes(String(state.status || ''))) {
    // 失败/停止时才显示失败原因，且不拼接其他正在运行的无意义前缀
    liveDetail = state.message || '本轮执行失败，请查看日志';
  } else {
    liveDetail = state.message || res.loop_policy || '等待每日六账号循环';
  }
  const nextRunEl = document.getElementById('crLoopNextRun');
  if (nextRunEl) {
    if (res.next_run_at) {
      nextRunEl.textContent = res.next_run_at;
      nextRunEl.style.color = '#38bdf8';
    } else {
      nextRunEl.textContent = '已暂停';
      nextRunEl.style.color = 'var(--dim)';
    }
  }
  const accountTotal = Math.max(1, accounts.length || Number(checkpointState.account_total) || 6);
  setText('crLoopPlanCount', `${accounts.length} / ${accountTotal}`);
  setText('crLoopEligibleCount', counts.awaiting_publish || 0);
  setText('crLoopPublishedCount', `${counts.published || 0} / ${accountTotal}`);
  const review = state.review_schedule || {};
  setText('crLoopArchiveCount', review.expected
    ? `${res.archive_count || 0} 份 · 复盘 ${review.scheduled || 0}/${review.expected}`
    : `${res.archive_count || 0} 份`);
  setText('crLoopExternalReady', `已识别 ${res.external_image_ready || 0} / 36`);
  setText('crLoopExternalVideoReady', `已识别 ${res.external_video_ready || 0} / 36`);
  crLoopRenderPromptBoard(res.prompt_board || []);
  const hasCheckpointProgress = !!checkpointState.stage && !isCompleted;
  const progressWrap = document.getElementById('crLoopProgressWrap');
  const progressBar = document.getElementById('crLoopProgressBar');
  const progressText = document.getElementById('crLoopProgressText');
  const progressSource = visibleProgress.progress ?? runtime.progress;
  const progress = isCompleted ? 100 : (Number.isFinite(Number(progressSource)) ? Number(progressSource) : 0);
  if (progressWrap) progressWrap.style.display = (active || hasCheckpointProgress) ? 'block' : 'none';
  if (progressBar) progressBar.style.width = `${Math.max(2, Math.min(100, progress))}%`;
  if (progressText) {
    if (active) {
      progressText.textContent = `${effectiveStage || '正在执行'} · ${effectiveDetail || '处理中...'}`;
    } else if (hasCheckpointProgress) {
      progressText.textContent = `${effectiveStage || currentStatus.label} · ${effectiveDetail || state.message || '已暂停'}`
        + (!isCompleted && checkpointState.heartbeat_at ? ` · 中断前心跳 ${checkpointState.heartbeat_at}` : '');
    } else {
      progressText.textContent = '';
    }
  }
  const startBtn = document.getElementById('crLoopStartBtn');
  if (startBtn) {
    startBtn.disabled = active;
    startBtn.textContent = active ? `⏳ ${runtime.stage_label || '本轮运行中'}` : '▶ 立即跑一轮';
  }
  const resumeBtn = document.getElementById('crLoopResumeBtn');
  if (resumeBtn) {
    const resumable = ['failed', 'interrupted', 'partial_blocked', 'partial_completed', 'stopped'].includes(String(state.status || ''))
      && !!state.checkpoint;
    resumeBtn.style.display = resumable ? 'inline-flex' : 'none';
    resumeBtn.disabled = active || state.resume_status === 'running' || state.resume_status === 'starting';
    resumeBtn.textContent = state.resume_status === 'scheduled'
      ? `⏯ 断点续跑｜自动 ${String(state.resume_next_at || '').slice(11) || '等待中'}`
      : `⏯ 断点续跑${state.resume_attempts ? ` (${state.resume_attempts})` : ''}`;
  }
  // 「采纳修订稿续跑」：仅在审证被卡（failed + resume 未减槽忙碌）时显示，置 reserve 态
  const revBtn = document.getElementById('crLoopResumeRevBtn');
  if (revBtn) {
    const blockedByAudit = ['failed', 'interrupted', 'partial_blocked', 'partial_completed', 'stopped'].includes(String(state.status || ''))
      && !!state.checkpoint
      && String(state.resume_status || '') !== 'running'
      && String(state.resume_status || '') !== 'starting';
    revBtn.style.display = blockedByAudit ? 'inline-flex' : 'none';
    revBtn.disabled = active || state.resume_status === 'running' || state.resume_status === 'starting';
  }

  // 过程安全可视化状态标签与下一步合成按钮联动
  const safetyTag = document.getElementById('crLoopSafetyStateTag');
  const nextSynthBtn = document.getElementById('crLoopNextSynthesizeBtn');
  const goAiConfirmBtn = document.getElementById('crLoopGoAiConfirmBtn');
  const isAwaitingMedia = state.status === 'awaiting_ai_media_confirmation'
    || (runtime.stage_label && runtime.stage_label.includes('待确认'));

  if (goAiConfirmBtn) {
    if (isAwaitingMedia) {
      goAiConfirmBtn.textContent = '✅ 一键去AI素材合格确认（待确认）';
      goAiConfirmBtn.style.background = 'linear-gradient(135deg,#f59e0b,#d97706)';
      goAiConfirmBtn.style.borderColor = '#d97706';
      goAiConfirmBtn.style.color = '#ffffff';
      goAiConfirmBtn.style.boxShadow = '0 2px 10px rgba(245,158,11,.4)';
    } else {
      goAiConfirmBtn.textContent = '🔍 一键去AI素材合格确认';
      goAiConfirmBtn.style.background = 'rgba(245,158,11,.1)';
      goAiConfirmBtn.style.borderColor = 'rgba(245,158,11,.5)';
      goAiConfirmBtn.style.color = '#b45309';
      goAiConfirmBtn.style.boxShadow = 'none';
    }
  }

  if (safetyTag) {
    if (isAwaitingMedia) {
      safetyTag.style.background = '#d1fae5';
      safetyTag.style.color = '#065f46';
      safetyTag.textContent = '⏸ 已暂停在安全断点：请外部生成素材/上传或直接点击合成';
    } else if (active) {
      safetyTag.style.background = '#dbeafe';
      safetyTag.style.color = '#1e3a8a';
      safetyTag.textContent = `⚡ 正在执行：${effectiveStage || status.label}`;
    } else {
      safetyTag.style.background = '#ede9fe';
      safetyTag.style.color = '#5b21b6';
      safetyTag.textContent = status.label || '待命就绪';
    }
  }

  if (nextSynthBtn) {
    // 只要有提示词生成出来，或者当前处于挂起断点，均点亮下一步合成操作入口
    if (isAwaitingMedia || (Array.isArray(res.prompt_board) && res.prompt_board.length > 0)) {
      nextSynthBtn.style.display = 'inline-flex';
      nextSynthBtn.disabled = false;
    } else {
      nextSynthBtn.style.display = 'none';
    }
  }

  const stageIndex = CR_LOOP_STAGE_INDEX[visibleProgress.stage || state.stage];
  crLoopRenderTimeline(res, stageIndex);
  crLoopRenderLive();  // 每次 refresh 也刷新一次实时日志面板

  const root = document.getElementById('crLoopAccounts');
  if (!root) return;
  if (!accounts.length) {
    safeSetHTML(root, '<div style="grid-column:1/-1; color:var(--dim); font-size:12px; padding:10px">尚未生成今日六账号计划；到点自动运行，或点击“立即跑一轮”。</div>');
    return;
  }
  const pbMap = {};
  (res.prompt_board || []).forEach(pb => {
    if (pb.account_key) pbMap[pb.account_key] = pb;
  });
  // 如果当前只有一个运行账号，做单账号兜底匹配
  if ((res.prompt_board || []).length === 1 && accounts.length === 1) {
    pbMap[accounts[0].account_key] = res.prompt_board[0];
  }

  // 映射发布记录与成片，供各账号卡片精准读取成片与真实发布节点
  const recordMap = {};
  (state.publish_records || []).forEach(r => {
    if (r.account_id) recordMap[String(r.account_id)] = r;
    if (r.target_account_id) recordMap[String(r.target_account_id)] = r;
    if (r.account_key) recordMap[String(r.account_key)] = r;
    if (r.account_name) recordMap[String(r.account_name).trim()] = r;
    if (r.title) recordMap[String(r.title).trim()] = r;
  });

  const renderAccountCard = (account) => {
    const pb = pbMap[account.account_key] || {};
    const rec = recordMap[String(account.matrix_account_id)] || recordMap[String(account.account_key)] || recordMap[String(account.account_name || '').trim()] || recordMap[String(account.title || '').trim()] || null;
    const copy = account.copywriting || pb.copywriting || '';
    const title = pb.title || account.title || '选题生成中';
    const topic = pb.topic || account.topic || '#三农';
    const isChannels = ['wechat', 'wechat_channels', 'channels', 'weixin'].includes(String(account.platform || '').toLowerCase());
    const platform = isChannels ? '视频号' : '抖音';
    const color = isChannels ? '#0e7490' : '#be123c';
    const score = account.health_score === null || account.health_score === undefined ? '暂无分' : `${account.health_score}分`;
    const accountStatus = String(account.status || 'planned');
    const blocked = ['blocked', 'failed', 'quality_blocked', 'publish_failed'].includes(accountStatus);
    const stateColor = blocked ? '#b91c1c' : (accountStatus === 'published' ? '#047857' : '#b45309');
    const stepInfo = crLoopGetAccountStepInfo(account, { res, pb, rec, activeCol: stageIndex });
    const auditScore = account.verification_score != null ? account.verification_score : (pb.verification_score != null ? pb.verification_score : null);
    const auditBadge = auditScore !== null
      ? `<span style="font-size:10px; color:${Number(auditScore)>=70?'#047857':'#b91c1c'}">🔍 审证 ${auditScore}分</span>`
      : '';
    return `<div style="padding:12px; border-radius:10px; background:var(--card2); border:1px solid ${color}44; min-width:0">
      <div style="display:flex; align-items:center; justify-content:space-between; gap:8px">
        <div style="font-size:12px; font-weight:800; color:${color}">${platform} · ${escapeHtml(account.account_name || account.account_key || '账号')}</div>
        <div style="display:flex; gap:6px; align-items:center">
          ${auditBadge}
          <span style="font-size:10px; font-weight:600; color:${stateColor}">${escapeHtml(accountStatus === 'awaiting_publish' ? '待排期发布' : (account.status_text || '内容已安排'))}</span>
        </div>
      </div>
      <div style="margin-top:7px; color:var(--text); font-size:13px; font-weight:700; line-height:1.5">${escapeHtml(title)}</div>
      <div style="margin-top:6px; color:var(--dim); font-size:11px; line-height:1.5">${escapeHtml(account.content_direction || account.positioning || '农业信息内容')}</div>
      <div style="display:flex; gap:8px; flex-wrap:wrap; margin-top:7px; font-size:10px; color:var(--dim)">
        <span>健康 ${escapeHtml(score)}</span>
        <span>诊断 ${escapeHtml(account.verdict || '待积累')}</span>
        <span>${escapeHtml(topic)}</span>
      </div>
      ${copy ? `
      <div style="margin-top:8px; padding:8px 10px; border-radius:6px; background:var(--inset); border:1px solid var(--border)">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px">
          <span style="font-size:11px; font-weight:700; color:#047857">📝 今日口播脚本</span>
          <button class="btn btn-secondary btn-small" type="button" data-copy-text="${escapeHtml(copy)}" onclick="navigator.clipboard.writeText(this.dataset.copyText).then(()=>showToast('已复制口播文案','success'))" style="height:20px; padding:1px 6px; font-size:10px">📋 复制</button>
        </div>
        <div style="font-size:11px; color:var(--text); line-height:1.6; max-height:88px; overflow-y:auto; white-space:pre-wrap; word-break:break-all">${escapeHtml(copy)}</div>
      </div>` : ''}
      <div style="margin-top:8px; padding:4px 8px; font-size:10.5px; font-weight:600; color:${stepInfo.color}; background:${stepInfo.bg}; border:1px solid ${stepInfo.border}; border-radius:6px; display:inline-flex; align-items:center; gap:5px; max-width:100%; box-sizing:border-box">
        <span>${stepInfo.icon}</span>
        <span style="letter-spacing:0.2px">${escapeHtml(stepInfo.stepLabel)}</span>
        <span style="opacity:0.35">|</span>
        <span style="font-weight:400; overflow:hidden; text-overflow:ellipsis; white-space:nowrap">${escapeHtml(stepInfo.statusText)}</span>
      </div>
    </div>`;
  };
  // 按平台分成两行显示：抖音 3 号一行、视频号 3 号一行，slot 升序稳定排序
  const bySlot = (a, b) => (parseInt(a.slot,10)||0) - (parseInt(b.slot,10)||0);
  const isWechatPlat = (p) => ['wechat', 'wechat_channels', 'channels', 'weixin'].includes(String(p || '').toLowerCase());
  const douyin = accounts.filter(a => !isWechatPlat(a.platform)).sort(bySlot);
  const wechat = accounts.filter(a => isWechatPlat(a.platform)).sort(bySlot);
  const rowStyle = 'display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:9px';
  const emptyCol = '<div style="padding:12px; border-radius:10px; background:var(--card2); border:1px dashed var(--border); color:var(--dim); font-size:11px; text-align:center; min-width:0">— 本轮未安排生产任务 —</div>';
  const pad = (list) => {
    const html = list.map(renderAccountCard).join('');
    const missing = Math.max(0, 3 - list.length);
    return html + emptyCol.repeat(missing);
  };
  const sectionHeader = (icon, name, color, list) => `
    <div style="display:flex; align-items:center; gap:8px; margin:${list === douyin ? '2px' : '10px'} 0 6px">
      <span style="font-size:14px">${icon}</span>
      <span style="font-weight:700; font-size:12px; color:${color}">${name}</span>
      <span style="font-size:10px; color:var(--dim)">${list.length} / 3</span>
    </div>`;
  root.style.display = 'block';
  safeSetHTML(root, `
    ${sectionHeader('🎵', '抖音', '#be123c', douyin)}
    <div style="${rowStyle}">${pad(douyin)}</div>
    ${sectionHeader('🟧', '视频号', '#0e7490', wechat)}
    <div style="${rowStyle}">${pad(wechat)}</div>
  `);
  crLoopRenderResults(state.publish_records || []);
}

function crLoopRenderPromptBoard(rows) {
  const root = document.getElementById('crLoopPromptBoard');
  if (!root) return;
  if (!Array.isArray(rows) || !rows.length) {
    safeSetHTML(root, '<div style="font-size:12px;color:var(--dim);padding:16px;text-align:center">本轮尚未产出提示词。点击“立即跑一轮”后将自动完成诊断、选题与文案，并在此按账号呈现 36 分镜提示词与外部素材上传入口。</div>');
    return;
  }
  safeSetHTML(root, rows.map(row => {
    const slots = Array.isArray(row.slots) ? row.slots : []
    const accKey = row.account_key || ('row_' + row.row_index)
    const isAiRow = Boolean(row.is_ai || row.path_lane === 'ai')
    const coverOptionsHtml = isAiRow ? `
              <option value="auto" ${row.raw_cover_type==='auto' || (!row.raw_cover_type && row.cover_type==='auto') ? 'selected' : ''}>✨ AI 智能推荐 (${row.cover_type || 'auto'})</option>
              <option value="policy" ${row.raw_cover_type==='policy' || (!row.raw_cover_type && row.cover_type==='policy') ? 'selected' : ''}>政策解读</option>
              <option value="technique" ${row.raw_cover_type==='technique' || (!row.raw_cover_type && row.cover_type==='technique') ? 'selected' : ''}>农技实操</option>
              <option value="market" ${row.raw_cover_type==='market' || (!row.raw_cover_type && row.cover_type==='market') ? 'selected' : ''}>市场行情</option>
              <option value="experience" ${row.raw_cover_type==='experience' || (!row.raw_cover_type && row.cover_type==='experience') ? 'selected' : ''}>避坑实录</option>
              <option value="none" ${row.raw_cover_type==='none' ? 'selected' : ''}>无封面</option>
    ` : `
              <option value="poster" ${row.raw_cover_type==='poster' || (!row.raw_cover_type && (row.cover_type==='poster' || !row.cover_type)) ? 'selected' : ''}>招商海报（默认）</option>
              <option value="policy" ${row.raw_cover_type==='policy' || (!row.raw_cover_type && row.cover_type==='policy') ? 'selected' : ''}>政策解读</option>
              <option value="technique" ${row.raw_cover_type==='technique' || (!row.raw_cover_type && row.cover_type==='technique') ? 'selected' : ''}>农技实操</option>
              <option value="market" ${row.raw_cover_type==='market' || (!row.raw_cover_type && row.cover_type==='market') ? 'selected' : ''}>市场行情</option>
              <option value="experience" ${row.raw_cover_type==='experience' || (!row.raw_cover_type && row.cover_type==='experience') ? 'selected' : ''}>避坑实录</option>
              <option value="none" ${row.raw_cover_type==='none' ? 'selected' : ''}>无封面</option>
              <option value="auto" ${row.raw_cover_type==='auto' ? 'selected' : ''}>✨ AI 智能匹配 (${row.cover_type || 'auto'})</option>
    `
    const endingOptionsHtml = isAiRow ? `
              <option value="auto" ${row.raw_ending_type==='auto' || (!row.raw_ending_type && row.ending_type==='auto') ? 'selected' : ''}>✨ 闭环匹配 (${row.ending_type || 'auto'})</option>
              <option value="policy" ${row.raw_ending_type==='policy' || (!row.raw_ending_type && row.ending_type==='policy') ? 'selected' : ''}>政策解读片尾</option>
              <option value="technique" ${row.raw_ending_type==='technique' || (!row.raw_ending_type && row.ending_type==='technique') ? 'selected' : ''}>农技实操片尾</option>
              <option value="market" ${row.raw_ending_type==='market' || (!row.raw_ending_type && row.ending_type==='market') ? 'selected' : ''}>市场行情片尾</option>
              <option value="experience" ${row.raw_ending_type==='experience' || (!row.raw_ending_type && row.ending_type==='experience') ? 'selected' : ''}>避坑实录片尾</option>
              <option value="static" ${row.raw_ending_type==='static' ? 'selected' : ''}>静态片尾</option>
              <option value="none" ${row.raw_ending_type==='none' ? 'selected' : ''}>无片尾</option>
    ` : `
              <option value="remotion" ${row.raw_ending_type==='remotion' || (!row.raw_ending_type && (row.ending_type==='remotion' || !row.ending_type)) ? 'selected' : ''}>招商海报片尾（默认）</option>
              <option value="policy" ${row.raw_ending_type==='policy' || (!row.raw_ending_type && row.ending_type==='policy') ? 'selected' : ''}>政策解读片尾</option>
              <option value="technique" ${row.raw_ending_type==='technique' || (!row.raw_ending_type && row.ending_type==='technique') ? 'selected' : ''}>农技实操片尾</option>
              <option value="market" ${row.raw_ending_type==='market' || (!row.raw_ending_type && row.ending_type==='market') ? 'selected' : ''}>市场行情片尾</option>
              <option value="experience" ${row.raw_ending_type==='experience' || (!row.raw_ending_type && row.ending_type==='experience') ? 'selected' : ''}>避坑实录片尾</option>
              <option value="static" ${row.raw_ending_type==='static' ? 'selected' : ''}>静态片尾</option>
              <option value="none" ${row.raw_ending_type==='none' ? 'selected' : ''}>无片尾</option>
              <option value="auto" ${row.raw_ending_type==='auto' ? 'selected' : ''}>✨ 闭环匹配 (${row.ending_type || 'auto'})</option>
    `
    return `<div style="padding:14px;border:1px solid #ddd6fe;border-radius:10px;background:var(--card)">
      <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px">
        <div style="font-size:13px;font-weight:800;color:var(--text);display:flex;align-items:center;gap:12px;flex-wrap:wrap">
          <div>📌 <span style="color:#6d28d9">${escapeHtml(accKey)}</span> · ${escapeHtml(row.title || '未命名')} · <span style="font-size:11px;color:#047857">${slots.length} 个分镜槽位</span></div>

          <div style="display:flex;align-items:center;gap:6px;font-size:11px;color:var(--text);background:var(--inset);border:1px solid var(--border);padding:2px 8px;border-radius:6px">
            封面：
            <select onchange="crLoopUpdateRowOverride(${row.row_index}, 'cover_type', this.value)" style="background:var(--card);color:var(--text);border:1px solid var(--border);border-radius:4px;outline:none;padding:1px 4px">
              ${coverOptionsHtml}
            </select>
            片尾：
            <select onchange="crLoopUpdateRowOverride(${row.row_index}, 'ending_type', this.value)" style="background:var(--card);color:var(--text);border:1px solid var(--border);border-radius:4px;outline:none;padding:1px 4px">
              ${endingOptionsHtml}
            </select>
          </div>
        </div>
        <button class="btn btn-secondary" onclick="crLoopCopyAccountPrompts('${accKey}')" style="height:26px;padding:2px 9px;font-size:11px;border-color:#c4b5fd;color:#5b21b6">
          📋 一键复制该账号全部分镜Prompt
        </button>
      </div>
      <div style="margin-top:10px;padding:8px 10px;border-radius:7px;background:var(--inset);border:1px solid var(--border);font-size:11px;line-height:1.6;color:var(--text)">
        <div><b>话题：</b><span style="color:var(--text)">${escapeHtml(row.topic || '—')}</span></div>
        <div style="display:flex; justify-content:space-between; align-items:flex-start">
          <div><b>口播文案：</b><span style="color:var(--text)">${escapeHtml(row.copywriting || '—')}</span></div>
          <button class="btn btn-secondary" onclick="crLoopDeleteAccountData('${accKey}')" style="margin-left:8px; flex-shrink:0; height:22px; padding:2px 8px; font-size:11px; border-color:#ef4444; color:#ef4444" title="物理删除该原视频及相关的过程资料">🗑️ 删除</button>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:9px;margin-top:10px">
        ${slots.map((slot, i) => {
          const sIdx = Number(slot.slot_index != null ? slot.slot_index : i)
          const isVid = slot.type === 'video'
          const pmt = slot.prompt || ''
          return `<div style="padding:10px;border:1px solid var(--border);border-left:4px solid ${isVid ? '#1d4ed8' : '#047857'};background:var(--card);border-radius:6px;display:flex;flex-direction:column;justify-content:space-between">
            <div>
              <div style="display:flex;align-items:center;justify-content:space-between">
                <span style="font-size:11px;font-weight:700;color:${isVid ? '#1d4ed8' : '#047857'}">${isVid ? '🎬 视频提示词' : '🖼️ 图片提示词'} · 分镜 ${sIdx + 1}</span>
                <button class="btn btn-secondary" onclick="crLoopCopySinglePrompt('${accKey}', ${sIdx})" style="height:22px;padding:1px 6px;font-size:10px;border-color:var(--border)">复制</button>
              </div>
              <div style="font-size:11px;color:var(--text);margin-top:6px;line-height:1.5;white-space:pre-wrap;max-height:88px;overflow-y:auto;background:var(--inset);border:1px solid var(--border);padding:6px;border-radius:4px">${escapeHtml(pmt || '等待生成…')}</div>
            </div>
            <div style="margin-top:8px;padding-top:8px;border-top:1px dashed var(--border);display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px">
              <span id="slot_status_${accKey}_${sIdx}" style="font-size:11px;color:${slot.source === 'manual_upload' || slot.model === 'external_manual_upload' ? '#047857' : 'var(--text)'}">
                ${slot.source === 'manual_upload' || slot.model === 'external_manual_upload' ? '✅ 外部素材已绑定' : (slot.model || '待上传外部素材')}
              </span>
              <label class="btn btn-secondary" style="height:22px;padding:1px 8px;font-size:10px;cursor:pointer;background:#f5f3ff;border-color:#7c3aed;color:#5b21b6;margin-bottom:0">
                📤 上传外部素材
                <input type="file" accept="image/*,video/*" style="display:none" onchange="crLoopUploadSlotMedia(this, '${accKey}', ${sIdx})">
              </label>
            </div>
          </div>`
        }).join('') || '<div style="font-size:11px;color:var(--dim)">分镜槽位生成中…</div>'}
      </div>
    </div>`
  }).join(''));
}
window.crLoopRenderPromptBoard = crLoopRenderPromptBoard;

async function crLoopUpdateRowOverride(rowIndex, key, value) {
  try {
    const res = await api('daily_video_workflow_update_row_override', {
      row_index: rowIndex,
      key: key,
      value: value
    });
    if (!res || !res.success) {
      alert('更新行级封面/片尾配置失败: ' + (res && res.error ? res.error : '未知错误'));
      return;
    }
    // 立即刷新看板状态
    if (typeof crLoopRefresh === 'function') {
      await crLoopRefresh();
    }
  } catch (err) {
    console.error('crLoopUpdateRowOverride error:', err);
    alert('请求失败: ' + err.message);
  }
}
window.crLoopUpdateRowOverride = crLoopUpdateRowOverride;

async function crLoopCopySinglePrompt(accountKey, slotIndex) {
  if (!CR_LOOP || !Array.isArray(CR_LOOP.prompt_board)) return;
  const row = CR_LOOP.prompt_board.find(r => (r.account_key || ('row_' + r.row_index)) === accountKey);
  if (!row || !Array.isArray(row.slots)) return;
  const s = row.slots.find(item => Number(item.slot_index != null ? item.slot_index : -1) === slotIndex) || row.slots[slotIndex];
  if (s && s.prompt) {
    await navigator.clipboard.writeText(s.prompt);
    alert(`分镜 ${slotIndex + 1} 提示词已复制到剪贴板！`);
  }
}
window.crLoopCopySinglePrompt = crLoopCopySinglePrompt;

async function crLoopCopyAccountPrompts(accountKey) {
  if (!CR_LOOP || !Array.isArray(CR_LOOP.prompt_board)) return;
  const row = CR_LOOP.prompt_board.find(r => (r.account_key || ('row_' + r.row_index)) === accountKey);
  if (!row || !Array.isArray(row.slots)) return;
  const texts = [`【${accountKey} - ${row.title || ''}】`];
  row.slots.forEach((s, i) => {
    texts.push(`分镜${i + 1} (${s.type === 'video' ? '视频' : '图片'}): ${s.prompt || ''}`);
  });
  await navigator.clipboard.writeText(texts.join('\n\n'));
  alert(`账号【${accountKey}】的 ${row.slots.length} 个分镜提示词已全部复制到剪贴板！`);
}
window.crLoopCopyAccountPrompts = crLoopCopyAccountPrompts;

async function crLoopDeleteAccountData(accountKey) {
  if (!await confirm(`确定要彻底删除账号【${accountKey}】的当前视频及其生成的物理文件吗？\n\n此操作将销毁该集的分镜、提示词及磁盘缓存，操作不可逆。`)) return;
  try {
    const res = await api('cr_loop_delete_account_data', { account_key: accountKey });
    if (!res?.success) {
      showToast(res?.error || '删除失败', 'error');
      return;
    }
    showToast(res.message || '删除成功', 'success');
    crLoopRefresh();
  } catch(e) {
    showToast('请求异常', 'error');
  }
}
window.crLoopDeleteAccountData = crLoopDeleteAccountData;

async function crLoopUploadSlotMedia(input, accountKey, slotIndex) {
  const file = input.files && input.files[0];
  if (!file) return;
  const statusEl = document.getElementById(`slot_status_${accountKey}_${slotIndex}`);
  if (statusEl) {
    safeSetHTML(statusEl, '<span style="color:#fbbf24">⏳ 上传中…</span>');
  }
  const formData = new FormData();
  formData.append('file', file);
  formData.append('account_key', accountKey);
  formData.append('slot_index', slotIndex);

  try {
    const res = await fetch('/api/content_loop/upload_slot_media', {
      method: 'POST',
      body: formData
    });
    const data = await res.json();
    if (data && data.success) {
      if (statusEl) {
        safeSetHTML(statusEl, '<span style="color:#34d399">✅ 外部素材已绑定</span>');
      }
      alert(`分镜 ${slotIndex + 1} 素材上传成功并已注册！`);
      crLoopRefresh();
    } else {
      safeSetHTML(statusEl, '<span style="color:#f87171">❌ 上传失败</span>');
      alert('上传失败：' + (data.error || '未知错误'));
    }
  } catch (err) {
    safeSetHTML(statusEl, '<span style="color:#f87171">❌ 网络错误</span>');
    alert('上传异常：' + err.message);
  }
}
window.crLoopUploadSlotMedia = crLoopUploadSlotMedia;

async function crLoopConfirmAndSynthesize(forceProceed = false) {
  const btn = document.getElementById('crLoopNextSynthesizeBtn');
  if (btn) {
    btn.disabled = true;
    btn.textContent = '⏳ 正在提交并启动视频合成…';
  }
  try {
    const res = await api('daily_video_workflow_confirm_ai_media', {
      selected_item_ids: [],
      force_proceed: !!forceProceed,
    });
    if (res && res.success) {
      alert('素材已确认，已正式进入下一步【视频合成】！');
      crLoopRefresh();
    } else if (res && (res.duration_insufficient || res.requires_decision)) {
      if (typeof window.showDailyVideoDurationShortfallModal === 'function') {
        window.showDailyVideoDurationShortfallModal(
          res,
          async () => {
            const refillRes = await api('daily_video_workflow_refill_ai_media', {});
            if (refillRes && refillRes.success) {
              alert(refillRes.message || '补充拉取完成！');
              crLoopRefresh();
            } else {
              alert('补充拉取失败：' + ((refillRes && refillRes.error) || '未知错误'));
            }
          },
          () => crLoopConfirmAndSynthesize(true)
        );
      } else {
        const proceed = confirm(res.error + '\n\n点击【确定】直接进入下一步视频合成，点击【取消】返回补充素材。');
        if (proceed) {
          return crLoopConfirmAndSynthesize(true);
        }
      }
      if (btn) {
        btn.disabled = false;
        btn.textContent = '▶ 素材已就绪，进入下一步视频合成';
      }
    } else {
      alert('启动合成失败：' + (res.error || '未知错误'));
      if (btn) {
        btn.disabled = false;
        btn.textContent = '▶ 素材已就绪，进入下一步视频合成';
      }
    }
  } catch (err) {
    alert('请求异常：' + err.message);
    if (btn) {
      btn.disabled = false;
      btn.textContent = '▶ 素材已就绪，进入下一步视频合成';
    }
  }
}
window.crLoopConfirmAndSynthesize = crLoopConfirmAndSynthesize;


async function crLoopSelectExternalVideoDir() {
  try {
    const res = await api('select_folder_ui', {});
    if (!res || !res.success || !res.path) {
      if (res && res.error) showToast(res.error, 'error');
      return;
    }
    const input = document.getElementById('crLoopExternalVideoDir');
    if (input) input.value = res.path;
    await crLoopSaveConfig();
  } catch (e) {
    showToast('选择外部视频目录失败：' + (e.message || e), 'error');
  }
}
window.crLoopSelectExternalVideoDir = crLoopSelectExternalVideoDir;

function crLoopRenderResults(records) {
  const section = document.getElementById('crLoopResultsSection');
  const root = document.getElementById('crLoopResults');
  const summary = document.getElementById('crLoopResultsSummary');
  if (!section || !root || !summary) return;
  const items = Array.isArray(records) ? records.filter(item => item && (item.media_id || item.video_path)) : [];
  if (!items.length) {
    section.style.display = 'none';
    root.innerHTML = '';
    summary.textContent = '本轮尚未产出成片';
    return;
  }
  section.style.display = 'block';
  const ready = items.filter(item => ['待发布', '已发布', '发布中', '成片已生成', '待人工发布', '排期待发'].includes(String(item.status || '')) || !!(item.media_id || item.video_path)).length;
  summary.textContent = `共 ${items.length} 条成片 · ${ready} 条可播放/待发布`;
  safeSetHTML(root, items.map(item => {
    const mediaId = String(item.media_id || '').trim()
    const src = mediaId ? `/media/${encodeURIComponent(mediaId)}` : ''
    const statusText = String(item.status || '成片已生成')
    const ok = ['待发布', '已发布', '发布中', '成片已生成', '待人工发布', '排期待发'].includes(statusText) || !!(item.media_id || item.video_path)
    const statusColor = ok ? '#34d399' : '#fbbf24'
    const title = escapeHtml(item.title || item.video_name || '本轮成片')
    const account = escapeHtml(item.account_name || '未绑定账号')
    const synthTime = escapeHtml(item.synthesized_at || item.created_at || item.updated_at || '')
    const message = escapeHtml(item.message || '')
    return `<div style="padding:12px; border-radius:10px; background:var(--card2); border:1px solid rgba(52,211,153,.22); min-width:0; display:flex; flex-direction:column; justify-content:space-between">
      <div>
        ${src ? `<video controls preload="metadata" src="${src}" style="display:block; width:100%; max-height:360px; aspect-ratio:9/16; object-fit:contain; background:#020617; border-radius:8px"></video>` : ''}
        <div style="display:flex; align-items:flex-start; justify-content:space-between; gap:8px; margin-top:10px">
          <div style="font-size:13px; font-weight:800; color:var(--text); line-height:1.5">${title}</div>
          <span style="flex:none; padding:2px 7px; border-radius:8px; font-size:10px; color:${statusColor}; background:${ok ? 'rgba(52,211,153,.12)' : 'rgba(251,191,36,.12)'}">${escapeHtml(statusText)}</span>
        </div>
        <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-top:6px; font-size:11px; color:var(--dim)">
          <span style="color:var(--text); font-weight:600">${account}</span>
          ${synthTime ? `<span style="padding:1px 6px; border-radius:4px; background:rgba(34,211,238,.12); color:#22d3ee; font-size:10px; font-family:ui-monospace,Menlo,Consolas,monospace">🎬 合成时间：${synthTime}</span>` : ''}
        </div>
      </div>
      ${message ? `<div style="margin-top:6px; font-size:10px; color:var(--dim); line-height:1.5">${message}</div>` : ''}
    </div>`
  }).join(''));
}
window.crLoopRenderResults = crLoopRenderResults;

// 把账号当前 status 或账号对象映射到时间轴哪一列
function crLoopAccountStep(statusOrAccount, ctx = {}) {
  if (statusOrAccount && typeof statusOrAccount === 'object') {
    const info = crLoopGetAccountStepInfo(statusOrAccount, ctx);
    return info.stepIndex;
  }
  const s = String(statusOrAccount || '').toLowerCase();
  if (s === 'planned' || s === 'blocked') return 0;
  if (s === 'producing') return 3;
  if (s === 'failed') return 4;
  if (s === 'quality_blocked') return 5;
  if (s === 'awaiting_publish' || s === 'publishing' || s === 'publish_failed') return 6;
  if (s === 'published') return 7;
  return -1;
}
window.crLoopAccountStep = crLoopAccountStep;
window.crLoopGetAccountStepInfo = crLoopGetAccountStepInfo;

// 时间轴渲染：8 列 · 阶段名 / 完成或耗时 / 数字进度；活跃列脉冲高亮 + detail 一行字
function crLoopRenderTimeline(res, activeIdx) {
  const track = document.getElementById('crLoopTimelineTrack');
  if (!track) return;
  if (!track.dataset.stageBound) {
    track.dataset.stageBound = '1';
    track.addEventListener('click', (event) => {
      const step = event.target.closest('.cr-loop-step');
      if (!step || !track.contains(step)) return;
      const idx = Number(step.dataset.col);
      if (Number.isInteger(idx)) crLoopShowStageLog(idx);
    });
  }
  const state = res.state || {};
  const runtime = res.runtime || {};
  const daily = res.daily_ops_state || {};
  const checkpoint = state.execution_checkpoint || {};
  const dailyUsable = !['', 'idle', 'stopped', 'failed'].includes(String(daily.stage || ''));
  const progressState = dailyUsable ? daily : checkpoint;
  const accounts = res.accounts || [];
  const counts = state.counts || {};

  // 每列统计（真实物理成片与质量门禁严格解耦）
  const cntPublished = counts.published || 0;
  const cntAwait = counts.awaiting_publish || 0;
  const cntPublishing = counts.publishing || 0;
  const cntQualityBlocked = counts.quality_blocked || 0;
  const cntFailed = counts.failed || 0;
  const cntProducing = counts.producing || 0;

  // 物理视频成功生成数（已通过合成的账号：包括质检拦截、待发、发布中、已发）
  const cntProduced = cntAwait + cntPublishing + cntPublished + cntQualityBlocked;

  const isSingle = state.trigger === 'single_test' || accounts.length === 1;
  const total = accounts.length || (isSingle ? 1 : (Number(checkpoint.account_total) || 0));
  const denominator = isSingle ? 1 : (total || (cntProduced > 0 ? Math.max(6, cntProduced) : 6));

  // ⑤ 混剪合成展示口径
  let composeText = '待合成';
  if (cntProduced > 0) {
    composeText = cntFailed > 0
      ? `${cntProduced}/${denominator} 出片 (${cntFailed} 失败)`
      : `${cntProduced}/${denominator} 出片`;
  } else if (cntFailed > 0) {
    composeText = `0/${denominator} 出片 (${cntFailed} 失败待补跑)`;
  } else if (cntProducing > 0) {
    composeText = `${cntProducing}/${denominator} 合成中`;
  }

  // ⑥ 质检门禁展示口径（仅针对真实出片的视频做拦截/通过统计）
  let qualityText = '—';
  if (cntProduced > 0) {
    if (cntQualityBlocked > 0) {
      qualityText = `拦截 ${cntQualityBlocked} · 通过 ${cntProduced - cntQualityBlocked}`;
    } else {
      qualityText = `全过 ${cntProduced}/${cntProduced}`;
    }
  } else if (cntFailed > 0) {
    qualityText = '待质检 (合成未完成)';
  }

  const stageStat = {
    account_analysis:   total ? `${total}/${denominator} 就绪` : '待启动',
    topic:              total ? `${total}/${denominator} 已定题` : '待选题',
    script:             checkpoint.script_done ? `${total}/${denominator} 已完成` : (total ? `${total}/${denominator} 文案` : '待生成'),
    ai_media:           (checkpoint.image_plan || checkpoint.video_plan)
      ? `图片 ${checkpoint.image_done || 0}/${checkpoint.image_plan || 0} · 视频 ${checkpoint.video_done || 0}/${checkpoint.video_plan || 0}`
      : (cntProducing || cntAwait || cntPublished ? `${Math.max(cntProducing,0)} 生产 / ${denominator}` : '待生产'),
    compose:            composeText,
    quality_gate:       qualityText,
    auto_publish:       cntPublishing || cntAwait || cntPublished ? `发布 ${cntPublished} · 待 ${cntAwait} · 中 ${cntPublishing}` : '待发布',
    archive_and_review: `${res.archive_count || 0} 份历史`,
  };

  let detailFor = progressState.detail || state.message || runtime.detail || '';
  const stageDaily = String(progressState.stage || '').toLowerCase();
  const dailyIdx = CR_LOOP_STAGE_INDEX[stageDaily];
  const status = String(state.status || 'idle');
  // 活跃列：若处于 planning/planned，严格锁定在第 0/1 列，杜绝历史 compose 阶段劫持
  let activeCol = Number.isInteger(dailyIdx) ? dailyIdx : (Number.isInteger(activeIdx) ? activeIdx : -1);
  if (['planning', 'planned'].includes(status)) {
    activeCol = state.stage === 'topic' ? 1 : 0;
    if (detailFor.includes('混剪') || detailFor.includes('请先添加')) {
      detailFor = state.message || '正在读取6账号情况并规划选题';
    }
  }
  const finished = ['completed','partial_blocked','failed','stopped'].includes(status);
  const interrupted = status === 'interrupted';
  if (!finished && activeCol === 7) {
    // 尚未真正终态完成时，杜绝因子任务误报或混剪收尾而超前触发第 8 列（⑧复盘归档）
    const stateIdx = CR_LOOP_STAGE_INDEX[state.stage];
    if (Number.isInteger(stateIdx) && stateIdx < 7) {
      activeCol = stateIdx;
    } else if (status === 'composing') {
      activeCol = 4;
    } else if (status === 'awaiting_publish') {
      activeCol = 5;
    } else if (status === 'publishing') {
      activeCol = 6;
    }
  }

  safeSetHTML(track, CR_LOOP_TIMELINE.map((col, i) => {
    const isActive = i === activeCol && !finished
    const isDone = activeCol >= 0 ? (i < activeCol || (finished && i <= activeCol)) : (finished && i <= 7)
    const isFail = finished && status === 'failed' && i === activeCol
    const barColor = isActive ? '#22d3ee' : (isDone ? '#34d399' : (isFail ? '#f87171' : 'rgba(148,163,184,.28)'))
    const borderColor = isActive ? '#22d3ee' : (isDone ? 'rgba(52,211,153,.4)' : 'var(--border)')
    const bg = isActive ? 'rgba(34,211,238,.09)' : (isDone ? 'rgba(52,211,153,.06)' : 'var(--card2)')
    const stat = stageStat[col.key] || '—'
    const pulse = isActive ? `<span class="cr-loop-pulse" style="width:6px;height:6px;border-radius:50%;background:#22d3ee;box-shadow:0 0 8px #22d3ee;animation:crLoopPulse 1.2s infinite"></span>` : ''
    const detail = isActive && detailFor ? `<div style="margin-top:6px; font-size:10px; color:${interrupted ? '#fbbf24' : '#22d3ee'}; line-height:1.5; max-height:32px; overflow:hidden">${escapeHtml(String(detailFor).slice(0,60))}${interrupted ? '（中断点）' : ''}</div>` : ''
    return `<div class="cr-loop-step" data-col="${i}"
      style="cursor:pointer; padding:10px 10px 12px; border-radius:9px; background:${bg}; border:1px solid ${borderColor}; position:relative; transition:transform .15s">
      <div style="height:3px; background:${barColor}; border-radius:2px; margin:-10px -10px 8px"></div>
      <div style="display:flex; align-items:center; gap:6px">
        ${pulse}
        <div style="font-size:12px; font-weight:700; color:${isActive ? '#22d3ee' : (isDone ? '#34d399' : 'var(--text)')}">${col.label}</div>
      </div>
      <div style="margin-top:5px; font-size:11px; color:var(--dim)">${escapeHtml(stat)}</div>
      ${detail}
    </div>`
  }).join(''));

  // 一次性注入脉冲动画 style
  if (!document.getElementById('crLoopPulseStyle')) {
    const s = document.createElement('style');
    s.id = 'crLoopPulseStyle';
    s.textContent = '@keyframes crLoopPulse{0%{opacity:1;transform:scale(1)}50%{opacity:.35;transform:scale(1.4)}100%{opacity:1;transform:scale(1)}} .cr-loop-step:hover{transform:translateY(-1px)}';
    document.head.appendChild(s);
  }
}

function crLoopShowStageLog(colIdx) {
  const col = CR_LOOP_TIMELINE[colIdx];
  if (!col || !CR_LOOP) return;
  const raw = (CR_LOOP.daily_ops_logs || []).slice();
  // 按 stage_label 过滤：daily_ops 里落盘的行格式为 [HH:MM:SS] [LEVEL] [阶段中文] 详情
  // 用后端 STAGE_LABELS 中文匹配比英文 key 更稳
  const labelMap = {
    account_analysis: ['账号','已受理','启动','空闲'],
    topic: ['选题','热点'],
    script: ['口播','文案门禁','审证','溯源','封面'],
    ai_media: ['AI素材','素材确认'],
    compose: ['混剪','进度心跳'],
    quality_gate: ['文案门禁','审证','已完成','失败'],
    auto_publish: ['发布','已完成'],
    archive_and_review: ['已完成','档案','复盘'],
  };
  const kws = labelMap[col.key] || [];
  let filtered = raw.filter(line => kws.some(k => String(line).includes(`[${k}]`) || String(line).includes(k)));
  if (!filtered.length) filtered = raw.slice(-20);
  const box = document.getElementById('crLoopStageLog');
  const title = document.getElementById('crLoopStageLogTitle');
  const body = document.getElementById('crLoopStageLogBody');
  if (!box || !title || !body) return;
  title.textContent = `${col.label} · 真实执行日志（最近 ${filtered.length} 条）`;
  body.textContent = filtered.slice(-30).join('\n');
  box.style.display = 'block';
  box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}
window.crLoopShowStageLog = crLoopShowStageLog;

function crLoopCloseStageLog() {
  const box = document.getElementById('crLoopStageLog');
  if (box) box.style.display = 'none';
}
window.crLoopCloseStageLog = crLoopCloseStageLog;

// ===== 常驻实时执行日志（现代终端视窗，跟 5s 轮询同步）=====
let CR_LOOP_LIVE_PAUSED = false;
let CR_LOOP_LIVE_LAST_KEY = '';  // 用于锚点，避免每次全量重建时闪烁

function crLoopTogglePauseBtn() {
  const cb = document.getElementById('crLoopLivePause');
  const btn = document.getElementById('crLoopLivePauseBtn');
  const icon = document.getElementById('crLoopLivePauseIcon');
  if (cb) cb.checked = !cb.checked;
  CR_LOOP_LIVE_PAUSED = !!(cb && cb.checked);
  if (btn) {
    if (CR_LOOP_LIVE_PAUSED) {
      btn.classList.add('active');
      if (icon) icon.textContent = '▶️ 恢复';
    } else {
      btn.classList.remove('active');
      if (icon) icon.textContent = '⏸️ 暂停';
    }
  }
  const dot = document.getElementById('crLoopLiveDot');
  if (dot) dot.style.animation = CR_LOOP_LIVE_PAUSED ? 'none' : 'crLoopPulse 1.2s infinite';
  crLoopRenderLive();
}
window.crLoopTogglePauseBtn = crLoopTogglePauseBtn;

function crLoopTogglePause() {
  crLoopTogglePauseBtn();
}
window.crLoopTogglePause = crLoopTogglePause;

function crLoopToggleAutoscroll() {
  const cb = document.getElementById('crLoopLiveAutoscroll');
  const btn = document.getElementById('crLoopLiveAutoscrollBtn');
  if (cb) cb.checked = !cb.checked;
  if (btn) {
    if (cb && cb.checked) {
      btn.classList.add('active');
    } else {
      btn.classList.remove('active');
    }
  }
}
window.crLoopToggleAutoscroll = crLoopToggleAutoscroll;

function crLoopClearLive() {
  const body = document.getElementById('crLoopLiveBody');
  safeSetHTML(body, '<div style="padding:40px 10px; text-align:center; color:#64748b"><div style="font-size:22px; margin-bottom:6px">🧹</div><div>面板显示已清空</div><div style="font-size:11px; margin-top:4px; opacity:0.8">服务端日志已保留，下次轮询或刷新将重新拉取</div></div>');
}
window.crLoopClearLive = crLoopClearLive;

function crLoopCopyLive() {
  const body = document.getElementById('crLoopLiveBody');
  if (!body) return;
  const text = body.innerText || '';
  try {
    navigator.clipboard.writeText(text);
    showToast('已复制当前日志全部文本', 'success');
  } catch (e) {
    showToast('复制失败：请手动全选', 'error');
  }
}
window.crLoopCopyLive = crLoopCopyLive;

function crLoopFullscreenLive() {
  const box = document.getElementById('crLoopLiveBody');
  const wrap = document.getElementById('crLoopLiveLog');
  const btn = document.getElementById('crLoopLiveFsBtn');
  if (!wrap || !box) return;
  if (wrap.dataset.fullscreen === '1') {
    // 退出全屏
    wrap.style.position = '';
    wrap.style.top = wrap.style.left = wrap.style.right = wrap.style.bottom = '';
    wrap.style.zIndex = '';
    wrap.style.boxShadow = '';
    box.style.height = '380px';
    wrap.dataset.fullscreen = '0';
    if (btn) btn.innerHTML = '<span>⛶ 全屏</span>';
  } else {
    // 进入全屏视窗
    wrap.style.position = 'fixed';
    wrap.style.top = '12px';
    wrap.style.left = '12px';
    wrap.style.right = '12px';
    wrap.style.bottom = '12px';
    wrap.style.zIndex = '9999';
    wrap.style.boxShadow = '0 25px 50px -12px rgba(0, 0, 0, 0.85)';
    box.style.height = 'calc(100vh - 80px)';
    wrap.dataset.fullscreen = '1';
    if (btn) btn.innerHTML = '<span>🗗 还原</span>';
  }
}
window.crLoopFullscreenLive = crLoopFullscreenLive;

// 阶段过滤组：按后端 STAGE_LABELS 中文关键字匹配
const CR_LOOP_LIVE_FILTERS = {
  account: ['账号','已受理','启动','空闲'],
  topic:   ['选题','热点'],
  script:  ['口播','文案门禁','审证','溯源','封面'],
  ai_media:['AI素材','素材确认'],
  compose: ['混剪','进度心跳'],
  done:    ['已完成','失败','已终止'],
};

function crLoopFormatDetail(detail, searchKw) {
  let esc = escapeHtml(detail);

  // 1. 高亮 key=value 键值对（只匹配纯文本键值，避开 HTML 实体与属性）
  esc = esc.replace(/\b([a-zA-Z_一-龥][a-zA-Z0-9_一-龥]*)=([a-zA-Z0-9_\.]+)\b/g, (match, key, val) => {
    if (['class', 'style', 'id', 'src', 'href'].includes(key.toLowerCase())) return match;
    let valClass = '';
    if (key === 'account') valClass = ' acc';
    else if (key === 'score' || /^\d+(?:\.\d+)?$/.test(val)) valClass = ' num';
    else if (key === 'pass') valClass = ' pass';
    else if (key === 'warn') valClass = ' warn';
    else if (key === 'reject') valClass = parseInt(val, 10) > 0 ? ' warn' : ' num';
    return `<span class="cr-log-kv-key">${key}=</span><span class="cr-log-kv-val${valClass}">${val}</span>`;
  });

  // 2. 高亮 job ID，例如 [job_1791535469673_2665] 或 job_1791535469673_2665
  esc = esc.replace(/\[job_\d+_\d+\]/g, (m) => `<span class="cr-log-jobid">${m}</span>`);
  esc = esc.replace(/&#39;(job_\d+_\d+)&#39;/g, (m, id) => `&#39;<span class="cr-log-jobid">${id}</span>&#39;`);

  // 3. 高亮 mp4/mov 视频产物文件名
  esc = esc.replace(/([\w一-龥\-]+_\d{2}\.(?:mp4|mov))/g, (m) => `<span class="cr-log-filename">${m}</span>`);

  // 4. 高亮搜索关键词（保护已有的 HTML 标签）
  if (searchKw) {
    const safeKw = escapeHtml(searchKw);
    const regex = new RegExp(`(?![^<]*>)(${safeKw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi');
    esc = esc.replace(regex, `<span class="cr-log-highlight">$1</span>`);
  }
  return esc;
}

function crLoopColorizeLine(line, idx, searchKw) {
  const raw = String(line || '');
  const lineNum = typeof idx === 'number' ? String(idx + 1).padStart(2, '0') : '';
  const idxHtml = lineNum ? `<span class="cr-log-idx">${lineNum}</span>` : '';

  // 提取 [HH:MM:SS] [LEVEL] [阶段] 详情
  const m = raw.match(/^\[(\d{2}:\d{2}:\d{2})\]\s*\[(INFO|WARN|WARNING|ERROR|DEBUG)\]\s*\[([^\]]+)\](.*)$/);
  if (!m) {
    let esc = escapeHtml(raw);
    if (searchKw) {
      const safeKw = escapeHtml(searchKw);
      const regex = new RegExp(`(${safeKw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi');
      esc = esc.replace(regex, `<span class="cr-log-highlight">$1</span>`);
    }
    return `<div class="cr-log-row">${idxHtml}<span class="cr-log-msg">${esc}</span></div>`;
  }

  const [_, ts, level, stage, detail] = m;
  const isErr = level === 'ERROR';
  const isWarn = level.startsWith('WARN');
  const rowClass = isErr ? ' is-error' : (isWarn ? ' is-warn' : '');

  let levelPillClass = 'level-info';
  let levelText = 'INFO';
  if (isErr) { levelPillClass = 'level-error'; levelText = 'ERR'; }
  else if (isWarn) { levelPillClass = 'level-warn'; levelText = 'WARN'; }
  else if (level === 'DEBUG') { levelPillClass = 'level-debug'; levelText = 'DEBUG'; }

  // 阶段样式类别
  let stageClass = '';
  if (stage.includes('选题') || stage.includes('热点')) stageClass = ' stage-topic';
  else if (stage.includes('口播') || stage.includes('审证') || stage.includes('文案') || stage.includes('封面')) stageClass = ' stage-script';
  else if (stage.includes('素材')) stageClass = ' stage-media';
  else if (stage.includes('混剪') || stage.includes('心跳')) stageClass = ' stage-compose';
  else if (stage.includes('已完成')) stageClass = ' stage-done';
  else if (stage.includes('已终止') || stage.includes('失败')) stageClass = ' stage-term';

  const formattedDetail = crLoopFormatDetail(detail, searchKw);

  return `<div class="cr-log-row${rowClass}">${idxHtml}<span class="cr-log-ts">${ts}</span><span class="cr-log-pill ${levelPillClass}">${levelText}</span><span class="cr-log-stage${stageClass}">${escapeHtml(stage)}</span><span class="cr-log-msg">${formattedDetail}</span></div>`;
}

function crLoopRenderLive() {
  const body = document.getElementById('crLoopLiveBody');
  const meta = document.getElementById('crLoopLiveMeta');
  const dot = document.getElementById('crLoopLiveDot');
  const statusText = document.getElementById('crLoopLiveStatusText');
  if (!body) return;
  if (CR_LOOP_LIVE_PAUSED) {
    if (meta) safeSetHTML(meta, '<span style="color:#fbbf24">⏸️ 已暂停跟随</span>（点击「恢复」继续实时监听）');
    if (dot) dot.style.background = '#64748b';
    if (statusText) statusText.textContent = 'PAUSED';
    return;
  }
  const logs = (CR_LOOP && CR_LOOP.daily_ops_logs) || [];
  const daily = (CR_LOOP && CR_LOOP.daily_ops_state) || {};
  const filterKey = (document.getElementById('crLoopLiveFilter') || {}).value || 'all';
  const levelKey = (document.getElementById('crLoopLiveLevel') || {}).value || 'all';
  const searchInput = document.getElementById('crLoopLiveSearch');
  const searchKw = (searchInput ? searchInput.value.trim() : '');

  const keywords = CR_LOOP_LIVE_FILTERS[filterKey] || null;
  let filtered = logs;
  if (keywords) {
    filtered = logs.filter(line => {
      const m = String(line).match(/^\[\d{2}:\d{2}:\d{2}\]\s*\[[^\]]+\]\s*\[([^\]]+)\]/);
      const stageStr = m ? m[1] : '';
      return keywords.some(k => stageStr.includes(k) || String(line).includes(k));
    });
  }
  if (levelKey !== 'all') {
    const targets = levelKey === 'WARN' ? ['[WARN]', '[WARNING]'] : [`[${levelKey}]`];
    filtered = filtered.filter(line => targets.some(t => String(line).includes(t)));
  }
  if (searchKw) {
    const lowerKw = searchKw.toLowerCase();
    filtered = filtered.filter(line => String(line).toLowerCase().includes(lowerKw));
  }

  // 统计日志等级
  let countInfo = 0, countWarn = 0, countErr = 0;
  for (const line of logs) {
    const str = String(line);
    if (str.includes('[ERROR]')) countErr++;
    else if (str.includes('[WARN') || str.includes('[WARNING')) countWarn++;
    else if (str.includes('[INFO]')) countInfo++;
  }

  const isRunning = daily.state === 'running';
  const isFailed = daily.state === 'failed';
  if (dot) dot.style.background = isRunning ? '#22d3ee' : (isFailed ? '#f87171' : '#34d399');
  if (statusText) statusText.textContent = isRunning ? 'RUNNING' : (daily.state ? daily.state.toUpperCase() : 'LIVE');

  const dailyStage = daily.stage_label || daily.stage || '—';
  if (meta) {
    const parts = [];
    parts.push(`共 ${logs.length} 条`);
    if (filterKey !== 'all' || levelKey !== 'all' || searchKw) {
      parts.push(`筛后 <strong style="color:#38bdf8">${filtered.length}</strong> 条`);
    }
    if (countErr > 0) parts.push(`<span style="color:#f87171;font-weight:600">ERR ${countErr}</span>`);
    if (countWarn > 0) parts.push(`<span style="color:#fbbf24;font-weight:600">WARN ${countWarn}</span>`);
    if (daily.time) parts.push(`最新 ${daily.time}`);
    parts.push(`阶段: ${dailyStage}`);
    if (typeof daily.progress === 'number' && daily.progress > 0) parts.push(`${daily.progress}%`);
    safeSetHTML(meta, parts.join(' · '));
  }

  const html = filtered.length
    ? filtered.slice().reverse().map((line, idx) => crLoopColorizeLine(line, idx, searchKw)).join('')
    : '<div style="padding:40px 10px; text-align:center; color:#64748b"><div style="font-size:24px; margin-bottom:8px">🔍</div><div>当前筛选条件下暂无日志</div><div style="font-size:11px; margin-top:4px; opacity:0.8">可尝试更换筛选阶段、日志级别或清除搜索关键词</div></div>';

  // 记录锚点：如果 tail 没变化且筛选没变就不重画，避免每 5s 视觉闪烁
  const key = `${filtered.length}:${filterKey}:${levelKey}:${searchKw}:${filtered[filtered.length - 1] || ''}`;
  if (key !== CR_LOOP_LIVE_LAST_KEY) {
    CR_LOOP_LIVE_LAST_KEY = key;
    safeSetHTML(body, html);
    const autoscroll = (document.getElementById('crLoopLiveAutoscroll') || {}).checked;
    if (autoscroll !== false) {
      body.scrollTop = 0; // 最新记录在最上方，因此锁定在顶部
    }
  }
}
window.crLoopRenderLive = crLoopRenderLive;

async function crLoopSaveConfig() {
  const enabled = document.getElementById('crLoopEnabled');
  const timeInput = document.getElementById('crLoopStartTime');
  const autoPublish = document.getElementById('crLoopAutoPublish');
  const imageSource = document.getElementById('crLoopImageSource');
  const externalDir = document.getElementById('crLoopExternalDir');
  const videoSource = document.getElementById('crLoopVideoSource');
  const externalVideoDir = document.getElementById('crLoopExternalVideoDir');
  // 记录回滚点：失败时把 DOM 还原到本次保存前的值
  const prev = {
    enabled: enabled ? enabled.checked : false,
    startTime: timeInput ? timeInput.value : '08:30',
    autoPublish: autoPublish ? autoPublish.checked : false,
  };
  const payload = {
    enabled: !!(enabled && enabled.checked),
    daily_start_time: (timeInput && timeInput.value) || '08:30',
    auto_publish_after_cycle: !!(autoPublish && autoPublish.checked),
    require_ai_media_confirmation: !(enabled && enabled.checked),
    image_source_mode: (imageSource && imageSource.value) || 'hybrid',
    external_image_dir: (externalDir && externalDir.value) || '',
    video_source_mode: (videoSource && videoSource.value) || 'hybrid',
    external_video_dir: (externalVideoDir && externalVideoDir.value) || '',
  };
  // 乐观锁：保存中禁止 crLoopRefresh 覆盖 DOM（防 30s 轮询抢回旧值）
  window.__crLoopSaving = true;
  try {
    const res = await api('content_loop_save_config', { config: payload });
    if (res && res.success) {
      showToast(
        `循环设置已保存｜每日自动运行${payload.enabled ? '✅(自动确认AI素材/合成至待发布)' : '⛔'}·跑完自动发布${payload.auto_publish_after_cycle ? '✅' : '⛔'}·启动时间 ${payload.daily_start_time}`,
        'success'
      );
    } else {
      // 失败回滚 DOM，避免「勾了但服务端说无效」的假阳性
      if (enabled) enabled.checked = prev.enabled;
      if (timeInput) timeInput.value = prev.startTime;
      if (autoPublish) autoPublish.checked = prev.autoPublish;
      showToast((res && res.error) || '循环设置保存失败，已还原', 'error');
    }
  } catch (e) {
    if (enabled) enabled.checked = prev.enabled;
    if (timeInput) timeInput.value = prev.startTime;
    if (autoPublish) autoPublish.checked = prev.autoPublish;
    showToast('循环设置保存异常，已还原', 'error');
  } finally {
    window.__crLoopSaving = false;
  }
  await crLoopRefresh();
}
window.crLoopSaveConfig = crLoopSaveConfig;

async function crLoopStartNow() {
  if (!await confirm('确认立即启动六账号完整生产？将生成6条AI视频；只有质检合格的视频才会按账号自动发布。')) return;
  const btn = document.getElementById('crLoopStartBtn');
  if (btn) { btn.disabled = true; btn.textContent = '启动中…'; }
  const progressWrap = document.getElementById('crLoopProgressWrap');
  const progressBar = document.getElementById('crLoopProgressBar');
  const progressText = document.getElementById('crLoopProgressText');
  if (progressWrap) progressWrap.style.display = 'block';
  if (progressBar) progressBar.style.width = '3%';
  if (progressText) progressText.textContent = '启动请求已提交，正在读取6账号数据…';
  const message = document.getElementById('crLoopMessage');
  if (message) message.textContent = '已点击：后台正在受理六账号完整生产，请勿重复点击。';
  try {
    let res = await api('content_loop_start', { force: false });
    if (res && !res.success && res.already_run_today) {
      const confirmForce = await confirm(
        `${res.error || '今天上一轮未完全完成。'}\n\n是否放弃上一轮未完成进度，强制从第①步重新启动全新一轮？`
      );
      if (confirmForce) {
        if (progressText) progressText.textContent = '正在强制启动新一轮…';
        res = await api('content_loop_start', { force: true });
      }
    }
    if (res && res.success) {
      showToast('六账号内容循环已启动，可在当前进度条查看步骤', 'success');
      if (progressText) progressText.textContent = '启动成功，正在读取6账号情况并生成逐号内容…';
    }
    else showToast((res && res.error) || '启动失败', 'error');
    await crLoopRefresh();
  } catch (e) {
    showToast('六账号循环启动异常', 'error');
  } finally {
    if (!CR_LOOP || !((CR_LOOP.runtime || {}).running)) {
      if (btn) { btn.disabled = false; btn.textContent = '▶ 立即跑一轮'; }
    }
  }
}
window.crLoopStartNow = crLoopStartNow;

async function crLoopResume() {
  const btn = document.getElementById('crLoopResumeBtn');
  if (btn) { btn.disabled = true; btn.textContent = '续跑受理中…'; }
  try {
    const res = await api('content_loop_resume', { trigger: 'ui_manual_resume' });
    if (res && res.success) {
      showToast(`已从检查点续跑 ${((res.resumed || []).length)} 个未交付账号`, 'success');
    } else {
      showToast((res && res.error) || '断点续跑失败', 'error');
    }
    await crLoopRefresh();
  } catch (e) {
    showToast('断点续跑异常：' + (e.message || e), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '⏯ 断点续跑';
    }
  }
}
window.crLoopResume = crLoopResume;

async function crLoopResumeAcceptRevisions() {
  if (!await confirm('确认采纳官方修订稿并续跑？将读取被审证拦截的文案，用官方修订稿回填后从断点继续（图/视频/合成/发布）。')) return;
  const btn = document.getElementById('crLoopResumeRevBtn');
  if (btn) { btn.disabled = true; btn.textContent = '采纳修订稿续跑中…'; }
  try {
    const res = await api('content_loop_resume_accept_revisions', { trigger: 'ui_manual_accept_revision' });
    if (res && res.success) {
      const applied = (res.accepted_revisions || []).length;
      const skipped = (res.skipped_without_revision || []).length;
      showToast(res.message || `已采纳 ${applied} 条修订稿并续跑`, 'success');
      if (applied) {
        showToast(`✅ 循环内重审通过：${applied} 条已采用官方修订稿继续流程` + (skipped ? `，${skipped} 条无修订稿跳过` : ''), 'success');
      }
    } else {
      showToast((res && res.error) || '采纳修订稿续跑失败', 'error');
    }
    await crLoopRefresh();
  } catch (e) {
    showToast('采纳修订稿续跑异常：' + (e.message || e), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '♻️ 采纳官方修订稿续跑';
    }
  }
}
window.crLoopResumeAcceptRevisions = crLoopResumeAcceptRevisions;

async function crLoopStopAll() {
  if (!await confirm('确认一键终止六账号循环？将强制杀死所有生成/发布/渲染进程，深层清理浏览器与排它锁，使工作台恢复到可立即重新启动状态。')) return;
  const btn = document.getElementById('crLoopStopBtn');
  if (btn) { btn.disabled = true; btn.textContent = '正在终止…'; }
  try {
    const res = await api('content_loop_stop_all', {});
    if (res && res.success) {
      showToast(res.message || `已彻底终止并清理所有锁（杀死 ${res.killed_processes || 0} 个进程，清理 ${res.locks_cleaned || 0} 处锁），随时可无阻碍重跑`, 'success');
    } else {
      showToast((res && res.error) || '终止失败', 'error');
    }
    // 立即解除前端按钮所有禁用状态，避免等待轮询
    const startBtn = document.getElementById('crLoopStartBtn');
    if (startBtn) { startBtn.disabled = false; startBtn.textContent = '▶ 立即跑一轮'; }
    const resumeBtn = document.getElementById('crLoopResumeBtn');
    if (resumeBtn) { resumeBtn.disabled = false; resumeBtn.textContent = '⏯ 断点续跑'; }
    const revBtn = document.getElementById('crLoopResumeRevBtn');
    if (revBtn) { revBtn.disabled = false; revBtn.textContent = '♻️ 采纳官方修订稿续跑'; }
    const message = document.getElementById('crLoopMessage');
    if (message) { message.textContent = '已一键终止，所有锁已清理，随时可无阻碍重新跑一轮。'; }
    const progressWrap = document.getElementById('crLoopProgressWrap');
    if (progressWrap) { progressWrap.style.display = 'none'; }
    await crLoopRefresh();
  } catch (e) {
    showToast('终止请求异常', 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '🛑 一键终止'; }
  }
}
window.crLoopStopAll = crLoopStopAll;

async function crLoopBulkRetry() {
  if (!await confirm('批量重试所有「浏览器发布失败」且属于可自愈错误的任务？（引擎忙碌 / 未找到 iframe / TargetClosedError / 发布超时等）\n\n请先确认平台作品页没有该视频，避免重复发布。同账号同标题只重试最新一条，串行执行不会并发。')) return;
  try {
    const res = await api('matrix_bulk_retry_self_healable', { limit: 50 });
    if (res && res.success) {
      showToast(res.message || `已入队 ${res.queued || 0} 条`, 'success');
    } else {
      showToast((res && res.error) || '批量重试失败', 'error');
    }
    await crLoopRefresh();
  } catch (e) {
    showToast('批量重试异常：' + (e.message || e), 'error');
  }
}
window.crLoopBulkRetry = crLoopBulkRetry;

// ===== 单账号测试模式（v10.33）=====
async function crLoopOpenTestPicker() {
  const options = [
    { key: 'douyin_1', label: '🎵 抖音号 1 (芋灵辉·农业信息咨询中心 · 客观实勘档案)' },
    { key: 'douyin_2', label: '🎵 抖音号 2 (芋灵辉:农业信息 · 产业规划与经营算盘)' },
    { key: 'douyin_3', label: '🎵 抖音号 3 (芋灵辉·农业信息咨询 · 政策解读与合同避坑)' },
    { key: 'wechat_1', label: '🟧 视频号 1 (芋灵辉.农业信息咨询中心 · 客观实勘档案)' },
    { key: 'wechat_2', label: '🟧 视频号 2 (芋灵辉农业信息 · 产业规划与经营算盘)' },
    { key: 'wechat_3', label: '🟧 视频号 3 (芋灵辉.农业信息咨询 · 政策解读与合同避坑)' },
  ];
  const html = '选择要测试的账号（只跑这一个，其他 5 号不跑）：\n\n' +
    options.map((o, i) => `${i + 1}. ${o.label}`).join('\n') +
    '\n\n请输入序号（1-6）：';
  const ans = await window.prompt(html, '1');
  if (!ans) return;
  const idx = parseInt(ans, 10) - 1;
  if (!Number.isFinite(idx) || idx < 0 || idx > 5) {
    showToast('无效序号，请输入 1-6', 'error');
    return;
  }
  const target = options[idx];
  crLoopStartSingleAccount(target.key, target.label);
}
window.crLoopOpenTestPicker = crLoopOpenTestPicker;

async function crLoopStartSingleAccount(account_key, label) {
  if (!await confirm(`确认启动单账号测试？\n\n目标：${label}\n\n只会为该账号生成 1 条视频（走完选题→playbook→AI 素材→混剪→入队），其他 5 号不动。适合验证 Playbook 差异化效果。`)) return;
  const btn = document.getElementById('crLoopStartBtn');
  if (btn) { btn.disabled = true; btn.textContent = '启动中…'; }
  const progressWrap = document.getElementById('crLoopProgressWrap');
  const progressBar = document.getElementById('crLoopProgressBar');
  const progressText = document.getElementById('crLoopProgressText');
  if (progressWrap) progressWrap.style.display = 'block';
  if (progressBar) progressBar.style.width = '3%';
  if (progressText) progressText.textContent = `启动单账号测试：${account_key}…`;
  const message = document.getElementById('crLoopMessage');
  if (message) message.textContent = `已受理单账号测试：${account_key}`;
  try {
    const res = await api('content_loop_start', {
      force: true,           // 单账号测试允许绕过"今日已跑"拦截
      only_account_keys: [account_key],
      trigger: 'single_test',
    });
    if (res && res.success) {
      showToast(`单账号测试已启动 (${account_key})，实时日志面板会滚出进度`, 'success');
      if (progressText) progressText.textContent = `已启动单账号测试 (${account_key})，可在下方日志查看`;
    } else {
      showToast((res && res.error) || '单账号测试启动失败', 'error');
    }
    await crLoopRefresh();
  } catch (e) {
    showToast('单账号测试启动异常：' + (e.message || e), 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '▶ 立即跑一轮'; }
  }
}
window.crLoopStartSingleAccount = crLoopStartSingleAccount;

// ===== 6 账号 playbook 编辑器 =====
let CR_PLAYBOOK_DATA = null;

async function crOpenPlaybookEditor() {
  const panel = document.getElementById('crPlaybookEditor');
  const body = document.getElementById('crPlaybookBody');
  if (!panel || !body) return;
  panel.style.display = 'block';
  safeSetHTML(body, '<div style="color:#94a3b8; padding:14px">加载中...</div>');
  try {
    const res = await api('content_loop_get_playbook');
    if (!res || !res.success) {
      safeSetHTML(body, '<div style="color:#f87171">加载失败</div>');
      return;
    }
    CR_PLAYBOOK_DATA = res.playbook || {};
    crRenderPlaybookEditor();
  } catch (e) {
    safeSetHTML(body, `<div style="color:#f87171">加载异常: ${escapeHtml(e.message || e)}</div>`);
  }
}
window.crOpenPlaybookEditor = crOpenPlaybookEditor;

function crRenderPlaybookEditor() {
  const body = document.getElementById('crPlaybookBody');
  if (!body || !CR_PLAYBOOK_DATA) return;
  const keys = ['douyin_1','douyin_2','douyin_3','wechat_1','wechat_2','wechat_3'];
  const platformLabel = k => k.startsWith('douyin') ? '🎵 抖音' : '🟧 视频号';
  const colors = {douyin_1:'#fb7185',douyin_2:'#fb7185',douyin_3:'#fb7185',wechat_1:'#22d3ee',wechat_2:'#22d3ee',wechat_3:'#22d3ee'};
  safeSetHTML(body, keys.map(ak => {
    const a = CR_PLAYBOOK_DATA[ak] || {}
    const color = colors[ak] || 'var(--text)'
    return `
      <div style="margin-bottom:14px; padding:12px 14px; background:var(--card2); border:1px solid ${color}33; border-radius:10px">
        <div style="font-weight:800; font-size:13px; color:${color}; margin-bottom:6px">${platformLabel(ak)} ${ak} · ${escapeHtml(a.role || '')}</div>
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px; font-size:12px">
          <div>
            <div style="color:var(--dim); margin-bottom:2px">视频类型（逗号分隔）</div>
            <input class="cr-pb-input" data-ak="${ak}" data-field="video_types" value="${escapeHtml((a.video_types||[]).join(', '))}" style="width:100%; padding:4px 6px; background:var(--bg); border:1px solid var(--border); border-radius:5px; color:var(--text)">
          </div>
          <div>
            <div style="color:var(--dim); margin-bottom:2px">口播时长（秒，逗号分隔）</div>
            <input class="cr-pb-input" data-ak="${ak}" data-field="content_length_seconds" value="${escapeHtml((a.content_length_seconds||[]).join(', '))}" style="width:100%; padding:4px 6px; background:var(--bg); border:1px solid var(--border); border-radius:5px; color:var(--text)">
          </div>
        </div>
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:6px; font-size:12px">
          <div>
            <div style="color:var(--dim); margin-bottom:2px">推荐钩子（分号分隔）</div>
            <textarea class="cr-pb-input" data-ak="${ak}" data-field="preferred_hooks" rows="2" style="width:100%; padding:4px 6px; background:var(--bg); border:1px solid var(--border); border-radius:5px; color:var(--text); font-size:11px">${escapeHtml((a.preferred_hooks||[]).join('; '))}</textarea>
          </div>
          <div>
            <div style="color:var(--dim); margin-bottom:2px">忌讳话题（逗号分隔）</div>
            <textarea class="cr-pb-input" data-ak="${ak}" data-field="taboo_topics" rows="2" style="width:100%; padding:4px 6px; background:var(--bg); border:1px solid var(--border); border-radius:5px; color:var(--text); font-size:11px">${escapeHtml((a.taboo_topics||[]).join(', '))}</textarea>
          </div>
        </div>
        <div style="margin-top:6px; font-size:12px">
          <div style="color:var(--dim); margin-bottom:2px">独特要求（每条视频必须遵守）</div>
          <textarea class="cr-pb-input" data-ak="${ak}" data-field="differentiator_note" rows="2" style="width:100%; padding:4px 6px; background:var(--bg); border:1px solid var(--border); border-radius:5px; color:var(--text); font-size:11px">${escapeHtml(a.differentiator_note || '')}</textarea>
        </div>
        <div style="margin-top:6px; font-size:11px; color:var(--dim); display:flex; gap:16px; flex-wrap:wrap">
          <span>🎨 ${escapeHtml(a.visual_style || '')}</span>
          <span>🎯 ${escapeHtml(a.target_audience || '')}</span>
          <span>📢 ${escapeHtml(a.cta || '')}</span>
        </div>
        ${(a.learnings || a.high_performance || a.low_performance) ? crRenderLearnings(ak, a) : ''}
      </div>`
  }).join(''));
  // 给所有 input 绑定 change 事件
  body.querySelectorAll('.cr-pb-input').forEach(el => {
    el.addEventListener('change', () => crPlaybookFieldChanged(el));
  });
  // 保存按钮
  safeSetHTML(body, body.innerHTML + (`<div style="display:flex; gap:8px; justify-content:flex-end; margin-top:8px">
    <button class="btn btn-primary btn-small" onclick="crSavePlaybook()" style="background:linear-gradient(135deg,#a78bfa,#8b5cf6)">💾 保存到磁盘</button>
    <button class="btn btn-secondary btn-small" onclick="crClosePlaybookEditor()">关闭</button>
  </div>`));
}

function crRenderLearnings(ak, a) {
  let html = '';
  const learnings = CR_PLAYBOOK_DATA.learnings || {};
  try {
    const highs = ((learnings.high_performance || {})[ak] || []).slice(-5);
    const lows = ((learnings.low_performance || {})[ak] || []).slice(-3);
    if (highs.length) html += `<div style="margin-top:6px; font-size:10px; color:#34d399">✓ 高表现: ${highs.map(h => `${escapeHtml(h.title)} (${h.score}分)`).join(' | ')}</div>`;
    if (lows.length) html += `<div style="margin-top:3px; font-size:10px; color:#f87171">✗ 低表现: ${lows.map(l => `${escapeHtml(l.title)} (${l.score}分)`).join(' | ')}</div>`;
  } catch(_) {}
  return html;
}

function crPlaybookFieldChanged(el) {
  const ak = el.dataset.ak;
  const field = el.dataset.field;
  if (!ak || !field || !CR_PLAYBOOK_DATA) return;
  const val = el.value.trim();
  // 数组字段自动转
  if (['video_types','preferred_hooks','taboo_topics'].includes(field)) {
    const arr = val.split(/[;,，、]/).map(s => s.trim()).filter(Boolean);
    CR_PLAYBOOK_DATA[ak][field] = arr;
  } else if (field === 'content_length_seconds') {
    const parts = val.split(',').map(s => parseInt(s.trim())).filter(Number.isFinite);
    CR_PLAYBOOK_DATA[ak][field] = parts.length >= 2 ? [parts[0], parts[1]] : [30, 40];
  } else {
    CR_PLAYBOOK_DATA[ak][field] = val;
  }
}

async function crSavePlaybook() {
  if (!CR_PLAYBOOK_DATA) return;
  try {
    const res = await api('content_loop_save_playbook', { playbook: CR_PLAYBOOK_DATA });
    if (res && res.success) {
      showToast('✅ Playbook 已保存，下次生成时生效', 'success');
    } else {
      showToast((res && res.error) || '保存失败', 'error');
    }
  } catch (e) {
    showToast('保存异常: ' + (e.message || e), 'error');
  }
}
window.crSavePlaybook = crSavePlaybook;

function crClosePlaybookEditor() {
  const panel = document.getElementById('crPlaybookEditor');
  if (panel) panel.style.display = 'none';
}
window.crClosePlaybookEditor = crClosePlaybookEditor;

function crSwitchView(mode) {
  if (typeof switchSubTab === 'function') {
    const parent = document.getElementById('content-acquisition');
    const contentRouter = document.getElementById('content-router');
    if (parent && contentRouter && !contentRouter.classList.contains('active')) {
      switchSubTab('content-acquisition', 'content-router');
    }
  }
  const pv = document.getElementById('crPipelineView');
  if (pv) pv.style.display = 'block';
  if (typeof crSwitchModule === 'function') {
    crSwitchModule('loop');
  }
  if (typeof crRefreshOverview === 'function') {
    crRefreshOverview();
  }
}
window.crSwitchView = crSwitchView;

async function crRefreshOverview() {
  try {
    const res = await api('matrix_pipeline_overview');
    if (!res || !res.success) { showToast('读取流水线状态失败', 'error'); return; }
    CR_OVERVIEW = res;
    // 回收站徽标
    const badge = document.getElementById('crTrashBadge');
    if (badge) {
      if (res.trash_count > 0) { badge.style.display = 'inline'; badge.textContent = res.trash_count; }
      else badge.style.display = 'none';
    }
    // 设置回填
    crFillSettings(res.settings || {});
  } catch (e) {
    console.error('crRefreshOverview', e);
  }
}
window.crRefreshOverview = crRefreshOverview;


function crJumpTo(target) {
  if (!target) return;
  if (typeof switchSubTab === 'function') switchSubTab('content-acquisition', target);
}
window.crJumpTo = crJumpTo;

// ===== 回收站 =====
async function crOpenTrashPanel() {
  document.getElementById('crSettingsPanel').style.display = 'none';
  const panel = document.getElementById('crTrashPanel');
  panel.style.display = 'block';
  await crLoadTrashList();
}
window.crOpenTrashPanel = crOpenTrashPanel;
function crCloseTrashPanel() { document.getElementById('crTrashPanel').style.display = 'none'; }
window.crCloseTrashPanel = crCloseTrashPanel;

async function crLoadTrashList() {
  const list = document.getElementById('crTrashList');
  const hint = document.getElementById('crTrashHint');
  safeSetHTML(list, '<div style="color:var(--dim); font-size:12px">加载中...</div>');
  try {
    const res = await api('matrix_list_writeoff_trash');
    if (!res || !res.success) {
      safeSetHTML(list, '<div style="color:var(--danger)">读取失败</div>');
      return;
    }
    if (hint) hint.textContent = `核销的 AI 素材先进回收站，保留 ${res.retention_days || 7} 天。超期自动清理，期间可一键恢复。`;
    const items = res.items || [];
    if (!items.length) {
      safeSetHTML(list, '<div style="color:var(--dim); font-size:12px; padding:8px">回收站为空。</div>');
      return;
    }
    safeSetHTML(list, items.map(it => {
      const name = (it.orig_path || '').split('/').pop()
      const alive = it.still_in_trash
      return `<div style="display:flex; align-items:center; justify-content:space-between; gap:10px; padding:10px 12px; background:var(--card2); border:1px solid var(--border); border-radius:8px">
        <div style="min-width:0; flex:1">
          <div style="font-size:13px; color:var(--text); overflow:hidden; text-overflow:ellipsis; white-space:nowrap">${escapeHtml(name || it.orig_path)}</div>
          <div style="font-size:11px; color:var(--dim)">${it.title ? escapeHtml(it.title) + ' · ' : ''}核销于 ${escapeHtml(it.written_off_at || '—')} ${alive ? '' : '· <span style="color:var(--danger)">已超期清理</span>'}</div>
        </div>
        ${alive ? `<button class="btn btn-secondary" data-restore-path="${escapeHtml(it.orig_path || '')}" onclick="crRestoreOne(this.dataset.restorePath)" style="font-size:11px; padding:3px 10px; height:24px">↩️ 恢复</button>` : ''}
      </div>`
    }).join(''));
  } catch (e) {
    safeSetHTML(list, '<div style="color:var(--danger)">读取异常</div>');
  }
}

async function crRestoreOne(path) {
  try {
    const res = await api('matrix_restore_writeoff_trash', { paths: [path] });
    if (res && res.success && res.restored_count > 0) { showToast('已恢复 1 个素材', 'success'); }
    else { showToast('恢复失败：' + ((res.errors||[]).map(e=>e.error).join('；') || '未知'), 'error'); }
    await crLoadTrashList(); await crRefreshOverview();
  } catch (e) {}
}
window.crRestoreOne = crRestoreOne;

async function crRestoreAllTrash() {
  if (!await confirm('确认恢复回收站内全部素材到原路径？')) return;
  try {
    const res = await api('matrix_restore_writeoff_trash', { all_items: true });
    showToast(`已恢复 ${res.restored_count || 0} 个素材`, 'success');
    await crLoadTrashList(); await crRefreshOverview();
  } catch (e) {}
}
window.crRestoreAllTrash = crRestoreAllTrash;

async function crPurgeTrash() {
  if (!await confirm('立即清理回收站内超过保留期的文件？此操作不可恢复。')) return;
  try {
    const res = await api('matrix_purge_writeoff_trash');
    showToast(`已清理 ${res.purged_count || 0} 个超期文件`, 'success');
    await crLoadTrashList(); await crRefreshOverview();
  } catch (e) {}
}
window.crPurgeTrash = crPurgeTrash;

// ===== 核销设置 =====
async function crOpenSettingsPanel() {
  document.getElementById('crTrashPanel').style.display = 'none';
  const panel = document.getElementById('crSettingsPanel');
  panel.style.display = 'block';
  try {
    const res = await api('matrix_get_mix_settings');
    if (res && res.success) crFillSettings(res.settings || {});
  } catch (e) {}
}
window.crOpenSettingsPanel = crOpenSettingsPanel;
function crCloseSettingsPanel() { document.getElementById('crSettingsPanel').style.display = 'none'; }
window.crCloseSettingsPanel = crCloseSettingsPanel;

function crFillSettings(s) {
  const a = document.getElementById('crSetAutoWriteoff');
  const t = document.getElementById('crSetUseTrash');
  const r = document.getElementById('crSetRetention');
  if (a) a.checked = !!s.auto_writeoff_on_publish;
  if (t) t.checked = s.writeoff_use_trash !== false;
  if (r && s.writeoff_trash_retention_days !== undefined) r.value = s.writeoff_trash_retention_days;
}

async function crSaveSettings() {
  const patch = {
    auto_writeoff_on_publish: document.getElementById('crSetAutoWriteoff').checked,
    writeoff_use_trash: document.getElementById('crSetUseTrash').checked,
    writeoff_trash_retention_days: parseInt(document.getElementById('crSetRetention').value || '7', 10),
  };
  try {
    const res = await api('matrix_save_mix_settings', { settings: patch });
    if (res && res.success) showToast('核销设置已保存', 'success');
  } catch (e) {}
}
window.crSaveSettings = crSaveSettings;

// ── 增长总控 · 双路径配置逻辑（由业务统筹整合至矩阵总控） ──
let _CR_VOICE_ROLES_LOADED = false;

function getVoiceRoleLabel(val) {
    if (!val || val === 'random') return '全库智能随机';
    if (val === 'group:四川纯正方言' || val === 'random_sichuan_real') return '5个四川真人原声轮选';
    if (val === 'accent:sichuan') return '全部四川方言随机轮选';
    if (val === 'group:豆包高质量音色') return '豆包高质量音色随机轮选';
    if (val === 'group:普通话男声') return '普通话男声随机轮选';
    if (val === 'group:普通话女声') return '普通话女声随机轮选';
    if (val.startsWith('group:')) return val.replace('group:', '') + '分类随机';
    const sel = document.getElementById('pathVoiceRole');
    if (sel) {
        const opt = sel.querySelector(`option[value="${val}"]`);
        if (opt) return opt.textContent.split('(')[0].trim();
    }
    return val;
}
window.getVoiceRoleLabel = getVoiceRoleLabel;

async function crLoadDailyVoiceRoles(force = false) {
    const sel = document.getElementById('pathVoiceRole');
    if (!sel) return;
    if (!force && sel.querySelector('optgroup[label*="固定单音色"]')) return;
    try {
        const res = await api('list_voice_roles', { group: 'all' });
        const voices = (res && res.voices) || [];
        const currentVal = sel.value || 'random';
        sel.innerHTML = '';

        // 1. 智能分类随机推荐（用户可按类别轮选，例如 5 个四川真人话随机轮选）
        const randOptGroup = document.createElement('optgroup');
        randOptGroup.label = '🎲 智能分类随机轮选（每条视频在组内自动轮巡，推荐）';

        const randOptions = [
            { value: 'group:四川纯正方言', text: '🌶️ 仅四川纯正真人方言随机（5 种真人实录克隆轮巡）' },
            { value: 'accent:sichuan', text: '🌶️ 全部四川方言音色随机（真人原声 + 豆包川话 7 种轮巡）' },
            { value: 'group:豆包高质量音色', text: '✨ 仅豆包高质量音色随机（7 种自然语音轮巡）' },
            { value: 'group:普通话男声', text: '🗣️ 仅普通话男声随机（5 种专家/带货/老板轮巡）' },
            { value: 'group:普通话女声', text: '🗣️ 仅普通话女声随机（5 种主持/顾问/种草轮巡）' },
            { value: 'random', text: '🎲 全库所有可用音色随机（全库 41 种大轮选）' },
        ];

        randOptions.forEach(item => {
            const opt = document.createElement('option');
            opt.value = item.value;
            opt.textContent = item.text;
            randOptGroup.appendChild(opt);
        });
        sel.appendChild(randOptGroup);

        // 2. 固定单音色分组
        const groups = {};
        voices.forEach(v => {
            const g = v.group || '其他音色';
            if (!groups[g]) groups[g] = [];
            groups[g].push(v);
        });

        for (const [groupName, list] of Object.entries(groups)) {
            const optgroup = document.createElement('optgroup');
            optgroup.label = `固定单音色：${groupName}（${list.length}种）`;
            list.forEach(v => {
                const opt = document.createElement('option');
                opt.value = v.id;
                opt.textContent = `${v.name || v.id} (${v.use_sovits ? '本地克隆' : '云端TTS'})`;
                optgroup.appendChild(opt);
            });
            sel.appendChild(optgroup);
        }
        if (currentVal) sel.value = currentVal;
        _CR_VOICE_ROLES_LOADED = true;
    } catch (e) {
        console.warn('[PathConfig] load voice roles failed', e);
    }
}
window.crLoadDailyVoiceRoles = crLoadDailyVoiceRoles;

function collectDailyPathConfigFromUI() {
    const realCount = Math.max(0, Math.min(12, parseInt(document.getElementById('pathRealCount')?.value, 10) || 0));
    const aiCount = Math.max(0, Math.min(12, parseInt(document.getElementById('pathAiCount')?.value, 10) || 0));
    const aiCoverVal = document.getElementById('pathAiCoverType')?.value || 'auto';
    const aiEndingVal = document.getElementById('pathAiEndingType')?.value || 'auto';
    const voiceRoleVal = document.getElementById('pathVoiceRole')?.value || 'random';
    return {
        real_count: realCount,
        ai_count: aiCount,
        real_cover: {
            cover_type: document.getElementById('pathRealCoverType')?.value || 'poster',
            ending_type: document.getElementById('pathRealEndingType')?.value || 'remotion',
        },
        ai_cover: {
            cover_type: (aiCoverVal === 'poster' ? 'auto' : aiCoverVal),
            ending_type: (aiEndingVal === 'remotion' ? 'auto' : aiEndingVal),
        },
        voice_role_id: voiceRoleVal,
        unique_materials_per_video: true,
        require_ai_media_confirmation: false,
    };
}
window.collectDailyPathConfigFromUI = collectDailyPathConfigFromUI;

function applyDailyPathConfigToUI(cfg) {
    if (!cfg) return;
    const r = document.getElementById('pathRealCount');
    const a = document.getElementById('pathAiCount');
    if (r) r.value = cfg.real_count ?? 1;
    if (a) a.value = cfg.ai_count ?? 2;
    const rc = document.getElementById('pathRealCoverType');
    const re = document.getElementById('pathRealEndingType');
    const ac = document.getElementById('pathAiCoverType');
    const ae = document.getElementById('pathAiEndingType');
    if (rc) rc.value = (cfg.real_cover || {}).cover_type || 'poster';
    if (re) re.value = (cfg.real_cover || {}).ending_type || 'remotion';
    if (ac) {
        let val = (cfg.ai_cover || {}).cover_type || 'auto';
        if (val === 'poster') val = 'auto';
        ac.value = val;
    }
    if (ae) {
        let val = (cfg.ai_cover || {}).ending_type || 'auto';
        if (val === 'remotion') val = 'auto';
        ae.value = val;
    }
    const vr = document.getElementById('pathVoiceRole');
    if (vr && cfg.voice_role_id) {
        vr.value = cfg.voice_role_id;
    }
    updatePathTotalHint();
}
window.applyDailyPathConfigToUI = applyDailyPathConfigToUI;

function updatePathTotalHint() {
    const r = parseInt(document.getElementById('pathRealCount')?.value, 10) || 0;
    const a = parseInt(document.getElementById('pathAiCount')?.value, 10) || 0;
    const el = document.getElementById('pathTotalHint');
    if (el) el.textContent = String(r + a);
}
window.updatePathTotalHint = updatePathTotalHint;

function renderDailyPathConfigDesc(plan) {
    const el = document.getElementById('dailyPathConfigDesc');
    if (!plan) return;
    window._dailyPathPlan = plan;
    if (!el) return;
    const img = plan.ai_image_count ?? '?';
    const vid = plan.ai_video_count ?? '?';
    const res = plan.ai_video_resolution || '720p';
    const dur = plan.ai_video_duration ?? 6;
    const eng = plan.ai_video_engine === 'lightning' || plan.ai_video_engine === 'lightai' ? 'Lightning AI' : (plan.ai_video_engine === 'vibes' ? 'Vibes' : (plan.ai_video_engine === 'seedance' || plan.ai_video_engine === 'volcengine' ? '火山Ark' : 'Grok'));
    const uniq = plan.unique_materials_per_video === false ? '关' : '开';
    const variant = plan.account_variant_disabled ? '；差异化已关闭（每选题1条）' : '';
    const selVal = document.getElementById('pathVoiceRole')?.value;
    const vrVal = selVal || plan.voice_role_id || 'random';
    if (plan) plan.voice_role_id = vrVal;
    const vrText = `；口播音色：${getVoiceRoleLabel(vrVal)}`;
    el.textContent = `真实素材 / AI 素材各自数量与封面片尾独立；当前 AI 路径每条：${img} 图 + ${vid} 条 ${res}/${dur}s 视频（${eng}）；合成时素材全局去重（${uniq}）互不共用${variant}${vrText}`;
}
window.renderDailyPathConfigDesc = renderDailyPathConfigDesc;

async function loadDailyPathConfig() {
    try {
        await crLoadDailyVoiceRoles();
        const res = await api('get_daily_path_config');
        if (res && res.success) {
            applyDailyPathConfigToUI(res.config || res.plan);
            renderDailyPathConfigDesc(res.plan);
        }
    } catch (e) {
        console.warn('[PathConfig] load failed', e);
    }
}
window.loadDailyPathConfig = loadDailyPathConfig;

async function saveDailyPathConfig() {
    try {
        const config = collectDailyPathConfigFromUI();
        if (config.real_count + config.ai_count < 1) {
            showToast('真实 + AI 路径数量之和至少为 1', 'error');
            return;
        }
        const res = await api('save_daily_path_config', { config });
        if (res && res.success) {
            applyDailyPathConfigToUI(res.config);
            showToast('双路径配置已保存', 'success');
        } else {
            showToast(res?.error || '保存失败', 'error');
        }
    } catch (e) {
        showToast('保存失败: ' + e.message, 'error');
    }
}
window.saveDailyPathConfig = saveDailyPathConfig;


function syncEnding(coverId, endingId, isAi = false) {
    const coverVal = document.getElementById(coverId)?.value;
    const endingEl = document.getElementById(endingId);
    if (!endingEl || !coverVal) return;

    if (coverVal === 'none') {
        endingEl.value = 'none';
    } else if (coverVal === 'poster') {
        endingEl.value = isAi ? 'auto' : 'remotion';
    } else {
        // For policy, technique, market, experience, the cover value matches the ending value
        const opts = Array.from(endingEl.options).map(o => o.value);
        if (opts.includes(coverVal)) {
            endingEl.value = coverVal;
        } else if (coverVal === 'auto') {
            endingEl.value = 'auto';
        }
    }
}
window.syncEnding = syncEnding;


// ==============================================================================
// 路径 B · AI 农业智库知识视频专属操作面板交互引擎
// ==============================================================================
window.KB_TOPICS_TREE = null;
window.KB_CURRENT_TOPIC_INFO = null;
window.KB_CURRENT_CARDS = null;
window.KB_STATUS_TIMER = null;
window.KB_LAST_VIDEO_PATH = '';

async function initKnowledgeVideoPanel() {
  const container = document.getElementById('pathBAiKnowledgeContainer');
  if (!container) return;
  await loadKnowledgeTopics();
  // 恢复可能正在运行的任务状态
  checkKnowledgeVideoActiveStatus();
}
window.initKnowledgeVideoPanel = initKnowledgeVideoPanel;

async function loadKnowledgeTopics() {
  try {
    const res = await api('matrix_knowledge_video_topics', {});
    if (res && res.success) {
      window.KB_TOPICS_TREE = res;
      _populateKnowledgeTopicSelect(res);
      await onKnowledgeSeriesChange();
    }
  } catch (err) {
    console.warn('[KnowledgePanel] loadKnowledgeTopics error:', err);
  }
}
window.loadKnowledgeTopics = loadKnowledgeTopics;

function _populateKnowledgeTopicSelect(tree) {
  const sel = document.getElementById('kbTopicSeriesSelect');
  if (!sel || !tree) return;
  const currentVal = sel.value;
  let html = '';
  if (Array.isArray(tree.series_list) && tree.series_list.length) {
    const baseList = tree.series_list.filter(s => !s.gdrive_synced);
    const gdriveList = tree.series_list.filter(s => s.gdrive_synced);

    if (baseList.length) {
      html += '<optgroup label="🏛️ 5大农业工业知识专题合集（基础标杆）">';
      baseList.forEach(s => {
        html += `<option value="${escapeHtml(s.series_id)}">📚 ${escapeHtml(s.series_title)}（${s.total_episodes}集 · ${escapeHtml(s.tag)}）</option>`;
      });
      html += '</optgroup>';
    }

    if (gdriveList.length) {
      html += `<optgroup label="☁️ 谷歌云盘知识库动态专题（随云端自动扩充 · ${gdriveList.length}个专题）">`;
      gdriveList.forEach(s => {
        html += `<option value="${escapeHtml(s.series_id)}">☁️ ${escapeHtml(s.series_title)}（${s.total_episodes}集 · ${escapeHtml(s.tag)}）</option>`;
      });
      html += '</optgroup>';
    }
  }
  const btn = document.getElementById('btnSyncGdriveKnowledge');
  if (btn && Array.isArray(tree.series_list)) {
    const gdCount = tree.series_list.filter(s => s.gdrive_synced).length;
    btn.innerHTML = `☁️ 云端自动扩展 (${gdCount}个专题)`;
    btn.title = `Google Drive 云端知识库已自动动态扩展 ${gdCount} 个专题系列！点击可强制立即刷新`;
  }
  if (Array.isArray(tree.dimension_list) && tree.dimension_list.length) {
    html += '<optgroup label="🤖 4大 AI 智库维度深度蓝图">';
    tree.dimension_list.forEach(d => {
      html += `<option value="dim_${escapeHtml(d.dimension)}">🌐 ${escapeHtml(d.name)}（${escapeHtml(d.tag)}）</option>`;
    });
    html += '</optgroup>';
  }
  if (html) safeSetHTML(sel, html);
  if (currentVal && Array.from(sel.options).some(o => o.value === currentVal)) {
    sel.value = currentVal;
  }
  _updateBatchButtonLabels(sel.value);
}

function _updateBatchButtonLabels(seriesId) {
  const tree = window.KB_TOPICS_TREE;
  if (!tree || !Array.isArray(tree.series_list)) return;
  const isDim = !seriesId || String(seriesId).startsWith('dim_');
  const found = tree.series_list.find(s => s.series_id === seriesId);
  const total = found ? (found.total_episodes || (found.episodes && found.episodes.length) || 0) : 0;
  const btnBatch = document.getElementById('btnStartKnowledgeBatch');
  const btnRev = document.getElementById('btnReviewKnowledgeBatch');
  if (btnBatch) {
    if (isDim) {
      btnBatch.style.display = 'none';
    } else {
      btnBatch.style.display = 'inline-flex';
      btnBatch.textContent = total ? `🎬 一键制作合集全部视频 (共${total}集)` : '🎬 一键制作合集全部视频';
    }
  }
  if (btnRev) {
    if (isDim) {
      btnRev.style.display = 'none';
    } else {
      btnRev.style.display = 'inline-flex';
      btnRev.textContent = total ? `📋 审核合集全套文案 (共${total}集)` : '📋 审核合集全套文案';
    }
  }
}
window._updateBatchButtonLabels = _updateBatchButtonLabels;

async function syncGdriveKnowledgeSeries() {
  const btn = document.getElementById('btnSyncGdriveKnowledge');
  const oldText = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '🔄 正在同步云盘...';
  }
  try {
    const res = await api('matrix_sync_gdrive_knowledge_series', {});
    if (res && res.success) {
      if (res.topics_tree) {
        window.KB_TOPICS_TREE = res.topics_tree;
        _populateKnowledgeTopicSelect(res.topics_tree);
        await onKnowledgeSeriesChange();
      }
      const msg = `✅ 成功从 Google Drive 动态同步 ${res.synced_count || 0} 个知识专题合集！`;
      if (typeof showToast === 'function') {
        showToast(msg, 'success');
      } else {
        alert(msg);
      }
    } else {
      const errMsg = (res && res.error) || '同步未返回有效数据';
      if (typeof showToast === 'function') {
        showToast('⚠️ 同步云端知识库失败: ' + errMsg, 'warning');
      } else {
        alert('⚠️ ' + errMsg);
      }
    }
  } catch (err) {
    console.error('syncGdriveKnowledgeSeries error:', err);
    if (typeof showToast === 'function') {
      showToast('⚠️ 同步云端知识库异常: ' + (err.message || err), 'error');
    }
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = oldText;
    }
  }
}
window.syncGdriveKnowledgeSeries = syncGdriveKnowledgeSeries;

async function onKnowledgeSeriesChange() {
  const sel = document.getElementById('kbTopicSeriesSelect');
  const epSel = document.getElementById('kbEpisodeSelect');
  if (!sel || !epSel) return;
  const val = sel.value || '';
  _updateBatchButtonLabels(val);

  if (val.startsWith('dim_')) {
    safeSetHTML(epSel, '<option value="1">第 1 集（AI 蓝图深度拆解）</option>');
    epSel.disabled = true;
    const dimKey = val.replace(/^dim_/, '');
    await previewKnowledgeSpecs({ dimension: dimKey, episode_index: 1 });
  } else {
    epSel.disabled = false;
    if (window.KB_TOPICS_TREE && Array.isArray(window.KB_TOPICS_TREE.series_list)) {
      const found = window.KB_TOPICS_TREE.series_list.find(s => s.series_id === val);
      if (found && Array.isArray(found.episodes)) {
        let epHtml = '';
        found.episodes.forEach(ep => {
          const badge = ep.has_video ? ' [✅ 已成片]' : '';
          epHtml += `<option value="${ep.episode}">第 ${ep.episode} 集 · ${escapeHtml(ep.title)}${badge}</option>`;
        });
        safeSetHTML(epSel, epHtml);
      }
    }
    await previewKnowledgeSpecs({ series_id: val, episode_index: parseInt(epSel.value || '1', 10) });
  }
}
window.onKnowledgeSeriesChange = onKnowledgeSeriesChange;

async function onKnowledgeEpisodeChange() {
  const sel = document.getElementById('kbTopicSeriesSelect');
  const epSel = document.getElementById('kbEpisodeSelect');
  if (!sel || !epSel) return;
  const val = sel.value || '';
  const epIdx = parseInt(epSel.value || '1', 10);
  if (val.startsWith('dim_')) {
    const dimKey = val.replace(/^dim_/, '');
    await previewKnowledgeSpecs({ dimension: dimKey, episode_index: epIdx });
  } else {
    await previewKnowledgeSpecs({ series_id: val, episode_index: epIdx });
  }
}
window.onKnowledgeEpisodeChange = onKnowledgeEpisodeChange;

function _updateKnowledgeEpisodeOptionsStatus(episodesStatus) {
  const epSel = document.getElementById('kbEpisodeSelect');
  if (!epSel || !episodesStatus) return;
  for (let i = 0; i < epSel.options.length; i++) {
    const opt = epSel.options[i];
    const epIdx = parseInt(opt.value, 10);
    const status = episodesStatus[epIdx];
    if (status) {
      const cleanTitle = (status.title || opt.text).replace(/\s*\[✅ 已成片\]$/, '');
      if (status.has_video) {
        opt.text = `第 ${epIdx} 集 · ${cleanTitle} [✅ 已成片]`;
      } else {
        opt.text = `第 ${epIdx} 集 · ${cleanTitle}`;
      }
    }
  }
}

function _resetKnowledgeResult() {
  const wrap = document.getElementById('kbResultWrap');
  const player = document.getElementById('kbResultVideoPlayer');
  const coverBadge = document.getElementById('kbResultCoverBadge');
  const coverPathEl = document.getElementById('kbResultCoverPath');
  const dlCoverLink = document.getElementById('kbResultDownloadCoverLink');

  if (wrap) wrap.style.display = 'none';
  if (player) {
    player.pause();
    player.removeAttribute('src');
    player.removeAttribute('poster');
    player.load();
  }
  if (coverBadge) coverBadge.style.display = 'none';
  if (coverPathEl) coverPathEl.textContent = '--';
  if (dlCoverLink) dlCoverLink.style.display = 'none';
  window.KB_LAST_VIDEO_PATH = '';
  window.KB_LAST_COVER_PATH = '';
  window.KB_LAST_COVER_URL = '';
}

async function previewKnowledgeSpecs(params = {}) {
  try {
    const res = await api('matrix_knowledge_video_specs_preview', params);
    if (!res || !res.success) return;
    const topic = res.topic_info || {};
    const cards = res.cards || {};
    window.KB_CURRENT_TOPIC_INFO = topic;
    window.KB_CURRENT_CARDS = cards;

    // 回填标题与权威依据徽章
    const titleInput = document.getElementById('kbVideoTitleInput');
    if (titleInput) titleInput.value = topic.title || '';

    const authBadge = document.getElementById('kbAuthorityBadge');
    if (authBadge) {
      const doc = topic.doc_no || '农业农村部行业技术标准';
      const auth = topic.authority_name || '权威发布';
      authBadge.textContent = `${doc} · ${auth}`;
      authBadge.title = `依据：${doc}（发布主体：${auth}）`;
    }

    // 回填口播文案
    const copyInput = document.getElementById('kbCopywritingInput');
    if (copyInput) copyInput.value = topic.copywriting || '';

    // 回填 4 张 Slate-800 卡片输入框
    _fillKnowledgeCardInputs(cards);

    // 【成片联动回显】如果已有成片，自动调用 _renderKnowledgeResult 展示播放器与规格，并支持一键发布
    const btn = document.getElementById('btnStartKnowledgeVideo');
    if (res.existing_video) {
      _renderKnowledgeResult(res.existing_video);
      if (btn) {
        btn.textContent = '🔄 重新压制本集知识视频';
        btn.style.background = 'linear-gradient(135deg, #10b981, #059669)';
      }
    } else {
      _resetKnowledgeResult();
      if (btn) {
        btn.textContent = '🚀 一键制作路径B知识视频';
        btn.style.background = '';
      }
    }

    // 更新剧集选择下拉框的 [✅ 已成片] 徽标
    if (res.episodes_status) {
      _updateKnowledgeEpisodeOptionsStatus(res.episodes_status);
    }
  } catch (err) {
    console.warn('[KnowledgePanel] previewKnowledgeSpecs error:', err);
  }
}
window.previewKnowledgeSpecs = previewKnowledgeSpecs;

window.KB_ORIGINAL_CARDS = null;
window.KB_CARDS_USER_EDITED = false;

function _fillKnowledgeCardInputs(cards) {
  window.KB_ORIGINAL_CARDS = JSON.parse(JSON.stringify(cards || {}));
  window.KB_CARDS_USER_EDITED = false;

  // Card 1
  const c1 = cards.card1_data || {};
  _setVal('kbCard1Title', c1.title || '');
  _setVal('kbCard1Sub', c1.subtitle || c1.sub || '');
  const c1Items = Array.isArray(c1.items) ? c1.items : [];
  for (let i = 1; i <= 4; i++) {
    const it = c1Items[i - 1] || {};
    _setVal(`kbCard1Item${i}_k`, it.label || it.key || it.head || '');
    _setVal(`kbCard1Item${i}_v`, it.value || it.val || it.cost || '');
  }
  _setVal('kbCard1Warn', c1.warning_head || c1.warning || c1.sub || '');

  // Card 2
  const c2 = cards.card2_data || {};
  _setVal('kbCard2Title', c2.title || '');
  _setVal('kbCard2Sub', c2.subtitle || c2.sub || '');
  const c2Items = Array.isArray(c2.cost_lines) ? c2.cost_lines : (Array.isArray(c2.items) ? c2.items : []);
  for (let i = 1; i <= 4; i++) {
    const it = c2Items[i - 1] || {};
    _setVal(`kbCard2Item${i}_k`, it.type || it.label || it.key || it.head || '');
    _setVal(`kbCard2Item${i}_v`, it.cost || it.value || it.val || '');
  }
  _setVal('kbCard2Hidden', c2.hidden_cost || c2.sub_title || c2.sub || '');

  // Card 3
  const c3 = cards.card3_data || {};
  _setVal('kbCard3Title', c3.title || '');
  _setVal('kbCard3Sub', c3.subtitle || c3.sub || '');
  const c3Items = Array.isArray(c3.rules) ? c3.rules : (Array.isArray(c3.items) ? c3.items : []);
  for (let i = 1; i <= 4; i++) {
    const it = c3Items[i - 1] || {};
    _setVal(`kbCard3Item${i}_k`, it.head || it.label || it.key || '');
    _setVal(`kbCard3Item${i}_v`, it.val || it.value || it.cost || '');
  }
  _setVal('kbCard3Note', c3.legal_note || c3.footer_text || c3.sub || '');

  // Card 4
  const c4 = cards.card4_data || {};
  _setVal('kbCard4Title', c4.title || '');
  _setVal('kbCard4Sub', c4.subtitle || c4.sub || '');
  const c4Items = Array.isArray(c4.tools) ? c4.tools : (Array.isArray(c4.items) ? c4.items : []);
  for (let i = 1; i <= 4; i++) {
    const it = c4Items[i - 1] || {};
    _setVal(`kbCard4Item${i}_k`, it.head || it.title || it.label || it.key || '');
    _setVal(`kbCard4Item${i}_v`, it.desc || it.note || it.value || it.val || '');
  }
  _setVal('kbCard4Cta', c4.cta_action || c4.cta_desc || c4.sub || '');

  // 监听抽屉输入，当用户实际变更时才置位
  const drawer = document.getElementById('kbCardsDrawer');
  if (drawer && !drawer.__userEditBound) {
    drawer.__userEditBound = true;
    drawer.addEventListener('input', () => {
      window.KB_CARDS_USER_EDITED = true;
    });
  }
}

function _setVal(id, val) {
  const el = document.getElementById(id);
  if (el) el.value = val;
}

function _getVal(id) {
  const el = document.getElementById(id);
  return el ? el.value.trim() : '';
}

function toggleKnowledgeCardsDrawer() {
  const drawer = document.getElementById('kbCardsDrawer');
  const btn = document.getElementById('btnToggleKnowledgeDrawer');
  if (!drawer) return;
  const isHidden = drawer.style.display === 'none' || !drawer.style.display;
  drawer.style.display = isHidden ? 'block' : 'none';
  if (btn) {
    btn.textContent = isHidden ? '▲ 收起卡片微调抽屉' : '✏️ 展开/微调 4 张数据卡片 ▼';
  }
}
window.toggleKnowledgeCardsDrawer = toggleKnowledgeCardsDrawer;

async function resetKnowledgeCardsToDefault() {
  window.KB_CARDS_USER_EDITED = false;
  await onKnowledgeEpisodeChange();
  showToast('已还原当前选题的官方标准卡片参数', 'success');
}
window.resetKnowledgeCardsToDefault = resetKnowledgeCardsToDefault;

function collectKnowledgeCardsFromUI() {
  const orig = window.KB_ORIGINAL_CARDS || {};
  const orig_c1 = orig.card1_data || {};
  const orig_c2 = orig.card2_data || {};
  const orig_c3 = orig.card3_data || {};
  const orig_c4 = orig.card4_data || {};

  const c1 = {
    title: _getVal('kbCard1Title') || orig_c1.title || '',
    subtitle: _getVal('kbCard1Sub') || orig_c1.sub || orig_c1.subtitle || '',
    tag: orig_c1.tag || '',
    items: [],
    warning_head: _getVal('kbCard1Warn') || orig_c1.warning_head || orig_c1.warning || '',
    warning_note: orig_c1.warning_note || orig_c1.warning_desc || '',
  };
  const c1OrigItems = orig_c1.items || [];
  for (let i = 1; i <= 4; i++) {
    const k = _getVal(`kbCard1Item${i}_k`);
    const v = _getVal(`kbCard1Item${i}_v`);
    const origIt = c1OrigItems[i - 1] || {};
    if (k || v || origIt.label || origIt.value) {
      c1.items.push({
        ...origIt,
        label: k || origIt.label || origIt.key || '',
        key: k || origIt.label || origIt.key || '',
        value: v || origIt.value || '',
        val: v || origIt.value || '',
      });
    }
  }

  const c2 = {
    title: _getVal('kbCard2Title') || orig_c2.title || '',
    subtitle: _getVal('kbCard2Sub') || orig_c2.sub || orig_c2.subtitle || '',
    tag: orig_c2.tag || '',
    cost_lines: [],
    hidden_cost: _getVal('kbCard2Hidden') || orig_c2.hidden_cost || orig_c2.sub_title || '',
    sub_title: _getVal('kbCard2Hidden') || orig_c2.sub_title || orig_c2.hidden_cost || '',
    hidden_items: orig_c2.hidden_items || [],
  };
  const c2OrigLines = orig_c2.cost_lines || orig_c2.items || [];
  for (let i = 1; i <= 4; i++) {
    const k = _getVal(`kbCard2Item${i}_k`);
    const v = _getVal(`kbCard2Item${i}_v`);
    const origLn = c2OrigLines[i - 1] || {};
    if (k || v || origLn.type || origLn.cost) {
      c2.cost_lines.push({
        ...origLn,
        type: k || origLn.type || origLn.key || origLn.label || '',
        cost: v || origLn.cost || origLn.value || '',
      });
    }
  }

  const c3 = {
    title: _getVal('kbCard3Title') || orig_c3.title || '',
    subtitle: _getVal('kbCard3Sub') || orig_c3.sub || orig_c3.subtitle || '',
    tag: orig_c3.tag || '',
    rules: [],
    legal_note: _getVal('kbCard3Note') || orig_c3.legal_note || orig_c3.footer_text || '',
    footer_text: _getVal('kbCard3Note') || orig_c3.footer_text || orig_c3.legal_note || '',
  };
  const c3OrigRules = orig_c3.rules || orig_c3.items || [];
  for (let i = 1; i <= 4; i++) {
    const k = _getVal(`kbCard3Item${i}_k`);
    const v = _getVal(`kbCard3Item${i}_v`);
    const origRl = c3OrigRules[i - 1] || {};
    if (k || v || origRl.head || origRl.val) {
      c3.rules.push({
        ...origRl,
        head: k || origRl.head || origRl.key || '',
        val: v || origRl.val || origRl.value || '',
      });
    }
  }

  const c4 = {
    title: _getVal('kbCard4Title') || orig_c4.title || '',
    subtitle: _getVal('kbCard4Sub') || orig_c4.sub || orig_c4.subtitle || '',
    tag: orig_c4.tag || '',
    tools: [],
    cta_action: _getVal('kbCard4Cta') || orig_c4.cta_action || orig_c4.cta_desc || '',
    cta_keyword: orig_c4.cta_keyword || '',
    cta_desc: orig_c4.cta_desc || '',
  };
  const c4OrigTools = orig_c4.tools || orig_c4.items || [];
  for (let i = 1; i <= 4; i++) {
    const k = _getVal(`kbCard4Item${i}_k`);
    const v = _getVal(`kbCard4Item${i}_v`);
    const origTl = c4OrigTools[i - 1] || {};
    if (k || v || origTl.head || origTl.desc) {
      c4.tools.push({
        ...origTl,
        head: k || origTl.head || origTl.title || '',
        desc: v || origTl.desc || origTl.note || '',
      });
    }
  }

  return {
    card1_data: c1,
    card2_data: c2,
    card3_data: c3,
    card4_data: c4,
  };
}

async function startKnowledgeVideo() {
  const sel = document.getElementById('kbTopicSeriesSelect');
  const epSel = document.getElementById('kbEpisodeSelect');
  const bgmSel = document.getElementById('kbBgmSelect');
  const titleInput = document.getElementById('kbVideoTitleInput');
  const copyInput = document.getElementById('kbCopywritingInput');
  const btn = document.getElementById('btnStartKnowledgeVideo');

  const val = sel ? sel.value : '';
  const episode_index = parseInt((epSel ? epSel.value : '1') || '1', 10);
  const title = titleInput ? titleInput.value.trim() : '';
  const bgm_name = bgmSel ? bgmSel.value : 'neutral_policy_deep_dive.mp3';
  const copywriting = copyInput ? copyInput.value.trim() : '';

  const payload = {
    series_id: val.startsWith('dim_') ? '' : val,
    dimension: val.startsWith('dim_') ? val.replace(/^dim_/, '') : '',
    episode_index,
    title,
    bgm_name,
    copywriting,
    cards_user_edited: Boolean(window.KB_CARDS_USER_EDITED),
  };

  if (window.KB_CARDS_USER_EDITED) {
    const cardsPayload = collectKnowledgeCardsFromUI();
    Object.assign(payload, cardsPayload);
  }

  if (btn) {
    btn.disabled = true;
    btn.textContent = '⏳ 正在合成中...';
  }

  const metaBadge = document.getElementById('kbResultMetaBadge');
  if (metaBadge) {
    metaBadge.textContent = '⏳ 正在重新压制最新版本中...（下方预览为上一版本）';
    metaBadge.style.color = '#fbbf24';
  }

  _updateKnowledgeProgressUI(5, '🚀 正在启动路径B工业级知识视频渲染引擎...', true);

  try {
    const res = await api('matrix_knowledge_video_start', payload);
    if (!res || !res.success) {
      showToast('启动知识视频合成失败：' + (res?.error || '未知错误'), 'error');
      if (btn) {
        btn.disabled = false;
        btn.textContent = '🚀 一键制作路径B知识视频';
      }
      _updateKnowledgeProgressUI(0, '', false);
      return;
    }
    showToast('已成功发起路径B知识视频压制，正在调度 40 部高清农业通识素材库...', 'info');
    startPollingKnowledgeStatus();
  } catch (err) {
    showToast('请求异常：' + err.message, 'error');
    if (btn) {
      btn.disabled = false;
      btn.textContent = '🚀 一键制作路径B知识视频';
    }
    _updateKnowledgeProgressUI(0, '', false);
  }
}
window.startKnowledgeVideo = startKnowledgeVideo;

async function openKnowledgeSeriesReviewModal() {
  const sel = document.getElementById('kbTopicSeriesSelect');
  const seriesId = sel ? sel.value : 'series_land_extension_30y';
  if (!seriesId || seriesId.startsWith('dim_')) {
    showToast('当前选中的是AI蓝图维度，请选择具体合集系列进行文案审核', 'warning');
    return;
  }

  const modal = document.getElementById('kbSeriesReviewModal');
  const container = document.getElementById('kbReviewEpisodesContainer');
  const titleBadge = document.getElementById('kbReviewSeriesTitleBadge');
  const countBadge = document.getElementById('kbReviewSeriesCountBadge');
  const descEl = document.getElementById('kbReviewSeriesDesc');
  const confirmBtn = document.getElementById('btnModalConfirmBatch');

  if (modal) {
    modal.style.display = 'flex';
  }
  if (container) {
    container.innerHTML = '<div style="padding:40px; text-align:center; color:#64748b; font-size:13px">⏳ 正在读取并组装本合集全套文案与数据卡片...</div>';
  }

  try {
    const res = await api('matrix_knowledge_batch_preview', { series_id: seriesId });
    if (!res || !res.success) {
      if (container) container.innerHTML = `<div style="padding:30px; text-align:center; color:#ef4444">加载失败: ${escapeHtml(res?.error || '未知错误')}</div>`;
      return;
    }

    if (titleBadge) titleBadge.textContent = res.series_title || seriesId;
    if (countBadge) countBadge.textContent = `共 ${res.total_episodes || 0} 集`;
    if (descEl && res.description) descEl.textContent = res.description;
    if (confirmBtn) {
      confirmBtn.textContent = `🎬 审核通过，一键制作合集全部视频 (共${res.total_episodes || 0}集)`;
    }

    let html = '';
    const eps = res.episodes || [];
    eps.forEach((ep) => {
      const cards = ep.cards || {};
      const c1 = cards.card1_data || {};
      const c2 = cards.card2_data || {};
      const c3 = cards.card3_data || {};
      const c4 = cards.card4_data || {};

      const hasVid = ep.has_video;
      const statusBadge = hasVid
        ? '<span style="font-size:11px; font-weight:700; color:#059669; background:#d1fae5; border:1px solid #34d399; padding:2px 8px; border-radius:4px">✅ 已有成片 (重新制作将覆盖更新)</span>'
        : '<span style="font-size:11px; font-weight:700; color:#d97706; background:#fef3c7; border:1px solid #fde68a; padding:2px 8px; border-radius:4px">⏳ 待批量制作</span>';

      html += `
        <div style="background:#ffffff; border:1px solid #cbd5e1; border-radius:10px; padding:16px; box-shadow:0 2px 6px rgba(0,0,0,.03)">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; flex-wrap:wrap; gap:8px">
            <div style="display:flex; align-items:center; gap:8px">
              <span style="font-size:13px; font-weight:800; background:#ede9fe; color:#6d28d9; padding:3px 10px; border-radius:6px">第 ${ep.episode} 集</span>
              <span style="font-size:14px; font-weight:800; color:#0f172a">${escapeHtml(ep.title)}</span>
            </div>
            <div style="display:flex; align-items:center; gap:8px">
              <span style="font-size:11px; font-weight:700; color:#0369a1; background:#e0f2fe; padding:2px 8px; border-radius:4px">📜 ${escapeHtml(ep.doc_no || '行业权威规范')}</span>
              ${statusBadge}
            </div>
          </div>

          <div style="background:#f8fafc; border-left:4px solid #8b5cf6; padding:10px 12px; border-radius:0 6px 6px 0; margin-bottom:10px">
            <div style="font-size:11px; font-weight:700; color:#6d28d9; margin-bottom:3px">🎯 黄金 3 秒破题 Hook (痛点引入):</div>
            <div style="font-size:12px; color:#1e293b; font-weight:600; line-height:1.5">${escapeHtml(ep.hook || '暂无')}</div>
          </div>

          <div style="display:grid; grid-template-columns: 1fr 1fr; gap:10px; margin-bottom:10px">
            <div style="background:#faf5ff; border:1px solid #e9d5ff; border-radius:6px; padding:10px">
              <div style="font-size:11px; font-weight:700; color:#7c3aed; margin-bottom:4px">📖 核心口播讲解重点 (叙事框架):</div>
              <div style="font-size:11px; color:#334155; line-height:1.6; white-space:pre-wrap">${escapeHtml(ep.narrative_focus || '依据权威规范拆解')}</div>
            </div>
            <div style="background:#fffbeb; border:1px solid #fde68a; border-radius:6px; padding:10px">
              <div style="font-size:11px; font-weight:700; color:#b45309; margin-bottom:4px">⚡ 行业争议矛盾与核心避坑:</div>
              <div style="font-size:11px; color:#78350f; line-height:1.6">${escapeHtml(ep.controversy || '实务落地容易踩坑处重点规避')}</div>
              <div style="font-size:11px; color:#047857; margin-top:6px; font-weight:600">💬 引流互动: ${escapeHtml(ep.cta_toolkit || '评论区留言获取完整原件')}</div>
            </div>
          </div>

          <!-- 4张工业卡片指标摘要 -->
          <div style="background:#0f172a; border-radius:6px; padding:10px 12px; color:#f8fafc">
            <div style="font-size:11px; font-weight:700; color:#94a3b8; margin-bottom:6px">📊 Slate-800 工业级实色卡片指标 (压制在视频安全区):</div>
            <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap:8px; font-size:10px">
              <div style="background:#1e293b; padding:6px 8px; border-radius:4px">
                <div style="color:#a78bfa; font-weight:700">卡片1: ${escapeHtml(c1.title || '准入参数')}</div>
                <div style="color:#cbd5e1; margin-top:2px">${escapeHtml(c1.k1 || '')}: <span style="color:#ffffff">${escapeHtml(c1.v1 || '')}</span></div>
                <div style="color:#cbd5e1">${escapeHtml(c1.k2 || '')}: <span style="color:#ffffff">${escapeHtml(c1.v2 || '')}</span></div>
              </div>
              <div style="background:#1e293b; padding:6px 8px; border-radius:4px">
                <div style="color:#38bdf8; font-weight:700">卡片2: ${escapeHtml(c2.title || '效益成本')}</div>
                <div style="color:#cbd5e1; margin-top:2px">${escapeHtml(c2.k1 || '')}: <span style="color:#ffffff">${escapeHtml(c2.v1 || '')}</span></div>
                <div style="color:#cbd5e1">${escapeHtml(c2.k2 || '')}: <span style="color:#ffffff">${escapeHtml(c2.v2 || '')}</span></div>
              </div>
              <div style="background:#1e293b; padding:6px 8px; border-radius:4px">
                <div style="color:#fbbf24; font-weight:700">卡片3: ${escapeHtml(c3.title || '合规要件')}</div>
                <div style="color:#cbd5e1; margin-top:2px">${escapeHtml(c3.k1 || '')}: <span style="color:#ffffff">${escapeHtml(c3.v1 || '')}</span></div>
                <div style="color:#cbd5e1">${escapeHtml(c3.k2 || '')}: <span style="color:#ffffff">${escapeHtml(c3.v2 || '')}</span></div>
              </div>
              <div style="background:#1e293b; padding:6px 8px; border-radius:4px">
                <div style="color:#34d399; font-weight:700">卡片4: ${escapeHtml(c4.title || '必备卷宗')}</div>
                <div style="color:#cbd5e1; margin-top:2px">${escapeHtml(c4.k1 || '')}: <span style="color:#ffffff">${escapeHtml(c4.v1 || '')}</span></div>
                <div style="color:#cbd5e1">${escapeHtml(c4.k2 || '')}: <span style="color:#ffffff">${escapeHtml(c4.v2 || '')}</span></div>
              </div>
            </div>
          </div>
        </div>
      `;
    });

    if (container) container.innerHTML = html;
  } catch (err) {
    if (container) container.innerHTML = `<div style="padding:30px; text-align:center; color:#ef4444">加载异常: ${escapeHtml(err.message)}</div>`;
  }
}
window.openKnowledgeSeriesReviewModal = openKnowledgeSeriesReviewModal;

function closeKnowledgeSeriesReviewModal() {
  const modal = document.getElementById('kbSeriesReviewModal');
  if (modal) modal.style.display = 'none';
}
window.closeKnowledgeSeriesReviewModal = closeKnowledgeSeriesReviewModal;

async function confirmBatchFromReviewModal() {
  closeKnowledgeSeriesReviewModal();
  await startKnowledgeBatchVideo();
}
window.confirmBatchFromReviewModal = confirmBatchFromReviewModal;

async function resetKnowledgeVideoState(manual = false) {
  try {
    const res = await api('matrix_knowledge_video_reset', {});
    if (res && res.success) {
      if (window.KB_STATUS_TIMER) {
        clearInterval(window.KB_STATUS_TIMER);
        window.KB_STATUS_TIMER = null;
      }
      const wrap = document.getElementById('kbBatchProgressWrap');
      if (wrap) wrap.style.display = 'none';
      const singleWrap = document.getElementById('kbProgressWrap');
      if (singleWrap) singleWrap.style.display = 'none';
      const btnBatch = document.getElementById('btnStartKnowledgeBatch');
      const btnSingle = document.getElementById('btnStartKnowledgeVideo');
      if (btnBatch) {
        btnBatch.disabled = false;
        const sel = document.getElementById('kbTopicSeriesSelect');
        _updateBatchButtonLabels(sel ? sel.value : '');
      }
      if (btnSingle) {
        btnSingle.disabled = false;
        btnSingle.textContent = '🚀 制作当前分集';
      }
      if (manual) {
        showToast('已重置状态并释放死锁，随时可重新启动制片！', 'success');
      }
    }
  } catch (err) {
    if (manual) showToast('重置异常: ' + err.message, 'error');
  }
}
window.resetKnowledgeVideoState = resetKnowledgeVideoState;

async function startKnowledgeBatchVideo(forceRestart = false) {
  const sel = document.getElementById('kbTopicSeriesSelect');
  const bgmSel = document.getElementById('kbBgmSelect');
  const seriesId = sel ? sel.value : '';
  const bgmName = bgmSel ? bgmSel.value : 'neutral_policy_deep_dive.mp3';

  if (!seriesId || seriesId.startsWith('dim_')) {
    showToast('请选择具体合集系列进行批量制作', 'warning');
    return;
  }

  const btnBatch = document.getElementById('btnStartKnowledgeBatch');
  const btnSingle = document.getElementById('btnStartKnowledgeVideo');
  if (btnBatch) {
    btnBatch.disabled = true;
    btnBatch.textContent = '⏳ 批量制作排队中...';
  }
  if (btnSingle) {
    btnSingle.disabled = true;
  }

  const wrap = document.getElementById('kbBatchProgressWrap');
  if (wrap) wrap.style.display = 'block';

  const skipMain = document.getElementById('kbBatchSkipExistingMain');
  const skipModal = document.getElementById('kbBatchSkipExistingModal');
  const skipExisting = skipMain ? skipMain.checked : (skipModal ? skipModal.checked : true);

  try {
    const res = await api('matrix_knowledge_batch_start', {
      series_id: seriesId,
      bgm_name: bgmName,
      skip_existing: skipExisting,
      force: forceRestart
    });
    if (!res || !res.success) {
      showToast('启动合集批量制作失败: ' + (res?.error || '未知错误'), 'error');
      if (btnBatch) btnBatch.disabled = false;
      if (btnSingle) btnSingle.disabled = false;
      if (wrap) wrap.style.display = 'none';
      return;
    }
    if (res.already_running) {
      showToast('检测到后台正在运行该批量管线，已连接实时进度...', 'info');
    } else {
      showToast('已成功启动合集批量制作管线，正在排他调度三大素材库并连续生成全集...', 'info');
    }
    startPollingKnowledgeStatus();
  } catch (err) {
    showToast('批量制片请求异常: ' + err.message, 'error');
    if (btnBatch) btnBatch.disabled = false;
    if (btnSingle) btnSingle.disabled = false;
    if (wrap) wrap.style.display = 'none';
  }
}
window.startKnowledgeBatchVideo = startKnowledgeBatchVideo;

function startPollingKnowledgeStatus() {
  if (window.KB_STATUS_TIMER) {
    clearInterval(window.KB_STATUS_TIMER);
  }
  window.KB_STATUS_TIMER = setInterval(async () => {
    await checkKnowledgeVideoActiveStatus();
  }, 1800);
}

async function checkKnowledgeVideoActiveStatus() {
  try {
    const res = await api('matrix_knowledge_video_status', {});
    if (!res || !res.success) return;
    const btn = document.getElementById('btnStartKnowledgeVideo');
    const btnBatch = document.getElementById('btnStartKnowledgeBatch');

    const isBatch = res.mode === 'batch';
    const batchWrap = document.getElementById('kbBatchProgressWrap');
    const batchBar = document.getElementById('kbBatchProgressBar');
    const batchPct = document.getElementById('kbBatchProgressPct');
    const batchMsg = document.getElementById('kbBatchProgressMsg');
    const batchEpBadge = document.getElementById('kbBatchCurrentEpBadge');
    const batchCount = document.getElementById('kbBatchCompletedCount');
    const batchList = document.getElementById('kbBatchEpisodesList');

    if (res.status === 'running') {
      if (btn) btn.disabled = true;
      if (btnBatch) {
        btnBatch.disabled = true;
        btnBatch.textContent = '⏳ 全集合成中...';
      }

      if (isBatch) {
        if (batchWrap) batchWrap.style.display = 'block';
        if (batchBar) batchBar.style.width = `${res.progress || 5}%`;
        if (batchPct) batchPct.textContent = `${res.progress || 5}%`;
        if (batchMsg) batchMsg.textContent = res.message || '正在批量制作中...';
        if (batchEpBadge) batchEpBadge.textContent = `第 ${res.current_episode_index || 1}/${res.total_episodes || 1} 集`;
        if (batchCount) batchCount.textContent = `已完成: ${(res.completed_episodes || []).length} / ${res.total_episodes || 0} 集`;

        if (batchList && Array.isArray(res.completed_episodes)) {
          let listHtml = '';
          const total = res.total_episodes || 1;
          for (let i = 1; i <= total; i++) {
            const isDone = res.completed_episodes.some(c => c.episode === i);
            const isCur = res.current_episode_index === i;
            if (isDone) {
              listHtml += `<span style="font-size:10px; font-weight:700; color:#065f46; background:#dcfce7; padding:2px 6px; border-radius:4px; border:1px solid #86efac">第${i}集 ✅</span>`;
            } else if (isCur) {
              listHtml += `<span style="font-size:10px; font-weight:700; color:#7c3aed; background:#ede9fe; padding:2px 6px; border-radius:4px; border:1px solid #c4b5fd">第${i}集 ⏳渲染中</span>`;
            } else {
              listHtml += `<span style="font-size:10px; color:#94a3b8; background:#f1f5f9; padding:2px 6px; border-radius:4px">第${i}集 ⚪排队</span>`;
            }
          }
          batchList.innerHTML = listHtml;
        }
      } else {
        if (btn) btn.textContent = '⏳ 正在合成中...';
        const metaBadge = document.getElementById('kbResultMetaBadge');
        if (metaBadge) {
          metaBadge.textContent = '⏳ 正在重新压制最新版本中...（下方预览为上一版本）';
          metaBadge.style.color = '#fbbf24';
        }
        _updateKnowledgeProgressUI(res.progress || 10, res.message || '正在渲染视频与卡片...', true);
      }
    } else if (res.status === 'completed' || res.status === 'completed_partial') {
      if (window.KB_STATUS_TIMER) {
        clearInterval(window.KB_STATUS_TIMER);
        window.KB_STATUS_TIMER = null;
      }
      if (btn) {
        btn.disabled = false;
        btn.textContent = '🚀 制作当前分集';
      }
      if (btnBatch) {
        btnBatch.disabled = false;
        const sel = document.getElementById('kbTopicSeriesSelect');
        _updateBatchButtonLabels(sel ? sel.value : '');
      }

      if (isBatch) {
        const compl = (res.result && res.result.completed_episodes) || res.completed_episodes || [];
        const failed = (res.result && res.result.failed_episodes) || [];
        const doneCount = compl.length;
        const total = res.total_episodes || (doneCount || 1);
        const isAllDone = (doneCount === total) && (!failed.length);

        if (batchWrap) batchWrap.style.display = 'block';
        if (batchBar) {
          batchBar.style.width = isAllDone ? '100%' : `${Math.max(5, Math.min(99, Math.round((doneCount / total) * 100)))}%`;
          batchBar.style.background = isAllDone ? 'linear-gradient(90deg, #10b981, #059669)' : 'linear-gradient(90deg, #f59e0b, #d97706)';
        }
        if (batchPct) batchPct.textContent = isAllDone ? '100%' : `${Math.round((doneCount / total) * 100)}%`;
        if (batchMsg) batchMsg.textContent = res.message || (isAllDone ? '🎉 全集批量制作完成！' : `已完成 ${doneCount}/${total} 集`);
        if (batchCount) {
          batchCount.textContent = isAllDone 
            ? `全部完成: ${total} 集已入库待发布` 
            : `已完成: ${doneCount} / ${total} 集 (${total - doneCount}集未入库)`;
        }
        if (batchEpBadge) {
          batchEpBadge.textContent = isAllDone ? `全集 ${total}/${total} 完成` : `第 ${doneCount}/${total} 集完成`;
        }

        if (batchList) {
          let listHtml = '';
          for (let i = 1; i <= total; i++) {
            const isDone = compl.some(c => c.episode === i);
            const isFail = failed.some(f => f.episode === i);
            if (isDone) {
              listHtml += `<span style="font-size:10px; font-weight:700; color:#065f46; background:#dcfce7; padding:2px 6px; border-radius:4px; border:1px solid #86efac">第${i}集 ✅已完成</span>`;
            } else if (isFail) {
              listHtml += `<span style="font-size:10px; font-weight:700; color:#b91c1c; background:#fee2e2; padding:2px 6px; border-radius:4px; border:1px solid #fca5a5">第${i}集 ❌失败</span>`;
            } else {
              listHtml += `<span style="font-size:10px; color:#64748b; background:#f1f5f9; padding:2px 6px; border-radius:4px">第${i}集 ⚪待制作</span>`;
            }
          }
          batchList.innerHTML = listHtml;
        }

        if (isAllDone) {
          showToast(res.message || '合集批量制作完成！已全量入库发布队列', 'success');
        } else {
          showToast(res.message || `合集批量制作结束，已完成 ${doneCount}/${total} 集`, 'warning');
        }

        if (compl.length) {
          const lastOne = compl[compl.length - 1];
          _renderKnowledgeResult(lastOne);
        }
      } else {
        const metaBadge = document.getElementById('kbResultMetaBadge');
        if (metaBadge) metaBadge.style.color = '#34d399';
        _updateKnowledgeProgressUI(100, res.message || '生成完成！', false);
        _renderKnowledgeResult(res.result || {});
      }
      if (typeof crLoopRefresh === 'function') crLoopRefresh();
    } else if (res.status === 'failed') {
      if (window.KB_STATUS_TIMER) {
        clearInterval(window.KB_STATUS_TIMER);
        window.KB_STATUS_TIMER = null;
      }
      if (btn) {
        btn.disabled = false;
        btn.textContent = '🚀 制作当前分集';
      }
      if (btnBatch) {
        btnBatch.disabled = false;
        const sel = document.getElementById('kbTopicSeriesSelect');
        _updateBatchButtonLabels(sel ? sel.value : '');
      }
      if (isBatch && batchWrap) batchWrap.style.display = 'none';
      _updateKnowledgeProgressUI(0, res.message || '生成失败', false);
      showToast(res.message || '知识视频生成失败', 'error');
    } else if (res.status === 'idle') {
      if (window.KB_STATUS_TIMER) {
        clearInterval(window.KB_STATUS_TIMER);
        window.KB_STATUS_TIMER = null;
      }
      if (btn) {
        btn.disabled = false;
        btn.textContent = '🚀 制作当前分集';
      }
      if (btnBatch) {
        btnBatch.disabled = false;
        const sel = document.getElementById('kbTopicSeriesSelect');
        _updateBatchButtonLabels(sel ? sel.value : '');
      }
      if (batchWrap) batchWrap.style.display = 'none';
      _updateKnowledgeProgressUI(0, '就绪', false);
    }
  } catch (_) {}
}

function _updateKnowledgeProgressUI(pct, msg, visible) {
  const wrap = document.getElementById('kbProgressWrap');
  const bar = document.getElementById('kbProgressBar');
  const pctEl = document.getElementById('kbProgressPct');
  const msgEl = document.getElementById('kbProgressMsg');

  if (wrap) wrap.style.display = visible ? 'block' : 'none';
  if (bar) bar.style.width = `${Math.min(100, Math.max(0, pct))}%`;
  if (pctEl) pctEl.textContent = `${pct}%`;
  if (msgEl) msgEl.textContent = msg;
}

function _renderKnowledgeResult(result) {
  const wrap = document.getElementById('kbResultWrap');
  const player = document.getElementById('kbResultVideoPlayer');
  const titleEl = document.getElementById('kbResultTitle');
  const docEl = document.getElementById('kbResultDocNo');
  const durEl = document.getElementById('kbResultDuration');
  const sizeEl = document.getElementById('kbResultSize');
  const pathEl = document.getElementById('kbResultPath');
  const coverPathEl = document.getElementById('kbResultCoverPath');
  const coverBadge = document.getElementById('kbResultCoverBadge');
  const attachEl = document.getElementById('kbResultAttachmentsPath');
  const dlLink = document.getElementById('kbResultDownloadLink');
  const dlCoverLink = document.getElementById('kbResultDownloadCoverLink');
  const metaBadge = document.getElementById('kbResultMetaBadge');

  if (!result || !result.video_url) return;

  let posterUrl = result.poster_url || result.cover_url || '';
  if (posterUrl && !posterUrl.includes('?')) {
    posterUrl += '?t=' + Date.now();
  }
  const coverPath = result.cover_path || '';
  window.KB_LAST_COVER_PATH = coverPath;
  window.KB_LAST_COVER_URL = posterUrl;

  if (wrap) wrap.style.display = 'block';
  if (player) {
    const curSrc = player.getAttribute('src');
    if (curSrc !== result.video_url) {
      player.src = result.video_url;
      player.load();
    }
    if (posterUrl) {
      player.setAttribute('poster', posterUrl);
    } else {
      player.removeAttribute('poster');
    }
  }
  if (coverBadge) {
    coverBadge.style.display = posterUrl ? 'inline-block' : 'none';
  }
  if (titleEl) titleEl.textContent = result.title || '【路径B】工业级知识视频';
  if (docEl) docEl.textContent = result.authority_doc || '农业农村部行业技术标准';
  if (durEl) durEl.textContent = `${result.duration || 60} 秒`;
  if (sizeEl) sizeEl.textContent = `${result.file_size_mb || 30.0} MB`;
  if (pathEl) pathEl.textContent = result.video_path || '';
  if (coverPathEl) {
    coverPathEl.textContent = coverPath || (posterUrl ? '已生成 1080×1920 工业级专属封面' : '暂无封面');
    coverPathEl.title = coverPath;
  }

  let sid = result.series_id;
  let ep = result.episode_index;
  // 智能从成片文件名或路径中反解正确的合集ID与集数（防止串车回退到默认延包合集）
  if (!sid && result.filename) {
    const m = result.filename.match(/knowledge_([a-zA-Z0-9_]+)_ep(\d+)/);
    if (m) {
      sid = m[1];
      ep = parseInt(m[2], 10);
    }
  }
  if (!sid && result.video_path) {
    const m = result.video_path.match(/knowledge_([a-zA-Z0-9_]+)_ep(\d+)/);
    if (m) {
      sid = m[1];
      ep = parseInt(m[2], 10);
    }
  }
  sid = sid || window.KB_LAST_SERIES_ID || 'series_land_extension_30y';
  ep = ep || window.KB_LAST_EPISODE_INDEX || 1;
  const attachDir = result.attachments_dir || `/path/to/home/csMVP/agri_studio/output/knowledge_attachments/${sid}_ep${ep}`;
  if (attachEl) attachEl.textContent = attachDir;
  window.KB_LAST_ATTACHMENTS_PATH = attachDir;
  window.KB_LAST_SERIES_ID = sid;
  window.KB_LAST_EPISODE_INDEX = ep;

  if (dlLink) {
    dlLink.href = result.video_url;
    dlLink.download = `${result.title || 'knowledge_video'}.mp4`;
  }
  if (dlCoverLink) {
    if (posterUrl) {
      dlCoverLink.href = posterUrl;
      dlCoverLink.download = `${result.title || 'knowledge_video'}_封面.jpg`;
      dlCoverLink.style.display = 'inline-flex';
    } else {
      dlCoverLink.style.display = 'none';
    }
  }
  if (metaBadge) {
    metaBadge.textContent = `1080×1920 · ${result.duration || 60}s · 专属封面已就绪`;
  }
  window.KB_LAST_VIDEO_PATH = result.video_path || '';
}

async function revealCurrentKnowledgeCover() {
  let p = window.KB_LAST_COVER_PATH || (document.getElementById('kbResultCoverPath') ? document.getElementById('kbResultCoverPath').textContent.trim() : '');
  if (!p || p === '--' || p.includes('暂无封面') || p.includes('已生成') || !p.startsWith('/')) {
    const btnRegen = document.getElementById('btnRegenerateKnowledgeCover');
    if (btnRegen) {
      showToast('未检测到有效封面文件，正在为您即时补齐生成专属封面...', 'info');
      await regenerateCurrentKnowledgeCover();
      return;
    }
    showToast('当前成片暂未生成专属封面，请点击「单独重成封面」生成', 'warning');
    return;
  }
  try {
    if (typeof api === 'function') {
      const resFile = await api('open_file', { path: p });
      await api('open_folder', { path: p });
      if (resFile && resFile.success) {
        showToast('已在系统预览中展示 1080×1920 专属封面并于访达中定位', 'success');
        return;
      } else {
        showToast(resFile ? (resFile.error || '打开封面失败') : '打开封面失败', 'error');
      }
    }
  } catch (err) {
    console.error('定位并打开封面图片异常:', err);
    showToast('打开封面失败: ' + err.message, 'error');
  }
}
window.revealCurrentKnowledgeCover = revealCurrentKnowledgeCover;

async function regenerateCurrentKnowledgeCover() {
  const sel = document.getElementById('kbTopicSeriesSelect');
  const epSel = document.getElementById('kbEpisodeSelect');
  const titleInput = document.getElementById('kbVideoTitleInput');
  const btn = document.getElementById('btnRegenerateKnowledgeCover');

  const val = sel ? sel.value : '';
  const episode_index = parseInt((epSel ? epSel.value : '1') || '1', 10);
  const title = titleInput ? titleInput.value.trim() : '';

  const payload = {
    series_id: val.startsWith('dim_') ? '' : val,
    dimension: val.startsWith('dim_') ? val.replace(/^dim_/, '') : '',
    episode_index,
    title,
  };

  if (window.KB_CARDS_USER_EDITED && typeof collectKnowledgeCardsFromUI === 'function') {
    Object.assign(payload, collectKnowledgeCardsFromUI());
  }

  if (btn) {
    btn.disabled = true;
    btn.textContent = '⏳ 生成中...';
  }

  try {
    const res = await api('matrix_knowledge_video_generate_cover', payload);
    if (res && res.success) {
      showToast('🎉 1080×1920 工业级合规专属封面已生成并与视频绑定！', 'success');
      const posterUrl = res.cover_url || res.poster_url || '';
      const coverPath = res.cover_path || '';
      window.KB_LAST_COVER_PATH = coverPath;
      window.KB_LAST_COVER_URL = posterUrl;

      const player = document.getElementById('kbResultVideoPlayer');
      if (player && posterUrl) {
        player.setAttribute('poster', posterUrl + '?t=' + Date.now());
      }
      const coverBadge = document.getElementById('kbResultCoverBadge');
      if (coverBadge) coverBadge.style.display = 'inline-block';

      const coverPathEl = document.getElementById('kbResultCoverPath');
      if (coverPathEl) {
        coverPathEl.textContent = coverPath;
        coverPathEl.title = coverPath;
      }
      const dlCoverLink = document.getElementById('kbResultDownloadCoverLink');
      if (dlCoverLink && posterUrl) {
        dlCoverLink.href = posterUrl;
        dlCoverLink.download = `${title || 'knowledge_video'}_封面.jpg`;
        dlCoverLink.style.display = 'inline-flex';
      }
    } else {
      showToast((res && res.error) ? res.error : '生成封面失败', 'error');
    }
  } catch (err) {
    console.error('重新生成封面异常:', err);
    showToast('生成封面异常: ' + err.message, 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '🎨 单独重成封面';
    }
  }
}
window.regenerateCurrentKnowledgeCover = regenerateCurrentKnowledgeCover;

async function revealCurrentKnowledgeVideo() {
  const p = window.KB_LAST_VIDEO_PATH || (document.getElementById('kbResultPath') ? document.getElementById('kbResultPath').textContent.trim() : '');
  if (!p) {
    showToast('暂无已生成的成片路径', 'info');
    return;
  }
  try {
    if (typeof api === 'function') {
      const res = await api('open_folder', { path: p });
      if (res && res.success) {
        showToast('已在访达中定位并打开视频文件夹', 'success');
        return;
      } else {
        showToast(res ? (res.error || '打开文件夹失败') : '打开文件夹失败', 'error');
      }
    } else {
      showToast('系统API未就绪', 'error');
    }
  } catch (err) {
    console.error('打开视频文件夹异常:', err);
    showToast('打开视频文件夹失败: ' + err.message, 'error');
  }
}
window.revealCurrentKnowledgeVideo = revealCurrentKnowledgeVideo;

async function openCurrentKnowledgeAttachments() {
  const sid = window.KB_LAST_SERIES_ID || (document.getElementById('kbTopicSeriesSelect') ? document.getElementById('kbTopicSeriesSelect').value : (document.getElementById('kbSeriesSelect') ? document.getElementById('kbSeriesSelect').value : 'series_land_extension_30y'));
  const ep = window.KB_LAST_EPISODE_INDEX || (document.getElementById('kbEpisodeSelect') ? parseInt(document.getElementById('kbEpisodeSelect').value) : 2);
  const p = window.KB_LAST_ATTACHMENTS_PATH || (document.getElementById('kbResultAttachmentsPath') ? document.getElementById('kbResultAttachmentsPath').textContent.trim() : `/path/to/home/csMVP/agri_studio/output/knowledge_attachments/${sid}_ep${ep}`);
  try {
    if (typeof api === 'function') {
      const res = await api('open_folder', { path: p });
      if (res && res.success) {
        showToast('已在访达中打开附件目录', 'success');
        return;
      } else {
        showToast(res ? (res.error || '打开附件目录失败') : '打开附件目录失败', 'error');
      }
    } else {
      showToast('系统API未就绪', 'error');
    }
  } catch (err) {
    console.error('打开附件目录异常:', err);
    showToast('打开附件目录失败: ' + err.message, 'error');
  }
}
window.openCurrentKnowledgeAttachments = openCurrentKnowledgeAttachments;

// ===== 【板块四】路径 C 需求发布（替客户找地）=====
window._crDemandProfiles = [];
window._crDemandPreviews = {};
window._crDemandLoopActive = false;

function _crDemandSelectedAccounts() {
  const keys = [];
  const dy = document.getElementById('crDemandAcc_douyin_1');
  const wx = document.getElementById('crDemandAcc_wechat_1');
  if (dy && dy.checked) keys.push('douyin_1');
  if (wx && wx.checked) keys.push('wechat_1');
  return keys;
}

function _crDemandCurrentProfile() {
  const sel = document.getElementById('crDemandProfileSelect');
  const ylhId = sel ? sel.value : '';
  return (window._crDemandProfiles || []).find(p => p.ylh_id === ylhId) || null;
}

function _crDemandExtractUnitNumbers(text) {
  const out = { mu: new Set(), mi: new Set() };
  const s = String(text || '');
  const re = /(\d+(?:\.\d+)?)\s*(?:[-~～至到]\s*(\d+(?:\.\d+)?)\s*)?(亩|米)/g;
  let m;
  while ((m = re.exec(s)) !== null) {
    const unit = m[3] === '亩' ? 'mu' : 'mi';
    [m[1], m[2]].forEach(num => {
      if (!num) return;
      const norm = num.includes('.') ? num.replace(/0+$/, '').replace(/\.$/, '') : num;
      out[unit].add(num);
      out[unit].add(norm);
    });
  }
  return out;
}

function _crDemandLightCheck(profile, title, copywriting, accountKey) {
  const issues = [];
  const t = String(title || '').trim();
  const c = String(copywriting || '').trim();
  const full = `${t}\n${c}`.trim();
  const brief = (profile && profile.brief) || {};

  // 0. 标题上限与 # 防截断
  if (!t) {
    issues.push('标题缺失：标题不能为空');
  } else if (t.length > 30) {
    issues.push(`标题超长：当前 ${t.length} 字，平台标题不得超过 30 字`);
  }
  if (full.includes('#') || full.includes('＃')) {
    issues.push('格式违规：标题与口播正文不得包含「#」，避免发布时截断正文');
  }

  // 1. 隐私与导流红线
  const salMatch = full.match(/(?<![汇])[\u4e00-\u9fa5]总(?![结共体额数价是算归之部面积计览理])|[\u4e00-\u9fa5]{1,2}老板/);
  if (salMatch) issues.push(`隐私违规：出现称呼「${salMatch[0]}」`);
  if (/(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)1[3-9]\d(?:[\s-]?\d){9}(?!\d)|(?<!\d)0\d{2,3}[-\s]?\d{7,8}(?!\d)/.test(full)) {
    issues.push('隐私违规：出现手机号或座机号');
  }
  if (/(?:微信号?|vx|v信|wx)\s*[:：]?\s*[A-Za-z0-9_-]{4,}|wxid_[A-Za-z0-9_-]+|加我?微信|加\s?[VvＶｖ](?![A-Za-z0-9])|加\s?V信|加威信|(?<![A-Za-z])QQ(?![A-Za-z])|扫码|二维码|(?:点进|点开|进入?|打开|进)小程序|公众号|打电话联系|拨打电话/i.test(full)) {
    issues.push('隐私/导流违规：不得包含微信号、加V、QQ、小程序、公众号、扫码或电话引导');
  }

  // 2. 数字一致
  const fuzzy = ['上百亩', '几百亩', '数百亩', '上千亩', '几千亩', '数千亩'].filter(w => full.includes(w));
  if (fuzzy.length) issues.push(`数字违规：不允许模糊亩数（${fuzzy.join('、')}）`);
  const srcText = [brief.region, brief.area, brief.usage, brief.crop, brief.conditions].filter(Boolean).join(' ');
  const allowedNums = _crDemandExtractUnitNumbers(srcText);
  const usedNums = _crDemandExtractUnitNumbers(full);
  usedNums.mu.forEach(n => {
    if (!allowedNums.mu.has(n)) issues.push(`数字一致违规：出现档案未提及的亩数（${n}）`);
  });
  usedNums.mi.forEach(n => {
    if (!allowedNums.mi.has(n)) issues.push(`数字一致违规：出现档案未提及的米数（${n}）`);
  });

  // 3. 口吻
  ['实勘', '核验过', '已到现场'].forEach(w => {
    if (full.includes(w)) issues.push(`口吻违规：不得声称「${w}」`);
  });
  const sents = full.split(/[。！？\n；;]+/).map(s => s.trim()).filter(Boolean);
  for (const sent of sents) {
    const hitTone = ['出租', '转让', '本地块', '我们这块地', '招商'].filter(w => sent.includes(w));
    if (hitTone.length) {
      const hasSeek = ['找', '求租', '求购'].some(sk => sent.includes(sk));
      if (hitTone.includes('本地块') || hitTone.includes('我们这块地') || !hasSeek) {
        issues.push(`口吻违规：出现「${hitTone.join('、')}」且缺少求租/找地语境`);
        break;
      }
    }
  }

  // 4. 禁用语与平台广告法绝对化词
  const banned = ['下期', '关注我', '资料包', '扣关键词', '点击链接', '【实勘档案】'].filter(b => full.includes(b));
  if (banned.length) issues.push(`包含禁用语：${banned.join('、')}`);
  const briefSrc = Object.values(brief || {}).map(v => String(v || '')).join(' ') + ' ' + String((profile && (profile.summary || profile.title)) || '');
  const promiseHits = ['权属清晰', '确权', '流转备案', '可备案', '有补贴', '补贴', '手续齐全', '证件齐全', '可办证', '无纠纷']
    .filter(w => full.includes(w) && !briefSrc.includes(w));
  if (promiseHits.length) issues.push(`事实违规：补充了档案未提及的条件或承诺（${promiseHits.join('、')}）`);
  const platBad = [
    '绝对', '包赚', '稳赚', '100%', '百分百', '全网第一', '排名第一', '最好用', '包治百病',
    '必爆', '躺赚', '暴利', '必看', '快看', '速看', '火速', '王炸', '逆天', '震惊', '绝了',
    '血亏', '血本无归', '白投',
  ].filter(w => full.includes(w));
  if (platBad.length) issues.push(`平台合规违规：不得出现绝对化或标题党词（${platBad.join('、')}）`);

  // 5. 要素齐全
  if (brief.region) {
    const cleanReg = String(brief.region).replace(/（[^）]*）|\([^)]*\)/g, '');
    let tokens = cleanReg.split(/[省市区县州镇乡一带地区至到、，,/\s·]+/).filter(x => x.length >= 2 && x !== '四川' && x !== '中国');
    if (!tokens.length) tokens = cleanReg.split(/[、，,/\s]+/).filter(x => x.length >= 2);
    if (tokens.length && !tokens.some(tk => full.includes(tk))) {
      issues.push(`要素缺失：未提及需求地区（需含 ${tokens.slice(0, 3).join('/')}）`);
    }
  }
  if (brief.area) {
    const areaNums = Array.from(_crDemandExtractUnitNumbers(brief.area).mu);
    if (areaNums.length) {
      if (!areaNums.some(n => full.includes(n)) || !full.includes('亩')) {
        issues.push(`要素缺失：未提及档案需求面积（${brief.area}）`);
      }
    } else if (!full.includes('亩') && !full.includes(brief.area)) {
      issues.push(`要素缺失：未提及档案需求面积（${brief.area}）`);
    }
  }
  if (brief.usage) {
    const uSrc = `${brief.usage} ${brief.crop || ''}`;
    let uTokens = ['种植', '养殖', '种养', '种菜', '蔬菜', '果树', '大棚', '林地', '耕地', '农业用地', '场地', '用地', '果园', '水田', '旱地'].filter(w => uSrc.includes(w));
    if (!uTokens.length) uTokens = String(brief.usage).split(/[、，,/\s]+/).filter(x => x.length >= 2);
    if (uTokens.length && !uTokens.some(tk => full.includes(tk))) {
      issues.push(`要素缺失：未提及用途或种植方向（如 ${uTokens.slice(0, 3).join('/')}）`);
    }
  }
  if (String(accountKey || '').startsWith('douyin')) {
    if (!c.includes('评论区') && !c.includes('私信')) {
      issues.push('行动号召不匹配：抖音结尾需含「评论区」或「私信」');
    }
  } else if (String(accountKey || '').startsWith('wechat')) {
    if (!c.includes('转') || !c.includes('私信')) {
      issues.push('行动号召不匹配：视频号结尾需同时含「转」和「私信」');
    }
  }

  // 6. 长度
  if (c.length < 80 || c.length > 260) {
    issues.push(`长度不合规：当前口播 ${c.length} 字，需在 80–260 字之间`);
  }
  return issues;
}

function crDemandSyncStartBtn() {
  const btn = document.getElementById('crDemandStartBtn');
  const hint = document.getElementById('crDemandLockHint');
  if (!btn || !hint) return;
  const selectedKeys = _crDemandSelectedAccounts();
  if (window._crDemandLoopActive) {
    btn.disabled = true;
    btn.style.opacity = '0.55';
    hint.style.color = '#b45309';
    hint.textContent = '板块一正在出片，结束后再做';
    return;
  }
  if (!selectedKeys.length) {
    btn.disabled = true;
    btn.style.opacity = '0.55';
    hint.style.color = '#dc2626';
    hint.textContent = '请至少勾选一个发布账号（抖音 1 号或视频号 1 号）。';
    return;
  }
  const previews = window._crDemandPreviews || {};
  const missingPreview = selectedKeys.filter(k => !previews[k]);
  if (missingPreview.length) {
    btn.disabled = true;
    btn.style.opacity = '0.55';
    hint.style.color = '#64748b';
    hint.textContent = '请先点击「✍️ 生成两号文案」预览并检查通过。';
    return;
  }
  const badKeys = selectedKeys.filter(k => (previews[k].checks || []).length > 0);
  if (badKeys.length) {
    btn.disabled = true;
    btn.style.opacity = '0.55';
    hint.style.color = '#dc2626';
    hint.textContent = `存在未通过检查的账号（${badKeys.join('、')}），请按红字提示修改后再制作。`;
    return;
  }
  btn.disabled = false;
  btn.style.opacity = '1';
  hint.style.color = '#047857';
  hint.textContent = '✅ 所选账号文案检查全部通过，可点击右侧按钮开始制作需求视频。';
}

async function crDemandLoadProfiles() {
  const sel = document.getElementById('crDemandProfileSelect');
  if (!sel) return;
  try {
    const res = await api('demand_profiles', {});
    if (!res || !res.success) {
      showToast((res && res.error) || '加载需求档案失败', 'error');
      return;
    }
    window._crDemandProfilesLoaded = true;
    const prevVal = sel.value;
    window._crDemandProfiles = Array.isArray(res.items) ? res.items : [];
    if (!window._crDemandProfiles.length) {
      safeSetHTML(sel, '<option value="">暂无可用的未成交需求档案（请去 AR 新建）</option>');
      crDemandRenderBrief();
      return;
    }
    const opts = window._crDemandProfiles.map(item => {
      const b = item.brief || {};
      const pubTag = item.published_before ? '已发过' : '未发过';
      const label = `${item.ylh_id} · ${b.region || '地区待补'} · ${b.area || '面积待补'} · ${b.usage || '用途待补'} · ${item.created_at || '未知日期'} · ${pubTag}`;
      return `<option value="${escapeHtml(item.ylh_id)}">${escapeHtml(label)}</option>`;
    }).join('');
    safeSetHTML(sel, opts);
    if (prevVal && window._crDemandProfiles.some(x => x.ylh_id === prevVal)) {
      sel.value = prevVal;
    }
    crDemandRenderBrief();
  } catch (e) {
    showToast('加载需求档案异常：' + (e.message || e), 'error');
  }
}
window.crDemandLoadProfiles = crDemandLoadProfiles;

function crDemandRenderBrief() {
  const card = document.getElementById('crDemandBriefCard');
  if (!card) return;
  const profile = _crDemandCurrentProfile();
  window._crDemandPreviews = {};
  const grid = document.getElementById('crDemandPreviewGrid');
  if (grid) {
    safeSetHTML(grid, '<div style="padding:16px; border-radius:10px; background:#f8fafc; border:1px dashed #cbd5e1; color:#64748b; font-size:12px; text-align:center; grid-column:1/-1">已切换档案，请点击「✍️ 生成两号文案」。</div>');
  }
  if (!profile) {
    safeSetHTML(card, '<div style="font-size:12px; color:#64748b">请先在上方选择一条需求档案，将展示只读需求摘要（不包含客户姓名与电话）。</div>');
    crDemandSyncStartBtn();
    return;
  }
  const b = profile.brief || {};
  const rows = [
    { label: '地区', val: b.region },
    { label: '面积', val: b.area },
    { label: '用途', val: b.usage },
    { label: '种植方向', val: b.crop },
    { label: '海拔', val: b.altitude },
    { label: '设施', val: b.facilities },
    { label: '水源', val: b.water },
    { label: '道路', val: b.road },
    { label: '求租/求购', val: b.method },
  ];
  const missing = rows.filter(r => !String(r.val || '').trim()).map(r => r.label);
  const cells = rows.map(r => {
    const val = String(r.val || '').trim();
    const isMiss = !val;
    const bg = isMiss ? '#fef9c3' : '#ffffff';
    const border = isMiss ? '#facc15' : '#e2e8f0';
    const valColor = isMiss ? '#a16207' : '#0f172a';
    return `
      <div style="padding:8px 10px; border-radius:8px; background:${bg}; border:1px solid ${border}">
        <div style="font-size:11px; color:#64748b; font-weight:700">${escapeHtml(r.label)}</div>
        <div style="font-size:12px; color:${valColor}; font-weight:700; margin-top:2px; word-break:break-word">${escapeHtml(val || '缺失（待补全）')}</div>
      </div>
    `;
  }).join('');
  const warnBar = missing.length
    ? `<div style="margin-top:10px; padding:8px 12px; border-radius:8px; background:#fef9c3; border:1px solid #facc15; display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap">
         <span style="font-size:12px; color:#854d0e; font-weight:700">⚠️ 缺项提醒（${escapeHtml(missing.join('、'))}）：建议去 AR 补全后再发</span>
         <button type="button" class="btn btn-secondary" onclick="if(typeof switchTab==='function'){switchTab('resource-management');}else if(typeof switchSubTab==='function'){switchSubTab('resource-commodity','resource-management');}" style="height:28px; padding:0 10px; font-size:11px; background:#ffffff; color:#854d0e; border:1px solid #eab308; font-weight:700; border-radius:6px; cursor:pointer">去 AR 补全后再发 ↗</button>
       </div>`
    : '';
  safeSetHTML(card, `
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; flex-wrap:wrap; gap:6px">
      <div style="font-size:13px; font-weight:800; color:#0e7490">📋 2. 需求摘要卡（只读 · ${escapeHtml(profile.ylh_id)}）</div>
      <span style="font-size:11px; color:#475569; font-weight:600">🔒 已隐去客户姓名与联系方式 · ${profile.published_before ? '既往已发过' : '尚未发过'}</span>
    </div>
    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:8px">${cells}</div>
    ${warnBar}
  `);
  crDemandSyncStartBtn();
}
window.crDemandRenderBrief = crDemandRenderBrief;

function _crDemandRenderPreviewCards() {
  const grid = document.getElementById('crDemandPreviewGrid');
  if (!grid) return;
  const selectedKeys = _crDemandSelectedAccounts();
  const previews = window._crDemandPreviews || {};
  const visibleKeys = selectedKeys.filter(k => previews[k]);
  if (!visibleKeys.length) {
    safeSetHTML(grid, '<div style="padding:16px; border-radius:10px; background:#f8fafc; border:1px dashed #cbd5e1; color:#64748b; font-size:12px; text-align:center; grid-column:1/-1">点击上方「✍️ 生成两号文案」，将在此生成可编辑标题与口播卡片。</div>');
    crDemandSyncStartBtn();
    return;
  }
  const labels = {
    douyin_1: '🎵 抖音 1 号（评论区/私信引导）',
    wechat_1: '🟧 视频号 1 号（转发+私信引导）',
  };
  const cardsHtml = visibleKeys.map(k => {
    const item = previews[k];
    const checks = Array.isArray(item.checks) ? item.checks : [];
    const copyLen = String(item.copywriting || '').trim().length;
    const checkHtml = checks.length
      ? `<div style="color:#dc2626; font-size:11px; font-weight:700; line-height:1.5">${checks.map(x => `❌ ${escapeHtml(x)}`).join('<br>')}</div>`
      : `<div style="color:#047857; font-size:11px; font-weight:700">✅ 检查通过（口播 ${copyLen} 字）</div>`;
    return `
      <div style="background:#ffffff; border:1px solid ${checks.length ? '#fca5a5' : '#67e8f9'}; border-radius:10px; padding:12px; box-shadow:0 2px 6px rgba(0,0,0,.04)">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px">
          <span style="font-size:13px; font-weight:800; color:#0e7490">${escapeHtml(labels[k] || k)}</span>
          <span id="crDemandLen_${escapeHtml(k)}" style="font-size:11px; color:#475569; font-weight:700">${copyLen} 字</span>
        </div>
        <div style="font-size:11px; font-weight:700; color:#334155; margin-bottom:4px">标题（≤ 30 字，无【实勘档案】前缀）：</div>
        <input type="text" id="crDemandTitle_${escapeHtml(k)}" value="${escapeHtml(item.title || '')}" oninput="crDemandOnEdit('${escapeHtml(k)}')" style="width:100%; height:34px; font-size:12px; font-weight:700; padding:0 10px; border-radius:6px; border:1px solid #cbd5e1; background:#f8fafc; color:#0f172a; margin-bottom:8px; box-sizing:border-box">
        <div style="font-size:11px; font-weight:700; color:#334155; margin-bottom:4px">口播文案（80–260 字，可直接修改）：</div>
        <textarea id="crDemandCopy_${escapeHtml(k)}" rows="5" oninput="crDemandOnEdit('${escapeHtml(k)}')" style="width:100%; font-size:12px; line-height:1.6; padding:8px 10px; border-radius:6px; border:1px solid #cbd5e1; background:#f8fafc; color:#0f172a; resize:vertical; box-sizing:border-box">${escapeHtml(item.copywriting || '')}</textarea>
        <div style="margin-top:6px; font-size:11px; color:#0e7490; font-weight:600; word-break:break-word">🏷️ 匹配话题（≤ 5个）：${escapeHtml(item.topic || '#找地对接 #土地流转 #农业需求 #三农 #芋灵辉')}</div>
        <div id="crDemandCheck_${escapeHtml(k)}" style="margin-top:8px; padding:8px 10px; border-radius:6px; background:${checks.length ? '#fef2f2' : '#f0fdf4'}; border:1px solid ${checks.length ? '#fecaca' : '#bbf7d0'}">
          ${checkHtml}
        </div>
      </div>
    `;
  }).join('');
  safeSetHTML(grid, cardsHtml);
  crDemandSyncStartBtn();
}

function crDemandOnAccountToggle() {
  _crDemandRenderPreviewCards();
  crDemandSyncStartBtn();
}
window.crDemandOnAccountToggle = crDemandOnAccountToggle;

async function crDemandPreview() {
  const profile = _crDemandCurrentProfile();
  if (!profile) {
    showToast('请先选择一条需求档案', 'error');
    return;
  }
  const keys = _crDemandSelectedAccounts();
  if (!keys.length) {
    showToast('请至少勾选一个发布账号', 'error');
    return;
  }
  const btn = document.getElementById('crDemandPreviewBtn');
  if (btn) { btn.disabled = true; btn.textContent = '生成中…'; }
  try {
    const res = await api('demand_video_preview', {
      ylh_id: profile.ylh_id,
      account_keys: keys,
    });
    if (!res || !res.success) {
      showToast((res && res.error) || '生成文案预览失败', 'error');
      return;
    }
    window._crDemandPreviews = res.previews || {};
    _crDemandRenderPreviewCards();
    showToast('两号文案预览已生成，可直接修改', 'success');
  } catch (e) {
    showToast('生成文案预览异常：' + (e.message || e), 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '✍️ 生成两号文案'; }
  }
}
window.crDemandPreview = crDemandPreview;

function crDemandOnEdit(accountKey) {
  const titleEl = document.getElementById(`crDemandTitle_${accountKey}`);
  const copyEl = document.getElementById(`crDemandCopy_${accountKey}`);
  const lenEl = document.getElementById(`crDemandLen_${accountKey}`);
  const checkEl = document.getElementById(`crDemandCheck_${accountKey}`);
  if (!titleEl || !copyEl) return;
  const titleVal = titleEl.value;
  const copyVal = copyEl.value;
  const profile = _crDemandCurrentProfile();
  const issues = _crDemandLightCheck(profile, titleVal, copyVal, accountKey);
  if (!window._crDemandPreviews) window._crDemandPreviews = {};
  window._crDemandPreviews[accountKey] = {
    ...(window._crDemandPreviews[accountKey] || {}),
    account_key: accountKey,
    title: titleVal,
    copywriting: copyVal,
    checks: issues,
    passed: issues.length === 0,
  };
  const copyLen = copyVal.trim().length;
  if (lenEl) lenEl.textContent = `${copyLen} 字`;
  if (checkEl) {
    checkEl.style.background = issues.length ? '#fef2f2' : '#f0fdf4';
    checkEl.style.borderColor = issues.length ? '#fecaca' : '#bbf7d0';
    safeSetHTML(
      checkEl,
      issues.length
        ? `<div style="color:#dc2626; font-size:11px; font-weight:700; line-height:1.5">${issues.map(x => `❌ ${escapeHtml(x)}`).join('<br>')}</div>`
        : `<div style="color:#047857; font-size:11px; font-weight:700">✅ 检查通过（口播 ${copyLen} 字）</div>`,
    );
  }
  crDemandSyncStartBtn();
}
window.crDemandOnEdit = crDemandOnEdit;

async function crDemandStart() {
  const profile = _crDemandCurrentProfile();
  if (!profile) {
    showToast('请先选择一条需求档案', 'error');
    return;
  }
  const keys = _crDemandSelectedAccounts();
  if (!keys.length) {
    showToast('请至少勾选一个发布账号', 'error');
    return;
  }
  const customCopy = {};
  for (const k of keys) {
    const p = (window._crDemandPreviews || {})[k];
    if (!p) {
      showToast('请先生成两号文案预览', 'error');
      return;
    }
    if ((p.checks || []).length) {
      showToast(`${k} 检查未通过，请修改后再制作`, 'error');
      return;
    }
    customCopy[k] = {
      title: p.title,
      copywriting: p.copywriting,
      topic: p.topic || '',  // 留空由服务端按需求专用规则生成话题
    };
  }
  const btn = document.getElementById('crDemandStartBtn');
  if (btn) { btn.disabled = true; btn.textContent = '启动中…'; }
  try {
    const res = await api('demand_video_start', {
      ylh_id: profile.ylh_id,
      account_keys: keys,
      custom_copy: customCopy,
    });
    if (!res || !res.success) {
      showToast((res && res.error) || '启动需求视频制作失败', 'error');
      if (res && res.checks) {
        Object.keys(res.checks).forEach(k => {
          if (window._crDemandPreviews && window._crDemandPreviews[k]) {
            window._crDemandPreviews[k].checks = res.checks[k] || [];
          }
        });
        _crDemandRenderPreviewCards();
      }
      return;
    }
    showToast('已启动需求视频制作，可在下方查看精简进度', 'success');
    await crDemandPoll();
  } catch (e) {
    showToast('启动制作异常：' + (e.message || e), 'error');
  } finally {
    if (btn) btn.textContent = '🎬 制作需求视频';
    crDemandSyncStartBtn();
  }
}
window.crDemandStart = crDemandStart;

function crDemandOpenLogs() {
  if (typeof crSwitchModule === 'function') crSwitchModule('loop');
  const live = document.getElementById('crLoopLiveLog');
  if (live) {
    live.style.display = 'block';
    setTimeout(() => { live.scrollIntoView({ behavior: 'smooth' }); }, 150);
  }
}
window.crDemandOpenLogs = crDemandOpenLogs;

async function crDemandPoll(existingStatus) {
  try {
    const status = existingStatus || await api('content_loop_status', {});
    if (!status || !status.state) return;
    const st = status.state || {};
    const activeStatuses = new Set(['planning', 'generating', 'composing', 'awaiting_publish', 'publishing']);
    const isActive = activeStatuses.has(String(st.status || ''));
    const isDemand = String(st.lane || '') === 'demand';
    // 只要板块一或本轮有运行中的任务，都阻止并发启动；若是板块一在跑，明确显示「板块一正在出片，结束后再做」
    window._crDemandLoopActive = isActive;
    crDemandSyncStartBtn();
    const hint = document.getElementById('crDemandLockHint');
    if (hint && isActive) {
      hint.style.color = '#b45309';
      hint.textContent = isDemand ? '当前路径 C 需求视频正在制作中，请稍候…' : '板块一正在出片，结束后再做';
    }

    const progWrap = document.getElementById('crDemandProgressWrap');
    const progBar = document.getElementById('crDemandProgressBar');
    const progText = document.getElementById('crDemandProgressText');
    const badge = document.getElementById('crDemandStatusBadge');
    const resWrap = document.getElementById('crDemandResultsWrap');
    const resList = document.getElementById('crDemandResultsList');

    if (isDemand && progWrap) {
      progWrap.style.display = 'block';
      const cp = st.execution_checkpoint || {};
      const pct = Math.max(5, Math.min(100, Number(cp.progress || (st.status === 'completed' ? 100 : 15))));
      if (progBar) progBar.style.width = `${pct}%`;
      if (progText) progText.textContent = st.message || cp.detail || '处理中…';
      if (badge) badge.textContent = `${cp.stage_label || st.status || '运行中'} (${pct}%)`;
      const demandConfirmBtn = document.getElementById('crDemandGoAiConfirmBtn');
      if (demandConfirmBtn) {
        demandConfirmBtn.style.display = st.status === 'awaiting_ai_media_confirmation' ? 'inline-flex' : 'none';
      }

      const accounts = Array.isArray(st.accounts) ? st.accounts : [];
      if (resWrap && resList && accounts.length) {
        const doneLike = accounts.some(a => ['awaiting_publish', 'published', 'quality_blocked', 'failed'].includes(String(a.status || '')));
        if (doneLike || st.status === 'completed' || st.status === 'partial_completed' || st.status === 'awaiting_publish') {
          resWrap.style.display = 'block';
          const html = accounts.map(a => `
            <div style="padding:10px 12px; border-radius:8px; background:#f8fafc; border:1px solid #cbd5e1">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:6px">
                <span style="font-size:12px; font-weight:800; color:#0e7490">${escapeHtml(a.account_name || a.account_key || '')}</span>
                <span style="font-size:11px; font-weight:700; color:#047857">${escapeHtml(a.status_text || a.status || '')}</span>
              </div>
              <div style="font-size:12px; font-weight:700; color:#0f172a; margin-top:5px">${escapeHtml(a.title || '')}</div>
            </div>
          `).join('');
          safeSetHTML(resList, html);
        } else {
          resWrap.style.display = 'none';
        }
      }
    }
  } catch (_) {}
}
window.crDemandPoll = crDemandPoll;


