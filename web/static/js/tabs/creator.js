// creator.js - 短视频运营助手交互逻辑（P0 安全闭环版）

// 选中状态持久化：localStorage 优先 + URL hash 兜底
const _CREATOR_SELECTION_KEY = 'agri_studio_creator_selection_v1';
function _loadCreatorSelection() {
  try {
    // 优先 URL hash (#creator=douyin/2)
    const hash = window.location.hash || '';
    const m = hash.match(/#creator=([a-z]+)\/(\d+)/i);
    if (m && ['douyin', 'wechat'].includes(m[1]) && ['1', '2', '3'].includes(m[2])) {
      return { platform: m[1], accountId: m[2] };
    }
    // fallback localStorage
    const raw = localStorage.getItem(_CREATOR_SELECTION_KEY);
    if (raw) {
      const obj = JSON.parse(raw);
      if (obj && ['douyin', 'wechat'].includes(obj.platform) && ['1', '2', '3'].includes(obj.accountId)) {
        return { platform: obj.platform, accountId: obj.accountId };
      }
    }
  } catch (e) {
    /* ignore */
  }
  return { platform: 'douyin', accountId: '1' };
}
function _saveCreatorSelection(platform, accountId) {
  try {
    localStorage.setItem(_CREATOR_SELECTION_KEY, JSON.stringify({ platform, accountId }));
    // 同步 URL hash（不刷新页面）
    if (history && history.replaceState) {
      history.replaceState(null, '', `#creator=${platform}/${accountId}`);
    }
  } catch (e) {
    /* ignore */
  }
}

let creatorData = null;
const _initSelection = _loadCreatorSelection();
let currentPlatform = _initSelection.platform;
let currentAccountId = _initSelection.accountId;
let currentOverviewTime = 'yesterday';
let currentTableType = 'video';
let creatorStatusInterval = null;
let creatorLogsInterval = null;
let currentCreatorJobId = '';

function creatorEscapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function creatorText(value, fallback = '-') {
  const s = String(value ?? '').trim();
  return s || fallback;
}

async function creatorApi(action, data = {}) {
  const res = await fetch('/api', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Agri-Studio-Token': getStudioWriteToken?.() || '' },
    body: JSON.stringify({ action, _token: getStudioWriteToken?.() || '', ...data })
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return await res.json();
}

function creatorSetText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function creatorClear(el) {
  if (el) el.replaceChildren();
}

function creatorEmptyMessage(text) {
  const div = document.createElement('div');
  div.style.cssText = 'text-align:center;color:var(--dim);padding:25px;font-size:13px;';
  div.textContent = text;
  return div;
}

async function initCreatorTab() {
  console.log('[CreatorTab] Initializing P0 hardened...');
  await loadCreatorData();
  await checkCreatorStatus();
  if (typeof matrixLoadState === 'function') {
    try { await matrixLoadState(); } catch (e) { console.warn('matrixLoadState', e); }
  }
}

async function loadCreatorData() {
  try {
    const data = await creatorApi('creator_get_data');
    if (data.success) {
      creatorData = data;
      currentCreatorJobId = data.job_status?.job_id || currentCreatorJobId || '';
      const btnExcel = document.getElementById('btn-open-excel');
      if (btnExcel) btnExcel.disabled = !data.excel_exists;
      creatorRenderHealthSummary();
      creatorRenderPushMechanism();
      creatorRenderActionPlan();
      creatorRenderEvolutionPanel();
      renderAccountList();
      renderCurrentAccount();
      notifyCreatorAccountChange();
    } else {
      showToast?.(`加载数据失败: ${data.error || '未知错误'}`, 'error');
      console.error('加载数据失败', data.error);
    }
  } catch (e) {
    showToast?.(`加载数据出错: ${e.message}`, 'error');
    console.error('加载数据出错', e);
  }
}

async function checkCreatorStatus() {
  try {
    const data = await creatorApi('creator_get_status');
    if (data.success) {
      currentCreatorJobId = data.job?.job_id || currentCreatorJobId || '';
      updateRunStatus(Boolean(data.running), data.job || {});
    }
  } catch (e) {
    console.error('查询采集状态出错', e);
  }
}

function updateRunStatus(running, job = {}) {
  const statusDiv = document.getElementById('creator-run-status');
  const statusText = document.getElementById('creator-status-text');
  const spinnerAll = document.getElementById('scrape-all-spinner');
  const btnAll = document.getElementById('btn-sync-all');
  const btnSingle = document.getElementById('btn-scrape-current');
  const btnStop = document.getElementById('btn-stop-sync');

  if (running) {
    if (statusDiv) statusDiv.style.display = 'flex';
    if (spinnerAll) spinnerAll.style.display = 'inline-block';
    if (statusText) statusText.textContent = `正在执行：${job.type || 'creator'} · ${job.progress || ''} · ${job.job_id || ''}`;
    if (btnAll) btnAll.disabled = true;
    if (btnSingle) btnSingle.disabled = true;
    if (btnStop) btnStop.style.display = 'inline-flex';
    startPolling();
  } else {
    if (statusDiv) statusDiv.style.display = 'none';
    if (spinnerAll) spinnerAll.style.display = 'none';
    if (btnAll) btnAll.disabled = false;
    if (btnSingle) btnSingle.disabled = false;
    if (btnStop) btnStop.style.display = 'none';
    stopPolling();
  }
}

function startPolling() {
  if (!creatorStatusInterval) creatorStatusInterval = setInterval(checkCreatorStatus, 2500);
  if (!creatorLogsInterval) creatorLogsInterval = setInterval(pollCreatorLogs, 1800);
}

function stopPolling() {
  if (creatorStatusInterval) {
    clearInterval(creatorStatusInterval);
    creatorStatusInterval = null;
  }
  if (creatorLogsInterval) {
    clearInterval(creatorLogsInterval);
    creatorLogsInterval = null;
    loadCreatorData();
  }
}

function creatorRenderLogLine(line) {
  const logLine = document.createElement('div');
  logLine.className = 'log-line';
  const timeSpan = document.createElement('span');
  timeSpan.className = 'time';
  timeSpan.textContent = new Date().toLocaleTimeString();
  const msgSpan = document.createElement('span');
  let typeClass = '';
  if (line.includes('❌') || /error|failed|traceback/i.test(line)) typeClass = 'err';
  else if (line.includes('✅') || line.includes('🎉') || line.includes('成功')) typeClass = 'hl';
  else if (line.includes('🚀') || line.includes('👉') || line.includes('⏳')) typeClass = 'info';
  msgSpan.className = `msg ${typeClass}`;
  msgSpan.textContent = line;
  logLine.append(timeSpan, msgSpan);
  return logLine;
}

async function pollCreatorLogs() {
  try {
    const data = await creatorApi('creator_get_logs', currentCreatorJobId ? { job_id: currentCreatorJobId } : {});
    if (data.success) {
      const logBox = document.getElementById('creator-log-box');
      if (logBox && data.logs) {
        creatorClear(logBox);
        data.logs.split('\n').filter(l => l.trim()).forEach(line => logBox.appendChild(creatorRenderLogLine(line)));
        logBox.scrollTop = logBox.scrollHeight;
      }
      if (data.job?.job_id) currentCreatorJobId = data.job.job_id;
    }
  } catch (e) {
    console.error('轮询日志出错', e);
  }
}

function creatorRiskLabel(risk) {
  if (risk === 'high') return { text: '高风险', cls: 'error' };
  if (risk === 'medium') return { text: '需关注', cls: 'warning' };
  return { text: '正常', cls: 'success' };
}

function creatorRenderHealthSummary() {
  const box = document.getElementById('creator-health-summary');
  if (!box || !creatorData) return;
  creatorClear(box);
  const summary = creatorData.health_summary || {};
  const cards = [
    ['矩阵账号', summary.total_accounts ?? 0, '全部纳管账号'],
    ['健康账号', summary.healthy_accounts ?? 0, '可正常运营'],
    ['数据过期', summary.stale_accounts ?? 0, '需立即重同步'],
    ['风险账号', summary.risk_accounts ?? 0, '需人工关注'],
    ['登录关注', summary.login_attention_accounts ?? 0, '需检查登录态']
  ];
  cards.forEach(([title, value, desc]) => {
    const card = document.createElement('div');
    card.style.cssText = 'background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:12px;min-height:76px;';
    safeSetHTML(card, `<div style="font-size:11px;color:var(--dim);">${creatorEscapeHtml(title)}</div><div style="font-size:24px;font-weight:800;color:var(--accent2);margin:4px 0;">${creatorEscapeHtml(value)}</div><div style="font-size:11px;color:var(--dim);">${creatorEscapeHtml(desc)}</div>`);
    box.appendChild(card);
  });
  const action = document.createElement('div');
  action.style.cssText = 'grid-column:1/-1;color:var(--warn);font-size:12px;padding:8px 2px;';
  action.textContent = `作战提示：${summary.next_action || '按账号健康度执行同步与复盘。'}`;
  box.appendChild(action);
}

function _creatorBaseAccountAction(item, fallback = '查看账号') {
  const btn = document.createElement('button');
  btn.className = 'btn btn-secondary btn-small';
  btn.style.cssText = 'font-size:11px;padding:5px 8px;align-self:flex-start;';
  btn.textContent = item.cta || fallback;
  btn.onclick = () => {
    if (item.button_action === 'sync_account') {
      selectCreatorAccount(item.platform, item.account_id);
      creatorScrapeCurrent();
    } else if (item.button_action === 'inspect_login') {
      selectCreatorAccount(item.platform, item.account_id);
      document.getElementById('creator-account-health-panel')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      showToast?.('请复核登录态、权限、DOM/iframe 与作品表采集结果', 'warning');
    } else if (item.button_action === 'content_plan') {
      document.getElementById('creator-report-content')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } else if (item.button_action === 'publish_review') {
      goMatrixSub?.('ai-fast-mix') || switchTab?.('ai-fast-mix');
    } else {
      selectCreatorAccount(item.platform, item.account_id);
      renderCurrentAccount();
    }
  };
  return btn;
}

function _creatorMakeActionCard(item) {
  const card = document.createElement('div');
  card.style.cssText = 'background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:12px;display:flex;flex-direction:column;gap:8px;min-height:142px;';
  const priority = document.createElement('div');
  const tone = item.priority === 'P0' ? 'var(--danger, #f87171)' : item.priority === 'P1' ? 'var(--warn)' : 'var(--accent2)';
  priority.style.cssText = `font-size:11px;color:${tone};font-weight:800;`;
  priority.textContent = `${item.priority || 'P1'} · ${item.action_type || '动作'}`;
  const title = document.createElement('div');
  title.style.cssText = 'font-size:13px;font-weight:700;color:var(--text);';
  title.textContent = item.account_name || item.account_key || '-';
  const reason = document.createElement('div');
  reason.style.cssText = 'font-size:12px;color:var(--dim);line-height:1.6;flex:1;';
  reason.textContent = item.reason || '-';
  card.append(priority, title, reason, _creatorBaseAccountAction(item));
  return card;
}

function _creatorMakeStage(title, subtitle, items, footerText) {
  const wrap = document.createElement('div');
  wrap.style.cssText = 'border:1px solid var(--border);border-radius:12px;padding:12px;background:rgba(255,255,255,0.02);';
  const head = document.createElement('div');
  head.style.cssText = 'display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap;margin-bottom:10px;';
  const h = document.createElement('div');
  safeSetHTML(h, `<div style="font-size:13px;font-weight:800;color:var(--text);">${creatorEscapeHtml(title)}</div><div style="font-size:11px;color:var(--dim);margin-top:4px;">${creatorEscapeHtml(subtitle || '')}</div>`);
  head.appendChild(h);
  wrap.appendChild(head);
  const grid = document.createElement('div');
  grid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;';
  (items || []).forEach(node => grid.appendChild(node));
  wrap.appendChild(grid);
  if (footerText) {
    const foot = document.createElement('div');
    foot.style.cssText = 'font-size:11px;color:var(--dim);margin-top:10px;line-height:1.7;';
    foot.textContent = footerText;
    wrap.appendChild(foot);
  }
  return wrap;
}

function _creatorActionButton(label, onClick, primary = false) {
  const btn = document.createElement('button');
  btn.className = primary ? 'btn btn-primary btn-small' : 'btn btn-secondary btn-small';
  btn.style.cssText = 'font-size:11px;padding:6px 9px;text-align:left;justify-content:flex-start;';
  btn.textContent = label;
  btn.onclick = onClick;
  return btn;
}

function creatorRenderActionPlan() {
  const box = document.getElementById('creator-action-plan');
  if (!box || !creatorData) return;
  creatorClear(box);
  const plan = creatorData.action_plan || {};
  const summary = creatorData.health_summary || {};
  const actions = plan.immediate_actions || [];
  const staleCount = Number(summary.stale_accounts || 0);
  const riskCount = Number(summary.risk_accounts || 0);

  const command = document.createElement('div');
  command.style.cssText = 'display:flex;justify-content:space-between;gap:10px;align-items:center;flex-wrap:wrap;background:rgba(251,191,36,0.08);border:1px solid rgba(251,191,36,0.22);border-radius:10px;padding:10px 12px;';
  safeSetHTML(command, `<div style="font-size:12px;line-height:1.7;color:var(--text);"><b>今日口令：</b>${creatorEscapeHtml(plan.today_command || '先修数据可信，再做内容生产。')}<br><span style="color:var(--dim);">红色账号 ${riskCount} 个 · 数据过期 ${staleCount} 个 · 健康账号 ${summary.healthy_accounts ?? 0} 个</span></div>`);
  command.appendChild(_creatorActionButton('🔄 一键重同步红色账号', creatorScrapeAll, true));
  box.appendChild(command);

  const syncCards = actions.filter(a => ['sync_account', 'inspect_login'].includes(a.button_action)).slice(0, 6).map(_creatorMakeActionCard);
  box.appendChild(_creatorMakeStage(
    '1）账号重同步队列',
    '恢复数据可信度；stale_red 禁止作为今日运营依据。',
    syncCards.length ? syncCards : [_creatorActionButton('✅ 暂无红色账号，进入选题生产', () => showToast?.('账号健康，可进入选题与发布排期', 'success'))],
    '检查项：登录态、权限、平台 DOM/iframe、作品表现表、最新采集时间。'
  ));

  const contentButtons = [
    _creatorActionButton('🔥 去热点采集：生成爆款选题', () => switchTab?.('hotspot-collection'), true),
    _creatorActionButton('🌾 去农技工作流：生成脚本分镜', () => switchTab?.('agri-tech')),
    _creatorActionButton('🧭 查看账号方向建议', () => document.getElementById('creator-report-content')?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
  ];
  box.appendChild(_creatorMakeStage(
    '2）爆款选题与内容生产',
    '把账号画像、热点池、产业资源合成今日脚本。',
    contentButtons,
    '优先题材：土地流转避坑 / 农业补贴拆解 / 种植技术合集 / 真实资源案例。'
  ));

  const publishButtons = [
    _creatorActionButton('去 ④ 成片发布', () => goMatrixSub?.('ai-fast-mix') || switchTab?.('ai-fast-mix'), true),
    _creatorActionButton('📅 生成同题3平台变体', () => showToast?.('建议：抖音强钩子版 / 视频号信任讲解版 / 备用案例版', 'info')),
    _creatorActionButton('📊 打开 Excel 报表', creatorOpenExcel)
  ];
  box.appendChild(_creatorMakeStage(
    '3）矩阵发布排期',
    '同一选题拆多版本，按账号健康度分发。',
    publishButtons,
    '发布前校验：标题、封面、标签、本地化关键词、敏感素材隔离。'
  ));

  const reviewButtons = [
    _creatorActionButton('⏱ 2小时复盘：封面/开头', () => showToast?.('2小时看播放启动、封面点击、前3秒留存', 'info')),
    _creatorActionButton('📈 24小时复盘：互动/涨粉', () => showToast?.('24小时看完播、点赞、评论、分享、主页访问', 'info')),
    _creatorActionButton('♻️ 72小时复盘：复刻/下架', () => showToast?.('72小时决定复刻爆款结构或下架低效方向', 'info'))
  ];
  box.appendChild(_creatorMakeStage(
    '4）发布后复盘回写',
    '复盘结论回写账号方向，驱动下一轮选题。',
    reviewButtons,
    '高分享→复制结构；高访问低私信→改引流；高播放低完播→改前3秒；高评论→做下一期。'
  ));
}

function creatorFormatDate(value) {
  if (!value) return '-';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value).slice(0, 19).replace('T', ' ');
  const pad = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function creatorRenderPushMechanism() {
  const box = document.getElementById('creator-push-mechanism-panel');
  if (!creatorData) return;
  const mechanism = creatorData.push_mechanism || {};
  const sources = mechanism.sources || [];
  const channelGroups = mechanism.channel_groups || [];

  // 同步更新顶部黄金位「推荐算法与规范·主动指导闭环」实时横幅
  const topUpdatedEl = document.getElementById('assist-algo-updated-at');
  if (topUpdatedEl) {
    topUpdatedEl.textContent = `最新基线：${creatorFormatDate(mechanism.updated_at)}（距今 ${mechanism.age_days ?? 0} 天 / ${mechanism.refresh_days || 15} 天周期自动更新）`;
  }
  const topFormulaEl = document.getElementById('assist-algo-formula-bar');
  if (topFormulaEl) {
    const dyM = ((mechanism.douyin || {}).key_metrics || []).slice(0, 5).join(' > ') || '收藏率 > 复访/复看率 > 铁粉深度互动 > 长停留 > 前3/5s留存';
    const wxM = ((mechanism.wechat || {}).key_metrics || []).slice(0, 5).join(' > ') || '熟人真实互动 > 整体停留 > 复看率 > 收藏率 > 搜索关键词匹配';
    safeSetHTML(topFormulaEl, `🎵 <b>抖音加权链：</b>${dyM} ｜ 💚 <b>视频号双引擎：</b>${wxM}`);
  }

  if (!box) return;
  creatorClear(box);

  const summary = document.createElement('div');
  summary.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;';
  summary.appendChild(_creatorInfoCard('抓取周期', `${mechanism.refresh_days || 15} 天`, mechanism.refresh_due ? '已到期，页面已触发后台刷新' : '当前机制情报仍在有效期内'));
  summary.appendChild(_creatorInfoCard('最近更新', creatorFormatDate(mechanism.updated_at), `距今 ${mechanism.age_days ?? '-'} 天 · ${mechanism.refresh_status || '-'}`));
  summary.appendChild(_creatorInfoCard('下次抓取', creatorFormatDate(mechanism.next_refresh_at), mechanism.refreshing ? '正在后台抓取最新机制' : `状态文件：${mechanism.store_path || '-'}`));
  box.appendChild(summary);

  // 渲染实装消费闭环状态条（6大核心闭环）
  const appStatus = creatorData.application_status || {};
  const modules = appStatus.integrated_modules || [
    { name: '1. 运营助手·账号流量急诊与算法处方', status: 'active', description: '结合抖音7天赛马漏斗与视频号社交+搜一搜双引擎，为每个账号症状开具平台专属算法纠偏处方' },
    { name: '2. 运营助手·选题参谋算法对齐与SEO埋词', status: 'active', description: '每条候选选题自动配齐主攻算法指标(收藏/复看/在看)、搜一搜长尾关键词、推流结构指导与合规红线' },
    { name: '3. 选题队列与六账号自动排产加权', status: 'active', description: '选题入队完整携带算法处方，自动排产按算法对齐度评分择优并分平台下发至生产管线' },
    { name: '4. 今日编排·大模型双轨文案生成与改写', status: 'active', description: '按目标账号所属平台(抖音/视频号)+症状处方+选题算法要求三合一动态注入Prompt' },
    { name: '5. ASR智能口播策划与矩阵发布协同', status: 'active', description: '多视频拆解、标题五维门禁与话题标签严格对齐最新推荐加权指标' },
    { name: '6. 合规治理门禁与2h/24h/72h赛马复盘及晨报', status: 'active', description: '同步网信办与安全中心最新红线，按2h冷启动/24h收藏加热/72h长尾保流执行复盘与08:00晨报指导' }
  ];

  const appBox = document.createElement('div');
  appBox.style.cssText = 'background:rgba(59,130,246,0.08);border:1px solid rgba(59,130,246,0.3);border-radius:10px;padding:12px;margin:10px 0;';
  const appHead = document.createElement('div');
  appHead.style.cssText = 'font-size:13px;font-weight:bold;color:#60a5fa;display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;';
  safeSetHTML(appHead, '<span>⚡ 算法推流规范·下游生产实装消费状态（全链路已接入生效）</span><span style="font-size:11px;background:#22c55e;color:#fff;padding:2px 8px;border-radius:12px;">100% 生产驱动中</span>');
  appBox.appendChild(appHead);

  const modGrid = document.createElement('div');
  modGrid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:8px;';
  modules.forEach(m => {
    const item = document.createElement('div');
    item.style.cssText = 'background:rgba(0,0,0,0.25);border:1px solid rgba(255,255,255,0.08);border-radius:6px;padding:8px 10px;';
    safeSetHTML(item, `<div style="font-size:12px;font-weight:bold;color:#f8fafc;display:flex;align-items:center;gap:6px;"><span style="color:#22c55e;">●</span>${m.name}</div><div style="font-size:11px;color:var(--dim);margin-top:4px;">${m.description}</div>`);
    modGrid.appendChild(item);
  });
  appBox.appendChild(modGrid);
  box.appendChild(appBox);

  const mechanismGrid = document.createElement('div');
  mechanismGrid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px;';
  ['douyin', 'wechat'].forEach(platform => {
    const data = mechanism[platform] || {};
    const card = document.createElement('div');
    card.style.cssText = 'background:var(--card2);border:1px solid rgba(45,212,191,0.22);border-radius:10px;padding:12px;line-height:1.65;';
    const title = document.createElement('div');
    title.style.cssText = 'font-size:13px;font-weight:800;color:var(--text);margin-bottom:6px;';
    title.textContent = data.title || platform;
    const summaryText = document.createElement('div');
    summaryText.style.cssText = 'font-size:12px;color:var(--dim);';
    summaryText.textContent = data.summary || '-';
    const logic = document.createElement('div');
    logic.style.cssText = 'font-size:12px;color:#cbd5e1;margin-top:8px;';
    logic.textContent = `底层逻辑：${(data.core_logic || []).slice(0, 3).join(' / ') || '-'}`;
    const metrics = document.createElement('div');
    metrics.style.cssText = 'font-size:11px;color:var(--accent2);margin-top:8px;';
    metrics.textContent = `核心指标：${(data.key_metrics || []).join('、') || '-'}`;
    const rules = document.createElement('div');
    rules.style.cssText = 'font-size:11px;color:var(--dim);margin-top:8px;';
    rules.textContent = `运营动作：${(data.operating_rules || []).slice(0, 4).join('；') || '-'}`;
    card.append(title, summaryText, logic, metrics, rules);
    mechanismGrid.appendChild(card);
  });
  box.appendChild(mechanismGrid);

  const common = document.createElement('div');
  common.style.cssText = 'background:rgba(251,191,36,0.07);border:1px solid rgba(251,191,36,0.24);border-radius:10px;padding:12px;font-size:12px;line-height:1.7;color:#f8fafc;';
  common.textContent = `通用要点：${(mechanism.common_rules || []).join('；') || '-'}`;
  box.appendChild(common);

  const groupGrid = document.createElement('div');
  groupGrid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px;';
  channelGroups.forEach(group => {
    const card = document.createElement('div');
    card.style.cssText = 'background:rgba(255,255,255,0.035);border:1px solid var(--border);border-radius:10px;padding:12px;line-height:1.55;';
    const title = document.createElement('div');
    title.style.cssText = 'font-size:13px;font-weight:800;color:var(--text);margin-bottom:7px;';
    title.textContent = `${group.priority || ''} · ${group.group || '-'}`;
    const list = document.createElement('div');
    list.style.cssText = 'display:flex;flex-direction:column;gap:5px;';
    (group.channels || []).forEach(text => {
      const item = document.createElement('div');
      item.style.cssText = 'font-size:11px;color:#cbd5e1;';
      item.textContent = `• ${text}`;
      list.appendChild(item);
    });
    card.append(title, list);
    groupGrid.appendChild(card);
  });
  if (channelGroups.length) box.appendChild(groupGrid);

  const sourceGrid = document.createElement('div');
  sourceGrid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;';
  sources.forEach(src => {
    const card = document.createElement('div');
    card.style.cssText = `background:var(--card2);border:1px solid ${src.status === 'ok' ? 'rgba(74,222,128,0.24)' : src.status === 'failed' ? 'rgba(248,113,113,0.35)' : 'var(--border)'};border-radius:10px;padding:12px;line-height:1.55;`;
    const title = document.createElement('div');
    title.style.cssText = 'font-size:12px;font-weight:800;color:var(--text);';
    title.textContent = src.title || src.url || '-';
    const meta = document.createElement('div');
    meta.style.cssText = 'font-size:11px;color:var(--dim);margin-top:6px;';
    meta.textContent = `${src.priority || '-'} · ${src.platform || 'both'} · ${src.channel_type || '-'} · ${src.status || '-'} · ${creatorFormatDate(src.checked_at)}`;
    const excerpt = document.createElement('div');
    excerpt.style.cssText = 'font-size:11px;color:#cbd5e1;margin-top:6px;max-height:54px;overflow:hidden;';
    excerpt.textContent = src.error || src.excerpt || src.check_rule || src.url || '';
    card.append(title, meta, excerpt);
    sourceGrid.appendChild(card);
  });
  box.appendChild(sourceGrid);
}

async function creatorRefreshPushMechanism() {
  try {
    const data = await creatorApi('creator_push_mechanism_refresh', { force: true });
    if (data.success) {
      const status = data.refresh_status || data.push_mechanism?.refresh_status || 'ok';
      showToast?.(`最新推流机制抓取完成：${status}`, status === 'ok' ? 'success' : 'warning');
      await loadCreatorData();
    } else {
      showToast?.(`推流机制抓取失败：${data.error || '未知错误'}`, 'error');
    }
  } catch (e) {
    showToast?.(`推流机制抓取失败：${e.message}`, 'error');
  }
}

function _creatorInfoCard(title, value, desc) {
  const card = document.createElement('div');
  card.style.cssText = 'background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:12px;min-height:105px;';
  const t = document.createElement('div');
  t.style.cssText = 'font-size:11px;color:var(--dim);';
  t.textContent = title;
  const v = document.createElement('div');
  v.style.cssText = 'font-size:20px;font-weight:800;color:var(--accent2);margin:5px 0;';
  v.textContent = value;
  const d = document.createElement('div');
  d.style.cssText = 'font-size:11px;color:var(--dim);line-height:1.6;';
  d.textContent = desc || '';
  card.append(t, v, d);
  return card;
}

function creatorRenderEvolutionPanel() {
  const box = document.getElementById('creator-evolution-panel');
  if (!box || !creatorData) return;
  creatorClear(box);
  const learning_summary = creatorData.learning_summary || {};
  const selfHeal = creatorData.self_heal || {};
  const review_optimization = creatorData.review_optimization || {};

  const cards = [
    _creatorInfoCard('学习记录', learning_summary.review_records ?? 0, `学习库：${learning_summary.store_path || '-'}`),
    _creatorInfoCard('已学习题材', (learning_summary.learned_topics || []).length, `模板 ${learning_summary.templates_count ?? 0} 个 · 账号记忆 ${learning_summary.account_memory_count ?? 0} 个`),
    _creatorInfoCard('自愈队列', selfHeal.queued_repairs ?? 0, '过期账号、空表、DOM/登录态异常自动进入修复队列'),
    _creatorInfoCard('复盘记录', review_optimization.records_count ?? 0, '2h/24h/72h 数据回写后驱动下轮选题')
  ];
  box.appendChild(_creatorMakeStage(
    '1）自学习状态',
    '复盘结果持久写入 creator_learning.json，用于题材、账号方向、爆款结构沉淀。',
    cards,
    (learning_summary.learned_topics || []).length ? `当前高分题材：${learning_summary.learned_topics.map(x => x.topic).slice(0, 5).join(' / ')}` : '暂无复盘学习记录；提交一次复盘即可开始沉淀。'
  ));

  const healItems = (selfHeal.repair_queue || []).slice(0, 6).map(item => {
    const div = document.createElement('div');
    div.style.cssText = 'background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:12px;line-height:1.6;';
    safeSetHTML(div, `<div style="font-size:11px;color:var(--warn);font-weight:800;">${creatorEscapeHtml(item.repair_type || 'repair')} · ${creatorEscapeHtml(item.status || 'queued')}</div><div style="font-size:13px;font-weight:700;color:var(--text);">${creatorEscapeHtml(item.account_key || '-')}</div><div style="font-size:12px;color:var(--dim);">${creatorEscapeHtml(item.reason || '')}</div>`);
    return div;
  });
  box.appendChild(_creatorMakeStage(
    '2）自愈队列',
    '系统自动识别 stale_red、空作品表、DOM/iframe/权限异常，先生成预案再执行，避免误伤浏览器。',
    healItems.length ? healItems : [_creatorInfoCard('无待修复项', '0', '当前没有进入自愈队列的账号')],
    '执行策略：默认 dry_run 记录预案；非 dry_run 只释放失效任务锁，不擅自打开/关闭辉哥 Chrome。'
  ));

  const reviewButtons = [
    _creatorActionButton('📝 示例回写 24h 复盘', () => creatorSubmitReviewWriteback(), true),
    _creatorActionButton('🛠️ 执行自愈预案', () => creatorSelfHealExecute(true)),
    _creatorActionButton('🔄 刷新学习状态', () => loadCreatorData())
  ];
  box.appendChild(_creatorMakeStage(
    '3）复盘优化机制',
    '把发布后 2/24/72h 数据写回学习库，自动更新 topic_scores、account_direction_memory、content_structure_templates。',
    reviewButtons,
    (review_optimization.next_review_slots || []).join('；')
  ));
}

async function creatorSelfHealExecute(dryRun = true) {
  try {
    const data = await creatorApi('creator_self_heal_execute', { dry_run: dryRun });
    if (data.success) {
      showToast?.(`自愈预案已记录：${data.planned_count || 0} 项`, 'success');
      await loadCreatorData();
    } else {
      showToast?.(`自愈失败：${data.error || '未知错误'}`, 'error');
    }
  } catch (e) {
    showToast?.(`自愈失败：${e.message}`, 'error');
  }
}

async function creatorSubmitReviewWriteback() {
  // 不再用硬编码假数据；弹窗让用户填真实数字
  const plays = await prompt('📊 24h 复盘 · 请输入真实数据\n\n播放量（必填）:', '');
  if (plays === null) return; // 取消
  const playsNum = parseInt(plays, 10);
  if (!Number.isFinite(playsNum) || playsNum < 0) {
    showToast?.('播放量必须是正整数', 'error');
    return;
  }
  const likes = parseInt((await prompt('点赞数:', '0')) || '0', 10) || 0;
  const comments = parseInt((await prompt('评论数:', '0')) || '0', 10) || 0;
  const shares = parseInt((await prompt('分享数:', '0')) || '0', 10) || 0;
  const follows = parseInt((await prompt('涨粉数（可为负）:', '0')) || '0', 10) || 0;
  const profile_visits = parseInt((await prompt('主页访问数:', '0')) || '0', 10) || 0;
  const topic = (await prompt('本条视频主题（用于回写学习库）:', '土地流转避坑')) || '未命名';
  const stage = (await prompt('复盘阶段（2h/24h/72h）:', '24h')) || '24h';
  if (!['2h', '24h', '72h'].includes(stage)) {
    showToast?.('阶段必须是 2h / 24h / 72h 之一', 'error');
    return;
  }
  try {
    const data = await creatorApi('creator_review_writeback', {
      account_key: `${currentPlatform}_${currentAccountId}`,
      topic,
      stage,
      metrics: { plays: playsNum, likes, comments, shares, follows, profile_visits },
      content_structure: '强钩子开头→真实案例→避坑清单→私信转化',
      decision: 'replicate'
    });
    if (data.success) {
      showToast?.('复盘已回写学习库，题材和结构已沉淀', 'success');
      await loadCreatorData();
    } else {
      showToast?.(`复盘回写失败：${data.error || '未知错误'}`, 'error');
    }
  } catch (e) {
    showToast?.(`复盘回写失败：${e.message}`, 'error');
  }
}

function getAccountName(platform, id) {
  const acc = creatorData?.accounts?.[`${platform}_${id}`];
  return acc?.account_info?.username || (platform === 'douyin' ? `抖音账号 ${id}` : `视频号 ${id}`);
}

window.getCurrentCreatorSelection = function () {
  const key = `${currentPlatform}_${currentAccountId}`;
  return {
    platform: currentPlatform,
    accountId: currentAccountId,
    accountKey: key,
    name: getAccountName(currentPlatform, currentAccountId),
    health: creatorData?.accounts_health?.[key] || {},
  };
};

function notifyCreatorAccountChange() {
  window.dispatchEvent(new CustomEvent('creator:account-changed', {
    detail: window.getCurrentCreatorSelection(),
  }));
}

function renderAccountList() {
  const listContainer = document.getElementById('creator-account-list');
  if (!listContainer || !creatorData?.accounts) return;
  creatorClear(listContainer);
  [['douyin', '🎵 抖音创作者平台'], ['wechat', '💚 微信视频号助手']].forEach(([platform, title]) => {
    const head = document.createElement('div');
    head.style.cssText = `font-size:11px;color:${platform === 'douyin' ? 'var(--accent)' : 'var(--accent2)'};font-weight:600;margin-top:10px;`;
    head.textContent = title;
    listContainer.appendChild(head);
    ['1', '2', '3'].forEach(id => {
      const key = `${platform}_${id}`;
      const health = creatorData.accounts_health?.[key] || {};
      const risk = creatorRiskLabel(health.risk);
      const btn = document.createElement('button');
      btn.className = `tab-btn ${(currentPlatform === platform && currentAccountId === id) ? 'active' : ''}`;
      btn.style.cssText = 'width:100%;text-align:left;justify-content:flex-start;padding:8px 12px;display:flex;flex-direction:column;align-items:flex-start;gap:3px;';
      btn.onclick = () => selectCreatorAccount(platform, id);
      const line1 = document.createElement('div');
      line1.textContent = `${id}. ${getAccountName(platform, id)}`;
      const line2 = document.createElement('div');
      line2.style.cssText = 'font-size:10px;color:var(--dim);';
      line2.textContent = `${risk.text} · ${health.data_freshness || 'unknown'} · ${health.next_action || ''}`;
      btn.append(line1, line2);
      listContainer.appendChild(btn);
    });
  });
}

function selectCreatorAccount(platform, accountId) {
  currentPlatform = platform;
  currentAccountId = accountId;
  _saveCreatorSelection(platform, accountId);
  renderAccountList();
  const timeTabs = document.getElementById('overview-time-tabs');
  if (timeTabs) timeTabs.style.display = platform === 'douyin' ? 'flex' : 'none';
  renderCurrentAccount();
  notifyCreatorAccountChange();
}

function switchOverviewTime(timeFrame) {
  currentOverviewTime = timeFrame;
  document.querySelectorAll('#overview-time-tabs button').forEach(btn => {
    if (btn.getAttribute('onclick')?.includes(`'${timeFrame}'`)) btn.classList.add('active');
    else btn.classList.remove('active');
  });
  renderCurrentAccount();
}

function renderCurrentAccount() {
  if (!creatorData?.accounts) return;
  const key = `${currentPlatform}_${currentAccountId}`;
  const acc = creatorData.accounts[key];
  const health = creatorData.accounts_health?.[key] || {};
  const name = acc?.account_info?.username || getAccountName(currentPlatform, currentAccountId);
  const idVal = acc?.account_info?.douyin_id || acc?.account_info?.wechat_id || '未知ID';
  creatorSetText('creator-acc-name', name);
  creatorSetText('creator-acc-id', `账号ID: ${idVal}`);
  creatorSetText('creator-acc-time', `更新时间: ${acc?.timestamp || '暂无数据'}`);
  creatorSetText('creator-acc-avatar', name.charAt(0) || currentAccountId);
  creatorSetText('creator-acc-platform-tag', currentPlatform === 'douyin' ? '🎵 抖音创作者' : '💚 微信视频号');
  renderAccountHealthPanel(health);

  if (!acc || acc.error) {
    document.getElementById('creator-no-data').style.display = 'block';
    document.getElementById('creator-data-container').style.display = 'none';
    document.getElementById('creator-screenshots-section').style.display = 'none';
    return;
  }
  document.getElementById('creator-no-data').style.display = 'none';
  document.getElementById('creator-data-container').style.display = 'block';
  document.getElementById('creator-screenshots-section').style.display = 'block';
  renderMetricsCards(acc);
  renderDemographics(acc);
  renderWorkPerformance(acc);
  renderScreenshots(acc);
  renderDetailTables(acc);
  renderWeeklyReport(acc.report_md || creatorData.report_md || '');
}

function renderAccountHealthPanel(health) {
  const box = document.getElementById('creator-account-health-panel');
  if (!box) return;
  creatorClear(box);
  const risk = creatorRiskLabel(health.risk);
  const fields = [
    ['风险', risk.text], ['登录态', health.login_state || 'unknown'], ['数据新鲜度', health.data_freshness || 'unknown'], ['下一步', health.next_action || '-']
  ];
  fields.forEach(([k, v]) => {
    const span = document.createElement('span');
    span.className = `status ${k === '风险' ? risk.cls : 'info'}`;
    span.style.cssText = 'margin:2px 6px 2px 0;padding:4px 8px;font-size:11px;display:inline-block;';
    span.textContent = `${k}: ${v}`;
    box.appendChild(span);
  });
  (health.issues || []).slice(0, 3).forEach(issue => {
    const div = document.createElement('div');
    div.style.cssText = 'font-size:12px;color:var(--warn);margin-top:4px;';
    div.textContent = `⚠️ ${issue}`;
    box.appendChild(div);
  });
}

function renderMetricsCards(acc) {
  const grid = document.getElementById('metrics-card-grid');
  if (!grid) return;
  creatorClear(grid);
  let metrics = {};
  let deltas = {};
  if (currentPlatform === 'douyin') {
    metrics = currentOverviewTime === 'yesterday' ? (acc.overview_yesterday || {}) : currentOverviewTime === '7days' ? (acc.overview_7days || {}) : (acc.overview_30days || {});
    deltas = currentOverviewTime === 'yesterday' ? (acc.deltas?.overview_yesterday || {}) : currentOverviewTime === '7days' ? (acc.deltas?.overview_7days || {}) : (acc.deltas?.overview_30days || {});
  } else {
    metrics = { ...(acc.follower_growth || {}) };
    deltas = acc.deltas?.wechat_metrics || {};
  }
  const metricKeys = Object.keys(metrics).filter(k => /播放|点赞|评论|分享|粉丝|关注|主页访问|点击率/.test(k) && k.length < 15);
  if (!metricKeys.length) {
    grid.appendChild(creatorEmptyMessage('未解析到结构化统计数据'));
    return;
  }
  metricKeys.forEach(label => {
    const value = metrics[label];
    const delta = deltas[label];
    const card = document.createElement('div');
    card.style.cssText = 'background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:12px;min-height:105px;';
    const labelEl = document.createElement('div');
    labelEl.style.cssText = 'font-size:11px;color:var(--dim);margin-bottom:6px;';
    labelEl.textContent = label;
    const valueEl = document.createElement('div');
    valueEl.style.cssText = 'font-size:20px;font-weight:bold;color:var(--accent2);font-family:monospace;';
    valueEl.textContent = creatorText(value);
    const deltaEl = document.createElement('div');
    deltaEl.style.cssText = 'font-size:10px;color:var(--dim);margin-top:8px;border-top:1px solid rgba(255,255,255,0.04);padding-top:6px;';
    deltaEl.textContent = delta ? `上期: ${delta.previous ?? '-'} · ${delta.diff_str || '0'}` : '暂无对比';
    card.append(labelEl, valueEl, deltaEl);
    grid.appendChild(card);
  });
}

function renderDemographics(acc) {
  const demographics = currentPlatform === 'douyin' ? (acc.fan_demographics || {}) : (acc.follower_demographics || {});
  let maleValStr = demographics['男'] || demographics['男性'] || '50%';
  let femaleValStr = demographics['女'] || demographics['女性'] || '50%';
  Object.keys(demographics).forEach(k => { if (k.includes('男')) maleValStr = demographics[k]; if (k.includes('女')) femaleValStr = demographics[k]; });
  creatorSetText('gender-male-val', maleValStr);
  creatorSetText('gender-female-val', femaleValStr);
  const maleBar = document.getElementById('gender-male-bar');
  const maleNum = parseFloat(String(maleValStr).match(/[\d.]+/)?.[0] || '50');
  if (maleBar) maleBar.style.width = `${Math.max(0, Math.min(100, maleNum))}%`;
  const ageContainer = document.getElementById('age-dist-container');
  if (!ageContainer) return;
  creatorClear(ageContainer);
  const ageKeys = Object.keys(demographics).filter(k => k.includes('岁') || /\d+-\d+/.test(k));
  if (!ageKeys.length) {
    ageContainer.appendChild(creatorEmptyMessage('暂无年龄分布'));
    return;
  }
  ageKeys.forEach(k => {
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;justify-content:space-between;gap:8px;margin-bottom:6px;';
    const a = document.createElement('span'); a.textContent = k;
    const b = document.createElement('span'); b.textContent = demographics[k]; b.style.color = 'var(--dim)';
    row.append(a, b);
    ageContainer.appendChild(row);
  });
}

function creatorTrendText(metric) {
  if (!metric) return '暂无对比';
  if (metric.trend === 'up') return `改善 ${metric.diff_str || ''}`;
  if (metric.trend === 'down') return `回落 ${metric.diff_str || ''}`;
  if (metric.trend === 'flat') return '持平';
  if (metric.trend === 'new') return '新指标';
  return metric.diff_str || '暂无对比';
}

function creatorTrendColor(metric) {
  if (!metric) return 'var(--dim)';
  if (metric.trend === 'up') return 'var(--accent2)';
  if (metric.trend === 'down') return 'var(--warn)';
  return 'var(--dim)';
}

function renderWorkPerformance(acc) {
  const panel = document.getElementById('creator-work-performance-panel');
  const status = document.getElementById('creator-work-performance-status');
  if (!panel) return;
  creatorClear(panel);
  const wp = acc.work_performance || {};
  if (status) {
    status.className = `status ${wp.structured ? 'success' : wp.has_screenshot ? 'warning' : 'info'}`;
    status.textContent = wp.structured ? '结构化分析可用' : wp.has_screenshot ? '截图可用 · 待解析' : '暂无作品数据';
  }
  if (!wp.available) {
    panel.appendChild(creatorEmptyMessage('暂无作品表现数据，请先同步账号或检查作品分析权限。'));
    return;
  }

  const insightBox = document.createElement('div');
  insightBox.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;';
  (wp.insights || []).slice(0, 4).forEach(text => {
    const item = document.createElement('div');
    item.style.cssText = 'background:var(--card2);border:1px solid var(--border);border-radius:8px;padding:10px;font-size:12px;line-height:1.55;color:#dbeafe;';
    item.textContent = text;
    insightBox.appendChild(item);
  });
  panel.appendChild(insightBox);

  if (wp.dimensions?.length) {
    const dimGrid = document.createElement('div');
    dimGrid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;';
    wp.dimensions.forEach(dim => {
      const card = document.createElement('div');
      card.style.cssText = `background:var(--card2);border:1px solid ${dim.status === 'watch' ? 'rgba(251,191,36,0.45)' : 'rgba(74,222,128,0.28)'};border-radius:8px;padding:10px;min-height:90px;`;
      const title = document.createElement('div');
      title.style.cssText = 'font-size:13px;font-weight:700;color:var(--text);margin-bottom:6px;';
      title.textContent = dim.name;
      const summary = document.createElement('div');
      summary.style.cssText = 'font-size:12px;color:var(--dim);line-height:1.5;';
      summary.textContent = dim.summary;
      const metrics = document.createElement('div');
      metrics.style.cssText = 'font-size:11px;color:var(--accent);margin-top:8px;line-height:1.45;';
      metrics.textContent = (dim.metrics || []).slice(0, 3).join(' / ');
      card.append(title, summary, metrics);
      dimGrid.appendChild(card);
    });
    panel.appendChild(dimGrid);
  }

  if (wp.metrics?.length) {
    const metricGrid = document.createElement('div');
    metricGrid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px;';
    wp.metrics.slice(0, 10).forEach(metric => {
      const card = document.createElement('div');
      card.style.cssText = 'background:rgba(255,255,255,0.035);border:1px solid var(--border);border-radius:8px;padding:10px;';
      const label = document.createElement('div');
      label.style.cssText = 'font-size:11px;color:var(--dim);margin-bottom:6px;';
      label.textContent = metric.label;
      const value = document.createElement('div');
      value.style.cssText = 'font-size:18px;font-weight:800;color:var(--accent2);font-family:monospace;';
      value.textContent = creatorText(metric.value);
      const trend = document.createElement('div');
      trend.style.cssText = `font-size:11px;margin-top:7px;color:${creatorTrendColor(metric)};`;
      trend.textContent = creatorTrendText(metric);
      card.append(label, value, trend);
      metricGrid.appendChild(card);
    });
    panel.appendChild(metricGrid);
  }

  const comparisonItems = wp.comparison?.items || [];
  if (comparisonItems.length) {
    const compareBox = document.createElement('div');
    compareBox.style.cssText = 'background:var(--card2);border:1px solid var(--border);border-radius:8px;padding:12px;';
    const title = document.createElement('div');
    title.style.cssText = 'font-size:13px;font-weight:700;color:var(--text);margin-bottom:8px;';
    title.textContent = '同平台账号对比';
    compareBox.appendChild(title);
    comparisonItems.slice(0, 6).forEach(item => {
      const row = document.createElement('div');
      row.style.cssText = 'display:flex;justify-content:space-between;gap:12px;font-size:12px;color:var(--dim);padding:5px 0;border-top:1px solid rgba(255,255,255,0.04);';
      const left = document.createElement('span');
      left.textContent = item.label;
      const right = document.createElement('span');
      right.style.color = item.position === '领先' ? 'var(--accent2)' : item.position === '追赶' ? 'var(--warn)' : 'var(--text)';
      right.textContent = `${item.position} · 第 ${item.rank}/${item.total}`;
      row.append(left, right);
      compareBox.appendChild(row);
    });
    panel.appendChild(compareBox);
  }

  if (wp.highlights?.length) {
    const highBox = document.createElement('div');
    highBox.style.cssText = 'background:rgba(14,165,233,0.07);border:1px solid rgba(56,189,248,0.22);border-radius:8px;padding:12px;';
    const title = document.createElement('div');
    title.style.cssText = 'font-size:13px;font-weight:700;color:var(--text);margin-bottom:8px;';
    title.textContent = '高表现作品信号';
    highBox.appendChild(title);
    wp.highlights.slice(0, 3).forEach(item => {
      const line = document.createElement('div');
      line.style.cssText = 'font-size:12px;color:#cbd5e1;line-height:1.6;margin-top:6px;';
      line.textContent = `${item.title}${item.signals?.length ? ` · ${item.signals.join(' / ')}` : ''}`;
      highBox.appendChild(line);
    });
    panel.appendChild(highBox);
  }
}

function _safeMediaUrl(url) {
  if (typeof url !== 'string') return '';
  const trimmed = url.trim();
  // 只允许 http(s) / 相对路径 / data:image，禁止 javascript: / data:text/html / vbscript:
  if (/^(https?:\/\/|\/|data:image\/)/i.test(trimmed)) return trimmed;
  return '';
}

function renderScreenshots(acc) {
  const bigImg = document.getElementById('creator-big-screenshot');
  const caption = document.getElementById('creator-screenshot-title');
  const thumbContainer = document.getElementById('creator-screenshot-thumbnails');
  if (!thumbContainer) return;
  creatorClear(thumbContainer);
  const media = acc.screenshot_media || {};
  const keys = Object.keys(media).filter((k) => _safeMediaUrl(media[k]?.url));
  if (!keys.length) {
    if (bigImg) bigImg.src = '';
    if (caption) caption.textContent = '暂无截图';
    return;
  }
  const setShot = (key) => {
    if (bigImg) bigImg.src = _safeMediaUrl(media[key]?.url);
    if (caption) caption.textContent = media[key]?.title || key;
  };
  setShot(keys[0]);
  keys.forEach((key, index) => {
    const btn = document.createElement('div');
    btn.className = `btn-thumb ${index === 0 ? 'active' : ''}`;
    btn.style.cssText = `flex-shrink:0;width:70px;height:70px;border-radius:6px;border:2px solid ${index === 0 ? 'var(--accent)' : 'var(--border)'};overflow:hidden;cursor:pointer;background:#000;`;
    const img = document.createElement('img');
    img.src = _safeMediaUrl(media[key]?.url);
    img.alt = media[key]?.title || key;
    img.style.cssText = 'width:100%;height:100%;object-fit:cover;';
    btn.appendChild(img);
    btn.onclick = () => { thumbContainer.querySelectorAll('.btn-thumb').forEach(t => t.style.borderColor = 'var(--border)'); btn.style.borderColor = 'var(--accent)'; setShot(key); };
    thumbContainer.appendChild(btn);
  });
}

function openLargeScreenshot() {
  const bigImg = document.getElementById('creator-big-screenshot');
  const modal = document.getElementById('creator-screenshot-modal');
  const modalImg = document.getElementById('creator-modal-img');
  const caption = document.getElementById('creator-screenshot-title');
  if (bigImg && modal && modalImg) {
    modalImg.src = _safeMediaUrl(bigImg.src);
    creatorSetText('creator-modal-title', caption?.textContent || '截图');
    modal.style.display = 'flex';
  }
}

function closeLargeScreenshot() {
  const modal = document.getElementById('creator-screenshot-modal');
  if (modal) modal.style.display = 'none';
}

async function creatorScrapeAll() {
  // 防重入：先 disable 所有相关按钮，结束后再恢复
  const btnAll = document.getElementById('btn-sync-all');
  const btnCurrent = document.getElementById('btn-scrape-current');
  if (btnAll?.disabled) return;
  if (btnAll) btnAll.disabled = true;
  if (btnCurrent) btnCurrent.disabled = true;
  try {
    const data = await creatorApi('creator_scrape_all');
    if (data.success) {
      currentCreatorJobId = data.job_id || data.job?.job_id || '';
      showToast?.(`已启动：${currentCreatorJobId}`, 'success');
      updateRunStatus(true, data.job || {});
      pollCreatorLogs();
    } else {
      showToast?.(`启动采集失败: ${data.error}`, 'error');
      updateRunStatus(false);
    }
  } catch (e) {
    showToast?.(`网络错误: ${e.message}`, 'error');
  } finally {
    // updateRunStatus 内部会重置状态；这里只恢复按钮可用
    if (btnAll) btnAll.disabled = false;
    if (btnCurrent) btnCurrent.disabled = false;
  }
}

async function creatorScrapeCurrent() {
  const btnAll = document.getElementById('btn-sync-all');
  const btnCurrent = document.getElementById('btn-scrape-current');
  if (btnCurrent?.disabled) return;
  if (btnAll) btnAll.disabled = true;
  if (btnCurrent) btnCurrent.disabled = true;
  try {
    const data = await creatorApi('creator_scrape_account', { platform: currentPlatform, account_id: currentAccountId });
    if (data.success) {
      currentCreatorJobId = data.job_id || data.job?.job_id || '';
      showToast?.(`已启动：${currentCreatorJobId}`, 'success');
      updateRunStatus(true, data.job || {});
      pollCreatorLogs();
    } else {
      showToast?.(`重试失败: ${data.error}`, 'error');
      updateRunStatus(false);
    }
  } catch (e) {
    showToast?.(`网络错误: ${e.message}`, 'error');
  } finally {
    if (btnAll) btnAll.disabled = false;
    if (btnCurrent) btnCurrent.disabled = false;
  }
}

async function creatorStopSync() {
  // 二次确认：避免误触中断 6 账号全量采集
  if (!await confirm('⚠️ 正在运行中的采集任务会被强制中断\n确定要停止吗？')) return;
  const btnStop = document.getElementById('btn-stop-sync');
  if (btnStop) btnStop.disabled = true;
  try {
    const data = await creatorApi('creator_stop_sync');
    if (data.success) {
      showToast?.(data.message || '已停止同步', 'success');
      currentCreatorJobId = data.job?.job_id || currentCreatorJobId || '';
      updateRunStatus(false, data.job || {});
      await pollCreatorLogs();
      await loadCreatorData();
    } else {
      showToast?.(`停止失败：${data.error || '未知错误'}`, 'error');
    }
  } catch (e) {
    showToast?.(`停止失败：${e.message || e}`, 'error');
  } finally {
    if (btnStop) btnStop.disabled = false;
    checkCreatorStatus();
  }
}

async function creatorOpenExcel() {
  try {
    const data = await creatorApi('creator_open_excel');
    if (!data.success) showToast?.(`打开 Excel 失败: ${data.error}`, 'error');
  } catch (e) {
    showToast?.(`网络错误: ${e.message}`, 'error');
  }
}

function renderWeeklyReport(mdText) {
  const container = document.getElementById('creator-report-content');
  if (!container) return;
  creatorClear(container);
  const text = creatorText(mdText, '🧭 暂无账号方向优化建议，请先同步账号数据生成报表。');
  text.split('\n').forEach(line => {
    const raw = line.trim();
    if (!raw) {
      container.appendChild(document.createElement('br'));
      return;
    }
    const el = document.createElement(raw.startsWith('# ') ? 'h2' : raw.startsWith('## ') ? 'h3' : raw.startsWith('### ') ? 'h4' : raw.startsWith('-') ? 'li' : 'p');
    el.style.cssText = 'margin:6px 0;line-height:1.8;';
    el.textContent = raw.replace(/^#{1,3}\s*/, '').replace(/^[-*]\s*/, '').replace(/\*\*/g, '').replace(/`/g, '');
    container.appendChild(el);
  });
}

function switchDetailTable(tableType) {
  currentTableType = tableType;
  document.querySelectorAll('#creator-table-tabs button').forEach(btn => btn.classList.toggle('active', btn.id === `tab-table-${tableType}`));
  const acc = creatorData?.accounts?.[`${currentPlatform}_${currentAccountId}`];
  if (acc) renderDetailTables(acc);
}

function renderDetailTables(acc) {
  const tabBenchmark = document.getElementById('tab-table-benchmark');
  const tabArticle = document.getElementById('tab-table-article');
  if (currentPlatform === 'douyin') {
    if (tabBenchmark) tabBenchmark.style.display = 'inline-block';
    if (tabArticle) tabArticle.style.display = 'none';
    if (currentTableType === 'article') currentTableType = 'video';
  } else {
    if (tabBenchmark) tabBenchmark.style.display = 'none';
    if (tabArticle) tabArticle.style.display = 'inline-block';
    if (currentTableType === 'benchmark') currentTableType = 'video';
  }
  const container = document.getElementById('creator-table-container');
  if (!container) return;
  creatorClear(container);
  const lists = currentTableType === 'video' ? (acc.video_tables || []) : currentTableType === 'benchmark' ? (acc.benchmark_tables || []) : (acc.article_tables || []);
  const quality = acc.data_quality || {};
  if (!lists.length) {
    const screenshotKey = currentTableType === 'video' ? (currentPlatform === 'wechat' ? 'video_data' : 'video') : currentTableType === 'article' ? 'article' : 'benchmark';
    const hasScreenshot = Boolean(acc.screenshots?.[screenshotKey] || acc.screenshot_media?.[screenshotKey]?.url);
    if (hasScreenshot && currentTableType === 'video') {
      container.appendChild(creatorEmptyMessage('📊 结构化作品明细暂未解析，但已找到作品分析截图，请在下方截图区查看“数据中心-作品分析”。'));
      return;
    }
    const reason = (quality.reasons || []).concat(quality.warnings || []).join('；') || '暂无该板块明细列表数据（请确保已同步抓取数据）';
    container.appendChild(creatorEmptyMessage(`📊 ${reason}`));
    return;
  }
  const tableData = lists.find(t => Array.isArray(t?.data) && t.data.length)?.data;
  if (!tableData?.length) {
    container.appendChild(creatorEmptyMessage('📊 暂无该板块的结构化表格数据'));
    return;
  }
  const table = document.createElement('table');
  table.style.cssText = 'width:100%;border-collapse:collapse;text-align:left;font-size:12px;border:1px solid var(--border);';
  const thead = document.createElement('thead');
  const headRow = document.createElement('tr');
  const headers = tableData[0] || [];
  headers.forEach(h => {
    if (h === '操作' || h === '删除') return;
    const th = document.createElement('th');
    th.style.cssText = 'padding:10px 12px;border-right:1px solid var(--border);background:var(--card);color:var(--accent);';
    th.textContent = creatorText(h);
    headRow.appendChild(th);
  });
  thead.appendChild(headRow);
  const tbody = document.createElement('tbody');
  tableData.slice(1).forEach(row => {
    const tr = document.createElement('tr');
    row.forEach((cell, idx) => {
      if (headers[idx] === '操作' || headers[idx] === '删除') return;
      const td = document.createElement('td');
      td.style.cssText = 'padding:10px 12px;border-right:1px solid var(--border);border-top:1px solid var(--border);line-height:1.5;white-space:pre-wrap;';
      td.textContent = creatorText(cell);
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
  table.append(thead, tbody);
  container.appendChild(table);
}

window.destroyCreatorTab = function() {
    try { if (typeof creatorStatusInterval !== 'undefined' && creatorStatusInterval) { clearInterval(creatorStatusInterval); clearTimeout(creatorStatusInterval); creatorStatusInterval = null; } } catch(e) {}
    try { if (typeof window.creatorStatusInterval !== 'undefined' && window.creatorStatusInterval) { clearInterval(window.creatorStatusInterval); clearTimeout(window.creatorStatusInterval); window.creatorStatusInterval = null; } } catch(e) {}
    try { if (typeof creatorLogsInterval !== 'undefined' && creatorLogsInterval) { clearInterval(creatorLogsInterval); clearTimeout(creatorLogsInterval); creatorLogsInterval = null; } } catch(e) {}
    try { if (typeof window.creatorLogsInterval !== 'undefined' && window.creatorLogsInterval) { clearInterval(window.creatorLogsInterval); clearTimeout(window.creatorLogsInterval); window.creatorLogsInterval = null; } } catch(e) {}
};
