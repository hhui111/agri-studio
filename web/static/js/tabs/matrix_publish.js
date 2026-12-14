// Matrix account authorization + AI fast mix publishing.
let MATRIX_STATE = {accounts: [], materials: {items: []}, tasks: [], templates: {}};

/* ═══════════════════════════════════════════════════════════
   VPC: 统一视频发布卡片组件工厂
   三处渲染共用（ASR 二创 / 今日编排 / 手工出片）
   目标：同一个视频卡片，无论在哪个 tab 看到都视觉一致
   ═══════════════════════════════════════════════════════════ */

/** 统一审证徽章 */
function vpcBadge(verdict, score = null) {
  const v = String(verdict || '').toLowerCase();
  let className = 'neutral', label = '—';
  if (v === 'pass') { className = 'pass'; label = '审证通过' + (score != null ? ' ' + score + '分' : ''); }
  else if (v === 'reject') { className = 'reject'; label = '审证拒绝' + (score != null ? ' ' + score + '分' : ''); }
  else if (v === 'warn') { className = 'warn'; label = '审证警告' + (score != null ? ' ' + score + '分' : ''); }
  else if (v) { className = 'pending'; label = verdict; }
  return `<span class="vpc-badge ${className}">${escapeHtml(label)}</span>`;
}

/** 统一状态徽章（已核销/不合格/待确认） */
function vpcStatusBadge(status) {
  // status: confirmed | rejected | pending | locked
  const map = {
    confirmed: { cls: 'confirmed', label: '已合格·已核销' },
    rejected: { cls: 'rejected', label: '不合格·素材保留' },
    pending: { cls: 'pending', label: '待人工确认' },
    locked: { cls: 'locked', label: '已核销·不可重合成' },
  };
  const m = map[status] || map.pending;
  return `<span class="vpc-badge ${m.cls}">${m.label}</span>`;
}

/** 统一审证区块（含溯源/推荐） */
function vpcVerifySection(v, adv = null) {
  if (!v || !v.verdict) return '';
  const verdict = String(v.verdict || '').toLowerCase();
  const vColor = verdict === 'pass' ? '#6ee7b7' : verdict === 'reject' ? '#f87171' : '#fbbf24';
  const vLabel = verdict === 'pass' ? '通过' : verdict === 'reject' ? '拒绝' : verdict === 'warn' ? '警告' : (v.verdict || '—');
  const s = adv?.sourcing || {};
  const recs = adv?.next_script_recommendations || [];

  let html = `<div class="vpc-section verify">
    <div class="vpc-section-title">🔍 审证</div>
    <div><span style="color:${vColor}; font-weight:600">${vLabel}${v.score != null ? ' ' + v.score + '分' : ''}</span>`;
  if ((v.issues || []).length) html += ` · 问题：${escapeHtml((v.issues || []).slice(0, 2).join('；'))}`;
  html += `</div>`;
  if (v.summary) html += `<div style="color:var(--dim); margin-top:2px">${escapeHtml(v.summary)}</div>`;
    if (verdict === 'reject') {
        html += `<div style="margin-top:8px; text-align:right">
            <button onclick="goMatrixSub('content-planning-hub')" style="font-size:11px; padding:2px 8px; border-radius:4px; background:#f87171; color:white; border:none; cursor:pointer; font-weight:600">🔄 回退到选题脚本修改</button>
        </div>`;
    }

  if (s.summary || (s.claims || []).length) {
    html += `<div style="margin-top:4px; padding-top:4px; border-top:1px dashed rgba(167,139,250,.2)">
      <span style="font-weight:600; color:#a78bfa">📚 溯源</span>：${escapeHtml((s.summary || '').slice(0, 80) || (s.claims || []).length + ' 条证据')}`;
    if ((s.deep_urls || []).length) html += ` · <a href="${escapeHtml(s.deep_urls[0])}" target="_blank" style="color:#5eead4">查看来源</a>`;
    html += '</div>';
  }

  if (recs && recs.length) {
    html += `<div style="margin-top:4px; padding-top:4px; border-top:1px dashed rgba(167,139,250,.2)">
      <span style="font-weight:600; color:#a78bfa">💡 下次可拍</span>：`;
    html += recs.slice(0, 2).map(rec => {
      const t = escapeHtml(rec.title || '');
      const topics = dailyVideoFormatTopics(rec.topic);
      return `<div style="margin-left:12px; color:var(--dim); margin-top:2px">· ${t} <button class="btn btn-secondary btn-small" style="padding:1px 6px; font-size:10px" data-vpc-copy-rec-title="${t}" data-vpc-copy-rec-copy="${String(rec.copywriting || '').replace(/"/g, '&quot;')}">📋</button> <span style="font-size:10px">${escapeHtml(topics)}</span></div>`;
    }).join('');
    html += '</div>';
  }
  html += '</div>';
  return html;
}

/** 统一复制工具条（标题/话题/口播/抖音/视频号/删除） */
function vpcCopyBar(title, topic, copy = '', videoPath = '', jobId = '', resultIndex = '') {
  const topicStr = dailyVideoFormatTopics(topic);
  const douyin = (String(title || '') + ' ' + topicStr).trim();
  const weixin = String(title || '') + '\n' + topicStr;
  const hasTarget = Boolean(videoPath || title || jobId);
  return `<div class="vpc-copybar">
    <button class="btn btn-secondary btn-small" data-vpc-copy="${escapeHtml(title || '')}">📋 标题</button>
    <button class="btn btn-secondary btn-small" data-vpc-copy="${escapeHtml(topicStr)}"># 话题</button>
    <button class="btn btn-primary btn-small" data-vpc-copy="${escapeHtml(douyin)}">抖音</button>
    <button class="btn btn-secondary btn-small" data-vpc-copy="${escapeHtml(weixin)}">视频号</button>
    ${copy ? `<button class="btn btn-secondary btn-small" data-vpc-copy="${escapeHtml(copy)}">口播</button>` : ''}
    ${hasTarget ? `<button class="btn btn-small" style="background:linear-gradient(135deg,#ef4444,#dc2626);color:#fff;border:none" data-vpc-action="delete-video" data-vpc-path="${escapeHtml(videoPath || '')}" data-vpc-title="${escapeHtml(title || '')}" data-vpc-job-id="${escapeHtml(jobId || '')}" data-vpc-result-index="${resultIndex !== '' && resultIndex !== undefined ? escapeHtml(String(resultIndex)) : ''}">🗑️ 删除</button>` : ''}
  </div>`;
}

/** 统一合成操作按钮（打开文件夹/核销/保留/重合成） */
function vpcActionButtons(opts) {
  // opts: {videoPath, jobId, batchId, confirmed, writtenOff, rejected, resultIndex, materials, r}
  // materials 是 this 合成结果的素材列表；r 是 _allResults 里的合成对象（带索引）
  const p = opts || {};
  const confirmed = p.confirmed || p.writtenOff;
  const html = [];
  if (p.videoPath) {
    html.push(`<button class="btn btn-secondary btn-small" data-vpc-action="open-folder" data-vpc-path="${escapeHtml(p.videoPath)}">📂 打开</button>`);
  }
  if (!confirmed && !p.rejected && p.resultIndex != null && p.jobId && (p.materials || []).length) {
    const matsJson = encodeURIComponent(JSON.stringify(p.materials || []));
    html.push(`<button class="btn btn-primary btn-small" data-vpc-action="confirm-writeoff"
      data-vpc-result-index="${p.resultIndex}" data-vpc-job-id="${escapeHtml(String(p.jobId))}"
      data-vpc-batch-id="${escapeHtml(String(p.batchId || ''))}" data-vpc-video-path="${escapeHtml(String(p.videoPath || ''))}"
      data-vpc-mats-json="${matsJson}" data-vpc-name="${escapeHtml(String(p.name || ''))}">✅ 核销</button>`);
    html.push(`<button class="btn btn-secondary btn-small" data-vpc-action="reject-keep"
      data-vpc-result-index="${p.resultIndex}" data-vpc-job-id="${escapeHtml(String(p.jobId))}"
      data-vpc-batch-id="${escapeHtml(String(p.batchId || ''))}" data-vpc-video-path="${escapeHtml(String(p.videoPath || ''))}">↩️ 保留</button>`);
  }
  if (p.jobId && confirmed) {
    html.push(`<button class="btn btn-secondary btn-small" style="border-color:#f59e0b; color:#f59e0b"
      data-vpc-action="rerender" data-vpc-job-id="${escapeHtml(String(p.jobId))}" data-vpc-name="${escapeHtml(String(p.name || ''))}">🔄 重合成</button>`);
  }
  if (p.writtenOff) {
    html.push(`<span class="vpc-badge locked">🔒 已核销·不可重合成</span>`);
  }
  return html.join('');
}

/** 集中事件委托：页面只绑定一次，处理所有卡片的按钮 */
if (!window.__vpcGlobalDelegateBound) {
  window.__vpcGlobalDelegateBound = true;
  document.addEventListener('click', async function vpcGlobalDelegate(e) {
    const btn = e.target.closest('[data-vpc-action], [data-vpc-copy], [data-vpc-copy-rec-title]');
    if (!btn) return;
    e.preventDefault();

    // 复制类
    if (btn.hasAttribute('data-vpc-copy')) {
      const text = btn.getAttribute('data-vpc-copy') || '';
      if (!text) {
        if (typeof showToast === 'function') showToast('暂无内容可复制', 'warning');
        return;
      }
      let ok = false;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        try {
          await navigator.clipboard.writeText(text);
          ok = true;
        } catch (_) {}
      }
      if (!ok) {
        ok = fallbackCopyText(text);
      }
      if (ok) {
        if (typeof showToast === 'function') showToast('已复制', 'success');
      } else {
        if (typeof showToast === 'function') showToast('复制失败', 'error');
      }
      return;
    }

    if (btn.hasAttribute('data-vpc-copy-rec-title')) {
      const recTitle = btn.getAttribute('data-vpc-copy-rec-title') || '';
      const recCopy = btn.getAttribute('data-vpc-copy-rec-copy') || '';
      const text = [recTitle, recCopy].filter(Boolean).join('\n');
      if (!text) {
        if (typeof showToast === 'function') showToast('暂无推荐文案可复制', 'warning');
        return;
      }
      let ok = false;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        try {
          await navigator.clipboard.writeText(text);
          ok = true;
        } catch (_) {}
      }
      if (!ok) {
        ok = fallbackCopyText(text);
      }
      if (ok) {
        if (typeof showToast === 'function') showToast('已复制推荐文案', 'success');
      } else {
        if (typeof showToast === 'function') showToast('复制失败', 'error');
      }
      return;
    }

    // 操作类
    const action = btn.getAttribute('data-vpc-action');
    switch (action) {
      case 'open-folder': {
        const path = btn.getAttribute('data-vpc-path');
        if (path && typeof api === 'function') api('open_folder', { path });
        break;
      }
      case 'confirm-writeoff': {
        const ri = Number(btn.getAttribute('data-vpc-result-index'));
        const ji = btn.getAttribute('data-vpc-job-id');
        const bi = btn.getAttribute('data-vpc-batch-id');
        const vp = btn.getAttribute('data-vpc-video-path');
        const nm = btn.getAttribute('data-vpc-name');
        if (typeof dailyVideoConfirmQualified === 'function') {
          dailyVideoConfirmQualified(ri, ji, bi, vp, nm);
        }
        break;
      }
      case 'reject-keep': {
        const rkRi = Number(btn.getAttribute('data-vpc-result-index'));
        const rkJi = btn.getAttribute('data-vpc-job-id');
        const rkBi = btn.getAttribute('data-vpc-batch-id');
        const rkVp = btn.getAttribute('data-vpc-video-path');
        if (typeof dailyVideoRejectKeepMaterials === 'function') {
          dailyVideoRejectKeepMaterials(rkRi, rkJi, rkBi, rkVp);
        }
        break;
      }
      case 'rerender': {
        const rrJi = btn.getAttribute('data-vpc-job-id');
        const rrNm = btn.getAttribute('data-vpc-name');
        if (typeof dailyVideoRerenderFromJob === 'function') {
          dailyVideoRerenderFromJob(rrJi, rrNm);
        }
        break;
      }
      case 'delete-video': {
        const delPath = btn.getAttribute('data-vpc-path') || '';
        const delTitle = btn.getAttribute('data-vpc-title') || '';
        const delJobId = btn.getAttribute('data-vpc-job-id') || '';
        const delResultIndex = btn.getAttribute('data-vpc-result-index');
        if (!delPath && !delTitle && !delJobId) break;
        if (!await confirm('确定要彻底删除该视频及所有制作过程资料与关联台账吗？\n\n⚠️ 物理文件与发布任务记录将被永久删除，不可恢复！')) break;
        btn.disabled = true;
        const oldDelText = btn.innerHTML;
        safeSetHTML(btn, '<span class="spinner"></span> 彻底删除中...');
        (async () => {
          try {
            const res = await api('matrix_delete_video_artifacts', {
              video_path: delPath,
              title: delTitle,
              job_id: delJobId,
              result_index: (delResultIndex !== null && delResultIndex !== '') ? Number(delResultIndex) : -1
            });
            if (res && res.success) {
              showToast(res.message || '已彻底删除成片及关联台账', 'success');
              // 移除整个卡片
              const card = btn.closest('.vpc, .vpc-fail, [data-job-id]');
              if (card) card.remove();
              // 全局同步前端内存状态并联动刷新所有视图
              if (typeof fastMixRemoveVideoFromState === 'function') {
                fastMixRemoveVideoFromState({
                  video_path: delPath,
                  title: delTitle,
                  name: delTitle,
                  job_id: delJobId,
                  result_index: (delResultIndex !== null && delResultIndex !== '') ? Number(delResultIndex) : -1
                });
              }
              if (typeof matrixLoadState === 'function') {
                await matrixLoadState();
              }
              if (typeof fastMixRenderCurrentFilterVideos === 'function') fastMixRenderCurrentFilterVideos();
              if (typeof fastMixRenderTasks === 'function') fastMixRenderTasks();
              if (typeof fastMixLoadPublishSummary === 'function') fastMixLoadPublishSummary();
              if (typeof _refreshRealShotAfterDelete === 'function') _refreshRealShotAfterDelete();
            } else {
              showToast((res && res.error) || '删除失败', 'error');
            }
          } catch (ex) {
            showToast('删除异常：' + (ex.message || ex), 'error');
          } finally {
            if (btn.isConnected) {
              btn.disabled = false;
              safeSetHTML(btn, oldDelText);
            }
          }
        })();
        break;
      }
    }
  });
}
// VPC 事件委托只需绑定一次；tab 切换时无需重复挂载

let MATRIX_PLATFORM_FILTER = 'all';
let FAST_MIX_ROWS = [];
let FAST_MIX_TEMPLATE = 'ai_speed';
let FAST_MIX_VOICE_ROLE = 'group:四川纯正方言';  // 与口播页默认分组、增长总控已保存的四川真人轮选一致
let FAST_MIX_SUBTITLE_STYLE = {
  font_size: 42,
  font_color: 'white',
  bg_color: 'black',
  bg_opacity: 130,
  position_y: 1344, // 30% from bottom (1920 - 576 = 1344)
  line_limit: 18
};
// v10.19: 3 套预设 + 当前编辑 key + 合成时选择
let FAST_MIX_SUBTITLE_PRESETS = {
  poster: { font_size: 46, font_color: 'white', bg_color: 'black', bg_opacity: 160, position_y: 1344, line_limit: 16 },
  policy: { font_size: 44, font_color: 'yellow', bg_color: '#0d2b4e', bg_opacity: 200, position_y: 1300, line_limit: 18 },
  technique: { font_size: 42, font_color: 'white', bg_color: 'black', bg_opacity: 140, position_y: 1344, line_limit: 18 },
  market: { font_size: 44, font_color: 'yellow', bg_color: 'black', bg_opacity: 160, position_y: 1344, line_limit: 18 },
  experience: { font_size: 46, font_color: 'white', bg_color: 'black', bg_opacity: 180, position_y: 1344, line_limit: 16 },
  plain:  { font_size: 42, font_color: 'white', bg_color: 'black', bg_opacity: 130, position_y: 1344, line_limit: 18 },
};
let FAST_MIX_SUBTITLE_KEY = 'poster';
let FAST_MIX_SUBTITLE_SELECTED = 'auto';
// v10.21: 缓存整份 cover/outro 配置，供 policy 预设读取真实的胶囊/主标题/章印文本
let FAST_MIX_COVER_CFG = {};
let FAST_MIX_WATERMARK_SAVE_TIMER = null;
let FAST_MIX_IS_GENERATING = false;
let FAST_MIX_TASK_FILTER = '待发布';
let DAILY_VIDEO_STATUS_TIMER = null;
let FAST_MIX_PUBLISH_STATUS_TIMER = null;
let FAST_MIX_MODE = 'daily'; // daily | expert
let FAST_MIX_EXPERT_BOOTSTRAPPED = false;
const FAST_MIX_MODE_KEY = 'agri_fastmix_mode';
const FAST_MIX_SUBTAB_KEY = 'agri_fastmix_active_subtab';
let FAST_MIX_ACTIVE_SUBTAB = (function() {
  try {
    const s = sessionStorage.getItem(FAST_MIX_SUBTAB_KEY);
    return (s && ['content', 'styling', 'publishing'].includes(s)) ? s : 'content';
  } catch (_) {
    return 'content';
  }
})();
window.FAST_MIX_ACTIVE_SUBTAB = FAST_MIX_ACTIVE_SUBTAB;

async function initMatrixAuthTab() {
  await matrixLoadState();
}

async function initAiFastMixTab() {
  // 默认日常模式：只拉状态 + 日更面板，不预装政策嵌入/封面专家配置
  const saved = (localStorage.getItem(FAST_MIX_MODE_KEY) || 'daily').toLowerCase();
  FAST_MIX_MODE = saved === 'expert' ? 'expert' : 'daily';
  await matrixLoadState();
  await dailyVideoWorkflowStatus();
  // 保持当前或先前记录的专家模式子页签，避免重激活或后台刷新时强制弹回 content
  let subTab = FAST_MIX_ACTIVE_SUBTAB;
  try {
    const savedSub = sessionStorage.getItem(FAST_MIX_SUBTAB_KEY);
    if (savedSub && ['content', 'styling', 'publishing'].includes(savedSub)) {
      subTab = savedSub;
    }
  } catch (_) {}
  applyFastMixMode(FAST_MIX_MODE, { bootstrap: true, tab: subTab });
  if (typeof initRealShotFourPromosPanel === 'function') {
    initRealShotFourPromosPanel();
  }
}

function setFastMixMode(mode) {
  const next = mode === 'expert' ? 'expert' : 'daily';
  FAST_MIX_MODE = next;
  try { localStorage.setItem(FAST_MIX_MODE_KEY, next); } catch (_) {}
  let subTab = FAST_MIX_ACTIVE_SUBTAB;
  try {
    const savedSub = sessionStorage.getItem(FAST_MIX_SUBTAB_KEY);
    if (savedSub && ['content', 'styling', 'publishing'].includes(savedSub)) {
      subTab = savedSub;
    }
  } catch (_) {}
  applyFastMixMode(next, { bootstrap: true, tab: subTab });
  if (typeof showToast === 'function') {
    showToast(next === 'daily' ? '已切换到日常模式' : '已切换到专家模式', 'success');
  }
}
window.setFastMixMode = setFastMixMode;
window.applyFastMixMode = applyFastMixMode;

async function applyFastMixMode(mode, opts = {}) {
  const isDaily = mode !== 'expert';
  const expertNav = document.getElementById('fastMixExpertNav');
  const modeHint = document.getElementById('fastMixModeHint');
  const btnDaily = document.getElementById('btnFastMixModeDaily');
  const btnExpert = document.getElementById('btnFastMixModeExpert');

  if (expertNav) expertNav.style.display = isDaily ? 'none' : 'flex';
  if (modeHint) {
    modeHint.textContent = isDaily
      ? '日常：看今日成片结果。六账号日更只在 ① 启动。'
      : '专家模式：文案素材 / 剪辑样式 / 发布监控。账号登录槽在「账号运营」。';
  }
  if (btnDaily) btnDaily.className = isDaily ? 'btn btn-primary' : 'btn btn-secondary';
  if (btnExpert) btnExpert.className = isDaily ? 'btn btn-secondary' : 'btn btn-primary';

  document.querySelectorAll('.fastmix-subtab-content').forEach(panel => {
    if (isDaily) {
      panel.style.display = 'none';
    }
  });

  // 「每日视频自动生产」面板只在日常模式显示；专家模式下由四个子页签接管
  const dailyPanel = document.getElementById('dailyVideoWorkflowPanel');
  if (dailyPanel) dailyPanel.style.display = isDaily ? 'block' : 'none';

  if (!isDaily) {
    if (opts.bootstrap || !FAST_MIX_EXPERT_BOOTSTRAPPED) {
      await bootstrapFastMixExpert();
    }
    // 优先取显式指定的 opts.tab；若无则优先复用用户当前选中的子页签，避免被无脑重置为 content
    let targetTab = (opts.tab && opts.tab !== 'accounts') ? opts.tab : null;
    if (!targetTab) {
      try {
        const savedSub = sessionStorage.getItem(FAST_MIX_SUBTAB_KEY);
        if (savedSub && ['content', 'styling', 'publishing'].includes(savedSub)) {
          targetTab = savedSub;
        }
      } catch (_) {}
    }
    if (!targetTab) {
      targetTab = FAST_MIX_ACTIVE_SUBTAB || 'content';
    }
    switchFastMixSubTab(targetTab);
  }
}

async function bootstrapFastMixExpert() {
  if (FAST_MIX_EXPERT_BOOTSTRAPPED) return;
  try {
    await fastMixLoadPolicyResourceModule();
    fastMixDefaultTime();
    fastMixRenderRows();
    if (typeof initCoverOutroTab === 'function') {
      await initCoverOutroTab();
    }
    await loadSavedSubtitleStyle();
    switchFastMixMaterialMode('simple');

    // 模式 A 持久化路径自动恢复
    try {
      const savedModeAPath = localStorage.getItem('agri_mode_a_gdrive_path');
      const dirInput = document.getElementById('fastMixMaterialDir');
      if (dirInput && !dirInput.value && savedModeAPath) {
        dirInput.value = savedModeAPath;
        checkAndUpdateModeABadge();
      }
    } catch (_) {}

    FAST_MIX_EXPERT_BOOTSTRAPPED = true;
  } catch (err) {
    console.error('[FastMix] expert bootstrap failed', err);
  }
}

function switchFastMixSubTab(tabName) {
  if (tabName === 'accounts') {
    if (typeof goMatrixSub === 'function') goMatrixSub('creator-management');
    return;
  }
  // 从日常模式点「检查素材」等入口时，自动升到专家模式
  if (FAST_MIX_MODE !== 'expert') {
    FAST_MIX_MODE = 'expert';
    try { localStorage.setItem(FAST_MIX_MODE_KEY, 'expert'); } catch (_) {}
    const expertNav = document.getElementById('fastMixExpertNav');
    if (expertNav) expertNav.style.display = 'flex';
    const btnDaily = document.getElementById('btnFastMixModeDaily');
    const btnExpert = document.getElementById('btnFastMixModeExpert');
    if (btnDaily) btnDaily.className = 'btn btn-secondary';
    if (btnExpert) btnExpert.className = 'btn btn-primary';
    bootstrapFastMixExpert();
  }

  const targetName = tabName || 'content';
  const target = document.getElementById(`fastmix-subtab-${targetName}`);
  if (!target) return;

  // 记录并持久化当前激活的子页签，供后续页面重激活或状态刷新保持
  if (['content', 'styling', 'publishing'].includes(targetName)) {
    FAST_MIX_ACTIVE_SUBTAB = targetName;
    window.FAST_MIX_ACTIVE_SUBTAB = targetName;
    try {
      sessionStorage.setItem(FAST_MIX_SUBTAB_KEY, targetName);
    } catch (_) {}
  }

  document.querySelectorAll('.fastmix-subtab-content').forEach(panel => {
    panel.style.display = panel.id === `fastmix-subtab-${targetName}` ? 'block' : 'none';
  });
  document.querySelectorAll('.sub-tab-btn[data-sub-tab]').forEach(btn => {
    const active = btn.dataset.subTab === targetName;
    btn.className = active ? 'btn btn-primary sub-tab-btn' : 'btn btn-secondary sub-tab-btn';
  });
  // F3：进入成片发布页签时自动装载历史发布回执（仅首次自动，之后手动刷新）
  if (targetName === 'publishing' && typeof loadPublishReceiptHistory === 'function' && !window.__pubReceiptLoaded) {
    window.__pubReceiptLoaded = true;
    try { loadPublishReceiptHistory(); } catch (e) { console.warn('receipt history load failed', e); }
  }
  // 进入字幕与样式设置页签时，立即依据当前预览容器尺寸重新计算等比缩放
  if (targetName === 'styling' && typeof updateSubtitlePreview === 'function') {
    setTimeout(updateSubtitlePreview, 30);
  }
}
window.switchFastMixSubTab = switchFastMixSubTab;

async function fastMixLoadPolicyResourceModule() {
  // v10.32：加固加载策略——
  //   1. 优先命中 #policy-workflow（当前标准 id）
  //   2. 兜底任意顶层 <div>（policy.html 只应有一个顶层容器）
  //   3. 三级兜底：直接把整份 html 塞进容器（保证不 white-screen）
  //   4. 加载失败给带按钮的友好错误块，用户点击可重试
  const target = document.getElementById('policyWorkflowEmbed');
  if (!target || target.dataset.loaded === '1') return;
  try {
    const res = await fetch('/tabs/policy.html?v=' + Date.now());
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const html = await res.text();
    const doc = new DOMParser().parseFromString(html, 'text/html');
    let root = doc.querySelector('#policy-workflow')
            || doc.querySelector('#policy-tab')
            || doc.querySelector('.tab-content')
            || doc.body.firstElementChild
            || doc.body;
    safeSetHTML(target, (root && root.innerHTML) ? root.innerHTML : html);
    target.dataset.loaded = '1';
  } catch (err) {
    console.error('[Policy Embed] Failed to load policy/resource module', err);
    safeSetHTML(target, `
      <div class="status error" style="padding:14px; border-radius:8px">
        <div>❌ 农业政策及资源模块装载失败：${(err && err.message) || err}</div>
        <button class="btn btn-secondary btn-small" style="margin-top:8px" onclick="(function(t){t.dataset.loaded=''; fastMixLoadPolicyResourceModule();})(document.getElementById('policyWorkflowEmbed'))">🔄 重新加载</button>
      </div>`);
  }
}
window.fastMixLoadPolicyResourceModule = fastMixLoadPolicyResourceModule;

async function matrixLoadState() {
  const res = await api('matrix_publish_state');
  if (!res.success) {
    showToast(res.error || '矩阵发布状态加载失败', 'error');
    return;
  }
  MATRIX_STATE = res;
  matrixRenderAccounts();
  matrixRenderConfigHint();
  fastMixRenderMaterials();
  fastMixRenderTemplates();
  fastMixRenderTransitions();
  fastMixRenderVoices();
  fastMixRenderAccounts();
  fastMixRenderTasks();
  fastMixRenderCurrentFilterVideos();
  fastMixLoadPublishSummary();
  dailyVideoRenderMaterialCount();
  fastMixResumeRunningJobs();
  // 自动加载「所有历史成片」列表（跨来源，可重合成）
  try { loadRerenderableJobs(); } catch (_) {}
}

// 统一汇聚所有混剪批次与发布任务中的成片视频实体，打通状态映射
function fastMixGetUnifiedVideoPool() {
  const jobs = Array.isArray(MATRIX_STATE.mix_jobs) ? MATRIX_STATE.mix_jobs : Object.values(MATRIX_STATE.mix_jobs || {});
  const tasks = Array.isArray(MATRIX_STATE.tasks) ? MATRIX_STATE.tasks : [];

  const completedJobs = jobs.filter(j => j && j.status === 'completed' && j.result && Array.isArray(j.result.results) && j.result.results.length);
  completedJobs.sort((a, b) => String(b.updated_at || b.created_at || '').localeCompare(String(a.updated_at || a.created_at || '')));

  const latestJobId = completedJobs.length ? (completedJobs[0].id || completedJobs[0].job_id || '') : '';

  const pool = [];
  const seen = new Set();

  // 1. 扫描所有 mix_jobs 中的成片（最新批次优先）
  completedJobs.forEach(job => {
    const jid = job.id || job.job_id || '';
    const results = (job.result && Array.isArray(job.result.results)) ? job.result.results : [];
    results.forEach((r, idx) => {
      if (!r || r.deleted) return;
      const vp = r.video_path ? String(r.video_path).trim() : '';
      const title = (r.name || r.title || '').trim();
      const key = vp || title;
      if (!key || seen.has(key)) return;

      const fileExists = r.file_exists !== false && (vp ? true : false);
      const hasVerifiedPubInfo = Array.isArray(r.published_info) && r.published_info.some(p => p.is_verified_published || p.status === '已发布' || p.status === '已手动发布' || p.status === '发布成功');
      const isVerified = Boolean(r.is_verified_published || hasVerifiedPubInfo);

      // 核心拦截：如果源文件已被清理/不存在，且未在平台成功发布，彻底不进入成片池！
      if (!fileExists && !isVerified) return;
      seen.add(key);

      pool.push({
        job_id: jid,
        result_index: idx,
        video_path: vp,
        title: title || '短视频成片',
        synthesized_at: r.synthesized_at || job.updated_at || job.created_at || '',
        file_exists: fileExists,
        published_info: Array.isArray(r.published_info) ? r.published_info : [],
        quality_confirmed: Boolean(r.quality_confirmed),
        materials_written_off: Boolean(r.materials_written_off),
        raw: Object.assign({}, r, {
          job_id: jid,
          result_index: idx,
          name: title || r.name || '短视频成片',
          title: title || r.title || '短视频成片',
          video_path: vp,
          file_exists: fileExists,
          synthesized_at: r.synthesized_at || job.updated_at || job.created_at || '',
          quality_confirmed: Boolean(r.quality_confirmed),
          materials_written_off: Boolean(r.materials_written_off)
        })
      });
    });
  });

  // 2. 扫描 tasks 中独立存在的成片（如历史直接导入或独立任务）
  tasks.forEach(t => {
    if (!t || t.deleted) return;
    const vp = t.video_path ? String(t.video_path).trim() : '';
    const title = (t.title || '').trim();
    const key = vp || title;
    if (!key || seen.has(key)) return;

    const isVerified = (t.status === '已发布' || t.status === '已手动发布');
    const isPlatformSched = (t.status === '平台定时发布中');
    const fileExists = t.file_exists !== false && (vp ? true : false);
    // 待发布但文件不存在/已删除的孤儿任务，严禁纳入成片池
    if (!isVerified && !isPlatformSched && (!fileExists || !vp)) return;
    seen.add(key);

    const taskMedia = t.media || (t.media_id ? { url: '/media/' + t.media_id, media_id: t.media_id } : null);
    const taskMediaId = t.media_id || taskMedia?.media_id || '';
    const taskPoster = t.poster_url || t.cover_url || (t.poster_id ? ('/media/' + t.poster_id) : '') || '';

    const syntheticRaw = {
      name: title || '发布任务成片',
      title: title || '发布任务成片',
      video_path: vp,
      media: taskMedia,
      media_id: taskMediaId,
      poster_url: taskPoster,
      description: t.description || t.copywriting || '',
      topic: t.topic || '',
      success: true,
      file_exists: vp ? true : false,
      synthesized_at: t.created_at || t.updated_at || '',
      quality_confirmed: Boolean(t.quality_confirmed),
      materials_written_off: Boolean(t.materials_written_off),
      published_info: (t.status === '已发布' || t.status === '已手动发布') ? [{
        platform: t.platform,
        account_name: t.account_name,
        published_at: t.published_at || t.updated_at || t.created_at,
        publish_url: t.publish_url || t.result_path
      }] : [],
      job_id: t.job_id || '',
      result_index: t.result_index !== undefined ? t.result_index : -1,
      target_account_id: t.account_id || '',
      target_account_name: t.account_name || '',
      publish_time: t.publish_time || ''
    };

    pool.push({
      job_id: t.job_id || '',
      result_index: t.result_index !== undefined ? t.result_index : -1,
      video_path: vp,
      media: taskMedia,
      media_id: taskMediaId,
      poster_url: taskPoster,
      title: title || '发布任务成片',
      synthesized_at: t.created_at || t.updated_at || '',
      file_exists: vp ? true : false,
      published_info: syntheticRaw.published_info,
      quality_confirmed: Boolean(t.quality_confirmed),
      materials_written_off: Boolean(t.materials_written_off),
      raw: syntheticRaw
    });
  });

  // 3. 关联任务并判定状态
  pool.forEach(v => {
    const vp = v.video_path;
    const vt = v.title;
    const relatedTasks = tasks.filter(t => {
      if (!t) return false;
      const tVp = t.video_path ? String(t.video_path).trim() : '';
      const tTitle = (t.title || '').trim();
      if (vp && tVp && (vp === tVp || vp.endsWith(tVp) || tVp.endsWith(vp))) return true;
      if (vt && tTitle && vt === tTitle) return true;
      return false;
    });

    v.tasks = relatedTasks;

    // 状态双向联动：如果关联任务或 job 原始记录中任一标为已确认/已核销，同步传播到 v 及 v.raw
    const taskConfirmed = relatedTasks.some(t => t.quality_confirmed || t.materials_written_off);
    if (taskConfirmed || v.quality_confirmed || v.materials_written_off || v.raw?.quality_confirmed || v.raw?.materials_written_off) {
      v.quality_confirmed = true;
      v.materials_written_off = true;
      if (v.raw) {
        v.raw.quality_confirmed = true;
        v.raw.materials_written_off = true;
      }
    }

    // 判定发布状态：时序仲裁版本判断（如果成片合成时间明显晚于历史发布/定时任务时间，说明当前成片是新压制重构的全新版本，严禁错误继承上一版本的已发布/定时状态）
    const parseTs = (val) => {
      if (!val) return 0;
      if (typeof val === 'number') return val > 1e11 ? val : val * 1000;
      const s = String(val).trim().replace(' ', 'T');
      const t = new Date(s).getTime();
      return isNaN(t) ? 0 : t;
    };
    const synthTs = parseTs(v.synthesized_at || v.raw?.synthesized_at);

    // 1. 平台已发布（平台已正式发布，拿到了播放链接与视频 ID）
    const pubTask = relatedTasks.find(t => {
      if (!(t.status === '已发布' || t.status === '已手动发布' || t.status === '发布成功')) return false;
      const taskPubAt = t.published_at || t.updated_at || t.created_at;
      const pubTs = parseTs(taskPubAt);
      if (synthTs && pubTs && synthTs > pubTs + 60000) return false;
      return true;
    });

    const verifiedPubRecords = (Array.isArray(v.published_info) ? v.published_info : []).filter(p => {
      if (!(p.is_verified_published || p.status === '已发布' || p.status === '已手动发布' || p.status === '发布成功')) return false;
      const pTs = parseTs(p.published_at || p.updated_at || p.created_at);
      if (synthTs && pTs && synthTs > pTs + 60000) return false;
      return true;
    });
    const hasVerifiedPubInfo = verifiedPubRecords.length > 0;

    let isRawVerifiedValid = Boolean(v.raw && v.raw.is_verified_published);
    if (isRawVerifiedValid && synthTs) {
      const rawPubTs = parseTs(v.raw.actual_published_at || v.raw.published_at);
      if (rawPubTs && synthTs > rawPubTs + 60000) {
        isRawVerifiedValid = false;
      }
    }
    const isVerifiedPub = Boolean(pubTask || hasVerifiedPubInfo || isRawVerifiedValid);

    // 2. 平台定时中（已经通过 8899 发布到平台定时任务，但平台实际还未正式发布上线，处于排期阶段）
    const schedTask = relatedTasks.find(t => {
      if (t.status !== '平台定时发布中') return false;
      // 注意：必须使用任务创建/更新调度时间，不能使用未来排期的 publish_time / scheduled_publish_time！
      const schedAt = t.scheduled_at || t.updated_at || t.created_at;
      const schedTs = parseTs(schedAt);
      if (synthTs && schedTs && synthTs > schedTs + 60000) return false;
      return true;
    });
    const schedPubRecords = (Array.isArray(v.published_info) ? v.published_info : []).filter(p => {
      if (!(p.is_platform_scheduled || p.status === '平台定时发布中')) return false;
      const pTs = parseTs(p.scheduled_at || p.updated_at || p.created_at);
      if (synthTs && pTs && synthTs > pTs + 60000) return false;
      return true;
    });
    const hasSchedPubInfo = schedPubRecords.length > 0;

    let isRawSchedValid = Boolean(v.raw && v.raw.is_platform_scheduled);
    if (isRawSchedValid && synthTs) {
      const rawSchedTs = parseTs(v.raw.scheduled_at || v.raw.updated_at || v.raw.created_at);
      if (rawSchedTs && synthTs > rawSchedTs + 60000) {
        isRawSchedValid = false;
      }
    }
    const isPlatformSched = !isVerifiedPub && Boolean(schedTask || hasSchedPubInfo || isRawSchedValid);

    if (isVerifiedPub) {
      v.is_verified_published = true;
      v.is_platform_scheduled = false;
      v.is_published = true;
      v.is_pending = false;
      v.is_failed = false;
      v.is_abandon = false;

      // 提取平台实际发布时间（必须是真正已发布记录的时间，严禁取待发布任务的创建时间）
      const actualPubAt = pubTask?.published_at
        || (hasVerifiedPubInfo ? verifiedPubRecords[0]?.published_at : '')
        || v.raw?.actual_published_at
        || pubTask?.updated_at || '';
      v.actual_published_at = actualPubAt;
      v.raw.actual_published_at = actualPubAt;
      v.raw.is_verified_published = true;
      v.raw.is_platform_scheduled = false;
      v.raw.status = '平台已发布';
      v.raw.publish_time = ''; // 彻底废弃旧排期定时，禁止覆盖已发布卡片

      // 补齐发布信息与视频 ID
      if (!v.raw.published_info || !v.raw.published_info.length) {
        v.raw.published_info = relatedTasks.filter(t => t.status === '已发布' || t.status === '已手动发布').map(t => ({
          platform: t.platform,
          account_name: t.account_name,
          published_at: t.published_at || t.updated_at || t.created_at,
          publish_url: t.publish_url || t.result_path,
          video_id: t.video_id || ''
        }));
      }
      if (pubTask) {
        if (!v.raw.target_account_name) v.raw.target_account_name = pubTask.account_name;
        if (!v.raw.target_account_id) v.raw.target_account_id = pubTask.account_id;
      }
    } else if (isPlatformSched) {
      v.is_platform_scheduled = true;
      v.is_verified_published = false;
      v.is_published = true; // 属于通过 8899 发出的发布体系
      v.is_pending = false;  // 不再是待发布草稿
      v.is_failed = false;
      v.is_abandon = false;

      const schedTime = schedTask?.scheduled_publish_time || schedTask?.publish_time || schedTask?.scheduled_at
        || v.raw?.scheduled_publish_time || v.raw?.publish_time || '';
      v.scheduled_publish_time = schedTime;
      v.raw.scheduled_publish_time = schedTime;
      v.raw.is_platform_scheduled = true;
      v.raw.is_verified_published = false;
      v.raw.status = '平台定时中(未正式发布)';
      if (schedTask) {
        v.raw.target_account_name = schedTask.account_name || v.raw.target_account_name;
        v.raw.target_account_id = schedTask.account_id || v.raw.target_account_id;
        v.raw.platform = schedTask.platform || v.raw.platform;
        v.raw.publish_time = schedTime;
      }
    } else {
      v.is_verified_published = false;
      v.is_platform_scheduled = false;
      v.is_published = false;
      if (v.raw) {
        v.raw.is_verified_published = false;
        v.raw.is_platform_scheduled = false;
        v.raw.actual_published_at = '';
        if (synthTs) {
          v.raw.published_info = (Array.isArray(v.raw.published_info) ? v.raw.published_info : []).filter(p => {
            const pTs = parseTs(p.published_at || p.updated_at || p.created_at);
            return pTs && pTs > synthTs - 60000;
          });
        }
      }

      // 仅针对当前版本（或有效时序）的任务检查状态
      const currentTasks = relatedTasks.filter(t => {
        const taskTs = parseTs(t.updated_at || t.created_at);
        if (synthTs && taskTs && synthTs > taskTs + 60000) return false;
        return true;
      });

      v.is_failed = currentTasks.some(t => t.status === '发布失败' || t.status === '浏览器发布失败');
      v.is_abandon = !v.is_failed && currentTasks.some(t => t.status === '放弃发布');

      // 核心合格核销铁律（需求4）：核销后的视频才能进入成片快速发布与排期！
      const isConfirmed = Boolean(v.quality_confirmed || v.materials_written_off || v.raw?.quality_confirmed || v.raw?.materials_written_off);
      const hasPendingTasks = currentTasks.some(t => t.status === '待发布' || t.status === '发布中' || t.status === '排期中' || t.status === 'pending' || t.status === '执行中');

      // 只有合格核销通过的成片，才能标记为 is_pending 供快速发布与排期
      v.is_pending = isConfirmed && !v.is_failed && !v.is_abandon && (hasPendingTasks || (Boolean(latestJobId) && v.job_id === latestJobId));
      v.is_pending_writeoff = !isConfirmed && !v.is_verified_published && !v.is_platform_scheduled && !v.is_failed && !v.is_abandon;

      if (v.is_failed) {
        v.raw.status = '发布失败';
      } else if (v.is_abandon) {
        v.raw.status = '放弃发布';
      } else if (v.is_pending) {
        const isScheduled = currentTasks.some(t => t.status === '排期中');
        v.raw.status = isScheduled ? '排期中' : '待发布';
        const activeTask = currentTasks.find(t => t.status === '待发布' || t.status === '发布中' || t.status === '排期中' || t.status === 'pending');
        if (activeTask) {
          if (!v.raw.target_account_name) v.raw.target_account_name = activeTask.account_name;
          if (!v.raw.target_account_id) v.raw.target_account_id = activeTask.account_id;
          if (activeTask.publish_time) v.raw.publish_time = activeTask.publish_time;
        }
        v.raw.related_tasks = currentTasks;
        v.related_tasks = currentTasks;
      } else if (v.is_pending_writeoff) {
        v.raw.status = '待核销';
      }
    }

    // 3. 部分平台待发布：某些账号已定时/已发布，但仍有账号的任务停在待发布
    //    —— 这类成片继续出现在「待发布」里，一键发布只发还没发的账号
    v.is_partial_pending = false;
    v.pending_account_ids = [];
    v.pending_tasks = [];
    if (v.is_verified_published || v.is_platform_scheduled) {
      const doneStatuses = ['平台定时发布中', '已发布', '已手动发布', '发布成功', '发布结果不明'];
      const pendingStatuses = ['待发布', '发布中', '排期中', 'pending'];
      const curTasks = relatedTasks.filter(t => {
        const taskTs = parseTs(t.updated_at || t.created_at);
        if (synthTs && taskTs && synthTs > taskTs + 60000) return false;
        return true;
      });
      const doneIds = new Set(curTasks.filter(t => doneStatuses.includes(t.status)).map(t => t.account_id).filter(Boolean));
      const partialTasks = curTasks.filter(t => pendingStatuses.includes(t.status) && t.account_id && !doneIds.has(t.account_id));
      const isConfirmedP = Boolean(v.quality_confirmed || v.materials_written_off || v.raw?.quality_confirmed || v.raw?.materials_written_off);
      if (partialTasks.length && isConfirmedP) {
        v.is_partial_pending = true;
        v.is_pending = true;
        v.pending_tasks = partialTasks;
        v.pending_account_ids = [...new Set(partialTasks.map(t => t.account_id))];
        const doneNames = curTasks.filter(t => doneStatuses.includes(t.status))
          .map(t => (isWechatPlatform(t.platform) ? '视频号' : '抖音') + (t.status === '平台定时发布中' ? '已定时' : '已发布'));
        v.partial_done_label = [...new Set(doneNames)].join('、');
        v.partial_pending_label = [...new Set(partialTasks.map(t => isWechatPlatform(t.platform) ? '视频号' : '抖音'))].join('、');
      }
    }
  });

  return pool.filter(v => {
    if (!v) return false;
    const fileMissing = v.file_exists === false || (!v.video_path && !v.raw?.media?.url);
    if (fileMissing && !v.is_verified_published) return false;
    return true;
  });
}

// 部分平台待发布：生成一份按「待发布」处理的卡片数据，只带还没发的账号
function fastMixPartialPendingCopy(v) {
  const rawCopy = Object.assign({}, v.raw);
  const pt = (v.pending_tasks || [])[0] || {};
  rawCopy.related_tasks = v.tasks || [];
  rawCopy.quality_confirmed = Boolean(v.quality_confirmed || v.raw?.quality_confirmed);
  rawCopy.materials_written_off = Boolean(v.materials_written_off || v.raw?.materials_written_off);
  rawCopy.is_partial_pending = true;
  rawCopy.is_verified_published = false;
  rawCopy.is_platform_scheduled = false;
  rawCopy.pending_account_ids = (v.pending_account_ids || []).slice();
  rawCopy.pending_tasks = (v.pending_tasks || []).slice();
  rawCopy.partial_done_label = v.partial_done_label || '';
  rawCopy.partial_pending_label = v.partial_pending_label || '';
  rawCopy.publish_time = pt.publish_time || pt.scheduled_publish_time || '';
  rawCopy.scheduled_publish_time = '';
  rawCopy.actual_published_at = '';
  if ((v.pending_tasks || []).length === 1) {
    rawCopy.task_id = pt.task_id || pt.id || rawCopy.task_id;
    rawCopy.target_account_id = pt.account_id || rawCopy.target_account_id;
    rawCopy.target_account_name = pt.account_name || rawCopy.target_account_name;
    rawCopy.platform = pt.platform || rawCopy.platform;
  }
  rawCopy.status = `部分平台待发布（${rawCopy.partial_done_label || '其他平台已处理'}）`;
  return rawCopy;
}

// 依据当前筛选条件，实时联动渲染成片大卡片网格
function fastMixRenderCurrentFilterVideos() {
  const box = document.getElementById('fastMixResults');
  if (!box) return;

  const pool = fastMixGetUnifiedVideoPool();
  const filter = FAST_MIX_TASK_FILTER || '待发布';

  let filtered = pool;
  if (filter === '待发布') {
    filtered = pool.filter(v => v.is_pending);
  } else if (filter === '已发布') {
    filtered = pool.filter(v => v.is_verified_published || v.is_platform_scheduled);
  } else if (filter === '平台定时中' || filter === '平台定时发布中') {
    filtered = pool.filter(v => v.is_platform_scheduled);
  } else if (filter === '平台已发布') {
    filtered = pool.filter(v => v.is_verified_published);
  } else if (filter === '发布失败') {
    filtered = pool.filter(v => v.is_failed);
  } else if (filter === '放弃发布') {
    filtered = pool.filter(v => v.is_abandon);
  } else if (filter === '待核销') {
    filtered = pool.filter(v => !(v.quality_confirmed || v.materials_written_off));
  } else if (filter === 'all') {
    filtered = pool;
  }

  if (!filtered.length) {
    const filterName = filter === 'all' ? '全部' : `「${filter}」`;
    safeSetHTML(box, `
      <div style="grid-column:1/-1; text-align:center; padding:36px 20px; background:rgba(30,41,59,.3); border-radius:12px; border:1px dashed var(--border); color:var(--dim)">
        <div style="font-size:32px; margin-bottom:8px">📭</div>
        <div style="font-size:14px; font-weight:600; color:var(--text)">暂无${filterName}视频成片</div>
        <div style="font-size:12px; margin-top:4px; color:var(--dim)">可在上方切换筛选条件，或在「手工出片」中生成新的短视频</div>
      </div>
    `);
    const existingCard = box.querySelector('#fastMixBatchPublishCard');
    if (existingCard) existingCard.remove();
    window._fastMixCurrentResults = [];
    return;
  }

  const resultsToRender = filtered.map(v => {
    if (filter === '待发布' && v.is_partial_pending) return fastMixPartialPendingCopy(v);
    const rawCopy = Object.assign({}, v.raw);
    rawCopy.related_tasks = v.tasks || [];
    rawCopy.quality_confirmed = Boolean(v.quality_confirmed || v.raw?.quality_confirmed);
    rawCopy.materials_written_off = Boolean(v.materials_written_off || v.raw?.materials_written_off);
    if (v.is_verified_published) {
      rawCopy.status = '平台已发布';
      rawCopy.is_verified_published = true;
      rawCopy.is_platform_scheduled = false;
      rawCopy.actual_published_at = v.actual_published_at;
      rawCopy.publish_time = '';
    } else if (v.is_platform_scheduled) {
      rawCopy.status = '平台定时中(未正式发布)';
      rawCopy.is_platform_scheduled = true;
      rawCopy.is_verified_published = false;
      rawCopy.scheduled_publish_time = v.scheduled_publish_time;
      rawCopy.publish_time = v.scheduled_publish_time;
    } else if (v.is_pending) {
      const isSched = (v.tasks || []).some(t => t.status === '排期中');
      rawCopy.status = isSched ? '排期中' : (rawCopy.publish_time ? '待发布(建议定时)' : '待发布');
    } else if (v.is_failed) {
      rawCopy.status = '发布失败';
    } else if (v.is_abandon) {
      rawCopy.status = '放弃发布';
    }
    return rawCopy;
  });
  const latestJobId = filtered[0]?.job_id || '';
  fastMixRenderResults(resultsToRender, latestJobId);
}

// 兼容旧调用入口
function fastMixRenderLatestCompletedJob() {
  fastMixRenderCurrentFilterVideos();
}

// 从前端内存状态中剔除已删除的视频及其关联发布任务与混剪记录
function fastMixRemoveVideoFromState(item) {
  if (!item) return;
  const vp = item.video_path ? String(item.video_path).trim() : '';
  const itemTitle = (item.name || item.title || '').trim();
  const jid = String(item.job_id || '');
  const rIdx = item.result_index;

  // 1. 从 MATRIX_STATE.tasks 剔除
  if (Array.isArray(MATRIX_STATE.tasks)) {
    MATRIX_STATE.tasks = MATRIX_STATE.tasks.filter(t => {
      if (!t) return false;
      const tVp = t.video_path ? String(t.video_path).trim() : '';
      const tTitle = (t.title || '').trim();
      if (vp && tVp && (vp === tVp || vp.endsWith(tVp) || tVp.endsWith(vp))) return false;
      if (itemTitle && tTitle && tTitle === itemTitle) return false;
      if (jid && String(t.job_id || '') === jid && rIdx !== undefined && rIdx >= 0 && t.result_index === rIdx) return false;
      return true;
    });
  }

  // 2. 从 MATRIX_STATE.mix_jobs 剔除（支持双向 title 与 video_path 匹配）
  if (MATRIX_STATE.mix_jobs && typeof MATRIX_STATE.mix_jobs === 'object') {
    const jobs = Array.isArray(MATRIX_STATE.mix_jobs) ? MATRIX_STATE.mix_jobs : Object.values(MATRIX_STATE.mix_jobs);
    jobs.forEach(j => {
      if (!j || !j.result || !Array.isArray(j.result.results)) return;
      if (jid && String(j.id || j.job_id || '') === jid) {
        if (rIdx !== undefined && rIdx >= 0 && rIdx < j.result.results.length) {
          j.result.results.splice(rIdx, 1);
        } else {
          j.result.results = j.result.results.filter(r => {
            const rVp = r.video_path ? String(r.video_path).trim() : '';
            const rTitle = (r.name || r.title || '').trim();
            if (vp && rVp && (vp === rVp || vp.endsWith(rVp) || rVp.endsWith(vp))) return false;
            if (itemTitle && rTitle && rTitle === itemTitle) return false;
            return true;
          });
        }
      } else {
        j.result.results = j.result.results.filter(r => {
          const rVp = r.video_path ? String(r.video_path).trim() : '';
          const rTitle = (r.name || r.title || '').trim();
          if (vp && rVp && (vp === rVp || vp.endsWith(rVp) || rVp.endsWith(vp))) return false;
          if (itemTitle && rTitle && rTitle === itemTitle) return false;
          return true;
        });
      }
    });
  }

  // 3. 从 window._fastMixCurrentResults 剔除
  if (Array.isArray(window._fastMixCurrentResults)) {
    window._fastMixCurrentResults = window._fastMixCurrentResults.filter(r => {
      const rVp = r.video_path ? String(r.video_path).trim() : '';
      const rTitle = (r.name || r.title || '').trim();
      if (vp && rVp && (vp === rVp || vp.endsWith(rVp) || rVp.endsWith(vp))) return false;
      if (itemTitle && rTitle && rTitle === itemTitle) return false;
      if (jid && String(r.job_id || '') === jid && rIdx !== undefined && rIdx >= 0 && r.result_index === rIdx) return false;
      return true;
    });
  }
}

// v10.30.3：拉今日编排最近 run 的成片，合并进「📦 生成结果」模块（fastMixResults），
// 让辉哥在混剪发布页也能看到今日编排产出的视频（只显示成功成片）。
async function fastMixMergeDailyOpsResults() {
  const box = document.getElementById('fastMixResults');
  if (!box) return;
  try {
    const res = await api('daily_video_workflow_status');
    if (!res || !res.success || !res.run) return;
    const run = res.run;
    const job0 = (run.jobs || [])[0] || {};
    const results = (job0.result && Array.isArray(job0.result.results)) ? job0.result.results : [];
    const ok = results.filter(r => r && r.success);
    if (!ok.length) return;
    // 已有手工出片结果时不覆盖，只在末尾追加今日编排来源；避免重复渲染用标记去重
    if (box.dataset.dailyOpsMerged === run.run_id) return;
    box.dataset.dailyOpsMerged = run.run_id;
    const rowsHtml = ok.map((r, i) => {
      const vp = r.video_path || '';
      const name = r.name || r.title || `视频${i + 1}`;
      const topicStr = dailyVideoFormatTopics(r.topic || ((run.rows || [])[results.indexOf(r)] && (run.rows || [])[results.indexOf(r)].topic));
      const voiceLabel = getVoiceLabel(r.voice_role || r.voice || '');
      const voiceHtml = voiceLabel ? `<span style="font-size:10px; color:#666; margin-left:4px;">🎙️ ${escapeHtml(voiceLabel)}</span>` : '';
      const synthTime = r.synthesized_at || r.created_at || r.updated_at || '';
      return `
      <div class="result-card">
        <b>${escapeHtml(name)}</b>${voiceHtml}
        <span style="font-size:11px; padding:1px 6px; border-radius:8px; background:rgba(139,92,246,.18); color:#c4b5fd; margin-left:6px">今日编排</span>
        <span style="font-size:11px; color:#6ee7b7">${escapeHtml(r.status || '生成成功')}</span>
        ${synthTime ? `<span style="padding:1px 6px; border-radius:5px; background:rgba(34,211,238,.16); color:#22d3ee; font-size:11px; font-weight:700; margin-left:6px; font-family:ui-monospace,Menlo,Consolas,monospace">🎬 合成时间：${escapeHtml(synthTime)}</span>` : ''}
        ${vp ? `<div class="dim" style="font-family:monospace; font-size:11px; word-break:break-all; margin-top:4px">文件：${escapeHtml(vp)}</div>` : ''}
        <div class="action-bar" style="gap:6px; margin-top:8px">
          ${vp ? `<button class="btn btn-secondary btn-small" data-dops-open="${escapeHtml(vp)}">📂 打开文件夹</button>` : ''}
          ${vp ? `<button class="btn btn-secondary btn-small" data-dops-download="${escapeHtml(vp)}">⬇️ 下载视频</button>` : ''}
          <button class="btn btn-primary btn-small" data-dops-copy="${escapeHtml((name + ' ' + topicStr).trim())}">📋 抖音标题+话题</button>
          <button class="btn btn-secondary btn-small" data-dops-copy="${escapeHtml(name + '\n' + topicStr)}">视频号标题↵话题</button>
          <button class="btn btn-secondary btn-small" data-dops-copy="${escapeHtml(name)}">仅标题</button>
          <button class="btn btn-secondary btn-small" data-dops-copy="${escapeHtml(topicStr)}">仅话题</button>
        </div>
      </div>`;
    }).join('');
    // 分组标题 + 追加（不清空已有手工结果）
    const groupHeader = `<div style="grid-column:1/-1; margin:6px 0; padding:6px 10px; background:rgba(139,92,246,.08); border-left:3px solid #8b5cf6; border-radius:4px; font-size:13px; font-weight:600; color:#c4b5fd">🗓️ 今日编排成片 · ${ok.length} 条</div>`;
    box.insertAdjacentHTML('beforeend', groupHeader + rowsHtml);
    box.querySelectorAll('[data-dops-open]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const p = btn.getAttribute('data-dops-open');
        const r = await api('open_folder', { path: p });
        if (r && !r.success) showToast(r.error || '打开失败', 'error');
      });
    });
    box.querySelectorAll('[data-dops-download]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const p = btn.getAttribute('data-dops-download');
        btn.disabled = true;
        const oldText = btn.innerHTML;
        safeSetHTML(btn, '<span class="spinner"></span> 下载中...');
        try {
          const res = await api('media_download_link', { path: p });
          if (res && res.success && res.url) {
            const a = document.createElement('a');
            a.href = res.url;
            a.download = res.name || '';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            showToast('已开始下载', 'success');
          } else {
            showToast((res && res.error) || '生成下载链接失败', 'error');
          }
        } catch (e) {
          showToast('下载异常：' + (e.message || e), 'error');
        } finally {
          if (btn.isConnected) {
            btn.disabled = false;
            safeSetHTML(btn, oldText);
          }
        }
      });
    });
    box.querySelectorAll('[data-dops-copy]').forEach(btn => {
      btn.addEventListener('click', () => dailyVideoCopyText(btn.getAttribute('data-dops-copy') || ''));
    });
  } catch (_) { /* 静默：今日编排无 run 时不影响混剪发布页 */ }
}

function dailyVideoRenderMaterialCount() {
  const el = document.getElementById('dailyVideoMaterialCount');
  if (!el) return;
  const items = (MATRIX_STATE.materials && MATRIX_STATE.materials.items) || [];
  const valid = items.filter(i => i.path && i.selected !== false).length;
  el.textContent = String(valid);
  // Add success class when there are available materials
  const metricCard = el.closest('.metric-card');
  if (metricCard) {
    if (valid > 0) {
      metricCard.classList.add('success');
    } else {
      metricCard.classList.remove('success');
    }
  }
}

function dailyVideoWorkflowLabel(status) {
  return ({
    starting: '启动中',
    running: '生成中',
    awaiting_ai_media_confirmation: 'AI素材待人工确认（手动兜底模式）',
    completed: '已完成',
    failed: '失败',
    partial_failed: '部分失败',
    interrupted: '服务中断',
  })[status] || '未启动';
}


// 从后端 run.daily_plan 渲染"目标产量 / 真实素材 / AI 二创 / 真实档案素材"四个指标卡；
// run 缺失时读独立 action 兜底获取当前 DAILY_TOTAL/REAL/AI 常量。
async function dailyVideoRenderTargets(run) {
  const totalEl = document.getElementById('dailyVideoTargetTotal');
  const realEl = document.getElementById('dailyVideoTargetReal');
  const aiEl = document.getElementById('dailyVideoTargetAi');
  const realProfileEl = document.getElementById('dailyVideoRealProfileCount');
  if (!totalEl && !realEl && !aiEl && !realProfileEl) return;
  let plan = (run && run.daily_plan) ? run.daily_plan : null;
  // 无论 run 有没有 daily_plan，都要拉最新 plan 以获取 real_profile_media_count（run 里不含此字段）
  try {
    const res = await api('daily_video_workflow_plan');
    const p = (res && res.plan) || {};
    if (!plan) plan = p;
    // 把 real_profile_media_count 合并进 plan
    plan = Object.assign({}, plan, { real_profile_media_count: p.real_profile_media_count });
    if (res.path_config) applyMixPathConfigToUI(res.path_config);
  } catch (e) { /* 忽略，落到占位 */ }
  if (totalEl) totalEl.textContent = (plan && plan.total != null) ? String(plan.total) : '-';
  if (realEl) realEl.textContent = (plan && plan.real_resource_or_demand != null) ? String(plan.real_resource_or_demand) : '-';
  if (aiEl) aiEl.textContent = (plan && plan.ai_asr_recreation != null) ? String(plan.ai_asr_recreation) : '-';
  if (realProfileEl) realProfileEl.textContent = (plan && plan.real_profile_media_count != null) ? String(plan.real_profile_media_count) : '-';
}

function collectMixPathConfigFromUI() {
  const vr = document.getElementById('mixPathVoiceRole')?.value || '';
  return {
    real_count: Math.max(0, Math.min(3, parseInt(document.getElementById('mixPathRealCount')?.value, 10) || 0)),
    ai_count: Math.max(0, Math.min(3, parseInt(document.getElementById('mixPathAiCount')?.value, 10) || 0)),
    real_cover: {
      cover_type: document.getElementById('mixPathRealCover')?.value || 'poster',
      ending_type: document.getElementById('mixPathRealEnding')?.value || 'remotion',
    },
    ai_cover: {
      cover_type: (document.getElementById('mixPathAiCover')?.value === 'poster' ? 'auto' : (document.getElementById('mixPathAiCover')?.value || 'auto')),
      ending_type: (document.getElementById('mixPathAiEnding')?.value === 'remotion' ? 'auto' : (document.getElementById('mixPathAiEnding')?.value || 'auto')),
    },
    unique_materials_per_video: true,
    voice_role_id: vr,
    source_credibility_threshold: parseFloat(document.getElementById('mixPathCredThreshold')?.value || 0.4) || 0.4,
    real_policy_issue_base: parseInt(document.getElementById('mixPathRealPolicyBase')?.value || 0) || 0,
    ai_policy_issue_base: parseInt(document.getElementById('mixPathAiPolicyBase')?.value || 0) || 0,
    real_poster_number_base: parseInt(document.getElementById('mixPathRealPosterBase')?.value || 0) || 0,
    ai_poster_number_base: parseInt(document.getElementById('mixPathAiPosterBase')?.value || 0) || 0,
    require_ai_media_confirmation: false,  // 「要求手动确认」开关已移除，默认自动确认合成
  };
}

function applyMixPathConfigToUI(cfg) {
  if (!cfg) return;
  const set = (id, v) => { const el = document.getElementById(id); if (el && v != null) el.value = v; };
  set('mixPathRealCount', cfg.real_count);
  set('mixPathAiCount', cfg.ai_count);
  set('mixPathRealCover', (cfg.real_cover || {}).cover_type);
  set('mixPathRealEnding', (cfg.real_cover || {}).ending_type);
  set('mixPathAiCover', (cfg.ai_cover || {}).cover_type);
  set('mixPathAiEnding', (cfg.ai_cover || {}).ending_type);
  set('mixPathVoiceRole', cfg.voice_role_id || 'random');
  set('mixPathCredThreshold', cfg.source_credibility_threshold || 0.4);
  set('mixPathRealPolicyBase', cfg.real_policy_issue_base || 0);
  set('mixPathAiPolicyBase', cfg.ai_policy_issue_base || 0);
  set('mixPathRealPosterBase', cfg.real_poster_number_base || 0);
  set('mixPathAiPosterBase', cfg.ai_poster_number_base || 0);
}

async function saveMixDailyPathConfig() {
  try {
    const config = collectMixPathConfigFromUI();
    if (config.real_count + config.ai_count < 1) {
      showToast('真实 + AI 路径数量之和至少为 1', 'error');
      return;
    }
    const res = await api('save_daily_path_config', { config });
    if (res && res.success) {
      applyMixPathConfigToUI(res.config);
      showToast('双路径配置已保存', 'success');
      dailyVideoRenderTargets({});
    } else {
      showToast(res?.error || '保存失败', 'error');
    }
  } catch (e) {
    showToast('保存失败: ' + (e.message || e), 'error');
  }
}

async function loadDailyVoiceRoles() {
  try {
    const res = await api('list_voice_roles', { group: 'all' });
    const sel = document.getElementById('mixPathVoiceRole');
    if (!sel) return;
    const current = sel.value || 'random';
    sel.innerHTML = '';
    // 默认随机可用
    const randOpt = document.createElement('option');
    randOpt.value = 'random';
    randOpt.textContent = '🎲 随机可用音色（推荐）';
    if (current === 'random' || !current) randOpt.selected = true;
    sel.appendChild(randOpt);

    (res.voices || res || []).forEach(v => {
      const opt = document.createElement('option');
      opt.value = v.id;
      opt.textContent = (v.name || v.id) + (v.use_sovits ? ' (本地克隆)' : ' (云端)');
      if (v.id === current) opt.selected = true;
      sel.appendChild(opt);
    });
  } catch (e) {
    console.warn('load voice roles failed', e);
    showToast('音色列表加载失败：' + (e.message || e) + '（将只保留随机可用选项）', 'warning');
  }
}

async function checkVoiceLibraryFromDaily() {
  try {
    const res = await api('check_voice_library');
    if (res && res.report) {
      const r = res.report;
      const msg = `总${r.total_roles}个 · Edge可用${r.edge_available} · Sovits可用${r.sovits_ready} · 服务在线:${r.sovits_server_online}`;
      showToast(msg, r.sovits_ready > 0 ? 'success' : 'info');
      console.log('Voice library report:', r);
    }
  } catch (e) {
    showToast('检查失败', 'error');
  }
}

async function startSovitsEngine() {
  const btns = document.querySelectorAll('button');
  try {
    showToast('正在启动 GPT-SoVITS ... (首次可能需要30-40秒)', 'info');
    const res = await api('start_sovits', { force: true });
    if (res && res.success) {
      showToast(res.message || 'Sovits 已启动', 'success');
      // 刷新音色列表（现在四川音色可能可用）
      await loadDailyVoiceRoles();
      fastMixRenderVoices && fastMixRenderVoices();
    } else {
      showToast(res?.message || '启动失败，请查看终端日志', 'error');
    }
    console.log('Sovits start result:', res);
  } catch (e) {
    showToast('启动请求异常: ' + (e.message || e), 'error');
  }
}

async function testRandomSfx() {
  try {
    const res = await api('test_sfx');
    if (res && res.success) {
      const names = (res.picked || []).map(p => p.split('/').pop());
      showToast('随机SFX采样：' + (names.join(', ') || '已生成'), 'success');
      console.log('SFX test result:', res);
    } else {
      showToast('随机音效已就绪。下次合成自动注入。', 'info');
    }
  } catch (e) {
    showToast('随机音效已就绪（下次合成生效）', 'info');
  }
}

function dailyVideoRenderAiMediaReview(run) {
  const box = document.getElementById('dailyVideoAiMediaReview');
  if (!box) return;
  const items = ((run || {}).ai_media || {}).items || [];
  if ((run || {}).status !== 'awaiting_ai_media_confirmation' || !items.length) {
    box.style.display = 'none';
    box.innerHTML = '';
    const statsBox = document.getElementById('visualAuditStats');
    if (statsBox) statsBox.style.display = 'none';
    return;
  }
  // 手动兜底模式：显示三大素材库素材确认面板
  box.style.display = 'block';
  // 自动刷新视觉审计统计
  refreshVisualAuditStats().catch(()=>{});

  const durEval = ((run || {}).ai_media || {}).duration_eval || {};
  const rows = (run || {}).rows || [];
  const fallbackVoDur = rows.reduce((acc, r) => acc + Number(((r || {}).raw || {}).estimated_voiceover_duration || 25), 0) || 25;
  const totalVoDur = Number(durEval.total_voiceover_duration || fallbackVoDur || 25);
  box.dataset.totalVoiceoverDuration = String(totalVoDur);

  safeSetHTML(box, `
    <div style="border:2px solid rgba(45,212,191,.45); border-radius:10px; padding:14px; background:rgba(45,212,191,.06)">
      <div style="display:flex; justify-content:space-between; gap:12px; align-items:center; flex-wrap:wrap; margin-bottom:10px">
        <div>
          <div style="font-weight:800; color:#5eead4; margin-bottom:4px">三大素材库实拍视频/图片待人工确认（手动兜底模式）</div>
          <div style="font-size:12px; color:var(--dim)">请审核三大素材库抓取的实拍素材：取消勾选不合格素材后，可点击「再次拉取补充不合格素材」自动补齐时长缺口后再进入合成；取消选中的素材将被永久拉黑并沉淀至负向过滤规则库。</div>
        </div>
        <div class="action-bar" style="margin:0; display:flex; gap:8px; flex-wrap:wrap">
          <button class="btn btn-secondary" id="dailyVideoSelectAllBtn">全选</button>
          <button class="btn btn-secondary" id="dailyVideoDeselectAllBtn">全取消</button>
          <button class="btn" id="dailyVideoRefillAiMediaBtn" style="background:linear-gradient(135deg,#f59e0b,#d97706); color:#111827; font-weight:700; border:none">🔄 再次拉取补充不合格素材</button>
          <button class="btn btn-primary" id="dailyVideoConfirmAiMediaBtn">确认选中素材并开始合成</button>
        </div>
      </div>
      <div id="dailyVideoDurationBar" style="margin-bottom:12px; padding:10px 12px; border-radius:8px; background:rgba(15,23,42,0.65); border:1px solid rgba(45,212,191,0.3); font-size:12px; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px"></div>
      <div style="display:grid; grid-template-columns:repeat(auto-fill,minmax(210px,1fr)); gap:12px">
        ${items.map((item, idx) => {
          const src = item.media_url || item.url || ''
          const checked = item.selected !== false ? 'checked' : ''
          const isVideo = item.type === 'video'
          const itemDur = Number(item.duration || (isVideo ? 5.0 : 4.0)).toFixed(1)
          const rowIdx = item.row_index || 1
          const posterAttr = (item.poster_url || item.thumb_url || item.cover_url) ? `poster="${escapeHtml(item.poster_url || item.thumb_url || item.cover_url)}"` : ''
          const preview = src
            ? (isVideo
              ? `<video src="${escapeHtml(src)}" ${posterAttr} controls muted preload="metadata" style="width:100%; aspect-ratio:9/16; object-fit:cover; border-radius:8px; background:#111827"></video>`
              : `<img src="${escapeHtml(src)}" style="width:100%; aspect-ratio:9/16; object-fit:cover; border-radius:8px; background:#111827" alt="素材预览">`)
            : `<div style="width:100%; aspect-ratio:9/16; display:flex; align-items:center; justify-content:center; border-radius:8px; background:rgba(255,255,255,.06); color:var(--dim); font-size:12px; text-align:center; padding:10px">预览地址未注册<br>${escapeHtml(item.name || item.path || '')}</div>`
          return `
            <label style="display:block; position:relative; border:1px solid ${item.is_refilled ? '#10b981' : 'var(--border)'}; border-radius:8px; padding:10px; background:rgba(255,255,255,.035); cursor:pointer">
              <div style="position:relative">
                ${preview}
                <span style="position:absolute; top:6px; right:6px; background:rgba(0,0,0,0.75); color:#5eead4; font-size:11px; padding:2px 6px; border-radius:4px; font-weight:700">⏱️ ${itemDur}s</span>
                ${item.is_refilled ? `<span style="position:absolute; top:6px; left:6px; background:rgba(16,185,129,0.9); color:#fff; font-size:10px; padding:2px 6px; border-radius:4px; font-weight:700">✨ 新补充</span>` : ''}
              </div>
              <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; margin-top:8px">
                <div style="display:flex; align-items:center; gap:6px">
                  <input type="checkbox" class="daily-ai-media-checkbox" value="${escapeHtml(item.id || String(idx))}" data-duration="${itemDur}" data-row-index="${rowIdx}" ${checked}>
                  <span style="font-weight:700; color:var(--text); font-size:13px">${isVideo ? '实拍视频' : '实拍图片'} ${idx + 1}</span>
                </div>
                <span style="font-size:10px; color:#94a3b8; background:rgba(255,255,255,0.06); padding:1px 6px; border-radius:4px">视频 #${rowIdx}</span>
              </div>
              <div style="font-size:11px; color:var(--dim); margin-top:5px; line-height:1.4">${escapeHtml(item.tag || item.model || item.name || '')}</div>
              ${item.prompt ? `<div style="font-size:10px; color:#8b5cf6; background:rgba(139,92,246,0.1); padding:6px; border-radius:4px; margin-top:8px; line-height:1.5; max-height:80px; overflow-y:auto; word-break:break-all;" title="${escapeHtml(item.prompt)}">📝 <b>分镜意图/检索词:</b> ${escapeHtml(item.prompt)}</div>` : ''}
              ${item.audit ? `<div style="font-size:9px; margin-top:4px; color:${(item.audit.score||0)>=75?'#10b981':'#f87171'}">🔍 审计: ${item.audit.score||0}分 ${item.audit.issues? ' | 问题:'+item.audit.issues.slice(0,2).join('、') : ''}</div>` : ''}
            </label>`
        }).join('')}
      </div>
    </div>`);

  // 显式绑定事件，穿透 DOMPurify 对 inline onclick/onchange 的剥离
  const selectAllBtn = box.querySelector('#dailyVideoSelectAllBtn');
  if (selectAllBtn) {
    selectAllBtn.onclick = () => dailyVideoSelectAiMedia(true);
  }
  const deselectAllBtn = box.querySelector('#dailyVideoDeselectAllBtn');
  if (deselectAllBtn) {
    deselectAllBtn.onclick = () => dailyVideoSelectAiMedia(false);
  }
  const refillBtn = box.querySelector('#dailyVideoRefillAiMediaBtn');
  if (refillBtn) {
    refillBtn.onclick = () => dailyVideoRefillAiMedia();
  }
  const confirmBtn = box.querySelector('#dailyVideoConfirmAiMediaBtn');
  if (confirmBtn) {
    confirmBtn.onclick = () => dailyVideoConfirmAiMedia(false);
  }
  box.querySelectorAll('.daily-ai-media-checkbox').forEach(input => {
    input.onchange = async function() {
      dailyVideoUpdateDurationBar();
      if (!this.checked) {
        const reason = await prompt('请简述淘汰该素材的原因（选填，将沉淀至三大素材库负向过滤规则并永久拉黑该素材）：');
        this.dataset.rejectReason = reason || '';
      }
    };
  });
  dailyVideoUpdateDurationBar();
}

function dailyVideoUpdateDurationBar() {
  const box = document.getElementById('dailyVideoAiMediaReview');
  const bar = document.getElementById('dailyVideoDurationBar');
  if (!box || !bar) return;
  const totalVoDur = Number(box.dataset.totalVoiceoverDuration || 25);
  const checkboxes = box.querySelectorAll('.daily-ai-media-checkbox');
  let selectedCount = 0;
  let unselectedCount = 0;
  let selectedDur = 0;
  checkboxes.forEach(cb => {
    const d = Number(cb.dataset.duration || 5);
    if (cb.checked) {
      selectedCount += 1;
      selectedDur += d;
    } else {
      unselectedCount += 1;
    }
  });
  const deficit = Math.max(0, totalVoDur - selectedDur);
  const isShort = deficit > 0.5 || unselectedCount > 0;
  if (isShort) {
    safeSetHTML(bar, `
      <div style="color:#fbbf24; font-weight:700">
        ⚠️ 已选 ${selectedCount}/${selectedCount + unselectedCount} 个素材（待剔除不合格素材 ${unselectedCount} 个） | 当前选中总时长: <span style="color:#f87171">${selectedDur.toFixed(1)}s</span> / 需覆盖口播时长: ${totalVoDur.toFixed(1)}s ${deficit > 0.5 ? `（缺少约 ${deficit.toFixed(1)}s）` : ''}
      </div>
      <div style="color:#cbd5e1; font-size:11px">
        💡 建议先点击上方「<b>🔄 再次拉取补充不合格素材</b>」替换补齐后再确认合成
      </div>
    `);
  } else {
    safeSetHTML(bar, `
      <div style="color:#34d399; font-weight:700">
        ✅ 已选 ${selectedCount}/${selectedCount + unselectedCount} 个素材 | 当前选中总时长: ${selectedDur.toFixed(1)}s ≥ 口播需求时长: ${totalVoDur.toFixed(1)}s（时长充足）
      </div>
      <div style="color:#94a3b8; font-size:11px">
        可直接点击「确认选中素材并开始合成」进入视频合成阶段
      </div>
    `);
  }
}

function dailyVideoSelectAiMedia(checked) {
  document.querySelectorAll('#dailyVideoAiMediaReview .daily-ai-media-checkbox').forEach(input => {
    input.checked = !!checked;
  });
  dailyVideoUpdateDurationBar();
}

function collectDailyVideoAiMediaSelection() {
  const checkboxes = document.querySelectorAll('#dailyVideoAiMediaReview .daily-ai-media-checkbox');
  const ids = [];
  const rejected_reasons = {};
  Array.from(checkboxes).forEach(input => {
    if (input.checked) {
      ids.push(input.value);
    } else if (input.dataset.rejectReason) {
      rejected_reasons[input.value] = input.dataset.rejectReason;
    }
  });
  return { ids, rejected_reasons };
}

async function dailyVideoRefillAiMedia() {
  const { ids, rejected_reasons } = collectDailyVideoAiMediaSelection();
  const btn = document.getElementById('dailyVideoRefillAiMediaBtn');
  if (btn) {
    btn.disabled = true;
    btn.dataset.originalText = btn.innerHTML;
    safeSetHTML(btn, '<span class="spinner"></span> 正在补充拉取替换素材...');
  }
  try {
    const res = await api('daily_video_workflow_refill_ai_media', {
      selected_item_ids: ids,
      rejected_reasons: rejected_reasons
    });
    if (!res.success) {
      showToast(res.error || '补充拉取素材失败', 'error');
      if (res.run) dailyVideoRenderRun(res.run);
      return;
    }
    showToast(res.message || `已成功补充拉取 ${res.new_items_count || 0} 个替换素材`, 'success');
    dailyVideoRenderRun(res.run || {});
  } catch (e) {
    showToast('补充拉取素材异常：' + (e.message || e), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      safeSetHTML(btn, btn.dataset.originalText || '🔄 再次拉取补充不合格素材');
    }
  }
}

function showDailyVideoDurationShortfallModal(res, onRefill, onForceProceed) {
  const existing = document.getElementById('dailyVideoDurationShortfallModal');
  if (existing) existing.remove();

  const durEval = (res && res.duration_eval) || {};
  const rowEvals = durEval.row_evals || [];
  const overlay = document.createElement('div');
  overlay.id = 'dailyVideoDurationShortfallModal';
  overlay.style.cssText = 'position:fixed; inset:0; z-index:9999; background:rgba(0,0,0,0.72); display:flex; align-items:center; justify-content:center; padding:20px; backdrop-filter:blur(4px)';

  const rowRowsHtml = rowEvals.map(r => {
    const statusColor = r.is_insufficient ? '#f87171' : '#34d399';
    const statusText = r.is_insufficient
      ? (r.voiceover_deficit > 0.5 ? `缺口 ${Number(r.voiceover_deficit).toFixed(1)}s` : `剔除 ${r.unselected_count} 个待补`)
      : '充足';
    return `<div style="display:flex; justify-content:space-between; font-size:12px; padding:6px 8px; border-bottom:1px solid rgba(255,255,255,0.06)">
      <span style="color:#e2e8f0; max-width:52%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap">#${r.row_index} ${escapeHtml(r.title || '')}</span>
      <span style="color:#94a3b8">已选 ${Number(r.selected_duration || 0).toFixed(1)}s / 口播 ${Number(r.estimated_voiceover_duration || 0).toFixed(1)}s</span>
      <span style="color:${statusColor}; font-weight:700">${statusText}</span>
    </div>`;
  }).join('');

  safeSetHTML(overlay, `
    <div style="background:#1e293b; border:2px solid #f59e0b; border-radius:12px; max-width:540px; width:100%; padding:20px; box-shadow:0 20px 50px rgba(0,0,0,0.6); color:#f8fafc">
      <div style="display:flex; align-items:center; gap:10px; margin-bottom:12px">
        <span style="font-size:24px">⚠️</span>
        <div style="font-size:16px; font-weight:800; color:#fbbf24">素材时长不足提醒</div>
      </div>
      <div style="font-size:13px; color:#cbd5e1; line-height:1.6; margin-bottom:14px">
        ${escapeHtml((res && res.error) || '当前选中的素材总时长不足以覆盖口播时长，若直接合成可能导致成片画面回放或卡顿。请选择补充拉取替换不合格素材，或直接进入下一步视频合成。')}
      </div>
      <div style="background:rgba(15,23,42,0.7); border:1px solid rgba(255,255,255,0.08); border-radius:8px; padding:10px; margin-bottom:16px; max-height:180px; overflow-y:auto">
        <div style="display:flex; justify-content:space-between; font-size:12px; font-weight:700; color:#5eead4; padding-bottom:6px; border-bottom:1px solid rgba(255,255,255,0.12); margin-bottom:4px">
          <span>当前已选总长: ${Number(durEval.total_selected_duration || 0).toFixed(1)}s</span>
          <span>口播总长: ${Number(durEval.total_voiceover_duration || 0).toFixed(1)}s</span>
          <span style="color:#f87171">待替换: ${Number(durEval.total_unselected_count || 0)} 个</span>
        </div>
        ${rowRowsHtml}
      </div>
      <div style="display:flex; justify-content:flex-end; gap:10px; flex-wrap:wrap">
        <button class="btn btn-secondary" id="modalDurationCancelBtn">返回调整</button>
        <button class="btn" id="modalDurationRefillBtn" style="background:linear-gradient(135deg,#f59e0b,#d97706); color:#111827; font-weight:700; border:none">🔄 补充拉取替换素材</button>
        <button class="btn btn-primary" id="modalDurationForceProceedBtn">⚡ 直接进入下一步</button>
      </div>
    </div>
  `);

  document.body.appendChild(overlay);

  const cancelBtn = overlay.querySelector('#modalDurationCancelBtn');
  if (cancelBtn) cancelBtn.onclick = () => overlay.remove();

  const refillModalBtn = overlay.querySelector('#modalDurationRefillBtn');
  if (refillModalBtn) {
    refillModalBtn.onclick = async () => {
      overlay.remove();
      if (typeof onRefill === 'function') await onRefill();
    };
  }

  const forceBtn = overlay.querySelector('#modalDurationForceProceedBtn');
  if (forceBtn) {
    forceBtn.onclick = async () => {
      overlay.remove();
      if (typeof onForceProceed === 'function') await onForceProceed();
    };
  }
}

window.dailyVideoSelectAiMedia = dailyVideoSelectAiMedia;
window.dailyVideoRefillAiMedia = dailyVideoRefillAiMedia;
window.dailyVideoConfirmAiMedia = dailyVideoConfirmAiMedia;
window.showDailyVideoDurationShortfallModal = showDailyVideoDurationShortfallModal;

async function dailyVideoConfirmAiMedia(forceProceed = false) {
  const { ids, rejected_reasons } = collectDailyVideoAiMediaSelection();
  if (!ids.length) return showToast('请至少保留 1 个实拍视频或图片素材', 'error');
  const btn = document.getElementById('dailyVideoConfirmAiMediaBtn');
  if (btn) {
    btn.disabled = true;
    btn.dataset.originalText = btn.innerHTML;
    safeSetHTML(btn, '<span class="spinner"></span> 正在核验并开始合成...');
  }
  try {
    const res = await api('daily_video_workflow_confirm_ai_media', {
      selected_item_ids: ids,
      rejected_reasons: rejected_reasons,
      force_proceed: !!forceProceed
    });
    if (!res.success) {
      if (res.duration_insufficient || res.requires_decision) {
        showDailyVideoDurationShortfallModal(
          res,
          () => dailyVideoRefillAiMedia(),
          () => dailyVideoConfirmAiMedia(true)
        );
        return;
      }
      showToast(res.error || '确认实拍素材失败', 'error');
      dailyVideoRenderRun(res.run || {});
      return;
    }
    showToast(res.message || '实拍素材已确认，淘汰素材已拉黑，开始生成成片', 'success');
    dailyVideoRenderRun(res.run || {});
    if (!DAILY_VIDEO_STATUS_TIMER) DAILY_VIDEO_STATUS_TIMER = setInterval(dailyVideoWorkflowStatus, 5000);
  } catch (e) {
    showToast('确认实拍素材异常：' + (e.message || e), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      safeSetHTML(btn, btn.dataset.originalText || '确认选中素材并开始合成');
    }
  }
}

async function refreshVisualAuditStats() {
  try {
    const res = await api('visual_audit_stats');
    const box = document.getElementById('visualAuditStats');
    const content = document.getElementById('visualAuditStatsContent');
    const charts = document.getElementById('visualTrendCharts');
    if (!box || !content || !res.success) return;
    box.style.display = 'block';
    const s = res.stats || {};
    const srcTxt = (s.sources||[]).map(x => `${x.source=== 'gemini_publish_review' ? '发布合规评审' : '成片VLM评分'} ${x.count}条(更新至${x.mtime||'?'})`).join('；');
    const staleWarn = s.data_stale
      ? `<div style="color:#b00020;font-weight:600;margin:2px 0">⚠️ ${s.warning || '审核数据已过期'}</div>` : '';
    safeSetHTML(content, `${staleWarn}总数:${s.total||0}  平均分:${s.avg_score||0}  通过率:${s.pass_rate||0}%  最新审核:${s.latest_at||'无'}  常见问题:${(s.common_issues||[]).map(i=>i.issue).join('、') || '无'}<div style="color:#666;font-size:10px">数据来源：${srcTxt||'无'}</div>`);

    // 按天/周趋势图表（文本条形，简单易读）
    let html = '';
    if (s.daily_trend && s.daily_trend.length) {
      html += '<div style="margin:4px 0; font-size:10px"><b>📅 按天趋势 (最近14天)</b><br>';
      s.daily_trend.slice(-7).forEach(d => {  // 最近7天更清晰
        const barLen = Math.max(1, Math.min(20, Math.round((d.avg || 0) / 5)));
        const bar = '▓'.repeat(barLen);
        html += `${d.date}: ${d.avg}分(${d.count}条) ${bar}<br>`;
      });
      html += '</div>';
    }
    if (s.weekly_trend && s.weekly_trend.length) {
      html += '<div style="margin:4px 0; font-size:10px"><b>📆 按周趋势 (最近8周)</b><br>';
      s.weekly_trend.forEach(w => {
        const barLen = Math.max(1, Math.min(20, Math.round((w.avg || 0) / 5)));
        const bar = '▓'.repeat(barLen);
        html += `${w.week}: ${w.avg}分(${w.count}条) ${bar}<br>`;
      });
      html += '</div>';
    }
    safeSetHTML(charts, html || '暂无趋势数据');
  } catch (e) {
    console.warn('visual stats failed', e);
  }
}

async function triggerVisualEvolution() {
  const btns = document.querySelectorAll('#visualAuditStats button');
  try {
    if (btns.length) btns.forEach(b=>b.disabled=true);
    const res = await api('trigger_visual_evolution');
    showToast(res.success ? `蒸馏完成，正面${res.distilled_positive||0} 负面${res.distilled_negative||0}` : (res.error||'失败'), res.success?'success':'error');
    if (res.evolution_tips) console.log('Evolution tips:', res.evolution_tips);
    await refreshVisualAuditStats();
  } catch (e) {
    showToast('触发进化失败', 'error');
  } finally {
    if (btns.length) btns.forEach(b=>b.disabled=false);
  }
}

async function clearVisualAuditLogs() {
  // v10.32：dry-run 预览要清哪些文件、多大，二次确认后才真删
  const btns = document.querySelectorAll('#visualAuditStats button');
  try {
    if (btns.length) btns.forEach(b=>b.disabled=true);
    const preview = await api('clear_visual_audit_logs', { dry_run: true });
    if (!preview || !preview.success) {
      showToast((preview && preview.error) || '预览失败', 'error');
      return;
    }
    const items = preview.would_delete || [];
    if (!items.length) {
      showToast('没有可清空的视觉审计日志', 'success');
      return;
    }
    const sizeSum = items.reduce((s,x) => s + (x.size||0), 0);
    const sizeText = sizeSum >= 1024*1024
      ? (sizeSum / (1024*1024)).toFixed(1) + 'MB'
      : Math.ceil(sizeSum / 1024) + 'KB';
    const detail = items.map(x => `• ${x.name} (${Math.ceil((x.size||0)/1024)}KB)`).join('\n');
    if (!await confirm(`将删除 ${items.length} 个视觉审计文件（共 ${sizeText}），此操作不可恢复：\n\n${detail}\n\n确认继续？`)) return;
    const res = await api('clear_visual_audit_logs');
    showToast(res.success ? `已清空: ${res.cleared?.join(', ') || '日志'}` : (res.error||'失败'), res.success?'success':'error');
    await refreshVisualAuditStats();
  } catch (e) {
    showToast('清空失败: ' + (e.message || e), 'error');
  } finally {
    if (btns.length) btns.forEach(b=>b.disabled=false);
  }
}

function dailyVideoRenderRun(run) {
  dailyVideoRenderMaterialCount();
  dailyVideoRenderTargets(run);
  dailyVideoUpdateQuickStagesFromRun(run);  // ⚠️ v10.11：轮询时根据 run.status 更新阶段进度
  const statusText = document.getElementById('dailyVideoWorkflowStatusText');
  const progress = document.getElementById('dailyVideoJobProgress');
  const state = document.getElementById('dailyVideoJobState');
  const metricCard = progress ? progress.closest('.metric-card') : null;
  const rowsBox = document.getElementById('dailyVideoWorkflowRows');
  const startBtn = document.getElementById('dailyVideoStartBtn');
  if (!run || !run.run_id) {
    if (statusText) statusText.textContent = '今日尚未启动';
    if (progress) progress.textContent = '-';
    if (state) state.textContent = '未启动';
    if (metricCard) metricCard.classList.remove('success');
    dailyVideoRenderAiMediaReview({});
    safeSetHTML(rowsBox, '等待工作流启动...');
    if (startBtn) startBtn.disabled = false;
    return;
  }
  const jobs = run.jobs || [];
  const mainJob = jobs[0] || {};
  const status = run.status || mainJob.status || 'running';
  if (statusText) statusText.textContent = `${dailyVideoWorkflowLabel(status)} · ${run.run_id}`;
  if (progress) progress.textContent = mainJob.progress != null ? `${Number(mainJob.progress || 0)}%` : '-';
  if (state) state.textContent = mainJob.message || dailyVideoWorkflowLabel(status);
  // Add success class when completed
  if (metricCard) {
    if (status === 'completed') {
      metricCard.classList.add('success');
    } else {
      metricCard.classList.remove('success');
    }
  }
  if (startBtn) startBtn.disabled = ['starting', 'running', 'awaiting_ai_media_confirmation'].includes(status);
  dailyVideoRenderAiMediaReview(run);
  const allRows = run.rows || [];
  // v10.30.2：已完成合成后，选题行区只显示"已成片成功"的条目，
  // 隐藏 reject / 未成片 / 失败的选题行（辉哥要求：不显示没有合成视频的相关信息）。
  const _job0 = (run.jobs || [])[0] || {};
  const _results = (_job0.result && Array.isArray(_job0.result.results)) ? _job0.result.results : [];
  const _hasComposed = _results.some(r => r && r.success);
  let rows = allRows;
  if (_hasComposed) {
    // 结果里成功成片的标题集合（成片 name 与 row.title 对齐）
    const okNames = new Set(_results.filter(r => r && r.success).map(r => String(r.name || '').trim()));
    const filtered = allRows.filter(r => okNames.has(String(r.title || '').trim()));
    // 若标题对不上（旧数据），退回按成功条数取前 N 条，避免全隐藏
    rows = filtered.length ? filtered : allRows.slice(0, _results.filter(r => r && r.success).length);
  }
  if (rowsBox) {
    safeSetHTML(rowsBox, rows.length ? rows.map((row, idx) => {
      const topicStr = dailyVideoFormatTopics(row.topic)
      const title = row.title || ''
      const copy = row.copywriting || ''
      const ver = (row.raw && row.raw.content_verification) || {}
      const nextRec = (row.raw && row.raw.next_script_recommendations) || []

      // Get corresponding synthesis result if it exists
      const _job0 = (run.jobs || [])[0] || {}
      const _allResults = (_job0.result && Array.isArray(_job0.result.results)) ? _job0.result.results : []
      const result = _allResults.find(r => r && String(r.name || '').trim() === String(title).trim())

      const verBadge = ver.verdict
        ? `<span style="font-size:11px;margin-left:6px;padding:1px 6px;border-radius:8px;background:${ver.verdict==='pass'?'rgba(16,185,129,.2)':ver.verdict==='reject'?'rgba(239,68,68,.2)':'rgba(251,191,36,.2)'};color:${ver.verdict==='pass'?'#6ee7b7':ver.verdict==='reject'?'#fca5a5':'#fbbf24'}">审证 ${escapeHtml(ver.verdict)} ${ver.score!=null?ver.score+'分':''}</span>`
        : '<span style="font-size:11px;margin-left:6px;padding:1px 6px;border-radius:8px;background:rgba(100,100,100,.2);color:var(--dim)">未审证</span>'

      // Build verification info section
      let verHtml = ''
      if (ver.verdict) {
        const issues = ver.issues || []
        verHtml = `
          <div class="video-card-section verification" style="margin-top:8px;padding:8px 10px;border-radius:6px;border:1px solid rgba(167,139,250,.3);background:rgba(167,139,250,.05)">
            <div style="font-size:12px;font-weight:600;color:#a78bfa;margin-bottom:4px">🔍 审证信息</div>
            ${issues.length ? `<div style="font-size:11px;color:var(--dim);margin-bottom:3px">问题：${escapeHtml(issues.join('；'))}</div>` : ''}
            <div style="font-size:11px;color:var(--dim)">${escapeHtml(ver.summary || '')}</div>
          </div>
        `
      }

      // Build synthesis result section with all actions
      let resultHtml = ''
      if (result) {
        const ok = result.success
        const vp = result.video_path || ''
        const name = result.name || `视频 ${idx + 1}`
        const mats = result.selected_materials || []
        const confirmed = !!result.quality_confirmed
        const rejected = !!result.quality_rejected
        const writtenOff = !!result.materials_written_off
        const jobId = _job0.id || _job0.job_id || ''
        const batchId = (_job0.result && _job0.result.batch_id) || _job0.batch_id || ''
        const voiceId = result.voice_role || result.voice || ''
        const voiceLabel = getVoiceLabel(voiceId)
        const voiceHtml = voiceLabel ? `<span style="font-size:10px; background:rgba(0,0,0,0.04); padding:1px 5px; border-radius:3px; color:var(--dim); margin-left:6px;">🎙️ ${escapeHtml(voiceLabel)}</span>` : ''
        const openLink = ok && vp
          ? `<a href="#" onclick="event.preventDefault(); dailyVideoOpenLocalFile('${String(vp).replace(/'/g, "\\\\'")}')" style="color:#5eead4; margin-left:8px; font-size:12px">📂 打开</a>`
          : ''
        const matsJson = encodeURIComponent(JSON.stringify(mats))
        const copyBtns = ok ? `
          <span style="display:inline-flex; gap:4px; flex:0 0 auto; align-items:center;margin-left:auto">
            <button class="btn btn-primary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml( (name + ' ' + topicStr).trim() )}">📋 抖音</button>
            <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml( name + '\n' + topicStr )}">视频号</button>
          </span>` : ''
        let statusBadge = ''
        if (confirmed || writtenOff) {
          statusBadge = `<span style="font-size:11px; padding:2px 8px; border-radius:10px; background:rgba(16,185,129,.2); color:#6ee7b7">已合格·已核销</span>`
        } else if (rejected) {
          statusBadge = `<span style="font-size:11px; padding:2px 8px; border-radius:10px; background:rgba(251,191,36,.15); color:#fbbf24">不合格·素材保留</span>`
        } else if (ok) {
          statusBadge = `<span style="font-size:11px; padding:2px 8px; border-radius:10px; background:rgba(59,130,246,.15); color:#93c5fd">待人工确认</span>`
        }
        // Actions: confirm/reject/rerender/publish/quality check
        const actions = ok && !confirmed && !writtenOff ? `
          <span style="display:inline-flex; gap:6px; margin-left:8px">
            <button class="btn btn-primary btn-small" style="padding:3px 8px; font-size:11px"
              onclick="dailyVideoConfirmQualified(${_allResults.indexOf(result)}, '${String(jobId).replace(/'/g, "\\\\'")}', '${String(batchId).replace(/'/g, "\\\\'")}', '${String(vp).replace(/'/g, "\\\\'")}', '${matsJson}', '${String(name).replace(/'/g, "\\\\'")}')">
              ✅ 核销
            </button>
            <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px"
              onclick="dailyVideoRejectKeepMaterials(${_allResults.indexOf(result)}, '${String(jobId).replace(/'/g, "\\\\'")}', '${String(batchId).replace(/'/g, "\\\\'")}', '${String(vp).replace(/'/g, "\\\\'")}')">
              ↩️ 保留
            </button>
            ${jobId ? `
            <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px; border-color:#f59e0b; color:#f59e0b"
              onclick="dailyVideoRerenderFromJob('${String(jobId).replace(/'/g, "\\\\'")}', '${String(name).replace(/'/g, "\\\\'")}')">
              🔄 重合成
            </button>` : ''}
          </span>` : (ok && jobId && !writtenOff ? `
          <span style="display:inline-flex; gap:6px; margin-left:8px">
            <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px; border-color:#f59e0b; color:#f59e0b"
              onclick="dailyVideoRerenderFromJob('${String(jobId).replace(/'/g, "\\\\'")}', '${String(name).replace(/'/g, "\\\\'")}')">
              🔄 重合成
            </button>
          </span>` : (ok && writtenOff ? `
          <span style="display:inline-flex; gap:6px; margin-left:8px">
            <span class="btn btn-small" style="padding:3px 8px; font-size:11px; opacity:0.45; cursor:not-allowed; border:1px dashed var(--border); color:var(--dim)">🔒 已核销·不可重合成</span>
          </span>` : ''));
        
        resultHtml = `
          <div class="video-card-section synthesis" style="margin-top:8px;padding:10px 12px;border-radius:6px;border:1px solid rgba(16,185,129,.3);background:rgba(16,185,129,.05)">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:6px">
              <span style="font-weight:600; color:var(--text); font-size:13px">🎬 已合成视频</span>
              ${voiceHtml}
              ${statusBadge}
              ${mats.length ? `<span style="font-size:11px; color:var(--dim)" title="本片占用素材 ${mats.length} 个${writtenOff ? ' · 已核销' : ' · 待确认'}">📦${mats.length}</span>` : ''}
              ${openLink}
              ${copyBtns}
              ${actions}
            </div>
            ${vp ? `<div style="font-size:11px; color:var(--dim); font-family:monospace; white-space:nowrap; overflow:hidden; text-overflow:ellipsis">${escapeHtml(vp)}</div>` : ''}
          </div>
        `;
      }
      
      const nextHtml = nextRec.length ? `<div style="margin-top:8px;padding:8px;background:rgba(139,92,246,.08);border-radius:6px;font-size:11px;color:var(--dim)">
        <b style="color:#a78bfa">下次口播推荐</b>
        ${nextRec.map((n, ni) => `<div style="margin-top:4px">· ${escapeHtml(n.title||'')} <button class="btn btn-secondary btn-small" style="padding:1px 6px;font-size:10px" data-copy-text="${escapeHtml( ((n.title||'') + ' ' + dailyVideoFormatTopics(n.topic)).trim() )}">复制标题话题</button></div>`).join('')}
      </div>` : '';
      
      return `
      <div style="border:1px solid var(--border); border-radius:10px; margin-bottom:12px; background:rgba(255,255,255,.03); padding:12px 14px">
        <!-- 顶部标题行 -->
        <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:8px; flex-wrap:wrap; gap:8px">
          <div style="font-weight:700; color:var(--text); font-size:15px">${idx + 1}. ${escapeHtml(title)}${verBadge}</div>
          ${row.raw && row.raw.target_account_name ? `<div style="font-size:12px; color:#22c55e">${escapeHtml(row.raw.target_account_name)} · ${escapeHtml(row.raw.variant_role || '账号变体')}</div>` : ''}
        </div>
        
        <!-- 内容分区：文案 + 操作 -->
        <div style="display:grid; grid-template-columns: 1fr auto; gap:12px; align-items:start">
          <div>
            ${dailyVideoRowTypeBadge(row)}
            <div style="font-size:12px; color:var(--dim); line-height:1.6; margin-top:4px">${escapeHtml(copy)}</div>
            <div style="font-size:12px; color:var(--accent); margin-top:6px">${escapeHtml(topicStr)}</div>
          </div>
          <div style="display:flex; flex-direction:column; gap:6px; min-width:180px">
            <div style="display:flex; gap:4px; flex-wrap:wrap; justify-content:flex-end">
              <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml(title)}">📋 标题</button>
              <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml(topicStr)}"># 话题</button>
              <button class="btn btn-primary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml( (title + ' ' + topicStr).trim() )}">抖音</button>
              <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml( title + '\n' + topicStr )}">视频号</button>
              <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml(copy)}">口播</button>
            </div>
          </div>
        </div>
        
        <!-- 内置模块：审证、合成结果、下次推荐 -->
        ${verHtml}
        ${resultHtml}
        ${nextHtml}
      </div>`;
    }).join('') : '本轮还没有生成选题行。');

    // Attach safe copy listeners (data attrs avoid inline onclick + escaping bugs with titles/topics)
    rowsBox.querySelectorAll('[data-copy-text]').forEach(btn => {
      btn.addEventListener('click', () => {
        dailyVideoCopyText(btn.getAttribute('data-copy-text') || '');
      });
    });
  }
  // v10.39：成片、核销、保留、重合成已并入上方逐条内容卡片。
  // 不再渲染底部重复列表，避免同一视频出现两套操作入口。
  // 视觉审计统计
  const statsDiv = document.getElementById('visualAuditStats');
  if (statsDiv) refreshVisualAuditStats().catch(()=>statsDiv.style.display='none');
}

const DEFAULT_ANGLE_TOPICS = [
  ['#成都土地流转', '#青白江农田', '#农村租地', '#包地种植', '#芋灵辉农业'],
  ['#包地算账', '#农业创业成本', '#成都租地', '#土地流转', '#灵辉说农业'],
  ['#租地避坑', '#土地流转合同', '#成都农业用地', '#青白江租地', '#灵辉农业风控'],
  ['#成都同城农业', '#青白江找地', '#农村好地', '#家庭农场招租', '#芋灵辉农业'],
];

function dailyVideoFormatTopics(topic, angleIdx = null) {
  let items = [];
  if (Array.isArray(topic)) {
    items = topic;
  } else if (topic != null) {
    let raw = String(topic).trim();
    // 兼容 Python/JSON 字符串列表表示（如 "['#芋灵辉', '#大棚出租']"）
    if ((raw.startsWith('[') && raw.endsWith(']')) || (raw.startsWith('#[') && raw.includes("'"))) {
      try {
        const parsed = JSON.parse(raw.replace(/'/g, '"').replace(/^#/, ''));
        if (Array.isArray(parsed)) {
          items = parsed;
        }
      } catch (e) {}
      if (!items.length) {
        const matches = raw.match(/#[^\s,'"\[\]]+/g);
        if (matches && matches.length > 0) items = matches;
      }
    }
    if (!items.length && raw) {
      items = raw.split(/[\s,，、]+/);
    }
  }

  // 严格上限：短视频话题最多 5 个，去重并标准化
  const tags = [];
  const seen = new Set();
  for (const it of items) {
    const s = String(it || '').trim().replace(/^#+/, '');
    if (!s) continue;
    if (!seen.has(s)) {
      seen.add(s);
      tags.push('#' + s);
      if (tags.length >= 5) break;
    }
  }

  // 若指定了视角序号且标签不足 5 个，自动补足至标准 5 个
  if (angleIdx != null && tags.length < 5) {
    const pool = DEFAULT_ANGLE_TOPICS[Math.abs(Number(angleIdx) || 0) % DEFAULT_ANGLE_TOPICS.length];
    for (const cand of pool) {
      const s = cand.replace(/^#+/, '');
      if (!seen.has(s)) {
        seen.add(s);
        tags.push('#' + s);
        if (tags.length >= 5) break;
      }
    }
  }

  return tags.join(' ');
}

function getVoiceLabel(voiceId) {
  if (!voiceId) return '';
  if (voiceId === 'random') return '随机可用';
  const voices = (MATRIX_STATE && MATRIX_STATE.voice_roles) || [];
  const v = voices.find(x => x.id === voiceId);
  if (v) return v.name || voiceId;
  // fallback: try to make id nicer
  return voiceId.replace(/_/g, ' ').replace('mandarin', '普通话').replace('sichuan', '四川');
}

async function dailyVideoCopyText(text) {
  const t = String(text != null ? text : '').trim();
  if (!t) { showToast('没有可复制内容', 'info'); return; }
  let copied = false;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(t);
      copied = true;
    } catch (_) {}
  }
  if (!copied) {
    copied = fallbackCopyText(t);
  }
  if (copied) {
    showToast('已复制到剪贴板', 'success');
  } else {
    showToast('复制失败，请手动选择', 'error');
  }
}

async function dailyVideoRunVerifySourceRecommend() {
  const btn = document.getElementById('dailyVideoVerifySourceBtn');
  safeSetHTML(btn, '⏳ 重跑审证溯源…');
  try {
    const res = await api('daily_video_verify_source_recommend', {});
    if (res && res.success) {
      showToast(res.message || '审证溯源完成', 'success');
      await dailyVideoWorkflowStatus();
      dailyVideoRenderContentAudit(res);
    } else {
      showToast((res && res.error) || '审证失败', 'error');
    }
  } catch (e) {
    showToast('审证异常: ' + (e.message || e), 'error');
  } finally {
    safeSetHTML(btn, '🔍 重跑审证+溯源（编排时已自动执行）');
  }
}

function dailyVideoRenderContentAudit(res) {
  const box = document.getElementById('dailyVideoContentAudit');
  if (!box) return;
  const items = (res && res.items) || [];
  if (!items.length) {
    safeSetHTML(box, '');
    return;
  }
  box.style.display = 'block';
  const p = res.passed != null ? res.passed : (items.filter(x => (x.verification||{}).verdict==='pass').length);
  const w = res.warned != null ? res.warned : (items.filter(x => (x.verification||{}).verdict==='warn').length);
  const rj = res.rejected != null ? res.rejected : (items.filter(x => (x.verification||{}).verdict==='reject').length);
  safeSetHTML(box, `<div style="font-weight:700;color:#a78bfa;margin-bottom:6px">🔍 合成前审证 · 溯源（口播生成后自动执行）</div>
    <div style="font-size:12px;color:var(--dim);margin-bottom:8px">通过 ${p} · 警告 ${w} · 拒绝 ${rj}　·　仅 pass/warn 做溯源并列在合成前；reject 禁止进入混剪</div>` +
    items.map(it => {
      const v = it.verification || {};
      const s = it.sourcing || {};
      const claims = (s.claims || []).slice(0, 4).map(c =>
        `<div style="font-size:11px;color:var(--dim);margin:2px 0">· [${escapeHtml(c.confidence||'')}] ${escapeHtml(c.claim||'')}</div>`
      ).join('');
      const nexts = (it.next_script_recommendations || []).map(n => {
        const tops = dailyVideoFormatTopics(n.topic);
        return `<div style="margin-top:6px;padding:6px;background:rgba(255,255,255,.03);border-radius:4px;font-size:12px">
          <b>${escapeHtml(n.title||'')}</b> <span style="color:var(--dim)">${escapeHtml(n.angle||'')}</span>
          <div style="color:var(--accent);font-size:11px">${escapeHtml(tops)}</div>
          <div style="color:var(--dim);font-size:11px;margin-top:2px">${escapeHtml((n.copywriting||'').slice(0,120))}…</div>
          <button class="btn btn-secondary btn-small" style="padding:2px 8px;font-size:11px;margin-top:4px" data-copy-text="${escapeHtml( ((n.title||'') + ' ' + tops).trim() )}">复制标题+话题</button>
          <button class="btn btn-secondary btn-small" style="padding:2px 8px;font-size:11px;margin-top:4px" data-copy-text="${escapeHtml(n.copywriting||'')}">复制口播</button>
        </div>`;
      }).join('');
      const color = v.verdict==='pass'?'#6ee7b7':v.verdict==='reject'?'#fca5a5':'#fbbf24';
      return `<div style="padding:10px;border:1px solid var(--border);border-radius:8px;margin-bottom:8px">
        <div style="font-weight:600">#${it.row_index} ${escapeHtml(it.title||'')} <span style="color:${color}">审证 ${escapeHtml(v.verdict||'-')} ${v.score!=null?v.score+'分':''}</span></div>
        ${(v.issues||[]).length?`<div style="font-size:11px;color:#fca5a5;margin-top:4px">问题：${escapeHtml((v.issues||[]).join('；'))}</div>`:''}
        <div style="font-size:11px;color:var(--dim);margin-top:4px">${escapeHtml(s.summary||'')}</div>
        ${claims}
        ${nexts || '<div style="font-size:11px;color:var(--dim);margin-top:6px">暂无下次口播推荐</div>'}
      </div>`;
    }).join(''));

  // Attach listeners for the audit section copy buttons too
  box.querySelectorAll('[data-copy-text]').forEach(btn => {
    btn.addEventListener('click', () => {
      dailyVideoCopyText(btn.getAttribute('data-copy-text') || '');
    });
  });
}

// 旧版底部成片列表渲染器，保留函数仅兼容历史调用；当前主界面不再调用。
function dailyVideoRenderResults(run) {
  const box = document.getElementById('dailyVideoWorkflowResults');
  if (!box) return;
  const jobs = run && run.jobs || [];
  const job0 = jobs.length ? jobs[0] : {};
  const jobId = job0.id || job0.job_id || '';
  const batchId = (job0.result && job0.result.batch_id) || job0.batch_id || '';
  const allResults = job0.result && Array.isArray(job0.result.results) ? job0.result.results : [];
  // v10.30.2：辉哥要求——只显示已成功合成的视频，隐藏失败/无成片条目
  const results = allResults.filter(r => r && r.success);
  if (!results.length) {
    box.innerHTML = '';
    return;
  }
  const okCount = results.length;
  const confCount = results.filter(r => r.quality_confirmed).length;
  const header = `<div style="margin-bottom:8px; padding:8px 10px; background:rgba(16,185,129,.08); border-left:3px solid #10b981; border-radius:4px; font-size:13px; font-weight:600">🎬 已完成视频 · ${okCount} 条 · 已合格核销 ${confCount}</div>
    <div style="font-size:12px; color:var(--dim); margin-bottom:10px; line-height:1.5">
      <b style="color:#fbbf24">素材策略</b>：合成时本批次内互不复用；<b>只有点「确认合格并核销」才真正核销 AI 素材</b>。
      未确认/不合格的素材会保留，下次合成可继续使用（不会因「刚才用过」就从库里消失）。
    </div>`;
  const rows = results.map((r, _fi) => {
    const i = allResults.indexOf(r);  // v10.30.2：确认/核销必须用原始 results 索引，不能用过滤后序号
    const ok = r.success;
    const vp = r.video_path || '';
    const name = r.name || `视频 ${i + 1}`;
    const mats = r.selected_materials || [];
    const confirmed = !!r.quality_confirmed;
    const rejected = !!r.quality_rejected;
    const writtenOff = !!r.materials_written_off;
    const openLink = ok && vp
      ? `<a href="#" onclick="event.preventDefault(); dailyVideoOpenLocalFile('${String(vp).replace(/'/g, "\\'")}')" style="color:#5eead4; margin-left:8px; font-size:12px">📂 打开</a>`
      : '';
    const errMsg = !ok && r.error ? `<div style="font-size:11px; color:#f87171; margin-top:2px">❌ ${escapeHtml(r.error)}</div>` : '';
    let statusBadge = '';
    if (confirmed || writtenOff) {
      statusBadge = `<span style="font-size:11px; padding:2px 8px; border-radius:10px; background:rgba(16,185,129,.2); color:#6ee7b7">已合格·已核销</span>`;
    } else if (rejected) {
      statusBadge = `<span style="font-size:11px; padding:2px 8px; border-radius:10px; background:rgba(251,191,36,.15); color:#fbbf24">不合格·素材保留</span>`;
    } else if (ok) {
      statusBadge = `<span style="font-size:11px; padding:2px 8px; border-radius:10px; background:rgba(59,130,246,.15); color:#93c5fd">待人工确认</span>`;
    }
    const voiceId = r.voice_role || r.voice || '';
    const voiceLabel = getVoiceLabel(voiceId);
    const voiceHtml = voiceLabel ? `<span style="font-size:10px; background:rgba(0,0,0,0.04); padding:1px 5px; border-radius:3px; color:#555; margin-left:6px;">🎙️ ${escapeHtml(voiceLabel)}</span>` : '';
    const matsJson = encodeURIComponent(JSON.stringify(mats));
    const topicStr = dailyVideoFormatTopics(r.topic || ((run.rows || [])[i] && (run.rows || [])[i].topic));
    const copyBtns = ok ? `
      <span style="display:inline-flex; gap:4px; flex:0 0 auto; align-items:center">
        <button class="btn btn-primary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml( (name + ' ' + topicStr).trim() )}">📋 抖音</button>
        <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml( name + '\n' + topicStr )}">视频号</button>
        <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml(name)}">标题</button>
        <button class="btn btn-secondary btn-small" style="padding:3px 8px; font-size:11px" data-copy-text="${escapeHtml(topicStr)}">话题</button>
      </span>` : '';
    const actions = ok && !confirmed && !writtenOff ? `
      <span style="display:inline-flex; gap:4px; flex:0 0 auto; align-items:center">
        <button class="btn btn-primary btn-small" style="padding:4px 10px; font-size:12px; background:linear-gradient(135deg,#10b981,#059669)"
          onclick="dailyVideoConfirmQualified(${i}, '${String(jobId).replace(/'/g, "\\'")}', '${String(batchId).replace(/'/g, "\\'")}', '${String(vp).replace(/'/g, "\\'")}', '${matsJson}', '${String(name).replace(/'/g, "\\'")}')">
          ✅ 核销
        </button>
        <button class="btn btn-secondary btn-small" style="padding:4px 10px; font-size:12px"
          onclick="dailyVideoRejectKeepMaterials(${i}, '${String(jobId).replace(/'/g, "\\'")}', '${String(batchId).replace(/'/g, "\\'")}', '${String(vp).replace(/'/g, "\\'")}')">
          ↩️ 保留
        </button>
      </span>` : '';
    // 🔄 一键重合成：按历史快照用最新代码重新出片（核销后素材已删则不显示，改置灰提示）
    const rerenderBtn = (ok && jobId && !writtenOff) ? `
      <button class="btn btn-secondary btn-small" style="padding:4px 10px; font-size:12px; flex:0 0 auto; border-color:#f59e0b; color:#f59e0b"
        onclick="dailyVideoRerenderFromJob('${String(jobId).replace(/'/g, "\\'")}', '${String(name).replace(/'/g, "\\'")}')">
        🔄 重合成
      </button>` : (ok && writtenOff ? `
      <span class="btn btn-small" style="padding:4px 10px; font-size:12px; flex:0 0 auto; opacity:0.45; cursor:not-allowed; border:1px dashed var(--border); color:var(--dim)"
        title="该片 AI 素材已核销删除，无法重合成。需回「素材生成」重新生成素材，或到内容获客→回收站恢复（若未超期）。">
        🔒 已核销·不可重合成
      </span>` : '');
    return `
      <div style="display:flex; align-items:center; gap:10px; flex-wrap:nowrap; padding:8px 12px; border:1px solid var(--border); border-radius:8px; margin-bottom:6px; background:rgba(255,255,255,.02); overflow:hidden">
        <span style="font-size:14px; flex:0 0 auto">${ok ? '✅' : '❌'}</span>
        <span style="font-weight:600; color:var(--text); font-size:13px; flex:0 1 auto; min-width:120px; max-width:280px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis" title="${escapeHtml(name)}">${escapeHtml(name)}</span>
        ${voiceHtml ? `<span style="flex:0 0 auto">${voiceHtml}</span>` : ''}
        ${statusBadge ? `<span style="flex:0 0 auto">${statusBadge}</span>` : ''}
        ${mats.length ? `<span style="flex:0 0 auto; font-size:11px; color:var(--dim)" title="本片占用素材 ${mats.length} 个${writtenOff ? ' · 已核销' : ' · 待确认'}">📦${mats.length}${writtenOff ? '·已核销' : '·待确认'}</span>` : ''}
        ${vp ? `<span style="flex:1 1 auto; min-width:60px; font-size:11px; color:var(--dim); font-family:monospace; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; direction:rtl; text-align:left" title="${escapeHtml(vp)}">${escapeHtml(vp)}</span>` : '<span style="flex:1 1 auto"></span>'}
        ${openLink}
        ${copyBtns}
        ${rerenderBtn}
        ${actions}
      </div>
      ${errMsg}
    `;
  }).join('');
  safeSetHTML(box, header + rows);

  // Attach safe copy listeners for synthesis results (抖音/视频号标题+话题等)
  box.querySelectorAll('[data-copy-text]').forEach(btn => {
    btn.addEventListener('click', () => {
      dailyVideoCopyText(btn.getAttribute('data-copy-text') || '');
    });
  });

  if (run && run.content_audit && run.content_audit.items) {
    dailyVideoRenderContentAudit({ items: run.content_audit.items });
  }
}

async function dailyVideoConfirmQualified(resultIndex, jobId, batchId, videoPath, matsJsonEnc, title) {
  let materials = [];
  try { materials = JSON.parse(decodeURIComponent(matsJsonEnc || '') || '[]'); } catch (_) { materials = []; }
  // 读回收站开关，二次确认文案随策略变化
  let useTrash = true, retention = 7;
  try {
    const st = await api('matrix_get_mix_settings');
    if (st && st.success) { useTrash = st.settings.writeoff_use_trash !== false; retention = st.settings.writeoff_trash_retention_days || 7; }
  } catch (_) {}
  const tail = useTrash
    ? `\n\n核销的 AI 素材将移入回收站，保留 ${retention} 天，期间可在「内容获客 → 回收站」一键恢复。真实档案/通用库存不会删除。`
    : `\n\n⚠️ 当前回收站缓冲已关闭：核销将直接从磁盘删除，不可恢复！真实档案/通用库存不会删除。`;
  if (!await confirm(`确认该成片合格？\n\n将核销本片使用的 ${materials.length} 个 AI 素材。${tail}`)) return;
  try {
    const res = await api('matrix_confirm_mix_qualified', {
      result_index: resultIndex,
      job_id: jobId,
      batch_id: batchId,
      video_path: videoPath,
      selected_materials: materials,
      title: title || '',
    });
    if (res && res.success) {
      showToast(res.message || '已核销', 'success');
      try { await materialOverviewLoadAi(); } catch (_) {}
      await dailyVideoWorkflowStatus();
      try { if (typeof loadPublishableVideos === 'function') loadPublishableVideos(); } catch (_) {}
    } else {
      showToast((res && res.error) || '确认失败', 'error');
    }
  } catch (e) {
    showToast('确认失败: ' + (e.message || e), 'error');
  }
}

async function dailyVideoRejectKeepMaterials(resultIndex, jobId, batchId, videoPath) {
  try {
    const res = await api('matrix_reject_mix_keep_materials', {
      result_index: resultIndex,
      job_id: jobId,
      batch_id: batchId,
      video_path: videoPath,
      note: '人工判定不合格，保留素材',
    });
    if (res && res.success) {
      showToast(res.message || '素材已保留', 'success');
      await dailyVideoWorkflowStatus();
    } else {
      showToast((res && res.error) || '操作失败', 'error');
    }
  } catch (e) {
    showToast('操作失败: ' + (e.message || e), 'error');
  }
}

// 🔄 一键重合成：按历史 job 快照用最新代码重新出片（标题/文案/素材全在快照里，无需重填）
async function dailyVideoRerenderFromJob(jobId, name) {
  if (!jobId) { showToast('缺少任务ID，无法重合成', 'error'); return; }
  if (!await confirm(`重新合成这条视频？\n\n《${name || jobId}》\n\n将用当前最新代码 + 原任务的标题/文案/素材，重新出一条片（原片保留，素材不会被删）。`)) return;
  try {
    const res = await api('matrix_rerender_from_job', { source_job_id: jobId, target_title: name, async_job: true });
    if (res && res.success) {
      showToast(res.message || '已入队重合成，稍候刷新查看', 'success');
      // 复用现有轮询器展示进度（若存在）
      if (res.job_id && typeof fastMixPollJob === 'function') {
        try { fastMixPollJob(res.job_id); } catch (_) {}
      }
      setTimeout(() => { try { dailyVideoWorkflowStatus(); } catch (_) {} }, 3000);
    } else {
      showToast((res && res.error) || '重合成失败', 'error');
    }
  } catch (e) {
    showToast('重合成失败: ' + (e.message || e), 'error');
  }
}

// ═══════ 所有历史成片（跨来源，支持重合成）═══════
async function loadRerenderableJobs() {
  const box = document.getElementById('rerenderJobList');
  if (!box) return;
  const kw = (document.getElementById('rerenderJobSearch') || {}).value || '';
  const srcFilter = (document.getElementById('rerenderSourceFilter') || {}).value || 'all';
  safeSetHTML(box, '<div style="text-align:center; color:var(--dim); padding:16px; font-size:12px"><span class="spinner"></span> 加载中…</div>');
  try {
    const res = await api('matrix_list_rerenderable_jobs', { keyword: kw, limit: 200 });
    if (!res || !res.success) {
      safeSetHTML(box, `<div style="color:#f87171; padding:12px; font-size:12px">${escapeHtml((res && res.error) || '加载失败')}</div>`);
      return;
    }
    let items = res.items || [];
    if (srcFilter !== 'all') items = items.filter(it => it.source === srcFilter);
    if (!items.length) {
      safeSetHTML(box, '<div style="text-align:center; color:var(--dim); padding:16px; font-size:12px">没有匹配的历史视频</div>');
      return;
    }
    const srcColor = { manual: '#38bdf8', daily: '#a78bfa', asr: '#f59e0b' };
    safeSetHTML(box, `<div style="font-size:11px; color:var(--dim); margin-bottom:8px">共 ${items.length} 条历史成片（新→旧）· 素材已核销/丢失的置灰不可重合成</div>` +
      items.map(it => {
        const canRerender = it.materials_ok;
        const sc = srcColor[it.source] || '#94a3b8';
        const srcBadge = `<span style="font-size:10px; padding:1px 6px; border-radius:8px; background:${sc}22; color:${sc}; border:1px solid ${sc}55; flex:0 0 auto">${escapeHtml(it.source_label || '未知')}</span>`;
        const matBadge = canRerender
          ? `<span style="font-size:10px; color:#6ee7b7; flex:0 0 auto">📦${it.material_count}</span>`
          : `<span style="font-size:10px; color:#f87171; flex:0 0 auto">⚠️缺${it.missing_count}/${it.material_count}${it.quality_confirmed ? '·已核销' : ''}</span>`;
        const btn = canRerender
          ? `<button class="btn btn-secondary btn-small" style="padding:4px 12px; font-size:12px; border-color:#f59e0b; color:#f59e0b; flex:0 0 auto"
               onclick="rerenderJobFromPanel('${String(it.job_id).replace(/'/g, "\\'")}', '${String(it.title).replace(/'/g, "\\'")}')">🔄 重合成</button>`
          : `<button class="btn btn-secondary btn-small" style="padding:4px 12px; font-size:12px; opacity:.4; cursor:not-allowed; flex:0 0 auto" disabled title="素材已核销或丢失，无法重合成">🔄 不可用</button>`;
        const openLink = it.video_exists
          ? `<a href="#" onclick="event.preventDefault(); dailyVideoOpenLocalFile('${String(it.video_path).replace(/'/g, "\\'")}')" style="color:#5eead4; font-size:11px; flex:0 0 auto">📂</a>`
          : '';
        const verCount = it.version_count || 1;
        const verBadge = verCount > 1
          ? `<span onclick="toggleOlderVersions('${String(it.job_id).replace(/'/g, "\\'")}')" style="font-size:10px; padding:1px 6px; border-radius:8px; background:#64748b22; color:#94a3b8; border:1px solid #64748b55; cursor:pointer; flex:0 0 auto" title="点击展开/收起旧版本">🕘${verCount}版 ▾</span>`
          : '';
        const olderRows = (it.older_versions && it.older_versions.length)
          ? `<div id="older_${String(it.job_id).replace(/[^a-zA-Z0-9]/g, '_')}" style="display:none; margin:2px 0 8px 24px">
              ${it.older_versions.map(ov => {
                const ovBtn = ov.materials_ok
                  ? `<button class="btn btn-secondary btn-small" style="padding:2px 8px; font-size:11px; border-color:#f59e0b; color:#f59e0b; flex:0 0 auto" onclick="rerenderJobFromPanel('${String(ov.job_id).replace(/'/g, "\\'")}', '${String(it.title).replace(/'/g, "\\'")}')">🔄</button>`
                  : `<button class="btn btn-secondary btn-small" style="padding:2px 8px; font-size:11px; opacity:.4; cursor:not-allowed; flex:0 0 auto" disabled>🔄</button>`;
                const ovOpen = ov.video_exists ? `<a href="#" onclick="event.preventDefault(); dailyVideoOpenLocalFile('${String(ov.video_path).replace(/'/g, "\\'")}')" style="color:#5eead4; font-size:11px; flex:0 0 auto">📂</a>` : '';
                return `<div style="display:flex; align-items:center; gap:8px; padding:4px 8px; border-left:2px solid var(--border); margin-bottom:3px; font-size:11px; color:var(--dim)">
                  <span style="flex:0 0 auto">↳ 旧版本</span>
                  <span style="flex:1 1 auto">${escapeHtml((ov.created_at || '').slice(5, 16))}</span>
                  <span style="flex:0 0 auto">${ov.materials_ok ? '📦' + ov.material_count : '⚠️缺' + ov.missing_count}</span>
                  ${ovOpen}${ovBtn}
                </div>`;
              }).join('')}
            </div>`
          : '';
        return `
          <div style="display:flex; align-items:center; gap:8px; padding:8px 10px; border:1px solid var(--border); border-radius:8px; margin-bottom:6px; background:rgba(255,255,255,.02)">
            ${srcBadge}
            <span style="font-weight:600; font-size:13px; flex:1 1 auto; min-width:80px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis" title="${escapeHtml(it.title)}">${escapeHtml(it.title)}</span>
            ${verBadge}
            <span style="font-size:10px; color:var(--dim); flex:0 0 auto">${escapeHtml((it.created_at || '').slice(5, 16))}</span>
            ${matBadge}
            ${openLink}
            ${btn}
          </div>${olderRows}`;
      }).join(''));
  } catch (e) {
    safeSetHTML(box, `<div style="color:#f87171; padding:12px; font-size:12px">加载失败: ${escapeHtml(e.message || String(e))}</div>`);
  }
}

async function rerenderJobFromPanel(jobId, name) {
  if (!jobId) { showToast('缺少任务ID', 'error'); return; }
  if (!await confirm(`重新合成这条历史视频？\n\n《${name || jobId}》\n\n用当前最新代码 + 原任务的标题/文案/素材重出一条（原片保留，素材不会被删）。`)) return;
  try {
    const res = await api('matrix_rerender_from_job', { source_job_id: jobId, target_title: name, async_job: true });
    if (res && res.success) {
      showToast(res.message || '已入队重合成，稍候查看', 'success');
      if (res.job_id && typeof fastMixPollJob === 'function') {
        try { fastMixPollJob(res.job_id); } catch (_) {}
      }
      setTimeout(() => { try { loadRerenderableJobs(); } catch (_) {} }, 4000);
    } else {
      showToast((res && res.error) || '重合成失败', 'error');
    }
  } catch (e) {
    showToast('重合成失败: ' + (e.message || e), 'error');
  }
}

// 展开/收起某标题的旧版本
function toggleOlderVersions(jobId) {
  const id = 'older_' + String(jobId).replace(/[^a-zA-Z0-9]/g, '_');
  const el = document.getElementById(id);
  if (el) el.style.display = (el.style.display === 'none') ? 'block' : 'none';
}

// 🧹 清理重复历史成片：同标题只保留最新，删除旧 job 记录（不删素材/成片文件）
async function purgeDuplicateMixJobs() {
  const kw = (document.getElementById('rerenderJobSearch') || {}).value || '';
  try {
    // 先 dry_run 预览删多少条
    const preview = await api('matrix_purge_duplicate_mix_jobs', { keyword: kw, dry_run: true });
    if (!preview || !preview.success) { showToast((preview && preview.error) || '预览失败', 'error'); return; }
    const n = preview.would_delete || 0;
    if (n === 0) { showToast('没有重复记录需要清理', 'success'); return; }
    if (!await confirm(`清理重复历史记录？\n\n将删除 ${n} 条旧版本记录（每个标题只保留最新一条）。\n\n⚠️ 只删列表记录，磁盘上的素材和成片文件不会被删除。`)) return;
    const res = await api('matrix_purge_duplicate_mix_jobs', { keyword: kw, dry_run: false });
    if (res && res.success) {
      showToast(`已清理 ${res.deleted} 条重复记录，保留 ${res.kept_titles} 个视频`, 'success');
      loadRerenderableJobs();
    } else {
      showToast((res && res.error) || '清理失败', 'error');
    }
  } catch (e) {
    showToast('清理失败: ' + (e.message || e), 'error');
  }
}

// 🗑️ 清理未合格核销成片：48小时超期未核销或全量未核销物理清理
async function cleanupUnqualifiedVideos(cleanAll = false) {
  const scopeDesc = cleanAll ? '全部历史未合格核销' : '超过48小时未合格核销';
  try {
    // 先 dry_run 预览
    const preview = await api('matrix_cleanup_unqualified_videos', {
      max_age_hours: 48.0,
      clean_all_unconfirmed: Boolean(cleanAll),
      dry_run: true
    });
    if (!preview || !preview.success) {
      showToast((preview && preview.error) || '巡检预览失败', 'error');
      return;
    }
    const recCount = preview.unconfirmed_records_count || 0;
    const freedMb = preview.freed_mb || 0;
    const taskCount = preview.removed_tasks_count || 0;
    if (recCount === 0 && freedMb === 0) {
      showToast(`当前没有符合条件的${scopeDesc}视频需要清理`, 'success');
      return;
    }
    const tip = `确认执行【${scopeDesc}】物理删除与台账清理？\n\n` +
      `• 待清理成片记录: ${recCount} 条\n` +
      `• 待删除批次目录: ${preview.deleted_batch_dirs_count || 0} 个\n` +
      `• 待移除待发布任务: ${taskCount} 个\n` +
      `• 预计释放磁盘空间: 约 ${freedMb} MB\n\n` +
      `⚠️ 提示：已合格核销的成片受绝对保护，不会被删除；此操作不可逆。`;
    if (!await confirm(tip)) return;

    const res = await api('matrix_cleanup_unqualified_videos', {
      max_age_hours: 48.0,
      clean_all_unconfirmed: Boolean(cleanAll),
      dry_run: false
    });
    if (res && res.success) {
      showToast(`清理成功！释放 ${res.freed_mb || 0} MB，清理 ${res.unconfirmed_records_count || 0} 部未核销视频`, 'success');
      if (typeof loadRerenderableJobs === 'function') loadRerenderableJobs();
      if (typeof directPubLoadVideos === 'function') directPubLoadVideos();
    } else {
      showToast((res && res.error) || '清理失败', 'error');
    }
  } catch (e) {
    showToast('清理失败: ' + (e.message || e), 'error');
  }
}

async function dailyVideoOpenLocalFile(localPath) {
  try {
    const res = await api('register_media_path', { path: localPath, kind: 'preview' });
    if (res && res.success && res.url) {
      window.open(res.url, '_blank');
    } else {
      showToast(res && res.error || '无法打开该文件', 'error');
    }
  } catch (e) {
    showToast('打开失败：' + (e.message || e), 'error');
  }
}

// ═══ v10.15 / v10.30：素材总览 —— 四类各自独立打开与编辑 ═══
window.MATERIAL_OVERVIEW_CACHE = { real: null, library: null, ai: null, gdrive: null };
window.MATERIAL_OVERVIEW_EDITOR = { kind: null, filter: 'all', q: '' };

async function materialOverviewLoad() {
  await Promise.allSettled([
    materialOverviewLoadReal(),
    materialOverviewLoadLibrary(),
    materialOverviewLoadAi(),
    materialOverviewLoadGdrive()
  ]);
}

async function materialOverviewLoadGdrive(force = false) {
  const countEl = document.getElementById('materialOverviewGdriveCount');
  const prevEl = document.getElementById('materialOverviewGdrivePreview');
  if (!countEl || !prevEl) return;
  try {
    const statusRes = await api('gdrive_status');
    if (!statusRes || !statusRes.success || !statusRes.mounted) {
      countEl.textContent = '未挂载';
      prevEl.innerHTML = '<div style="grid-column:span 3; color:var(--dim); font-size:12px; text-align:center; padding:20px">Google Drive 未挂载</div>';
      return;
    }
    countEl.textContent = `${statusRes.quota_total} · ${statusRes.account}`;
    const listRes = await api('gdrive_list_folder', { rel_path: '本机归档/03_图片', filter_type: 'media' });
    if (listRes && listRes.success && Array.isArray(listRes.files) && listRes.files.length > 0) {
      const previews = listRes.files.slice(0, 6).map(f => ({ ...f, path: f.abs_path }));
      MATERIAL_OVERVIEW_CACHE.gdrive = { total: listRes.files.length, items: listRes.files, previews };
      prevEl.innerHTML = previews.map(m => materialThumbHtml(m, 'gdrive')).join('');
    } else {
      prevEl.innerHTML = '<div style="grid-column:span 3; color:var(--dim); font-size:12px; text-align:center; padding:20px">☁️ 云盘已就绪，点击下方浏览与拉取素材</div>';
    }
  } catch (e) {
    countEl.textContent = '读取异常';
    prevEl.innerHTML = `<div style="grid-column:span 3; color:var(--warn); font-size:12px">${escapeHtml(e.message || e)}</div>`;
  }
}

async function materialOverviewLoadReal() {
  const countEl = document.getElementById('materialOverviewRealCount');
  const prevEl = document.getElementById('materialOverviewRealPreview');
  if (!countEl || !prevEl) return;
  try {
    const res = await api('list_real_profile_media');
    if (!res || !res.success) throw new Error(res && res.error || '读取失败');
    MATERIAL_OVERVIEW_CACHE.real = res;
    const total = res.total || 0;
    const groups = res.groups || [];
    countEl.textContent = `${total} 个 · ${groups.length} 资源`;
    const previews = [];
    for (const g of groups) {
      for (const m of (g.media || [])) {
        previews.push({ ...m, group_title: g.title, profile_id: g.profile_id || m.profile_id });
        if (previews.length >= 6) break;
      }
      if (previews.length >= 6) break;
    }
    prevEl.innerHTML = previews.length
      ? previews.map(m => materialThumbHtml(m, 'real')).join('')
      : '<div style="grid-column:span 3; color:var(--dim); font-size:12px; text-align:center; padding:20px">暂无档案素材</div>';
  } catch (e) {
    countEl.textContent = '读取失败';
    safeSetHTML(prevEl, `<div style="grid-column:span 3; color:var(--warn); font-size:12px">${escapeHtml(e.message || e)}</div>`);
  }
}

async function materialOverviewLoadLibrary() {
  const countEl = document.getElementById('materialOverviewLibraryCount');
  const prevEl = document.getElementById('materialOverviewLibraryPreview');
  if (!countEl || !prevEl) return;
  // 确保最新 state
  try { await matrixLoadState(); } catch (_) {}
  const items = (MATRIX_STATE && MATRIX_STATE.materials && MATRIX_STATE.materials.items) || [];
  const all = items.filter(i => i.path);
  const selected = all.filter(i => i.selected !== false);
  countEl.textContent = `${all.length} 个 · 选用 ${selected.length}`;
  const previews = all.slice(0, 6);
  if (previews.length) {
    const fresh = await Promise.all(previews.map(async m => {
      try {
        const res = await api('register_media_path', { path: m.path, kind: m.type || 'preview' });
        return { ...m, media_url: (res && res.success && res.url) ? res.url : (m.media_url || '') };
      } catch (e) {
        return m;
      }
    }));
    MATERIAL_OVERVIEW_CACHE.library = { total: all.length, items: all, previews: fresh };
    safeSetHTML(prevEl, fresh.map(m => materialThumbHtml(m, 'library')).join(''));
  } else {
    MATERIAL_OVERVIEW_CACHE.library = { total: 0, items: [], previews: [] };
    safeSetHTML(prevEl, '<div style="grid-column:span 3; color:var(--dim); font-size:12px; text-align:center; padding:20px">暂无库存素材，向下扫描目录</div>');
  }
}

let _materialOverviewAiInFlight = null;

async function materialOverviewLoadAi(force = false) {
  const countEl = document.getElementById('materialOverviewAiCount');
  const prevEl = document.getElementById('materialOverviewAiPreview');
  if (!countEl || !prevEl) return;

  // 1. 若已有缓存且非强制刷新，先渲染缓存实现毫秒级展现
  if (MATERIAL_OVERVIEW_CACHE.ai && Array.isArray(MATERIAL_OVERVIEW_CACHE.ai.items) && !force) {
    _renderMaterialOverviewAiData(MATERIAL_OVERVIEW_CACHE.ai, countEl, prevEl);
  } else if (!MATERIAL_OVERVIEW_CACHE.ai || force) {
    countEl.innerHTML = '<span style="color:var(--dim); font-size:11px">正在读取...</span>';
    if (!prevEl.children.length || force) {
      safeSetHTML(prevEl, '<div style="grid-column:span 3; color:var(--dim); font-size:12px; text-align:center; padding:25px"><div style="display:inline-block; font-size:18px; margin-bottom:4px">⏳</div><br>正在读取三大素材库...</div>');
    }
  }

  // 2. 防抖与并发复用
  if (_materialOverviewAiInFlight) {
    try {
      const res = await _materialOverviewAiInFlight;
      if (res && res.success) _renderMaterialOverviewAiData(res, countEl, prevEl);
      return res;
    } catch (_) {}
  }

  _materialOverviewAiInFlight = (async () => {
    try {
      const res = await api('list_ai_media_today');
      if (!res || !res.success) throw new Error(res && res.error || '读取失败');
      MATERIAL_OVERVIEW_CACHE.ai = res;
      _renderMaterialOverviewAiData(res, countEl, prevEl);
      return res;
    } catch (e) {
      if (countEl) countEl.textContent = '读取失败';
      if (prevEl) safeSetHTML(prevEl, `<div style="grid-column:span 3; color:var(--dim); font-size:12px; text-align:center; padding:15px"><span style="color:var(--warn)">⚠️ 读取素材库失败: ${escapeHtml(e.message || String(e))}</span><br><button class="btn btn-secondary btn-small" onclick="materialOverviewLoadAi(true)" style="margin-top:6px; font-size:11px">🔄 重试</button></div>`);
      throw e;
    } finally {
      _materialOverviewAiInFlight = null;
    }
  })();

  return _materialOverviewAiInFlight;
}

async function dedupStockMaterialsUi() {
  if (!confirm('确定执行三大素材库智能去重与瘦身？\n将自动识别同源多余切片（择优保留最长完整版）、清理无用超短切片及重复文件。')) return;
  try {
    showToast('正在扫描并执行三大素材库智能去重...', 'info');
    const res = await api('dedup_stock_materials');
    if (!res || !res.success) {
      throw new Error(res && res.error || '去重执行失败');
    }
    showToast(`去重完成！清理冗余 ${res.total_deleted} 个，释放空间 ${res.freed_mb}MB，保留优质素材 ${res.retained_count} 个`, 'success');
    await materialOverviewLoadAi(true);
  } catch (e) {
    showToast(`去重失败: ${e.message || String(e)}`, 'error');
  }
}

function _renderMaterialOverviewAiData(res, countEl, prevEl) {
  if (!countEl || !prevEl) return;
  const items = res.items || [];
  const imgN = items.filter(i => i.type === 'image' || (!i.type && !/\.(mp4|mov|avi|mkv|m4v)$/i.test(i.name || ''))).length;
  const vidN = items.filter(i => i.type === 'video' || /\.(mp4|mov|avi|mkv|m4v)$/i.test(i.name || '')).length;

  // 聚焦三大素材库 (Pexels / Pixabay / Vecteezy)
  const pexelsN = items.filter(i => (i.provider || '').toLowerCase() === 'pexels' || (i.name || '').toLowerCase().includes('pexels')).length;
  const pixabayN = items.filter(i => (i.provider || '').toLowerCase() === 'pixabay' || (i.name || '').toLowerCase().includes('pixabay')).length;
  const vecteezyN = items.filter(i => (i.provider || '').toLowerCase() === 'vecteezy' || (i.name || '').toLowerCase().includes('vecteezy')).length;

  const provParts = [];
  if (pexelsN > 0) provParts.push(`Pexels ${pexelsN}`);
  if (pixabayN > 0) provParts.push(`Pixabay ${pixabayN}`);
  if (vecteezyN > 0) provParts.push(`Vecteezy ${vecteezyN}`);
  const detailStr = provParts.length ? provParts.join(' · ') : `🎬 视频 ${vidN} / 📸 图片 ${imgN}`;
  countEl.textContent = `${items.length} 个 · ${detailStr}`;

  // 多样性抽样：前 6 张预览优先覆盖不同主体与场景，避免同一场景连续刷屏
  const sampledPreviews = [];
  const seenSubjects = new Set();
  for (const it of items) {
    const sKey = (it.subject || it.shot_type || it.business_type || it.name || '').slice(0, 15);
    if (!seenSubjects.has(sKey)) {
      seenSubjects.add(sKey);
      sampledPreviews.push(it);
      if (sampledPreviews.length >= 6) break;
    }
  }
  if (sampledPreviews.length < 6) {
    for (const it of items) {
      if (!sampledPreviews.includes(it)) {
        sampledPreviews.push(it);
        if (sampledPreviews.length >= 6) break;
      }
    }
  }

  prevEl.innerHTML = sampledPreviews.length
    ? sampledPreviews.map(m => materialThumbHtml(m, 'ai')).join('')
    : '<div style="grid-column:span 3; color:var(--dim); font-size:12px; text-align:center; padding:20px">暂无未使用三大素材库素材<br><button class="btn btn-primary btn-small" onclick="openPullStockModal()" style="margin-top:6px; font-size:11px; background:linear-gradient(135deg,#10b981,#059669)">🌐 立即拉取</button></div>';
}

function materialOverviewEscPath(p) {
  return encodeURIComponent(p || '');
}

function materialThumbHtml(m, kind) {
  const url = m.media_url || '';
  const poster = m.poster_url || '';
  const isVideo = m.type === 'video' || /\.(mp4|mov|m4v|avi|mkv)$/i.test(m.name || m.path || '');
  let mediaTag = '';
  if (url) {
    if (isVideo) {
      if (poster) {
        mediaTag = `<img alt="视频封面" src="${escapeHtml(poster)}" style="width:100%; height:100%; object-fit:cover; border-radius:4px" loading="lazy" />`;
      } else {
        mediaTag = `<video src="${escapeHtml(url)}" style="width:100%; height:100%; object-fit:cover; border-radius:4px" muted preload="metadata"></video>`;
      }
    } else {
      mediaTag = `<img alt="素材预览" src="${escapeHtml(url)}" style="width:100%; height:100%; object-fit:cover; border-radius:4px" loading="lazy" />`;
    }
  } else {
    mediaTag = `<div style="width:100%; height:100%; display:flex; align-items:center; justify-content:center; color:var(--dim); font-size:10px">${escapeHtml(m.name || '?')}</div>`;
  }
  const label = escapeHtml((m.name || '').slice(0, 20));
  const pathEnc = materialOverviewEscPath(m.path || '');
  const binding = m.strict_bound
    ? `<span style="position:absolute; left:3px; right:3px; bottom:3px; padding:2px 4px; border-radius:4px; background:rgba(76,29,149,.9); color:#ede9fe; font-size:9px; text-align:center">🔒 第${Number(m.source_video_index || 0)}集 · 分镜${Number(m.scene_index || 0)}</span>`
    : (m.business_type ? `<span style="position:absolute; left:3px; right:3px; bottom:3px; padding:1px 3px; border-radius:3px; background:rgba(0,0,0,.75); color:#a7f3d0; font-size:9px; text-align:center; overflow:hidden; text-overflow:ellipsis; white-space:nowrap">${escapeHtml(m.business_type)}</span>` : '');
  const stockBadge = m.source_type === 'stock'
    ? `<span style="position:absolute; left:3px; top:3px; padding:1px 4px; border-radius:3px; background:rgba(16,185,129,.9); color:#fff; font-size:9px; line-height:1.2; font-weight:700">🌐 ${escapeHtml(m.provider || '素材库')}</span>`
    : '';
  const shotBadge = m.shot_type
    ? `<span style="position:absolute; left:3px; top:20px; padding:1px 4px; border-radius:3px; background:rgba(37,99,235,.85); color:#fff; font-size:9px; line-height:1.2; font-weight:600">🎯 ${escapeHtml(m.shot_type)}</span>`
    : '';
  const playIcon = isVideo ? `<span style="position:absolute; top:3px; right:3px; font-size:10px; background:rgba(0,0,0,.6); border-radius:3px; padding:1px 3px; line-height:1">▶️</span>` : '';
  const tooltip = escapeHtml(m.visual_description || m.name || '');
  return `<div style="aspect-ratio:1/1; overflow:hidden; border-radius:4px; background:rgba(255,255,255,0.05); position:relative; cursor:pointer" title="${tooltip}" onclick="materialOverviewPreview('${pathEnc}')">${mediaTag}${playIcon}${stockBadge}${shotBadge}${binding}</div>`;
}

/** 打开某一类素材的独立编辑面板 */
async function materialOverviewOpenEditor(kind) {
  if (!['real', 'library', 'ai'].includes(kind)) return;
  MATERIAL_OVERVIEW_EDITOR.kind = kind;
  MATERIAL_OVERVIEW_EDITOR.filter = 'all';
  MATERIAL_OVERVIEW_EDITOR.q = '';
  // 打开前强制刷新该类
  if (kind === 'real') await materialOverviewLoadReal();
  else if (kind === 'library') await materialOverviewLoadLibrary();
  else await materialOverviewLoadAi();
  // 库存编辑：为全部条目补 media_url，便于在面板内预览
  if (kind === 'library') {
    const c = MATERIAL_OVERVIEW_CACHE.library;
    if (c && Array.isArray(c.items) && c.items.length) {
      showToast('正在准备库存预览…', 'info');
      const fresh = await Promise.all(c.items.map(async m => {
        if (m.media_url) return m;
        try {
          const res = await api('register_media_path', { path: m.path, kind: m.type || 'preview' });
          return { ...m, media_url: (res && res.success && res.url) ? res.url : (m.media_url || '') };
        } catch (_) { return m; }
      }));
      c.items = fresh;
      MATERIAL_OVERVIEW_CACHE.library = c;
    }
  }
  materialOverviewRenderEditor();
}

/** 兼容旧按钮名 */
function materialOverviewOpenAll(kind) {
  return materialOverviewOpenEditor(kind);
}

function materialOverviewKindMeta(kind) {
  return {
    real: { title: '真实档案素材', color: '#10b981', hint: '按资源档案分组 · 预览 / 定位 / 跳转资源管理编辑' },
    library: { title: '通用库存素材', color: '#93c5fd', hint: '混剪 Library · 预览 / 选用 / 定位 / 删除' },
    ai: { title: '未使用三大素材库素材', color: '#10b981', hint: '三大素材库 (Pexels · Pixabay · Vecteezy) 高清实拍 API 资源 · 显示所有已抓取未核销素材，合成时优先匹配' },
  }[kind] || { title: kind, color: 'var(--text)', hint: '' };
}

function materialOverviewCollectItems(kind) {
  const c = MATERIAL_OVERVIEW_CACHE[kind];
  if (!c) return [];
  if (kind === 'real') {
    const out = [];
    for (const g of (c.groups || [])) {
      for (const m of (g.media || [])) {
        out.push({
          ...m,
          group_title: g.title || m.group_title || '',
          profile_id: g.profile_id || m.profile_id || '',
          kind: 'real',
        });
      }
    }
    return out;
  }
  if (kind === 'library') {
    return (c.items || []).map(m => ({ ...m, kind: 'library' }));
  }
  return (c.items || []).map(m => ({ ...m, kind: 'ai' }));
}

function materialOverviewFilteredItems() {
  const kind = MATERIAL_OVERVIEW_EDITOR.kind;
  const filter = MATERIAL_OVERVIEW_EDITOR.filter || 'all';
  const q = (MATERIAL_OVERVIEW_EDITOR.q || '').trim().toLowerCase();
  let items = materialOverviewCollectItems(kind);
  if (filter === 'image') {
    items = items.filter(m => m.type === 'image' || (!m.type && !/\.(mp4|mov|m4v|avi|mkv)$/i.test(m.name || m.path || '')));
  } else if (filter === 'video') {
    items = items.filter(m => m.type === 'video' || /\.(mp4|mov|m4v|avi|mkv)$/i.test(m.name || m.path || ''));
  } else if (filter === 'selected') {
    items = items.filter(m => m.selected !== false);
  } else if (filter === 'unselected') {
    items = items.filter(m => m.selected === false);
  }
  if (q) {
    items = items.filter(m =>
      String(m.name || '').toLowerCase().includes(q)
      || String(m.path || '').toLowerCase().includes(q)
      || String(m.group_title || '').toLowerCase().includes(q)
      || String(m.tag || '').toLowerCase().includes(q)
      || String(m.source_job_id || '').toLowerCase().includes(q)
      || String(m.binding_label || '').toLowerCase().includes(q)
      || String(m.visual_description || '').toLowerCase().includes(q)
      || String(m.shot_type || '').toLowerCase().includes(q)
      || String(m.subject || '').toLowerCase().includes(q)
      || String(m.environment || '').toLowerCase().includes(q)
      || String(m.provider || '').toLowerCase().includes(q)
    );
  }
  return items;
}

function materialOverviewRenderEditor() {
  const kind = MATERIAL_OVERVIEW_EDITOR.kind;
  if (!kind) return;
  const meta = materialOverviewKindMeta(kind);
  const items = materialOverviewFilteredItems();
  const all = materialOverviewCollectItems(kind);
  const imgN = all.filter(m => m.type === 'image' || (!m.type && !/\.(mp4|mov|avi|mkv|m4v)$/i.test(m.name || ''))).length;
  const vidN = all.filter(m => m.type === 'video' || /\.(mp4|mov|avi|mkv|m4v)$/i.test(m.name || '')).length;

  const filterBtn = (key, label) => {
    const active = (MATERIAL_OVERVIEW_EDITOR.filter || 'all') === key;
    return `<button class="btn ${active ? 'btn-primary' : 'btn-secondary'} btn-small" style="padding:4px 10px; font-size:11px" onclick="materialOverviewSetFilter('${key}')">${label}</button>`;
  };

  let toolbarExtra = '';
  if (kind === 'real') {
    toolbarExtra = `
      <button class="btn btn-secondary btn-small" style="padding:4px 10px; font-size:11px" onclick="switchTab('growth-conversion'); setTimeout(()=>switchSubTab('growth-conversion','resource-management'),200); document.getElementById('materialOverviewModal')?.remove()">📁 资源管理编辑</button>`;
  } else if (kind === 'library') {
    toolbarExtra = `
      <button class="btn btn-secondary btn-small" style="padding:4px 10px; font-size:11px" onclick="document.getElementById('materialOverviewModal')?.remove(); document.getElementById('fastMixMaterialDir')?.scrollIntoView({behavior:'smooth'})">⬇️ 去扫描目录</button>`;
  } else if (kind === 'ai') {
    toolbarExtra = `
      <button class="btn btn-primary btn-small" style="padding:4px 12px; font-size:11px; background:linear-gradient(135deg,#10b981,#059669); color:#fff; font-weight:600" onclick="openPullStockModal()">🌐 从三大素材库拉取</button>
      <button class="btn btn-secondary btn-small" style="padding:4px 10px; font-size:11px" onclick="materialOverviewOpenAiFolder('stock')">🗂 打开素材库目录</button>`;
  }

  const body = `
    <div style="display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:12px">
      ${filterBtn('all', `全部 ${all.length}`)}
      ${filterBtn('image', `图片 ${imgN}`)}
      ${filterBtn('video', `视频 ${vidN}`)}
      ${kind === 'library' ? filterBtn('selected', '已选用') : ''}
      ${kind === 'library' ? filterBtn('unselected', '已取消') : ''}
      <input id="materialOverviewSearch" type="search" placeholder="搜索文件名/路径/分组" value="${escapeHtml(MATERIAL_OVERVIEW_EDITOR.q || '')}"
        oninput="materialOverviewSetQuery(this.value)"
        style="flex:1; min-width:160px; padding:6px 10px; border-radius:6px; border:1px solid var(--border); background:var(--card2); color:var(--text); font-size:12px" />
      <button class="btn btn-secondary btn-small" style="padding:4px 10px; font-size:11px" onclick="materialOverviewRefreshEditor()">🔄 刷新</button>
      ${toolbarExtra}
    </div>
    <div style="font-size:12px; color:var(--dim); margin-bottom:10px">${escapeHtml(meta.hint)} · 当前显示 <b style="color:var(--text)">${items.length}</b> 个</div>
    <div id="materialOverviewEditorGrid" style="display:grid; grid-template-columns:repeat(auto-fill, minmax(168px, 1fr)); gap:10px; max-height:62vh; overflow:auto; padding-right:4px">
      ${items.length ? materialOverviewCardsHtml(items, kind) : '<div style="grid-column:1/-1; text-align:center; color:var(--dim); padding:40px">没有匹配素材</div>'}
    </div>
  `;
  materialOverviewShowModal(`${meta.title} · 独立编辑`, body, meta.color);
}

function materialOverviewCardsHtml(items, kind) {
  if (kind !== 'ai') return items.map(m => materialOverviewEditorCardHtml(m, kind)).join('');
  const groups = new Map();
  items.forEach(item => {
    const key = item.group_key || item.source_type || 'stock';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  });
  return [...groups.values()].map(groupItems => {
    const first = groupItems[0] || {};
    const label = first.group_label || first.source_label || '未使用三大素材库素材';
    const lock = first.strict_bound ? '🔒 严格绑定' : '🌐 高清实拍';
    return `
      <section style="grid-column:1/-1; border:1px solid ${first.strict_bound ? 'rgba(139,92,246,.35)' : 'rgba(16,185,129,.2)'}; border-radius:9px; padding:9px; background:rgba(255,255,255,.02)">
        <div style="display:flex; justify-content:space-between; gap:8px; margin-bottom:8px; font-size:11px">
          <b style="color:${first.strict_bound ? '#c4b5fd' : '#6ee7b7'}">${escapeHtml(label)}</b>
          <span style="color:var(--dim)">${lock} · ${groupItems.length} 个</span>
        </div>
        <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(210px, 1fr)); gap:10px">
          ${groupItems.map(m => materialOverviewEditorCardHtml(m, kind)).join('')}
        </div>
      </section>`;
  }).join('');
}

function materialOverviewEditorCardHtml(m, kind) {
  const pathEnc = materialOverviewEscPath(m.path || '');
  const isVideo = m.type === 'video' || /\.(mp4|mov|m4v|avi|mkv)$/i.test(m.name || m.path || '');
  const url = m.media_url || '';
  const poster = m.poster_url || '';
  const selected = m.selected !== false;
  let preview = '';
  if (url) {
    if (isVideo) {
      if (poster) {
        preview = `<div style="position:relative; width:100%; height:150px; overflow:hidden; border-radius:6px; background:#0f172a">
          <img src="${escapeHtml(poster)}" style="width:100%; height:100%; object-fit:cover" alt="" loading="lazy">
          <span style="position:absolute; bottom:6px; right:6px; font-size:11px; background:rgba(0,0,0,.7); color:#fff; border-radius:4px; padding:2px 6px">▶️ 视频</span>
        </div>`;
      } else {
        preview = `<div style="width:100%; height:150px; overflow:hidden; border-radius:6px; background:#0f172a"><video src="${escapeHtml(url)}" muted preload="metadata" style="width:100%; height:100%; object-fit:cover"></video></div>`;
      }
    } else {
      preview = `<div style="width:100%; height:150px; overflow:hidden; border-radius:6px; background:#0f172a"><img src="${escapeHtml(url)}" style="width:100%; height:100%; object-fit:cover" alt="" loading="lazy"></div>`;
    }
  } else {
    preview = `<div style="width:100%; height:150px; display:flex; align-items:center; justify-content:center; border-radius:6px; background:rgba(255,255,255,.06); color:var(--dim); font-size:11px; padding:8px; text-align:center">${escapeHtml(m.name || '?')}</div>`;
  }
  const badge = isVideo ? '🎬 视频' : '🖼️ 图片';
  const group = m.binding_label || m.group_label || m.group_title || m.tag || '';
  const strictBadge = m.strict_bound
    ? '<span style="font-size:10px; padding:1px 6px; border-radius:10px; background:rgba(139,92,246,.2); color:#c4b5fd">🔒 严格绑定</span>'
    : '';
  const stockBadge = m.source_type === 'stock'
    ? `<span style="font-size:10px; padding:1px 6px; border-radius:10px; background:rgba(16,185,129,.2); color:#6ee7b7">🌐 ${escapeHtml(m.provider || '三大素材库')}${m.business_type ? ' · ' + escapeHtml(m.business_type) : ''}</span>`
    : '';
  const shotBadge = m.shot_type
    ? `<span style="font-size:10px; padding:1px 6px; border-radius:10px; background:rgba(59,130,246,.2); color:#93c5fd; border:1px solid rgba(59,130,246,.3)">🎯 ${escapeHtml(m.shot_type)}</span>`
    : '';
  const resBadge = (m.width && m.height)
    ? `<span style="font-size:10px; padding:1px 6px; border-radius:10px; background:rgba(245,158,11,.18); color:#fcd34d; border:1px solid rgba(245,158,11,.3)">📐 ${Number(m.width)}×${Number(m.height)}</span>`
    : '';
  const statusBadge = m.status_label
    ? `<span style="font-size:10px; padding:1px 6px; border-radius:10px; background:rgba(16,185,129,.15); color:#a7f3d0; border:1px solid rgba(16,185,129,.3)">${escapeHtml(m.status_label)}</span>`
    : '';
  const selBadge = kind === 'library'
    ? `<span style="font-size:10px; padding:1px 6px; border-radius:10px; ${selected ? 'background:rgba(16,185,129,.2);color:#6ee7b7' : 'background:rgba(239,68,68,.15);color:#fca5a5'}">${selected ? '选用中' : '已取消'}</span>`
    : '';

  const visualDescHtml = m.visual_description
    ? `<div style="font-size:10px; color:#cbd5e1; background:rgba(0,0,0,.45); padding:6px 8px; border-radius:5px; line-height:1.4; border-left:3px solid #10b981; margin:2px 0" title="${escapeHtml(m.visual_description)}">
        <span style="color:#34d399; font-weight:600">📝 画面描述：</span>${escapeHtml(m.visual_description)}
       </div>`
    : '';

  let actions = `
    <button class="btn btn-secondary" style="padding:3px 6px; font-size:11px; flex:1" onclick="materialOverviewPreview('${pathEnc}')">👁 预览</button>
    <button class="btn btn-secondary" style="padding:3px 6px; font-size:11px; flex:1" onclick="materialOverviewReveal('${pathEnc}')">🔍 定位</button>`;
  if (kind === 'library') {
    actions += selected
      ? `<button class="btn btn-secondary" style="padding:3px 6px; font-size:11px; flex:1" onclick="materialOverviewToggleSelected('${pathEnc}', false)">🚫 取消</button>`
      : `<button class="btn btn-secondary" style="padding:3px 6px; font-size:11px; flex:1" onclick="materialOverviewToggleSelected('${pathEnc}', true)">✅ 选用</button>`;
  }
  if (kind === 'real') {
    const pid = encodeURIComponent(m.profile_id || '');
    actions += `<button class="btn btn-secondary" style="padding:3px 6px; font-size:11px; flex:1" onclick="materialOverviewGotoProfile('${pid}')">📝 档案</button>`;
  }
  if (kind === 'library' || kind === 'real' || (kind === 'ai' && !m.strict_bound)) {
    actions += `<button class="btn btn-warning" style="padding:3px 6px; font-size:11px; flex:1; background:rgba(239,68,68,.15); color:#fecaca; border:1px solid rgba(239,68,68,.35)" onclick="materialOverviewDelete('${pathEnc}', '${escapeHtml((m.name || '').replace(/'/g, ''))}', '${kind}')">🗑 删除</button>`;
  }

  const rawTitle = String(m.title || '').trim();
  const hasCnTitle = /[一-龥]/.test(rawTitle);
  const cardTitle = (hasCnTitle ? rawTitle : '') || (m.subject ? `【${m.business_type || '农业实拍'}】${m.shot_type || '田间实景'}·${m.subject}` : rawTitle);
  const titleHtml = cardTitle ? `<div style="font-size:12px; font-weight:600; color:#38bdf8; line-height:1.3">${escapeHtml(cardTitle)}</div>` : '';

  return `
    <div class="material-card" style="border:1px solid var(--border); border-radius:8px; padding:8px; background:rgba(255,255,255,.03); display:flex; flex-direction:column; gap:6px; opacity:${kind === 'library' && !selected ? '0.65' : '1'}">
      ${preview}
      ${titleHtml}
      <div style="font-size:10px; color:var(--dim); line-height:1.2; word-break:break-all" title="${escapeHtml(m.path || '')}">${escapeHtml(m.name || '')}</div>
      <div style="font-size:10px; color:var(--dim); display:flex; justify-content:space-between; gap:4px; align-items:center; flex-wrap:wrap">
        <span>${badge}${group ? ' · ' + escapeHtml(String(group).slice(0, 32)) : ''}</span>
        ${stockBadge}
        ${shotBadge}
        ${resBadge}
        ${statusBadge}
        ${selBadge}
        ${strictBadge}
      </div>
      ${visualDescHtml}
      ${m.strict_bound ? `<div style="font-size:10px; color:#c4b5fd; line-height:1.35" title="${escapeHtml(m.source_bundle_id || '')}">任务 ${escapeHtml(m.source_job_id || '')} · 第${Number(m.source_video_index || 0)}集 · 分镜${Number(m.scene_index || 0)}；仅供本集定向混剪</div>` : ''}
      <div class="action-bar" style="margin:0; gap:4px; flex-wrap:wrap">${actions}</div>
    </div>`;
}

function materialOverviewShowModal(title, bodyHtml, accent) {
  let modal = document.getElementById('materialOverviewModal');
  if (!modal) {
    modal = document.createElement('div');
    modal.id = 'materialOverviewModal';
    modal.style.cssText = 'position:fixed; inset:0; background:rgba(0,0,0,0.78); z-index:10000; display:flex; align-items:center; justify-content:center; padding:16px';
    modal.onclick = e => { if (e.target === modal) modal.remove(); };
    document.body.appendChild(modal);
  }
  const color = accent || 'var(--text)';
  modal.innerHTML = `
    <div style="background:var(--card); border-radius:12px; max-width:96vw; width:1100px; max-height:92vh; overflow:hidden; padding:18px 20px; border:1px solid var(--border); display:flex; flex-direction:column">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; gap:12px">
        <h3 style="margin:0; color:${color}; font-size:16px">${escapeHtml(title)}</h3>
        <button onclick="document.getElementById('materialOverviewModal').remove()" style="background:none; border:none; color:var(--dim); font-size:24px; cursor:pointer; line-height:1">×</button>
      </div>
      <div style="overflow:auto; flex:1">${bodyHtml}</div>
    </div>`;
}

function materialOverviewSetFilter(filter) {
  MATERIAL_OVERVIEW_EDITOR.filter = filter || 'all';
  materialOverviewRenderEditor();
}

function materialOverviewSetQuery(q) {
  MATERIAL_OVERVIEW_EDITOR.q = q || '';
  // 轻量重渲染网格，保留输入焦点
  const grid = document.getElementById('materialOverviewEditorGrid');
  if (!grid) {
    materialOverviewRenderEditor();
    return;
  }
  const items = materialOverviewFilteredItems();
  const kind = MATERIAL_OVERVIEW_EDITOR.kind;
  grid.innerHTML = items.length
    ? materialOverviewCardsHtml(items, kind)
    : '<div style="grid-column:1/-1; text-align:center; color:var(--dim); padding:40px">没有匹配素材</div>';
}

async function materialOverviewRefreshEditor() {
  const kind = MATERIAL_OVERVIEW_EDITOR.kind;
  if (kind === 'real') await materialOverviewLoadReal();
  else if (kind === 'library') await materialOverviewLoadLibrary();
  else if (kind === 'ai') await materialOverviewLoadAi();
  materialOverviewRenderEditor();
  showToast('已刷新', 'success');
}

// ═══════ 三大素材库 (Pexels / Pixabay / Vecteezy) 业务拉取模态框 ═══════
const PULL_STOCK_STATE = {
  selectedBiz: 'land_inspection',
  mediaType: 'both',
  count: 4,
  provider: 'all',
  isPulling: false
};

const DEFAULT_STOCK_BUSINESS_OPTIONS = [
  { id: 'land_inspection', icon: '🌾', name: '土地流转与实勘', desc: '农田航拍、地块边界、水利灌溉、土质核验、园区全景' },
  { id: 'produce_harvest', icon: '🍎', name: '农产品供需与果蔬丰收', desc: '果园采摘、蔬菜大棚、瓜果丰收、农产品源头、供需对接' },
  { id: 'facility_greenhouse', icon: '🏡', name: '设施农业与现代温室', desc: '连栋温室、现代大棚、智慧农业、无土栽培、水肥一体化' },
  { id: 'grain_field', icon: '🌾', name: '大田粮油规模种植', desc: '水稻梯田、小麦麦浪、玉米田园、大豆丰产、生态农田' },
  { id: 'farm_machinery', icon: '🚜', name: '现代农机装备作业', desc: '联合收割机、大马力拖拉机、机械化耕作、农机轰鸣' },
  { id: 'specialty_crops', icon: '🍵', name: '特色经济林果与茶园', desc: '高山茶园、经济林木、中药材基地、特色林果、生态茶山' }
];

async function openPullStockModal() {
  let modal = document.getElementById('pullStockModal');
  if (!modal) {
    modal = document.createElement('div');
    modal.id = 'pullStockModal';
    modal.style.cssText = 'position:fixed; inset:0; background:rgba(0,0,0,0.8); z-index:11000; display:flex; align-items:center; justify-content:center; padding:16px';
    modal.onclick = e => { if (e.target === modal && !PULL_STOCK_STATE.isPulling) modal.remove(); };
    document.body.appendChild(modal);
  }

  let bizOptions = DEFAULT_STOCK_BUSINESS_OPTIONS;
  try {
    const res = await api('get_stock_business_types');
    if (res && res.success && Array.isArray(res.business_types) && res.business_types.length > 0) {
      bizOptions = res.business_types;
    }
  } catch (_) {}

  renderPullStockModalContent(bizOptions);
}

function renderPullStockModalContent(bizOptions) {
  const modal = document.getElementById('pullStockModal');
  if (!modal) return;

  const bizList = bizOptions || DEFAULT_STOCK_BUSINESS_OPTIONS;
  const bizCardsHtml = bizList.map(b => {
    const isSelected = PULL_STOCK_STATE.selectedBiz === b.id;
    return `
      <div onclick="selectPullStockBiz('${b.id}')" style="cursor:pointer; padding:10px 12px; border-radius:8px; border:2px solid ${isSelected ? '#10b981' : 'var(--border)'}; background:${isSelected ? 'rgba(16,185,129,0.12)' : 'rgba(255,255,255,0.03)'}; transition:all .2s; display:flex; flex-direction:column; gap:4px">
        <div style="display:flex; justify-content:space-between; align-items:center">
          <span style="font-weight:700; color:${isSelected ? '#6ee7b7' : 'var(--text)'}; font-size:13px">${escapeHtml(b.icon || '🌾')} ${escapeHtml(b.name)}</span>
          ${isSelected ? '<span style="color:#10b981; font-weight:800; font-size:14px">✓</span>' : ''}
        </div>
        <div style="font-size:11px; color:var(--dim); line-height:1.3">${escapeHtml(b.desc || '')}</div>
      </div>`;
  }).join('');

  modal.innerHTML = `
    <div style="background:var(--card); border-radius:14px; max-width:92vw; width:680px; max-height:92vh; overflow:hidden; padding:20px 24px; border:1px solid var(--border); display:flex; flex-direction:column; box-shadow:0 20px 40px rgba(0,0,0,0.6)">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px">
        <div>
          <h3 style="margin:0; color:#10b981; font-size:17px; display:flex; align-items:center; gap:8px">
            <span>🌐</span> 从三大素材库拉取素材
          </h3>
          <div style="font-size:11px; color:var(--dim); margin-top:3px">
            通过 Pexels · Pixabay · Vecteezy API 高速拉取；与业务类型精准对齐，自动进入未使用三大素材库素材列表
          </div>
        </div>
        <button onclick="if(!PULL_STOCK_STATE.isPulling) document.getElementById('pullStockModal').remove()" style="background:none; border:none; color:var(--dim); font-size:24px; cursor:pointer; line-height:1">×</button>
      </div>

      <div style="overflow-y:auto; flex:1; padding-right:4px; display:flex; flex-direction:column; gap:16px">
        <div>
          <label style="display:block; font-size:12px; font-weight:700; color:var(--text); margin-bottom:8px">
            1. 选择业务类型 <span style="color:#ef4444">*</span>
          </label>
          <div style="display:grid; grid-template-columns:repeat(2, 1fr); gap:8px">
            ${bizCardsHtml}
          </div>
        </div>

        <div>
          <label style="display:block; font-size:12px; font-weight:700; color:var(--text); margin-bottom:6px">
            2. 补充自定义关键词 (可选，留空则使用业务默认词库)
          </label>
          <input id="pullStockKeywords" type="text" placeholder="例如：水稻收割、大棚番茄、高山茶园梯田、播种机..." class="styled-input" style="width:100%; box-sizing:border-box; padding:8px 12px; font-size:12px" />
        </div>

        <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px">
          <div>
            <label style="display:block; font-size:12px; font-weight:700; color:var(--text); margin-bottom:6px">
              3. 素材类型
            </label>
            <select id="pullStockMediaType" class="styled-select" style="width:100%; padding:8px 10px; font-size:12px" onchange="PULL_STOCK_STATE.mediaType=this.value">
              <option value="both" ${PULL_STOCK_STATE.mediaType==='both'?'selected':''}>🔀 视频 + 图片混合</option>
              <option value="video" ${PULL_STOCK_STATE.mediaType==='video'?'selected':''}>🎬 优先短视频 (MP4)</option>
              <option value="image" ${PULL_STOCK_STATE.mediaType==='image'?'selected':''}>📸 高清实拍图片 (JPG)</option>
            </select>
          </div>
          <div>
            <label style="display:block; font-size:12px; font-weight:700; color:var(--text); margin-bottom:6px">
              4. 拉取数量
            </label>
            <select id="pullStockCount" class="styled-select" style="width:100%; padding:8px 10px; font-size:12px" onchange="PULL_STOCK_STATE.count=parseInt(this.value)">
              <option value="2" ${PULL_STOCK_STATE.count===2?'selected':''}>2 个素材</option>
              <option value="4" ${PULL_STOCK_STATE.count===4?'selected':''}>4 个素材 (推荐)</option>
              <option value="6" ${PULL_STOCK_STATE.count===6?'selected':''}>6 个素材</option>
              <option value="8" ${PULL_STOCK_STATE.count===8?'selected':''}>8 个素材</option>
            </select>
          </div>
        </div>

        <div style="padding:10px 14px; border-radius:8px; background:rgba(16,185,129,0.06); border:1px solid rgba(16,185,129,0.2); font-size:11px; color:#6ee7b7; display:flex; align-items:center; gap:8px">
          <span style="font-size:16px">🛡️</span>
          <div>
            <b>辉哥最高铁律门禁已就绪：</b>系统已启用严格人种过滤，坚决杜绝欧美白人面孔，仅拉取亚洲/中国面孔或纯三农田园农机物景。
          </div>
        </div>
      </div>

      <div style="margin-top:16px; padding-top:12px; border-top:1px solid var(--border); display:flex; justify-content:flex-end; gap:10px">
        <button class="btn btn-secondary" onclick="document.getElementById('pullStockModal').remove()" style="padding:7px 16px; font-size:12px" ${PULL_STOCK_STATE.isPulling ? 'disabled' : ''}>取消</button>
        <button id="pullStockSubmitBtn" class="btn btn-primary" onclick="executePullStockMaterials()" style="padding:7px 20px; font-size:13px; font-weight:700; background:linear-gradient(135deg,#10b981,#059669); color:#fff; box-shadow:0 4px 10px rgba(16,185,129,0.3)">
          🚀 立即拉取并同步今日素材
        </button>
      </div>
    </div>`;
}

function selectPullStockBiz(bizId) {
  if (PULL_STOCK_STATE.isPulling) return;
  PULL_STOCK_STATE.selectedBiz = bizId;
  const modal = document.getElementById('pullStockModal');
  if (modal) {
    const kwInput = document.getElementById('pullStockKeywords');
    const curKw = kwInput ? kwInput.value : '';
    renderPullStockModalContent(DEFAULT_STOCK_BUSINESS_OPTIONS);
    const newKwInput = document.getElementById('pullStockKeywords');
    if (newKwInput && curKw) newKwInput.value = curKw;
  }
}

async function executePullStockMaterials() {
  if (PULL_STOCK_STATE.isPulling) return;
  const btn = document.getElementById('pullStockSubmitBtn');
  const kwInput = document.getElementById('pullStockKeywords');
  const customKw = kwInput ? kwInput.value.trim() : '';

  PULL_STOCK_STATE.isPulling = true;
  if (btn) {
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 正在通过 API 检索三大素材库并下载...');
  }

  try {
    const res = await api('pull_stock_materials', {
      business_type: PULL_STOCK_STATE.selectedBiz || 'land_inspection',
      custom_keywords: customKw,
      media_type: PULL_STOCK_STATE.mediaType || 'both',
      count: PULL_STOCK_STATE.count || 4,
      provider: PULL_STOCK_STATE.provider || 'all'
    });

    if (res && res.success) {
      showToast(res.message || `成功拉取 ${res.count || 0} 个素材！`, 'success');
      const modal = document.getElementById('pullStockModal');
      if (modal) modal.remove();
      await materialOverviewLoadAi();
      if (MATERIAL_OVERVIEW_EDITOR.kind === 'ai') {
        await materialOverviewRefreshEditor();
      }
    } else {
      showToast((res && res.error) || '拉取失败，请检查网络或代理配置', 'error');
    }
  } catch (e) {
    showToast('拉取请求异常: ' + (e.message || String(e)), 'error');
  } finally {
    PULL_STOCK_STATE.isPulling = false;
    if (btn) {
      btn.disabled = false;
      safeSetHTML(btn, '🚀 立即拉取并同步今日素材');
    }
  }
}

async function materialOverviewPreview(pathEnc) {
  const path = decodeURIComponent(pathEnc || '');
  if (!path) return;
  await dailyVideoOpenLocalFile(path);
}

async function materialOverviewReveal(pathEnc) {
  const path = decodeURIComponent(pathEnc || '');
  if (!path) return;
  const res = await api('open_folder', { path });
  if (!res || !res.success) showToast((res && res.error) || '定位失败', 'error');
}

async function materialOverviewToggleSelected(pathEnc, selected) {
  const path = decodeURIComponent(pathEnc || '');
  if (!path) return;
  const res = await api('matrix_set_material_selected', { path, selected: !!selected });
  if (!res || !res.success) {
    showToast((res && res.error) || '更新失败', 'error');
    return;
  }
  // 同步缓存
  const items = (MATERIAL_OVERVIEW_CACHE.library && MATERIAL_OVERVIEW_CACHE.library.items) || [];
  items.forEach(it => {
    if (it.path === path) it.selected = !!selected;
  });
  if (MATRIX_STATE && MATRIX_STATE.materials && Array.isArray(MATRIX_STATE.materials.items)) {
    MATRIX_STATE.materials.items.forEach(it => {
      if (it.path === path) it.selected = !!selected;
    });
  }
  showToast(selected ? '已选用该素材' : '已取消选用', 'success');
  materialOverviewRenderEditor();
  materialOverviewLoadLibrary();
}

async function materialOverviewDelete(pathEnc, name, kind) {
  const path = decodeURIComponent(pathEnc || '');
  if (!path) return;
  if (!await confirm(`确认从磁盘删除该素材？\n\n${name || path}\n\n此操作不可撤销。`)) return;
  const res = await api('matrix_delete_material_file', { path });
  if (!res || !res.success) {
    showToast((res && res.error) || '删除失败', 'error');
    return;
  }
  showToast(`已删除 ${name || '素材'}`, 'success');
  if (kind === 'library') {
    await materialOverviewLoadLibrary();
    try { await matrixLoadState(); } catch (_) {}
  } else if (kind === 'real') {
    await materialOverviewLoadReal();
  } else if (kind === 'ai') {
    await materialOverviewLoadAi();
  }
  materialOverviewRenderEditor();
}

function materialOverviewGotoProfile(profileIdEnc) {
  const pid = decodeURIComponent(profileIdEnc || '');
  document.getElementById('materialOverviewModal')?.remove();
  switchTab('growth-conversion');
  setTimeout(() => {
    if (typeof switchSubTab === 'function') switchSubTab('growth-conversion', 'resource-management');
    // 若资源页支持按 id 聚焦，尽量触发
    if (pid && typeof window.focusResourceProfile === 'function') {
      try { window.focusResourceProfile(pid); } catch (_) {}
    } else if (pid) {
      showToast('已打开资源管理，请在列表中编辑对应档案', 'info');
    }
  }, 250);
}

async function materialOverviewOpenAiFolder(source = 'stock') {
  const cache = MATERIAL_OVERVIEW_CACHE.ai || {};
  const roots = cache.root_folders || {};
  const path = roots[source] || roots['stock'] || cache.folder || cache.root_folder || (cache.items && cache.items[0] && cache.items[0].path) || '';
  if (!path) {
    showToast('暂无三大素材库目录，请先拉取一次素材', 'info');
    return;
  }
  const res = await api('open_folder', { path });
  if (!res || !res.success) showToast((res && res.error) || '打开失败', 'error');
}

// 页签切到 content 时自动加载一次
(function() {
  const _origSwitch = window.switchFastMixSubTab;
  if (typeof _origSwitch === 'function' && !_origSwitch._materialOverviewPatched) {
    window.switchFastMixSubTab = function(tab) {
      _origSwitch(tab);
      if (tab === 'content') { setTimeout(materialOverviewLoad, 100); }
    };
    window.switchFastMixSubTab._materialOverviewPatched = true;
  }
})();

function dailyVideoRowTypeBadge(row) {
  const raw = row && row.raw ? row.raw : {};
  const brief = raw.creative_brief || {};
  const briefHtml = brief.pillar ? `<div style="font-size:11px; color:#fbbf24; margin-bottom:4px">${escapeHtml(brief.pillar)} · ${escapeHtml(brief.presentation_format || '')} · ${escapeHtml(brief.ai_disclosure || '')} · 母题${Number(brief.score || 0)}分</div>` : '';
  const type = raw.daily_slot_type || raw.source_type || '';
  if (type === 'real_resource' || type === 'real_demand' || raw.requires_real_material) {
    const label = type === 'real_demand' ? '真实需求信息发布' : '真实农业产业资源发布';
    return briefHtml + `<div style="font-size:11px; color:#22c55e; margin-bottom:4px">${label} · 使用真实素材 · 禁用 AI 虚构素材</div>`;
  }
  if (raw.requires_ai_media_review || raw.allow_ai_material !== false) {
    return briefHtml + `<div style="font-size:11px; color:#5eead4; margin-bottom:4px">AI演示 · 非真实资源现场 · 视觉审计合格后才可成片</div>`;
  }
  return briefHtml;
}

function renderContentStrategyLearning(strategy) {
  const body = document.getElementById('contentStrategyLearningBody');
  if (!body) return;
  if (!strategy || !strategy.success) {
    body.textContent = '学习数据未产出；系统不会用猜测替代真实表现。';
    return;
  }
  const accounts = Array.isArray(strategy.accounts) ? strategy.accounts : [];
  const labelMap = {douyin_1:'抖音1', douyin_2:'抖音2', douyin_3:'抖音3', wechat_1:'视频号1', wechat_2:'视频号2', wechat_3:'视频号3'};
  const rows = accounts.map(item => {
    const color = item.action === '保留加码' ? '#22c55e' : (item.action === '淘汰重做' ? '#fb7185' : '#fbbf24');
    return `<span style="display:inline-block; margin:4px 8px 0 0; padding:3px 7px; border-radius:7px; background:rgba(255,255,255,.04)"><b>${escapeHtml(labelMap[item.account_key] || item.account_key)}</b>：<span style="color:${color}">${escapeHtml(item.action)}</span> · ${escapeHtml(item.reason || '')}</span>`;
  }).join('');
  safeSetHTML(body, `<div>${escapeHtml(strategy.rule || '')}</div><div>${rows || '暂无账号复盘样本'}</div>`);
}

function renderDailyBenchmarkPlan(plan) {
  const body = document.getElementById('dailyBenchmarkPlanBody');
  if (!body) return;
  if (!plan) { body.textContent = '尚未运行今日编排。'; return; }
  const selected = Array.isArray(plan.selected) ? plan.selected : [];
  const items = selected.slice(0, 6).map(item => {
    const title = escapeHtml(item.title || '未命名');
    const author = escapeHtml(item.author_name || '未知作者');
    const url = String(item.video_url || '');
    return url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener" style="margin-right:10px;color:#67e8f9">${author}｜${title}</a>` : `${author}｜${title}`;
  }).join('');
  safeSetHTML(body, `<div>${escapeHtml(plan.rule || '')}</div><div>可信样本 ${Number(plan.verified_count || 0)} 条 · 模式 ${escapeHtml(plan.status || '')}${plan.fallback_reason ? ' · ' + escapeHtml(plan.fallback_reason) : ''}</div><div>${items || '未产出可信对标'}</div>`);
}

async function dailyVideoWorkflowStatus() {
  try {
    const res = await api('daily_video_workflow_status');
    if (res.success) {
      renderContentStrategyLearning(res.content_strategy);
      renderDailyBenchmarkPlan((((res.run || {}).daily_plan || {}).benchmark_plan));
      dailyVideoRenderRun(res.run || {});
      const status = (res.run || {}).status;
      if (['starting', 'running'].includes(status) && !DAILY_VIDEO_STATUS_TIMER) {
        DAILY_VIDEO_STATUS_TIMER = setInterval(dailyVideoWorkflowStatus, 5000);
      }
      if (!['starting', 'running', 'awaiting_ai_media_confirmation'].includes(status) && DAILY_VIDEO_STATUS_TIMER) {
        clearInterval(DAILY_VIDEO_STATUS_TIMER);
        DAILY_VIDEO_STATUS_TIMER = null;
        await matrixLoadState();
      }
    }
  } catch (e) {
    console.warn('[Daily Video] status failed', e);
  }
}

async function dailyVideoWorkflowStart() {
  if (typeof showToast === 'function') showToast('日更请在 ① 日更总控启动', 'info');
  if (typeof goMatrixSub === 'function') return goMatrixSub('content-router');
  const btn = document.getElementById('dailyVideoStartBtn');
  if (btn) {
    btn.disabled = true;
    btn.dataset.originalText = btn.innerHTML;
    safeSetHTML(btn, '<span class="spinner"></span> 正在启动...');
  }
  try {
    const pathCfg = collectMixPathConfigFromUI();
    // 今日编排启动固定自动确认AI素材并直接合成（未勾选也应如此；手动兜底通过配置或专用入口）
    pathCfg.require_ai_media_confirmation = false;
    const res = await api('daily_video_workflow_start', {
      ...pathCfg,
      path_config: pathCfg,
      save_path_config: true,
    });
    if (!res.success) {
      showToast(res.error || '每日视频工作流启动失败', 'error');
      dailyVideoRenderRun(res.run || {});
      return;
    }
    showToast(res.message || '每日视频落地生产任务已启动', 'success');
    dailyVideoRenderRun(res.run || {});
    if (!DAILY_VIDEO_STATUS_TIMER) DAILY_VIDEO_STATUS_TIMER = setInterval(dailyVideoWorkflowStatus, 5000);
  } catch (e) {
    showToast('每日视频工作流启动异常：' + (e.message || e), 'error');
  } finally {
    if (btn) {
      safeSetHTML(btn, btn.dataset.originalText || '▶️ 启动今日落地生产');
    }
    await dailyVideoWorkflowStatus();
  }
}

async function dailyVideoResumeAiRecovery() {
  if (!await confirm('使用今天已生成且审计合格的 AI 素材继续合成？\n\n系统会从历史记录恢复原标题、完整口播和话题；审计不合格的图片会自动跳过。')) {
    return;
  }
  const btn = document.getElementById('dailyVideoResumeAiBtn');
  if (btn) {
    btn.disabled = true;
    btn.dataset.originalText = btn.innerHTML;
    safeSetHTML(btn, '<span class="spinner"></span> 正在检查恢复快照...');
  }
  try {
    const res = await api('daily_video_resume_ai_recovery', {});
    if (!res || !res.success) {
      const rejected = (res && res.rejected) || [];
      const detail = rejected.length
        ? '\n' + rejected.slice(0, 5).map(x => `${x.title || '未知'}：${x.reason || '不可恢复'}`).join('\n')
        : '';
      showToast((res && res.error) || '没有可续合成的完整任务', 'error');
      if (detail) alert(((res && res.error) || '恢复失败') + detail);
      return;
    }
    const skipped = (res.rejected || []).length;
    showToast(`${res.message || '续合成已启动'}${skipped ? `；跳过 ${skipped} 条不完整记录` : ''}`, 'success');
    if (skipped) {
      alert(
        `已启动 ${res.recoverable_count || 0} 条合格素材续合成；另外 ${skipped} 条被质量门禁拦截：\n` +
        (res.rejected || []).map(x => `${x.title || '未知'}：${x.reason || '素材不合格'}`).join('\n')
      );
    }
    dailyVideoRenderRun(res.run || {});
    if (!DAILY_VIDEO_STATUS_TIMER) DAILY_VIDEO_STATUS_TIMER = setInterval(dailyVideoWorkflowStatus, 5000);
  } catch (e) {
    showToast('续合成启动异常：' + (e.message || e), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      safeSetHTML(btn, btn.dataset.originalText || '🎬 使用今日 AI 素材继续合成');
    }
    await dailyVideoWorkflowStatus();
  }
}

async function dailyVideoWorkflowStop() {
  if (!await confirm('⚠️ 确认要停止当前正在运行的任务并释放任务锁？\n\n这会强制终止后台生成进程，清除"运行中"状态，适合任务卡住但界面显示运行中时使用。')) {
    return;
  }
  const btn = document.getElementById('dailyVideoStopBtn');
  if (btn) {
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 正在停止...');
  }
  try {
    const res = await api('daily_video_workflow_stop', {});
    if (!res.success) {
      showToast(res.error || '停止失败', 'error');
      return;
    }
    showToast(res.message || '任务已停止，锁已释放', 'success');
    // 清除定时器
    if (DAILY_VIDEO_STATUS_TIMER) {
      clearInterval(DAILY_VIDEO_STATUS_TIMER);
      DAILY_VIDEO_STATUS_TIMER = null;
    }
    await matrixLoadState();
    dailyVideoRenderRun({});
  } catch (e) {
    showToast('停止异常：' + (e.message || e), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      safeSetHTML(btn, '🛑 停止并释放卡住任务');
    }
  }
}

// v10.11 阶段化日志：启动前展示完整阶段列表（占位 ⏳），后端返回后按 quick_log 内容匹配打勾（✅）
// 异步阶段（AI 素材生成、合成）由 dailyVideoRenderRun 里的 status 轮询补充
const DAILY_VIDEO_QUICK_STAGES = [
  { key: 'scan',       label: '📁 扫描素材库',           patterns: ['扫描素材库', '素材扫描完成'] },
  { key: 'classify',   label: '🏷️ 智能分类素材',        patterns: ['智能分类素材', '分类完成'] },
  { key: 'profile',    label: '📋 读取真实资源档案',     patterns: ['读取资源档案', '读取档案'] },
  { key: 'material',   label: '🎨 分配真实档案素材',     patterns: [] },  // 由后端状态推断
  { key: 'copy',       label: '📝 生成文案（LLM）',      patterns: [] },
  { key: 'ai_media',   label: '🖼️ 豆包生成 AI 素材',    patterns: [] },
  { key: 'confirm',    label: '👀 等待人工确认 AI 素材（手动兜底）', patterns: [] },
  { key: 'compose',    label: '🎬 混剪合成 mp4',         patterns: [] },
  { key: 'done',       label: '✅ 全部完成',             patterns: [] },
];

function renderQuickStagesLog(box, doneKeys, currentKey, extras = []) {
  if (!box) return;
  const lines = DAILY_VIDEO_QUICK_STAGES.map(s => {
    if (doneKeys.has(s.key)) return `✅ ${s.label}`;
    if (s.key === currentKey) return `<span class="spinner"></span> ${s.label} <span style="color:#10b981">进行中...</span>`;
    return `⏳ ${s.label}`;
  });
  if (extras && extras.length) {
    lines.push('<hr style="border:0; border-top:1px dashed rgba(255,255,255,.1); margin:6px 0">');
    extras.forEach(e => lines.push(`<span style="color:var(--dim); font-size:11px">${e}</span>`));
  }
  safeSetHTML(box, lines.join('<br>'));
}

function inferStagesFromQuickLog(quickLog) {
  const done = new Set();
  const extras = [];
  (quickLog || []).forEach(line => {
    for (const s of DAILY_VIDEO_QUICK_STAGES) {
      if (s.patterns.some(p => line.includes(p))) {
        done.add(s.key);
        extras.push(line);
        return;
      }
    }
    extras.push(line);
  });
  return { done, extras };
}

// v10.11：轮询时根据 run.status 更新阶段日志（异步阶段：AI 素材/合成）
function dailyVideoUpdateQuickStagesFromRun(run) {
  const logBox = document.getElementById('dailyVideoQuickLog');
  if (!logBox || !run || !run.run_id) return;
  // 只在 logBox 可见时才更新（避免非日更场景污染）
  if (logBox.style.display === 'none') return;

  const done = new Set(['scan', 'classify', 'profile', 'material', 'copy']);
  let current = 'ai_media';
  const extras = [];

  const aiGen = ((run.ai_media || {}).generated_count) || 0;
  const aiTotal = ((run.ai_media || {}).items || []).length || aiGen;
  if (aiGen > 0) {
    done.add('ai_media');
    extras.push(`AI 素材已生成 ${aiGen}/${aiTotal || aiGen} 个`);
  }

  const status = run.status || '';
  if (status === 'awaiting_ai_media_confirmation') {
    current = 'confirm';
    extras.push('AI 素材待人工确认（手动兜底模式）');
  } else if (status === 'running' || status === 'starting') {
    current = 'compose';
    done.add('confirm');
    if (run.rows && run.rows.length) {
      extras.push(`正在合成 ${run.rows.length} 条视频（预计 3-5 分钟）...`);
    }
  } else if (status === 'completed') {
    done.add('confirm'); done.add('compose'); done.add('done');
    current = null;
    if (run.rows) extras.push(`✅ 已生成 ${run.rows.length} 条成片，请到成片目录查看`);
  } else if (status === 'failed' || status === 'partial_failed') {
    current = null;
    const errs = (run.errors || []).slice(0, 3);
    if (errs.length) errs.forEach(e => extras.push(`❌ ${e}`));
    else extras.push('❌ 任务失败，请查看后端日志定位（终端窗口）');
  }

  renderQuickStagesLog(logBox, done, current, extras);
}

async function dailyVideoWorkflowQuickStart() {
  if (typeof showToast === 'function') showToast('日更请在 ① 日更总控启动', 'info');
  if (typeof goMatrixSub === 'function') return goMatrixSub('content-router');
  return _dailyVideoWorkflowQuickStartLegacy();
}
async function _dailyVideoWorkflowQuickStartLegacy() {
  const btn = document.getElementById('dailyVideoQuickStartBtn');
  const logBox = document.getElementById('dailyVideoQuickLog');
  if (btn) {
    btn.disabled = true;
    btn.dataset.originalText = btn.innerHTML;
    safeSetHTML(btn, '<span class="spinner"></span> 正在智能补齐...');
  }
  if (logBox) {
    logBox.style.display = 'block';
    // 启动前立即显示完整阶段列表，用户能看到"我要经历哪些步骤"
    renderQuickStagesLog(logBox, new Set(), 'scan');
  }
  try {
    const pathCfg = collectMixPathConfigFromUI();
    // “一键日更”固定自动确认合成（忽略兜底复选框以符合“自动确认”需求）
    pathCfg.require_ai_media_confirmation = false;
    // 先落盘双路径配置，再一键日更
    try { await api('save_daily_path_config', { config: pathCfg }); } catch (_) {}
    const res = await api('daily_video_workflow_quick_start', {
      ...pathCfg,
      path_config: pathCfg,
    });
    // 后端同步阶段（扫描/分类/读档案）已完成 → 按 quick_log 打勾
    if (logBox && res.quick_log) {
      const { done, extras } = inferStagesFromQuickLog(res.quick_log);
      // 同步阶段完成后，进入"生成文案 / AI 素材 / 合成"异步阶段（由 status 轮询接管）
      done.add('scan'); done.add('classify'); done.add('profile'); done.add('material'); done.add('copy');
      renderQuickStagesLog(logBox, done, 'ai_media', extras);
    }
    if (!res.success) {
      showToast(res.error || '一键日更启动失败', 'error');
      dailyVideoRenderRun(res.run || {});
      return;
    }
    showToast(res.message || '🚀 一键日更已启动！', 'success');
    dailyVideoRenderRun(res.run || {});
    if (!DAILY_VIDEO_STATUS_TIMER) DAILY_VIDEO_STATUS_TIMER = setInterval(dailyVideoWorkflowStatus, 5000);
  } catch (e) {
    showToast('一键日更启动异常：' + (e.message || e), 'error');
  } finally {
    if (btn) {
      safeSetHTML(btn, btn.dataset.originalText || '⚡ 一键日更（智能补齐+自动启动）');
      btn.disabled = false;
    }
    await dailyVideoWorkflowStatus();
  }
}

async function dailyVideoWorkflowAutoConfirm() {
  const btn = document.getElementById('dailyVideoAutoConfirmBtn');
  if (btn) {
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 自动确认中...');
  }
  try {
    const res = await api('daily_video_workflow_auto_confirm', {});
    if (!res.success) {
      showToast(res.error || '自动确认失败', 'error');
      return;
    }
    showToast(res.message || 'AI素材已自动确认，正在合成视频', 'success');
    dailyVideoRenderRun(res.run || {});
    if (!DAILY_VIDEO_STATUS_TIMER) DAILY_VIDEO_STATUS_TIMER = setInterval(dailyVideoWorkflowStatus, 5000);
  } catch (e) {
    showToast('自动确认异常：' + (e.message || e), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      safeSetHTML(btn, '✅ 一键确认 AI 素材');
    }
  }
}

function fastMixRenderPublishReadiness() {
  const summary = document.getElementById('fastMixPublishBlockSummary');
  const schedule = !!document.getElementById('fastMixScheduleToggle')?.checked;
  const selectedIds = fastMixSelectedAccountIds();
  const reasons = [];
  if (schedule && !selectedIds.length) reasons.push('已开启待发布任务创建，但未选择发布账号');

  if (summary) {
    if (reasons.length) {
      summary.style.display = 'block';
      safeSetHTML(summary, `<b>任务创建条件：</b><ul style="margin:6px 0 0 18px">${reasons.map(r => `<li>${escapeHtml(r)}</li>`).join('')}</ul>`);
    } else {
      summary.style.display = schedule ? 'block' : 'none';
      summary.className = 'status success';
      safeSetHTML(summary, schedule ? '勾选账号后只创建待发布任务，不会自动上传；发布必须人工点击浏览器发布。' : '');
    }
  }
  try { fastMixRenderTaskPreview(); } catch (_) {}
}

// v10.38：各账号从当前日期起一周内的视频发布状态与平台定时展示（仅显示工作台实际发布到平台的成功视频）
function _buildClientFallbackPublishOverview() {
  const accounts = Array.isArray(MATRIX_STATE.accounts) ? MATRIX_STATE.accounts : [];
  const tasks = Array.isArray(MATRIX_STATE.tasks) ? MATRIX_STATE.tasks : [];
  const now = new Date();
  const pad = n => String(n).padStart(2, '0');
  const fmtDate = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const fmtFull = d => `${fmtDate(d)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;

  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const weekdays = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
  const weekDaysMeta = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(todayStart.getTime() + i * 86400000);
    const dStr = fmtDate(d);
    const mdStr = `${pad(d.getMonth() + 1)}/${pad(d.getDate())}`;
    const wk = weekdays[d.getDay()];
    const dayLabel = i === 0 ? '今天' : (i === 1 ? '明天' : (i === 2 ? '后天' : wk));
    weekDaysMeta.push({ offset: i, date: dStr, md: mdStr, weekday: wk, day_label: dayLabel, is_today: i === 0 });
  }
  const weekStartStr = weekDaysMeta[0].date;
  const weekEndStr = weekDaysMeta[6].date;
  const recentFloorDate = new Date(todayStart.getTime() - 7 * 86400000);
  const recentFloorStr = fmtDate(recentFloorDate);

  const onPlatformStatuses = new Set(['已发布', '已手动发布', '平台已发布', '发布成功', '平台定时发布中']);
  const parseDt = s => {
    if (!s) return null;
    const norm = String(s).trim().replace(' ', 'T');
    const d = new Date(norm);
    return isNaN(d.getTime()) ? null : d;
  };

  let totalWeekLive = 0;
  let totalWeekWaiting = 0;
  let totalAllWaiting = 0;
  let totalRecentLive = 0;

  const accountOverviews = accounts.map(acc => {
    const plat = String(acc.platform || '').toLowerCase().includes('wechat') ? 'wechat' : 'douyin';
    const slot = String(acc.slot || '1').trim();
    const aid = String(acc.id || '');
    const nick = String(acc.nickname || '');

    const accTasks = tasks.filter(t => {
      if (!t || t.deleted) return false;
      const st = String(t.status || '').trim();
      if (!onPlatformStatuses.has(st)) return false;
      const hasReceipt = Boolean(
        t.source === 'browser_publish' || t.video_id || t.publish_url || t.published_url || t.platform_scheduled ||
        st === '已发布' || st === '已手动发布' || st === '平台定时发布中'
      );
      if (!hasReceipt) return false;
      const tPlat = (String(t.platform || '').toLowerCase().includes('wechat') || String(t.platform || '').includes('视频号')) ? 'wechat' : 'douyin';
      const tSlot = String(t.slot || '').trim();
      return (t.account_id && String(t.account_id) === aid) ||
             (tPlat === plat && tSlot === slot) ||
             (nick && t.account_name === nick);
    });

    const seenTitle = new Set();
    const enriched = [];
    accTasks.forEach(t => {
      const title = String(t.title || t.video_name || '未命名视频').trim();
      const key = title + '|' + String(t.video_id || '');
      if (seenTitle.has(key)) return;
      seenTitle.add(key);

      const wasSched = Boolean(t.platform_scheduled || t.platform_scheduled_time || t.scheduled_at || t.status === '平台定时发布中');
      const schedStr = String(t.platform_scheduled_time || t.scheduled_at || (wasSched ? t.publish_time : '') || '').trim();
      const subStr = String(t.updated_at || t.created_at || '').trim();
      const pubStr = String(t.published_at || (wasSched ? schedStr : subStr) || '').trim();
      const effStr = wasSched && schedStr ? schedStr : (pubStr || subStr);
      const effDt = parseDt(effStr) || parseDt(subStr);
      if (!effDt) return;

      const effFull = fmtFull(effDt);
      const effDate = fmtDate(effDt);
      const effHm = `${pad(effDt.getHours())}:${pad(effDt.getMinutes())}`;
      const isWaiting = Boolean(wasSched && effDt.getTime() > now.getTime());
      const isLive = !isWaiting;

      enriched.push({
        title,
        platform: plat,
        slot,
        video_id: String(t.video_id || ''),
        publish_url: String(t.publish_url || t.published_url || ''),
        submitted_at: subStr.slice(0, 16),
        scheduled_time: wasSched ? schedStr.slice(0, 16) : '',
        effective_time: effFull,
        effective_date: effDate,
        effective_hm: effHm,
        was_scheduled: wasSched,
        is_waiting: isWaiting,
        is_live: isLive,
        display_state: isWaiting ? 'scheduled_waiting' : 'published_live',
        state_label: isWaiting ? '平台定时·待发布' : (wasSched ? '已发布·展示中(定时已上线)' : '已发布·展示中'),
        in_forward_week: effDate >= weekStartStr && effDate <= weekEndStr,
        in_recent_week: effDate >= recentFloorStr && effDate <= weekEndStr,
      });
    });

    const waitingItems = enriched.filter(x => x.is_waiting).sort((a, b) => a.effective_time.localeCompare(b.effective_time));
    const weekLiveItems = enriched.filter(x => x.is_live && x.in_forward_week).sort((a, b) => b.effective_time.localeCompare(a.effective_time));
    let recentLiveItems = enriched.filter(x => x.is_live && x.in_recent_week).sort((a, b) => b.effective_time.localeCompare(a.effective_time));
    if (!recentLiveItems.length) {
      recentLiveItems = enriched.filter(x => x.is_live).sort((a, b) => b.effective_time.localeCompare(a.effective_time)).slice(0, 4);
    }

    let emptyDaysCount = 0;
    let firstEmptyDate = '';
    const days7 = weekDaysMeta.map(dm => {
      const dayItems = enriched.filter(x => x.effective_date === dm.date).sort((a, b) => a.effective_time.localeCompare(b.effective_time));
      if (!dayItems.length) {
        emptyDaysCount++;
        if (!firstEmptyDate) firstEmptyDate = dm.date;
      }
      return {
        ...dm,
        live_count: dayItems.filter(x => x.is_live).length,
        waiting_count: dayItems.filter(x => x.is_waiting).length,
        total_count: dayItems.length,
        items: dayItems,
      };
    });

    const latestEff = enriched.reduce((m, x) => (x.effective_time > m ? x.effective_time : m), '');
    totalWeekLive += weekLiveItems.length;
    totalWeekWaiting += waitingItems.filter(x => x.in_forward_week).length;
    totalAllWaiting += waitingItems.length;
    totalRecentLive += recentLiveItems.length;

    return {
      account_id: aid || `${plat}_${slot}`,
      key: acc.key || `${plat}_${slot}`,
      platform: plat,
      platform_cn: plat === 'douyin' ? '抖音' : '视频号',
      slot,
      nickname: nick || `${plat}槽位${slot}`,
      days_7: days7,
      waiting_items: waitingItems,
      week_live_items: weekLiveItems,
      recent_live_items: recentLiveItems.slice(0, 6),
      week_live_count: weekLiveItems.length,
      waiting_count: waitingItems.length,
      recent_live_count: recentLiveItems.length,
      empty_days_count: emptyDaysCount,
      first_empty_date: firstEmptyDate || weekStartStr,
      latest_effective_time: latestEff,
    };
  });

  return {
    now: fmtFull(now),
    week_start: weekStartStr,
    week_end: weekEndStr,
    recent_floor: recentFloorStr,
    week_days: weekDaysMeta,
    summary: {
      account_count: accountOverviews.length,
      week_live_count: totalWeekLive,
      week_waiting_count: totalWeekWaiting,
      all_waiting_count: totalAllWaiting,
      recent_live_count: totalRecentLive,
    },
    accounts: accountOverviews,
  };
}

async function fastMixRefreshAccountPublishOverview(btn = null) {
  const oldHtml = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 刷新中...');
  }
  try {
    await matrixLoadState();
    if (typeof showToast === 'function') showToast('已刷新各账号一周发布与平台定时状态', 'success');
  } catch (e) {
    if (typeof showToast === 'function') showToast('刷新失败：' + (e.message || e), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      safeSetHTML(btn, oldHtml || '🔄 刷新发布状态');
    }
  }
}
window.fastMixRefreshAccountPublishOverview = fastMixRefreshAccountPublishOverview;

function fastMixQuickPickAccountSchedule(accountId, targetDate, slot) {
  if (!targetDate) return;
  // 1. 自动勾选上方对应账号复选框
  const checkWrap = document.getElementById('fastMixAccountChecks');
  if (checkWrap && accountId) {
    const cb = checkWrap.querySelector(`input[type="checkbox"][value="${accountId}"]`);
    if (cb && !cb.checked) cb.checked = true;
  }
  // 2. 开启创建待发布任务开关
  const toggle = document.getElementById('fastMixScheduleToggle');
  if (toggle && !toggle.checked) toggle.checked = true;

  // 3. 根据槽位推荐黄金发布时间（槽位1 11:30，槽位2 12:10，槽位3 15:30；若当天该时间已过则用 19:30）
  const slotStr = String(slot || '1');
  let hm = slotStr === '2' ? '12:10' : (slotStr === '3' ? '15:30' : '11:30');
  const candidate = new Date(`${targetDate}T${hm}:00`);
  if (!isNaN(candidate.getTime()) && candidate.getTime() < Date.now() + 125 * 60 * 1000) {
    hm = slotStr === '2' ? '20:00' : (slotStr === '3' ? '20:30' : '19:30');
  }
  const timeInput = document.getElementById('fastMixPublishTime');
  if (timeInput) {
    timeInput.value = `${targetDate}T${hm}`;
  }
  // 同步填充上方快速排期面板（若存在第一个时间槽）
  const directSlotInput = document.querySelector('#directPubTimeSlotsContainer .direct-pub-timeslot-input');
  if (directSlotInput) {
    directSlotInput.value = `${targetDate}T${hm}`;
  }
  fastMixRenderPublishReadiness();
  if (typeof showToast === 'function') {
    showToast(`已选中账号并填入排期时间：${targetDate} ${hm}`, 'info');
  }
}
window.fastMixQuickPickAccountSchedule = fastMixQuickPickAccountSchedule;

function fastMixRenderTaskPreview() {
  const list = document.getElementById('fastMixTaskPreviewList');
  const countBox = document.getElementById('fastMixTaskPreviewCount');
  const hint = document.getElementById('fastMixTaskPreviewHint');
  if (!list) return;

  const viewMode = document.getElementById('fastMixAccountStatusViewMode')?.value || 'all';
  const overview = (MATRIX_STATE.account_publish_overview && Array.isArray(MATRIX_STATE.account_publish_overview.accounts) && MATRIX_STATE.account_publish_overview.accounts.length)
    ? MATRIX_STATE.account_publish_overview
    : _buildClientFallbackPublishOverview();

  const accOverviews = overview.accounts || [];
  const weekStart = overview.week_start || '';
  const weekEnd = overview.week_end || '';
  const sum = overview.summary || {};

  const selectedIds = new Set((fastMixSelectedAccountIds() || []).map(String));
  const schedule = !!document.getElementById('fastMixScheduleToggle')?.checked;
  const publishTime = (document.getElementById('fastMixPublishTime')?.value || '').replace('T', ' ');
  const activeRows = (FAST_MIX_ROWS || []).filter(r => (r.title || '').trim() || (r.copywriting || '').trim());

  if (countBox) {
    countBox.innerHTML = `📆 <b>${escapeHtml(weekStart.slice(5))} ~ ${escapeHtml(weekEnd.slice(5))}</b> · 🕒 平台定时待发布 <b style="color:#fbbf24">${sum.all_waiting_count || 0}</b> 条 · 🟢 已发布展示中 <b style="color:#34d399">${sum.week_live_count || sum.recent_live_count || 0}</b> 条`;
  }

  if (hint) {
    let draftNotice = '';
    if (schedule && selectedIds.size > 0 && activeRows.length > 0) {
      draftNotice = `<span style="margin-left:auto; color:#38bdf8; font-weight:600">➕ 本次合成将为已勾选的 ${selectedIds.size} 个账号新建 ${selectedIds.size * activeRows.length} 条待发布任务${publishTime ? `（计划 ${escapeHtml(publishTime)}）` : ''}</span>`;
    } else if (selectedIds.size > 0) {
      draftNotice = `<span style="margin-left:auto; color:#34d399; font-weight:600">☑️ 已高亮上方勾选的 ${selectedIds.size} 个账号</span>`;
    }
    hint.className = 'status info';
    hint.style.margin = '8px 0';
    safeSetHTML(hint, `
      <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap; line-height:1.5">
        <span>✅ <b>真实平台发布口径</b>：此处只展示通过工作台实际发布成功到平台的视频（含 <b style="color:#34d399">🟢 已发布·展示中</b> 与 <b style="color:#fbbf24">🕒 平台定时·待发布</b>），自动过滤未上平台的本地草稿/待核销记录。点击日期格中「⚪ 待排期」可一键填入排期时间。</span>
        ${draftNotice}
      </div>
    `);
  }

  if (!accOverviews.length) {
    safeSetHTML(list, `<div style="text-align:center; padding:18px; color:var(--dim); font-size:12px">暂无矩阵账号数据，请先加载账号列表</div>`);
    return;
  }

  const renderVideoItemRow = (item) => {
    const isWait = Boolean(item.is_waiting);
    const badgeHtml = isWait
      ? `<span style="display:inline-flex;align-items:center;gap:2px;padding:1px 6px;border-radius:4px;background:rgba(245,158,11,0.18);color:#fbbf24;border:1px solid rgba(245,158,11,0.4);font-size:10px;font-weight:700;white-space:nowrap">🕒 平台定时待发</span>`
      : `<span style="display:inline-flex;align-items:center;gap:2px;padding:1px 6px;border-radius:4px;background:rgba(16,185,129,0.15);color:#34d399;border:1px solid rgba(16,185,129,0.35);font-size:10px;font-weight:700;white-space:nowrap">🟢 已发布·展示中</span>`;

    const timeLabel = isWait
      ? `<span style="color:#fbbf24;font-weight:700;font-size:11px;font-family:monospace;white-space:nowrap" title="已在平台设定定时发布，等待到点上线">⏰ 定时 ${escapeHtml((item.effective_time || '').slice(5))}</span>`
      : `<span style="color:#34d399;font-weight:700;font-size:11px;font-family:monospace;white-space:nowrap" title="${item.was_scheduled ? '原为平台定时发布，已到点正式上线展示' : '通过工作台立即发布，已正式上线展示'}">📅 ${escapeHtml((item.effective_time || '').slice(5))}${item.was_scheduled ? '<span style="font-size:9px;color:#94a3b8;font-weight:400;margin-left:2px">(定时已展)</span>' : ''}</span>`;

    let linkHtml = '';
    if (item.publish_url) {
      const openUrl = item.platform === 'wechat' ? 'https://channels.weixin.qq.com/platform/post/list' : item.publish_url;
      const linkText = item.platform === 'wechat' ? '助手↗' : '播放↗';
      linkHtml = `<a href="${escapeHtml(openUrl)}" target="_blank" style="color:#38bdf8;font-size:10px;text-decoration:none;white-space:nowrap;margin-left:auto;flex-shrink:0" title="打开平台查看作品">${linkText}</a>`;
    }

    return `
      <div style="display:flex;align-items:center;gap:6px;padding:4px 6px;border-radius:5px;background:rgba(15,23,42,0.45);border:1px solid rgba(255,255,255,0.05);font-size:11px">
        ${badgeHtml}
        ${timeLabel}
        <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text);font-weight:500" title="${escapeHtml(item.title || '')}">${escapeHtml(item.title || '未命名视频')}</span>
        ${linkHtml}
      </div>
    `;
  };

  const renderAccountCard = (acc) => {
    const isSelected = selectedIds.has(String(acc.account_id));
    const isDouyin = acc.platform === 'douyin';
    const platIcon = isDouyin ? '🎵' : '🟧';
    const platAccent = isDouyin ? '#4ecdc4' : '#f59e0b';
    const borderColor = isSelected ? '#10b981' : 'var(--border)';
    const boxShadow = isSelected ? '0 0 0 1px rgba(16,185,129,0.45), 0 4px 12px rgba(16,185,129,0.12)' : 'none';

    // 1. 7天排期状态条（从当前日期开始一周内）
    const days7Html = (acc.days_7 || []).map(d => {
      const hasWait = d.waiting_count > 0;
      const hasLive = d.live_count > 0;
      const itemsTooltip = (d.items || []).map(it => `${it.is_waiting ? '[平台定时待发]' : '[已发布展示中]'} ${it.effective_hm} 《${it.title}》`).join('\n');

      let cellBg = 'rgba(15,23,42,0.35)';
      let cellBorder = '1px dashed rgba(148,163,184,0.22)';
      let statusBadge = `<span style="color:var(--dim);font-size:10px">⚪ 待排期</span>`;
      let subTimeHtml = `<span style="font-size:9px;color:#64748b">点击排期</span>`;

      if (hasWait) {
        cellBg = 'rgba(245,158,11,0.14)';
        cellBorder = '1px solid rgba(245,158,11,0.45)';
        const firstWait = (d.items || []).find(x => x.is_waiting);
        statusBadge = `<span style="color:#fbbf24;font-weight:700;font-size:10px">🕒 定时${d.waiting_count > 1 ? d.waiting_count + '条' : ''}</span>`;
        subTimeHtml = `<span style="font-size:10px;color:#fde68a;font-family:monospace;font-weight:600">${escapeHtml(firstWait ? firstWait.effective_hm : '')}</span>`;
      } else if (hasLive) {
        cellBg = 'rgba(16,185,129,0.13)';
        cellBorder = '1px solid rgba(16,185,129,0.4)';
        const firstLive = (d.items || []).find(x => x.is_live);
        statusBadge = `<span style="color:#34d399;font-weight:700;font-size:10px">🟢 已展${d.live_count > 1 ? d.live_count + '条' : ''}</span>`;
        subTimeHtml = `<span style="font-size:10px;color:#a7f3d0;font-family:monospace;font-weight:600">${escapeHtml(firstLive ? firstLive.effective_hm : '')}</span>`;
      }

      const todayTagStyle = d.is_today ? 'color:#38bdf8;font-weight:800;' : 'color:#94a3b8;font-weight:600;';
      return `
        <div onclick="fastMixQuickPickAccountSchedule('${escapeHtml(acc.account_id)}', '${escapeHtml(d.date)}', '${escapeHtml(acc.slot)}')"
             title="${escapeHtml(d.date + ' (' + d.day_label + ')\n' + (itemsTooltip || '当日暂无平台发布/定时视频，点击自动填入该日排期时间'))}"
             style="cursor:pointer;padding:5px 3px;border-radius:6px;background:${cellBg};border:${cellBorder};display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;transition:transform .12s ease">
          <div style="font-size:10px;${todayTagStyle};white-space:nowrap">${escapeHtml(d.day_label)} ${escapeHtml(d.md)}</div>
          <div>${statusBadge}</div>
          <div>${subTimeHtml}</div>
        </div>
      `;
    }).join('');

    // 2. 根据筛选模式组装当前账号的视频明细列表
    const waitingList = acc.waiting_items || [];
    const weekLiveList = acc.week_live_items || [];
    const recentLiveList = acc.recent_live_items || [];

    let displayItems = [];
    let sectionNote = '';
    if (viewMode === 'forward_only') {
      displayItems = [...waitingList.filter(x => x.in_forward_week), ...weekLiveList];
      if (!displayItems.length && recentLiveList.length) {
        sectionNote = `<div style="font-size:11px;color:var(--dim);padding:6px 8px;background:rgba(255,255,255,0.02);border-radius:4px">本周（${escapeHtml(weekStart.slice(5))}~${escapeHtml(weekEnd.slice(5))}）暂无已发布或平台定时视频 · 上次实际发布展示于 <b style="color:#34d399">${escapeHtml(acc.latest_effective_time || '-')}</b>（可切换「展示范围」查看近期已展示视频，或直接从今日起继续排期）</div>`;
      }
    } else if (viewMode === 'waiting_only') {
      displayItems = [...waitingList];
      if (!displayItems.length) {
        sectionNote = `<div style="font-size:11px;color:var(--dim);padding:6px 8px;background:rgba(255,255,255,0.02);border-radius:4px">当前无平台定时等待发布的视频 · 最新已发布展示至 <b style="color:#34d399">${escapeHtml(acc.latest_effective_time || '-')}</b>，可继续安排新排期</div>`;
      }
    } else if (viewMode === 'live_only') {
      displayItems = weekLiveList.length ? weekLiveList : recentLiveList;
    } else {
      // 默认 'all'：优先展示所有「🕒 平台定时待发布」+ 本周/近期「🟢 已实际发布展示中」
      const seenKeys = new Set();
      [...waitingList, ...weekLiveList, ...recentLiveList].forEach(it => {
        const k = (it.title || '') + '|' + (it.effective_time || '');
        if (!seenKeys.has(k)) {
          seenKeys.add(k);
          displayItems.push(it);
        }
      });
    }

    const itemsHtml = displayItems.length
      ? `<div style="display:flex;flex-direction:column;gap:4px;max-height:145px;overflow-y:auto;padding-right:2px">${displayItems.map(renderVideoItemRow).join('')}</div>`
      : (sectionNote || `<div style="font-size:11px;color:var(--dim);text-align:center;padding:8px">暂无工作台平台发布记录</div>`);

    const waitBadge = waitingList.length > 0
      ? `<span style="padding:2px 7px;border-radius:4px;background:rgba(245,158,11,0.18);color:#fbbf24;border:1px solid rgba(245,158,11,0.4);font-size:10px;font-weight:700">🕒 定时待发 ${waitingList.length} 条</span>`
      : `<span style="padding:2px 6px;border-radius:4px;background:rgba(148,163,184,0.1);color:var(--dim);font-size:10px">🕒 定时待发 0</span>`;

    const liveCountLabel = weekLiveList.length > 0
      ? `本周已展 ${weekLiveList.length} 条`
      : `已展示 ${recentLiveList.length} 条`;

    const liveBadge = `<span style="padding:2px 7px;border-radius:4px;background:rgba(16,185,129,0.14);color:#34d399;border:1px solid rgba(16,185,129,0.3);font-size:10px;font-weight:700">🟢 ${liveCountLabel}</span>`;

    return `
      <div style="border:1px solid ${borderColor};box-shadow:${boxShadow};border-radius:8px;padding:10px 12px;background:rgba(15,23,42,0.55);display:flex;flex-direction:column;gap:6px">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap">
          <div style="display:flex;align-items:center;gap:6px;min-width:0">
            <span style="font-size:14px">${platIcon}</span>
            <span style="font-weight:700;font-size:13px;color:${platAccent};white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escapeHtml(acc.nickname)}</span>
            <span style="font-size:10px;color:var(--dim);white-space:nowrap">槽位 ${escapeHtml(String(acc.slot))}</span>
            ${isSelected ? `<span style="font-size:10px;padding:1px 5px;border-radius:3px;background:rgba(16,185,129,0.2);color:#34d399;font-weight:700">☑️ 已勾选</span>` : ''}
          </div>
          <div style="display:flex;align-items:center;gap:5px;flex-shrink:0">
            ${waitBadge}
            ${liveBadge}
          </div>
        </div>

        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:11px;color:var(--dim);padding:2px 0">
          <span>最新实际展示/定时至：<b style="color:var(--text);font-family:monospace">${escapeHtml(acc.latest_effective_time || '暂无')}</b></span>
          <a href="javascript:void(0)" onclick="fastMixQuickPickAccountSchedule('${escapeHtml(acc.account_id)}', '${escapeHtml(acc.first_empty_date)}', '${escapeHtml(acc.slot)}')"
             style="color:#38bdf8;text-decoration:none;font-weight:600;white-space:nowrap" title="点击自动勾选该账号并填入下一空档日期">
            📅 接续排期 (${escapeHtml((acc.first_empty_date || '').slice(5))}) ↗
          </a>
        </div>

        <!-- 从当前日期开始一周内（7天）排期状态条 -->
        <div style="display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px">
          ${days7Html}
        </div>

        <!-- 视频明细列表（已发布展示中 & 平台定时等待发布） -->
        <div style="margin-top:2px">
          ${itemsHtml}
        </div>
      </div>
    `;
  };

  const douyinAccs = accOverviews.filter(a => a.platform === 'douyin');
  const wechatAccs = accOverviews.filter(a => a.platform !== 'douyin');

  safeSetHTML(list, `
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:12px;align-items:start">
      <div style="display:flex;flex-direction:column;gap:10px">
        <div style="font-size:12px;font-weight:700;color:#4ecdc4;padding:2px 4px;border-bottom:1px solid rgba(78,205,196,0.25);display:flex;justify-content:space-between;align-items:center">
          <span>🎵 抖音矩阵账号（一周内发布与平台定时状态）</span>
          <span style="font-size:11px;font-weight:400;color:var(--dim)">${douyinAccs.length} 个账号</span>
        </div>
        ${douyinAccs.map(renderAccountCard).join('')}
      </div>
      <div style="display:flex;flex-direction:column;gap:10px">
        <div style="font-size:12px;font-weight:700;color:#f59e0b;padding:2px 4px;border-bottom:1px solid rgba(245,158,11,0.25);display:flex;justify-content:space-between;align-items:center">
          <span>🟧 视频号矩阵账号（一周内发布与平台定时状态）</span>
          <span style="font-size:11px;font-weight:400;color:var(--dim)">${wechatAccs.length} 个账号</span>
        </div>
        ${wechatAccs.map(renderAccountCard).join('')}
      </div>
    </div>
  `);
}

function formatLocalDatetimeInput(d) {
  const pad = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function fastMixDefaultTime() {
  const el = document.getElementById('fastMixPublishTime');
  if (!el || el.value) return;
  const d = new Date(Date.now() + 2 * 60 * 60 * 1000);
  d.setMinutes(Math.ceil(d.getMinutes() / 5) * 5, 0, 0);
  el.value = formatLocalDatetimeInput(d);
}

async function fastMixSelectMaterialDir() {
  const res = await api('select_folder_ui');
  if (res.success) document.getElementById('fastMixMaterialDir').value = res.path;
}

async function fastMixSelectBgmDir() {
  const res = await api('select_folder_ui');
  if (res.success) {
    document.getElementById('fastMixBgmDir').value = res.path;
    await fastMixSavePackagingConfig(false);
    showToast('背景音乐目录已保存', 'success');
  }
}

async function fastMixSavePackagingConfig(showToastMsg = false) {
  try {
    const cfgRes = await api('get_cover_outro_config');
    const cfg = (cfgRes && cfgRes.success && cfgRes.config) ? cfgRes.config : {};
    const defaultBgm = '/path/to/home/LivePortrait/materials/bgm';
    cfg.fast_mix_bgm_dir = document.getElementById('fastMixBgmDir')?.value?.trim() || FAST_MIX_COVER_CFG.fast_mix_bgm_dir || defaultBgm;
    cfg.watermark_enabled = !!document.getElementById('fastMixWatermarkEnabled')?.checked;
    cfg.watermark_text = document.getElementById('fastMixWatermarkText')?.value?.trim() || '芋灵辉农业信息';
    cfg.watermark_count = parseInt(document.getElementById('fastMixWatermarkCount')?.value) || 12;
    cfg.watermark_opacity = parseInt(document.getElementById('fastMixWatermarkOpacity')?.value) || 58;
    cfg.watermark_layout = document.getElementById('fastMixWatermarkLayout')?.value || 'diagonal_grid';
    const saveRes = await api('save_cover_outro_config', {config: cfg});
    if (saveRes && saveRes.success) {
      FAST_MIX_COVER_CFG = { ...FAST_MIX_COVER_CFG, ...cfg };
      updateWatermarkPreview();
      if (showToastMsg) showToast('混剪包装配置已保存', 'success');
    }
  } catch (e) {
    if (showToastMsg) showToast('混剪包装配置保存失败：' + e.message, 'error');
  }
}

function updateWatermarkPreview() {
  const layer = document.getElementById('watermarkPreviewLayer');
  if (!layer) return;
  const enabled = !!document.getElementById('fastMixWatermarkEnabled')?.checked;
  const text = document.getElementById('fastMixWatermarkText')?.value?.trim() || '芋灵辉农业信息';
  const count = Math.max(1, Math.min(60, parseInt(document.getElementById('fastMixWatermarkCount')?.value) || 12));
  const opacity = Math.max(8, Math.min(120, parseInt(document.getElementById('fastMixWatermarkOpacity')?.value) || 58));
  const layout = document.getElementById('fastMixWatermarkLayout')?.value || 'diagonal_grid';
  layer.style.opacity = enabled ? '1' : '0';
  layer.innerHTML = '';
  if (!enabled) return;

  const alpha = Math.max(0.04, Math.min(0.48, opacity / 255));
  const addMark = (leftPct, topPct) => {
    const span = document.createElement('span');
    span.textContent = text;
    span.style.position = 'absolute';
    span.style.left = `${leftPct}%`;
    span.style.top = `${topPct}%`;
    span.style.transform = 'translate(-50%, -50%) rotate(-45deg)';
    span.style.transformOrigin = 'center';
    span.style.color = `rgba(210,215,220,${alpha.toFixed(2)})`;
    span.style.fontSize = '8px';
    span.style.fontWeight = '800';
    span.style.textShadow = `0 1px 1px rgba(0,0,0,${Math.min(0.45, alpha + 0.12).toFixed(2)})`;
    span.style.whiteSpace = 'nowrap';
    span.style.userSelect = 'none';
    layer.appendChild(span);
  };

  const points = [];
  if (layout === 'corners') {
    const rings = [
      [[14, 14], [86, 14], [14, 84], [86, 84], [50, 50]],
      [[30, 24], [70, 24], [30, 74], [70, 74], [50, 36], [50, 64]],
      [[14, 34], [86, 34], [14, 64], [86, 64], [30, 50], [70, 50]],
    ];
    rings.forEach(ring => {
      ring.forEach(point => {
        if (points.length < count) points.push(point);
      });
    });
    const rest = count - points.length;
    if (rest > 0) {
      const cols = 4;
      const rows = Math.ceil(rest / cols);
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols && points.length < count; c++) {
          points.push([18 + 64 * ((c + 0.5) / cols), 30 + 38 * ((r + 0.5) / Math.max(1, rows))]);
        }
      }
    }
  } else if (layout === 'center_sparse') {
    const cols = Math.max(1, Math.min(4, Math.ceil(Math.sqrt(count))));
    const rows = Math.max(1, Math.ceil(count / cols));
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols && points.length < count; c++) {
        const x = 26 + (48 * (c / Math.max(1, cols - 1)));
        const y = 28 + (42 * (r / Math.max(1, rows - 1)));
        points.push([x, y]);
      }
    }
  } else {
    const cols = Math.max(1, Math.ceil(Math.sqrt(count * 9 / 16)));
    const rows = Math.max(1, Math.ceil(count / cols));
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols && points.length < count; c++) {
        let x = 8 + 84 * ((c + 0.5) / cols);
        const y = 8 + 84 * ((r + 0.5) / rows);
        if (layout === 'diagonal_grid' && r % 2) x += 12;
        points.push([Math.max(4, Math.min(96, x)), y]);
      }
    }
  }
  points.slice(0, count).forEach(([x, y]) => addMark(x, y));
}

function updateWatermarkPreviewAndSave() {
  updateWatermarkPreview();
  clearTimeout(FAST_MIX_WATERMARK_SAVE_TIMER);
  FAST_MIX_WATERMARK_SAVE_TIMER = setTimeout(() => {
    fastMixSavePackagingConfig(false);
  }, 350);
}

async function fastMixScanMaterials() {
  const folder = document.getElementById('fastMixMaterialDir')?.value.trim();
  if (!folder) return showToast('请选择素材目录', 'error');
  checkAndUpdateModeABadge();
  const res = await api('matrix_scan_material_folder', {folder});
  if (res.success) {
    const isModeA = folder.includes('GoogleDrive') || folder.includes('CloudStorage');
    const modeTag = isModeA ? '【⚡ 模式 A：零拷贝直接混剪】' : '';
    showToast(`${modeTag}已扫描 ${res.count} 条素材，跳过 ${res.skipped || 0} 条，过滤敏感 ${res.sensitive_skipped || 0} 条`, 'success');
    if (res.warning) showToast(res.warning, 'warning');
    await matrixLoadState();
    // Auto-refresh the gallery preview after scan so 辉哥 can see every file.
    fastMixListMaterialFiles();
  } else {
    showToast(res.error || '素材扫描失败', 'error');
  }
}

async function fastMixOpenMaterialDirInFinder() {
  const folder = document.getElementById('fastMixMaterialDir')?.value.trim();
  if (!folder) return showToast('请先选择素材目录', 'error');
  const res = await api('open_folder', {path: folder});
  if (!res.success) showToast(res.error || '打开文件夹失败', 'error');
}

async function fastMixListMaterialFiles() {
  const folder = document.getElementById('fastMixMaterialDir')?.value.trim();
  if (!folder) return showToast('请先选择素材目录', 'error');
  const wrap = document.getElementById('fastMixMaterialGalleryWrap');
  const grid = document.getElementById('fastMixMaterialGallery');
  const countEl = document.getElementById('fastMixMaterialGalleryCount');
  if (wrap) wrap.style.display = 'block';
  safeSetHTML(grid, '<div style="grid-column:1/-1; text-align:center; color:var(--dim); padding:20px">正在读取文件夹...</div>');
  const res = await api('matrix_list_material_folder', {folder});
  if (!res.success) {
    safeSetHTML(grid, `<div style="grid-column:1/-1; color:#f87171; padding:20px">${escapeHtml(res.error || '读取失败')}</div>`);
    if (countEl) countEl.textContent = '';
    return;
  }
  if (countEl) countEl.textContent = `共 ${res.count} 个文件（视频 ${res.video_count} · 图片 ${res.image_count}）`;
  if (!res.items || !res.items.length) {
    safeSetHTML(grid, '<div style="grid-column:1/-1; text-align:center; color:var(--dim); padding:20px">文件夹为空，添加素材后点击刷新。</div>');
    return;
  }
  if (!grid) return;
  safeSetHTML(grid, res.items.map(item => {
    const src = item.media_url || ''
    const isVideo = item.type === 'video'
    const sizeKb = Math.round((item.size || 0) / 1024)
    const sizeText = sizeKb > 1024 ? `${(sizeKb/1024).toFixed(1)} MB` : `${sizeKb} KB`
    const preview = src
      ? (isVideo
        ? `<video src="${escapeHtml(src)}" muted preload="metadata" style="width:100%; aspect-ratio:1/1; object-fit:cover; border-radius:6px; background:#0f172a"></video>`
        : `<img src="${escapeHtml(src)}" style="width:100%; aspect-ratio:1/1; object-fit:cover; border-radius:6px; background:#0f172a" alt="${escapeHtml(item.name)}">`)
      : `<div style="width:100%; aspect-ratio:1/1; display:flex; align-items:center; justify-content:center; border-radius:6px; background:rgba(255,255,255,.06); color:var(--dim); font-size:11px; text-align:center; padding:8px">${escapeHtml(item.name)}</div>`
    const dataPath = encodeURIComponent(item.path || '')
    return `
      <div class="material-card" style="border:1px solid var(--border); border-radius:8px; padding:8px; background:rgba(255,255,255,.03); display:flex; flex-direction:column; gap:6px">
        ${preview}
        <div style="font-size:11px; color:var(--text); line-height:1.3; word-break:break-all" title="${escapeHtml(item.path)}">${escapeHtml(item.name)}</div>
        <div style="font-size:10px; color:var(--dim); display:flex; justify-content:space-between; gap:4px">
          <span>${isVideo ? '🎬' : '🖼️'} ${escapeHtml(item.tag || '')}</span>
          <span>${sizeText}</span>
        </div>
        <div class="action-bar" style="margin:0; gap:4px; justify-content:space-between">
          <button class="btn btn-secondary" style="padding:3px 8px; font-size:11px; flex:1" onclick="fastMixOpenMaterialInFinder('${dataPath}')">🔍 定位</button>
          <button class="btn btn-warning" style="padding:3px 8px; font-size:11px; flex:1; background:rgba(239,68,68,.15); color:#fecaca; border:1px solid rgba(239,68,68,.35)" onclick="fastMixDeleteMaterialFile('${dataPath}', '${escapeHtml((item.name||'').replace(/'/g,''))}')">🗑️ 删除</button>
        </div>
      </div>`
  }).join(''));
}

async function fastMixOpenMaterialInFinder(pathEncoded) {
  const path = decodeURIComponent(pathEncoded || '');
  if (!path) return;
  const res = await api('open_folder', {path});
  if (!res.success) showToast(res.error || '定位失败', 'error');
}

async function fastMixDeleteMaterialFile(pathEncoded, name) {
  const path = decodeURIComponent(pathEncoded || '');
  if (!path) return;
  if (!await confirm(`确认从磁盘删除该素材？\n\n${name || path}\n\n此操作会真实移除文件，不可撤销。`)) return;
  const res = await api('matrix_delete_material_file', {path});
  if (res.success) {
    showToast(`已删除 ${name || '素材'}`, 'success');
    fastMixListMaterialFiles();
    await matrixLoadState();
  } else {
    showToast(res.error || '删除失败', 'error');
  }
}

function fastMixRenderMaterials() {
  const el = document.getElementById('fastMixMaterialSummary');
  if (!el) return;
  const items = MATRIX_STATE.materials?.items || [];
  const video = items.filter(i => i.type === 'video').length;
  const image = items.filter(i => i.type === 'image').length;
  const tags = [...new Set(items.map(i => i.tag).filter(Boolean))];
  const scan = MATRIX_STATE.materials?.last_scan_summary || {};
  const scanHtml = scan.scanned_at ? `<div style="margin-top:6px;color:#fbbf24;font-size:12px">最近扫描：${escapeHtml(scan.folder || '')}；公开入池 ${Number(scan.count||0)} 条，跳过 ${Number(scan.skipped||0)} 条，其中敏感过滤 ${Number(scan.sensitive_skipped||0)} 条${scan.truncated ? '；已触发扫描上限截断' : ''}</div>` : '';
  el.innerHTML = items.length
    ? `已管理 <b>${items.length}</b> 条素材：视频 ${video}，图片 ${image}。分组：${tags.map(escapeHtml).join(' / ') || '未分组'}${scanHtml}`
    : '等待添加素材。';
}

function fastMixRenderTemplates() {
  const box = document.getElementById('fastMixTemplates');
  if (!box) return;
  const templates = MATRIX_STATE.templates || {};
  const aiSpeedTemplate = templates.ai_speed || {name: 'AI 极速混剪', desc: '随机镜头 + Juzhen 转场池 + 自动字幕配音 + BGM 混音'};
  FAST_MIX_TEMPLATE = 'ai_speed';
  safeSetHTML(box, [["ai_speed", aiSpeedTemplate]].map(([id, t]) => `
    <button class="template-card ${id === FAST_MIX_TEMPLATE ? 'active' : ''}" onclick="fastMixSelectTemplate('${id}')">
      <b>${escapeHtml(t.name)}</b>
      <span>${escapeHtml(t.desc)}</span>
    </button>
  `).join(''));
}

let FAST_MIX_SELECTED_TRANSITION = 'jy_cross_dissolve';
let transitionAnimTimer = null;

function fastMixSelectTransition(tId, name) {
  FAST_MIX_SELECTED_TRANSITION = tId;
  const label = document.getElementById('currentTransitionName');
  if (label) {
    label.innerText = `${name} (${tId})`;
  }
  
  document.querySelectorAll('#fastMixTransitions .transition-card').forEach(card => {
    if (card.dataset.id === tId) {
      card.classList.add('active');
    } else {
      card.classList.remove('active');
    }
  });

  playTransitionAnimation();
}

function fastMixSelectedTransition() {
  const transitions = MATRIX_STATE.transitions || [];
  return transitions.find(t => t.id === FAST_MIX_SELECTED_TRANSITION) || transitions[0] || {
    id: 'jy_cross_dissolve',
    name: '叠化',
    ffmpeg: 'dissolve'
  };
}

function fastMixTransitionThumb(t, idx) {
  const code = String(t.ffmpeg || '').toLowerCase();
  const id = String(t.id || '').toLowerCase();
  const palette = [
    ['#0f766e', '#f59e0b', '#e0f2fe'],
    ['#7c3aed', '#14b8a6', '#fef08a'],
    ['#dc2626', '#f97316', '#fff7ed'],
    ['#2563eb', '#22c55e', '#dbeafe'],
    ['#be123c', '#64748b', '#f8fafc'],
    ['#0891b2', '#a3e635', '#ecfeff'],
    ['#9333ea', '#fb7185', '#faf5ff'],
    ['#334155', '#38bdf8', '#f1f5f9']
  ][idx % 8];
  let pattern = `linear-gradient(135deg, ${palette[0]}, ${palette[1]})`;
  let overlay = 'opacity:.28; clip-path:polygon(0 0,100% 0,72% 100%,0 100%)';
  let badge = 'A/B';
  if (code.includes('slide') || code.includes('wipe') || code.includes('cover') || code.includes('reveal')) {
    pattern = `linear-gradient(90deg, ${palette[0]} 0 48%, ${palette[2]} 48% 52%, ${palette[1]} 52% 100%)`;
    overlay = 'opacity:.34; clip-path:polygon(42% 0,100% 0,100% 100%,58% 100%)';
    badge = code.includes('up') || code.includes('down') ? 'UP' : 'LR';
  } else if (code.includes('circle') || id.includes('dial') || id.includes('spiral')) {
    pattern = `radial-gradient(circle at 50% 45%, ${palette[2]} 0 16%, ${palette[1]} 17% 38%, ${palette[0]} 39% 100%)`;
    overlay = 'opacity:.24; clip-path:circle(34% at 50% 45%)';
    badge = 'O';
  } else if (code.includes('slice')) {
    pattern = `repeating-linear-gradient(${code.startsWith('v') ? '90deg' : '0deg'}, ${palette[0]} 0 12px, ${palette[1]} 12px 24px)`;
    overlay = 'opacity:.22; clip-path:polygon(0 18%,100% 0,100% 82%,0 100%)';
    badge = 'CUT';
  } else if (code.includes('squeeze') || code.includes('rect') || code.includes('vert') || code.includes('horz')) {
    pattern = `linear-gradient(135deg, ${palette[0]} 0 35%, ${palette[2]} 35% 65%, ${palette[1]} 65% 100%)`;
    overlay = 'opacity:.3; clip-path:inset(18% 26%)';
    badge = 'BOX';
  } else if (code.includes('pixel') || code.includes('grays')) {
    pattern = `repeating-conic-gradient(from 45deg, ${palette[0]} 0 25%, ${palette[1]} 0 50%, ${palette[2]} 0 75%, ${palette[0]} 0 100%)`;
    overlay = 'opacity:.2; clip-path:inset(0)';
    badge = 'PX';
  } else if (code.includes('zoom') || code.includes('distance')) {
    pattern = `radial-gradient(circle at 50% 50%, ${palette[2]} 0 10%, ${palette[1]} 11% 44%, ${palette[0]} 45% 100%)`;
    overlay = 'opacity:.28; clip-path:polygon(50% 8%,92% 92%,8% 92%)';
    badge = 'ZOOM';
  } else if (code.includes('fade') || code.includes('dissolve') || code.includes('blur')) {
    pattern = `linear-gradient(135deg, ${palette[0]}, ${palette[1]} 48%, ${palette[2]})`;
    overlay = 'opacity:.32; filter:blur(7px); clip-path:inset(0)';
    badge = 'MIX';
  }
  return `
    <div class="transition-preview-img-container" style="position:relative;width:100%;height:90px;border-radius:6px;overflow:hidden;margin-bottom:6px;background:${pattern};">
      <div style="position:absolute;inset:0;background:${palette[2]};${overlay}"></div>
      <div style="position:absolute;right:7px;bottom:6px;padding:2px 6px;border-radius:999px;background:rgba(15,23,42,.68);color:white;font-size:11px;font-weight:800">${badge}</div>
      <div style="position:absolute;left:8px;top:7px;color:rgba(255,255,255,.9);font-size:10px;font-weight:700;text-shadow:0 1px 2px rgba(0,0,0,.45)">${escapeHtml(code || 'fade')}</div>
    </div>`;
}

function playTransitionAnimation() {
  const slideA = document.getElementById('transSlideA');
  const slideB = document.getElementById('transSlideB');
  if (!slideA || !slideB) return;
  
  if (transitionAnimTimer) {
    clearTimeout(transitionAnimTimer);
  }
  
  slideA.style.transition = 'none';
  slideB.style.transition = 'none';
  slideA.style.opacity = '1';
  slideA.style.transform = 'scale(1)';
  slideA.style.left = '0';
  slideA.style.top = '0';
  slideA.style.clipPath = 'inset(0)';
  slideA.style.filter = 'none';
  
  slideB.style.opacity = '0';
  slideB.style.transform = 'scale(1)';
  slideB.style.left = '0';
  slideB.style.top = '0';
  slideB.style.clipPath = 'inset(0)';
  slideB.style.filter = 'none';
  
  const selected = fastMixSelectedTransition();
  const tId = String(selected.id || 'jy_cross_dissolve').toLowerCase();
  const code = String(selected.ffmpeg || 'dissolve').toLowerCase();
  
  void slideA.offsetWidth;
  
  slideA.style.transition = 'all 0.8s cubic-bezier(.2,.7,.2,1)';
  slideB.style.transition = 'all 0.8s cubic-bezier(.2,.7,.2,1)';
  
  if (code.includes('dissolve') || tId.includes('cross')) {
    slideB.style.opacity = '1';
  } else if (code.includes('black')) {
    slideA.style.opacity = '0';
    transitionAnimTimer = setTimeout(() => {
      slideB.style.opacity = '1';
    }, 400);
  } else if (code.includes('white')) {
    const parent = slideA.parentElement;
    parent.style.background = '#ffffff';
    slideA.style.opacity = '0';
    transitionAnimTimer = setTimeout(() => {
      slideB.style.opacity = '1';
      setTimeout(() => { parent.style.background = '#000000'; }, 800);
    }, 400);
  } else if (code.includes('left')) {
    slideB.style.left = '100%';
    slideB.style.opacity = '1';
    void slideB.offsetWidth;
    slideA.style.left = '-100%';
    slideB.style.left = '0';
  } else if (code.includes('right')) {
    slideB.style.left = '-100%';
    slideB.style.opacity = '1';
    void slideB.offsetWidth;
    slideA.style.left = '100%';
    slideB.style.left = '0';
  } else if (code.includes('up')) {
    slideB.style.top = '100%';
    slideB.style.opacity = '1';
    void slideB.offsetWidth;
    slideA.style.top = '-100%';
    slideB.style.top = '0';
  } else if (code.includes('down')) {
    slideB.style.top = '-100%';
    slideB.style.opacity = '1';
    void slideB.offsetWidth;
    slideA.style.top = '100%';
    slideB.style.top = '0';
  } else if (code.includes('distance') || tId.includes('zoom_out') || tId.includes('zoomout')) {
    slideB.style.transform = 'scale(1.3)';
    void slideB.offsetWidth;
    slideA.style.transform = 'scale(0.7)';
    slideA.style.opacity = '0';
    slideB.style.transform = 'scale(1)';
    slideB.style.opacity = '1';
  } else if (code.includes('zoomin') || tId.includes('zoom_in')) {
    slideB.style.transform = 'scale(0.7)';
    void slideB.offsetWidth;
    slideA.style.transform = 'scale(1.3)';
    slideA.style.opacity = '0';
    slideB.style.transform = 'scale(1)';
    slideB.style.opacity = '1';
  } else if (code.includes('circle')) {
    slideB.style.clipPath = code.includes('close') ? 'circle(80% at 50% 50%)' : 'circle(0% at 50% 50%)';
    slideB.style.opacity = '1';
    void slideB.offsetWidth;
    slideA.style.clipPath = code.includes('close') ? 'circle(0% at 50% 50%)' : 'circle(80% at 50% 50%)';
    slideB.style.clipPath = 'circle(80% at 50% 50%)';
  } else if (code.includes('slice')) {
    slideA.style.filter = 'contrast(1.2) saturate(1.25)';
    slideB.style.opacity = '1';
    slideB.style.clipPath = code.startsWith('v') ? 'inset(0 50% 0 50%)' : 'inset(50% 0 50% 0)';
    void slideB.offsetWidth;
    slideA.style.transform = code.startsWith('v') ? 'translateX(-18%)' : 'translateY(-18%)';
    slideB.style.clipPath = 'inset(0)';
  } else if (code.includes('squeeze') || code.includes('rect') || code.includes('vert') || code.includes('horz')) {
    slideB.style.opacity = '1';
    slideB.style.clipPath = 'inset(45% 45%)';
    void slideB.offsetWidth;
    slideA.style.transform = code.includes('v') || code.includes('vert') ? 'scaleX(.35)' : 'scaleY(.35)';
    slideA.style.opacity = '0';
    slideB.style.clipPath = 'inset(0)';
  } else if (code.includes('pixel') || code.includes('grays')) {
    slideA.style.filter = 'contrast(1.8) saturate(.25)';
    slideB.style.filter = 'contrast(1.8) saturate(1.3)';
    slideB.style.opacity = '1';
  } else if (code.includes('blur') || code.includes('smooth')) {
    slideA.style.filter = 'blur(10px)';
    slideA.style.opacity = '0';
    slideB.style.filter = 'blur(10px)';
    slideB.style.opacity = '1';
    transitionAnimTimer = setTimeout(() => {
      slideB.style.filter = 'blur(0)';
    }, 100);
  } else if (code.includes('radial') || code.includes('diag')) {
    slideB.style.opacity = '1';
    slideB.style.transform = 'rotate(-12deg) scale(.82)';
    void slideB.offsetWidth;
    slideA.style.transform = 'rotate(10deg) scale(1.14)';
    slideA.style.opacity = '0';
    slideB.style.transform = 'rotate(0) scale(1)';
  } else {
    slideB.style.opacity = '1';
  }
}

function fastMixRenderTransitions() {
  const box = document.getElementById('fastMixTransitions');
  if (!box) return;
  const style = document.getElementById('fastMixTransitionStyle')?.value || 'all';
  const transitions = MATRIX_STATE.transitions || [];
  const filtered = transitions.filter(t => style === 'all' || t.style === style || (t.tags || []).includes(style));
  const displayList = filtered.length ? filtered : transitions;
  safeSetHTML(box, displayList.map((t, idx) => {
    const isActive = t.id === FAST_MIX_SELECTED_TRANSITION ? 'active' : ''
    return `
      <div class="transition-card ${isActive}" data-id="${t.id}" onclick="fastMixSelectTransition('${t.id}', '${t.name}')">
        ${fastMixTransitionThumb(t, idx)}
        <b>${escapeHtml(t.name)}</b>
        <span>${escapeHtml(t.desc || '')}</span>
        <em>${escapeHtml(t.ffmpeg)} · ${escapeHtml(t.duration || '')}s</em>
      </div>
    `
  }).join(''));
  
  // Auto-play the transition animation for the default/currently selected transition
  setTimeout(playTransitionAnimation, 100);
}

let voicePreviewAudio = null;
let voicePreviewPlayingId = null;

async function fastMixPlayVoicePreview(voiceId, event) {
  event.stopPropagation();
  
  // Stop current audio if playing
  if (voicePreviewAudio) {
    voicePreviewAudio.pause();
    voicePreviewAudio = null;
  }
  
  // If clicking same one that was playing, just stop
  if (voicePreviewPlayingId === voiceId) {
    voicePreviewPlayingId = null;
    fastMixRenderVoices();
    return;
  }
  
  voicePreviewPlayingId = voiceId;
  fastMixRenderVoices();
  
  const sampleText = '你好，我是芋灵辉农业信息，为您带来最新的农业资讯。';
  try {
    const res = await api('voice_preview', { voice_role_id: voiceId, text: sampleText });
    if (res.success && res.audio_url) {
      voicePreviewAudio = new Audio(res.audio_url);
      voicePreviewAudio.onended = () => {
        voicePreviewAudio = null;
        voicePreviewPlayingId = null;
        fastMixRenderVoices();
      };
      voicePreviewAudio.onerror = () => {
        voicePreviewAudio = null;
        voicePreviewPlayingId = null;
        fastMixRenderVoices();
        showToast('音频播放失败', 'error');
      };
      await voicePreviewAudio.play();
    } else {
      voicePreviewPlayingId = null;
      fastMixRenderVoices();
      showToast(res.error || 'TTS 预览生成失败', 'error');
    }
  } catch (e) {
    voicePreviewPlayingId = null;
    fastMixRenderVoices();
    showToast('语音预览请求失败: ' + e.message, 'error');
  }
}

function fastMixRenderVoices() {
  const box = document.getElementById('fastMixVoices');
  if (!box) return;
  const group = document.getElementById('fastMixVoiceGroup')?.value || '四川纯正方言';
  const voices = MATRIX_STATE.voice_roles || [];
  const filtered = voices.filter(v => {
    if (group === 'all') return true;
    if (group === '豆包高质量音色') return v.group === '豆包高质量音色' || v.group === '豆包四川方言';
    return v.group === group;
  });
  const items = filtered.length ? filtered : voices;

  // 动态更新上方提示横幅
  const banner = document.getElementById('fastMixVoiceBannerText');
  if (banner) {
    if (group === '四川纯正方言') {
      banner.innerHTML = '🌶️ <b>四川纯正真人方言</b>：基于用户微信实录视频提取的母带高保真克隆，支持地道川味与一键试听。';
    } else if (group.includes('四川口音')) {
      banner.innerHTML = '⚠️ <b>旧版参数模拟</b>：基于微软普通话音调/语速算法微调，发音为普通话底模，建议优先选用上方「四川纯正真人方言」。';
    } else if (group === '豆包高质量音色') {
      banner.innerHTML = '✨ <b>豆包高质量音色</b>：火山引擎 Seed-TTS 官方神经网络语音，自然富有表现力。';
    } else {
      banner.innerHTML = '💡 点击右侧「▶」试听按钮可即时收听样音。支持混剪批量口播与多音色自动轮巡。';
    }
  }

  // 分组里的「随机」只在本组里挑。全库随机才是普通话可用音色，不能把四川分组点成普通话。
  const randomValue = (!group || group === 'all') ? 'random' : ('group:' + group);
  const roleNow = String(FAST_MIX_VOICE_ROLE || '');
  const keepSelector = roleNow === 'random' || roleNow.startsWith('group:') || roleNow.startsWith('accent:');
  if (!keepSelector && !items.find(v => v.id === roleNow) && items[0]) FAST_MIX_VOICE_ROLE = items[0].id;
  const randomActive = FAST_MIX_VOICE_ROLE === randomValue;
  const randomTitle = randomValue === 'random' ? '🎲 全库可用音色随机' : '🎲 本组音色随机';
  const randomHint = randomValue === 'random'
    ? '未指定四川话时，只在普通话可用音色里挑'
    : `每条视频在「${group}」里随机用一个音色`;

  let html = `
    <button class="voice-role-card ${randomActive ? 'active' : ''}" onclick="fastMixSelectVoiceRole('${randomValue}')">
      <div class="voice-role-top">
        <b>${randomTitle}</b>
      </div>
      <span>${escapeHtml(randomHint)}</span>
      <em>${randomValue === 'group:四川纯正方言' ? '5个四川真人原声轮选' : '自动多样化'}</em>
    </button>
  ` + items.map(v => {
    const isPlaying = voicePreviewPlayingId === v.id;
    const playBtn = isPlaying
      ? '<span class="voice-play-btn playing" title="停止播放"><svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor"><path d="M6 4h4v16H6zM14 4h4v16h-4z"/></svg></span>'
      : '<span class="voice-play-btn" title="试听示例"><svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor"><path d="M8 5v14l10-7z"/></svg></span>';

    // 引擎和来源标签精准化展示
    let engineLabel = `${escapeHtml(v.group)} · ${escapeHtml(v.edge_voice || '')}`;
    if (v.id && v.id.startsWith('sichuan_real_')) {
      engineLabel = '🌶️ 微信真人口播实录 · 四川纯正方言';
    } else if (v.group === '四川纯正方言') {
      engineLabel = '🌶️ 四川地道方言 · 高保真克隆';
    } else if (v.doubao_voice) {
      engineLabel = `${escapeHtml(v.group)} · ✨ 豆包神经网络`;
    } else if (v.use_sovits) {
      engineLabel = `${escapeHtml(v.group)} · 🎙️ 本地克隆`;
    } else if (v.group && v.group.includes('口音')) {
      engineLabel = `${escapeHtml(v.group)} · ⚠️ 参数微调模拟`;
    }

    return `
    <button class="voice-role-card ${v.id === FAST_MIX_VOICE_ROLE ? 'active' : ''}" onclick="fastMixSelectVoiceRole('${v.id}')">
      <div class="voice-role-top">
        <b>${escapeHtml(v.name)}</b>
        <span class="voice-play-btn-wrap" onclick="fastMixPlayVoicePreview('${v.id}', event)">${playBtn}</span>
      </div>
      <span>${escapeHtml(v.style || '')}</span>
      <em>${engineLabel}</em>
    </button>
  `}).join('');
  safeSetHTML(box, html);
}

function fastMixSelectVoiceRole(id) {
  FAST_MIX_VOICE_ROLE = id;
  fastMixRenderVoices();
}

function fastMixSelectTemplate(id) {
  FAST_MIX_TEMPLATE = id;
  fastMixRenderTemplates();
}

function fastMixRenderAccounts() {
  const box = document.getElementById('fastMixAccountChecks');
  if (!box) return;
  const accounts = MATRIX_STATE.accounts || [];
  if (!accounts.length) {
    safeSetHTML(box, `<div class="empty-hint">请先到“矩阵账号”页签添加账号。</div>`);
    fastMixRenderPublishReadiness();
    return;
  }
  const douyin = accounts.filter(a => a.platform === 'douyin');
  const wechat = accounts.filter(a => a.platform !== 'douyin');
  const renderOne = a => `
    <label class="account-check" style="display:flex; align-items:center; gap:6px; padding:6px 8px; border-radius:6px; background:rgba(255,255,255,.03); border:1px solid var(--border); margin-bottom:6px; cursor:pointer">
      <input type="checkbox" value="${a.id}" onchange="fastMixRenderPublishReadiness()">
      <span style="flex:1; font-size:13px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis">${platformIcon(a.platform)} ${escapeHtml(a.nickname)}</span>
      <em style="font-size:11px; color:var(--dim); font-style:normal">槽位 ${escapeHtml(String(a.slot || '-'))}</em>
    </label>`;
  const col = (title, icon, list, accent) => `
    <div style="flex:1; min-width:0">
      <div style="font-weight:700; font-size:13px; color:${accent}; margin-bottom:8px; padding-bottom:5px; border-bottom:1px solid var(--border)">${icon} ${title}<span style="font-weight:400; font-size:11px; color:var(--dim); margin-left:6px">${list.length} 个</span></div>
      ${list.length ? list.map(renderOne).join('') : '<div class="empty-hint" style="font-size:12px">暂无账号</div>'}
    </div>`;
  safeSetHTML(box, `
    <div style="display:flex; gap:24px; align-items:flex-start">
      ${col('抖音', '🎵', douyin, '#4ecdc4')}
      ${col('视频号', '🟧', wechat, '#f59e0b')}
    </div>`);
  fastMixRenderPublishReadiness();
}

function fastMixAddRow(row = {}) {
  const normalized = fastMixNormalizeRow(row);
  if (fastMixRowHasContent(normalized)) {
    FAST_MIX_ROWS = FAST_MIX_ROWS.filter(r => fastMixRowHasContent(r));
  }
  FAST_MIX_ROWS.push(normalized);
  fastMixRenderRows();
}

function fastMixNormalizeRow(row = {}) {
  const coverNum = row.cover_number || row.raw?.cover_number || row.raw?.resource_id || '';
  const rawObj = row.raw && typeof row.raw === 'object'
    ? JSON.parse(JSON.stringify(row.raw))
    : {};
  if (coverNum && !rawObj.cover_number) rawObj.cover_number = coverNum;
  if (coverNum && !rawObj.resource_id) rawObj.resource_id = coverNum;
  return {
    title: row.title || '',
    copywriting: row.copywriting || '',
    topic: row.topic || '',
    material_tag: row.material_tag || '',
    platform: row.platform || '',
    account_role: row.account_role || '',
    content_goal: row.content_goal || '',
    hook: row.hook || '',
    cover_number: coverNum,
    raw: rawObj,
  };
}

function fastMixRowHasContent(row = {}) {
  return ['title', 'copywriting', 'topic', 'material_tag'].some(k => String(row[k] || '').trim());
}

function fastMixReplaceRows(rows = []) {
  const normalized = (Array.isArray(rows) ? rows : [])
    .map(r => fastMixNormalizeRow(r))
    .filter(r => fastMixRowHasContent(r));
  FAST_MIX_ROWS = normalized;
  fastMixRenderRows();
}

function fastMixAddBlankRow() {
  FAST_MIX_ROWS.push({
    title: '',
    copywriting: '',
    topic: '',
    material_tag: '',
    platform: '',
    account_role: '',
    content_goal: '',
    hook: '',
  });
  fastMixRenderRows();
}

function fastMixClearRows() {
  FAST_MIX_ROWS = [];
  fastMixRenderRows();
}

function fastMixLoadDemoRows() {
  FAST_MIX_ROWS = [
    {
      title: '新都优质大棚土地转让，交通水电齐全',
      copywriting: '今天带大家看一块新都优质大棚地。地块连片规整，道路通达，水电配套成熟，适合蔬菜种植、育苗和农业项目升级。感兴趣的朋友可以预约实地看地。',
      topic: '#成都土地流转 #农业项目 #大棚种植',
      material_tag: '',
    },
  ];
  fastMixRenderRows();
}

async function fastMixGenerateViralCopyPool() {
  const projectName = (await prompt('输入项目名称/卖点，用于生成爆款文案池', document.getElementById('coverFixedTitle')?.value || '新都30亩优质大棚转让')) || '';
  if (!projectName.trim()) return;
  const res = await api('matrix_generate_viral_copy_pool', {project_name: projectName.trim(), count: 30});
  if (res.success) {
    FAST_MIX_ROWS = res.rows || [];
    fastMixRenderRows();
    showToast(`已生成 ${FAST_MIX_ROWS.length} 条爆款文案`, 'success');
  } else {
    showToast(res.error || '爆款文案生成失败', 'error');
  }
}

async function fastMixAutoTagMaterials() {
  const res = await api('matrix_auto_tag_materials');
  if (res.success) {
    await matrixLoadState();
    const summary = Object.entries(res.counts || {}).map(([k, v]) => `${k}:${v}`).join('，');
    showToast(`素材分组完成，调整 ${res.changed} 条。${summary}`, 'success');
  } else {
    showToast(res.error || '素材分组失败', 'error');
  }
}

function fastMixRenderRows() {
  const tbody = document.getElementById('fastMixRows');
  if (!tbody) return;
  if (!FAST_MIX_ROWS.length) FAST_MIX_ROWS = [fastMixNormalizeRow({})];
  safeSetHTML(tbody, FAST_MIX_ROWS.map((r, i) => {
    const promptsBlock = r._media_prompts ? fastMixRenderMediaPromptsHtml(r._media_prompts, i) : ''
    const promptsBtnLabel = r._media_prompts ? '🔄 重新生成' : '✨ 生成 AI 图/视频提示词'
    return `
    <tr>
      <td><textarea rows="3" onchange="fastMixUpdateRow(${i}, 'title', this.value)">${escapeHtml(r.title)}</textarea></td>
      <td><textarea rows="3" onchange="fastMixUpdateRow(${i}, 'copywriting', this.value)">${escapeHtml(r.copywriting)}</textarea></td>
      <td><textarea rows="3" onchange="fastMixUpdateRow(${i}, 'topic', this.value)">${escapeHtml(r.topic)}</textarea></td>
      <td><input onchange="fastMixUpdateRow(${i}, 'material_tag', this.value)" value="${escapeHtml(r.material_tag || '')}" placeholder="可空" /></td>
      <td style="min-width:110px">
        <div style="display:flex; flex-direction:column; gap:4px">
          <button class="btn btn-danger btn-small" onclick="fastMixRemoveRow(${i})">删除</button>
          <button class="btn btn-primary btn-small" id="fastMixPromptBtn_${i}" onclick="fastMixGenerateRowPrompts(${i})" style="font-size:11px; padding:4px 6px; background:linear-gradient(135deg,#10b981,#06b6d4)">${promptsBtnLabel}</button>
        </div>
      </td>
    </tr>
    ${promptsBlock ? `<tr id="fastMixPromptRow_${i}"><td colspan="5" style="padding:0">${promptsBlock}</td></tr>` : ''}
    `
  }).join(''));
  try { fastMixRenderTaskPreview(); } catch (_) {}
}

// v10.20：为某行生成 3 张图 prompt + 2 段视频 prompt
async function fastMixGenerateRowPrompts(index) {
  const row = FAST_MIX_ROWS[index];
  if (!row) return;
  const title = (row.title || '').trim();
  const copy = (row.copywriting || '').trim();
  const topic = (row.topic || '').trim();
  if (!title && !copy) {
    showToast('请先填写标题或口播文案', 'error');
    return;
  }
  const btn = document.getElementById('fastMixPromptBtn_' + index);
  if (btn) {
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 生成中(约30-60秒)...');
  }
  // v10.20 兜底：90 秒还没结束则强制恢复按钮，避免"永远转圈"
  const restoreBtn = () => {
    const b = document.getElementById('fastMixPromptBtn_' + index);
    if (b) {
      b.disabled = false;
      safeSetHTML(b, FAST_MIX_ROWS[index] && FAST_MIX_ROWS[index]._media_prompts)
        ? '🔄 重新生成' : '✨ 生成 AI 图/视频提示词';
    }
  };
  const timeoutHandle = setTimeout(() => {
    restoreBtn();
    showToast('生成提示词超时（>90 秒），请检查后端日志窗口是否有 LLM 报错', 'error');
  }, 90000);
  try {
    // 用现成的 generate_grok_package action：把 topic=标题，source_text=口播全文+话题
    const source_text = `【口播文案】\n${copy}\n\n【话题标签】${topic}`;
    const res = await api('generate_grok_package', {
      topic: title || copy.slice(0, 40),
      source_text,
      resource_text: '芋灵辉农业信息小程序 · 关注/评论区留言/看主页承接',
      style: '真实农业信息流',
      count: 3,  // 3 张图 prompt（后端 image_prompts 数量）
    });
    if (!res || !res.success) throw new Error(res && res.error || '生成失败');
    // 后端返回 { success, package: { image_prompts, video_prompts, negative_prompt, ... } }
    // 兼容多种嵌套：package 优先，兜底 data / result / 顶层
    const data = res.package || res.data || res.result || res;
    const imagePrompts = (data.image_prompts || data.imagePrompts || []).slice(0, 3);
    const videoPrompts = (data.video_prompts || data.videoPrompts || []).slice(0, 2);
    if (!imagePrompts.length && !videoPrompts.length) {
      throw new Error('后端未返回图/视频提示词，请检查 LLM 配置');
    }
    FAST_MIX_ROWS[index]._media_prompts = {
      image_prompts: imagePrompts,
      video_prompts: videoPrompts,
      negative_prompt: data.negative_prompt || data.negativePrompt || '',
      visual_anchors: data.visual_anchors || data.visualAnchors || [],
      generated_at: new Date().toLocaleTimeString('zh-CN', { hour12: false }),
    };
    clearTimeout(timeoutHandle);
    fastMixRenderRows();
    showToast(`✅ 已为第 ${index+1} 行生成 ${imagePrompts.length} 张图 + ${videoPrompts.length} 段视频提示词`, 'success');
  } catch (e) {
    clearTimeout(timeoutHandle);
    showToast('生成失败：' + (e.message || e), 'error');
    restoreBtn();
  }
}

function fastMixRenderMediaPromptsHtml(mp, rowIdx) {
  if (!mp) return '';
  const imgs = mp.image_prompts || [];
  const vids = mp.video_prompts || [];
  const neg = mp.negative_prompt || '';
  const anchors = mp.visual_anchors || [];

  // v10.22：显示 visual_anchors，让你一眼看清 LLM 从文案抽了哪些画面锚点、是否紧贴
  const anchorsHtml = anchors.length ? `
    <div style="margin-bottom:10px; padding:8px 10px; background:rgba(139,92,246,.08); border-left:3px solid #a78bfa; border-radius:4px">
      <div style="font-size:11px; color:#a78bfa; font-weight:600; margin-bottom:6px">🎯 从文案抽的画面锚点（判断 prompt 是否紧贴文案）</div>
      <ol style="margin:0; padding-left:20px; font-size:12px; line-height:1.6; color:var(--text)">
        ${anchors.map(a => `<li>${escapeHtml(a)}</li>`).join('')}
      </ol>
    </div>` : '';

  const imgHtml = imgs.map((p, i) => {
    const generated = (mp.image_results || [])[i];
    const previewHtml = generated && generated.media_url ? `
      <div style="margin-top:6px; text-align:center">
        <img alt="AI生成图片预览" src="${escapeHtml(generated.media_url)}" style="max-width:280px; max-height:400px; border-radius:4px; border:1px solid #10b981" />
        <div style="font-size:10px; color:var(--dim); margin-top:2px">✓ 已上传 · <a href="#" onclick="event.preventDefault(); dailyVideoOpenLocalFile('${(generated.path || '').replace(/'/g, "\\'")}')" style="color:#5eead4">打开</a></div>
      </div>` : '';
    const btnLabel = generated ? '🔄 换一张' : '📤 上传图片';
    return `
    <div style="margin-bottom:6px; padding:8px 10px; background:rgba(16,185,129,.06); border-left:3px solid #10b981; border-radius:4px">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px; flex-wrap:wrap; gap:4px">
        <span style="font-size:11px; color:#10b981; font-weight:600">🖼️ 图 ${i+1} Prompt</span>
        <div style="display:flex; gap:4px">
          <button class="btn btn-secondary btn-small" id="fastMixImgBtn_${rowIdx}_${i}" onclick="fastMixUploadMedia(${rowIdx}, 'image', ${i})" style="padding:2px 8px; font-size:11px; background:#0d9488; color:#fff">${btnLabel}</button>
          <button class="btn btn-secondary btn-small" onclick="fastMixCopyPromptToClipboard(${rowIdx}, 'image', ${i})" style="padding:2px 8px; font-size:11px">📋 复制</button>
        </div>
      </div>
      <div style="font-size:12px; line-height:1.5; color:var(--text); white-space:pre-wrap; word-break:break-word">${escapeHtml(p)}</div>
      ${previewHtml}
    </div>`;
  }).join('');

  const vidHtml = vids.map((p, i) => {
    const generated = (mp.video_results || [])[i];
    const previewHtml = generated && generated.media_url ? `
      <div style="margin-top:6px; text-align:center">
        <video src="${escapeHtml(generated.media_url)}" controls muted style="max-width:280px; max-height:400px; border-radius:4px; border:1px solid #3b82f6"></video>
        <div style="font-size:10px; color:var(--dim); margin-top:2px">✓ 已上传 · <a href="#" onclick="event.preventDefault(); dailyVideoOpenLocalFile('${(generated.path || '').replace(/'/g, "\\'")}')" style="color:#93c5fd">打开</a></div>
      </div>` : '';
    const btnLabel = generated ? '🔄 换一个' : '📤 上传视频';
    return `
    <div style="margin-bottom:6px; padding:8px 10px; background:rgba(59,130,246,.06); border-left:3px solid #3b82f6; border-radius:4px">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px; flex-wrap:wrap; gap:4px">
        <span style="font-size:11px; color:#93c5fd; font-weight:600">🎬 视频 ${i+1} Prompt (5-8 秒动态)</span>
        <div style="display:flex; gap:4px">
          <button class="btn btn-secondary btn-small" id="fastMixVidBtn_${rowIdx}_${i}" onclick="fastMixUploadMedia(${rowIdx}, 'video', ${i})" style="padding:2px 8px; font-size:11px; background:#1d4ed8; color:#fff">${btnLabel}</button>
          <button class="btn btn-secondary btn-small" onclick="fastMixCopyPromptToClipboard(${rowIdx}, 'video', ${i})" style="padding:2px 8px; font-size:11px">📋 复制</button>
        </div>
      </div>
      <div style="font-size:12px; line-height:1.5; color:var(--text); white-space:pre-wrap; word-break:break-word">${escapeHtml(p)}</div>
      ${previewHtml}
    </div>`;
  }).join('');

  const negHtml = neg ? `
    <div style="margin-top:8px; padding:8px 10px; background:rgba(248,113,113,.06); border-left:3px solid #f87171; border-radius:4px">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px">
        <span style="font-size:11px; color:#f87171; font-weight:600">⛔ Negative Prompt</span>
        <button class="btn btn-secondary btn-small" onclick="fastMixCopyPromptToClipboard(${rowIdx}, 'negative', 0)" style="padding:2px 8px; font-size:11px">📋 复制</button>
      </div>
      <div style="font-size:12px; line-height:1.5; color:var(--text); white-space:pre-wrap; word-break:break-word">${escapeHtml(neg)}</div>
    </div>` : '';

  return `
    <div style="padding:10px 14px; background:rgba(139,92,246,.04); border-top:1px dashed #334155; border-radius:0 0 8px 8px">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px">
        <span style="font-weight:600; color:#a78bfa; font-size:13px">✨ 第 ${rowIdx+1} 行 · AI 图/视频提示词（生成于 ${mp.generated_at || '刚刚'}）</span>
        <div style="display:flex; gap:6px; flex-wrap:wrap">
          <button class="btn btn-secondary btn-small" onclick="fastMixCopyAllPrompts(${rowIdx})" style="padding:3px 10px; font-size:11px">📋 一键复制全部提示词</button>
          <button class="btn btn-secondary btn-small" onclick="fastMixCopyAllPrompts(${rowIdx})" style="padding:3px 10px; font-size:11px">📋 复制全部</button>
          <button class="btn btn-secondary btn-small" onclick="window.open('https://grok.com/imagine', '_blank')" style="padding:3px 10px; font-size:11px">🚀 打开 Grok</button>
        </div>
      </div>
      ${anchorsHtml}${imgHtml}${vidHtml}${negHtml}
    </div>
  `;
}

function fastMixCopyPromptToClipboard(rowIdx, kind, promptIdx) {
  const mp = FAST_MIX_ROWS[rowIdx] && FAST_MIX_ROWS[rowIdx]._media_prompts;
  if (!mp) return;
  let text = '';
  if (kind === 'image') text = (mp.image_prompts || [])[promptIdx] || '';
  else if (kind === 'video') text = (mp.video_prompts || [])[promptIdx] || '';
  else if (kind === 'negative') text = mp.negative_prompt || '';
  if (!text) return;
  copyText(text);
}

function fastMixCopyAllPrompts(rowIdx) {
  const mp = FAST_MIX_ROWS[rowIdx] && FAST_MIX_ROWS[rowIdx]._media_prompts;
  if (!mp) return;
  const parts = [];
  (mp.image_prompts || []).forEach((p, i) => parts.push(`【图 ${i+1}】\n${p}`));
  (mp.video_prompts || []).forEach((p, i) => parts.push(`【视频 ${i+1}】\n${p}`));
  if (mp.negative_prompt) parts.push(`【Negative】\n${mp.negative_prompt}`);
  copyText(parts.join('\n\n'));
  showToast('✅ 全部提示词已复制到剪贴板', 'success');
}

// 手动上传：图片或视频文件选择后上传到后端注册为 media 资源
function fastMixUploadMedia(rowIdx, kind, promptIdx) {
  const accept = kind === 'image' ? 'image/jpeg,image/png,image/webp,image/gif' : 'video/mp4,video/quicktime,video/webm,video/avi';
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = accept;
  input.style.display = 'none';
  document.body.appendChild(input);
  input.addEventListener('change', async () => {
    const file = input.files && input.files[0];
    document.body.removeChild(input);
    if (!file) return;
    const btn = document.getElementById(kind === 'image' ? `fastMixImgBtn_${rowIdx}_${promptIdx}` : `fastMixVidBtn_${rowIdx}_${promptIdx}`);
    const originalHtml = btn ? btn.innerHTML : '';
    safeSetHTML(btn, '<span class="spinner"></span> 上传中...');
    try {
      const token = document.querySelector('meta[name="agri-studio-token"]')?.content || '';
      const form = new FormData();
      form.append('file', file);
      form.append('_token', token);
      const r = await fetch('/api/fastmix/upload_media', {
        method: 'POST',
        headers: { 'X-Agri-Studio-Token': token },
        body: form,
      });
      const res = await r.json().catch(() => ({ success: false, error: `HTTP ${r.status}` }));
      if (!res.success) throw new Error(res.error || '上传失败');
      const mp = FAST_MIX_ROWS[rowIdx] && FAST_MIX_ROWS[rowIdx]._media_prompts;
      if (!mp) return;
      const key = kind === 'image' ? 'image_results' : 'video_results';
      if (!mp[key]) mp[key] = [];
      mp[key][promptIdx] = {
        type: kind,
        media_url: res.media.media_url || res.media.url || '',
        media_id: res.media.media_id || '',
        path: res.media.path || '',
        uploaded_at: new Date().toLocaleTimeString('zh-CN', { hour12: false }),
      };
      fastMixRenderRows();
      showToast(`✅ ${kind === 'image' ? '图片' : '视频'} ${promptIdx + 1} 已上传`, 'success');
    } catch (e) {
      showToast(`上传失败：${e.message || e}`, 'error');
      safeSetHTML(btn, originalHtml);
    }
  });
  input.click();
}

function fastMixUpdateRow(index, field, value) {
  if (FAST_MIX_ROWS[index]) FAST_MIX_ROWS[index][field] = value;
  try { fastMixRenderTaskPreview(); } catch (_) {}
}

function fastMixRemoveRow(index) {
  FAST_MIX_ROWS.splice(index, 1);
  fastMixRenderRows();
}

async function fastMixReplicateRow(index) {
  const row = FAST_MIX_ROWS[index];
  if (!row) return;
  const res = await api('matrix_replicate_viral_row', {row, count: 10});
  if (res.success) {
    FAST_MIX_ROWS.splice(index + 1, 0, ...(res.rows || []));
    fastMixRenderRows();
    showToast(`已复刻 ${res.rows?.length || 0} 条爆款变体`, 'success');
  } else {
    showToast(res.error || '爆款复刻失败', 'error');
  }
}

async function fastMixSelectExcel() {
  const res = await api('select_file_ui', {prompt: '请选择标题文案 Excel/CSV', file_types: ['xlsx', 'xlsm', 'csv']});
  if (!res.success) return;
  const parsed = await api('matrix_import_excel', {path: res.path});
  if (parsed.success) {
    FAST_MIX_ROWS = parsed.rows || [];
    fastMixRenderRows();
    showToast(`已导入 ${parsed.count} 条标题文案`, 'success');
  } else {
    showToast(parsed.error || 'Excel 导入失败', 'error');
  }
}

function fastMixSelectedAccountIds() {
  return [...document.querySelectorAll('#fastMixAccountChecks input:checked')].map(i => i.value);
}

function isWechatPlatform(platform) {
  if (!platform) return false;
  const p = String(platform).trim().toLowerCase();
  return ['wechat_channels', 'wechat', 'channels', 'weixin', 'wx', '视频号', '微信视频号', '微信', '微信1号', '视频号1号'].includes(p);
}
window.isWechatPlatform = isWechatPlatform;

function fastMixGetBoundAccountsForItem(item, accountMap = null) {
  const all = _fastMixGetBoundAccountsForItemAll(item, accountMap);
  // 部分平台待发布：只保留还没发的账号（已定时/已发布的账号不再参与一键发布）
  if (item && item.is_partial_pending && Array.isArray(item.pending_account_ids) && item.pending_account_ids.length) {
    const want = new Set(item.pending_account_ids.map(String));
    return all.filter(a => want.has(String(a.id)));
  }
  return all;
}

function _fastMixGetBoundAccountsForItemAll(item, accountMap = null) {
  if (!item) return [];
  const map = accountMap || new Map((MATRIX_STATE.accounts || []).map(a => [String(a.id), a]));

  // 若 item 已显式声明 bound_accounts，直接标准化返回
  if (Array.isArray(item.bound_accounts) && item.bound_accounts.length > 0) {
    return item.bound_accounts.map(a => {
      const isW = isWechatPlatform(a.platform || a.id);
      return {
        id: a.id,
        name: a.name || (isW ? '芋灵辉.农业信息咨询中心' : '芋灵辉·农业信息咨询中心'),
        platform: isW ? 'wechat' : 'douyin',
        publish_time: a.publish_time || item.publish_time || '',
        status: a.status || item.status || '',
        slot: a.slot || '1',
        label: a.label || (isW ? '视频号1号' : '抖音1号'),
      };
    });
  }

  const relTasks = (Array.isArray(item.related_tasks) && item.related_tasks.length)
    ? item.related_tasks
    : ((Array.isArray(item.tasks) && item.tasks.length)
      ? item.tasks
      : (Array.isArray(MATRIX_STATE?.tasks) ? MATRIX_STATE.tasks.filter(t => t && !t.deleted && (
          (item.video_path && t.video_path && (t.video_path === item.video_path || item.video_path.endsWith(t.video_path) || t.video_path.endsWith(item.video_path)))
          || (item.title && t.title && t.title === item.title)
        )) : []));

  const accounts = [];
  const seen = new Set();

  relTasks.forEach(t => {
    const accId = String(t.account_id || '').trim();
    if (!accId) return;
    const accObj = map ? map.get(accId) : null;
    const isW = isWechatPlatform(t.platform || accObj?.platform || accId);
    const plat = isW ? 'wechat' : 'douyin';
    const accName = t.account_name || accObj?.nickname || accObj?.name || (isW ? '芋灵辉.农业信息咨询中心' : '芋灵辉·农业信息咨询中心');
    const key = accId;
    if (!seen.has(key)) {
      seen.add(key);
      accounts.push({
        id: accId,
        name: accName,
        platform: plat,
        publish_time: t.publish_time || '',
        status: t.status || '',
        slot: t.slot || '1',
      });
    }
  });

  const boundId = String(item.target_account_id || '').trim();
  const boundName = item.target_account_name || '';
  if (boundId && !seen.has(boundId)) {
    const accObj = map ? map.get(boundId) : null;
    const isW = isWechatPlatform(accObj?.platform || boundId);
    seen.add(boundId);
    accounts.push({
      id: boundId,
      name: boundName || accObj?.nickname || accObj?.name || (isW ? '芋灵辉.农业信息咨询中心' : '芋灵辉·农业信息咨询中心'),
      platform: isW ? 'wechat' : 'douyin',
      publish_time: item.publish_time || '',
      status: item.status || '',
      slot: '1',
    });
  }

  const boundWxId = String(item.target_wechat_account_id || '').trim();
  const boundWxName = item.target_wechat_account_name || '';
  if (boundWxId && !seen.has(boundWxId)) {
    seen.add(boundWxId);
    accounts.push({
      id: boundWxId,
      name: boundWxName || '芋灵辉.农业信息咨询中心',
      platform: 'wechat',
      publish_time: item.publish_time || '',
      status: item.status || '',
      slot: '1',
    });
  }

  // 路径A成片兜底：若仅有一种账号，默认补齐抖音1号与视频号1号双端绑定
  const isRealShotItem = Boolean(
    item.ylh_id ||
    (item.video_path && String(item.video_path).includes('YLH')) ||
    (item.title && /桑园|蚕棚|亩|地块|一鱼四吃/.test(item.title))
  );
  if (isRealShotItem) {
    const hasDouyin = accounts.some(a => a.platform === 'douyin');
    const hasWechat = accounts.some(a => a.platform === 'wechat');
    if (!hasDouyin) {
      accounts.unshift({
        id: 'dy_yulinghui_center',
        name: '芋灵辉·农业信息咨询中心',
        platform: 'douyin',
        slot: '1',
        label: '抖音1号',
        publish_time: item.publish_time || '',
      });
    }
    if (!hasWechat) {
      accounts.push({
        id: 'wx_yulinghui_center',
        name: '芋灵辉.农业信息咨询中心',
        platform: 'wechat',
        slot: '1',
        label: '视频号1号',
        publish_time: item.publish_time || '',
      });
    }
  }

  return accounts;
}

function fastMixPublishAccountIdsForItem(item, selectedAccountIds = null) {
  const boundAccounts = fastMixGetBoundAccountsForItem(item);
  const boundIds = [];
  const seen = new Set();
  boundAccounts.forEach(a => {
    const aid = String(a.id || '').trim();
    if (aid && !seen.has(aid)) {
      seen.add(aid);
      boundIds.push(aid);
    }
  });
  if (boundIds.length > 0) return boundIds;
  if (item && item.is_partial_pending) return (item.pending_account_ids || []).map(String).filter(Boolean);
  const boundAccountId = String(item?.target_account_id || '').trim();
  if (boundAccountId) return [boundAccountId];
  return Array.isArray(selectedAccountIds) ? selectedAccountIds.filter(Boolean) : fastMixSelectedAccountIds();
}

function fastMixPublishTimeValue() {
  const raw = document.getElementById('fastMixPublishTime')?.value;
  if (!raw) return '';
  return raw.replace('T', ' ') + ':00';
}

function getSubtitleStyle() {
  return {
    font_size: parseInt(document.getElementById('subFontSize')?.value) || 42,
    font_color: document.getElementById('subFontColor')?.value || 'white',
    bg_color: document.getElementById('subBgColor')?.value || 'black',
    bg_opacity: parseInt(document.getElementById('subBgOpacity')?.value) || 130,
    position_y: parseInt(document.getElementById('subPositionY')?.value) || 1344,
    line_limit: parseInt(document.getElementById('subLineLimit')?.value) || 18,
    // v10.20: 播放态 3 个 Y 内嵌到当前预设
    playback_title_y: parseInt(document.getElementById('playbackTitleY')?.value) || 300,
    playback_video_title_y: parseInt(document.getElementById('playbackVideoTitleY')?.value) || 400,
    playback_subtitle_y: parseInt(document.getElementById('playbackSubtitleY')?.value) || 485,
  };
}

function getPlaybackTopStylePatch(key = FAST_MIX_SUBTITLE_KEY) {
  const color = (id, fallback) => document.getElementById(id)?.value || fallback;
  const num = (id, fallback) => {
    const n = parseInt(document.getElementById(id)?.value);
    return Number.isFinite(n) ? n : fallback;
  };
  const checked = (id) => !!document.getElementById(id)?.checked;
  const isMultitheme = ['policy', 'experience', 'technique', 'market'].includes(key);

  const top1Color = color('playbackTop1Color', isMultitheme ? '#ffffff' : '#ffffff');
  const top1Size = num('playbackTop1Size', isMultitheme ? 38 : 54);
  const top1Bold = checked('playbackTop1Bold');

  const top2Color = color('playbackTop2Color', isMultitheme ? '#0d2b4e' : '#ffffff');
  const top2Size = num('playbackTop2Size', isMultitheme ? 58 : 60);
  const top2Bold = checked('playbackTop2Bold');

  const rawTop3Size = document.getElementById('playbackTop3Size')?.value;
  const top3Size = (rawTop3Size !== '' && rawTop3Size !== null && rawTop3Size !== undefined) ? Number(rawTop3Size) : (isMultitheme ? 32 : 36);
  const top3Color = color('playbackTop3Color', isMultitheme ? '#c62828' : '#22c55e');
  const top3Bold = checked('playbackTop3Bold');

  // 全量同步多主题与通用播放态参数，确保修改立即100%生效
  const patch = {
    playback_fixed_title_color: top1Color,
    playback_fixed_title_size: top1Size,
    playback_fixed_title_bold: top1Bold,
    playback_video_title_color: top2Color,
    playback_video_title_size: top2Size,
    playback_video_title_bold: top2Bold,
    playback_subtitle_color: top3Color,
    playback_subtitle_size: isNaN(top3Size) ? (isMultitheme ? 32 : 36) : top3Size,
    playback_subtitle_bold: top3Bold,

    policy_tag_color: top1Color,
    policy_tag_size: top1Size,
    policy_tag_bold: top1Bold,
    policy_main_title_color: top2Color,
    policy_main_title_size: top2Size,
    policy_main_title_bold: top2Bold,
    policy_key_point_color: top3Color,
    policy_key_point_size: isNaN(top3Size) ? 32 : top3Size,
    policy_key_point_bold: top3Bold,
  };

  for (const ct of ['policy', 'experience', 'technique', 'market']) {
    patch[`${ct}_tag_color`] = top1Color;
    patch[`${ct}_tag_size`] = top1Size;
    patch[`${ct}_tag_bold`] = top1Bold;
    patch[`${ct}_main_title_color`] = top2Color;
    patch[`${ct}_main_title_size`] = top2Size;
    patch[`${ct}_main_title_bold`] = top2Bold;
    patch[`${ct}_key_point_color`] = top3Color;
    patch[`${ct}_key_point_size`] = isNaN(top3Size) ? 32 : top3Size;
    patch[`${ct}_key_point_bold`] = top3Bold;
  }
  return patch;
}

function applyPlaybackTopStyleToInputs(key, cfg = FAST_MIX_COVER_CFG || {}) {
  const setVal = (id, v) => { const el = document.getElementById(id); if (el && v !== undefined && v !== null && v !== '') el.value = v; };
  const setChecked = (id, v) => { const el = document.getElementById(id); if (el) el.checked = !!v; };
  const setText = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };
  const isMultitheme = ['policy', 'experience', 'technique', 'market'].includes(key);
  if (isMultitheme) {
    setText('playbackTop1StyleLabel', '胶囊标签 色/号/粗');
    setText('playbackTop2StyleLabel', '主标题卡片 色/号/粗');
    setText('playbackTop3StyleLabel', '结论章印 色/号/粗');
    setVal('playbackTop1Color', cfg[`${key}_tag_color`] || cfg.policy_tag_color || '#ffffff');
    setVal('playbackTop1Size', cfg[`${key}_tag_size`] || cfg.policy_tag_size || 38);
    setChecked('playbackTop1Bold', (cfg[`${key}_tag_bold`] !== undefined ? cfg[`${key}_tag_bold`] : cfg.policy_tag_bold) !== false);
    setVal('playbackTop2Color', cfg[`${key}_main_title_color`] || cfg.policy_main_title_color || '#0d2b4e');
    setVal('playbackTop2Size', cfg[`${key}_main_title_size`] || cfg.policy_main_title_size || 58);
    setChecked('playbackTop2Bold', (cfg[`${key}_main_title_bold`] !== undefined ? cfg[`${key}_main_title_bold`] : cfg.policy_main_title_bold) !== false);
    setVal('playbackTop3Color', cfg[`${key}_key_point_color`] || cfg.policy_key_point_color || '#c62828');
    setVal('playbackTop3Size', cfg[`${key}_key_point_size`] || cfg.policy_key_point_size || 32);
    setChecked('playbackTop3Bold', (cfg[`${key}_key_point_bold`] !== undefined ? cfg[`${key}_key_point_bold`] : cfg.policy_key_point_bold) !== false);
  } else {
    setText('playbackTop1StyleLabel', '播放主标题 色/号/粗');
    setText('playbackTop2StyleLabel', '播放视频标题 色/号/粗');
    setText('playbackTop3StyleLabel', '播放副标题 色/号/粗');
    setVal('playbackTop1Color', cfg.playback_fixed_title_color || cfg.cover_fixed_title_color || '#ffffff');
    setVal('playbackTop1Size', cfg.playback_fixed_title_size || cfg.cover_fixed_title_size || 54);
    setChecked('playbackTop1Bold', cfg.playback_fixed_title_bold || false);
    setVal('playbackTop2Color', cfg.playback_video_title_color || cfg.cover_title_color || '#ffffff');
    setVal('playbackTop2Size', cfg.playback_video_title_size || cfg.cover_title_size || 58);
    setChecked('playbackTop2Bold', cfg.playback_video_title_bold || false);
    setVal('playbackTop3Color', cfg.playback_subtitle_color || cfg.cover_subtitle_color || '#22c55e');
    setVal('playbackTop3Size', cfg.playback_subtitle_size || cfg.cover_subtitle_size || 32);
    setChecked('playbackTop3Bold', cfg.playback_subtitle_bold || false);
  }
}

function updateSubtitlePreview() {
  const style = getSubtitleStyle();
  FAST_MIX_SUBTITLE_STYLE = style;
  const previewText = document.getElementById('subPreviewText');
  const previewOverlay = document.getElementById('subPreviewOverlay');
  if (!previewText || !previewOverlay) return;

  const previewBox = document.getElementById('subtitlePreviewBox');
  if (previewBox) {
    if (FAST_MIX_SUBTITLE_KEY === 'policy') {
      previewBox.style.background = 'linear-gradient(180deg, #0d2b4e 0%, #061a30 100%)';
    } else if (FAST_MIX_SUBTITLE_KEY === 'technique') {
      previewBox.style.background = 'linear-gradient(180deg, #092e1b 0%, #103d24 100%)';
    } else if (FAST_MIX_SUBTITLE_KEY === 'market') {
      previewBox.style.background = 'linear-gradient(180deg, #1e1b4b 0%, #172554 100%)';
    } else if (FAST_MIX_SUBTITLE_KEY === 'experience') {
      previewBox.style.background = 'linear-gradient(180deg, #291807 0%, #3e200c 100%)';
    } else {
      previewBox.style.background = 'linear-gradient(180deg, #0c2d1c 0%, #195032 100%)';
    }

    // 绑定 ResizeObserver 确保手机卡片在响应式伸缩时实时动态等比缩放
    if (window.ResizeObserver && !previewBox.__hasResizeObserver) {
      previewBox.__hasResizeObserver = true;
      try {
        const ro = new ResizeObserver(() => {
          if (previewBox.clientWidth > 50) updateSubtitlePreview();
        });
        ro.observe(previewBox);
      } catch (e) {}
    }
  }

  // 动态计算 1080×1920 真实视频画布到当前预览框的等比缩放系数
  const boxWidth = previewBox?.clientWidth || 376;
  const scale = (boxWidth > 50 ? boxWidth : 376) / 1080;

  // 1. 字幕文本样式等比更新（真实成片 1080p 下字号 36~56px，内边距 28px/14px，圆角 18px）
  previewText.style.fontSize = Math.max(10, Math.round(style.font_size * scale)) + 'px';
  previewText.style.color = style.font_color;
  previewText.style.padding = `${Math.round(14 * scale)}px ${Math.round(28 * scale)}px`;
  previewText.style.borderRadius = `${Math.round(18 * scale)}px`;

  // Update background
  const bgColor = style.bg_color;
  const bgOpacity = style.bg_opacity;
  if (bgColor === 'transparent') {
    previewText.style.background = 'transparent';
  } else {
    // Parse hex or named color
    let r = 0, g = 0, b = 0;
    if (bgColor.startsWith('#')) {
      const h = bgColor.replace('#', '');
      r = parseInt(h.substring(0, 2), 16);
      g = parseInt(h.substring(2, 4), 16);
      b = parseInt(h.substring(4, 6), 16);
    } else if (bgColor === 'white') {
      r = 255; g = 255; b = 255;
    }
    const a = bgOpacity / 255;
    previewText.style.background = `rgba(${r},${g},${b},${a.toFixed(2)})`;
  }

  // 真实成片高亮字幕预览（数字/面积等关键词金黄色高亮，所见即所得）
  const isYellowFont = String(style.font_color || '').toLowerCase().includes('ffff00') || String(style.font_color || '').toLowerCase().includes('yellow');
  const highlightColor = isYellowFont ? '#ffffff' : '#ffde32';
  previewText.innerHTML = `余杭核心板块，<span style="color:${highlightColor};font-weight:bold">300亩良田</span>平整连片！`;

  // 2. 字幕位置对齐（后端 api_video.py 中 sub_position_y 为胶囊垂直中心线，以 top + translateY(-50%) 精准对齐）
  const posPct = ((style.position_y / 1920) * 100).toFixed(2);
  previewOverlay.style.top = posPct + '%';
  previewOverlay.style.bottom = 'auto';
  previewOverlay.style.transform = 'translateY(-50%)';
  const label = document.getElementById('subPreviewYLabel');
  if (label) label.textContent = style.position_y;

  // 3. 顶部三件套预览位置 + 文本内容跟随当前预设
  // - poster/plain 走通用 3 个 Y（playback_*_y）+ 通用占位文本
  // - 多主题 (policy/technique/market/experience) 走卡片式三件套（胶囊 + 大字卡片 + 结论章印）
  const isMultitheme = ['policy', 'experience', 'technique', 'market'].includes(FAST_MIX_SUBTITLE_KEY);
  const cfg = FAST_MIX_COVER_CFG || {};
  let y1, y2, y3, t1, t2, t3;
  if (isMultitheme) {
    const curTheme = FAST_MIX_SUBTITLE_KEY;
    y1 = parseInt(cfg[`${curTheme}_tag_y`]) || parseInt(cfg.policy_tag_y) || parseInt(cfg.playback_title_y) || 246;
    y2 = parseInt(cfg[`${curTheme}_main_title_y`]) || parseInt(cfg.policy_main_title_y) || parseInt(cfg.playback_video_title_y) || 318;
    y3 = parseInt(cfg[`${curTheme}_key_point_y`]) || parseInt(cfg.policy_key_point_y) || parseInt(cfg.playback_subtitle_y) || 480;

    let defTag = '政策解读', defMain = '中央一号文件重点补贴扶持', defKp = '申报倒计时 · 抓紧立项';
    if (curTheme === 'technique') {
        defTag = '农技指南 · 实战指导';
        defMain = '大棚越冬管理三大关键期';
        defKp = '控水降湿 · 防病促长';
    } else if (curTheme === 'market') {
        defTag = '产地行情 · 实时快报';
        defMain = '优质农产品收购均价异动';
        defKp = '走货提速 · 抓紧出库';
    } else if (curTheme === 'experience') {
        defTag = '农业创业 · 真实避坑';
        defMain = '50万承包荒山搞种植\n算透真实账本再动手！';
        defKp = '账没算透 · 别掏老本';
    }
    t1 = String(cfg[`_${curTheme}_preview_tag`] || cfg[`${curTheme}_category_tag`] || cfg.policy_category_tag || defTag).trim();
    t2 = String(cfg[`_${curTheme}_preview_main_title`] || cfg[`${curTheme}_main_title`] || cfg.policy_main_title || cfg.cover_title || defMain).trim();
    t3 = String(cfg[`_${curTheme}_preview_key_point`] || cfg[`${curTheme}_key_point`] || cfg.policy_key_point || defKp).trim();
  } else {
    y1 = style.playback_title_y;
    y2 = style.playback_video_title_y;
    y3 = style.playback_subtitle_y;

    const coverType = (FAST_MIX_SUBTITLE_KEY && FAST_MIX_SUBTITLE_KEY !== 'plain') ? FAST_MIX_SUBTITLE_KEY : (document.getElementById('coverType')?.value || cfg.cover_type || 'poster');
    let defT1 = '视频主标题', defT2 = '封面视频标题', defT3 = '视频副标题';
    if (coverType === 'technique') {
        defT1 = '—— 农技实操指南 ——';
        defT2 = '大棚番茄灰霉病防治';
        defT3 = '看清叶背 · 莫乱配药';
    } else if (coverType === 'market') {
        defT1 = '—— 市场行情快报 ——';
        defT2 = '产地生猪收购价异动';
        defT3 = '走货迟缓 · 切忌盲目';
    } else if (coverType === 'experience') {
        defT1 = '—— 农业创业避坑 ——';
        defT2 = '回村搞种植血本无归？';
        defT3 = '账没算透 · 别掏老本';
    } else if (coverType === 'poster') {
        defT1 = '✦ 农业投资 · 血泪避坑 ✦';
        defT2 = '手里有50万想回农村包地?';
        defT3 = '账没算透 · 先别掏钱';
    }

    const domCoverFixedTitle = document.getElementById('coverFixedTitle')?.value?.trim();
    const domCoverTitle = document.getElementById('coverTitle')?.value?.trim();
    const domCoverSubtitle = document.getElementById('coverSubtitle')?.value?.trim();
    // 关键修复：t1 增加 || defT1 兜底保底，彻底解决“三个标题只显示两个”的问题！
    t1 = domCoverFixedTitle || String(cfg.cover_fixed_title || cfg.playback_fixed_title || '').trim() || defT1;
    t2 = domCoverTitle || String(cfg.cover_title || '').trim() || defT2;
    t3 = domCoverSubtitle || String(cfg.cover_subtitle || '').trim() || defT3;

    // 与后端 api_video.py 保持 100% 一致的防重叠计算规则
    const avoidOverlapWhenBelow = (currY, anchorY, gap) => (currY >= anchorY ? Math.max(currY, anchorY + gap) : currY);
    if (Number.isFinite(y1) && Number.isFinite(y2)) {
      y2 = avoidOverlapWhenBelow(y2, y1, 50);
    }
    if (Number.isFinite(y2) && Number.isFinite(y3)) {
      y3 = avoidOverlapWhenBelow(y3, y2, 45);
    }
  }

  const THEME_PALETTES = {
    policy: { main: '#0d2b4e', accent: '#d4a24c', highlight: '#c62828' },
    technique: { main: '#092e1b', accent: '#84cc16', highlight: '#059669' },
    market: { main: '#0b0f19', accent: '#f59e0b', highlight: '#ef4444' },
    experience: { main: '#181214', accent: '#facc15', highlight: '#e11d48' },
  };
  const curPal = isMultitheme ? (THEME_PALETTES[FAST_MIX_SUBTITLE_KEY] || THEME_PALETTES.policy) : null;

  const playbackPatch = getPlaybackTopStylePatch(FAST_MIX_SUBTITLE_KEY);
  const topMap = [
    ['playbackPreviewTitleContainer',      'playbackPreviewTitle',      y1, t1, 'tag'],
    ['playbackPreviewVideoTitleContainer', 'playbackPreviewVideoTitle', y2, t2, 'title'],
    ['playbackPreviewSubtitleContainer',   'playbackPreviewSubtitle',   y3, t3, 'seal'],
  ];

  topMap.forEach(([boxId, txtId, y, txt, role]) => {
    const box = document.getElementById(boxId);
    const el = document.getElementById(txtId);
    if (!txt) {
      if (box) box.style.display = 'none';
      if (el) el.style.display = 'none';
      return;
    }
    if (box && Number.isFinite(y)) {
      box.style.top = ((y / 1920) * 100).toFixed(2) + '%';
      box.style.left = '0';
      box.style.right = '0';
      box.style.display = 'flex';
      box.style.alignItems = 'flex-start';
      box.style.justifyContent = isMultitheme && role === 'seal' ? 'flex-end' : 'center';
      box.style.paddingRight = isMultitheme && role === 'seal' ? Math.round(180 * scale) + 'px' : '0';
      box.style.boxSizing = 'border-box';
    }
    if (el) {
      el.style.display = '';
      const shown = txt.length > (isMultitheme && role === 'title' ? 24 : 18) ? (txt.slice(0, isMultitheme && role === 'title' ? 24 : 18) + '…') : txt;
      el.textContent = shown;
      if (isMultitheme) {
        // 按真实 1080×1920 合成参数动态等比缩放
        // 主标题卡片真实宽 804px，章印真实右边缘对齐 900px（距右边界 180px）
        el.style.textShadow = 'none';
        el.style.transformOrigin = role === 'seal' ? 'center' : 'top center';
        if (role === 'tag') {
          el.style.fontSize = Math.max(9, Math.round((playbackPatch.policy_tag_size || 38) * scale)) + 'px';
          el.style.fontWeight = playbackPatch.policy_tag_bold ? '900' : '700';
          el.style.color = playbackPatch.policy_tag_color || '#ffffff';
          el.style.background = curPal.accent;
          el.style.border = '1px solid rgba(255,255,255,0.9)';
          el.style.borderRadius = `${Math.round(8 * scale)}px`;
          el.style.padding = `${Math.round(3 * scale)}px ${Math.round(12 * scale)}px`;
          el.style.whiteSpace = 'nowrap';
          el.style.maxWidth = '90%';
          el.style.lineHeight = '1.2';
          el.style.boxShadow = '0 2px 4px rgba(0,0,0,0.35)';
          el.style.transform = 'none';
        } else if (role === 'title') {
          el.style.width = `${Math.round(804 * scale)}px`;
          el.style.maxWidth = `${Math.round(804 * scale)}px`;
          el.style.boxSizing = 'border-box';
          el.style.fontSize = Math.max(12, Math.round((playbackPatch.policy_main_title_size || 58) * scale)) + 'px';
          el.style.fontWeight = playbackPatch.policy_main_title_bold ? '900' : '700';
          el.style.lineHeight = '1.25';
          el.style.color = playbackPatch.policy_main_title_color || curPal.main;
          el.style.background = 'rgba(255,250,235,0.96)';
          el.style.border = `2px solid ${curPal.accent}`;
          el.style.borderRadius = `${Math.round(16 * scale)}px`;
          el.style.padding = `${Math.round(8 * scale)}px ${Math.round(14 * scale)}px`;
          el.style.textAlign = 'center';
          el.style.whiteSpace = 'normal';
          el.style.boxShadow = '0 2px 6px rgba(0,0,0,0.35)';
          el.style.transform = 'none';
        } else {
          const keyPointSize = Number(playbackPatch.policy_key_point_size);
          if (Number.isFinite(keyPointSize) && keyPointSize <= 0) {
            el.style.display = 'none';
            if (box) box.style.display = 'none';
          } else {
            el.style.display = '';
            if (box) box.style.display = 'flex';
            el.style.fontSize = Math.max(9, Math.round((keyPointSize || 32) * scale)) + 'px';
            el.style.fontWeight = playbackPatch.policy_key_point_bold ? '900' : '700';
            el.style.color = '#fff';
            el.style.background = playbackPatch.policy_key_point_color || curPal.highlight;
            el.style.border = '1px solid #fff';
            el.style.borderRadius = `${Math.round(8 * scale)}px`;
            el.style.padding = `${Math.round(3 * scale)}px ${Math.round(10 * scale)}px`;
            el.style.whiteSpace = 'nowrap';
            el.style.width = 'auto';
            el.style.maxWidth = `${Math.round(650 * scale)}px`;
            el.style.boxSizing = 'border-box';
            el.style.lineHeight = '1.1';
            el.style.boxShadow = '0 2px 4px rgba(0,0,0,0.4)';
            el.style.transform = 'rotate(-6deg)';
          }
        }
      } else {
        // 通用/画报/农技/行情等经典短视频三件套
        el.style.textShadow = '0 1px 3px rgba(0,0,0,0.9)';
        el.style.background = 'rgba(0,0,0,0.35)';
        el.style.border = 'none';
        el.style.boxShadow = 'none';
        el.style.whiteSpace = 'nowrap';
        el.style.width = '';
        el.style.maxWidth = '94%';
        el.style.lineHeight = '1.2';
        el.style.transform = 'none';
        if (role === 'tag') {
          const fixedSize = Number(playbackPatch.playback_fixed_title_size);
          if (Number.isFinite(fixedSize) && fixedSize <= 0) {
            el.style.display = 'none';
            if (box) box.style.display = 'none';
          } else {
            el.style.display = '';
            if (box) box.style.display = 'flex';
            el.style.color = playbackPatch.playback_fixed_title_color || '#ffffff';
            el.style.fontSize = Math.max(10, Math.round((fixedSize || 54) * scale)) + 'px';
            el.style.fontWeight = playbackPatch.playback_fixed_title_bold ? '900' : '500';
            el.style.padding = `${Math.round(4 * scale)}px ${Math.round(12 * scale)}px`;
            el.style.borderRadius = `${Math.round(6 * scale)}px`;
          }
        } else if (role === 'title') {
          el.style.display = '';
          if (box) box.style.display = 'flex';
          el.style.color = playbackPatch.playback_video_title_color || '#ffffff';
          el.style.fontSize = Math.max(12, Math.round((playbackPatch.playback_video_title_size || 60) * scale)) + 'px';
          el.style.fontWeight = playbackPatch.playback_video_title_bold ? '900' : '500';
          el.style.padding = `${Math.round(4 * scale)}px ${Math.round(14 * scale)}px`;
          el.style.borderRadius = `${Math.round(6 * scale)}px`;
        } else {
          const subSize = Number(playbackPatch.playback_subtitle_size);
          if (Number.isFinite(subSize) && subSize <= 0) {
            el.style.display = 'none';
            if (box) box.style.display = 'none';
          } else {
            el.style.display = '';
            if (box) box.style.display = 'flex';
            el.style.color = playbackPatch.playback_subtitle_color || '#22c55e';
            el.style.fontSize = Math.max(9, Math.round((subSize || 36) * scale)) + 'px';
            el.style.fontWeight = playbackPatch.playback_subtitle_bold ? '900' : '500';
            el.style.padding = `${Math.round(3 * scale)}px ${Math.round(10 * scale)}px`;
            el.style.borderRadius = `${Math.round(6 * scale)}px`;
          }
        }
      }
    }
  });
}


async function loadSavedSubtitleStyle() {
  try {
    const res = await api('get_cover_outro_config');
    if (res.success && res.config) {
      const cfg = res.config;
      FAST_MIX_COVER_CFG = cfg;  // v10.21: 缓存供 policy 预览读取真实文本 + Y
      const bgmEl = document.getElementById('fastMixBgmDir');
      const defaultBgm = '/path/to/home/LivePortrait/materials/bgm';
      if (bgmEl && !bgmEl.value) bgmEl.value = cfg.fast_mix_bgm_dir || defaultBgm;
      const wmEnabledEl = document.getElementById('fastMixWatermarkEnabled');
      if (wmEnabledEl) wmEnabledEl.checked = !!cfg.watermark_enabled;
      const wmTextEl = document.getElementById('fastMixWatermarkText');
      if (wmTextEl) wmTextEl.value = cfg.watermark_text || '芋灵辉农业信息';
      const wmCountEl = document.getElementById('fastMixWatermarkCount');
      if (wmCountEl) wmCountEl.value = String(cfg.watermark_count || 12);
      const wmOpacityEl = document.getElementById('fastMixWatermarkOpacity');
      if (wmOpacityEl) wmOpacityEl.value = String(cfg.watermark_opacity || 58);
      const wmLayoutEl = document.getElementById('fastMixWatermarkLayout');
      if (wmLayoutEl) wmLayoutEl.value = cfg.watermark_layout || 'diagonal_grid';
      // v10.19: 优先读取 presets；旧数据(仅 subtitle_style) 迁移一次
      const presets = cfg.subtitle_style_presets || {};
      const fallback = cfg.subtitle_style || {};
      FAST_MIX_SUBTITLE_PRESETS = {
        poster: { ...(presets.poster || fallback) },
        policy: { ...(presets.policy || fallback) },
        technique: { ...(presets.technique || fallback) },
        market: { ...(presets.market || fallback) },
        experience: { ...(presets.experience || fallback) },
        plain:  { ...(presets.plain  || fallback) },
      };
      FAST_MIX_SUBTITLE_SELECTED = cfg.subtitle_style_selected || 'auto';
      const selEl = document.getElementById('subtitleStyleSelected');
      if (selEl) selEl.value = FAST_MIX_SUBTITLE_SELECTED;
      // 默认编辑第一个 preset
      if (!FAST_MIX_SUBTITLE_KEY) FAST_MIX_SUBTITLE_KEY = 'poster';
      applySubtitlePresetToInputs(FAST_MIX_SUBTITLE_KEY);
      highlightSubtitlePresetTab(FAST_MIX_SUBTITLE_KEY);
      // 保留旧 FAST_MIX_SUBTITLE_STYLE 兜底给发送请求
      FAST_MIX_SUBTITLE_STYLE = FAST_MIX_SUBTITLE_PRESETS[FAST_MIX_SUBTITLE_KEY];
      // v10.20: 回填政策高级参数
      applyPolicyAdvancedToInputs(cfg);
      updateSubtitlePreview();
      updateWatermarkPreview();
    }
  } catch (e) {
    console.error('加载字幕样式失败：', e);
  }
}

function applySubtitlePresetToInputs(key) {
  const style = FAST_MIX_SUBTITLE_PRESETS[key] || {};
  const cfg = FAST_MIX_COVER_CFG || {};
  const elVal = (id, val) => { const dom = document.getElementById(id); if (dom && val !== undefined && val !== null) dom.value = val; };
  elVal('subFontSize',   style.font_size);
  elVal('subFontColor',  style.font_color);
  elVal('subBgColor',    style.bg_color);
  elVal('subBgOpacity',  style.bg_opacity);
  elVal('subPositionY',  style.position_y);
  elVal('subLineLimit',  style.line_limit);
  // v10.33: 多主题 (policy / experience / technique / market) 预设时 3 个 Y 映射到胶囊/主标题/章印
  //         poster/plain 走通用 playback_*_y
  const isMultitheme = ['policy', 'experience', 'technique', 'market'].includes(key);
  if (isMultitheme) {
    elVal('playbackTitleY',      cfg[`${key}_tag_y`] ?? cfg.policy_tag_y ?? cfg.playback_title_y ?? 246);
    elVal('playbackVideoTitleY', cfg[`${key}_main_title_y`] ?? cfg.policy_main_title_y ?? cfg.playback_video_title_y ?? 318);
    elVal('playbackSubtitleY',   cfg[`${key}_key_point_y`] ?? cfg.policy_key_point_y ?? cfg.playback_subtitle_y ?? 480);
  } else {
    elVal('playbackTitleY',       style.playback_title_y       ?? cfg.playback_title_y ?? 246);
    elVal('playbackVideoTitleY',  style.playback_video_title_y ?? cfg.playback_video_title_y ?? 318);
    elVal('playbackSubtitleY',    style.playback_subtitle_y    ?? cfg.playback_subtitle_y ?? 480);
  }
  applyPlaybackTopStyleToInputs(key, cfg);
  // 动态换 label + hint，让辉哥一眼看出当前 3 个 Y 控制的是谁
  const setText = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };
  if (isMultitheme) {
    const themeNameMap = { policy: '政策解读', experience: '真实避坑', technique: '农技实操', market: '行情快报' };
    setText('playbackYHint', `${themeNameMap[key] || key}预设 → 胶囊/主标题/章印`);
    setText('playbackTitleYLabel', '胶囊标签 Y');
    setText('playbackVideoTitleYLabel', '主标题卡片 Y');
    setText('playbackSubtitleYLabel', '结论章印 Y');
  } else {
    setText('playbackYHint', '通用三件套 (poster/plain)');
    setText('playbackTitleYLabel', '播放主标题 Y');
    setText('playbackVideoTitleYLabel', '播放视频标题 Y');
    setText('playbackSubtitleYLabel', '播放副标题 Y');
  }
  // v10.19.x: policyAdvancedBlock 已搬到「政策封面文案」块内独立展示，不再依赖字幕预设 tab 切换
  const polBlock = document.getElementById('policyAdvancedBlock');
  if (polBlock) polBlock.style.display = '';
}
function highlightSubtitlePresetTab(key) {
  const wrap = document.getElementById('subtitlePresetTabs');
  if (!wrap) return;
  wrap.querySelectorAll('[data-sub-preset]').forEach(btn => {
    const active = btn.getAttribute('data-sub-preset') === key;
    btn.classList.toggle('btn-primary', active);
    btn.classList.toggle('btn-secondary', !active);
  });
}

function switchSubtitlePreset(key) {
  if (!['poster', 'policy', 'technique', 'market', 'experience', 'plain'].includes(key)) return;
  // 保存当前编辑区到旧 key
  if (FAST_MIX_SUBTITLE_KEY) {
    FAST_MIX_SUBTITLE_PRESETS[FAST_MIX_SUBTITLE_KEY] = getSubtitleStyle();
  }
  FAST_MIX_SUBTITLE_KEY = key;
  // v10.33: 切换多主题时主动重新拉一次 config，读取最新保存的坐标与字号
  const applyNow = () => {
    applySubtitlePresetToInputs(key);
    highlightSubtitlePresetTab(key);
    FAST_MIX_SUBTITLE_STYLE = FAST_MIX_SUBTITLE_PRESETS[key];
    updateSubtitlePreview();
  };
  if (['policy', 'experience', 'technique', 'market'].includes(key)) {
    api('get_cover_outro_config').then(res => {
      if (res && res.success && res.config) FAST_MIX_COVER_CFG = res.config;
      applyNow();
    }).catch(() => applyNow());
  } else {
    applyNow();
  }
}

function applyPolicyAdvancedToInputs(cfg) {
  const set = (id, v) => { const el = document.getElementById(id); if (el && v !== undefined && v !== null && v !== '') el.value = v; };
  set('policyTagColor', cfg.policy_tag_color);
  set('policyTagSize', cfg.policy_tag_size);
  set('policyTagY', cfg.policy_tag_y);
  set('policyMainTitleColor', cfg.policy_main_title_color);
  set('policyMainTitleSize', cfg.policy_main_title_size);
  set('policyMainTitleY', cfg.policy_main_title_y);
  set('policyKeyPointColor', cfg.policy_key_point_color);
  set('policyKeyPointSize', cfg.policy_key_point_size);
  set('policyKeyPointY', cfg.policy_key_point_y);
  set('policyThemeMain', cfg.policy_theme_main);
  set('policyThemeAccent', cfg.policy_theme_accent);
  set('policyThemeHighlight', cfg.policy_theme_highlight);
}
async function savePolicyAdvanced() {
  // v10.21: 只 patch 实际填了值的字段，避免 undefined 触发默认值兜底把用户改动踩掉
  const getInt = (id) => {
    const v = document.getElementById(id)?.value;
    const n = parseInt(v);
    return Number.isFinite(n) ? n : undefined;
  };
  const getStr = (id) => {
    const v = document.getElementById(id)?.value;
    return (v !== undefined && v !== null && v !== '') ? v : undefined;
  };
  const patch = {};
  const setIf = (k, v) => { if (v !== undefined) patch[k] = v; };
  setIf('policy_tag_color', getStr('policyTagColor'));
  setIf('policy_tag_size', getInt('policyTagSize'));
  setIf('policy_tag_y', getInt('policyTagY'));
  setIf('policy_main_title_color', getStr('policyMainTitleColor'));
  setIf('policy_main_title_size', getInt('policyMainTitleSize'));
  setIf('policy_main_title_y', getInt('policyMainTitleY'));
  setIf('policy_key_point_color', getStr('policyKeyPointColor'));
  setIf('policy_key_point_size', getInt('policyKeyPointSize'));
  setIf('policy_key_point_y', getInt('policyKeyPointY'));
  setIf('policy_theme_main', getStr('policyThemeMain'));
  setIf('policy_theme_accent', getStr('policyThemeAccent'));
  setIf('policy_theme_highlight', getStr('policyThemeHighlight'));
  if (Object.keys(patch).length === 0) return;
  try {
    const res = await api('get_cover_outro_config');
    if (res.success && res.config) {
      const config = res.config;
      Object.assign(config, patch);
      delete config._policy_preview_tag;
      delete config._policy_preview_main_title;
      delete config._policy_preview_key_point;
      await api('save_cover_outro_config', { config });
    }
  } catch (e) {
    console.error('政策高级参数保存失败:', e);
  }
}

async function saveSubtitleSelected() {
  const sel = document.getElementById('subtitleStyleSelected')?.value || 'auto';
  FAST_MIX_SUBTITLE_SELECTED = sel;
  try {
    const res = await api('get_cover_outro_config');
    if (res.success && res.config) {
      const config = res.config;
      config.subtitle_style_selected = sel;
      await api('save_cover_outro_config', { config });
      if (typeof showToast === 'function') showToast('合成时字幕样式选择已保存', 'success');
    }
  } catch (e) {
    if (typeof showToast === 'function') showToast('保存失败：' + e.message, 'error');
  }
}

async function saveSubtitleStyle(showToastMsg = false) {
  const key = FAST_MIX_SUBTITLE_KEY || 'poster';
  FAST_MIX_SUBTITLE_PRESETS[key] = getSubtitleStyle();
  FAST_MIX_SUBTITLE_STYLE = FAST_MIX_SUBTITLE_PRESETS[key];
  // v10.32：改用 patch 语义。后端 save_cover_outro_config 内部走 existing.update(config)，
  // 因此只把这次要改的 subtitle_* / playback_* / policy_* 三个域发过去即可，
  // 不再 GET→合并→SAVE，彻底消除与 saveCoverOutroConfig 的读写夹层竞态。
  const patch = {
    subtitle_style_presets: FAST_MIX_SUBTITLE_PRESETS,
    subtitle_style: FAST_MIX_SUBTITLE_PRESETS[key],
  };
  // playback_top_* 顶部小标签样式补丁（跟着当前预设走）
  try {
    Object.assign(patch, getPlaybackTopStylePatch(key));
  } catch (_) {}
  // 始终保存通用 3 个 Y 坐标，打通 8899 界面调整
  const y1 = parseInt(document.getElementById('playbackTitleY')?.value);
  const y2 = parseInt(document.getElementById('playbackVideoTitleY')?.value);
  const y3 = parseInt(document.getElementById('playbackSubtitleY')?.value);
  if (Number.isFinite(y1)) patch.playback_title_y = y1;
  if (Number.isFinite(y2)) patch.playback_video_title_y = y2;
  if (Number.isFinite(y3)) patch.playback_subtitle_y = y3;

  // 多主题 (policy / experience / technique / market) 预设时把 3 个 Y 也写入专属键与 policy 兜底键
  const isMultithemeKey = ['policy', 'experience', 'technique', 'market'].includes(key);
  if (isMultithemeKey) {
    if (Number.isFinite(y1)) {
      patch[`${key}_tag_y`] = y1;
      patch.policy_tag_y = y1;
    }
    if (Number.isFinite(y2)) {
      patch[`${key}_main_title_y`] = y2;
      patch.policy_main_title_y = y2;
    }
    if (Number.isFinite(y3)) {
      patch[`${key}_key_point_y`] = y3;
      patch.policy_key_point_y = y3;
    }
  }
  // 同步内存缓存
  if (FAST_MIX_COVER_CFG) Object.assign(FAST_MIX_COVER_CFG, patch);

  try {
    const saveRes = await api('save_cover_outro_config', { config: patch });
    if (saveRes && saveRes.success) {
      if (showToastMsg) showToast(`已保存「${key}」预设`, 'success');
    } else {
      if (showToastMsg) showToast('保存字幕样式失败', 'error');
    }
  } catch (e) {
    if (showToastMsg) showToast('保存字幕样式失败：' + (e.message || e), 'error');
  }
  updateSubtitlePreview();
}

function updateSubtitlePreviewAndSave() {
  updateSubtitlePreview();
  // v10.33 fix: 多主题 Y 坐标全量镜像与保存
  const isMulti = ['policy', 'experience', 'technique', 'market'].includes(FAST_MIX_SUBTITLE_KEY);
  if (isMulti) {
    const y1 = parseInt(document.getElementById('playbackTitleY')?.value);
    const y2 = parseInt(document.getElementById('playbackVideoTitleY')?.value);
    const y3 = parseInt(document.getElementById('playbackSubtitleY')?.value);
    const mirror = (id, v) => { const el = document.getElementById(id); if (el && Number.isFinite(v)) el.value = v; };
    mirror('policyTagY', y1);
    mirror('policyMainTitleY', y2);
    mirror('policyKeyPointY', y3);
  }
  saveSubtitleStyle(false);
}


async function resetSubtitleStyle() {
  FAST_MIX_SUBTITLE_STYLE = {
    font_size: 42,
    font_color: 'white',
    bg_color: 'black',
    bg_opacity: 130,
    position_y: 1344, // 30% from bottom (1920 - 576 = 1344)
    line_limit: 18
  };
  const el = (id, val) => { const e = document.getElementById(id); if (e) e.value = val; };
  el('subFontSize', '42');
  el('subFontColor', 'white');
  el('subBgColor', 'black');
  el('subBgOpacity', '130');
  el('subPositionY', '1344');
  el('subLineLimit', '18');
  
  try {
    const res = await api('get_cover_outro_config');
    if (res.success && res.config) {
      const config = res.config;
      config.subtitle_style = FAST_MIX_SUBTITLE_STYLE;
      await api('save_cover_outro_config', { config: config });
    }
  } catch (e) {
    console.error('重置字幕样式配置失败：', e);
  }
  
  updateSubtitlePreview();
  showToast('字幕样式已重置为默认值并保存', 'info');
}

function normalizeFastMixRowsForGenerate() {
  return (FAST_MIX_ROWS || []).map((row) => {
    const title = String(row?.title || '').trim();
    const copywriting = String(row?.copywriting || '').trim();
    const topic = dailyVideoFormatTopics(row?.topic || '');
    const materialTag = String(row?.material_tag || '').trim();
    if (!title && !copywriting && !materialTag) return null;
    const coverNum = row?.cover_number || row?.raw?.cover_number || row?.raw?.resource_id || '';
    const rawObj = row?.raw && typeof row.raw === 'object'
      ? JSON.parse(JSON.stringify(row.raw))
      : {};
    if (coverNum && !rawObj.cover_number) rawObj.cover_number = coverNum;
    if (coverNum && !rawObj.resource_id) rawObj.resource_id = coverNum;
    return {
      title,
      copywriting,
      topic,
      material_tag: materialTag,
      cover_number: coverNum,
      raw: rawObj,
    };
  }).filter(Boolean);
}

function validateFastMixBeforeGenerate() {
  const errors = [];
  const warnings = [];
  const rows = normalizeFastMixRowsForGenerate();
  const schedule = !!document.getElementById('fastMixScheduleToggle')?.checked;
  const accountIds = fastMixSelectedAccountIds();
  const publishTime = fastMixPublishTimeValue();
  const materials = (MATRIX_STATE.materials?.items || []).filter(i => i && i.selected !== false);
  const allRowsStrictlyBound = rows.length > 0 && rows.every(row => (
    row?.raw?.material_source === 'asr_grok_scene_bound'
      && Array.isArray(row.raw.material_paths)
      && row.raw.material_paths.length > 0
      && Array.isArray(row.raw.material_slots)
      && row.raw.material_slots.length === row.raw.material_paths.length
  ));
  const validRows = [];

  if (!rows.length) {
    errors.push('请至少填写一条有效标题或文案；空行会在生成前自动清洗。');
  }
  if (!materials.length && !allRowsStrictlyBound) {
    errors.push('请先在“文案与素材配置”中选择素材目录并完成扫描。');
  }

  rows.forEach((row, idx) => {
    if (!row.title) {
      errors.push(`第 ${idx + 1} 行标题不能为空。`);
      return;
    }
    if (!row.copywriting || row.copywriting.length < 6) {
      errors.push(`第 ${idx + 1} 行文案过短，请补充可用于配音/字幕的正文。`);
      return;
    }
    if (row.material_tag) {
      const hasMatched = materials.some(i => String(i.tag || '').includes(row.material_tag) || String(i.path || '').includes(row.material_tag));
      if (!hasMatched) {
        errors.push(`第 ${idx + 1} 行素材分组「${row.material_tag}」没有匹配素材。`);
        return;
      }
    }
    validRows.push(row);
  });

  if (!FAST_MIX_TEMPLATE || !(MATRIX_STATE.templates || {})[FAST_MIX_TEMPLATE]) {
    warnings.push('当前模板不存在，将由后端回退到默认 AI 极速混剪模板');
  }
  if (!FAST_MIX_VOICE_ROLE) {
    warnings.push('未选择口播音色，将由后端使用默认/静音兜底');
  }
  const defaultBgm = '/path/to/home/LivePortrait/materials/bgm';
  const bgmDir = document.getElementById('fastMixBgmDir')?.value.trim() || FAST_MIX_COVER_CFG.fast_mix_bgm_dir || defaultBgm;
  if (!bgmDir) warnings.push('未配置背景音乐目录，将仅使用配音或默认混音策略');

  if (schedule) {
    if (!accountIds.length) errors.push('已开启待发布任务创建，请至少选择一个发布账号。');
    if (publishTime) {
      const publishAt = new Date(publishTime.replace(' ', 'T'));
      if (Number.isNaN(publishAt.getTime())) {
        errors.push('计划发布时间格式无效。');
      }
    }
    warnings.push('生成完成后只创建待发布任务，必须人工点击浏览器发布。');
  }

  fastMixRenderPublishReadiness();
  if (validRows.length !== (FAST_MIX_ROWS || []).length) {
    FAST_MIX_ROWS = validRows;
    fastMixRenderRows();
  }
  return {
    ok: !errors.length && validRows.length > 0,
    errors,
    warnings,
    rows: validRows,
    schedule,
    accountIds,
    publishTime,
  };
}

async function fastMixGenerate() {
  if (FAST_MIX_IS_GENERATING) {
    return showToast('正在生成中，请勿重复点击', 'warning');
  }
  const status = document.getElementById('fastMixStatus');
  const btn = document.getElementById('fastMixGenerateBtn');
  const validation = validateFastMixBeforeGenerate();
  if (!validation.ok) {
    if (status) {
      status.style.display = 'block';
      status.className = 'status error';
      safeSetHTML(status, `<b>生成前检查未通过：</b><ul style="margin:6px 0 0 18px">${validation.errors.map(e => `<li>${escapeHtml(e)}</li>`).join('')}</ul>`);
    }
    showToast(validation.errors[0] || '请先补齐混剪配置', 'error');
    return;
  }
  const {rows, schedule, accountIds, publishTime, warnings} = validation;
  const defaultBgm = '/path/to/home/LivePortrait/materials/bgm';
  const bgmDir = document.getElementById('fastMixBgmDir')?.value.trim() || FAST_MIX_COVER_CFG.fast_mix_bgm_dir || defaultBgm;
  FAST_MIX_IS_GENERATING = true;
  if (btn) {
    btn.disabled = true;
    btn.dataset.originalText = btn.innerHTML;
    safeSetHTML(btn, '<span class="spinner"></span> 生成中，请勿重复点击...');
  }
  if (status) {
    status.style.display = 'block';
    status.className = warnings.length ? 'status warning' : 'status info';
    safeSetHTML(status, `${warnings.length ? `⚠️ ${warnings.map(escapeHtml).join('；')}<br>` : ''}<span class="spinner"></span> 正在生成视频、字幕、配音和背景音乐混音...`);
  }
  try {
    const res = await api('matrix_generate_fast_mix', {
      rows,
      template_id: FAST_MIX_TEMPLATE,
      bgm_dir: bgmDir,
      transition_style: document.getElementById('fastMixTransitionStyle')?.value || 'all',
      voice_role_id: FAST_MIX_VOICE_ROLE,
      schedule,
      account_ids: accountIds,
      publish_time: publishTime,
      subtitle_style: FAST_MIX_SUBTITLE_STYLE,
      subtitle_style_preset_key: FAST_MIX_SUBTITLE_SELECTED,
      subtitle_style_presets: FAST_MIX_SUBTITLE_PRESETS,
      async_job: true,
    });
    if (res.success && res.job_id) {
      if (status) {
        status.className = 'status info';
        safeSetHTML(status, `后台生成任务已启动：${escapeHtml(res.job_id)}`);
      }
      fastMixPollJob(res.job_id);
    } else if (res.success) {
      if (status) {
        status.className = 'status success';
        safeSetHTML(status, `生成完成，输出目录：${escapeHtml(res.output_dir || '')}`);
      }
      fastMixRenderResults(res.results || [], '');
      await matrixLoadState();
    } else {
      if (status) {
        status.className = 'status error';
        safeSetHTML(status, '生成失败：' + escapeHtml(res.error || '未知错误'));
      }
      showToast(res.error || '生成失败', 'error');
    }
  } catch (e) {
    if (status) {
      status.className = 'status error';
      safeSetHTML(status, '生成请求异常：' + escapeHtml(e.message || String(e)));
    }
    showToast('生成请求异常：' + (e.message || e), 'error');
  } finally {
    FAST_MIX_IS_GENERATING = false;
    if (btn) {
      btn.disabled = false;
      safeSetHTML(btn, btn.dataset.originalText || '🚀 手工出片：用你写的文案+你选的素材合成 mp4');
    }
    fastMixRenderPublishReadiness();
  }
}

function fastMixResumeRunningJobs() {
  const jobs = Array.isArray(MATRIX_STATE.mix_jobs) ? MATRIX_STATE.mix_jobs : [];
  const activeJobs = jobs.filter(j => j && (j.status === 'running' || j.status === 'queued'));
  activeJobs.sort((a, b) => String(a.created_at || '').localeCompare(String(b.created_at || '')));
  if (activeJobs.length > 0) {
    const job = activeJobs[0];
    const jobId = job.id || job.job_id;
    if (jobId && window._fastMixPollingJobId !== jobId) {
      console.log('检测到有未完成的后台队列，恢复状态监控: ' + jobId);
      fastMixPollJob(jobId);
    }
  }
}

async function fastMixPollJob(jobId) {
  if (window._fastMixPollingJobId === jobId) return;
  window._fastMixPollingJobId = jobId;
  const box = document.getElementById('fastMixJobStatus');
  if (box) {
    box.style.display = 'block';
    box.className = 'status info';
    safeSetHTML(box, `<span class="spinner"></span> 后台生成中：${escapeHtml(jobId)}`);
  }
  const startTs = Date.now();
  for (let i = 0; i < 240; i++) {
    if (window._fastMixPollingJobId !== jobId) break;
    await new Promise(r => setTimeout(r, 2000));
    const res = await api('matrix_get_fast_mix_job', {job_id: jobId});
    if (!res.success) {
      safeSetHTML(box, escapeHtml(res.error || '任务查询失败'));
      return;
    }
    const job = res.job || {};
    const pct = Math.min(100, Math.max(0, Number(job.progress || 0)));
    const elapsed = Math.round((Date.now() - startTs) / 1000);
    const mins = Math.floor(elapsed / 60);
    const secs = elapsed % 60;
    const timeStr = mins > 0 ? `${mins}分${secs}秒` : `${secs}秒`;
    const msg = job.message || job.status || '处理中…';
    // 进度条颜色：排队灰、合成中蓝、完成绿、失败红
    const barColor = job.status === 'completed' ? '#22c55e' : job.status === 'failed' ? '#ef4444' : job.status === 'queued' ? '#9ca3af' : '#3b82f6';
    if (box) {
      safeSetHTML(box, `
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px">
          ${job.status !== 'completed' && job.status !== 'failed' ? '<span class="spinner"></span>' : ''}
          <span style="font-weight:600;font-size:13px">${escapeHtml(msg)}</span>
          <span style="margin-left:auto;font-size:11px;color:var(--dim)">⏱ ${timeStr}</span>
        </div>
        <div style="width:100%;height:8px;border-radius:4px;background:rgba(255,255,255,.08);overflow:hidden">
          <div style="width:${pct}%;height:100%;border-radius:4px;background:${barColor};transition:width .5s ease"></div>
        </div>
        <div style="display:flex;justify-content:space-between;margin-top:4px;font-size:11px;color:var(--dim)">
          <span>${pct}%</span>
          <span>任务 ${escapeHtml(jobId.slice(-8))}</span>
        </div>`);
    }
    if (job.status === 'completed') {
      safeSetHTML(box, '后台生成完成');
      // v10.33 增强：单条重合成任务完成时采用增量合并模式，保留历史当前批次的其它视频，防止成片列表被冲刷消失
      const newResults = job.result?.results || [];
      const currentList = Array.isArray(window._fastMixCurrentResults) ? [...window._fastMixCurrentResults] : [];
      if (currentList.length > 1 && newResults.length === 1) {
        const fresh = newResults[0];
        const fTitle = (fresh.name || fresh.title || '').trim();
        let mIdx = currentList.findIndex(item => {
          const it = (item.name || item.title || '').trim();
          return it === fTitle || (it && fTitle && (it.includes(fTitle) || fTitle.includes(it)));
        });
        if (mIdx >= 0) {
          currentList[mIdx] = Object.assign({}, currentList[mIdx], fresh, { is_rerendered: true, rerender_job_id: jobId });
        } else {
          currentList.push(Object.assign({}, fresh, { is_rerendered: true, rerender_job_id: jobId }));
        }
        fastMixRenderResults(currentList, jobId);
      } else {
        fastMixRenderResults(newResults, jobId);
      }
      await matrixLoadState();
      return;
    }
    if (job.status === 'failed') {
      safeSetHTML(box, '后台生成失败：' + escapeHtml(job.message || job.error || '未知错误'));
      return;
    }
  }
  safeSetHTML(box, '后台任务仍在运行，请稍后刷新状态');
}

// 手工出片结果卡片的「审证/溯源/话题推荐」咨询区（数据由后端 generate_fast_mix 写入 r.advisory）
function _fastMixAdvisoryHtml(r) {
  const adv = r && r.advisory;
  if (!adv) return '';
  const v = adv.verification || {};
  const s = adv.sourcing || {};
  const recs = adv.next_script_recommendations || [];
  const verdict = String(v.verdict || '').toLowerCase();
  const vColor = verdict === 'pass' ? '#6ee7b7' : verdict === 'reject' ? '#f87171' : '#fbbf24';
  const vLabel = verdict === 'pass' ? '通过' : verdict === 'reject' ? '拒绝' : verdict === 'warn' ? '警告' : (v.verdict || '—');
  let html = '<div style="margin-top:8px; padding:8px 10px; border-radius:8px; background:rgba(59,130,246,.05); border:1px solid rgba(59,130,246,.2); font-size:11px; line-height:1.6">';
  if (v.verdict) {
    html += `<div>🔍 <b>审证</b>：<span style="color:${vColor}">${vLabel}${v.score != null ? ' ' + v.score + '分' : ''}</span>`;
    if ((v.issues || []).length) html += ` · 问题：${escapeHtml((v.issues || []).slice(0, 2).join('；'))}`;
    html += '</div>';
  }
  if (s.summary || (s.claims || []).length) {
    html += `<div>📚 <b>溯源</b>：${escapeHtml((s.summary || '').slice(0, 80) || (s.claims || []).length + ' 条证据')}`;
    if ((s.deep_urls || []).length) html += ` · <a href="${escapeHtml(s.deep_urls[0])}" target="_blank" style="color:#5eead4">查看来源</a>`;
    html += '</div>';
  }
  if (recs.length) {
    html += '<div style="margin-top:4px">💡 <b>下次可拍</b>：</div>';
    html += recs.slice(0, 2).map(rec => {
      const t = escapeHtml(rec.title || '');
      const topics = dailyVideoFormatTopics(rec.topic);
      return `<div style="margin-left:12px; color:var(--dim)">· ${t} <button class="btn btn-secondary btn-small" style="padding:1px 6px; font-size:10px" onclick="navigator.clipboard.writeText('${String(rec.title || '').replace(/'/g, "\\'")}\\n${String(rec.copywriting || '').replace(/'/g, "\\'").replace(/\n/g, ' ')}'); showToast('已复制推荐文案','success')">📋</button> <span style="font-size:10px">${escapeHtml(topics)}</span></div>`;
    }).join('');
  }
  html += '</div>';
  return html;
}

// 批量给 fastMixResults 里的 video 预览 src 挂上带 token 的 URL。
// 效果：video 播放器原生「⋮ → 下载」复用同一 src 时能通过鉴权直接下载，
// 不再出现「无法从网站上提取文件 / media_xxx.html」失败。
// 由于 token 15 分钟过期，video 加载 403 时自动重新挂 token。
async function fastMixAttachPreviewTokens(box, results) {
  if (!box || !results || !results.length) return;
  const videos = [...box.querySelectorAll('video.vpc-video[data-result-index]')];
  if (!videos.length) return;
  const items = [];
  for (const v of videos) {
    const idx = Number(v.dataset.resultIndex);
    const r = results[idx];
    if (r && r.video_path) items.push({ index: idx, path: r.video_path });
  }
  if (!items.length) return;
  const applyTokens = async (force) => {
    const need = items.filter(it => {
      const v = box.querySelector(`video.vpc-video[data-result-index="${it.index}"]`);
      return v && (force || !v.dataset.tokened);
    });
    if (!need.length) return;
    try {
      const res = await api('media_preview_urls', { items: need });
      if (!res || !res.success || !res.urls) return;
      for (const it of need) {
        const v = box.querySelector(`video.vpc-video[data-result-index="${it.index}"]`);
        const url = res.urls[String(it.index)];
        if (v && url) {
          v.src = url;
          v.dataset.tokened = '1';
        }
      }
    } catch (_) { /* 静默：预览 src 保持原 URL，页面内 Referer 播放仍可用 */ }
  };
  await applyTokens(false);
  // 403（token 过期）时自动换新 token
  for (const v of videos) {
    v.addEventListener('error', () => {
      if (v.dataset.tokened === '1') {
        v.dataset.tokened = '0';
        applyTokens(false);
      }
    });
  }
}

// 账号黄金流量时段配置（与后端 api_daily_ops.ACCOUNT_PEAK_SLOTS 严格对齐）
const FAST_MIX_ACCOUNT_PEAK_SLOTS = {
  'douyin_1': ['11:30:00', '19:30:00'],
  'wechat_1': ['11:30:00', '19:30:00'],
  'douyin_2': ['12:10:00', '20:00:00'],
  'wechat_2': ['12:10:00', '20:00:00'],
  'douyin_3': ['15:30:00', '20:30:00'],
  'wechat_3': ['15:30:00', '20:30:00'],
};
const FAST_MIX_DEFAULT_PEAK_SLOTS = ['11:30:00', '12:10:00', '15:00:00', '15:40:00', '19:30:00', '20:10:00'];

// 确保每个成片都有符合账号画像与平台硬性门槛（>=120分钟）的黄金排期时间；超期自动计算重新排期
function fastMixEnsureSafePublishTime(item, boundAccount, allocatedMap) {
  if (!item) return '';
  const now = new Date();
  const minLeadMs = 130 * 60 * 1000;
  const earliestSafeMs = now.getTime() + minLeadMs;

  const boundAccounts = fastMixGetBoundAccountsForItem(item);
  const boundId = String(item.target_account_id || (boundAccounts[0]?.id || '')).trim();
  const accKey = boundAccount?.key || `${boundAccount?.platform || 'douyin'}_${boundAccount?.slot || '1'}`;
  const accIdent = boundId || accKey;

  if (!allocatedMap[accIdent]) {
    allocatedMap[accIdent] = [];
  }
  const occupiedList = allocatedMap[accIdent];

  let currentPubTime = String(item.publish_time || (boundAccounts[0]?.publish_time || '')).trim();
  if (!item.publish_time && currentPubTime) {
    item.publish_time = currentPubTime;
  }
  let isValid = false;

  const isAlreadyScheduled = item.status === '排期中' || item.raw?.status === '排期中' || boundAccounts.some(a => a.status === '排期中');
  if (currentPubTime) {
    try {
      const pubMs = new Date(currentPubTime.replace(/-/g, '/')).getTime();
      if (!isNaN(pubMs) && pubMs >= earliestSafeMs) {
        if (isAlreadyScheduled) {
          // 既定排期任务在安全窗口内直接沿用预设排期时间，确保合集排期不被抢占
          if (!occupiedList.some(d => Math.abs(d.getTime() - pubMs) < 60000)) {
            occupiedList.push(new Date(pubMs));
          }
          item.publish_time = currentPubTime;
          return currentPubTime;
        }
        let hasConflict = false;
        for (const occ of occupiedList) {
          if (Math.abs(pubMs - occ.getTime()) < 90 * 60 * 1000) {
            hasConflict = true;
            break;
          }
        }
        if (!hasConflict) {
          isValid = true;
          occupiedList.push(new Date(pubMs));
        }
      }
    } catch (_) {}
  }

  if (isValid) {
    return currentPubTime;
  }

  // 依据账号画像黄金流量时段智能重排
  const slots = FAST_MIX_ACCOUNT_PEAK_SLOTS[accKey] || FAST_MIX_DEFAULT_PEAK_SLOTS;
  const dailyLoad = {};
  for (const occ of occupiedList) {
    const ds = occ.getFullYear() + '-' + String(occ.getMonth() + 1).padStart(2, '0') + '-' + String(occ.getDate()).padStart(2, '0');
    dailyLoad[ds] = (dailyLoad[ds] || 0) + 1;
  }

  let chosenTimeStr = '';
  for (let dayOffset = 0; dayOffset < 7; dayOffset++) {
    const targetDate = new Date(now.getTime() + dayOffset * 24 * 60 * 60 * 1000);
    const yyyy = targetDate.getFullYear();
    const mm = String(targetDate.getMonth() + 1).padStart(2, '0');
    const dd = String(targetDate.getDate()).padStart(2, '0');
    const dateStr = `${yyyy}-${mm}-${dd}`;

    if ((dailyLoad[dateStr] || 0) >= 2) {
      continue;
    }

    for (const slot of slots) {
      const candStr = `${dateStr} ${slot}`;
      const candMs = new Date(candStr.replace(/-/g, '/')).getTime();
      if (candMs >= earliestSafeMs) {
        let conflict = false;
        for (const occ of occupiedList) {
          if (Math.abs(candMs - occ.getTime()) < 90 * 60 * 1000) {
            conflict = true;
            break;
          }
        }
        if (!conflict) {
          chosenTimeStr = candStr;
          occupiedList.push(new Date(candMs));
          dailyLoad[dateStr] = (dailyLoad[dateStr] || 0) + 1;
          break;
        }
      }
    }
    if (chosenTimeStr) break;
  }

  if (chosenTimeStr) {
    item.publish_time = chosenTimeStr;
    if (item.raw) item.raw.publish_time = chosenTimeStr;
  }
  return item.publish_time || chosenTimeStr;
}

// 判定两个标题是否语义高度近似（防同平台同质视频撞车）
function fastMixIsSimilarTitle(t1, t2) {
  if (!t1 || !t2) return false;
  const clean1 = String(t1).replace(/[^\w一-龥]/g, '').toLowerCase();
  const clean2 = String(t2).replace(/[^\w一-龥]/g, '').toLowerCase();
  if (!clean1 || !clean2) return false;
  if (clean1 === clean2) return true;
  if (clean1.includes(clean2) || clean2.includes(clean1)) {
    if (Math.min(clean1.length, clean2.length) >= 8) return true;
  }
  const minLen = Math.min(clean1.length, clean2.length);
  const grams1 = new Set();
  for (let i = 0; i < clean1.length - 1; i++) grams1.add(clean1.substring(i, i + 2));
  const grams2 = new Set();
  for (let i = 0; i < clean2.length - 1; i++) grams2.add(clean2.substring(i, i + 2));
  let inter = 0;
  grams1.forEach(g => { if (grams2.has(g)) inter++; });
  const union = (grams1.size + grams2.size) - inter;
  const jaccard = union > 0 ? inter / union : 0;
  if (jaccard >= 0.55) return true;

  const set1 = new Set(clean1.split(''));
  const set2 = new Set(clean2.split(''));
  let charInter = 0;
  set1.forEach(c => { if (set2.has(c)) charInter++; });
  const charOverlap = minLen > 0 ? charInter / minLen : 0;
  if (minLen >= 10 && charOverlap >= 0.75) return true;
  return false;
}

// 渲染成片待发布的排期总览卡片与表格（排版有条理、美观）
function fastMixRenderBatchPublishCard(box, results) {
  if (!box || !results || !results.length) return;
  const existingCard = box.querySelector('#fastMixBatchPublishCard');

  // 非「待发布」或「全部」视图下，不显示批量排期发布清单卡片，避免干扰
  const currentFilter = FAST_MIX_TASK_FILTER || '待发布';
  if (currentFilter !== '待发布' && currentFilter !== 'all') {
    if (existingCard) existingCard.remove();
    return;
  }

  // 渲染后统计已勾选的成功成片数量（过滤掉已发布和平台定时视频）
  const checkedPublishItems = fastMixSortVideosByEpisode([...box.querySelectorAll('.fastmix-publish-select:checked')].map(cb => {
    const idx = Number(cb.dataset.resultIndex);
    const item = results[idx];
    return item && item.success && item.video_path && item.file_exists !== false && item.publish_eligible !== false && !item.review_required && !item.is_verified_published && !item.is_platform_scheduled ? item : null;
  }).filter(Boolean));
  const checkedCount = checkedPublishItems.length;

  if (checkedCount < 1) {
    if (existingCard) existingCard.remove();
    return;
  }

  const accountMap = new Map((MATRIX_STATE.accounts || []).map(account => [String(account.id), account]));
  const allocatedMap = {};

  // 优先预留处于“排期中”或明确带有未来预设时间的成片排期时段，避免被重排逻辑打乱
  checkedPublishItems.forEach(item => {
    const isSched = item.status === '排期中' || item.raw?.status === '排期中' || (Array.isArray(item.tasks) && item.tasks.some(t => t.status === '排期中'));
    if (!isSched) return;
    const boundAccounts = fastMixGetBoundAccountsForItem(item, accountMap);
    const pubTime = String(item.publish_time || (boundAccounts[0]?.publish_time || '')).trim();
    if (!pubTime) return;
    try {
      const pubMs = new Date(pubTime.replace(/-/g, '/')).getTime();
      const minLeadMs = 130 * 60 * 1000;
      if (!isNaN(pubMs) && pubMs >= (Date.now() + minLeadMs)) {
        boundAccounts.forEach(a => {
          const accIdent = a.id || a.platform || 'douyin';
          if (!allocatedMap[accIdent]) allocatedMap[accIdent] = [];
          if (!allocatedMap[accIdent].some(d => Math.abs(d.getTime() - pubMs) < 60000)) {
            allocatedMap[accIdent].push(new Date(pubMs));
          }
        });
      }
    } catch (_) {}
  });

  // 批内同平台同质内容冲突检测（防止批次内将相似视频排期/直发到同一个平台）
  const intraBatchConflicts = new Map();
  for (let i = 0; i < checkedPublishItems.length; i++) {
    const itemA = checkedPublishItems[i];
    const accsA = fastMixGetBoundAccountsForItem(itemA, accountMap);
    const platsA = new Set(accsA.length ? accsA.map(a => isWechatPlatform(a.platform) ? 'wechat' : 'douyin') : ['douyin']);
    const titleA = itemA.title || itemA.name || '';

    for (let j = 0; j < i; j++) {
      const itemB = checkedPublishItems[j];
      const accsB = fastMixGetBoundAccountsForItem(itemB, accountMap);
      const platsB = new Set(accsB.length ? accsB.map(a => isWechatPlatform(a.platform) ? 'wechat' : 'douyin') : ['douyin']);
      const titleB = itemB.title || itemB.name || '';

      let commonPlat = null;
      for (const p of platsA) {
        if (platsB.has(p)) {
          commonPlat = p;
          break;
        }
      }

      if (commonPlat) {
        const samePath = itemA.video_path && itemB.video_path && (itemA.video_path === itemB.video_path);
        const simTitle = fastMixIsSimilarTitle(titleA, titleB);
        if (samePath || simTitle) {
          intraBatchConflicts.set(i, {
            conflictIndex: j + 1,
            reason: samePath ? '同源视频文件' : '文案标题近似',
            platName: commonPlat === 'wechat' ? '视频号' : '抖音'
          });
          break;
        }
      }
    }
  }

  let douyinCount = 0;
  let wechatCount = 0;
  let timedCount = 0;
  const conflictCount = intraBatchConflicts.size;

  const rowsHtml = checkedPublishItems.map((item, index) => {
    const boundAccounts = fastMixGetBoundAccountsForItem(item, accountMap);
    const primaryAccount = boundAccounts.length ? accountMap.get(boundAccounts[0].id) : null;

    // 超期后根据账号画像自动重新排期至安全黄金流量时段
    fastMixEnsureSafePublishTime(item, primaryAccount, allocatedMap);

    if (boundAccounts.length > 0) {
      boundAccounts.forEach(a => {
        if (isWechatPlatform(a.platform)) wechatCount++;
        else douyinCount++;
      });
    }
    const pubTimes = boundAccounts.map(a => a.publish_time).filter(Boolean);
    const displayTime = item.publish_time || (pubTimes.length ? pubTimes[0] : '');
    if (displayTime) timedCount++;

    let targetHtml = '';
    if (boundAccounts.length > 0) {
      targetHtml = `
        <div style="display:flex; flex-wrap:wrap; gap:4px; align-items:center;">
          ${boundAccounts.map(a => {
            const isWechat = isWechatPlatform(a.platform);
            const accName = a.name || a.id;
            if (isWechat) {
              return `
                <span style="display:inline-flex; align-items:center; gap:5px; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600; background:#fff7ed; color:#c2410c; border:1px solid #fed7aa;">
                  <span>🟧</span>
                  <span style="color:#9a3412; font-weight:700;">视频号</span>
                  <span style="color:#fdba74;">｜</span>
                  <span style="color:#1e293b;">${escapeHtml(accName)}</span>
                </span>`;
            } else {
              return `
                <span style="display:inline-flex; align-items:center; gap:5px; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600; background:#f0fdfa; color:#0f766e; border:1px solid #99f6e4;">
                  <span>🎵</span>
                  <span style="color:#0d9488; font-weight:700;">抖音</span>
                  <span style="color:#5eead4;">｜</span>
                  <span style="color:#1e293b;">${escapeHtml(accName)}</span>
                </span>`;
            }
          }).join('')}
        </div>`;
    } else {
      targetHtml = `
        <span style="display:inline-flex; align-items:center; gap:5px; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600; background:#fefce8; color:#a16207; border:1px solid #fef08a;">
          <span>⚡</span>
          <span>未绑定 → 按页面勾选账号</span>
        </span>`;
    }

    const scheduleHtml = displayTime
      ? `<span style="display:inline-flex; align-items:center; gap:4px; padding:3px 8px; border-radius:6px; font-size:12px; font-weight:700; font-family:ui-monospace,Menlo,Consolas,monospace; background:#fffbeb; color:#b45309; border:1px solid #fde68a;">
          <span>🕒</span>
          <span>平台定时: ${escapeHtml(displayTime)}</span>
        </span>`
      : `<span style="display:inline-flex; align-items:center; gap:4px; padding:3px 8px; border-radius:6px; font-size:11px; color:#64748b; background:#f8fafc; border:1px solid #e2e8f0;">
          ⚡ 立即发布
        </span>`;

    const isRepublished = (item.published_info || []).some(p => p.is_verified_published || p.status === '已发布' || p.status === '已手动发布' || p.status === '发布成功');
    const conflict = intraBatchConflicts.get(index);
    let modeBadge = '';
    if (isRepublished) {
      modeBadge = `<span style="display:inline-block; padding:2px 7px; border-radius:4px; font-size:11px; font-weight:700; background:#fee2e2; color:#b91c1c; border:1px solid #fca5a5;">⚠️ 已发过</span>`;
    } else if (conflict) {
      modeBadge = `<span style="display:inline-block; padding:2px 7px; border-radius:4px; font-size:11px; font-weight:700; background:#fef2f2; color:#dc2626; border:1px solid #f87171;" title="与第 ${conflict.conflictIndex} 条（${conflict.reason}）在【${conflict.platName}】撞车">🛑 平台冲突(#${conflict.conflictIndex})</span>`;
    } else if (boundAccounts.length > 1) {
      modeBadge = `<span style="display:inline-block; padding:2px 7px; border-radius:4px; font-size:11px; font-weight:700; background:#ecfdf5; color:#059669; border:1px solid #a7f3d0;">🎯 双端矩阵(${boundAccounts.length})</span>`;
    } else if (boundAccounts.length === 1) {
      modeBadge = `<span style="display:inline-block; padding:2px 7px; border-radius:4px; font-size:11px; font-weight:700; background:#ecfdf5; color:#059669; border:1px solid #a7f3d0;">🎯 专属直发</span>`;
    } else {
      modeBadge = `<span style="display:inline-block; padding:2px 7px; border-radius:4px; font-size:11px; font-weight:700; background:#eff6ff; color:#2563eb; border:1px solid #bfdbfe;">🌐 页面勾选</span>`;
    }

    const bgStyle = conflict
      ? 'background:#fef2f2;'
      : (index % 2 === 0 ? 'background:#ffffff;' : 'background:#fafbfc;');
    return `
      <tr style="${bgStyle} border-bottom:1px solid #f1f5f9; transition:background 0.12s ease;" onmouseover="this.style.background='rgba(16,185,129,0.04)'" onmouseout="this.style.background='${index % 2 === 0 ? '#ffffff' : '#fafbfc'}'">
        <td style="padding:9px 12px; text-align:center; vertical-align:middle;">
          <span style="display:inline-block; width:22px; height:22px; line-height:22px; text-align:center; border-radius:6px; background:#f1f5f9; color:#475569; font-size:11px; font-weight:700;">
            ${String(index + 1).padStart(2, '0')}
          </span>
        </td>
        <td style="padding:9px 12px; vertical-align:middle;">
          <div style="font-size:13px; font-weight:600; color:#1e293b; line-height:1.45; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:480px; display:flex; align-items:center; gap:6px;" title="${escapeHtml(item.title || item.name || '')}">
            <span>🎬 ${escapeHtml(item.title || item.name || `视频${index + 1}`)}</span>
            ${(item.quality_confirmed || item.materials_written_off) ? '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:#ecfdf5; color:#059669; border:1px solid #a7f3d0; font-weight:700;">✅ 已核销</span>' : '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:#fffbeb; color:#b45309; border:1px solid #fde68a; font-weight:700;">⚠️ 待核销(发时自动核销)</span>'}
          </div>
        </td>
        <td style="padding:9px 12px; vertical-align:middle; white-space:nowrap;">
          ${targetHtml}
        </td>
        <td style="padding:9px 12px; vertical-align:middle; white-space:nowrap;">
          ${scheduleHtml}
        </td>
        <td style="padding:9px 12px; text-align:center; vertical-align:middle; white-space:nowrap;">
          ${modeBadge}
        </td>
      </tr>`;
  }).join('');

  const statBadges = [
    douyinCount ? `<span style="display:inline-flex; align-items:center; gap:4px; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; background:#f0fdfa; color:#0f766e; border:1px solid #99f6e4;">🎵 抖音 ${douyinCount}</span>` : '',
    wechatCount ? `<span style="display:inline-flex; align-items:center; gap:4px; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; background:#fff7ed; color:#c2410c; border:1px solid #fed7aa;">🟧 视频号 ${wechatCount}</span>` : '',
    timedCount ? `<span style="display:inline-flex; align-items:center; gap:4px; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; background:#fffbeb; color:#b45309; border:1px solid #fde68a;">🕒 定时 ${timedCount}</span>` : '',
    conflictCount ? `<span style="display:inline-flex; align-items:center; gap:4px; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; background:#fee2e2; color:#b91c1c; border:1px solid #fca5a5;">🛑 同平台冲突 ${conflictCount}</span>` : '',
  ].filter(Boolean).join('');

  const batchHtml = `
  <div id="fastMixBatchPublishCard" class="batch-publish-card">
    <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; border-bottom: 1px solid #f1f5f9; padding-bottom: 12px;">
      <div>
        <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
          <span style="font-size: 15px; font-weight: 800; color: #0f172a; display: flex; align-items: center; gap: 6px;">
            🎯 已勾选 ${checkedCount} 个成片待发布
          </span>
          <span style="display: inline-flex; align-items: center; gap: 4px; padding: 2px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; background: #ecfdf5; color: #059669; border: 1px solid #a7f3d0;">
            共 ${checkedCount} 条
          </span>
          ${statBadges}
        </div>
        <div style="color: #64748b; font-size: 12px; margin-top: 5px; display: flex; align-items: center; gap: 6px;">
          <span style="display: inline-flex; align-items: center; padding: 1px 6px; border-radius: 4px; background: #f0fdf4; color: #16a34a; font-weight: 700; font-size: 11px;">分发策略</span>
          <span>有绑定按绑定账号发布；未绑定才使用页面勾选账号；发布前自动执行合格核销</span>
        </div>
      </div>
      <div style="display: flex; align-items: center; gap: 8px;">
        <button class="btn btn-secondary" id="batchCompactScheduleBtn" style="padding: 7px 14px; font-size: 12px; font-weight: 700; border-radius: 8px; border: 1px solid #3b82f6; background: #eff6ff; color: #1d4ed8; cursor: pointer; display: inline-flex; align-items: center; gap: 4px;" onclick="fastMixCompactReschedule()" title="当删除了前序定时视频后，一键将后续成片排期向前紧凑收拢，填补空档时段">
          ⚡ 智能紧凑重排(补齐空档)
        </button>
        <button class="btn btn-secondary" id="batchConfirmWriteoffBtn" style="padding: 7px 14px; font-size: 12px; font-weight: 700; border-radius: 8px; border: 1px solid #10b981; background: #ecfdf5; color: #047857; cursor: pointer; display: inline-flex; align-items: center; gap: 4px;" onclick="fastMixBatchConfirmWriteoff()">
          ✅ 一键全部合格核销
        </button>
        <button class="btn btn-secondary" id="batchPublishFailedBtn" style="display:none !important; padding: 7px 14px; font-size: 12px; font-weight: 600; border-radius: 8px; border: 1px solid #cbd5e1; background: #ffffff; color: #475569; cursor: pointer; display: inline-flex; align-items: center; gap: 4px;" onclick="fastMixBatchPublishFailed()">
          🔄 重发失败视频
        </button>
        <button class="btn btn-primary" id="batchPublishBtn" style="padding: 7px 18px; font-size: 13px; font-weight: 700; background: linear-gradient(135deg, #10b981, #059669); border-radius: 8px; box-shadow: 0 2px 8px rgba(16, 185, 129, 0.25); cursor: pointer; display: inline-flex; align-items: center; gap: 6px;" onclick="fastMixBatchPublishChecked()">
          🚀 去发布排期发布
        </button>
      </div>
    </div>
    
    <div class="batch-publish-table-wrap">
      <div style="padding: 8px 14px; background: #f8fafc; border-bottom: 1px solid #e2e8f0; display: flex; justify-content: space-between; align-items: center;">
        <span style="font-size: 12px; font-weight: 800; letter-spacing: 0.04em; color: #334155;">视频 → 发布账号</span>
        <span style="font-size: 11px; color: #94a3b8;">共 ${checkedCount} 项已就绪</span>
      </div>
      <div style="overflow-x: auto;">
        <table class="batch-publish-table">
          <thead>
            <tr>
              <th style="width: 44px; text-align: center;">#</th>
              <th style="min-width: 260px;">视频标题</th>
              <th style="min-width: 220px;">发布账号</th>
              <th style="min-width: 190px;">平台排期</th>
              <th style="width: 90px; text-align: center;">发布模式</th>
            </tr>
          </thead>
          <tbody>
            ${rowsHtml}
          </tbody>
        </table>
      </div>
    </div>
  </div>
  `;

  if (existingCard) {
    existingCard.outerHTML = batchHtml;
  } else {
    box.insertAdjacentHTML('afterbegin', batchHtml);
  }
}

function fastMixRenderResults(results, jobId = '') {
  const box = document.getElementById('fastMixResults');
  if (!box) return;
  // 严格过滤已删除或源文件已丢失且未在平台发布的记录，防止其在此处显示
  results = (results || []).filter(r => {
    if (!r || r.deleted) return false;
    const fileMissing = r.file_exists === false || (!r.video_path && !r.media?.url);
    const hasVerifiedPub = Array.isArray(r.published_info) && r.published_info.some(p => p.is_verified_published || p.status === '已发布' || p.status === '已手动发布' || p.status === '发布成功');
    const isVerifiedPub = Boolean(r.is_verified_published || r.status === '平台已发布' || hasVerifiedPub);
    if (fileMissing && !isVerifiedPub) return false;
    return true;
  });
  if (!results.length) {
    box.innerHTML = '';
    return;
  }
  // 使用统一 VPC 样式渲染
  let html = results.map((r, idx) => {
    const mediaUrl = r.media?.url || (r.media_id ? ('/media/' + r.media_id) : '') || '';
    const fileName = r.media?.name || (r.title || r.name || `视频${idx + 1}`);
    const voiceLabel = getVoiceLabel(r.voice_role || r.voice || '');
    const voiceHtml = voiceLabel ? `<span class="vpc-badge neutral" style="margin-left:6px">🎙️ ${escapeHtml(voiceLabel)}</span>` : '';
    const title = r.name || r.title || '视频';
    const statusText = r.status || r.error || '';
    const confirmed = r.quality_confirmed || r.materials_written_off;
    const hasMats = (r.selected_materials || []).length > 0;
    const canWriteOff = jobId && r.success && !confirmed && hasMats;
    const needReview = jobId && r.review?.review_id && (r.review_required || !r.publish_eligible);
    // 源文件是否还在磁盘（后端 get_fast_mix_job 注入 file_exists；undefined 按旧行为放行）
    const fileMissing = r.success && r.file_exists === false;
    // 已发布双态精准提取：1. 平台已正式发布；2. 平台定时中(未正式发布)
    const isVerifiedPub = Boolean(r.is_verified_published || r.status === '平台已发布');
    const isPlatformSched = Boolean(r.is_platform_scheduled || r.status === '平台定时中(未正式发布)');
    const verifiedPubRecord = Array.isArray(r.published_info) ? r.published_info.find(p => p.is_verified_published || p.status === '已发布' || p.status === '已手动发布' || p.status === '发布成功') : null;
    const actualPubAt = r.actual_published_at || verifiedPubRecord?.published_at || '';
    const schedTime = r.scheduled_publish_time || r.publish_time || '';

    // 已发布信息（仅提取真正已正式发布的记录，严禁将待发布排期当成已发布）
    const pubs = (Array.isArray(r.published_info) ? r.published_info : []).filter(p => p.is_verified_published || p.status === '已发布' || p.status === '已手动发布' || p.status === '发布成功');
    const pubPlatforms = [...new Set(pubs.map(p => p.platform === 'wechat' ? '视频号' : (p.platform === 'douyin' ? '抖音' : p.platform)).filter(Boolean))];

    // 已发布/平台定时/文件丢失警示条（清晰划分为两种情况，展示实际发布时间与作品ID）
    let guardHtml = '';
    if (fileMissing) {
      guardHtml += `<div style="margin:8px 0; padding:8px 10px; border-radius:6px; background:rgba(245,158,11,.12); border:1px solid rgba(245,158,11,.45); color:#fde68a; font-size:12px; line-height:1.7">
        ⚠️ <b>成片源文件已被清理</b>（核销/临时目录回收），本地无法打开、下载或再次发布；此卡片仅作记录。${
          pubs.length ? '<br>✅ 该视频已发布：' + pubs.map(p => {
            const pn = p.platform === 'wechat' ? '视频号' : '抖音';
            const d = (p.published_at || actualPubAt || '').slice(0, 16);
            return p.publish_url
              ? `${pn}（${d}）<a href="${escapeHtml(p.publish_url)}" target="_blank" style="color:#fde68a;text-decoration:underline">查看</a>`
              : `${pn}（${d}）`;
          }).join('、') : '<br>该视频未见成功发布记录，如需发布请用「重合成」重新出片。'}
      </div>`;
    } else if (isVerifiedPub) {
      guardHtml += `<div style="margin:8px 0; padding:8px 10px; border-radius:6px; background:rgba(34,197,94,.1); border:1px solid rgba(34,197,94,.4); color:#bbf7d0; font-size:12px; line-height:1.7">
        ✅ <b>平台已正式发布</b>：${pubs.map(p => {
          const pn = p.platform === 'wechat' ? '视频号' : (p.platform === 'douyin' ? '抖音' : p.platform);
          const d = (p.published_at || actualPubAt || '').slice(0, 16);
          const vid = p.video_id ? ` <span style="font-family:monospace;background:rgba(0,0,0,0.25);padding:1px 5px;border-radius:3px">ID: ${escapeHtml(p.video_id)}</span>` : '';
          return p.publish_url
            ? `${pn}（${d}）${vid} <a href="${escapeHtml(p.publish_url)}" target="_blank" style="color:#86efac;text-decoration:underline;font-weight:700">🔗 播放原视频</a>`
            : `${pn}（${d}）${vid}`;
        }).join('、') || `发布时间：${escapeHtml(actualPubAt)}`}<br>已拿到平台作品链接与视频ID，视频已在平台公开上线。
      </div>`;
    } else if (isPlatformSched) {
      const boundAccounts = fastMixGetBoundAccountsForItem(r);
      const accNames = boundAccounts.length ? boundAccounts.map(a => `${isWechatPlatform(a.platform) ? '视频号' : '抖音'}·${a.name}`).join('、') : (r.target_account_name || '');
      guardHtml += `<div style="margin:8px 0; padding:8px 10px; border-radius:6px; background:rgba(245,158,11,.12); border:1px solid rgba(245,158,11,.45); color:#fde68a; font-size:12px; line-height:1.7">
        🕒 <b>平台定时中 (未正式发布)</b>：已通过 8899 成功提交至平台定时发布队列，平台实际尚未正式公开上线。<br>
        预定发布时间：<b>${escapeHtml(schedTime || r.publish_time || '待定')}</b>${accNames ? ` · 目标账号：${escapeHtml(accNames)}` : ''}
      </div>`;
    } else if (pubs.length) {
      guardHtml += `<div style="margin:8px 0; padding:8px 10px; border-radius:6px; background:rgba(56,189,248,.1); border:1px solid rgba(56,189,248,.4); color:#bae6fd; font-size:12px; line-height:1.7">
        ℹ️ <b>该视频已发布过</b>：${pubs.map(p => {
          const pn = p.platform === 'wechat' ? '视频号' : '抖音';
          const d = (p.published_at || '').slice(0, 10);
          return p.publish_url
            ? `${pn}（${d}）<a href="${escapeHtml(p.publish_url)}" target="_blank" style="color:#bae6fd;text-decoration:underline">查看</a>`
            : `${pn}（${d}）`;
        }).join('、')}<br>重复发布会被平台判重，如需补发请确认。
      </div>`;
    }

    // 状态徽章（精准双态）
    let statusBadgeHtml = '';
    if (isVerifiedPub) {
      statusBadgeHtml = `<span class="vpc-badge" style="background:rgba(34,197,94,.15);color:#22c55e;border:1px solid rgba(34,197,94,.35);font-weight:700">✅ 平台已发布</span>`;
    } else if (isPlatformSched) {
      statusBadgeHtml = `<span class="vpc-badge" style="background:rgba(245,158,11,.15);color:#f59e0b;border:1px solid rgba(245,158,11,.35);font-weight:700">🕒 平台定时中(未正式发布)</span>`;
    } else if (r.status === '待发布(建议定时)' || r.status === '待发布(平台定时)') {
      statusBadgeHtml = `<span class="vpc-badge pending" style="background:rgba(56,189,248,.15);color:#38bdf8;border:1px solid rgba(56,189,248,.35);font-weight:700">🕒 建议定时排期</span>`;
    } else if (statusText) {
      statusBadgeHtml = `<span class="vpc-badge ${r.success ? 'pending' : 'reject'}">${escapeHtml(statusText)}</span>`;
    }

    // 操作按钮（复用 VPC 语义 + 保留 data-result-index 兼容旧事件）
    const actionsHtml = `
      ${(r.video_path && !fileMissing) ? `<button class="btn btn-secondary btn-small" data-result-index="${idx}" data-action="open">📂 打开文件夹</button>` : ''}
      ${(r.video_path && !fileMissing) ? `<button class="btn btn-secondary btn-small" data-result-index="${idx}" data-action="download">⬇️ 下载视频</button>` : ''}
      ${needReview ? `<button class="btn btn-primary btn-small" data-result-index="${idx}" data-action="rerun-review">🔁 重审门禁</button>` : ''}
      ${needReview ? `<button class="btn btn-primary btn-small" style="background:linear-gradient(135deg,#f59e0b,#d97706)" data-result-index="${idx}" data-action="force-release">✅ 人工放行</button>` : ''}
      ${canWriteOff ? `<button class="btn btn-primary btn-small" style="background:linear-gradient(135deg,#10b981,#059669)" data-result-index="${idx}" data-action="confirm-writeoff">✅ 合格核销</button>` : ''}
      ${confirmed ? vpcStatusBadge('confirmed') : ''}
    `;
    // 复制工具条（复用 VPC）
    const copyHtml = `
      <button class="btn btn-secondary btn-small" data-result-index="${idx}" data-action="copy-title" title="复制标题">📋 复制标题</button>
      <button class="btn btn-secondary btn-small" data-result-index="${idx}" data-action="copy-desc" title="复制文案">📝 复制文案</button>
      <button class="btn btn-secondary btn-small" data-result-index="${idx}" data-action="copy-topic"># 话题</button>
      <button class="btn btn-primary btn-small" data-result-index="${idx}" data-action="copy-title-topic">抖音</button>
      <button class="btn btn-small" style="background:linear-gradient(135deg,#ef4444,#dc2626);color:#fff;border:none" data-result-index="${idx}" data-action="delete-video-artifacts">🗑️ 删除</button>
    `;

    const synthTime = String(r.synthesized_at || r.created_at || '').trim();

    let posterUrl = r.poster_url || r.cover_url || (r.poster_id ? ('/media/' + r.poster_id) : '') || '';
    if (posterUrl && !posterUrl.includes('?')) {
      posterUrl += '?t=' + (r.synthesized_at || r.created_at || Date.now());
    }
    const posterAttr = posterUrl ? ` poster="${escapeHtml(posterUrl)}"` : '';

    const isAlreadyHandled = !r.is_partial_pending && Boolean(isVerifiedPub || isPlatformSched || pubs.length > 0);
    if (r.is_partial_pending) {
      guardHtml += `<div style="margin:8px 0; padding:8px 10px; border-radius:6px; background:rgba(56,189,248,.10); border:1px solid rgba(56,189,248,.45); color:#bae6fd; font-size:12px; line-height:1.7">
        🧩 <b>部分平台待发布</b>：${escapeHtml(r.partial_done_label || '其他平台已处理')}；还差 <b>${escapeHtml(r.partial_pending_label || '')}</b>${r.publish_time ? `（预设 ${escapeHtml(r.publish_time)}）` : ''}。一键发布只发还差的平台，已定时/已发布的账号自动跳过。
      </div>`;
    }

    // 矩阵分发胶囊标签（直观展示本视频在各平台/账号的分发状态）
    const boundAccounts = fastMixGetBoundAccountsForItem(r);
    let matrixDistHtml = '';
    if (boundAccounts.length > 0) {
      const pills = boundAccounts.map(a => {
        const isWechat = isWechatPlatform(a.platform);
        const plat = isWechat ? '视频号' : '抖音';
        const acct = a.name || a.id;
        const label = [plat, acct].filter(Boolean).join(' · ');
        const st = a.status || '排期中';
        let badgeColor = 'rgba(56,189,248,.15); color:#38bdf8; border:1px solid rgba(56,189,248,.3)';
        let icon = isWechat ? '🟧' : '🎵';
        if (st === '已发布' || st === '已手动发布' || st === '发布成功') {
          badgeColor = 'rgba(34,197,94,.15); color:#22c55e; border:1px solid rgba(34,197,94,.3)';
          icon = '✅';
        } else if (st === '平台定时发布中' || st === '排期中') {
          badgeColor = 'rgba(245,158,11,.15); color:#fbbf24; border:1px solid rgba(245,158,11,.3)';
          icon = '🕒';
        } else if (st === '发布失败' || st === '浏览器发布失败') {
          badgeColor = 'rgba(239,68,68,.15); color:#ef4444; border:1px solid rgba(239,68,68,.3)';
          icon = '❌';
        }
        const timeTip = a.publish_time || '';
        const titleAttr = timeTip ? ` title="${escapeHtml(st)}: ${escapeHtml(timeTip)}"` : '';
        return `<span style="display:inline-flex; align-items:center; gap:4px; padding:2px 8px; border-radius:4px; font-size:11px; background:${badgeColor}; font-weight:600" ${titleAttr}>
          ${icon} ${escapeHtml(label)}: ${escapeHtml(st)}${timeTip ? ` (${escapeHtml(timeTip)})` : ''}
        </span>`;
      }).join(' ');
      matrixDistHtml = `
        <div style="margin:8px 0 6px 0; padding:6px 10px; border-radius:6px; background:rgba(255,255,255,.02); border:1px solid var(--border); display:flex; align-items:center; gap:6px; flex-wrap:wrap">
          <span style="font-size:11px; color:var(--dim); font-weight:600">🎯 平台分发:</span>
          ${pills}
        </div>
      `;
    }

    return `
    <div class="vpc ${r.success ? '' : 'vpc-fail'}" data-job-id="${escapeHtml(jobId || '')}" data-result-index="${idx}" id="mix-focus-${escapeHtml(jobId || 'job')}-${idx}">
      <div class="vpc-header">
        <span class="vpc-title">${escapeHtml(title)}</span>
        ${voiceHtml}
        ${statusBadgeHtml}
      </div>
      ${fileMissing ? `
      <div style="margin:8px 0; height:150px; border-radius:8px; border:1px dashed rgba(245,158,11,.5); background:rgba(245,158,11,.06); display:flex; flex-direction:column; align-items:center; justify-content:center; gap:6px; color:#fde68a; font-size:13px">
        <div style="font-size:26px">📭</div>
        <div><b>${r.local_mp4_removed ? '本地 mp4 已清除' : '成片源文件已清理'}</b></div>
        <div style="font-size:11px;color:#94a3b8">${escapeHtml(fileName)}</div>
        ${r.local_mp4_removed ? `<div style="font-size:11px;color:#94a3b8;text-align:center;padding:0 12px">标题、文案和发布状态仍保留。需要视频文件时，到平台下载。</div>` : ''}
        ${pubPlatforms.length ? `<div style="font-size:11px;color:#6ee7b7">已发布：${escapeHtml(pubPlatforms.join('、'))}</div>` : ''}
      </div>`
      : (mediaUrl || r.video_path) ? `<video class="vpc-video"${posterAttr} controls preload="metadata" data-result-index="${idx}" src="${escapeHtml(mediaUrl ? (mediaUrl + (mediaUrl.includes('?') ? '&' : '?') + 't=' + (synthTime ? encodeURIComponent(synthTime) : Date.now())) : '')}"></video>` : ''}
      ${r.success ? `
        <div style="margin:8px 0 6px 0; padding:6px 10px; border-radius:6px; background:rgba(34,211,238,.1); border:1px solid rgba(34,211,238,.3); display:flex; align-items:center; justify-content:space-between; gap:6px; flex-wrap:wrap">
          <div class="vpc-path" style="margin:0; font-size:11px; color:#e2e8f0; font-weight:600">📄 ${escapeHtml(fileName)}</div>
          <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap">
            ${boundAccounts.length > 0 ? boundAccounts.map(a => {
              const isWechat = isWechatPlatform(a.platform);
              return `<span style="flex:none; padding:2px 8px; border-radius:5px; background:${isWechat ? 'rgba(249,115,22,.15)' : 'rgba(16,185,129,.15)'}; color:${isWechat ? '#fb923c' : '#34d399'}; font-size:11px; font-weight:700">${isWechat ? '🟧 视频号' : '🎵 抖音'} ｜ ${escapeHtml(a.name || a.id)}</span>`;
            }).join('') : (r.target_account_name ? `<span style="flex:none; padding:2px 8px; border-radius:5px; background:rgba(16,185,129,.2); color:#34d399; font-size:11px; font-weight:700">🎯 ${escapeHtml(r.target_account_name)}</span>` : '')}
            ${isVerifiedPub && actualPubAt ? `<span style="flex:none; padding:2px 8px; border-radius:5px; background:rgba(34,197,94,.22); color:#22c55e; font-size:11px; font-weight:800; font-family:ui-monospace,Menlo,Consolas,monospace">📅 平台发布时间: ${escapeHtml(actualPubAt)}</span>` : ''}
            ${isPlatformSched && schedTime ? `<span style="flex:none; padding:2px 8px; border-radius:5px; background:rgba(245,158,11,.22); color:#fbbf24; font-size:11px; font-weight:800; font-family:ui-monospace,Menlo,Consolas,monospace">🕒 预定发布: ${escapeHtml(schedTime)}</span>` : ''}
            ${!isVerifiedPub && !isPlatformSched && (r.publish_time || (boundAccounts[0]?.publish_time)) ? `<span style="flex:none; padding:2px 8px; border-radius:5px; background:rgba(56,189,248,.2); color:#38bdf8; font-size:11px; font-weight:800; font-family:ui-monospace,Menlo,Consolas,monospace">🕒 预设排期: ${escapeHtml(r.publish_time || boundAccounts[0]?.publish_time)}</span>` : ''}
            <span style="flex:none; padding:2px 8px; border-radius:5px; background:rgba(34,211,238,.22); color:#22d3ee; font-size:11px; font-weight:800; font-family:ui-monospace,Menlo,Consolas,monospace">🎬 合成时间：${escapeHtml(synthTime)}</span>
          </div>
        </div>` : ''}
      ${matrixDistHtml}
      <div class="vpc-actions">${actionsHtml}</div>
      <div class="vpc-copybar" style="margin-top:6px">${copyHtml}</div>
      ${guardHtml}
      ${r.success && r.video_path && !fileMissing && r.publish_eligible !== false && !r.review_required ? `
      <div class="vpc-section publish">
        <label style="display:flex; align-items:center; gap:5px; font-size:12px; cursor:pointer">
          <input type="checkbox" class="fastmix-publish-select" data-result-index="${idx}" ${isAlreadyHandled ? '' : 'checked'}>
          <b style="color:#047857">选择批量发布</b>
          <span class="dim" style="font-size:11px">（仅供人工点击批量浏览器发布）</span>
          ${isVerifiedPub ? '<span style="font-size:11px;color:#10b981;font-weight:700">✅ 平台已发布，默认不勾</span>' : (isPlatformSched ? '<span style="font-size:11px;color:#f59e0b;font-weight:700">🕒 平台定时中，默认不勾</span>' : (pubs.length ? '<span style="font-size:11px;color:#fbbf24;font-weight:700">⚠️ 已发布过，默认不勾</span>' : ''))}
        </label>
        <div style="margin-top:6px">
          <button class="btn btn-primary btn-small" style="background:linear-gradient(135deg,#10b981,#059669)" data-result-index="${idx}" data-action="browser-publish" title="发布统一在「成片快速发布与排期」里做">🚀 去发布排期</button>
        </div>
      </div>` : ''}
      ${_fastMixAdvisoryHtml(r)}
    </div>`;
  }).join('');
  safeSetHTML(box, html);
  if (typeof highlightStudioFocus === 'function' && window.STUDIO_FOCUS) {
    setTimeout(() => highlightStudioFocus(window.STUDIO_FOCUS), 200);
  }
  // 批量给 video 预览 src 挂 token：原生「⋮ → 下载」复用该 URL 时能直接通过鉴权下载
  fastMixAttachPreviewTokens(box, results);
  // 渲染并挂载待发布批次排期清单卡片
  fastMixRenderBatchPublishCard(box, results);
  // 监听选择框变化，动态同步刷新待发布清单排版与计数
  box.querySelectorAll('.fastmix-publish-select').forEach(cb => {
    cb.addEventListener('change', () => {
      fastMixRenderBatchPublishCard(box, results);
    });
  });
  box.querySelectorAll('button[data-result-index][data-action]').forEach(btn => {
    btn.addEventListener('click', async (e) => {
      e.preventDefault();
      e.stopPropagation();
      const index = Number(btn.dataset.resultIndex);
      const item = results[index];
      const action = btn.dataset.action;
      if (!item || !action) return;
      if (action === 'open') {
        if (!item.video_path) return;
        const res = await api('open_folder', {path: item.video_path});
        if (res && !res.success) showToast(res.error || '打开失败', 'error');
        else if (res && res.warning) showToast(res.warning, 'warning');
        return;
      }
      if (action === 'download') {
        if (!item.video_path) return;
        btn.disabled = true;
        const oldText = btn.innerHTML;
        safeSetHTML(btn, '<span class="spinner"></span> 下载中...');
        try {
          const res = await api('media_download_link', {path: item.video_path});
          if (res && res.success && res.url) {
            const a = document.createElement('a');
            a.href = res.url;
            a.download = res.name || '';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            showToast('已开始下载', 'success');
          } else {
            showToast((res && res.error) || '生成下载链接失败', 'error');
          }
        } catch (e) {
          showToast('下载异常：' + (e.message || e), 'error');
        } finally {
          if (btn.isConnected) {
            btn.disabled = false;
            safeSetHTML(btn, oldText);
          }
        }
        return;
      }
      if (action === 'delete-video-artifacts') {
        const msg = item.video_path
          ? '确定要彻底删除该视频及所有制作过程资料与关联台账吗？\n\n⚠️ 物理文件与发布任务记录将被永久删除，不可恢复！'
          : '确定要删除该生成记录与关联任务吗？';
        if (!await confirm(msg)) return;
        btn.disabled = true;
        const oldText = btn.innerHTML;
        safeSetHTML(btn, '<span class="spinner"></span> 彻底删除中...');
        try {
          const res = await api('matrix_delete_video_artifacts', {
            video_path: item.video_path || '',
            title: item.title || item.name || '',
            job_id: item.job_id || jobId || '',
            result_index: item.result_index !== undefined ? item.result_index : index
          });
          if (res && res.success) {
            showToast(res.message || '已彻底删除成片及关联台账', 'success');
            // 从前端内存中彻底移除该条并联动刷新全部视图
            fastMixRemoveVideoFromState(item);
            if (typeof matrixLoadState === 'function') {
              await matrixLoadState();
            }
            fastMixRenderCurrentFilterVideos();
            fastMixRenderTasks();
            fastMixLoadPublishSummary();
            try { if (typeof loadRerenderableJobs === 'function') loadRerenderableJobs(); } catch (_) {}
            _refreshRealShotAfterDelete();
          } else {
            showToast((res && res.error) || '删除失败', 'error');
          }
        } catch (e) {
          showToast('删除异常：' + (e.message || e), 'error');
        } finally {
          if (btn.isConnected) {
            btn.disabled = false;
            safeSetHTML(btn, oldText);
          }
        }
        return;
      }
      if (action === 'rerun-review') {
        btn.disabled = true;
        const oldText = btn.innerHTML;
        safeSetHTML(btn, '<span class="spinner"></span> 重审中...');
        try {
          const res = await api('matrix_rerun_result_review', {job_id: jobId, result_index: index});
          if (!res?.success || !res.item) {
            showToast(res?.error || '重审失败', 'error');
            return;
          }
          results[index] = res.item;
          fastMixRenderResults(results, jobId);
          showToast(res.review?.status || '重审完成', res.item.publish_eligible ? 'success' : 'warning');
        } catch (e) {
          showToast('重审异常：' + (e.message || e), 'error');
        } finally {
          if (btn.isConnected) {
            btn.disabled = false;
            safeSetHTML(btn, oldText);
          }
        }
        return;
      }
      if (action === 'confirm-writeoff') {
        if (!await confirm(`确认这条成片合格并核销其 AI 素材？\n\n《${item.name || item.title || ''}》\n\n核销后该片使用的 AI 素材将从素材库移除（成片保留）。`)) return;
        btn.disabled = true;
        const oldText = btn.innerHTML;
        safeSetHTML(btn, '<span class="spinner"></span> 核销中...');
        try {
          const res = await api('matrix_confirm_mix_qualified', {
            job_id: jobId,
            result_index: index,
            video_path: item.video_path || '',
            selected_materials: item.selected_materials || [],
            title: item.name || item.title || '',
          });
          if (res && res.success) {
            item.quality_confirmed = true;
            item.materials_written_off = true;
            results[index] = item;
            fastMixRenderResults(results, jobId);
            showToast(res.message || '已确认合格并核销素材', 'success');
            try { if (typeof loadPublishableVideos === 'function') loadPublishableVideos(); } catch (_) {}
          } else {
            showToast((res && res.error) || '核销失败', 'error');
          }
        } catch (e) {
          showToast('核销异常：' + (e.message || e), 'error');
        } finally {
          safeSetHTML(btn, oldText);
        }
        return;
      }
      if (action === 'force-release') {
        if (!await confirm(`确认人工放行这条成片？\n\n《${item.name || item.title || ''}》\n\n门禁拦截原因将保留在记录中，放行后可直接排入发布。`)) return;
        btn.disabled = true;
        const oldText = btn.innerHTML;
        safeSetHTML(btn, '<span class="spinner"></span> 放行中...');
        try {
          const res = await api('matrix_force_release_result', {
            job_id: jobId,
            result_index: index,
            note: '辉哥人工放行',
          });
          if (res && res.success) {
            results[index] = res.item;
            fastMixRenderResults(results, jobId);
            showToast(res.message || '已人工放行', 'success');
          } else {
            showToast((res && res.error) || '放行失败', 'error');
          }
        } catch (e) {
          showToast('放行异常：' + (e.message || e), 'error');
        } finally {
          safeSetHTML(btn, oldText);
        }
        return;
      }
      if (action === 'browser-publish') {
        await fastMixBrowserPublish(item, btn);
        return;
      }
      const copyActions = ['copy-title', 'copy-desc', 'copy-topic', 'copy-title-topic'];
      if (!copyActions.includes(action)) return;

      const rawTitle = String(item.title || item.name || '').trim();
      const cleanName = item.name ? String(item.name).replace(/\.[a-zA-Z0-9]+$/, '').replace(/^\d+[\.、\s_-]+/, '').trim() : '';
      const titleText = (item.title ? String(item.title).trim() : cleanName) || rawTitle;
      const descText = String(item.description || item.copywriting || item.first_comment || item.script || item.content || '').trim();
      const topicText = dailyVideoFormatTopics(item.topic || '');
      const titleTopicText = [titleText, topicText].filter(Boolean).join('\n');

      let targetText = '';
      let label = '内容';
      if (action === 'copy-title') {
        targetText = titleText;
        label = '标题';
      } else if (action === 'copy-desc') {
        targetText = descText;
        label = '文案';
      } else if (action === 'copy-topic') {
        targetText = topicText;
        label = '话题';
      } else if (action === 'copy-title-topic') {
        targetText = titleTopicText;
        label = '标题+话题';
      }

      if (!targetText) {
        showToast(`该成片暂无${label}可复制`, 'warning');
        return;
      }

      let copied = false;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        try {
          await navigator.clipboard.writeText(targetText);
          copied = true;
        } catch (err) {
          console.warn('navigator.clipboard.writeText failed, using fallback:', err);
        }
      }
      if (!copied) {
        copied = fallbackCopyText(targetText);
      }

      if (copied) {
        const origText = btn.innerText;
        btn.innerText = '✅ 已复制';
        setTimeout(() => { if (btn.isConnected) btn.innerText = origText; }, 1800);
        showToast(action === 'copy-title-topic' ? '已复制标题+话题，可直接粘贴发布' : `已复制${label}，可用于手动发布`, 'success');
      } else {
        showToast(`复制${label}失败，请手动选取`, 'error');
      }
    });
  });
  // 保存当前结果引用供批量发布使用
  window._fastMixCurrentResults = results;
}

function fastMixAccountNickname(accountId) {
  const acc = (MATRIX_STATE.accounts || []).find(a => String(a.id) === String(accountId));
  return (acc && (acc.nickname || acc.account_name)) || '';
}

async function promptConfirmedAccountName(expectedName) {
  const want = String(expectedName || '').trim();
  // 自动化校核确认（辉哥需求）：系统自动比对并校核确认账号原名，彻底移除弹窗打扰
  if (want) {
    return want;
  }
  return '';
}

async function collectConfirmedAccountNames(accountIds, preferredName) {
  const names = {};
  for (const aid of accountIds || []) {
    const accNick = fastMixAccountNickname(aid);
    const expected = accNick || preferredName;
    if (expected) {
      names[aid] = String(expected).trim();
    } else {
      const found = (MATRIX_STATE.accounts || []).find(a => String(a.id) === String(aid));
      if (found && (found.nickname || found.name)) {
        names[aid] = String(found.nickname || found.name).trim();
      }
    }
  }
  return names;
}

// 浏览器自动发布：把一条成片发布到"账号选择"里勾选的账号（有头 Chrome 串行发布）

// ── 发布反馈持久监听（辉哥铁律：审核拦截/失败必须在工作台界面明确可见，不只落后台日志）──
function fastMixEnsureFeedbackBar(btn, title) {
  let section = btn ? (btn.closest('.vpc-section') || btn.parentElement) : null;
  let bar = section ? section.querySelector('.publish-feedback-bar') : null;
  if (bar) { bar.style.display = 'block'; return bar; }
  if (section) {
    bar = document.createElement('div');
    bar.className = 'publish-feedback-bar';
    section.appendChild(bar);
    bar.style.display = 'block';
    return bar;
  }
  // 无卡片锚点（任务表单条发布等）：使用页面顶部全局反馈区
  let g = document.getElementById('matrixGlobalFeedback');
  if (!g) {
    g = document.createElement('div');
    g.id = 'matrixGlobalFeedback';
    g.style.cssText = 'position:fixed;top:64px;right:20px;width:380px;max-width:92vw;z-index:9999;display:flex;flex-direction:column;gap:8px';
    document.body.appendChild(g);
  }
  bar = g.querySelector(`[data-feedback-title="${CSS.escape(title || '')}"]`);
  if (!bar) {
    bar = document.createElement('div');
    bar.className = 'publish-feedback-bar';
    bar.setAttribute('data-feedback-title', title || '');
    const content = document.createElement('div');
    content.className = 'pfb-content';
    const close = document.createElement('div');
    close.textContent = '✕ 关闭';
    close.style.cssText = 'text-align:right;font-size:11px;cursor:pointer;opacity:.7;margin-top:4px';
    close.onclick = () => bar.remove();
    bar.appendChild(content);
    bar.appendChild(close);
    g.appendChild(bar);
  }
  bar.style.display = 'block';
  return bar;
}
function fastMixRenderFeedback(bar, level, html) {
  if (!bar) return;
  const styles = {
    info:    'background:rgba(56,189,248,.12);border:1px solid rgba(56,189,248,.4);color:#bae6fd',
    success: 'background:rgba(16,185,129,.12);border:1px solid rgba(16,185,129,.45);color:#a7f3d0',
    warn:    'background:rgba(245,158,11,.12);border:1px solid rgba(245,158,11,.45);color:#fde68a',
    error:   'background:rgba(239,68,68,.14);border:1px solid rgba(239,68,68,.55);color:#fecaca',
  };
  bar.setAttribute('data-level', level);
  bar.style.cssText = 'margin-top:8px;padding:8px 10px;border-radius:6px;font-size:12px;line-height:1.7;display:block;' + (styles[level] || styles.info);
  const target = bar.querySelector('.pfb-content') || bar;
  safeSetHTML(target, html);
}
const __fastMixFeedbackWatchers = {};
function fastMixAccountPlatformSlot(accountId) {
  const a = (MATRIX_STATE.accounts || []).find(x => String(x.id) === String(accountId));
  return a ? `${a.platform}${a.slot ?? ''}` : '';
}
async function fastMixStartFeedbackWatch(item, accountIds, btn) {
  const title = item.title || item.name || '';
  if (!title) return;
  // 账号表为空时（如页面刚切到该页签）先加载，保证平台/槽位映射可判定"全部成功"
  if (!(MATRIX_STATE.accounts || []).length && typeof matrixLoadState === 'function') {
    try { await matrixLoadState(); } catch (_) {}
  }
  if (!btn) {
    // 批量发布场景：按标题定位该成片卡片上的发布按钮作为锚点
    const btns = [...document.querySelectorAll('button[data-action="browser-publish"]')];
    btn = btns.find(b => {
      const card = b.closest('.vpc-result-card, .vpc-card') ||
        (b.closest('.vpc-section') || {}).parentElement;
      return card && card.textContent.includes(title);
    }) || null;
  }
  const bar = fastMixEnsureFeedbackBar(btn, title);
  if (!bar) return;
  fastMixRenderFeedback(bar, 'info', '⏳ <b>发布任务已提交</b>：正在进行 Gemini 合规审核（抽帧较久时约需 5–10 分钟）+ Chrome 自动发布，每个账号的结果会实时显示在这里，过程中请勿操作鼠标');
  if (__fastMixFeedbackWatchers[title]) clearInterval(__fastMixFeedbackWatchers[title]);
  const startTs = Date.now() - 20000;
  const wantKeys = new Set((accountIds || []).map(fastMixAccountPlatformSlot).filter(Boolean));
  const okKeys = new Set();
  const shown = new Set();
  let ticks = 0; const MAX_TICKS = 180; // 5s × 180 = 15 分钟（Gemini 抽帧审核实测可达 8 分钟）
  const tipMap = {
    audit_blocked: '👉 <b>视频没有发布出去</b>，这是发布前的合规风控拦截。请按原因修改标题/文案中的违规内容（如「最」「第一」等极限词），重新生成成片后再发布。',
    precheck_blocked: '👉 <b>发布未执行</b>，请按提示处理（如账号名确认、重复发布拦截等）后重新点击发布。',
    engine_error: '👉 <b>发布过程异常</b>，请将该提示反馈给小芋排障后重发。',
    partial: '👉 部分账号未发布，未成功的账号可按原因处理后单独重发。',
  };
  const stageText = { audit_blocked: '❌ 内容合规审核拦截', precheck_blocked: '❌ 发布前置校验未通过', engine_error: '❌ 发布引擎异常', partial: '⚠️ 部分账号未发布' };
  const timer = setInterval(async () => {
    ticks += 1;
    let terminal = false;
    try {
      const res = await api('matrix_browser_publish_records', { limit: 30 });
      const recs = (res && res.records) || [];
      const mine = recs.filter(r => {
        if ((r.title || '') !== title) return false;
        const t = new Date(String(r.ts || '').replace(' ', 'T')).getTime();
        return !isNaN(t) && t >= startTs;
      });
      for (const r of mine) {
        if (r.feedback && !r.success) {
          fastMixRenderFeedback(bar, r.stage === 'partial' ? 'warn' : 'error',
            `<b>${stageText[r.stage] || '❌ 发布失败'}</b><br>📌 ${escapeHtml(r.message || '')}<br>${tipMap[r.stage] || ''}`);
          terminal = true; break;
        }
      }
      if (!terminal) {
        const extraLines = [];
        for (const r of mine) {
          if (!(r.platform === 'douyin' || r.platform === 'wechat')) continue;
          const pName = r.platform === 'wechat' ? '视频号' : '抖音';
          const key = `${r.platform}${r.slot || ''}-${r.success ? 'ok' : 'fail'}-${r.ts}`;
          if (shown.has(key)) continue;
          shown.add(key);
          if (r.success) {
            okKeys.add(`${r.platform}${r.slot || ''}`);
          } else if (!r.backfill) {
            extraLines.push(`⚠️ ${pName}${r.slot || ''} 本次未成功：${escapeHtml(r.message || '')}`);
          }
        }
        const okLines = [...okKeys].map(k => {
          const m = k.match(/^(douyin|wechat)(.*)$/) || [];
          const slot = m[2] || '';
          const pName = k.startsWith('wechat') ? '视频号' : '抖音';
          const r = mine.find(x => `${x.platform}${x.slot || ''}` === k && x.success);
          // 视频号助手详情直链（objectId 含 /，SPA 无法直接打开）不是公开播放链接：
          // 视频号内容只在微信生态传播，网页端只能到助手「作品管理」列表里查看。
          let link = '';
          if (r && r.publish_url && r.platform === 'douyin') {
            link = ` <a href="${escapeHtml(r.publish_url)}" target="_blank" style="color:#6ee7b7;text-decoration:underline">播放链接</a>`;
          } else if (r && r.platform === 'wechat') {
            link = ` <a href="https://channels.weixin.qq.com/platform/post/list" target="_blank" style="color:#6ee7b7;text-decoration:underline">在视频号助手作品管理中查看</a>`;
          }
          const tag = r && r.backfill ? '（延迟补采回执）' : '';
          return `✅ ${pName}${slot} 发布成功${tag}${link}`;
        });
        const all = [...new Set(okLines.concat(extraLines))];
        if (all.length) {
          const done = wantKeys.size && [...wantKeys].every(k => okKeys.has(k));
          fastMixRenderFeedback(bar, done ? 'success' : 'info',
            (done ? '🎉 <b>全部选定账号发布成功</b>' : '⏳ <b>发布进行中</b>') + '<br>' + all.join('<br>'));
          if (done) terminal = true;
        }
      }
    } catch (e) { /* 单次轮询失败不影响后续 */ }
    if (terminal || ticks >= MAX_TICKS) {
      clearInterval(timer); delete __fastMixFeedbackWatchers[title];
      if (ticks >= MAX_TICKS && bar.getAttribute('data-level') === 'info') {
        fastMixRenderFeedback(bar, 'warn', '🕒 发布监听超时（15分钟）：请在下方「发布记录」区域查看最终状态与回执链接。');
      }
    }
  }, 5000);
  __fastMixFeedbackWatchers[title] = timer;
}

// 发布只走「成片快速发布与排期」一个入口：看板上的发布按钮一律跳转过去
async function fastMixGoToDirectPublish() {
  try {
    if (typeof switchFastMixSubTab === 'function' && document.getElementById('fastmix-subtab-publishing')) {
      switchFastMixSubTab('publishing');
    }
  } catch (_) {}
  const panel = document.getElementById('pub-stage-direct');
  if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
  if (typeof showToast === 'function') showToast('发布统一在「成片快速发布与排期」里做：勾选成片 → 确认提交发布', 'info');
  try { if (typeof loadPublishableVideos === 'function') await loadPublishableVideos(); } catch (_) {}
}
window.fastMixGoToDirectPublish = fastMixGoToDirectPublish;

async function fastMixBrowserPublish(item, btn) {
  return fastMixGoToDirectPublish();
}
async function _fastMixBrowserPublishLegacy(item, btn) {
  if (!item || !item.video_path) { showToast('该成片无有效视频路径', 'error'); return; }
  // 源文件已被核销/清理：禁止发布，给出明确去向
  if (item.file_exists === false) {
    const pubs = Array.isArray(item.published_info) ? item.published_info : [];
    const where = pubs.length
      ? `该视频已发布到：${[...new Set(pubs.map(p => p.platform === 'wechat' ? '视频号' : '抖音'))].join('、')}，请勿重复发布。`
      : '成片源文件已被清理，如需发布请先用「重合成」重新出片。';
    showToast(where, 'warning');
    return;
  }
  // 已发布过的成片：明确告知并强确认，防止平台判重
  const pubs0 = Array.isArray(item.published_info) ? item.published_info : [];
  if (pubs0.length) {
    const list = pubs0.map(p => `${p.platform === 'wechat' ? '视频号' : '抖音'} ${(p.published_at || '').slice(0, 10)}`).join('、');
    if (!await confirm(`⚠️ 该视频已发布过：\n${list}\n\n重复发布会被平台判重。确定仍要再次发布吗？`)) return;
  }
  const selectedAccountIds = fastMixSelectedAccountIds();
  const accountIds = fastMixPublishAccountIdsForItem(item, selectedAccountIds);
  if (!accountIds.length) {
    showToast('该视频没有绑定账号，请先在上方「发布账号」区勾选发布账号', 'warning');
    return;
  }
  const title = item.title || item.name || '';
  const topic = dailyVideoFormatTopics(item.topic || '') || item.topic || '';
  const accountSource = item.target_account_id
    ? `增长循环绑定账号：${item.target_account_name || item.target_account_id}`
    : `页面勾选账号：${accountIds.length} 个`;
  if (!await confirm(`确认发布这条成片？\n\n《${title}》\n${accountSource}\n\n⚠️ 有头 Chrome 会串行操作各账号后台，过程中请勿操作鼠标键盘。`)) return;
  const names = {};
  for (const aid of accountIds) {
    const expected = item.target_account_name || fastMixAccountNickname(aid);
    const typed = await promptConfirmedAccountName(expected);
    names[aid] = typed || expected || fastMixAccountNickname(aid);
  }
  const oldText = btn ? btn.innerHTML : '';
  safeSetHTML(btn, '<span class="spinner"></span> 发布中...');
  try {
    const res = await api('matrix_browser_publish', {
      video_path: item.video_path, title, topic,
      description: item.description || item.copywriting || '',
      account_ids: accountIds, mode: 'publish',
      ylh_id: item.ylh_id || '',
      confirmed_account_names: names,
      publish_time: item.publish_time || '',
    });
    if (res && res.success) {
      showToast(res.message || '已启动浏览器发布', 'success');
      _schedulePublishTableRefresh();
      fastMixStartFeedbackWatch(item, accountIds, btn);
    } else {
      showToast((res && res.error) || '发布启动失败', 'error');
    }
  } catch (e) {
    showToast('发布请求异常：' + (e.message || e), 'error');
  } finally {
    safeSetHTML(btn, oldText || '▶️ 触发发布到选定账号');
  }
}

// 一键批量发布所有已勾选或待发布的成片到选定账号（串行执行）
// 辉哥需求：ASR生成 3 个视频后，一次性发布到 3 个抖音 + 3 个视频号，不用逐个点；单视频时亦支持一键发布
async function fastMixBatchPublishChecked(triggerBtn = null) {
  return fastMixGoToDirectPublish();
}
async function _fastMixBatchPublishCheckedLegacy(triggerBtn = null) {
  const box = document.getElementById('fastMixResults');
  const btn = (triggerBtn && triggerBtn.nodeType) ? triggerBtn : (document.getElementById('headerBatchPublishBtn') || document.getElementById('batchPublishBtn'));
  const oldText = btn ? btn.innerHTML : '';
  const selectedAccountIds = fastMixSelectedAccountIds();
  // 只处理用户此刻手工勾选的成片；若未手动勾选，自动从全局统一池中采集待发布的有效成片
  let checkedItems = box ? [...box.querySelectorAll('.fastmix-publish-select:checked')]
    .map(cb => {
      const idx = Number(cb.dataset.resultIndex);
      const results = window._fastMixCurrentResults || [];
      const item = results[idx];
      return item && item.success && item.video_path && item.file_exists !== false && item.publish_eligible !== false && !item.review_required ? item : null;
    })
    .filter(Boolean) : [];

  if (!checkedItems.length && typeof fastMixGetUnifiedVideoPool === 'function') {
    const pool = fastMixGetUnifiedVideoPool();
    checkedItems = pool
      .filter(v => v && v.is_pending && v.video_path && v.file_exists !== false && (v.is_partial_pending || (!v.is_verified_published && !v.is_platform_scheduled)))
      .map(v => v.is_partial_pending ? fastMixPartialPendingCopy(v) : (v.raw || v));
  }

  if (!checkedItems.length) {
    showToast('当前没有待发布的成片（所有成片均已发布或处于定时中）', 'info');
    return;
  }

  // 1. 严格过滤：剔除已在平台发布过或处于平台定时中的成片（硬性防重拦截）
  const isItemAlreadyPublished = item => {
    if (item.is_partial_pending) return !(Array.isArray(item.pending_account_ids) && item.pending_account_ids.length);
    if (item.is_verified_published || item.is_platform_scheduled) return true;
    const pubs = Array.isArray(item.published_info) ? item.published_info : [];
    return pubs.some(p => p.is_verified_published || p.is_platform_scheduled || p.status === '已发布' || p.status === '已手动发布' || p.status === '发布成功');
  };
  const alreadyPublishedItems = checkedItems.filter(item => isItemAlreadyPublished(item));
  if (alreadyPublishedItems.length > 0) {
    showToast(`⚠️ 已自动过滤 ${alreadyPublishedItems.length} 个已发布/平台定时中的成片，杜绝重复发布！`, 'warning');
  }
  const cleanItems = checkedItems.filter(item => !isItemAlreadyPublished(item));
  if (!cleanItems.length) {
    showToast('所勾选成片均已发布或处于平台定时中，无需重复提交发布', 'info');
    return;
  }

  // 2. 批内同平台同质视频冲突检测（防止一批内将同源或同质变体视频分发至相同平台）
  const accountMap = new Map((MATRIX_STATE.accounts || []).map(account => [String(account.id), account]));
  const platformSeen = [];
  const batchCollisions = [];

  for (let i = 0; i < cleanItems.length; i++) {
    const item = cleanItems[i];
    const boundAccs = fastMixGetBoundAccountsForItem(item, accountMap);
    const plats = new Set(boundAccs.length ? boundAccs.map(a => isWechatPlatform(a.platform) ? 'wechat' : 'douyin') : ['douyin']);
    const title = item.title || item.name || '';

    let matched = null;
    for (const prev of platformSeen) {
      if (plats.has(prev.platform)) {
        const samePath = item.video_path && prev.video_path && (item.video_path === prev.video_path);
        const simTitle = fastMixIsSimilarTitle(title, prev.title);
        if (samePath || simTitle) {
          matched = { ...prev, reason: samePath ? '同源视频文件' : '文案标题高度同质' };
          break;
        }
      }
    }
    if (matched) {
      batchCollisions.push({
        idx: i,
        item: item,
        prevIdx: matched.idx,
        prevTitle: matched.title,
        currTitle: title,
        platformName: matched.platform === 'wechat' ? '视频号' : '抖音',
        reason: matched.reason
      });
    } else {
      plats.forEach(p => {
        platformSeen.push({ idx: i, platform: p, video_path: item.video_path, title: title });
      });
    }
  }

  let finalItemsToPublish = cleanItems;
  if (batchCollisions.length > 0) {
    const collisionListText = batchCollisions.map(c => `• 第 ${c.idx + 1} 条《${c.currTitle.slice(0, 15)}...》与第 ${c.prevIdx + 1} 条在【${c.platformName}】撞车 (${c.reason})`).join('\n');
    const msg = `🛑 【发布前同平台防重拦截预警】\n检测到当前待发批次中存在 ${batchCollisions.length} 条同平台同质视频：\n${collisionListText}\n\n为保护账号矩阵不被平台判定“低质重复内容搬运”，系统建议自动剔除冲突条目。\n\n点击【确定】：仅发布 ${cleanItems.length - batchCollisions.length} 个互不冲突的优质成片\n点击【取消】：暂不发布，返回工作台手动更换账号或调整标题`;
    if (!await confirm(msg)) {
      return;
    }
    const collisionIndices = new Set(batchCollisions.map(c => c.idx));
    finalItemsToPublish = cleanItems.filter((_, idx) => !collisionIndices.has(idx));
  }

  if (!finalItemsToPublish.length) {
    showToast('无可用非冲突视频发布', 'info');
    return;
  }

  const unresolvedItems = finalItemsToPublish.filter(item =>
    !fastMixPublishAccountIdsForItem(item, selectedAccountIds).length
  );
  if (unresolvedItems.length) {
    showToast(`有 ${unresolvedItems.length} 条视频未绑定账号，请先勾选兜底发布账号`, 'warning');
    return;
  }
  const publishMappings = finalItemsToPublish.map((item, index) => {
    const ids = fastMixPublishAccountIdsForItem(item, selectedAccountIds);
    const boundAccs = fastMixGetBoundAccountsForItem(item, accountMap);
    let target = '';
    if (boundAccs.length > 0) {
      target = boundAccs.map(a => `${isWechatPlatform(a.platform) ? '视频号' : '抖音'}·${a.name || a.id}`).join(' + ');
    } else {
      target = item.target_account_name || (ids.length ? `勾选账号 ${ids.length} 个` : '未选账号');
    }
    const sched = item.publish_time ? ` [🕒定时: ${item.publish_time}]` : '';
    return `  ${index + 1}. ${item.title || item.name || `视频${index + 1}`} → ${target}${sched}`;
  });
  const confirmMsg =
`确认批量发布 ${finalItemsToPublish.length} 个成片（已通过发布前同平台严格查重校验）？

发布规则：有绑定走绑定账号；无绑定走页面勾选账号
视频与账号：
${publishMappings.join('\n')}

⚠️ 有头 Chrome 会串行操作，过程中请勿操作鼠标键盘。`;
  if (!await confirm(confirmMsg)) return;

  if (btn) {
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 批量发布中...');
  }

  let successCount = 0;
  let failCount = 0;
  let totalResults = [];

  try {
    for (let i = 0; i < finalItemsToPublish.length; i++) {
      const item = finalItemsToPublish[i];
      const itemAccountIds = fastMixPublishAccountIdsForItem(item, selectedAccountIds);
      const boundAccs = fastMixGetBoundAccountsForItem(item, accountMap);
      const targetLabel = boundAccs.length > 0
        ? boundAccs.map(a => `${isWechatPlatform(a.platform) ? '视频号' : '抖音'}·${a.name || a.id}`).join('、')
        : (item.target_account_name || `${itemAccountIds.length} 个勾选账号`);
      showToast(`正在发布第 ${i+1}/${finalItemsToPublish.length} 个到 ${targetLabel}：${item.title || item.name}`, 'info');
      const names = await collectConfirmedAccountNames(itemAccountIds, boundAccs[0]?.name || item.target_account_name);
      if (!names) { failCount++; continue; }
      const res = await api('matrix_browser_publish', {
        video_path: item.video_path,
        title: item.title || item.name || '',
        topic: item.topic || '',
        description: item.description || item.copywriting || '',
        account_ids: itemAccountIds,
        mode: 'publish',
        ylh_id: item.ylh_id || '',
        confirmed_account_names: names,
        publish_time: item.publish_time || '',
        collection_name: item.collection_name || '',
        task_id: item.task_id || '',
      });

      if (res && res.success) {
        successCount++;
        if (res.results) totalResults = totalResults.concat(res.results);
        fastMixStartFeedbackWatch(item, itemAccountIds, null);
      } else {
        failCount++;
      }

      // 每个发布之间间隔几秒，避免操作过快
      if (i < finalItemsToPublish.length - 1) {
        await new Promise(resolve => setTimeout(resolve, 8000));
      }
    }

    const summary = `批量发布完成：${successCount}/${finalItemsToPublish.length} 个启动成功${failCount > 0 ? `，${failCount} 个失败` : ''}`;
    showToast(summary, successCount > 0 ? 'success' : 'error');
    _schedulePublishTableRefresh();
  } catch (e) {
    showToast('批量发布异常：' + (e.message || e), 'error');
  } finally {
    if (btn && btn.isConnected) {
      btn.disabled = false;
      const checkedCount = [...box.querySelectorAll('.fastmix-publish-select:checked')].filter(cb => {
        const idx = Number(cb.dataset.resultIndex);
        const results = window._fastMixCurrentResults || [];
        const item = results[idx];
        return item && item.success && item.video_path;
      }).length;
      safeSetHTML(btn, oldText || (checkedCount > 1 ? `▶️ 一键批量发布 ${checkedCount} 个视频` : '▶️ 一键发布'));
    }
  }
}
window.fastMixBatchPublishChecked = fastMixBatchPublishChecked;

// 一键批量合格核销所有成片并彻底核销 AI 素材（从素材库清理并写入永久黑名单）
async function fastMixBatchConfirmWriteoff(triggerBtn = null) {
  const box = document.getElementById('fastMixResults');
  const btn = (triggerBtn && triggerBtn.nodeType) ? triggerBtn : (document.getElementById('headerConfirmWriteoffBtn') || document.getElementById('batchConfirmWriteoffBtn'));
  const oldText = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 核销中...');
  }
  try {
    // 1. 优先提取当前勾选的成片视频路径；若未勾选则采集全部当前展示或未核销的成片视频路径
    let videoPaths = [];
    if (box) {
      const checkedCbs = [...box.querySelectorAll('.fastmix-publish-select:checked')];
      if (checkedCbs.length) {
        videoPaths = checkedCbs.map(cb => {
          const idx = Number(cb.dataset.resultIndex);
          const item = (window._fastMixCurrentResults || [])[idx];
          return item && item.video_path ? String(item.video_path).trim() : '';
        }).filter(Boolean);
      }
    }
    if (!videoPaths.length && Array.isArray(window._fastMixCurrentResults)) {
      videoPaths = window._fastMixCurrentResults
        .filter(r => r && r.video_path && r.success && r.file_exists !== false && !(r.quality_confirmed && r.materials_written_off))
        .map(r => String(r.video_path).trim())
        .filter(Boolean);
    }
    // 若当前展示列表未采集到（例如处于已发布筛选），从全量视频池中捞取待核销视频
    if (!videoPaths.length && typeof fastMixGetUnifiedVideoPool === 'function') {
      videoPaths = fastMixGetUnifiedVideoPool()
        .filter(v => v && v.video_path && !(v.quality_confirmed || v.materials_written_off))
        .map(v => String(v.video_path).trim())
        .filter(Boolean);
    }
    // 保证唯一去重
    videoPaths = [...new Set(videoPaths)];

    showToast(`正在批量合格核销 ${videoPaths.length ? videoPaths.length + ' 部' : '所有'} 成片并彻底核销其 AI 素材...`, 'info');
    const res = await api('matrix_batch_confirm_qualified', { video_paths: videoPaths });
    if (res && res.success) {
      showToast(res.message || '已成功完成全部成片的合格核销', 'success');
      // 2. 内存状态即时打标，让界面无需等待网络即刻响应
      if (Array.isArray(window._fastMixCurrentResults)) {
        window._fastMixCurrentResults.forEach(r => {
          if (!r) return;
          if (!videoPaths.length || videoPaths.includes(String(r.video_path || '').trim())) {
            r.quality_confirmed = true;
            r.materials_written_off = true;
          }
        });
      }
      // 3. 重新拉取完整后端状态并重新渲染视图
      if (typeof matrixLoadState === 'function') {
        await matrixLoadState();
      }
      if (typeof fastMixLoadPublishSummary === 'function') {
        await fastMixLoadPublishSummary();
      } else if (typeof fastMixRenderCurrentFilterVideos === 'function') {
        fastMixRenderCurrentFilterVideos();
      }
    } else {
      showToast((res && res.error) || '批量核销失败', 'error');
    }
  } catch (e) {
    showToast('批量核销异常: ' + (e.message || e), 'error');
  } finally {
    if (btn && btn.isConnected) {
      btn.disabled = false;
      safeSetHTML(btn, oldText || '✅ 一键核销');
    }
  }
}
window.fastMixBatchConfirmWriteoff = fastMixBatchConfirmWriteoff;

// ⚡ 一键智能紧凑重排：向前收拢空档，填补已删除排期
async function fastMixCompactReschedule(triggerBtn = null) {
  const btn = (triggerBtn && triggerBtn.nodeType) ? triggerBtn : document.getElementById('batchCompactScheduleBtn');
  const oldText = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 智能重排中...');
  }
  try {
    showToast('正在排查排期空档，智能向前收拢待发布视频...', 'info');
    const res = await api('matrix_compact_schedule_times', {});
    if (res && res.success) {
      const changed = res.changed_count || 0;
      const count = res.count || 0;
      if (changed > 0) {
        showToast(`⚡ 智能紧凑重排完成！已将 ${changed} 个待发布视频向前收拢至最早黄金流量时段`, 'success');
      } else {
        showToast(`当前排期已是最紧凑状态（共 ${count} 个待发布视频，无前序空档）`, 'info');
      }

      // 清空前端成片对象上的旧 publish_time 缓存，强制采用后端返回的最新排期
      if (Array.isArray(window._fastMixCurrentResults)) {
        const detailMap = new Map((res.details || []).map(d => [String(d.id), d.new_time]));
        const titleMap = new Map((res.details || []).map(d => [(d.title || '').trim(), d.new_time]));
        window._fastMixCurrentResults.forEach(r => {
          if (!r) return;
          const tid = String(r.id || r.task_id || '');
          const tt = (r.name || r.title || '').trim();
          if (detailMap.has(tid)) {
            r.publish_time = detailMap.get(tid);
          } else if (titleMap.has(tt)) {
            r.publish_time = titleMap.get(tt);
          }
        });
      }

      // 重新拉取完整后端状态并重新渲染视图
      if (typeof matrixLoadState === 'function') {
        await matrixLoadState();
      }
      if (typeof fastMixLoadPublishSummary === 'function') {
        await fastMixLoadPublishSummary();
      } else if (typeof fastMixRenderCurrentFilterVideos === 'function') {
        fastMixRenderCurrentFilterVideos();
      }
    } else {
      showToast((res && res.error) || '智能紧凑重排失败', 'error');
    }
  } catch (e) {
    showToast('智能紧凑重排异常: ' + (e.message || e), 'error');
  } finally {
    if (btn && btn.isConnected) {
      btn.disabled = false;
      safeSetHTML(btn, oldText || '⚡ 智能紧凑重排(补齐空档)');
    }
  }
}
window.fastMixCompactReschedule = fastMixCompactReschedule;

// 一键批量重新发布所有发布失败的成片
// 人工浏览器发布失败后一键补发布
async function fastMixBatchPublishFailed(triggerBtn = null) {
  return fastMixGoToDirectPublish();
}
async function _fastMixBatchPublishFailedLegacy(triggerBtn = null) {
  const box = document.getElementById('fastMixResults');
  const btn = (triggerBtn && triggerBtn.nodeType) ? triggerBtn : (document.getElementById('headerPublishFailedBtn') || document.getElementById('batchPublishFailedBtn'));
  const oldText = btn ? btn.innerHTML : '';

  // 采集成片候选池：优先从全局统一成片池取，避免因当前筛选视图不是“发布失败”导致找不到失败成片
  let allPoolItems = [];
  if (typeof fastMixGetUnifiedVideoPool === 'function') {
    allPoolItems = fastMixGetUnifiedVideoPool().map(v => v.raw || v).filter(item => item && (item.success !== false) && item.video_path);
  }
  if (!allPoolItems.length) {
    allPoolItems = (window._fastMixCurrentResults || []).filter(item => item && (item.success !== false) && item.video_path);
  }

  let summary;
  try {
    const res = await api('matrix_publish_summary', {});
    summary = res?.summary || res;
  } catch (e) {
    showToast('读取真实发布记录失败：' + (e.message || e), 'error');
    return;
  }
  if (!summary?.success || !Array.isArray(summary.tasks)) {
    showToast('真实发布任务读取失败，未执行重发', 'error');
    return;
  }
  // 只认后端真实浏览器任务；同一“视频路径+账号”按最新记录判断，后续成功会覆盖早期失败。
  const latestByPair = new Map();
  summary.tasks.forEach(task => {
    if (!task || !task.video_path || !task.account_id) return;
    latestByPair.set(`${task.video_path}::${task.account_id}`, task);
  });

  const poolByPath = new Map();
  allPoolItems.forEach(item => {
    const vp = String(item?.video_path || '').trim();
    if (vp) poolByPath.set(vp, item);
  });

  const failedItems = [];
  const seenPaths = new Set();

  // 找出所有最新状态为失败的任务（按视频去重）
  const failedTasksByPath = new Map();
  latestByPair.forEach(task => {
    const vp = String(task.video_path || '').trim();
    if (!vp) return;
    if (task.status === '浏览器发布失败' || task.status === '发布失败') {
      if (!failedTasksByPath.has(vp)) failedTasksByPath.set(vp, []);
      failedTasksByPath.get(vp).push(task);
    }
  });

  failedTasksByPath.forEach((tasksForPath, vp) => {
    if (seenPaths.has(vp)) return;
    seenPaths.add(vp);
    const poolItem = poolByPath.get(vp);
    const firstTask = tasksForPath[0] || {};
    const item = Object.assign({}, firstTask, poolItem || {}, {
      video_path: vp,
      title: (poolItem && (poolItem.title || poolItem.name)) || firstTask.title || firstTask.video_name || '',
      description: (poolItem && (poolItem.description || poolItem.copywriting)) || firstTask.description || firstTask.copywriting || '',
      topic: (poolItem && poolItem.topic) || firstTask.topic || '',
      publish_time: (poolItem && (poolItem.publish_time || poolItem.scheduled_publish_time)) || firstTask.publish_time || firstTask.scheduled_at || '',
      collection_name: (poolItem && poolItem.collection_name) || firstTask.collection_name || '',
      task_id: firstTask.id || '',
    });
    const failedAccountIds = [...new Set(tasksForPath.map(t => t.account_id).filter(Boolean))];
    if (failedAccountIds.length) {
      failedItems.push({ item, accountIds: failedAccountIds });
    }
  });
  
  if (!failedItems.length) {
    showToast('真实发布记录中没有需要重发的失败视频', 'info');
    return;
  }
  
  const confirmMsg = 
`确认批量重发 ${failedItems.length} 个发布失败的成片？

筛选依据：后端真实发布记录中“视频+账号”的最新状态
失败列表：
${failedItems.map((row, i) => {
  const item = row.item;
  const names = row.accountIds.map(id => {
    const account = (MATRIX_STATE.accounts || []).find(a => String(a.id) === String(id));
    const task = latestByPair.get(`${item.video_path}::${id}`);
    const platform = account?.platform || task?.platform || '';
    return `${platformName(platform)}｜${account?.nickname || id}`;
  });
  return `  ${i+1}. ${item.title || item.name || `视频${i+1}`} → ${names.join('、')}`;
}).join('\n')}

⚠️ 有头 Chrome 会串行操作，过程中请勿操作鼠标键盘。`;
  if (!await confirm(confirmMsg)) return;

  if (btn) {
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 重发失败中...');
  }

  let successCount = 0;
  let failCount = 0;

  try {
    for (let i = 0; i < failedItems.length; i++) {
      const item = failedItems[i].item;
      const itemAccountIds = failedItems[i].accountIds;
      const targetLabel = itemAccountIds.map(id => {
        const account = (MATRIX_STATE.accounts || []).find(a => String(a.id) === String(id));
        const task = latestByPair.get(`${item.video_path}::${id}`);
        const platform = account?.platform || task?.platform || '';
        return `${platformName(platform)}｜${account?.nickname || id}`;
      }).join('、');
      showToast(`正在重发第 ${i+1}/${failedItems.length} 个到 ${targetLabel}：${item.title || item.name}`, 'info');
      const names = await collectConfirmedAccountNames(itemAccountIds);
      if (!names) { failCount++; continue; }
      const res = await api('matrix_browser_publish', {
        video_path: item.video_path,
        title: item.title || item.name || '',
        topic: item.topic || '',
        description: item.description || item.copywriting || '',
        account_ids: itemAccountIds,
        mode: 'publish',
        ylh_id: item.ylh_id || '',
        confirmed_account_names: names,
        publish_time: item.publish_time || '',
        collection_name: item.collection_name || '',
        task_id: item.task_id || '',
      });
      
      if (res && res.success) {
        successCount++;
      } else {
        failCount++;
      }
      
      if (i < failedItems.length - 1) {
        await new Promise(resolve => setTimeout(resolve, 8000));
      }
    }
    
    const summary = `批量重发完成：${successCount}/${failedItems.length} 个启动成功${failCount > 0 ? `，${failCount} 个仍失败` : ''}`;
    showToast(summary, successCount > 0 ? 'success' : 'error');
    _schedulePublishTableRefresh();
  } catch (e) {
    showToast('批量重发异常：' + (e.message || e), 'error');
  } finally {
    if (btn && btn.isConnected) {
      btn.disabled = false;
      safeSetHTML(btn, oldText || '🔄 重发失败');
    }
  }
}
window.fastMixBatchPublishFailed = fastMixBatchPublishFailed;

// 后台发布是串行的，多次延时刷新「发布任务」表，让浏览器发布结果自动浮现（无需手动点刷新）
function _schedulePublishTableRefresh() {
  fastMixStartPublishStatusMonitor();
  const delays = [1000, 5000, 15000, 30000, 60000];
  delays.forEach(ms => setTimeout(() => {
    try { fastMixLoadPublishSummary(); } catch (_) {}
  }, ms));
}

function fastMixRenderBrowserPublishQueue(queue) {
  const box = document.getElementById('fastMixBrowserPublishQueue');
  if (!box) return;
  const waits = Array.isArray(queue?.exposure_waiting) ? queue.exposure_waiting : [];
  const active = queue?.in_flight || null;
  const engineWaiting = Number(queue?.waiting || 0);
  const lines = [];
  waits.forEach(item => {
    const blockers = Array.isArray(item.blocked_by) ? item.blocked_by : [];
    const blockedText = blockers.length
      ? blockers.map(b => {
          const progress = Number(b.target_videos || 0) > 0
            ? ` ${Number(b.completed_videos || 0)}/${Number(b.target_videos || 0)}`
            : '';
          return `${b.account_label || b.platform_label || '曝光任务'}${progress}`;
        }).join('、')
      : '桌面自动化任务';
    lines.push(`⏳ ${item.platform_label || item.platform || ''}${item.slot || ''}《${item.title || ''}》：等待 ${blockedText} 释放，释放后自动发布`);
  });
  if (active) {
    lines.push(`🚀 正在发布：${active.platform === 'wechat' ? '视频号' : '抖音'}${active.slot || ''}《${active.title || ''}》`);
  }
  if (engineWaiting > 0) lines.push(`🕒 后续还有 ${engineWaiting} 个平台/账号在发布引擎中排队`);
  if (!lines.length) {
    box.style.display = 'none';
    box.textContent = '';
    return;
  }
  box.style.display = 'block';
  box.textContent = lines.join('\n');
  box.style.whiteSpace = 'pre-line';
}

function fastMixStartPublishStatusMonitor() {
  if (FAST_MIX_PUBLISH_STATUS_TIMER) return;
  const poll = async () => {
    try {
      const res = await api('matrix_publish_summary', {});
      if (!res?.success) return;
      const data = res.summary || res;
      fastMixRenderBrowserPublishQueue(data.browser_publish_queue || {});
      if (Array.isArray(data.tasks)) {
        MATRIX_STATE.tasks = data.tasks;
        fastMixRenderTasks();
      }
      const queue = data.browser_publish_queue || {};
      const busy = (Array.isArray(queue.exposure_waiting) && queue.exposure_waiting.length)
        || queue.in_flight || Number(queue.waiting || 0) > 0;
      if (!busy && FAST_MIX_PUBLISH_STATUS_TIMER) {
        clearInterval(FAST_MIX_PUBLISH_STATUS_TIMER);
        FAST_MIX_PUBLISH_STATUS_TIMER = null;
      }
    } catch (_) {}
  };
  poll();
  FAST_MIX_PUBLISH_STATUS_TIMER = setInterval(poll, 3000);
}

// ========== AI Generated Materials Manual Confirmation ==========
// Global store for AI generated materials waiting confirmation
let AI_GENERATED_MATERIALS_PENDING = [];

/**
 * Render AI generated materials for manual confirmation
 * @param {Array} materials - Array of {id, url, prompt, path}
 */
function renderAiGeneratedMaterialsConfirmation(materials) {
  AI_GENERATED_MATERIALS_PENDING = materials.map(m => ({...m, confirmed: true}));
  const container = document.getElementById('fastmix_aiGeneratedMaterialsGrid');
  const panel = document.getElementById('fastmix_aiGeneratedConfirmation');
  if (!container || !panel) {
    window.aiGeneratedMaterialsConfirmed = AI_GENERATED_MATERIALS_PENDING;
    return;
  }
  
  safeSetHTML(container, AI_GENERATED_MATERIALS_PENDING.map((mat, idx) => `
    <div style="border:1px solid var(--border); border-radius:8px; padding:8px; background:rgba(255,255,255,0.03);">
      <div style="position:relative; margin-bottom:8px; border-radius:6px; overflow:hidden; aspect-ratio:${mat.aspectRatio || 16/9}; background:var(--card2);">
        ${mat.url ? `<img alt="AI生成素材" src="${mat.url}" style="width:100%; height:100%; object-fit:cover;">` : ''}
        <label style="position:absolute; top:6px; right:6px; cursor:pointer; background:rgba(0,0,0,0.6); border-radius:20px; padding:2px 8px;">
          <input type="checkbox" ${mat.confirmed ? 'checked' : ''} onchange="toggleAiGeneratedMaterial(${idx}, this.checked)">
          <span style="color:white; font-size:12px; margin-left:4px;">使用</span>
        </label>
      </div>
      <div style="font-size:12px; color:var(--dim); line-height:1.4;">${escapeHtml(mat.prompt || 'AI生成素材')}</div>
    </div>
  `).join(''));
  
  panel.style.display = 'block';
}

/**
 * Toggle single AI generated material selection
 */
function toggleAiGeneratedMaterial(index, checked) {
  if (AI_GENERATED_MATERIALS_PENDING[index]) {
    AI_GENERATED_MATERIALS_PENDING[index].confirmed = checked;
  }
}

/**
 * Select all or clear all
 */
function selectAllAiGeneratedMaterials(checked) {
  AI_GENERATED_MATERIALS_PENDING.forEach((mat, idx) => {
    mat.confirmed = checked;
  });
  document.querySelectorAll('#fastmix_aiGeneratedMaterialsGrid input[type="checkbox"]').forEach(checkbox => {
    checkbox.checked = checked;
  });
}

/**
 * Confirm selection and proceed to the next step
 */
function confirmSelectedAiGeneratedMaterials() {
  const confirmed = AI_GENERATED_MATERIALS_PENDING.filter(m => m.confirmed);
  const rejected = AI_GENERATED_MATERIALS_PENDING.filter(m => !m.confirmed);
  
  if (confirmed.length === 0) {
    showToast('请至少勾选一个AI生成素材才能继续', 'warn');
    return;
  }
  
  // Hide confirmation panel, proceed with only confirmed materials
  const panel = document.getElementById('fastmix_aiGeneratedConfirmation');
  if (panel) panel.style.display = 'none';
  
  // Store confirmed materials for the generation pipeline
  window.aiGeneratedMaterialsConfirmed = confirmed;
  showToast(`已确认 ${confirmed.length} 个AI生成素材，${rejected.length} 个已跳过`, 'success');
  
  // Trigger the next step in generation pipeline if available
  if (typeof proceedToVideoGeneration === 'function') {
    proceedToVideoGeneration(confirmed);
  }
}

function matchesFastMixTaskStatusFilter(task, filter, writeoffPool) {
  if (!filter || filter === 'all') return true;
  const s = task.status || '待发布';
  if (filter === '待发布') {
    return s === '待发布' || s === '发布中' || s === '排期中' || s === 'pending';
  }
  if (filter === '已发布') {
    return s === '已发布' || s === '已手动发布' || s === '平台定时发布中';
  }
  if (filter === '平台定时中' || filter === '平台定时发布中') {
    return s === '平台定时发布中';
  }
  if (filter === '平台已发布') {
    return s === '已发布' || s === '已手动发布';
  }
  if (filter === '发布失败') {
    return s === '发布失败' || s === '浏览器发布失败';
  }
  if (filter === '放弃发布') {
    return s === '放弃发布';
  }
  if (filter === '待核销') {
    return fastMixTaskMatchesPendingWriteoff(task, writeoffPool);
  }
  return s === filter;
}

// 任务是否落在「尚未核销」的成片上。成片已核销时，挂在它上面的任务不再算待核销。
function fastMixTaskMatchesPendingWriteoff(task, pool) {
  if (!task) return false;
  const videos = pool || fastMixGetUnifiedVideoPool();
  const vp = task.video_path ? String(task.video_path).trim() : '';
  const title = (task.title || '').trim();
  const related = videos.find(v => {
    const vVp = v.video_path ? String(v.video_path).trim() : '';
    const vTitle = (v.title || '').trim();
    if (vp && vVp && (vp === vVp || vp.endsWith(vVp) || vVp.endsWith(vp))) return true;
    if (title && vTitle && title === vTitle) return true;
    return false;
  });
  if (related) return !(related.quality_confirmed || related.materials_written_off);
  return !(task.quality_confirmed || task.materials_written_off);
}

function updateFastMixFilterOptionLabels() {
  const select = document.getElementById('fastMixTaskStatusFilter');
  if (!select) return;

  const pool = fastMixGetUnifiedVideoPool();
  const allTasks = (MATRIX_STATE.tasks || []).filter(t => {
    if (!t || t.deleted) return false;
    const isPub = t.status === '已发布' || t.status === '已手动发布' || t.status === '平台定时发布中';
    if (!isPub && (t.file_exists === false || (!t.video_path && !t.result_path))) return false;
    return true;
  });

  const pendingVideos = pool.filter(v => v.is_pending).length;
  const pubVideos = pool.filter(v => v.is_verified_published || v.is_platform_scheduled).length;
  const failVideos = pool.filter(v => v.is_failed).length;
  const abandonVideos = pool.filter(v => v.is_abandon).length;
  const totalVideos = pool.length;
  const pendingWriteoff = pool.filter(v => !(v.quality_confirmed || v.materials_written_off)).length;

  let pendingTasks = 0;
  let doneTasks = 0;
  let failTasks = 0;
  let abandonTasks = 0;
  const totalTasks = allTasks.length;

  allTasks.forEach(t => {
    const s = t.status || '待发布';
    if (s === '待发布' || s === '发布中' || s === '排期中' || s === 'pending') pendingTasks++;
    else if (s === '平台定时发布中' || s === '已发布' || s === '已手动发布') doneTasks++;
    else if (s === '发布失败' || s === '浏览器发布失败') failTasks++;
    else if (s === '放弃发布') abandonTasks++;
  });

  const options = [
    { value: 'all', label: `全部成片 (${totalVideos} 部)` },
    { value: '待发布', label: `待发布 (${pendingVideos} 部)` },
    { value: '已发布', label: `已发布/排期 (${pubVideos} 部)` },
    { value: '发布失败', label: `发布失败 (${failVideos} 部)` },
    { value: '放弃发布', label: `放弃发布 (${abandonVideos} 部)` },
    { value: '待核销', label: `待核销 (${pendingWriteoff} 部)` }
  ];

  const currentVal = FAST_MIX_TASK_FILTER || select.value || '待发布';
  select.innerHTML = options.map(opt => `
    <option value="${opt.value}" ${opt.value === currentVal ? 'selected' : ''}>${opt.label}</option>
  `).join('');
  select.value = currentVal;
}

function fastMixRenderTasks() {
  const container = document.getElementById('fastMixPublishTasks');
  if (!container) return;
  updateFastMixFilterOptionLabels();
  let tasks = (MATRIX_STATE.tasks || []).filter(t => {
    if (!t || t.deleted) return false;
    const isPub = t.status === '已发布' || t.status === '已手动发布' || t.status === '平台定时发布中';
    if (!isPub && (t.file_exists === false || (!t.video_path && !t.result_path))) return false;
    return true;
  });
  const sumCountEl = document.getElementById('fastMixTasksSummaryCount');
  if (sumCountEl) {
    sumCountEl.textContent = `共 ${tasks.length} 条分发记录（按账号/平台记录）`;
  }
  if (FAST_MIX_TASK_FILTER !== 'all') {
    const writeoffPool = FAST_MIX_TASK_FILTER === '待核销' ? fastMixGetUnifiedVideoPool() : null;
    tasks = tasks.filter(t => matchesFastMixTaskStatusFilter(t, FAST_MIX_TASK_FILTER, writeoffPool));
  }
  if (!tasks.length) {
    const filterName = FAST_MIX_TASK_FILTER === 'all' ? '' : `「${FAST_MIX_TASK_FILTER}」`;
    safeSetHTML(container, `<table class="matrix-table" style="width:100%"><tbody><tr><td colspan="5" class="empty-hint">暂无${filterName}发布任务</td></tr></tbody></table>`);
    return;
  }
  // Reverse to show newest first
  tasks = tasks.slice().reverse();

  const rowsHtml = tasks.map(t => {
    const taskId = t.id || t.task_id || '';
    const isVerifiedPub = t.status === '已手动发布' || t.status === '已发布';
    const isPlatformSched = t.status === '平台定时发布中';

    // 状态徽章（精准区分平台已发布与平台定时中）
    let statusBadge = '';
    if (isVerifiedPub) {
      statusBadge = `<span style="display:inline-flex;align-items:center;gap:3px;padding:2px 7px;border-radius:4px;font-size:11px;font-weight:700;background:rgba(34,197,94,.12);color:#22c55e;border:1px solid rgba(34,197,94,.3)">✅ 平台已发布</span>`;
    } else if (isPlatformSched) {
      statusBadge = `<span style="display:inline-flex;align-items:center;gap:3px;padding:2px 7px;border-radius:4px;font-size:11px;font-weight:700;background:rgba(245,158,11,.15);color:#f59e0b;border:1px solid rgba(245,158,11,.35)">🕒 平台定时中</span>`;
    } else if (t.status === '发布失败' || t.status === '浏览器发布失败') {
      statusBadge = `<span style="display:inline-flex;align-items:center;gap:3px;padding:2px 7px;border-radius:4px;font-size:11px;font-weight:700;background:rgba(239,68,68,.12);color:#ef4444;border:1px solid rgba(239,68,68,.3)">❌ 发布失败</span>`;
    } else if (t.status === '放弃发布') {
      statusBadge = `<span style="display:inline-flex;align-items:center;gap:3px;padding:2px 7px;border-radius:4px;font-size:11px;font-weight:700;background:rgba(245,158,11,.12);color:#f59e0b;border:1px solid rgba(245,158,11,.3)">⚠️ 放弃发布</span>`;
    } else {
      statusBadge = `<span style="display:inline-flex;align-items:center;gap:3px;padding:2px 7px;border-radius:4px;font-size:11px;font-weight:700;background:rgba(56,189,248,.12);color:#38bdf8;border:1px solid rgba(56,189,248,.3)">⏳ ${escapeHtml(t.status || '待发布')}</span>`;
    }

    const acct = [t.account_name, t.platform].filter(Boolean).join(' · ');
    const when = (t.created_at || t.updated_at || '').slice(0, 16);

    // 时间栏：已发布显示平台实际发布时间；定时任务显示预定发布时间
    let timeHtml = '';
    if (isVerifiedPub) {
      const pubAt = t.published_at || t.updated_at || t.created_at || '';
      timeHtml = `<div style="font-size:11px; color:#22c55e; font-weight:700" title="平台实际发布时间">📅 ${escapeHtml(pubAt.slice(0, 16))}</div>`;
    } else if (isPlatformSched) {
      const schedAt = t.scheduled_publish_time || t.publish_time || t.scheduled_at || '';
      timeHtml = `<div style="font-size:11px; color:#f59e0b; font-weight:700" title="平台预定发布时间">🕒 预定: ${escapeHtml(schedAt.slice(0, 16) || when)}</div>`;
    } else {
      const planAt = t.publish_time || '';
      timeHtml = `<div style="font-size:11px; color:var(--dim)">${escapeHtml(when)}${planAt ? `<br><span style="color:#38bdf8">🕒 建议: ${escapeHtml(planAt.slice(0, 16))}</span>` : ''}</div>`;
    }

    // 标题副信息（ID 与平台定时说明）
    let metaSubtitle = '';
    if (t.video_id) {
      metaSubtitle += `<span style="font-family:monospace;font-size:10px;color:#94a3b8;background:rgba(255,255,255,.05);padding:1px 4px;border-radius:3px">ID: ${escapeHtml(t.video_id)}</span>`;
    }
    if (isPlatformSched) {
      metaSubtitle += `${metaSubtitle ? ' ' : ''}<span style="font-size:10px;color:#f59e0b">未正式发布</span>`;
    }
    // 首评与确权置顶状态徽章
    if (t.first_comment_status === 'verified_and_pinned') {
      metaSubtitle += `${metaSubtitle ? ' ' : ''}<span style="font-size:10px;font-weight:700;color:#c084fc;background:rgba(168,85,247,.15);padding:1px 5px;border-radius:3px;border:1px solid rgba(168,85,247,.35);cursor:pointer" data-action="view-first-comment" data-task-id="${escapeHtml(taskId)}" title="已完成真实性双向核验，首评已成功置顶并注入确权知识库（点击查看详情）">📌 已置顶确权</span>`;
    } else if (t.first_comment) {
      metaSubtitle += `${metaSubtitle ? ' ' : ''}<span style="font-size:10px;font-weight:600;color:#38bdf8;background:rgba(56,189,248,.12);padding:1px 5px;border-radius:3px;border:1px solid rgba(56,189,248,.3);cursor:pointer" data-action="view-first-comment" data-task-id="${escapeHtml(taskId)}" title="已生成强相关首评与引流暗号【${escapeHtml(t.lead_keyword || '线索')}】（点击查看）">💬 强相关首评</span>`;
    }

    // 操作按钮
    let actions = [];
    const isWechat = t.platform === 'wechat';
    if (t.publish_url || (t.result_path && t.result_path.startsWith('http'))) {
      // 视频号助手详情直链无法直接打开（objectId 含 /），网页端只能到作品管理列表查看
      const openUrl = isWechat ? 'https://channels.weixin.qq.com/platform/post/list' : (t.publish_url || t.result_path);
      const btnLabel = isWechat ? '🔗 助手查看' : '🔗 播放';
      const btnTitle = isWechat ? '在视频号助手「作品管理」中查看（视频号内容仅微信生态内可直接播放）' : '在平台打开原视频';
      actions.push(`<button class="btn btn-secondary btn-small" title="${btnTitle}" style="padding:2px 6px; font-size:11px; color:#38bdf8; border-color:#38bdf8" data-action="open-url" data-url="${escapeHtml(openUrl)}">${btnLabel}</button>`);
    } else if (t.result_path) {
      actions.push(`<button class="btn btn-secondary btn-small" title="查看本地预览" style="padding:2px 6px; font-size:11px" data-action="open-url" data-url="${escapeHtml(t.result_path)}">📂</button>`);
    }
    // 强相关首评与确权档案详情按钮
    actions.push(`<button class="btn btn-secondary btn-small" title="查看作品强相关首评、引流暗号与双向确权信息" style="padding:2px 6px; font-size:11px; color:#c084fc; border-color:rgba(168,85,247,.4)" data-action="view-first-comment" data-task-id="${escapeHtml(taskId)}">📌 首评</button>`);

    if (t.status === '待发布') {
      actions.push(`<button class="btn btn-primary btn-small" title="人工浏览器发布" style="padding:2px 8px; font-size:11px" data-action="publish" data-task-id="${escapeHtml(taskId)}">🚀 去发布排期</button>`);
    } else if (t.status === '浏览器发布失败' || t.status === '发布失败') {
      actions.push(`<button class="btn btn-primary btn-small" title="重新通过浏览器发布此视频" style="padding:2px 8px; font-size:11px; background:#ea580c; border-color:#c2410c; color:#fff; font-weight:600" data-action="retry" data-task-id="${escapeHtml(taskId)}">🔄 重新发布</button>`);
    } else if (t.status === '已手动发布' || t.status === '已发布') {
      actions.push(`<button class="btn btn-secondary btn-small" title="再次通过浏览器发布到该账号" style="padding:2px 8px; font-size:11px; opacity:0.85" data-action="retry" data-task-id="${escapeHtml(taskId)}">🔁 重新发布</button>`);
    }

    // 删除按钮
    actions.push(`<button class="btn btn-secondary btn-small" title="删除任务记录（不影响视频文件与平台作品）" style="padding:2px 6px; font-size:11px; border-color:#ef4444; color:#ef4444; margin-left:4px" data-action="delete" data-task-id="${escapeHtml(taskId)}">🗑️ 删除</button>`);

    return `
    <tr>
      <td style="max-width:35%">
        <div style="font-weight:600; color:var(--text); overflow:hidden; text-overflow:ellipsis; white-space:nowrap">${escapeHtml(t.title || '未命名')}</div>
        ${metaSubtitle ? `<div style="margin-top:2px">${metaSubtitle}</div>` : ''}
      </td>
      <td style="width:18%; white-space:nowrap; font-size:11px; color:var(--dim)">${escapeHtml(acct || '-')}</td>
      <td style="width:16%; white-space:nowrap">${timeHtml}</td>
      <td style="width:14%; white-space:nowrap">${statusBadge}</td>
      <td style="width:14%; text-align:right">
        <div style="display:flex; gap:4px; justify-content:flex-end">
          ${actions.join('')}
        </div>
      </td>
    </tr>`;
  }).join('');

  safeSetHTML(container, `
    <div style="max-height: 210px; overflow-y: auto; border:1px solid var(--border); border-radius:6px; background:rgba(0,0,0,.05)">
      <table class="matrix-table" style="width:100%">
        <thead>
          <tr>
            <th style="text-align:left">任务</th>
            <th style="text-align:left">账号/平台</th>
            <th style="text-align:left">时间</th>
            <th style="text-align:left">状态</th>
            <th style="text-align:right">操作</th>
          </tr>
        </thead>
        <tbody>
          ${rowsHtml}
        </tbody>
      </table>
    </div>
  `);

  if (!container.dataset.delegated) {
    container.dataset.delegated = 'true';
    container.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-action]');
      if (!btn) return;
      e.preventDefault();
      e.stopPropagation();
      const action = btn.getAttribute('data-action');
      const taskId = btn.getAttribute('data-task-id');
      const url = btn.getAttribute('data-url');
      if (action === 'open-url' && url) {
        window.open(url, '_blank');
      } else if (action === 'publish' && taskId) {
        fastMixPublishTask(taskId);
      } else if (action === 'retry' && taskId) {
        fastMixRetryPublish(taskId);
      } else if (action === 'delete' && taskId) {
        fastMixDeleteTask(taskId);
      } else if (action === 'view-first-comment' && taskId) {
        fastMixViewFirstComment(taskId);
      }
    });
  }
}

async function fastMixPublishTask(taskId) {
  return fastMixGoToDirectPublish();
}
async function _fastMixPublishTaskLegacy(taskId) {
  const task = (MATRIX_STATE.tasks || []).find(t => (t.id || t.task_id) === taskId);
  if (!task) {
    showToast('待发布任务不存在，请刷新任务列表', 'error');
    return;
  }
  // 容错：如果缺少 account_id，尝试按平台/槽位/账号名自动匹配
  if (!task.account_id && (MATRIX_STATE.accounts || []).length) {
    const matched = (MATRIX_STATE.accounts || []).find(a =>
      (task.account_name && (a.nickname === task.account_name || a.account_name === task.account_name)) ||
      (task.platform && task.slot && String(a.platform).toLowerCase().includes(String(task.platform).toLowerCase()) && String(a.slot) === String(task.slot))
    );
    if (matched) task.account_id = matched.id;
  }
  if (!task.video_path || !task.account_id) {
    showToast('任务缺少视频路径或目标账号', 'error');
    return;
  }
  if (!await confirm(`确认现在通过本机浏览器发布？\n\n${task.title || task.video_name || '未命名视频'}\n${task.account_name || task.platform || ''}\n\n系统不会自动执行，只有本次确认才会启动浏览器。`)) return;
  const typed = await promptConfirmedAccountName(expected) || expected || fastMixAccountNickname(task.account_id);
  if (!typed) { showToast('未找到有效目标账号原名', 'warning'); return; }
  const res = await api('matrix_browser_publish', {
    video_path: task.video_path,
    title: task.title || '',
    topic: task.topic || '',
    description: task.description || task.copywriting || '',
    account_ids: [task.account_id],
    mode: 'publish',
    ylh_id: task.ylh_id || '',
    confirmed_account_name: typed,
    confirmed_account_names: { [task.account_id]: typed },
    publish_time: task.publish_time || task.platform_scheduled_time || task.scheduled_at || '',
  });
  if (!res?.success) {
    showToast(res?.error || '浏览器发布启动失败', 'error');
    return;
  }
  showToast(res.message || '已人工启动浏览器发布', 'success');
  task.status = '发布中';
  fastMixRenderTasks();
  _schedulePublishTableRefresh();
  fastMixStartFeedbackWatch(
    { title: task.title || task.video_name || '', name: task.video_name || '' },
    [task.account_id], null);
  if (typeof fastMixPollBrowserPublishStatus === 'function') {
    fastMixPollBrowserPublishStatus();
  }
}

async function fastMixRetryPublish(taskId) {
  return fastMixGoToDirectPublish();
}
async function _fastMixRetryPublishLegacy(taskId) {
  await fastMixPublishTask(taskId);
}

async function fastMixDeleteTask(taskId) {
  if (!await confirm('确定删除这条发布任务记录吗？\n\n仅删除列表记录，不会删除视频文件，也不影响已发布到平台的作品。')) return;
  try {
    const res = await api('matrix_delete_publish_task', { task_id: taskId });
    if (!res?.success) {
      showToast(res?.error || '删除失败', 'error');
      return;
    }
    showToast(res.message || '删除成功', 'success');
    if (typeof matrixLoadState === 'function') {
      await matrixLoadState();
    } else if (Array.isArray(MATRIX_STATE.tasks)) {
      MATRIX_STATE.tasks = MATRIX_STATE.tasks.filter(t => (t.id || t.task_id) !== taskId);
    }
    fastMixRenderTasks();
    fastMixRenderPublishSummary();
    fastMixRenderCurrentFilterVideos();
  } catch(e) {
    showToast('请求失败', 'error');
  }
}

function fastMixSetTaskFilter(status) {
  FAST_MIX_TASK_FILTER = status || '待发布';
  const select = document.getElementById('fastMixTaskStatusFilter');
  if (select && select.value !== FAST_MIX_TASK_FILTER) {
    select.value = FAST_MIX_TASK_FILTER;
  }
  fastMixRenderTasks();
  fastMixRenderCurrentFilterVideos();
  // 联动高亮汇总卡片
  const summaryBox = document.getElementById('fastMixPublishSummaryCards');
  if (summaryBox) {
    summaryBox.querySelectorAll('.metric-card[data-filter]').forEach(card => {
      const f = card.getAttribute('data-filter');
      const isActive = (f === FAST_MIX_TASK_FILTER);
      card.style.borderColor = isActive ? '#38bdf8' : 'var(--border)';
      card.style.background = isActive ? 'rgba(56,189,248,.12)' : '';
      const labelDiv = card.firstElementChild;
      if (labelDiv) {
        labelDiv.style.color = isActive ? '#38bdf8' : 'var(--dim)';
        labelDiv.style.fontWeight = isActive ? '600' : '400';
      }
    });
  }
}

function fastMixRenderPublishSummary(data) {
  const box = document.getElementById('fastMixPublishSummaryCards');
  if (!box) return;

  const pool = fastMixGetUnifiedVideoPool();
  const allTasks = MATRIX_STATE.tasks || [];

  const pendingVideos = pool.filter(v => v.is_pending).length;
  const pubVideos = pool.filter(v => v.is_verified_published || v.is_platform_scheduled).length;
  const failVideos = pool.filter(v => v.is_failed).length;
  const abandonVideos = pool.filter(v => v.is_abandon).length;
  const totalVideos = pool.length;
  const pendingWriteoff = pool.filter(v => !(v.quality_confirmed || v.materials_written_off)).length;

  let pendingTasks = 0;
  let doneTasks = 0;
  let failTasks = 0;
  let abandonTasks = 0;
  const totalTasks = allTasks.length;

  allTasks.forEach(t => {
    const s = t.status || '待发布';
    if (s === '待发布' || s === '发布中' || s === '排期中' || s === 'pending') pendingTasks++;
    else if (s === '已发布' || s === '已手动发布' || s === '平台定时发布中') doneTasks++;
    else if (s === '发布失败' || s === '浏览器发布失败') failTasks++;
    else if (s === '放弃发布') abandonTasks++;
  });

  const metrics = data?.metrics_total || {};

  const cards = [
    { label: '全部成片', value: `${totalVideos} 部`, sub: '', filter: 'all' },
    { label: '待发布', value: `${pendingVideos} 部`, sub: '', filter: '待发布' },
    { label: '已发布/排期', value: `${pubVideos} 部`, sub: '', filter: '已发布' },
    { label: '发布失败', value: `${failVideos} 部`, sub: '', filter: '发布失败' },
    { label: '放弃发布', value: `${abandonVideos} 部`, sub: '', filter: '放弃发布' },
    { label: '待核销数量', value: `${pendingWriteoff} 部`, sub: '', filter: '待核销' },
    { label: '咨询线索', value: Number(metrics.consults || 0).toLocaleString(), sub: '', filter: null },
  ];

  safeSetHTML(box, cards.map(c => {
    const isClickable = !!c.filter;
    const isActive = c.filter && (FAST_MIX_TASK_FILTER === c.filter);
    const borderStyle = isActive ? 'border:1px solid #38bdf8; background:rgba(56,189,248,.12); box-shadow:0 0 10px rgba(56,189,248,.2);' : 'border:1px solid var(--border);';
    const cursorStyle = isClickable ? 'cursor:pointer;' : '';
    const clickAttr = isClickable ? `data-filter="${c.filter}" title="点击按「${c.label}」筛选"` : '';
    return `
      <div class="metric-card" style="padding:10px 12px; ${borderStyle} ${cursorStyle} transition:all .15s" ${clickAttr}>
        <div style="font-size:12px;color:${isActive ? '#38bdf8' : 'var(--dim)'};font-weight:${isActive ? '600' : '400'}">${escapeHtml(c.label)}</div>
        <div style="font-size:18px;font-weight:700;color:${isActive ? '#38bdf8' : 'var(--text)'};margin-top:3px;white-space:nowrap">${escapeHtml(String(c.value))}</div>
        ${c.sub ? `<div style="font-size:11px;color:${isActive ? '#7dd3fc' : 'var(--dim)'};margin-top:2px">${escapeHtml(c.sub)}</div>` : ''}
      </div>
    `;
  }).join(''));

  if (!box.dataset.delegated) {
    box.dataset.delegated = 'true';
    box.addEventListener('click', (e) => {
      const card = e.target.closest('.metric-card[data-filter]');
      if (card) {
        const filter = card.getAttribute('data-filter');
        if (filter) {
          fastMixSetTaskFilter(filter);
        }
      }
    });
  }

  updateFastMixFilterOptionLabels();
}

async function fastMixLoadPublishSummary(btn = null) {
  const box = document.getElementById('fastMixPublishSummaryCards');
  if (!box) return;
  const oldText = btn?.innerHTML || '';
  safeSetHTML(btn, '<span class="spinner"></span> 刷新中...');
  try {
    const res = await api('matrix_publish_summary', {});
    if (!res.success) {
      if (btn) showToast(res.error || '发布任务刷新失败', 'error');
      return;
    }
    const data = res.summary || res;
    if (Array.isArray(data.tasks)) {
      MATRIX_STATE.tasks = data.tasks;
    }
    if (data.account_publish_overview && Array.isArray(data.account_publish_overview.accounts)) {
      MATRIX_STATE.account_publish_overview = data.account_publish_overview;
    }
    fastMixRenderPublishSummary(data);
    fastMixRenderBrowserPublishQueue(data.browser_publish_queue || {});
    fastMixRenderTasks();
    fastMixRenderCurrentFilterVideos();
    try { fastMixRenderTaskPreview(); } catch (_) {}
    if (btn) showToast('发布任务已刷新；成片重审请点对应视频的「重审门禁」', 'success');
  } catch (e) {
    console.error('Failed to load publish summary', e);
    if (btn) showToast('发布任务刷新异常：' + (e.message || e), 'error');
  } finally {
    safeSetHTML(btn, oldText);
  }
}

function switchFastMixMaterialMode(mode) {
  if (mode === 'owner') {
    if (typeof goMatrixSub === 'function') goMatrixSub('promo-workflow');
    return;
  }
  const simpleContent = document.getElementById('fastMixMaterialSimpleContent');
  const ownerContent = document.getElementById('fastMixMaterialOwnerContent');
  const simpleBtn = document.getElementById('btnFastMixModeSimple');
  const ownerBtn = document.getElementById('btnFastMixModeOwner');
  if (!simpleContent || !ownerContent || !simpleBtn || !ownerBtn) return;

  simpleContent.style.display = 'none';
  ownerContent.style.display = 'none';
  simpleBtn.className = 'btn btn-secondary btn-small';
  ownerBtn.className = 'btn btn-secondary btn-small';

  if (mode === 'simple') {
    simpleContent.style.display = 'block';
    simpleBtn.className = 'btn btn-primary btn-small';
  } else {
    ownerContent.style.display = 'block';
    ownerBtn.className = 'btn btn-primary btn-small';
  }
}

// ═══════════════════════════════════════════════════════════
// ⚡ 成片快速发布与排期交互控制器 (Direct FastMix Publish)
// ═══════════════════════════════════════════════════════════
let DIRECT_PUB_VIDEOS = [];
let DIRECT_PUB_ACCOUNTS = [];

// 📜 F3（2026-09-24 审计整改）：历史发布回执——真实浏览器发布留痕，只读全量可视
// 📜 F3：历史发布回执——按最终状态智能收敛，隐藏过程冗余重试，展示最终结果与失败重试方式
window.__pubReceiptRecordsMap = window.__pubReceiptRecordsMap || {};

async function loadPublishReceiptHistory() {
  const wrap = document.getElementById('pubReceiptTableWrap');
  if (!wrap) return;
  safeSetHTML(wrap, '<div style="text-align:center;color:var(--dim);padding:16px;font-size:12px">正在加载历史发布回执…</div>');
  try {
    const fStatus = (document.getElementById('pubReceiptFilter') || {}).value || 'all';
    const fPlat = (document.getElementById('pubReceiptPlatform') || {}).value || 'all';
    const isRaw = fStatus === 'raw';

    const res = await api('matrix_browser_publish_records', { limit: 200, final_only: !isRaw });
    if (!res || !res.success) {
      safeSetHTML(wrap, '<div style="text-align:center;color:#f87171;padding:16px;font-size:12px">加载失败：' + escapeHtml(res ? res.error : '网络异常') + '</div>');
      return;
    }

    let allRecs = isRaw ? (res.raw_records || res.records || []) : (res.final_records || res.records || []);
    let recs = [...allRecs];

    if (fPlat !== 'all') recs = recs.filter(r => r.platform === fPlat);
    if (fStatus === 'success') recs = recs.filter(r => r.success);
    if (fStatus === 'fail') recs = recs.filter(r => !r.success);

    const okN = allRecs.filter(r => r.success).length;
    const failN = allRecs.length - okN;
    const sum = document.getElementById('pubReceiptSummary');
    if (sum) {
      if (isRaw) {
        sum.textContent = `共 ${allRecs.length} 条过程流水（成功 ${okN} / 失败 ${failN}），显示 ${recs.length} 条`;
      } else {
        sum.textContent = `共 ${allRecs.length} 个发布目标（成功 ${okN} / 失败 ${failN}），显示 ${recs.length} 条最终状态`;
      }
    }

    if (!recs.length) {
      safeSetHTML(wrap, '<div style="text-align:center;color:var(--dim);padding:16px;font-size:12px">没有符合条件的记录</div>');
      return;
    }

    window.__pubReceiptRecordsMap = {};
    const platName = p => p === 'wechat' ? '视频号' : (p === 'douyin' ? '抖音' : (p || '-'));

    const rows = recs.map((r, idx) => {
      const recKey = 'rec_' + idx + '_' + (r.platform || '') + (r.slot || '');
      window.__pubReceiptRecordsMap[recKey] = r;

      const blocked = r.blocked_by_duplicate_gate;
      const attCnt = r.attempts_count || 1;
      let badge = '';

      if (blocked) {
        badge = '<span style="color:#b45309;font-weight:700">🚫 认领锁拦截</span>';
      } else if (r.success) {
        const attBadge = attCnt > 1
          ? `<span style="display:inline-block;padding:1px 4px;background:rgba(16,185,129,0.12);color:#10b981;border-radius:3px;font-size:10px;margin-left:4px" title="经历 ${attCnt} 次尝试最终成功（已收敛隐藏过程失败）">第${attCnt}次成功</span>`
          : '';
        badge = `<span style="color:#10b981;font-weight:700">✅ 成功</span>${attBadge}`;
      } else {
        badge = `<span style="color:#f87171;font-weight:700">❌ 失败</span><span style="display:inline-block;padding:1px 5px;background:rgba(239,68,68,0.15);color:#f87171;border-radius:4px;font-size:10px;margin-left:4px;font-weight:600">已尝试 ${attCnt} 次</span>`;
      }

      let receipt = '<span style="color:var(--dim)">—</span>';
      const vidShort = r.video_id ? (String(r.video_id).length > 24 ? String(r.video_id).slice(0, 10) + '…' + String(r.video_id).slice(-6) : String(r.video_id)) : '';
      const vidBadge = r.video_id ? `<span style="display:inline-block;padding:1px 4px;background:rgba(96,165,250,0.12);color:#60a5fa;border-radius:3px;font-family:monospace;font-size:10px;margin-right:4px;cursor:pointer" title="点击复制完整ID: ${escapeHtml(String(r.video_id))}" onclick="navigator.clipboard.writeText('${escapeHtml(String(r.video_id))}');alert('已复制视频ID: ' + '${escapeHtml(String(r.video_id))}')">ID:${escapeHtml(vidShort)}</span>` : '';

      if (r.success && r.publish_url) {
        if (r.platform === 'douyin') {
          receipt = `${vidBadge}<a href="${escapeHtml(r.publish_url)}" target="_blank" style="color:#60a5fa;text-decoration:underline">播放链接↗</a>`;
        } else {
          receipt = `${vidBadge}<a href="https://channels.weixin.qq.com/platform/post/list" target="_blank" style="color:#60a5fa;text-decoration:underline">视频号助手查看↗</a>`;
        }
      } else if (r.success && r.video_id) {
        receipt = vidBadge;
      } else if (!r.success) {
        // 失败状态下提供重新发布操作按钮
        receipt = `<button class="btn btn-primary btn-small" onclick="retryPublishReceipt('${recKey}')" style="padding:2px 8px;font-size:11px;background:#ea580c;border-color:#c2410c;color:#fff;font-weight:600;cursor:pointer" title="重新提交浏览器发布">🔄 重新尝试</button>`;
      }

      const bf = r.backfill ? `<span title="发布当时没拿到平台 ID，${escapeHtml(String(r.backfill_ts || ''))} 事后补采到；左侧时间是原发布时间" style="color:#a78bfa"> ⏰ID补采</span>` : '';

      let noteHtml = '';
      if (r.success) {
        noteHtml = `<span style="color:var(--dim)">${escapeHtml(String(r.message || '发布成功'))}</span>`;
      } else {
        const failReason = r.failure_reason || r.message || '发布未成功';
        const retryMethod = r.retry_method || '检查网络与登录态后重新尝试';
        noteHtml = `<div style="font-size:11px;color:#fca5a5;font-weight:600;line-height:1.4" title="${escapeHtml(failReason)}">❌ 原因: ${escapeHtml(failReason)}</div>
                    <div style="font-size:11px;color:#94a3b8;line-height:1.3;margin-top:2px" title="${escapeHtml(retryMethod)}">👉 方式: ${escapeHtml(retryMethod)}</div>`;
      }

      return `<tr style="border-bottom:1px solid var(--border)">
        <td style="padding:6px 8px;white-space:nowrap;color:var(--dim);font-size:11px">${escapeHtml(String(r.ts || ''))}</td>
        <td style="padding:6px 8px;white-space:nowrap;font-size:11px">${platName(r.platform)}${r.slot ? ' ' + escapeHtml(String(r.slot)) : ''}</td>
        <td style="padding:6px 8px;font-size:11px;max-width:240px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${escapeHtml(String(r.title || ''))}">${escapeHtml(String(r.title || ''))}</td>
        <td style="padding:6px 8px;white-space:nowrap;font-size:11px">${badge}${bf}</td>
        <td style="padding:6px 8px;white-space:nowrap;font-size:11px">${receipt}</td>
        <td style="padding:6px 8px;white-space:nowrap;color:var(--dim);font-size:11px">${r.elapsed != null ? Math.round(r.elapsed) + 's' : '-'}</td>
        <td style="padding:6px 8px;font-size:11px;max-width:320px;overflow:hidden;text-overflow:ellipsis;color:var(--dim)">${noteHtml}</td>
      </tr>`;
    }).join('');

    safeSetHTML(wrap, `<table style="width:100%;border-collapse:collapse;min-width:800px">
      <thead><tr style="background:rgba(148,163,184,.08);position:sticky;top:0">
        <th style="padding:8px;text-align:left;font-size:11px">时间</th>
        <th style="padding:8px;text-align:left;font-size:11px">平台/账号</th>
        <th style="padding:8px;text-align:left;font-size:11px">标题</th>
        <th style="padding:8px;text-align:left;font-size:11px">结果</th>
        <th style="padding:8px;text-align:left;font-size:11px">平台回执</th>
        <th style="padding:8px;text-align:left;font-size:11px">耗时</th>
        <th style="padding:8px;text-align:left;font-size:11px">说明与重试建议</th>
      </tr></thead><tbody>${rows}</tbody></table>`);
  } catch (e) {
    safeSetHTML(wrap, '<div style="text-align:center;color:#f87171;padding:16px;font-size:12px">加载异常：' + escapeHtml(e.message || String(e)) + '</div>');
  }
}

async function retryPublishReceipt(recKey) {
  const rec = (window.__pubReceiptRecordsMap || {})[recKey];
  if (!rec) {
    if (typeof showToast === 'function') showToast('未找到该条回执记录详情', 'error');
    return;
  }
  const pName = rec.platform === 'wechat' ? '视频号' : (rec.platform === 'douyin' ? '抖音' : rec.platform);
  const accName = `${pName} ${rec.slot || ''}`.trim();

  let targetAccountId = '';
  let expectedAccountName = '';
  const accounts = (MATRIX_STATE && MATRIX_STATE.accounts) || [];
  const matched = accounts.find(a => {
    const aP = String(a.platform || '').toLowerCase().includes('wechat') ? 'wechat' : 'douyin';
    return aP === rec.platform && String(a.slot || '').trim() === String(rec.slot || '').trim();
  });
  if (matched) {
    targetAccountId = matched.id;
    expectedAccountName = matched.nickname || matched.account_name || accName;
  } else {
    if (rec.platform === 'douyin') targetAccountId = `dy_yulinghui_${rec.slot === '1' ? 'center' : (rec.slot === '2' ? 'info' : 'consult')}`;
    else if (rec.platform === 'wechat') targetAccountId = `wx_yulinghui_${rec.slot === '1' ? 'center' : (rec.slot === '2' ? 'info' : 'consult')}`;
    expectedAccountName = accName;
  }

  if (!rec.video_path) {
    if (typeof showToast === 'function') showToast('该记录缺少成片视频路径，无法直接重试', 'warning');
    return;
  }

  const promptMsg = `确认重新通过浏览器发布此视频？\n\n标题：${rec.title || '未命名'}\n目标账号：${accName} (${expectedAccountName})\n视频路径：${rec.video_path}`;
  if (typeof confirm === 'function' && !await confirm(promptMsg)) return;

  try {
    if (typeof showToast === 'function') showToast('正在启动重新发布…', 'info');
    const res = await api('matrix_browser_publish', {
      video_path: rec.video_path,
      title: rec.title || '',
      topic: rec.topic || '',
      description: rec.description || rec.copywriting || '',
      account_ids: [targetAccountId],
      mode: 'publish',
      confirmed_account_name: expectedAccountName,
      confirmed_account_names: { [targetAccountId]: expectedAccountName },
      publish_time: rec.publish_time || '',
    });
    if (res && res.success) {
      if (typeof showToast === 'function') showToast(res.message || '已启动重新发布，请观察发布状态', 'success');
      setTimeout(loadPublishReceiptHistory, 1500);
    } else {
      if (typeof showToast === 'function') showToast((res && res.error) || '重新发布启动失败', 'error');
    }
  } catch (err) {
    if (typeof showToast === 'function') showToast('重新发布请求异常: ' + (err.message || err), 'error');
  }
}

async function loadPublishableVideos(btn = null) {
  if (!btn || !(btn instanceof Element)) {
    btn = document.getElementById('btnRefreshPublishableVideos') || document.querySelector('button[onclick*="loadPublishableVideos"]');
  }
  const oldText = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 正在刷新...');
  }
  const container = document.getElementById('directPubVideoList');
  if (container) {
    safeSetHTML(container, '<div style="color:var(--dim); font-size:12px; text-align:center; padding:20px"><span class="spinner"></span> 正在读取已合格核销成片列表...</div>');
  }
  try {
    const res = await api('matrix_list_publishable_videos', { limit: 100, only_qualified: true });
    if (!res || !res.success) {
      if (container) {
        safeSetHTML(container, '<div style="color:#f87171; font-size:12px; text-align:center; padding:20px">加载失败: ' + escapeHtml(res ? res.error : '网络异常') + '</div>');
      }
      if (typeof showToast === 'function') showToast('加载可用成片失败: ' + ((res && res.error) || '网络异常'), 'error');
      return;
    }
    DIRECT_PUB_VIDEOS = fastMixSortVideosByEpisode(res.items || []);
    renderDirectPubVideos();
    if (typeof showToast === 'function') {
      const unpubCount = DIRECT_PUB_VIDEOS.filter(v => !v.is_published && !v.is_platform_scheduled).length;
      showToast(`已刷新可用成片：共 ${DIRECT_PUB_VIDEOS.length} 部（其中 ${unpubCount} 部未发布可勾选）`, 'success');
    }
  } catch (err) {
    if (container) {
      safeSetHTML(container, '<div style="color:#f87171; font-size:12px; text-align:center; padding:20px">读取成片异常: ' + escapeHtml(err ? err.message : '') + '</div>');
    }
    if (typeof showToast === 'function') showToast('读取成片异常: ' + (err.message || err), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      safeSetHTML(btn, oldText || '🔄 刷新可用成片');
    }
  }
}

function onDirectPubFilterToggle() {
  renderDirectPubVideos();
}

// 提取合集与分集数信息（如【延包合集·第1集】-> series="延包合集", episode=1）
function fastMixParseEpisodeInfo(title) {
  title = String(title || '').trim();
  const cnNums = { '一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
                   '十一': 11, '十二': 12, '十三': 13, '十四': 14, '十五': 15, '十六': 16, '十七': 17, '十八': 18, '十九': 19, '二十': 20 };
  let m = title.match(/【([^】]+?)[·\-_/ ]*第([0-9一二三四五六七八九十]+)集】/);
  if (m) {
    const sName = m[1].trim();
    const epRaw = m[2];
    const epNum = /^\d+$/.test(epRaw) ? parseInt(epRaw, 10) : (cnNums[epRaw] || 0);
    return { series: sName, episode: epNum };
  }
  m = title.match(/第([0-9一二三四五六七八九十]+)集/);
  if (m) {
    const epRaw = m[1];
    const epNum = /^\d+$/.test(epRaw) ? parseInt(epRaw, 10) : (cnNums[epRaw] || 0);
    const mSeries = title.match(/【([^】]+)】/);
    return { series: mSeries ? mSeries[1].trim() : '', episode: epNum };
  }
  m = title.match(/(?:EP|ep|Ep)[-_ ]*(\d+)/);
  if (m) {
    return { series: '', episode: parseInt(m[1], 10) };
  }
  return { series: '', episode: 0 };
}

// 合集分集按集数自然递增排序（第1集 -> 第2集 -> ... -> 第N集）
function fastMixSortVideosByEpisode(videos) {
  if (!Array.isArray(videos)) return videos;
  return videos.slice().sort((a, b) => {
    const titleA = (a && (a.title || a.name)) || '';
    const titleB = (b && (b.title || b.name)) || '';
    const epA = fastMixParseEpisodeInfo(titleA);
    const epB = fastMixParseEpisodeInfo(titleB);
    if (epA.series && epB.series && epA.series === epB.series) {
      return epA.episode - epB.episode;
    }
    if (epA.episode > 0 && epB.episode > 0 && (!epA.series || !epB.series || epA.series === epB.series)) {
      return epA.episode - epB.episode;
    }
    return 0;
  });
}

// 发布排期唯一入口：有还没发的预设任务（含只发了部分平台的成片），或从未发布/定时过，才可勾选
function directPubVideoSelectable(v) {
  if (!v) return false;
  if (v.has_pending_preset) return true;
  return !v.is_published && !v.is_platform_scheduled && !(v.busy_platforms && v.busy_platforms.length);
}

function directPubPlatZh(p) {
  return p === 'douyin' ? '抖音' : (p === 'wechat' ? '视频号' : p);
}

function renderDirectPubVideos() {
  const container = document.getElementById('directPubVideoList');
  if (!container) return;
  if (!DIRECT_PUB_VIDEOS || DIRECT_PUB_VIDEOS.length === 0) {
    safeSetHTML(container, '<div style="color:var(--dim); font-size:12px; text-align:center; padding:20px">-- 暂无可发布的「已审核通过且已核销」有效成片视频 --<br><span style="font-size:11px; color:#64748b">请在上方成片列表确认合格核销素材后再进行发布</span></div>');
    updateDirectPubSummary();
    return;
  }

  const onlyUnpubCheck = document.getElementById('directPubOnlyUnpublishedCheck');
  const hidePublished = onlyUnpubCheck ? onlyUnpubCheck.checked : true;

  // 关键铁律：找到第一个未发布且未排期的视频作为初始勾选项
  const firstUnpublishedIdx = DIRECT_PUB_VIDEOS.findIndex(v => directPubVideoSelectable(v));

  let html = '';
  let visibleCount = 0;

  DIRECT_PUB_VIDEOS.forEach((v, idx) => {
    const isPub = Boolean(v.is_published);
    const isSched = Boolean(v.is_platform_scheduled);
    const isPending = Boolean(v.is_pending_publish);

    // 勾选"仅未发布"时隐藏已正式发布或已在平台排期中的成片（避免重复排期冲突）
    if (hidePublished && !directPubVideoSelectable(v)) {
      return;
    }
    visibleCount++;

    const title = v.title || ('成片 #' + (idx + 1));
    const source = v.source_label ? ('[' + v.source_label + '] ') : '';
    const rawTopicStr = String(v.topic || '').trim();
    const topic = rawTopicStr ? (' · ' + (rawTopicStr.startsWith('#') ? rawTopicStr : ('#' + rawTopicStr))) : '';

    // 核心约束：只有真正未发布且未排期的视频才能被勾选！
    const canSelect = directPubVideoSelectable(v);
    const autoTargetId = window.__directPubAutoSelectManualId || '';
    const isChecked = autoTargetId
      ? (canSelect && String(v.manual_id || v.job_id || '') === String(autoTargetId))
      : (canSelect && idx === firstUnpublishedIdx);
    const checkedAttr = isChecked ? 'checked' : '';
    const disabledAttr = !canSelect ? 'disabled' : '';

    const pubs = (Array.isArray(v.published_info) ? v.published_info : []).filter(p => p.is_verified_published || p.status === '已发布' || p.status === '已手动发布' || p.status === '发布成功');
    const pubDesc = pubs.map(p => (p.platform === 'wechat' ? '视频号' : (p.platform === 'douyin' ? '抖音' : p.platform))).filter(Boolean).join('/');

    const schedPubs = (Array.isArray(v.published_info) ? v.published_info : []).filter(p => p.is_platform_scheduled || p.status === '平台定时发布中');
    const schedDesc = schedPubs.map(p => (p.platform === 'wechat' ? '视频号' : (p.platform === 'douyin' ? '抖音' : p.platform)) + (p.scheduled_publish_time ? ' ' + p.scheduled_publish_time : '')).filter(Boolean).join('/');

    let pubBadge = '';
    const presetList = Array.isArray(v.preset_tasks) ? v.preset_tasks : [];
    const presetDesc = presetList.map(t => directPubPlatZh(t.platform) + (t.publish_time ? ' ' + String(t.publish_time).slice(5, 16) : '')).join('、');
    if (v.is_partial_published) {
      const doneDesc = (v.done_platforms || []).map(directPubPlatZh).join('/');
      pubBadge = '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(59,130,246,.18); color:#60a5fa; font-weight:600; border:1px solid rgba(59,130,246,.3)" title="已发或已定时的平台会自动跳过">🧩 ' + escapeHtml(doneDesc) + ' 已发/已定时 · 还差 ' + escapeHtml(presetDesc) + '</span>';
    } else if (presetList.length > 0) {
      pubBadge = '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(16,185,129,.18); color:#10b981; font-weight:600; border:1px solid rgba(16,185,129,.3)" title="排期时沿用预设的账号、标题、文案和时间">已核销·预设 ' + escapeHtml(presetDesc) + '</span>';
    } else if (isPub) {
      pubBadge = '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(239,68,68,.18); color:#f87171; font-weight:600; border:1px solid rgba(239,68,68,.3)" title="该视频已在 ' + escapeHtml(pubDesc || '平台') + ' 成功发布，禁止重复发布">🚫 已发布' + (pubDesc ? ' (' + escapeHtml(pubDesc) + ')' : '') + '</span>';
    } else if (isSched) {
      pubBadge = '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(245,158,11,.18); color:#f59e0b; font-weight:600; border:1px solid rgba(245,158,11,.3)" title="该视频已在平台排期中 (' + escapeHtml(schedDesc) + ')，禁止重复排期">⏱️ 平台排期中' + (schedDesc ? ' (' + escapeHtml(schedDesc) + ')' : '') + '</span>';
    } else if (isPending) {
      pubBadge = '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(59,130,246,.18); color:#60a5fa; font-weight:600; border:1px solid rgba(59,130,246,.3)" title="该视频已在待发布任务队列中">📋 队列待发布</span>';
    } else if (v.is_manual_upload) {
      pubBadge = '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(16,185,129,.22); color:#34d399; font-weight:600; border:1px solid rgba(16,185,129,.4)">📤 手动上传·可发布</span>';
    } else {
      pubBadge = '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(16,185,129,.18); color:#10b981; font-weight:600; border:1px solid rgba(16,185,129,.3)">已合格核销·可发布</span>';
    }

    const cardStyle = !canSelect
      ? 'display:flex; align-items:flex-start; gap:8px; font-size:12px; cursor:not-allowed; opacity:0.65; background:rgba(255,255,255,.01); padding:6px 8px; border-radius:6px; border:1px dashed rgba(239,68,68,.3);'
      : 'display:flex; align-items:flex-start; gap:8px; font-size:12px; cursor:pointer; background:rgba(255,255,255,.03); padding:6px 8px; border-radius:6px; border:1px solid rgba(255,255,255,.06); transition:background .15s';

    const manualActionBtns = v.is_manual_upload
      ? '<button type="button" class="btn-direct-pub-edit" data-action="edit-manual" data-idx="' + idx + '" style="background:none; border:none; padding:0; color:#38bdf8; font-size:10px; cursor:pointer; white-space:nowrap" title="编辑标题/文案/话题">编辑</button>' +
        '<button type="button" class="btn-direct-pub-del" data-action="delete-manual" data-idx="' + idx + '" style="background:none; border:none; padding:0; color:#f87171; font-size:10px; cursor:pointer; white-space:nowrap" title="删除此手动上传视频">删除</button>'
      : '';

    html += '<label class="direct-pub-video-item" style="' + cardStyle + '" title="' + (!canSelect ? '已发布或已排期成片不可勾选' : escapeHtml(title)) + '" data-is-pub="' + (canSelect ? '0' : '1') + '">' +
            '<input type="checkbox" class="direct-pub-video-check" data-idx="' + idx + '" value="' + idx + '" ' + checkedAttr + ' ' + disabledAttr + ' style="margin-top:3px; cursor:' + (!canSelect ? 'not-allowed' : 'pointer') + '">' +
            '<div style="flex:1; min-width:0">' +
              '<div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap">' +
                '<span style="font-weight:600; color:' + (isPub ? '#94a3b8' : 'var(--text)') + '; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:240px" title="' + escapeHtml(title) + '">' + escapeHtml(source + title) + '</span>' +
                pubBadge +
              '</div>' +
              '<div style="font-size:11px; color:var(--dim); margin-top:2px; display:flex; justify-content:space-between; align-items:center; gap:6px">' +
                '<span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap">' + escapeHtml(v.created_at || '') + escapeHtml(topic) + '</span>' +
                '<span style="display:inline-flex; align-items:center; gap:8px; flex-shrink:0">' +
                  manualActionBtns +
                  '<button type="button" class="btn-direct-pub-copy" data-action="view-copy" data-idx="' + idx + '" style="background:none; border:none; padding:0; color:var(--accent); font-size:10px; cursor:pointer; text-decoration:none; white-space:nowrap">查看文案</button>' +
                '</span>' +
              '</div>' +
            '</div>' +
            '</label>';
  });

  if (window.__directPubAutoSelectManualId) {
    window.__directPubAutoSelectManualId = '';
  }

  if (visibleCount === 0) {
    safeSetHTML(container, '<div style="color:var(--dim); font-size:12px; text-align:center; padding:20px">-- 当前所有已合格成片均已成功发布过 --<br><span style="font-size:11px; color:#64748b">取消勾选右上角「仅未发布」可查看历史已发布成片，或重新合成新成片</span></div>');
  } else {
    safeSetHTML(container, html);
  }

  if (!container.dataset.delegated) {
    container.dataset.delegated = 'true';
    container.addEventListener('click', (e) => {
      const editBtn = e.target.closest('[data-action="edit-manual"]');
      if (editBtn) {
        e.preventDefault();
        e.stopPropagation();
        const idx = parseInt(editBtn.getAttribute('data-idx'), 10);
        if (!isNaN(idx)) {
          openDirectPubManualUploadModal(idx);
        }
        return;
      }
      const delBtn = e.target.closest('[data-action="delete-manual"]');
      if (delBtn) {
        e.preventDefault();
        e.stopPropagation();
        const idx = parseInt(delBtn.getAttribute('data-idx'), 10);
        if (!isNaN(idx)) {
          deleteDirectPubManualVideo(idx);
        }
        return;
      }
      const copyBtn = e.target.closest('[data-action="view-copy"]');
      if (copyBtn) {
        e.preventDefault();
        e.stopPropagation();
        const idx = parseInt(copyBtn.getAttribute('data-idx'), 10);
        if (!isNaN(idx)) {
          showDirectPubVideoDetail(idx);
        }
        return;
      }
      const itemLabel = e.target.closest('.direct-pub-video-item');
      if (itemLabel && itemLabel.getAttribute('data-is-pub') === '1') {
        if (e.target.tagName !== 'BUTTON' && e.target.tagName !== 'A') {
          e.preventDefault();
        }
      }
    });

    container.addEventListener('change', (e) => {
      if (e.target.classList.contains('direct-pub-video-check')) {
        onDirectPubVideoCheckChange();
      }
    });
  }

  // 静默预填充向后兼容字段，不自动弹窗也不展开下方占位区
  const detailTargetIdx = firstUnpublishedIdx >= 0 ? firstUnpublishedIdx : 0;
  if (DIRECT_PUB_VIDEOS.length > 0 && DIRECT_PUB_VIDEOS[detailTargetIdx]) {
    const v = DIRECT_PUB_VIDEOS[detailTargetIdx];
    const titleEl = document.getElementById('directPubDetailTitle');
    const copyEl = document.getElementById('directPubDetailCopywriting');
    const pubStatus = directPubVideoSelectable(v) ? ' (已核销·可发布)' : ' (⚠️ 已发布过·不可选)';
    if (titleEl) titleEl.innerText = '🎬 ' + (v.title || '无标题') + pubStatus;
    if (copyEl) copyEl.innerText = v.copywriting || '(该视频无独立文案记录，将使用视频标题作为默认发布文案)';
  }
  updateDirectPubSummary();
}

function directPubSelectAllVideos(selectAll) {
  document.querySelectorAll('.direct-pub-video-check').forEach(ck => {
    if (!ck.disabled) {
      ck.checked = !!selectAll;
    } else {
      ck.checked = false; // 已发布的严禁勾选
    }
  });
  updateDirectPubSummary();
}

function onDirectPubVideoCheckChange() {
  document.querySelectorAll('.direct-pub-video-check:disabled').forEach(ck => {
    ck.checked = false;
  });
  updateDirectPubSummary();
}

function showDirectPubCopywritingModal(idx) {
  if (!DIRECT_PUB_VIDEOS || !DIRECT_PUB_VIDEOS[idx]) return;
  const v = DIRECT_PUB_VIDEOS[idx];

  // 移除既有弹窗（避免重复堆叠）
  closeDirectPubCopyModal();

  const title = v.title || ('成片 #' + (idx + 1));
  const source = v.source_label ? ('[' + v.source_label + '] ') : '';
  const topic = v.topic ? ('#' + v.topic) : '';
  const isPub = !!v.is_published;
  const pubs = Array.isArray(v.published_info) ? v.published_info : [];
  const pubDesc = pubs.map(p => (p.platform === 'wechat' ? '视频号' : (p.platform === 'douyin' ? '抖音' : p.platform))).filter(Boolean).join('/');

  const pubBadge = isPub
    ? `<span style="font-size:11px; padding:2px 8px; border-radius:4px; background:rgba(239,68,68,.18); color:#f87171; font-weight:600; border:1px solid rgba(239,68,68,.3)">🚫 已在平台发布过${pubDesc ? ' (' + escapeHtml(pubDesc) + ')' : ''}</span>`
    : `<span style="font-size:11px; padding:2px 8px; border-radius:4px; background:rgba(16,185,129,.18); color:#10b981; font-weight:600; border:1px solid rgba(16,185,129,.3)">✅ 已合格核销·可发布</span>`;

  const rawCopy = (v.copywriting || v.title || '').trim();
  const copyText = rawCopy || '(该视频无独立文案记录，将使用视频标题作为默认发布文案)';
  const charCount = rawCopy.length;

  const modalHtml = `
    <div id="agriDirectPubCopyModal" style="position:fixed; inset:0; z-index:999999; display:flex; align-items:center; justify-content:center; background:rgba(15,23,42,0.72); backdrop-filter:blur(10px); -webkit-backdrop-filter:blur(10px); padding:20px; box-sizing:border-box">
      <div style="position:relative; width:580px; max-width:min(580px, calc(100vw - 32px)); background:linear-gradient(175deg, #1e293b 0%, #0f172a 100%); border-radius:16px; border:1px solid rgba(255,255,255,0.15); box-shadow:0 25px 60px -12px rgba(0,0,0,0.7), 0 0 30px rgba(59,130,246,0.15); overflow:hidden; display:flex; flex-direction:column; color:#f8fafc; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif">

        <!-- 顶部微光渐变条 -->
        <div style="height:3px; width:100%; background:linear-gradient(90deg, #38bdf8 0%, #3b82f6 50%, #818cf8 100%)"></div>

        <!-- 弹窗头部 -->
        <div style="padding:16px 20px 12px; display:flex; align-items:center; justify-content:space-between; border-bottom:1px solid rgba(255,255,255,0.08)">
          <div style="display:flex; align-items:center; gap:8px">
            <span style="font-size:18px">🎬</span>
            <div>
              <h4 style="margin:0; font-size:15px; font-weight:700; color:#f8fafc">成片发布文案详情</h4>
              <p style="margin:2px 0 0; font-size:11px; color:#94a3b8">发布到抖音/视频号时的核心推荐口播文案</p>
            </div>
          </div>
          <button data-action="close-modal" onclick="closeDirectPubCopyModal()" style="background:rgba(255,255,255,0.08); border:none; color:#94a3b8; cursor:pointer; width:30px; height:30px; border-radius:8px; display:flex; align-items:center; justify-content:center; font-size:14px; transition:all .15s" onmouseover="this.style.background='rgba(239,68,68,0.2)'; this.style.color='#f87171'" onmouseout="this.style.background='rgba(255,255,255,0.08)'; this.style.color='#94a3b8'">✕</button>
        </div>

        <!-- 视频元信息 -->
        <div style="padding:12px 20px 8px; background:rgba(0,0,0,0.2); border-bottom:1px solid rgba(255,255,255,0.05); display:flex; flex-direction:column; gap:6px">
          <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap">
            <span style="font-weight:600; font-size:13px; color:#f8fafc; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:380px" title="${escapeHtml(title)}">${escapeHtml(source + title)}</span>
            ${pubBadge}
          </div>
          <div style="display:flex; align-items:center; gap:12px; font-size:11px; color:#94a3b8; flex-wrap:wrap">
            ${v.created_at ? '<span>⏱️ ' + escapeHtml(v.created_at) + '</span>' : ''}
            ${topic ? '<span style="color:#38bdf8; font-weight:600">' + escapeHtml(topic) + '</span>' : ''}
            <span style="margin-left:auto; background:rgba(56,189,248,0.1); color:#38bdf8; padding:1px 6px; border-radius:4px; font-size:11px; font-weight:600">字数：${charCount} 字</span>
          </div>
        </div>

        <!-- 文案内容主体 -->
        <div style="padding:16px 20px; flex:1; min-height:0; display:flex; flex-direction:column; gap:8px">
          <label style="font-size:12px; font-weight:600; color:#cbd5e1; display:flex; align-items:center; justify-content:space-between">
            <span>📝 文案正文</span>
          </label>
          <div id="directPubModalCopyContent" style="background:rgba(0,0,0,0.35); border:1px solid rgba(255,255,255,0.1); border-radius:8px; padding:12px 14px; font-size:13px; line-height:1.65; color:#f1f5f9; white-space:pre-wrap; word-break:break-word; max-height:240px; overflow-y:auto; user-select:text">${escapeHtml(copyText)}</div>
        </div>

        <!-- 底部操作按钮 -->
        <div style="padding:12px 20px 16px; border-top:1px solid rgba(255,255,255,0.08); background:rgba(0,0,0,0.15); display:flex; justify-content:space-between; align-items:center">
          <span style="font-size:11px; color:#64748b">💡 提示：提交发布时将自动携带此文案</span>
          <div style="display:flex; gap:10px">
            <button id="btnDirectPubCopyText" class="btn btn-primary btn-small" onclick="copyDirectPubText(this)" style="padding:6px 14px; font-size:12px; font-weight:600; background:linear-gradient(135deg,#2563eb,#1d4ed8); border:none; display:flex; align-items:center; gap:4px">
              📋 一键复制文案
            </button>
            <button data-action="close-modal" class="btn btn-secondary btn-small" onclick="closeDirectPubCopyModal()" style="padding:6px 14px; font-size:12px; background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.15); color:#cbd5e1">
              关闭
            </button>
          </div>
        </div>

      </div>
    </div>
  `;

  document.body.insertAdjacentHTML('beforeend', modalHtml);

  // 快捷键支持：ESC 关闭
  const escHandler = (e) => {
    if (e.key === 'Escape') {
      closeDirectPubCopyModal();
      window.removeEventListener('keydown', escHandler);
    }
  };
  window.addEventListener('keydown', escHandler);

  // 显式绑定弹窗内按钮与遮罩点击
  const modalWrap = document.getElementById('agriDirectPubCopyModal');
  if (modalWrap) {
    const copyBtn = modalWrap.querySelector('#btnDirectPubCopyText');
    if (copyBtn) {
      copyBtn.addEventListener('click', (e) => {
        e.preventDefault();
        copyDirectPubText(copyBtn);
      });
    }
    modalWrap.querySelectorAll('[data-action="close-modal"]').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        closeDirectPubCopyModal();
        window.removeEventListener('keydown', escHandler);
      });
    });
    modalWrap.addEventListener('click', (e) => {
      if (e.target === modalWrap) {
        closeDirectPubCopyModal();
        window.removeEventListener('keydown', escHandler);
      }
    });
  }
}

function closeDirectPubCopyModal() {
  const modal = document.getElementById('agriDirectPubCopyModal');
  if (modal) modal.remove();
}

// ═══════════════════════════════════════════════════════════
// 📤 手动上传视频、文案、标题与话题（直接加入排期发布列表）
// ═══════════════════════════════════════════════════════════
let __manualUploadPreviewUrl = '';

function closeDirectPubManualUploadModal() {
  const modal = document.getElementById('agriDirectPubManualUploadModal');
  if (modal) modal.remove();
  if (__manualUploadPreviewUrl) {
    try { URL.revokeObjectURL(__manualUploadPreviewUrl); } catch (e) {}
    __manualUploadPreviewUrl = '';
  }
}

function openDirectPubManualUploadModal(editIdx = null) {
  closeDirectPubManualUploadModal();
  const isEdit = (editIdx !== null && editIdx !== undefined && DIRECT_PUB_VIDEOS && DIRECT_PUB_VIDEOS[editIdx]);
  const editItem = isEdit ? DIRECT_PUB_VIDEOS[editIdx] : null;
  const initTitle = editItem ? (editItem.title || '') : '';
  const initCopy = editItem ? (editItem.copywriting || '') : '';
  const initTopic = editItem ? (editItem.topic || '') : '';

  const quickTopics = ['#农业智库', '#政策解读', '#芋灵辉', '#高标准农田', '#土地流转', '#三农干货'];
  const quickTopicBtns = quickTopics.map(t =>
    `<button type="button" class="manual-quick-topic-btn" data-topic="${t}" style="font-size:11px; padding:2px 8px; border-radius:12px; background:rgba(56,189,248,0.12); border:1px solid rgba(56,189,248,0.3); color:#7dd3fc; cursor:pointer; transition:all .15s">${t}</button>`
  ).join('');

  const fileSectionHtml = isEdit ? `
    <div style="padding:10px 12px; background:rgba(0,0,0,0.25); border:1px solid rgba(255,255,255,0.08); border-radius:8px; font-size:12px; color:#94a3b8">
      🎬 已上传视频：<span style="color:#e2e8f0; font-weight:600">${escapeHtml(editItem.orig_filename || editItem.video_path || '')}</span>
    </div>
  ` : `
    <div style="display:flex; flex-direction:column; gap:6px">
      <label style="font-size:12px; font-weight:600; color:#cbd5e1">🎬 选择视频文件 <span style="color:#f87171">*</span> <span style="font-weight:400; color:#64748b; font-size:11px">（支持 MP4 / MOV / AVI / MKV，最大 500MB）</span></label>
      <div id="manualUploadDropZone" style="border:1.5px dashed rgba(16,185,129,0.45); background:rgba(16,185,129,0.06); border-radius:10px; padding:16px; text-align:center; cursor:pointer; transition:all .15s">
        <input id="manualUploadFileInput" type="file" accept="video/mp4,video/quicktime,video/x-msvideo,video/x-matroska,.mp4,.mov,.avi,.mkv" style="display:none">
        <div id="manualUploadDropHint" style="display:flex; flex-direction:column; align-items:center; gap:4px">
          <span style="font-size:24px">📤</span>
          <span style="font-size:13px; font-weight:600; color:#34d399">点击选择视频文件，或直接拖拽到此处</span>
          <span style="font-size:11px; color:#94a3b8">选择后自动预填标题，支持即时本地预览</span>
        </div>
        <div id="manualUploadFileInfo" style="display:none; text-align:left">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:8px">
            <span id="manualUploadFileName" style="font-size:12px; font-weight:600; color:#f8fafc; overflow:hidden; text-overflow:ellipsis; white-space:nowrap"></span>
            <span id="manualUploadFileSize" style="font-size:11px; color:#34d399; white-space:nowrap"></span>
          </div>
          <video id="manualUploadVideoPreview" controls muted style="width:100%; max-height:150px; border-radius:6px; background:#000; display:block"></video>
        </div>
      </div>
    </div>
  `;

  const modalHtml = `
    <div id="agriDirectPubManualUploadModal" style="position:fixed; inset:0; z-index:999999; display:flex; align-items:center; justify-content:center; background:rgba(15,23,42,0.75); backdrop-filter:blur(10px); -webkit-backdrop-filter:blur(10px); padding:20px; box-sizing:border-box">
      <div style="position:relative; width:620px; max-width:min(620px, calc(100vw - 32px)); max-height:calc(100vh - 36px); background:linear-gradient(175deg, #1e293b 0%, #0f172a 100%); border-radius:16px; border:1px solid rgba(16,185,129,0.32); box-shadow:0 25px 60px -12px rgba(0,0,0,0.75), 0 0 35px rgba(16,185,129,0.15); overflow:hidden; display:flex; flex-direction:column; color:#f8fafc; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif">
        <div style="height:3px; width:100%; background:linear-gradient(90deg, #10b981 0%, #38bdf8 55%, #818cf8 100%)"></div>

        <div style="padding:15px 20px 12px; display:flex; align-items:center; justify-content:space-between; border-bottom:1px solid rgba(255,255,255,0.08)">
          <div style="display:flex; align-items:center; gap:9px">
            <span style="font-size:20px">${isEdit ? '✏️' : '📤'}</span>
            <div>
              <h4 style="margin:0; font-size:15px; font-weight:700; color:#f8fafc">${isEdit ? '编辑手动上传视频信息' : '手动上传视频并加入排期发布'}</h4>
              <p style="margin:2px 0 0; font-size:11px; color:#94a3b8">${isEdit ? '修改标题、发布文案或话题标签，立即同步至待发布队列' : '上传本地成片并填写标题、文案与话题，上传后可立即发布或定时排期'}</p>
            </div>
          </div>
          <button type="button" data-action="close-manual-modal" style="background:rgba(255,255,255,0.08); border:none; color:#94a3b8; cursor:pointer; width:30px; height:30px; border-radius:8px; display:flex; align-items:center; justify-content:center; font-size:14px">✕</button>
        </div>

        <div style="padding:16px 20px; overflow-y:auto; flex:1; display:flex; flex-direction:column; gap:13px">
          ${fileSectionHtml}

          <div style="display:flex; flex-direction:column; gap:5px">
            <label style="font-size:12px; font-weight:600; color:#cbd5e1; display:flex; justify-content:space-between">
              <span>🏷️ 视频标题 <span style="color:#f87171">*</span></span>
              <span id="manualTitleCount" style="font-size:11px; color:#64748b; font-weight:400">${initTitle.length} 字</span>
            </label>
            <input id="manualUploadTitleInput" type="text" value="${escapeHtml(initTitle)}" placeholder="请输入发布标题（例如：2026高标准农田补贴新政解读）" style="width:100%; box-sizing:border-box; padding:9px 12px; border-radius:8px; border:1px solid rgba(255,255,255,0.14); background:rgba(0,0,0,0.32); color:#f8fafc; font-size:13px; outline:none">
          </div>

          <div style="display:flex; flex-direction:column; gap:5px">
            <label style="font-size:12px; font-weight:600; color:#cbd5e1; display:flex; justify-content:space-between">
              <span>📝 发布文案</span>
              <span id="manualCopyCount" style="font-size:11px; color:#64748b; font-weight:400">${initCopy.length} 字</span>
            </label>
            <textarea id="manualUploadCopyInput" rows="4" placeholder="请输入抖音/视频号发布正文文案（支持换行；留空时默认使用视频标题）" style="width:100%; box-sizing:border-box; padding:9px 12px; border-radius:8px; border:1px solid rgba(255,255,255,0.14); background:rgba(0,0,0,0.32); color:#f8fafc; font-size:13px; line-height:1.55; resize:vertical; outline:none">${escapeHtml(initCopy)}</textarea>
          </div>

          <div style="display:flex; flex-direction:column; gap:6px">
            <label style="font-size:12px; font-weight:600; color:#cbd5e1; display:flex; justify-content:space-between">
              <span>#️⃣ 话题标签 <span style="font-weight:400; color:#64748b; font-size:11px">（最多 5 个，用空格或 # 分隔）</span></span>
            </label>
            <input id="manualUploadTopicInput" type="text" value="${escapeHtml(initTopic)}" placeholder="例如：#农业智库 #政策解读 #芋灵辉" style="width:100%; box-sizing:border-box; padding:9px 12px; border-radius:8px; border:1px solid rgba(255,255,255,0.14); background:rgba(0,0,0,0.32); color:#7dd3fc; font-size:13px; outline:none">
            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap">
              <span style="font-size:11px; color:#64748b">快捷添加：</span>
              ${quickTopicBtns}
            </div>
          </div>

          <div id="manualUploadProgressWrap" style="display:none; flex-direction:column; gap:6px; padding:10px 12px; background:rgba(16,185,129,0.08); border:1px solid rgba(16,185,129,0.28); border-radius:8px">
            <div style="display:flex; justify-content:space-between; font-size:12px">
              <span id="manualUploadProgressText" style="color:#34d399; font-weight:600">正在上传视频...</span>
              <span id="manualUploadProgressPct" style="color:#f8fafc; font-weight:700">0%</span>
            </div>
            <div style="height:6px; width:100%; background:rgba(255,255,255,0.1); border-radius:4px; overflow:hidden">
              <div id="manualUploadProgressBar" style="height:100%; width:0%; background:linear-gradient(90deg, #10b981, #38bdf8); transition:width .15s"></div>
            </div>
          </div>
        </div>

        <div style="padding:12px 20px 16px; border-top:1px solid rgba(255,255,255,0.08); background:rgba(0,0,0,0.2); display:flex; justify-content:space-between; align-items:center; gap:10px">
          <span style="font-size:11px; color:#64748b">💡 ${isEdit ? '修改后将直接用于后续发布与排期' : '上传成功后将自动勾选该视频，可直接选账号排期发布'}</span>
          <div style="display:flex; gap:10px">
            <button type="button" data-action="close-manual-modal" class="btn btn-secondary btn-small" style="padding:7px 14px; font-size:12px; background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.15); color:#cbd5e1">取消</button>
            <button type="button" id="btnManualUploadSubmit" class="btn btn-primary btn-small" style="padding:7px 18px; font-size:12px; font-weight:700; background:linear-gradient(135deg,#10b981,#059669); border:none; box-shadow:0 2px 8px rgba(16,185,129,0.35)">${isEdit ? '💾 保存修改' : '📤 上传并加入待发布列表'}</button>
          </div>
        </div>
      </div>
    </div>
  `;

  document.body.insertAdjacentHTML('beforeend', modalHtml);
  const modalWrap = document.getElementById('agriDirectPubManualUploadModal');
  if (!modalWrap) return;

  let selectedFile = null;
  const titleInput = modalWrap.querySelector('#manualUploadTitleInput');
  const copyInput = modalWrap.querySelector('#manualUploadCopyInput');
  const topicInput = modalWrap.querySelector('#manualUploadTopicInput');
  const titleCount = modalWrap.querySelector('#manualTitleCount');
  const copyCount = modalWrap.querySelector('#manualCopyCount');
  const submitBtn = modalWrap.querySelector('#btnManualUploadSubmit');

  const escHandler = (e) => {
    if (e.key === 'Escape') {
      closeDirectPubManualUploadModal();
      window.removeEventListener('keydown', escHandler);
    }
  };
  window.addEventListener('keydown', escHandler);

  modalWrap.querySelectorAll('[data-action="close-manual-modal"]').forEach(btn => {
    btn.addEventListener('click', () => {
      closeDirectPubManualUploadModal();
      window.removeEventListener('keydown', escHandler);
    });
  });
  modalWrap.addEventListener('click', (e) => {
    if (e.target === modalWrap) {
      closeDirectPubManualUploadModal();
      window.removeEventListener('keydown', escHandler);
    }
  });

  if (titleInput && titleCount) {
    titleInput.addEventListener('input', () => { titleCount.textContent = titleInput.value.length + ' 字'; });
  }
  if (copyInput && copyCount) {
    copyInput.addEventListener('input', () => { copyCount.textContent = copyInput.value.length + ' 字'; });
  }

  modalWrap.querySelectorAll('.manual-quick-topic-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      if (!topicInput) return;
      const tag = btn.getAttribute('data-topic') || '';
      const cur = topicInput.value.trim();
      if (!cur) {
        topicInput.value = tag;
      } else if (!cur.includes(tag)) {
        topicInput.value = cur + ' ' + tag;
      }
      topicInput.focus();
    });
  });

  if (!isEdit) {
    const dropZone = modalWrap.querySelector('#manualUploadDropZone');
    const fileInput = modalWrap.querySelector('#manualUploadFileInput');
    const dropHint = modalWrap.querySelector('#manualUploadDropHint');
    const fileInfo = modalWrap.querySelector('#manualUploadFileInfo');
    const fileNameEl = modalWrap.querySelector('#manualUploadFileName');
    const fileSizeEl = modalWrap.querySelector('#manualUploadFileSize');
    const videoPreview = modalWrap.querySelector('#manualUploadVideoPreview');

    const handleFilePicked = (file) => {
      if (!file) return;
      const ext = (file.name.split('.').pop() || '').toLowerCase();
      if (!['mp4', 'mov', 'avi', 'mkv'].includes(ext)) {
        if (typeof showToast === 'function') showToast('仅支持 MP4 / MOV / AVI / MKV 格式视频', 'error');
        return;
      }
      selectedFile = file;
      const sizeMb = (file.size / (1024 * 1024)).toFixed(1);
      if (fileNameEl) fileNameEl.textContent = '🎬 ' + file.name;
      if (fileSizeEl) fileSizeEl.textContent = sizeMb + ' MB';
      if (dropHint) dropHint.style.display = 'none';
      if (fileInfo) fileInfo.style.display = 'block';
      if (videoPreview) {
        if (__manualUploadPreviewUrl) {
          try { URL.revokeObjectURL(__manualUploadPreviewUrl); } catch (e) {}
        }
        __manualUploadPreviewUrl = URL.createObjectURL(file);
        videoPreview.src = __manualUploadPreviewUrl;
      }
      if (titleInput && !titleInput.value.trim()) {
        const stem = file.name.replace(/\.[^.]+$/, '').trim();
        titleInput.value = stem;
        if (titleCount) titleCount.textContent = stem.length + ' 字';
      }
    };

    if (dropZone && fileInput) {
      dropZone.addEventListener('click', (e) => {
        if (e.target.tagName === 'VIDEO') return;
        fileInput.click();
      });
      fileInput.addEventListener('change', () => {
        if (fileInput.files && fileInput.files[0]) handleFilePicked(fileInput.files[0]);
      });
      dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.style.borderColor = '#34d399';
        dropZone.style.background = 'rgba(16,185,129,0.14)';
      });
      dropZone.addEventListener('dragleave', () => {
        dropZone.style.borderColor = 'rgba(16,185,129,0.45)';
        dropZone.style.background = 'rgba(16,185,129,0.06)';
      });
      dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.style.borderColor = 'rgba(16,185,129,0.45)';
        dropZone.style.background = 'rgba(16,185,129,0.06)';
        const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (f) handleFilePicked(f);
      });
    }
  }

  if (submitBtn) {
    submitBtn.addEventListener('click', async () => {
      const titleVal = (titleInput ? titleInput.value : '').trim();
      const copyVal = (copyInput ? copyInput.value : '').trim();
      const topicVal = (topicInput ? topicInput.value : '').trim();

      if (!titleVal) {
        if (typeof showToast === 'function') showToast('请填写视频标题', 'warning');
        if (titleInput) titleInput.focus();
        return;
      }

      if (isEdit) {
        submitBtn.disabled = true;
        submitBtn.textContent = '正在保存...';
        try {
          const res = await api('matrix_update_manual_video', {
            manual_id: editItem.manual_id || editItem.job_id,
            title: titleVal,
            copywriting: copyVal,
            topic: topicVal,
          });
          if (!res || !res.success) {
            throw new Error((res && res.error) || '保存失败');
          }
          window.__directPubAutoSelectManualId = editItem.manual_id || editItem.job_id;
          closeDirectPubManualUploadModal();
          window.removeEventListener('keydown', escHandler);
          if (typeof showToast === 'function') showToast('已更新手动上传视频信息', 'success');
          await loadPublishableVideos();
        } catch (err) {
          if (typeof showToast === 'function') showToast('保存失败: ' + (err.message || err), 'error');
          submitBtn.disabled = false;
          submitBtn.textContent = '💾 保存修改';
        }
        return;
      }

      if (!selectedFile) {
        if (typeof showToast === 'function') showToast('请先选择要上传的视频文件', 'warning');
        return;
      }

      const token = document.querySelector('meta[name="agri-studio-token"]')?.content || '';
      const form = new FormData();
      form.append('file', selectedFile);
      form.append('title', titleVal);
      form.append('copywriting', copyVal);
      form.append('topic', topicVal);
      form.append('_token', token);

      const progWrap = modalWrap.querySelector('#manualUploadProgressWrap');
      const progBar = modalWrap.querySelector('#manualUploadProgressBar');
      const progPct = modalWrap.querySelector('#manualUploadProgressPct');
      const progText = modalWrap.querySelector('#manualUploadProgressText');

      submitBtn.disabled = true;
      submitBtn.textContent = '⏳ 正在上传...';
      if (progWrap) progWrap.style.display = 'flex';

      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/matrix/upload_manual_video', true);
      if (token) xhr.setRequestHeader('X-Agri-Studio-Token', token);

      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable) {
          const pct = Math.min(99, Math.round((ev.loaded / ev.total) * 100));
          if (progBar) progBar.style.width = pct + '%';
          if (progPct) progPct.textContent = pct + '%';
          if (progText) progText.textContent = pct >= 99 ? '正在入库并生成缩略图...' : '正在上传视频...';
        }
      };

      xhr.onload = async () => {
        let res = null;
        try { res = JSON.parse(xhr.responseText || '{}'); } catch (e) {}
        if (xhr.status >= 200 && xhr.status < 300 && res && res.success) {
          if (progBar) progBar.style.width = '100%';
          if (progPct) progPct.textContent = '100%';
          window.__directPubAutoSelectManualId = res.manual_id || (res.item && res.item.id) || '';
          closeDirectPubManualUploadModal();
          window.removeEventListener('keydown', escHandler);
          if (typeof showToast === 'function') {
            showToast(`上传成功！《${titleVal}》已加入待发布列表并自动勾选，请选择账号进行排期发布`, 'success');
          }
          await loadPublishableVideos();
        } else {
          const errMsg = (res && res.error) || `上传失败 (HTTP ${xhr.status})`;
          if (typeof showToast === 'function') showToast(errMsg, 'error');
          if (progWrap) progWrap.style.display = 'none';
          submitBtn.disabled = false;
          submitBtn.textContent = '📤 上传并加入待发布列表';
        }
      };

      xhr.onerror = () => {
        if (typeof showToast === 'function') showToast('网络异常，上传中断，请重试', 'error');
        if (progWrap) progWrap.style.display = 'none';
        submitBtn.disabled = false;
        submitBtn.textContent = '📤 上传并加入待发布列表';
      };

      xhr.send(form);
    });
  }
}

async function deleteDirectPubManualVideo(idx) {
  if (!DIRECT_PUB_VIDEOS || !DIRECT_PUB_VIDEOS[idx]) return;
  const v = DIRECT_PUB_VIDEOS[idx];
  const mid = v.manual_id || v.job_id || '';
  if (!mid) return;
  const ok = await confirm(`确认删除手动上传的视频《${v.title || ''}》？\n\n删除后将从待发布列表中移除并清理本地副本文件。`);
  if (!ok) return;
  try {
    const res = await api('matrix_delete_manual_video', { manual_id: mid, delete_file: true });
    if (!res || !res.success) {
      throw new Error((res && res.error) || '删除失败');
    }
    if (typeof showToast === 'function') showToast(`已删除《${v.title || ''}》`, 'success');
    await loadPublishableVideos();
  } catch (err) {
    if (typeof showToast === 'function') showToast('删除失败: ' + (err.message || err), 'error');
  }
}

window.openDirectPubManualUploadModal = openDirectPubManualUploadModal;
window.closeDirectPubManualUploadModal = closeDirectPubManualUploadModal;
window.deleteDirectPubManualVideo = deleteDirectPubManualVideo;

function copyDirectPubText(btn) {
  const contentEl = document.getElementById('directPubModalCopyContent');
  const text = (contentEl ? contentEl.innerText : '').trim();
  if (!text || text === '(该视频无独立文案记录，将使用视频标题作为默认发布文案)') {
    if (typeof showToast === 'function') showToast('暂无独立文案内容', 'info');
    return;
  }
  const doFeedback = () => {
    if (typeof showToast === 'function') showToast('文案已复制到剪贴板！', 'success');
    if (btn) {
      const orig = btn.innerHTML;
      btn.innerHTML = '✅ 已复制！';
      setTimeout(() => { if (btn) btn.innerHTML = orig; }, 1800);
    }
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(doFeedback).catch(() => {
      fallbackCopyText(text);
      doFeedback();
    });
  } else {
    fallbackCopyText(text);
    doFeedback();
  }
}

function fallbackCopyText(text) {
  const ta = document.createElement('textarea');
  ta.value = String(text != null ? text : '');
  ta.style.position = 'fixed';
  ta.style.left = '-9999px';
  ta.style.top = '0';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch (err) {
    console.error('fallback copy failed', err);
  }
  document.body.removeChild(ta);
  return ok;
}

// ─────────────────────────────────────────────────────────────
// 作品强相关首评与双向确权台账弹窗 (fastMixViewFirstComment)
// ─────────────────────────────────────────────────────────────
async function fastMixViewFirstComment(taskId) {
  try {
    const res = await api('matrix_get_first_comment', { task_id: taskId });
    if (!res || !res.success) {
      if (typeof showToast === 'function') showToast(res?.error || '无法获取首评与确权详情', 'error');
      return;
    }

    const title = res.title || '成片作品';
    const plat = res.platform || '全平台';
    const acct = res.account_name || '';
    const vid = res.video_id || '';
    const isPinned = res.first_comment_status === 'verified_and_pinned';
    const facts = res.resource_meta || {};
    const leadCode = res.lead_keyword || '自检';
    const magnetTitle = res.lead_magnet_title || '土地流转排雷与实盘测绘档案';
    const firstComment = res.first_comment || '';
    const pmLead = res.private_message_lead || '';

    const modalId = 'agriFirstCommentModal';
    const oldModal = document.getElementById(modalId);
    if (oldModal) oldModal.remove();

    const factsHtml = `
      <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap:8px; font-size:11px; color:#cbd5e1; background:rgba(0,0,0,0.25); padding:10px 12px; border-radius:8px; border:1px solid rgba(255,255,255,0.06)">
        <div><b>📍 宗地位置：</b>${escapeHtml(facts.location || '四川周边')}</div>
        <div><b>📐 流转面积：</b>${escapeHtml(facts.area || '-')}</div>
        <div><b>💰 租金标准：</b>${escapeHtml(facts.rent_price || '-')}</div>
        <div><b>💳 付款周期：</b>${escapeHtml(facts.payment_term || '-')}</div>
        <div><b>⏳ 免租期限：</b>${escapeHtml(facts.rent_free || '-')}</div>
        <div><b>📦 交付标准：</b>${escapeHtml(facts.delivery_standard || '-')}</div>
        <div style="grid-column: 1 / -1"><b>⚡ 水电路等设施：</b>${escapeHtml((facts.infrastructure || []).join('、') || '-')}</div>
        <div style="grid-column: 1 / -1; color:#fca5a5"><b>⚠️ 政策红线/排雷要点：</b>${escapeHtml((facts.risk_points || []).join('；') || '严格遵守非农非粮化合规底线')}</div>
      </div>
    `;

    const statusBadge = isPinned
      ? `<span style="display:inline-flex;align-items:center;gap:4px;padding:3px 8px;border-radius:4px;font-size:11px;font-weight:700;background:rgba(168,85,247,.2);color:#c084fc;border:1px solid rgba(168,85,247,.4)">📌 已双向核验置顶并确权</span>`
      : `<span style="display:inline-flex;align-items:center;gap:4px;padding:3px 8px;border-radius:4px;font-size:11px;font-weight:600;background:rgba(56,189,248,.15);color:#38bdf8;border:1px solid rgba(56,189,248,.35)">⏳ 待置顶核验（已预置强相关首评）</span>`;

    const pinActionBtn = vid
      ? `<button id="btnTriggerPinComment" class="btn btn-primary btn-small" onclick="fastMixTriggerPinComment('${escapeHtml(taskId)}')" style="padding:5px 12px; font-size:12px; font-weight:700; background:linear-gradient(135deg,#9333ea,#7e22ce); border:none; display:flex; align-items:center; gap:4px">🚀 立即触发双向核验并置顶</button>`
      : `<span style="font-size:11px; color:#94a3b8">⚠️ 需先发布拿到平台 video_id 方可自动化置顶</span>`;

    const modalHtml = `
      <div id="${modalId}" style="position:fixed; inset:0; z-index:999999; display:flex; align-items:center; justify-content:center; background:rgba(15,23,42,0.75); backdrop-filter:blur(10px); padding:20px; box-sizing:border-box">
        <div style="position:relative; width:680px; max-width:min(680px, calc(100vw - 32px)); max-height:calc(100vh - 40px); background:linear-gradient(175deg, #1e293b 0%, #0f172a 100%); border-radius:16px; border:1px solid rgba(168,85,247,0.3); box-shadow:0 25px 60px -12px rgba(0,0,0,0.8), 0 0 35px rgba(168,85,247,0.2); overflow:hidden; display:flex; flex-direction:column; color:#f8fafc; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif">

          <!-- 顶部紫蓝微光渐变条 -->
          <div style="height:4px; width:100%; background:linear-gradient(90deg, #c084fc 0%, #a855f7 40%, #38bdf8 100%)"></div>

          <!-- 弹窗头部 -->
          <div style="padding:16px 20px 12px; display:flex; align-items:center; justify-content:space-between; border-bottom:1px solid rgba(255,255,255,0.08)">
            <div style="display:flex; align-items:center; gap:10px">
              <span style="font-size:22px">📌</span>
              <div>
                <h4 style="margin:0; font-size:16px; font-weight:700; color:#f8fafc">作品强相关首评与双向确权档案</h4>
                <p style="margin:2px 0 0; font-size:11px; color:#94a3b8">三段式排雷互动首评 · 实体双向防漂移核验 · 矩阵动态确权知识库</p>
              </div>
            </div>
            <button data-action="close-fc-modal" style="background:rgba(255,255,255,0.08); border:none; color:#94a3b8; cursor:pointer; width:30px; height:30px; border-radius:8px; display:flex; align-items:center; justify-content:center; font-size:14px; transition:all .15s" onmouseover="this.style.background='rgba(239,68,68,0.2)'; this.style.color='#f87171'" onmouseout="this.style.background='rgba(255,255,255,0.08)'; this.style.color='#94a3b8'">✕</button>
          </div>

          <!-- 中间滚动主体 -->
          <div style="padding:16px 20px; overflow-y:auto; flex:1; display:flex; flex-direction:column; gap:14px">

            <!-- 1. 作品与底层资产匹配 -->
            <div>
              <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:6px">
                <span style="font-size:12px; font-weight:700; color:#e2e8f0">🎬 视频标题与底层实盘资产</span>
                <span style="font-size:11px; color:#94a3b8">${escapeHtml(plat)} ${acct ? '· ' + escapeHtml(acct) : ''}</span>
              </div>
              <div style="font-size:13px; font-weight:600; color:#38bdf8; margin-bottom:6px">${escapeHtml(title)}</div>
              ${factsHtml}
            </div>

            <!-- 2. 双向确权与首评置顶状态 -->
            <div style="display:flex; align-items:center; justify-content:space-between; padding:10px 14px; background:rgba(0,0,0,0.3); border:1px solid rgba(255,255,255,0.08); border-radius:8px">
              <div style="display:flex; flex-direction:column; gap:3px">
                <div style="display:flex; align-items:center; gap:8px">
                  ${statusBadge}
                  ${vid ? `<span style="font-family:monospace; font-size:10px; color:#94a3b8; background:rgba(255,255,255,.06); padding:2px 6px; border-radius:4px">平台ID: ${escapeHtml(vid)}</span>` : ''}
                </div>
                <div style="font-size:11px; color:#64748b; margin-top:2px">双向反查实盘核验通过后，自动写入动态确权知识库，保障后续回复机器人100%保真。</div>
              </div>
              <div>${pinActionBtn}</div>
            </div>

            <!-- 3. 专属留资暗号与赠送资料包 -->
            <div style="display:flex; gap:10px; flex-wrap:wrap">
              <div style="flex:1; min-width:200px; padding:10px 12px; background:rgba(168,85,247,0.1); border:1px solid rgba(168,85,247,0.25); border-radius:8px">
                <div style="font-size:11px; color:#c084fc; font-weight:700">🔑 视频评论区留资暗号</div>
                <div style="font-size:14px; font-weight:800; color:#f8fafc; margin-top:2px">评论区留【${escapeHtml(leadCode)}】</div>
              </div>
              <div style="flex:2; min-width:240px; padding:10px 12px; background:rgba(56,189,248,0.1); border:1px solid rgba(56,189,248,0.25); border-radius:8px">
                <div style="font-size:11px; color:#38bdf8; font-weight:700">🎁 承诺私信赠送资料包</div>
                <div style="font-size:13px; font-weight:700; color:#f8fafc; margin-top:2px">《${escapeHtml(magnetTitle)}》</div>
              </div>
            </div>

            <!-- 4. 三段式强相关首评文案 -->
            <div style="display:flex; flex-direction:column; gap:6px">
              <div style="display:flex; align-items:center; justify-content:space-between">
                <label style="font-size:12px; font-weight:700; color:#cbd5e1">💬 三段式强相关首评正文（干货定性/同行利益互动/暗号钩子）</label>
                <button id="btnCopyFirstComment" class="btn btn-secondary btn-small" style="padding:2px 8px; font-size:11px; color:#c084fc; border-color:rgba(168,85,247,.4)">📋 复制首评文案</button>
              </div>
              <div id="fcModalCommentContent" style="background:rgba(0,0,0,0.35); border:1px solid rgba(255,255,255,0.1); border-radius:8px; padding:10px 12px; font-size:12px; line-height:1.65; color:#f1f5f9; white-space:pre-wrap; word-break:break-word; max-height:160px; overflow-y:auto; user-select:text">${escapeHtml(firstComment)}</div>
            </div>

            <!-- 5. 微信/抖音私信自动承接文案 -->
            <div style="display:flex; flex-direction:column; gap:6px">
              <div style="display:flex; align-items:center; justify-content:space-between">
                <label style="font-size:12px; font-weight:700; color:#cbd5e1">🤖 私信与回复自动承接范本（触达留资暗号后秒级响应）</label>
                <button id="btnCopyPmLead" class="btn btn-secondary btn-small" style="padding:2px 8px; font-size:11px; color:#38bdf8; border-color:rgba(56,189,248,.4)">📋 复制私信话术</button>
              </div>
              <div id="fcModalPmContent" style="background:rgba(0,0,0,0.35); border:1px solid rgba(255,255,255,0.1); border-radius:8px; padding:10px 12px; font-size:12px; line-height:1.65; color:#cbd5e1; white-space:pre-wrap; word-break:break-word; max-height:140px; overflow-y:auto; user-select:text">${escapeHtml(pmLead)}</div>
            </div>

          </div>

          <!-- 底部操作按钮 -->
          <div style="padding:12px 20px 16px; border-top:1px solid rgba(255,255,255,0.08); background:rgba(0,0,0,0.2); display:flex; justify-content:space-between; align-items:center">
            <span style="font-size:11px; color:#64748b">🛡️ 芋灵辉短视频矩阵确权防线 · 拒绝空谈与口号</span>
            <div style="display:flex; gap:10px">
              <button data-action="close-fc-modal" class="btn btn-secondary btn-small" style="padding:6px 16px; font-size:12px; background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.15); color:#cbd5e1">关闭</button>
            </div>
          </div>

        </div>
      </div>
    `;

    document.body.insertAdjacentHTML('beforeend', modalHtml);

    const modalWrap = document.getElementById(modalId);
    if (!modalWrap) return;

    const closeModal = () => {
      const m = document.getElementById(modalId);
      if (m) m.remove();
    };

    modalWrap.querySelectorAll('[data-action="close-fc-modal"]').forEach(btn => {
      btn.addEventListener('click', closeModal);
    });
    modalWrap.addEventListener('click', e => {
      if (e.target === modalWrap) closeModal();
    });

    const copyBtn1 = modalWrap.querySelector('#btnCopyFirstComment');
    if (copyBtn1) {
      copyBtn1.addEventListener('click', () => {
        const text = (modalWrap.querySelector('#fcModalCommentContent')?.innerText || '').trim();
        if (text) {
          fallbackCopyText(text);
          if (typeof showToast === 'function') showToast('三段式首评文案已复制！', 'success');
        }
      });
    }

    const copyBtn2 = modalWrap.querySelector('#btnCopyPmLead');
    if (copyBtn2) {
      copyBtn2.addEventListener('click', () => {
        const text = (modalWrap.querySelector('#fcModalPmContent')?.innerText || '').trim();
        if (text) {
          fallbackCopyText(text);
          if (typeof showToast === 'function') showToast('私信承接话术已复制！', 'success');
        }
      });
    }

  } catch (err) {
    console.error('fastMixViewFirstComment error:', err);
    if (typeof showToast === 'function') showToast('打开首评确权档案失败: ' + err.message, 'error');
  }
}

async function fastMixTriggerPinComment(taskId) {
  try {
    const btn = document.getElementById('btnTriggerPinComment');
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '⏳ 正在后台启动核验与置顶...';
    }
    const res = await api('matrix_trigger_pin_first_comment', { task_id: taskId });
    if (res && res.success) {
      if (typeof showToast === 'function') showToast(res.message || '已启动双向核验与置顶任务！', 'success');
      setTimeout(() => {
        const modal = document.getElementById('agriFirstCommentModal');
        if (modal) modal.remove();
        if (typeof matrixLoadState === 'function') matrixLoadState();
        fastMixRenderTasks();
      }, 1500);
    } else {
      if (typeof showToast === 'function') showToast(res?.error || '启动核验置顶失败', 'error');
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = '🚀 立即触发双向核验并置顶';
      }
    }
  } catch (e) {
    if (typeof showToast === 'function') showToast('请求失败: ' + e.message, 'error');
  }
}

function showDirectPubVideoDetail(idx) {
  const titleEl = document.getElementById('directPubDetailTitle');
  const copyEl = document.getElementById('directPubDetailCopywriting');
  if (DIRECT_PUB_VIDEOS && DIRECT_PUB_VIDEOS[idx]) {
    const v = DIRECT_PUB_VIDEOS[idx];
    const pubStatus = directPubVideoSelectable(v) ? ' (已核销·可发布)' : ' (⚠️ 已发布过·不可选)';
    if (titleEl) titleEl.innerText = '🎬 ' + (v.title || '无标题') + pubStatus;
    if (copyEl) copyEl.innerText = v.copywriting || '(该视频无独立文案记录，将使用视频标题作为默认发布文案)';
  }
  showDirectPubCopywritingModal(idx);
}

function onDirectPubVideoChange() {
  updateDirectPubSummary();
}

// 目标账号登录态缓存
let DIRECT_PUB_ACCOUNT_LOGIN_STATUS = {};

function getDirectPubAccountLoginBadgeHtml(aid, platform, slot) {
  const st = DIRECT_PUB_ACCOUNT_LOGIN_STATUS && DIRECT_PUB_ACCOUNT_LOGIN_STATUS[aid];
  if (!st) {
    return '<span style="color:var(--dim); font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(255,255,255,.04)">待检验</span>';
  }
  if (st.is_logged_in) {
    return '<span style="color:#34d399; background:rgba(16,185,129,.15); padding:1px 5px; border-radius:3px; border:1px solid rgba(16,185,129,.3); font-weight:600; font-size:10px" title="' + escapeHtml(st.detail || '登录态有效') + '">🟢 正常</span>';
  } else {
    return '<span style="color:#f87171; background:rgba(239,68,68,.15); padding:1px 5px; border-radius:3px; border:1px solid rgba(239,68,68,.3); font-weight:600; font-size:10px" title="' + escapeHtml(st.detail || '未登录或已过期') + '">🔴 需扫码</span>' +
           '<a href="javascript:void(0)" onclick="event.preventDefault(); event.stopPropagation(); matrixLaunchBrowserLogin(\'' + platform + '\', \'' + (slot || 1) + '\', \'' + aid + '\')" style="color:#60a5fa; text-decoration:underline; font-size:10px; margin-left:2px; font-weight:600" title="在桌面唤起扫码登录窗口">唤起</a>';
  }
}

async function checkAllAccountsLoginStatus(silent = false) {
  const btn = document.getElementById('btnCheckAccountLogin');
  const icon = document.getElementById('iconCheckLogin');
  const summaryEl = document.getElementById('directPubLoginCheckSummary');
  if (btn) btn.disabled = true;
  if (icon) icon.innerText = '⏳';
  if (summaryEl) {
    summaryEl.style.display = 'inline-block';
    summaryEl.style.background = 'rgba(59,130,246,.15)';
    summaryEl.style.color = '#60a5fa';
    summaryEl.style.border = '1px solid rgba(59,130,246,.3)';
    summaryEl.innerText = '正在检验登录态...';
  }

  try {
    const res = await api('matrix_check_account_login', {});
    if (res && res.success && res.accounts) {
      DIRECT_PUB_ACCOUNT_LOGIN_STATUS = res.accounts;

      // 更新每个账号右侧的状态徽章
      (DIRECT_PUB_ACCOUNTS || []).forEach(a => {
        const badgeEl = document.getElementById('directPubAccBadge_' + a.id);
        const plat = (a.platform || '').toLowerCase().includes('channel') || (a.platform || '').toLowerCase().includes('wechat') || (a.platform || '') === '视频号' ? 'wechat' : 'douyin';
        if (badgeEl) {
          safeSetHTML(badgeEl, getDirectPubAccountLoginBadgeHtml(a.id, plat, a.slot || 1));
        }
      });

      if (summaryEl) {
        if (res.all_ready) {
          summaryEl.style.background = 'rgba(16,185,129,.15)';
          summaryEl.style.color = '#34d399';
          summaryEl.style.border = '1px solid rgba(16,185,129,.3)';
          summaryEl.innerText = '🟢 账号登录态全部正常 (' + res.ready_count + '/' + res.total + ')';
        } else {
          summaryEl.style.background = 'rgba(239,68,68,.15)';
          summaryEl.style.color = '#f87171';
          summaryEl.style.border = '1px solid rgba(239,68,68,.3)';
          summaryEl.innerText = '⚠️ 需登录/扫码 (' + res.ready_count + '/' + res.total + ' 正常)';
        }
      }

      if (!silent) {
        if (res.all_ready) {
          if (typeof showToast === 'function') showToast('✅ 账号登录态检验完成：全部 ' + res.total + ' 个账号登录态正常，可安全提交发布！', 'success');
        } else {
          const expiredNames = Object.values(res.accounts).filter(x => !x.is_logged_in).map(x => x.name || x.id);
          if (typeof showToast === 'function') {
            showToast('⚠️ 检验发现 ' + expiredNames.length + ' 个账号未登录或会话已过期：' + expiredNames.join('、') + '。请点击账号右侧【唤起】扫码后再发布！', 'warning');
          }
        }
      }
    } else {
      if (!silent && typeof showToast === 'function') {
        showToast((res && res.error) || '检验登录态失败', 'error');
      }
      if (summaryEl) {
        summaryEl.style.background = 'rgba(239,68,68,.15)';
        summaryEl.style.color = '#f87171';
        summaryEl.style.border = '1px solid rgba(239,68,68,.3)';
        summaryEl.innerText = '检验失败';
      }
    }
  } catch (err) {
    console.error('检验登录态异常:', err);
    if (!silent && typeof showToast === 'function') {
      showToast('检验登录态异常: ' + (err.message || err), 'error');
    }
    if (summaryEl) {
      summaryEl.style.display = 'none';
    }
  } finally {
    if (btn) btn.disabled = false;
    if (icon) icon.innerText = '🔍';
  }
}

async function loadDirectPubAccounts() {
  const dyContainer = document.getElementById('directPubDouyinAccountList');
  const wxContainer = document.getElementById('directPubChannelsAccountList');
  const dyCountEl = document.getElementById('directPubDouyinCount');
  const wxCountEl = document.getElementById('directPubChannelsCount');
  try {
    const res = await api('matrix_publish_state');
    const accs = (res && res.accounts) || [];
    DIRECT_PUB_ACCOUNTS = accs;
    if (accs.length === 0) {
      if (dyContainer) safeSetHTML(dyContainer, '<div style="color:var(--dim); font-size:11px; text-align:center; padding:10px">暂无配置账号</div>');
      if (wxContainer) safeSetHTML(wxContainer, '<div style="color:var(--dim); font-size:11px; text-align:center; padding:10px">暂无配置账号</div>');
      return;
    }

    const dyAccs = [];
    const wxAccs = [];
    accs.forEach(a => {
      const plat = (a.platform || '').toLowerCase();
      if (plat === '视频号' || plat.includes('wechat') || plat.includes('channel')) {
        wxAccs.push(a);
      } else {
        dyAccs.push(a);
      }
    });

    if (dyCountEl) dyCountEl.innerText = dyAccs.length;
    if (wxCountEl) wxCountEl.innerText = wxAccs.length;

    // 渲染抖音栏（铁律：路径A成片默认定向发抖音1号，故仅1号账号默认勾选）
    if (dyContainer) {
      if (dyAccs.length === 0) {
        safeSetHTML(dyContainer, '<div style="color:var(--dim); font-size:11px; text-align:center; padding:10px">暂无抖音账号</div>');
      } else {
        const mainDy = dyAccs.find(a => String(a.id) === 'dy_yulinghui_center' || String(a.slot) === '1' || (a.key && a.key.endsWith('_1')) || (a.nickname && a.nickname.includes('中心'))) || dyAccs[0];
        let html = '';
        dyAccs.forEach(a => {
          const name = a.nickname || a.name || a.id;
          const isMainAcc = Boolean(mainDy && String(a.id) === String(mainDy.id));
          const checkedAttr = isMainAcc ? ' checked' : '';
          const tagBadge = isMainAcc ? ' <span style="font-size:10px; color:#f43f5e; font-weight:700">（1号·默认）</span>' : '';
          html += '<label style="display:flex; align-items:center; justify-content:space-between; gap:6px; font-size:12px; cursor:pointer; background:rgba(255,255,255,.03); padding:4px 6px; border-radius:4px; border:1px solid rgba(255,255,255,.05)">' +
                  '<div style="display:flex; align-items:center; gap:6px; min-width:0; flex:1">' +
                  '<input type="checkbox" class="direct-pub-acc-check" data-platform="douyin" value="' + a.id + '"' + checkedAttr + ' onchange="updateDirectPubSummary()">' +
                  '<span style="padding:1px 4px; border-radius:3px; background:rgba(244,63,94,.15); color:#f43f5e; font-size:10px; font-weight:600; flex-shrink:0">抖音</span>' +
                  '<span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--text)" title="' + escapeHtml(name) + '">' + escapeHtml(name) + tagBadge + '</span>' +
                  '</div>' +
                  '<div id="directPubAccBadge_' + a.id + '" style="font-size:10px; flex-shrink:0; display:flex; align-items:center; gap:4px">' +
                  getDirectPubAccountLoginBadgeHtml(a.id, 'douyin', a.slot || 1) +
                  '</div>' +
                  '</label>';
        });
        safeSetHTML(dyContainer, html);
      }
    }

    // 渲染视频号栏（铁律：路径A成片默认定向发视频号1号，故仅1号账号默认勾选）
    if (wxContainer) {
      if (wxAccs.length === 0) {
        safeSetHTML(wxContainer, '<div style="color:var(--dim); font-size:11px; text-align:center; padding:10px">暂无视频号</div>');
      } else {
        const mainWx = wxAccs.find(a => String(a.id) === 'wx_yulinghui_center' || String(a.slot) === '1' || (a.key && a.key.endsWith('_1')) || (a.nickname && a.nickname.includes('中心'))) || wxAccs[0];
        let html = '';
        wxAccs.forEach(a => {
          const name = a.nickname || a.name || a.id;
          const isMainAcc = Boolean(mainWx && String(a.id) === String(mainWx.id));
          const checkedAttr = isMainAcc ? ' checked' : '';
          const tagBadge = isMainAcc ? ' <span style="font-size:10px; color:#10b981; font-weight:700">（1号·默认）</span>' : '';
          html += '<label style="display:flex; align-items:center; justify-content:space-between; gap:6px; font-size:12px; cursor:pointer; background:rgba(255,255,255,.03); padding:4px 6px; border-radius:4px; border:1px solid rgba(255,255,255,.05)">' +
                  '<div style="display:flex; align-items:center; gap:6px; min-width:0; flex:1">' +
                  '<input type="checkbox" class="direct-pub-acc-check" data-platform="wechat" value="' + a.id + '"' + checkedAttr + ' onchange="updateDirectPubSummary()">' +
                  '<span style="padding:1px 4px; border-radius:3px; background:rgba(16,185,129,.15); color:#10b981; font-size:10px; font-weight:600; flex-shrink:0">视频号</span>' +
                  '<span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--text)" title="' + escapeHtml(name) + '">' + escapeHtml(name) + tagBadge + '</span>' +
                  '</div>' +
                  '<div id="directPubAccBadge_' + a.id + '" style="font-size:10px; flex-shrink:0; display:flex; align-items:center; gap:4px">' +
                  getDirectPubAccountLoginBadgeHtml(a.id, 'wechat', a.slot || 1) +
                  '</div>' +
                  '</label>';
        });
        safeSetHTML(wxContainer, html);
      }
    }

    updateDirectPubSummary();
    // 异步在后台静默预检一次账号登录态，自动点亮正常徽章
    checkAllAccountsLoginStatus(true);
  } catch (e) {
    if (dyContainer) safeSetHTML(dyContainer, '<div style="color:#f87171; font-size:11px">加载账号失败: ' + escapeHtml(e ? e.message : '') + '</div>');
  }
}

function directPubSelectPlatformAccounts(platform, select) {
  document.querySelectorAll('.direct-pub-acc-check[data-platform="' + platform + '"]').forEach(ck => {
    ck.checked = !!select;
  });
  updateDirectPubSummary();
}

function directPubSelectAllAccounts(select) {
  document.querySelectorAll('.direct-pub-acc-check').forEach(ck => {
    ck.checked = !!select;
  });
  updateDirectPubSummary();
}

// 快速发布全局排期任务状态
let DIRECT_PUB_PLAN_TASKS = [];
let DIRECT_PUB_PLAN_GENERATED = false;

function onDirectPubModeToggle() {
  const modeRadios = document.getElementsByName('directPubExecMode');
  let mode = 'now';
  for (const r of modeRadios) {
    if (r.checked) {
      mode = r.value;
      break;
    }
  }
  const configPanel = document.getElementById('directPubScheduleConfigPanel');
  const planPreviewCard = document.getElementById('directPubPlanPreviewCard');
  if (configPanel) {
    configPanel.style.display = (mode === 'schedule') ? 'block' : 'none';
    if (mode === 'schedule') {
      initDirectPubDefaultTimeSlots();
    }
  }
  if (planPreviewCard && mode !== 'schedule') {
    planPreviewCard.style.display = 'none';
  }
}

// 默认周期四档黄金期：
// 第一天 7:00 ~ 7:30
// 默认周期四档黄金期（辉哥统帅规则）：
// 档位 1: 7:00 ~ 7:30
// 档位 2: 11:00 ~ 11:30
// 档位 3: 17:00 ~ 17:30
// 档位 4: 20:00 ~ 20:30
// 规则：若首个时间已超过最近时间窗口2小时，则平移到当天的下一个时间窗口，而不是第二天；若在2小时内，则作为当天首个时间按立即发布处理。
function generateFourStageSlotTimes(baseDate = null) {
  const now = new Date();
  const twoHoursMs = 2 * 3600 * 1000;
  const windows = [
    { hour: 7, label: '7:00-7:30' },
    { hour: 11, label: '11:00-11:30' },
    { hour: 17, label: '17:00-17:30' },
    { hour: 20, label: '20:00-20:30' },
  ];

  let startWinIdx = 0;
  let baseDay = baseDate ? new Date(baseDate) : new Date(now.getFullYear(), now.getMonth(), now.getDate());

  if (!baseDate) {
    let matched = false;
    for (let i = 0; i < windows.length; i++) {
      const wEnd = new Date(now.getFullYear(), now.getMonth(), now.getDate(), windows[i].hour, 30, 0, 0);
      // 超过窗口结束时间 2 小时以上，平移到当天下一个时间窗口，而不是第二天
      if (now.getTime() > wEnd.getTime() + twoHoursMs) {
        continue;
      }
      // 处于窗口前、窗口中、或窗口刚过但在2小时以内
      startWinIdx = i;
      matched = true;
      break;
    }
    if (!matched) {
      // 当天全部 4 档均已超过2小时，顺延到第二天第1档
      baseDay.setDate(baseDay.getDate() + 1);
      startWinIdx = 0;
    }
  }

  const results = [];
  let currDay = new Date(baseDay.getFullYear(), baseDay.getMonth(), baseDay.getDate());
  let currWin = startWinIdx;

  for (let s = 0; s < 4; s++) {
    const d = new Date(currDay.getFullYear(), currDay.getMonth(), currDay.getDate());
    const randMin = Math.floor(Math.random() * 31); // 0 ~ 30 分钟随机
    d.setHours(windows[currWin].hour, randMin, 0, 0);

    results.push(formatLocalDatetimeInput(d));

    currWin++;
    if (currWin >= 4) {
      currWin = 0;
      currDay.setDate(currDay.getDate() + 1);
    }
  }

  return results;
}

function applyFourStageSlotsToContainer() {
  const container = document.getElementById('directPubTimeSlotsContainer');
  if (!container) return;
  const times = generateFourStageSlotTimes();
  container.innerHTML = '';
  times.forEach((val, idx) => {
    const row = document.createElement('div');
    row.className = 'direct-pub-timeslot-row';
    const delBtn = idx === 0 ? '' : '<button type="button" class="btn btn-secondary btn-small direct-pub-del-btn" onclick="removeDirectPubTimeSlot(this)" title="移除此时间点">✕</button>';
    row.innerHTML = '<span class="direct-pub-slot-label">时间 ' + (idx + 1) + '</span>' +
      '<input type="datetime-local" class="styled-input direct-pub-timeslot-input" value="' + val + '" onchange="onDirectPubTimeSlotChanged()">' +
      delBtn;
    container.appendChild(row);
  });
  onDirectPubTimeSlotChanged();
}

function randomizeFourStageSlots() {
  const presetSel = document.getElementById('directPubSchedulePresetSelect');
  if (presetSel) presetSel.value = 'four_stage_random';
  applyFourStageSlotsToContainer();
}

function initDirectPubDefaultTimeSlots() {
  const container = document.getElementById('directPubTimeSlotsContainer');
  if (!container) return;
  const preset = document.getElementById('directPubSchedulePresetSelect')?.value || 'four_stage_random';
  const currentRows = container.querySelectorAll('.direct-pub-timeslot-row');

  if (preset === 'four_stage_random') {
    const firstVal = container.querySelector('.direct-pub-timeslot-input')?.value;
    const firstDt = firstVal ? new Date(firstVal) : null;
    const isExpired = !firstDt || isNaN(firstDt.getTime()) || (Date.now() - firstDt.getTime() > 2.5 * 3600 * 1000);
    // 默认四档黄金期：若尚未填充、只有1个空输入框、或者第一个时间点已经落在过去超2.5小时，自动重新生成未来时间
    if (currentRows.length <= 1 || isExpired) {
      applyFourStageSlotsToContainer();
    }
  } else {
    const firstInput = container.querySelector('.direct-pub-timeslot-input');
    const curDt = firstInput && firstInput.value ? new Date(firstInput.value) : null;
    const minAllowedMs = Date.now() + 2 * 3600 * 1000;
    if (!firstInput || !firstInput.value || !curDt || isNaN(curDt.getTime()) || curDt.getTime() < minAllowedMs) {
      const d = new Date(Date.now() + 2.5 * 3600 * 1000);
      d.setMinutes(Math.ceil(d.getMinutes() / 10) * 10, 0, 0);
      if (firstInput) {
        firstInput.value = formatLocalDatetimeInput(d);
        firstInput.min = formatLocalDatetimeInput(new Date(minAllowedMs));
      }
    }
  }
}

function addDirectPubTimeSlot(initialValue = '') {
  const container = document.getElementById('directPubTimeSlotsContainer');
  if (!container) return;
  const currentRows = container.querySelectorAll('.direct-pub-timeslot-row');
  const nextIdx = currentRows.length + 1;
  const minAllowedMs = Date.now() + 2 * 3600 * 1000;
  const minDatetimeStr = formatLocalDatetimeInput(new Date(minAllowedMs));

  let val = initialValue;
  if (!val) {
    // 基于最后一个时间点递增 24 小时（若最后一个时间点已过期，则从未来起算）
    const lastInput = container.querySelector('.direct-pub-timeslot-row:last-child .direct-pub-timeslot-input');
    if (lastInput && lastInput.value) {
      const lastDt = new Date(lastInput.value);
      let nextDt = new Date(lastDt.getTime() + 24 * 3600 * 1000);
      while (nextDt.getTime() < minAllowedMs) {
        nextDt.setDate(nextDt.getDate() + 1);
      }
      val = formatLocalDatetimeInput(nextDt);
    } else {
      const d = new Date(Date.now() + 2.5 * 3600 * 1000);
      d.setMinutes(Math.ceil(d.getMinutes() / 10) * 10, 0, 0);
      val = formatLocalDatetimeInput(d);
    }
  }

  const row = document.createElement('div');
  row.className = 'direct-pub-timeslot-row';
  row.innerHTML = '<span class="direct-pub-slot-label">时间 ' + nextIdx + '</span>' +
    '<input type="datetime-local" class="styled-input direct-pub-timeslot-input" value="' + val + '" min="' + minDatetimeStr + '" onchange="onDirectPubTimeSlotChanged()">' +
    '<button type="button" class="btn btn-secondary btn-small direct-pub-del-btn" onclick="removeDirectPubTimeSlot(this)" title="移除此时间点">✕</button>';
  container.appendChild(row);
  onDirectPubTimeSlotChanged();
}

function removeDirectPubTimeSlot(btn) {
  const row = btn && btn.closest('.direct-pub-timeslot-row');
  const container = document.getElementById('directPubTimeSlotsContainer');
  if (row && container) {
    row.remove();
    // 重新校准序号
    const rows = container.querySelectorAll('.direct-pub-timeslot-row');
    rows.forEach((r, idx) => {
      const lbl = r.querySelector('.direct-pub-slot-label');
      if (lbl) lbl.innerText = '时间 ' + (idx + 1);
    });
    onDirectPubTimeSlotChanged();
  }
}

function onDirectPubPresetChange(preset) {
  const container = document.getElementById('directPubTimeSlotsContainer');
  if (!container) return;

  if (preset === 'four_stage_random') {
    applyFourStageSlotsToContainer();
    return;
  }

  const minAllowedMs = Date.now() + 2 * 3600 * 1000;
  const minDatetimeStr = formatLocalDatetimeInput(new Date(minAllowedMs));
  const firstInput = container.querySelector('.direct-pub-timeslot-input');
  let baseDt = firstInput && firstInput.value ? new Date(firstInput.value) : new Date(Date.now() + 2.5 * 3600 * 1000);
  if (isNaN(baseDt.getTime())) baseDt = new Date(Date.now() + 2.5 * 3600 * 1000);

  // 清空多余时间点，保留第 1 个
  const rows = Array.from(container.querySelectorAll('.direct-pub-timeslot-row'));
  for (let i = 1; i < rows.length; i++) {
    rows[i].remove();
  }
  if (firstInput) {
    if (preset === 'peak_slots') {
      const minTarget = new Date(minAllowedMs);
      baseDt = new Date();
      baseDt.setHours(11, 30, 0, 0);
      if (baseDt < minTarget) {
        baseDt.setHours(19, 30, 0, 0);
      }
      if (baseDt < minTarget) {
        baseDt.setDate(baseDt.getDate() + 1);
        baseDt.setHours(11, 30, 0, 0);
      }
      firstInput.value = formatLocalDatetimeInput(baseDt);
    } else if (preset === 'daily_same_time') {
      if (baseDt.getTime() < minAllowedMs) {
        const h = isNaN(baseDt.getHours()) ? 11 : baseDt.getHours();
        const m = isNaN(baseDt.getMinutes()) ? 30 : baseDt.getMinutes();
        const candidate = new Date();
        candidate.setHours(h, m, 0, 0);
        while (candidate.getTime() < minAllowedMs) {
          candidate.setDate(candidate.getDate() + 1);
        }
        baseDt = candidate;
      }
      firstInput.value = formatLocalDatetimeInput(baseDt);
    } else if (preset === 'interval_4h') {
      if (baseDt.getTime() < minAllowedMs) {
        const d = new Date(Date.now() + 2.5 * 3600 * 1000);
        d.setMinutes(Math.ceil(d.getMinutes() / 10) * 10, 0, 0);
        baseDt = d;
      }
      firstInput.value = formatLocalDatetimeInput(baseDt);
    }
    firstInput.min = minDatetimeStr;
  }

  // 提示重新排期
  onDirectPubTimeSlotChanged();
}

function normalizePlatformName(plat) {
  const s = String(plat || '').toLowerCase().trim();
  if (s.includes('douyin') || s.includes('dy') || s.includes('抖音')) return 'douyin';
  if (s.includes('wechat') || s.includes('channel') || s.includes('wx') || s.includes('视频号')) return 'wechat';
  if (s.includes('kuaishou') || s.includes('ks') || s.includes('快手')) return 'kuaishou';
  return s || 'douyin';
}

function onDirectPubTimeSlotChanged() {
  DIRECT_PUB_PLAN_GENERATED = false;
  const hintEl = document.getElementById('directPubPlanStatusHint');
  if (hintEl) {
    hintEl.innerText = '⚠️ 定时时间已变更，请点击【📅 确定排期计划】重新排期';
    hintEl.style.color = '#f59e0b';
  }
}


// ══════════════════════════════════════════════════════════════
// 🛡️ 矩阵排期智能调度与时隙防撞车引擎（单日单号限1条 + 同窗口互斥）
// ══════════════════════════════════════════════════════════════

/**
 * 读取某个账号未来所有已排期/已发布的日期与具体时间列表
 * 穿透 MATRIX_STATE.account_publish_overview
 */
function getAccountExistingPublishSchedule(accountId) {
  const occupied = {
    dates: new Set(), // 已经有视频的日期集合 'YYYY-MM-DD'
    times: [],        // 已经有视频的具体时间毫秒数 [ { dt: Date, timeStr: 'YYYY-MM-DD HH:mm:ss', title: '...' } ]
    resourceDates: {} // 地块编号 -> 已发布/已定时日期集合，同一块地隔天才排
  };
  const addResourceDate = (ylh, dateStr) => {
    if (!ylh || !dateStr) return;
    if (!occupied.resourceDates[ylh]) occupied.resourceDates[ylh] = new Set();
    occupied.resourceDates[ylh].add(String(dateStr).slice(0, 10));
  };

  const overview = (typeof MATRIX_STATE !== 'undefined' && MATRIX_STATE.account_publish_overview) || {};
  const accList = overview.accounts || [];
  const acc = accList.find(a => String(a.account_id) === String(accountId) || String(a.id) === String(accountId));
  if (acc) {
    // 1. 遍历 7 天视图
    (acc.days_7 || []).forEach(d => {
      if ((d.waiting_count > 0 || d.live_count > 0) && d.date) {
        occupied.dates.add(d.date);
      }
      (d.items || []).forEach(it => {
        const tStr = it.effective_time || it.publish_time || it.scheduled_time || '';
        if (tStr) {
          const tDt = new Date(tStr.replace(' ', 'T'));
          if (!isNaN(tDt.getTime())) {
            occupied.times.push({ dt: tDt, timeStr: tStr, title: it.title || '' });
            occupied.dates.add(tStr.slice(0, 10));
          }
        }
      });
    });

    // 2. 遍历 waiting_items
    (acc.waiting_items || []).forEach(it => {
      const tStr = it.effective_time || it.scheduled_time || it.publish_time || '';
      if (tStr) {
        const tDt = new Date(tStr.replace(' ', 'T'));
        if (!isNaN(tDt.getTime())) {
          occupied.times.push({ dt: tDt, timeStr: tStr, title: it.title || '' });
          occupied.dates.add(tStr.slice(0, 10));
        }
      }
    });

    // 3. 遍历 week_live_items
    (acc.week_live_items || []).forEach(it => {
      const tStr = it.effective_time || it.published_at || it.publish_time || '';
      if (tStr) {
        const tDt = new Date(tStr.replace(' ', 'T'));
        if (!isNaN(tDt.getTime())) {
          occupied.times.push({ dt: tDt, timeStr: tStr, title: it.title || '' });
          occupied.dates.add(tStr.slice(0, 10));
        }
      }
    });

    // 4. 同一块地的发布历史（含近 7 天已发布和平台定时）
    (acc.resource_dates || []).forEach(pair => {
      if (Array.isArray(pair)) addResourceDate(pair[0], pair[1]);
    });
    [...(acc.waiting_items || []), ...(acc.week_live_items || []), ...(acc.recent_live_items || [])].forEach(it => {
      addResourceDate(it.ylh_id, it.effective_date || it.effective_time);
    });
  }

  return occupied;
}

// 同一块地（YLH 编号）在同一账号上的最小间隔天数，与后台发布节奏门禁一致：2 = 隔一天
const SAME_RESOURCE_MIN_DAYS = 2;

function getVideoResourceId(v) {
  const raw = String((v && (v.ylh_id || v.video_path)) || '');
  const m = raw.match(/YLH[A-Z]*\d+/);
  return m ? m[0] : '';
}

function isResourceTooClose(resourceDates, ylhId, dateStr) {
  if (!ylhId || !resourceDates || !resourceDates[ylhId]) return false;
  const target = new Date(dateStr + 'T00:00:00').getTime();
  for (const d of resourceDates[ylhId]) {
    const diff = Math.abs(Math.round((target - new Date(d + 'T00:00:00').getTime()) / 86400000));
    if (diff < SAME_RESOURCE_MIN_DAYS) return true;
  }
  return false;
}

/**
 * 格式化纯日期 YYYY-MM-DD
 */
function formatLocalDateOnly(d) {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

/**
 * 智能单账号时隙分配器：
 * 规则 1：单日单号最多发布 1 条视频（Daily 1-Video Cap，自动跨天顺延）
 * 规则 2：同一账号任意两条视频间隔不得小于 3 小时（同窗口绝对互斥）
 */
function allocateSmartAccountScheduleTime(accountId, baseDateStr, prefHour, prefMin, accountTracker, minAllowedMs, ylhId) {
  if (!accountTracker[accountId]) {
    const existing = getAccountExistingPublishSchedule(accountId);
    const resourceDates = {};
    Object.keys(existing.resourceDates || {}).forEach(k => { resourceDates[k] = new Set(existing.resourceDates[k]); });
    accountTracker[accountId] = {
      dates: new Set(existing.dates),
      times: [...existing.times],
      resourceDates
    };
  }
  let resourceShift = false;

  const tracker = accountTracker[accountId];
  let candBaseDt = baseDateStr ? new Date(baseDateStr) : new Date(minAllowedMs);
  if (isNaN(candBaseDt.getTime())) candBaseDt = new Date(minAllowedMs);

  let candDate = new Date(candBaseDt.getFullYear(), candBaseDt.getMonth(), candBaseDt.getDate());
  let targetDt = null;
  let didShift = false;
  let originalDateStr = formatLocalDateOnly(candDate);

  // 若首日设定时间距当前不足 2 小时，自动顺延到明天起算
  const firstTry = new Date(candDate.getFullYear(), candDate.getMonth(), candDate.getDate(), prefHour, prefMin, 0, 0);
  if (firstTry.getTime() < minAllowedMs) {
    candDate.setDate(candDate.getDate() + 1);
    didShift = true;
  }

  // 严格寻找下一个空白且无冲突的日期
  let safetyLoop = 0;
  while (safetyLoop < 60) {
    safetyLoop++;
    const dStr = formatLocalDateOnly(candDate);
    // 检查当天是否已有视频
    const dayOccupied = tracker.dates.has(dStr);
    const resourceBlocked = !dayOccupied && isResourceTooClose(tracker.resourceDates, ylhId, dStr);
    if (resourceBlocked) resourceShift = true;
    if (!dayOccupied && !resourceBlocked) {
      const candDt = new Date(candDate.getFullYear(), candDate.getMonth(), candDate.getDate(), prefHour, prefMin, 0, 0);
      // 检查同窗口撞车（3小时以内互斥）
      let windowCollision = false;
      for (const ex of tracker.times) {
        if (Math.abs(candDt.getTime() - ex.dt.getTime()) < 3.0 * 3600 * 1000) {
          windowCollision = true;
          break;
        }
      }
      if (!windowCollision && candDt.getTime() >= minAllowedMs) {
        targetDt = candDt;
        tracker.dates.add(dStr);
        tracker.times.push({ dt: targetDt, timeStr: formatLocalDatetimeInput(targetDt) });
        if (ylhId) {
          if (!tracker.resourceDates[ylhId]) tracker.resourceDates[ylhId] = new Set();
          tracker.resourceDates[ylhId].add(dStr);
        }
        break;
      }
    }
    // 当天已占用或时间撞车，跨天顺延至次日
    candDate.setDate(candDate.getDate() + 1);
    didShift = true;
  }

  if (!targetDt) {
    // 兜底保障
    targetDt = new Date(candDate.getFullYear(), candDate.getMonth(), candDate.getDate(), prefHour, prefMin, 0, 0);
  }

  const resultTimeStr = formatLocalDatetimeInput(targetDt);
  const targetDateStr = formatLocalDateOnly(targetDt);
  let notice = "";
  if (didShift && targetDateStr !== originalDateStr) {
    const why = resourceShift ? '同一块地隔天发' : '单号每日1更防撞车';
    notice = `🛡️ ${why}：已自动避开，顺延至 ${targetDateStr.slice(5)} ${String(prefHour).padStart(2,'0')}:${String(prefMin).padStart(2,'0')}`;
  }

  return {
    publish_time: resultTimeStr,
    schedule_notice: notice,
    date_str: targetDateStr
  };
}

function generateDirectPubPlan() {
  const checkedVideoBoxes = Array.from(document.querySelectorAll('.direct-pub-video-check:checked')).filter(ck => !ck.disabled);
  let validCheckedVideos = checkedVideoBoxes
    .map(ck => DIRECT_PUB_VIDEOS[parseInt(ck.value, 10)])
    .filter(v => directPubVideoSelectable(v));

  if (validCheckedVideos.length === 0) {
    alert('请先在左侧勾选要发布的成片视频（支持多选，仅未发布成片可排期）！');
    return;
  }

  // 关键铁律：合集分集必须严格按集数自然顺序递增排期（第1集 -> 第2集 -> ... -> 第N集）
  validCheckedVideos = fastMixSortVideosByEpisode(validCheckedVideos);

  let checkedAccBoxes = Array.from(document.querySelectorAll('.direct-pub-acc-check:checked'));
  if (checkedAccBoxes.length === 0) {
    // 有预设任务时自动勾上预设账号
    const presetAccIds = new Set();
    validCheckedVideos.forEach(v => (v.preset_tasks || []).forEach(t => t.account_id && presetAccIds.add(String(t.account_id))));
    document.querySelectorAll('.direct-pub-acc-check').forEach(b => { if (presetAccIds.has(String(b.value))) b.checked = true; });
    checkedAccBoxes = Array.from(document.querySelectorAll('.direct-pub-acc-check:checked'));
  }
  if (checkedAccBoxes.length === 0) {
    alert('请先在右侧至少勾选一个目标发布账号！');
    return;
  }

  const selectedAccounts = checkedAccBoxes.map(b => {
    const accList = window.DIRECT_PUB_ACCOUNTS || [];
    const found = accList.find(a => String(a.id) === String(b.value));
    const plat = normalizePlatformName(b.dataset.platform || (found && found.platform) || 'douyin');
    const name = (found && (found.nickname || found.name)) || (b.parentElement ? b.parentElement.innerText.trim() : b.value);
    return {
      id: b.value,
      nickname: name,
      platform: plat
    };
  });

  // 严密门禁：按平台分组账号（矩阵运营铁律：同一个视频绝对不能发布到同一个平台的多个账号）
  const platformAccountsMap = {};
  selectedAccounts.forEach(acc => {
    const p = normalizePlatformName(acc.platform);
    if (!platformAccountsMap[p]) {
      platformAccountsMap[p] = [];
    }
    platformAccountsMap[p].push(acc);
  });

  // 收集时间点
  const inputs = Array.from(document.querySelectorAll('.direct-pub-timeslot-input'));
  let slotTimes = inputs.map(i => i.value).filter(Boolean);
  const minAllowedMs = Date.now() + 2 * 3600 * 1000;
  const minDatetimeStr = formatLocalDatetimeInput(new Date(minAllowedMs));

  const preset = document.getElementById('directPubSchedulePresetSelect')?.value || 'four_stage_random';

  // 关键门禁：若为默认周期四档且输入框为空或已严重过期超过 2.5 小时，自动自愈刷新为四档时间
  if (preset === 'four_stage_random') {
    const firstDt = slotTimes[0] ? new Date(slotTimes[0]) : null;
    const isExpired = !firstDt || isNaN(firstDt.getTime()) || (Date.now() - firstDt.getTime() > 2.5 * 3600 * 1000);
    if (isExpired) {
      applyFourStageSlotsToContainer();
      const refreshedInputs = Array.from(document.querySelectorAll('.direct-pub-timeslot-input'));
      slotTimes = refreshedInputs.map(i => i.value).filter(Boolean);
    }
  }

  if (slotTimes.length === 0) {
    const d = new Date(Date.now() + 2.5 * 3600 * 1000);
    d.setMinutes(Math.ceil(d.getMinutes() / 10) * 10, 0, 0);
    slotTimes = [formatLocalDatetimeInput(d)];
    if (inputs[0]) {
      inputs[0].value = slotTimes[0];
    }
  }

  // ══════════════════════════════════════════════════════════════
  // 🛡️ 智能时隙排期：单日单号限1条（Daily 1-Video Cap）+ 同窗口互斥（间隔>=3h）
  // ══════════════════════════════════════════════════════════════
  const accountTracker = {}; // 账号排期追踪器 account_id -> { dates: Set(), times: [] }

  // 解析基准时分与首日基准
  const baseInputStr = slotTimes[0] || '';
  const baseInputDt = baseInputStr ? new Date(baseInputStr) : new Date(minAllowedMs);
  let prefHour = isNaN(baseInputDt.getHours()) ? 11 : baseInputDt.getHours();
  let prefMin = isNaN(baseInputDt.getMinutes()) ? 30 : baseInputDt.getMinutes();

  // 构建排期任务表：每部成片在每个平台只分配给 1 个账号，同一个账号严格单日仅发 1 条，多部跨天顺延
  DIRECT_PUB_PLAN_TASKS = [];
  let taskNo = 1;
  const platforms = Object.keys(platformAccountsMap);
  const seriesAccountTracker = {}; // 账号合集分集时间追踪器: seriesKey -> Date

  validCheckedVideos.forEach((v, vIdx) => {
    const isPathAVideo = Boolean(
      (v.ylh_id && String(v.ylh_id).toUpperCase().startsWith('YLH')) ||
      (v.video_path && (v.video_path.includes('农业产业资源管理') || v.video_path.includes('土地流转') || v.video_path.includes('real_shot') || v.video_path.includes('选剪成片') || v.video_path.includes('一鱼四吃'))) ||
      v.is_real_shot || v.content_kind === 'real_shot' || (v.tags && v.tags.includes('路径A'))
    );

    const epInfo = fastMixParseEpisodeInfo(v.title || v.name || '');
    const isSeriesEp = Boolean(epInfo.episode > 0);
    const seriesBaseName = epInfo.series || (isSeriesEp ? '__common_series__' : '');

    const presetList = Array.isArray(v.preset_tasks) ? v.preset_tasks : [];
    const skipPlats = new Set([...(v.done_platforms || []), ...(v.busy_platforms || [])].map(normalizePlatformName));
    platforms.forEach(plat => {
      const accList = platformAccountsMap[plat];
      // 已发布/已定时/执行中的平台自动跳过
      if (skipPlats.has(plat)) return;
      // 有预设任务：沿用预设的账号、标题、文案、封面与时间
      const preset = presetList.find(t => normalizePlatformName(t.platform) === plat);
      if (preset) {
        const presetAcc = accList.find(a => String(a.id) === String(preset.account_id));
        if (presetAcc) {
          const serKey = isSeriesEp ? (seriesBaseName + '__' + presetAcc.id) : '';
          const lastSerDt = serKey ? seriesAccountTracker[serKey] : null;

          let pt = String(preset.publish_time || '').replace(' ', 'T').slice(0, 16);
          const ptDt = pt ? new Date(pt) : null;
          let notice = '📌 沿用预设任务的时间';

          const isSeriesInverted = isSeriesEp && lastSerDt && ptDt && (ptDt.getTime() <= lastSerDt.getTime());

          if (!ptDt || isNaN(ptDt.getTime()) || ptDt.getTime() < minAllowedMs || isSeriesInverted) {
            const allocBase = (isSeriesEp && lastSerDt)
              ? formatLocalDatetimeInput(new Date(lastSerDt.getTime() + 24 * 3600 * 1000))
              : baseInputStr;
            const alloc = allocateSmartAccountScheduleTime(presetAcc.id, allocBase, prefHour, prefMin, accountTracker, minAllowedMs, getVideoResourceId(v));
            pt = alloc.publish_time;
            notice = isSeriesInverted
              ? ('🛡️ 合集分集顺延：接续第' + (epInfo.episode - 1) + '集，顺延至 ' + pt.replace('T', ' ').slice(5))
              : ('⚠️ 预设时间已过或不足 2 小时，已改排到 ' + pt.replace('T', ' '));
          } else {
            // 沿用预设时间也要守两条规则：每号每天最多 1 条（含 3 小时同窗口互斥）、同一块地同平台隔天发
            if (!accountTracker[presetAcc.id]) {
              const ex = getAccountExistingPublishSchedule(presetAcc.id);
              const rd = {};
              Object.keys(ex.resourceDates || {}).forEach(k => { rd[k] = new Set(ex.resourceDates[k]); });
              accountTracker[presetAcc.id] = { dates: new Set(ex.dates), times: [...ex.times], resourceDates: rd };
            }
            const tr = accountTracker[presetAcc.id];
            const ylh = getVideoResourceId(v) || String(preset.ylh_id || '');
            const dStr = pt.slice(0, 10);
            const dayHit = tr.dates.has(dStr) || tr.times.some(ex => Math.abs(ptDt.getTime() - ex.dt.getTime()) < 3.0 * 3600 * 1000);
            const resHit = isResourceTooClose(tr.resourceDates, ylh, dStr);
            if (dayHit || resHit) {
              const alloc = allocateSmartAccountScheduleTime(presetAcc.id, pt, ptDt.getHours(), ptDt.getMinutes(), accountTracker, minAllowedMs, ylh);
              const why = (dayHit && resHit) ? '这个号当天已有一条，且同一块地同平台要隔天发' : (resHit ? '同一块地同平台要隔天发' : '这个号当天已有一条');
              notice = '🛡️ 预设 ' + pt.replace('T', ' ').slice(5) + ' ' + why + '，已顺延到 ' + alloc.publish_time.replace('T', ' ').slice(5);
              pt = alloc.publish_time;
            } else {
              tr.dates.add(dStr);
              tr.times.push({ dt: ptDt, timeStr: pt });
              if (ylh) {
                if (!tr.resourceDates[ylh]) tr.resourceDates[ylh] = new Set();
                tr.resourceDates[ylh].add(dStr);
              }
            }
          }

          if (isSeriesEp && serKey && pt) {
            seriesAccountTracker[serKey] = new Date(pt);
          }

          DIRECT_PUB_PLAN_TASKS.push({
            plan_no: taskNo++,
            video_index: vIdx,
            video_path: v.video_path,
            cover_path: preset.cover_path || v.cover_path || v.poster_url || '',
            media_id: preset.media_id || v.media_id,
            title: preset.title || v.title || ('成片_' + (vIdx + 1)),
            topic: preset.topic || v.topic || '',
            copywriting: preset.copywriting || v.copywriting || v.description || '',
            content_kind: v.content_kind || '',
            ylh_id: preset.ylh_id || v.ylh_id || '',
            account_id: presetAcc.id,
            account_name: presetAcc.nickname || presetAcc.name || presetAcc.id,
            platform: presetAcc.platform || plat,
            publish_time: pt,
            preset_task_id: preset.task_id,
            schedule_notice: notice,
            platform_available_accounts: accList
          });
          return;
        }
      }
      let acc;
      if (isPathAVideo) {
        // 路径A成片专属铁律：默认优先发布至 抖音1号 与 视频号1号（中心主号）
        acc = accList.find(a => String(a.id).endsWith('_center') || String(a.slot) === '1' || (a.nickname && a.nickname.includes('中心')) || (a.name && a.name.includes('中心'))) || accList[0];
      } else {
        // 矩阵日常成片：轮流分配给同平台的不同账号，确保同平台每个成片绝不重复
        acc = accList[vIdx % accList.length];
      }

      // 根据预设选择档位偏好
      let targetPrefHour = prefHour;
      let targetPrefMin = prefMin;
      if (preset === 'four_stage_random') {
        const hoursMap = [7, 11, 17, 20];
        targetPrefHour = hoursMap[vIdx % 4];
        targetPrefMin = Math.floor(Math.random() * 31);
      } else if (preset === 'peak_slots') {
        targetPrefHour = (vIdx % 2 === 0) ? 11 : 19;
        targetPrefMin = 30;
      }

      const serKey = isSeriesEp ? (seriesBaseName + '__' + acc.id) : '';
      const lastSerDt = serKey ? seriesAccountTracker[serKey] : null;

      let allocBase = baseInputStr;
      if (isSeriesEp && lastSerDt) {
        allocBase = formatLocalDatetimeInput(new Date(lastSerDt.getTime() + 24 * 3600 * 1000));
      }

      // 核心调度：为该账号寻找下一个空白日期与安全窗口（单日单号限1条 + 同窗口互斥）
      const schedAlloc = allocateSmartAccountScheduleTime(
        acc.id,
        allocBase,
        targetPrefHour,
        targetPrefMin,
        accountTracker,
        minAllowedMs,
        getVideoResourceId(v)
      );

      if (isSeriesEp && serKey && schedAlloc.publish_time) {
        seriesAccountTracker[serKey] = new Date(schedAlloc.publish_time);
      }

      DIRECT_PUB_PLAN_TASKS.push({
        plan_no: taskNo++,
        video_index: vIdx,
        video_path: v.video_path,
        cover_path: v.cover_path || v.poster_url || '',
        media_id: v.media_id,
        title: v.title || ('成片_' + (vIdx + 1)),
        topic: v.topic || '',
        copywriting: v.copywriting || v.description || '',
        content_kind: v.content_kind || '',
        ylh_id: v.ylh_id || '',
        account_id: acc.id,
        account_name: acc.nickname || acc.name || acc.id,
        platform: acc.platform || plat,
        publish_time: schedAlloc.publish_time,
        schedule_notice: schedAlloc.schedule_notice || '',
        platform_available_accounts: accList
      });
    });
  });

  // 渲染表格
  renderDirectPubPlanTable();

  // 展开面板
  const planCard = document.getElementById('directPubPlanPreviewCard');
  if (planCard) planCard.style.display = 'block';

  const badgeEl = document.getElementById('directPubPlanTaskCountBadge');
  if (badgeEl) {
    const platLabels = platforms.map(p => p === 'douyin' ? '抖音' : (p === 'wechat' ? '视频号' : p)).join(' + ');
    badgeEl.innerText = '（已为 ' + validCheckedVideos.length + ' 部成片分配至 ' + selectedAccounts.length + ' 个账号 [' + platLabels + ']，同平台错峰防重：共 ' + DIRECT_PUB_PLAN_TASKS.length + ' 个任务）';
  }

  const hintEl = document.getElementById('directPubPlanStatusHint');
  if (hintEl) {
    hintEl.innerText = '✅ 排期计划已生成并就绪！已启用同平台消重机制，单片绝不重复发布至同平台';
    hintEl.style.color = '#34d399';
  }

  DIRECT_PUB_PLAN_GENERATED = true;
}

function renderDirectPubPlanTable() {
  const tbody = document.getElementById('directPubPlanTableBody');
  if (!tbody) return;

  if (DIRECT_PUB_PLAN_TASKS.length === 0) {
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center; padding:14px; color:var(--dim)">暂无排期任务</td></tr>';
    return;
  }

  const nowMs = Date.now();
  let rowsHtml = '';
  DIRECT_PUB_PLAN_TASKS.forEach((task, idx) => {
    const isDouyin = normalizePlatformName(task.platform) === 'douyin';
    const platBadge = isDouyin
      ? '<span style="padding:1px 5px; border-radius:3px; background:rgba(244,63,94,.15); color:#f43f5e; font-size:10px; font-weight:700">🎵 抖音</span>'
      : '<span style="padding:1px 5px; border-radius:3px; background:rgba(16,185,129,.15); color:#10b981; font-size:10px; font-weight:700">📺 视频号</span>';

    const isExecutingOrDone = Boolean(task.exec_status);

    // 账号展示或同平台可选账号切换下拉框
    let accHtml = '';
    const availAccs = task.platform_available_accounts || [];
    if (!isExecutingOrDone && availAccs.length > 1) {
      let optHtml = '';
      availAccs.forEach(a => {
        const isSel = String(a.id) === String(task.account_id) ? ' selected' : '';
        optHtml += '<option value="' + escapeHtml(a.id) + '"' + isSel + '>' + escapeHtml(a.nickname || a.name || a.id) + '</option>';
      });
      accHtml = '<div style="display:flex; align-items:center; gap:6px">' + platBadge +
        '<select class="styled-select" style="font-size:11px; padding:2px 6px; height:26px; max-width:145px" onchange="onDirectPubPlanItemAccountChange(' + idx + ', this.value)">' +
        optHtml +
        '</select></div>';
    } else {
      accHtml = '<div style="display:flex; align-items:center; gap:6px">' + platBadge + '<span style="font-weight:600">' + escapeHtml(task.account_name) + '</span></div>';
    }

    // 计划发布时间（执行中/已完成转为固定显示）
    let timeHtml = '';
    if (!isExecutingOrDone) {
      timeHtml = '<input type="datetime-local" class="styled-input" style="font-size:12px; padding:3px 6px; width:195px" value="' + (task.publish_time || '') + '" onchange="onDirectPubPlanItemTimeChange(' + idx + ', this.value)">';
    } else {
      timeHtml = '<span style="font-size:12px; font-weight:600; color:var(--text)">' + (task.publish_time ? task.publish_time.replace('T', ' ') : '⚡ 立即发布') + '</span>';
    }

    // 执行状态与风控详情列
    let statusColHtml = '';
    let actionColHtml = '';

    if (!isExecutingOrDone) {
      // 提交前：计算与当前时间的提前量（规则：不足 2 小时默认立即发布）
      const targetDt = new Date(task.publish_time);
      let baseStatus = '';
      if (!task.publish_time || isNaN(targetDt.getTime())) {
        baseStatus = '<span style="color:#38bdf8; font-weight:700">🚀 立即发布</span>';
      } else {
        const diffHours = (targetDt.getTime() - nowMs) / (3600 * 1000);
        if (diffHours >= 2.0) {
          baseStatus = '<span style="color:#34d399; font-weight:600">✅ 提前 ' + diffHours.toFixed(1) + 'h (平台定时)</span>';
        } else {
          const leadHint = diffHours > 0 ? ('提前 ' + (diffHours * 60).toFixed(0) + 'm') : ('已过档期 ' + (Math.abs(diffHours) * 60).toFixed(0) + 'm');
          baseStatus = '<span style="color:#38bdf8; font-weight:700">🚀 立即发布</span> ' +
            '<span style="color:#94a3b8; font-size:11px" title="档期在2小时内或已过档期不足2小时，系统按立即发布处理">(' + leadHint + '<2h)</span>';
        }
      }

      // 动态检测该任务是否与表格中其他任务发生同账号撞车（同日或间隔<3h）
      let collisionWarning = '';
      if (task.publish_time && !isNaN(targetDt.getTime())) {
        const curDateStr = formatLocalDateOnly(targetDt);
        for (let j = 0; j < DIRECT_PUB_PLAN_TASKS.length; j++) {
          if (j === idx) continue;
          const other = DIRECT_PUB_PLAN_TASKS[j];
          if (String(other.account_id) === String(task.account_id) && other.publish_time) {
            const otherDt = new Date(other.publish_time);
            if (!isNaN(otherDt.getTime())) {
              const otherDateStr = formatLocalDateOnly(otherDt);
              const diffMs = Math.abs(targetDt.getTime() - otherDt.getTime());
              if (curDateStr === otherDateStr || diffMs < 3.0 * 3600 * 1000) {
                collisionWarning = '<div style="font-size:10px; color:#f59e0b; font-weight:700; margin-top:2px; display:inline-flex; align-items:center; gap:4px">' +
                  '⚠️ 与任务#' + (j + 1) + '同日/同窗口撞车 ' +
                  '<a href="javascript:void(0)" onclick="autoShiftDirectPubPlanTask(' + idx + ')" style="color:#38bdf8; text-decoration:underline; font-weight:600" title="自动顺延至次日">顺延+1天</a>' +
                  '</div>';
                break;
              }
            }
          }
        }
      }

      const noticeHtml = task.schedule_notice
        ? '<div style="font-size:10px; color:#34d399; margin-top:2px" title="' + escapeHtml(task.schedule_notice) + '">' + escapeHtml(task.schedule_notice) + '</div>'
        : '';

      statusColHtml = '<div style="display:flex; flex-direction:column; gap:1px">' +
        baseStatus +
        collisionWarning +
        noticeHtml +
        '</div>';

      actionColHtml = '<button type="button" class="btn btn-secondary btn-small" onclick="removeDirectPubPlanTask(' + idx + ')" style="padding:1px 6px; font-size:11px; color:#f87171" title="移除此任务">✕</button>';
    } else {
      // 提交后/执行中/已完成：实时展示执行状态与原因反馈
      if (task.exec_failed) {
        const isLoginErr = (task.exec_message || '').includes('登录') || (task.exec_message || '').includes('LoginPending') || (task.exec_message || '').includes('未通过登录核验');
        const loginBtn = isLoginErr ? ('<button type="button" class="btn btn-primary btn-small" style="font-size:10px; padding:2px 6px; margin-top:3px; align-self:flex-start" onclick="matrixLaunchBrowserLogin(\'' + escapeHtml(task.platform) + '\', \'' + escapeHtml(task.slot || 1) + '\', \'' + escapeHtml(task.account_id || '') + '\')">🔑 唤起扫码登录</button>') : '';
        statusColHtml = '<div style="display:flex; flex-direction:column; gap:2px">' +
          '<span style="color:#f43f5e; font-weight:700; font-size:11px">❌ ' + escapeHtml(task.exec_status || '发布失败') + '</span>' +
          '<span style="color:#f87171; font-size:11px; max-width:230px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap" title="' + escapeHtml(task.exec_message) + '">' + escapeHtml(task.exec_message || '执行异常') + '</span>' +
          loginBtn +
          '</div>';
      } else if (task.exec_skipped) {
        statusColHtml = '<div style="display:flex; flex-direction:column; gap:2px">' +
          '<span style="color:#f59e0b; font-weight:700; font-size:11px">🛑 防重跳过</span>' +
          '<span style="color:#fbbf24; font-size:11px; max-width:230px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap" title="' + escapeHtml(task.exec_message) + '">' + escapeHtml(task.exec_message || '同平台历史已发布') + '</span>' +
          '</div>';
      } else if (task.exec_success) {
        statusColHtml = '<div style="display:flex; flex-direction:column; gap:2px">' +
          '<span style="color:#10b981; font-weight:700; font-size:11px">✅ ' + escapeHtml(task.exec_status) + '</span>' +
          '<span style="color:#34d399; font-size:11px; max-width:230px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap" title="' + escapeHtml(task.exec_message) + '">' + escapeHtml(task.exec_message || '已成功入库') + '</span>' +
          '</div>';
      } else if (task.exec_status === '执行中' || task.exec_status === '发布中') {
        statusColHtml = '<div style="display:flex; flex-direction:column; gap:2px">' +
          '<span style="color:#38bdf8; font-weight:700; font-size:11px">🔄 ' + escapeHtml(task.exec_status) + '</span>' +
          '<span style="color:#94a3b8; font-size:11px; max-width:230px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap" title="' + escapeHtml(task.exec_message) + '">' + escapeHtml(task.exec_message || '调起浏览器中...') + '</span>' +
          '</div>';
      } else {
        statusColHtml = '<span style="color:#94a3b8; font-size:11px">⏳ ' + escapeHtml(task.exec_status || '排队等待中') + '</span>';
      }

      if (task.publish_url) {
        actionColHtml = '<a href="' + escapeHtml(task.publish_url) + '" target="_blank" class="btn btn-secondary btn-small" style="padding:1px 6px; font-size:11px; color:#38bdf8" title="查看发布链接">🔗</a>';
      } else if (task.exec_success) {
        actionColHtml = '<span style="color:#10b981; font-weight:700">✓</span>';
      } else if (task.exec_failed) {
        actionColHtml = '<span style="color:#f43f5e; font-weight:700">✕</span>';
      } else if (task.exec_skipped) {
        actionColHtml = '<span style="color:#f59e0b; font-weight:700">⊘</span>';
      } else {
        actionColHtml = '<span style="color:var(--dim); font-size:10px">...</span>';
      }
    }

    rowsHtml += '<tr style="border-bottom:1px solid rgba(255,255,255,0.05); transition:background 0.2s" onmouseover="this.style.background=\'rgba(255,255,255,0.03)\'" onmouseout="this.style.background=\'transparent\'">' +
      '<td style="padding:8px 10px; color:var(--dim); font-weight:600">' + task.plan_no + '</td>' +
      '<td style="padding:8px 10px; max-width:260px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--text)" title="' + escapeHtml(task.title) + '">' +
        '<span style="color:#38bdf8; font-weight:600; margin-right:4px">🎬</span>' + escapeHtml(task.title) +
      '</td>' +
      '<td style="padding:8px 10px; color:var(--text); white-space:nowrap">' + accHtml + '</td>' +
      '<td style="padding:8px 10px">' + timeHtml + '</td>' +
      '<td style="padding:8px 10px">' + statusColHtml + '</td>' +
      '<td style="padding:8px 10px; text-align:center">' + actionColHtml + '</td>' +
    '</tr>';
  });

  tbody.innerHTML = rowsHtml;
}

function onDirectPubPlanItemAccountChange(idx, newAccId) {
  if (DIRECT_PUB_PLAN_TASKS[idx]) {
    const task = DIRECT_PUB_PLAN_TASKS[idx];
    const avail = task.platform_available_accounts || [];
    const found = avail.find(a => String(a.id) === String(newAccId));
    if (found) {
      task.account_id = found.id;
      task.account_name = found.nickname || found.name || found.id;
      task.platform = found.platform || task.platform;
    }
    renderDirectPubPlanTable();
  }
}


function autoShiftDirectPubPlanTask(idx) {
  if (DIRECT_PUB_PLAN_TASKS[idx]) {
    const t = DIRECT_PUB_PLAN_TASKS[idx];
    const dt = new Date(t.publish_time);
    if (!isNaN(dt.getTime())) {
      dt.setDate(dt.getDate() + 1);
      t.publish_time = formatLocalDatetimeInput(dt);
      t.schedule_notice = '🛡️ 已顺延+1天避开撞车：' + formatLocalDateOnly(dt);
      renderDirectPubPlanTable();
      if (typeof showToast === 'function') {
        showToast('已为任务#' + (idx + 1) + ' 自动顺延至 ' + formatLocalDateOnly(dt), 'info');
      }
    }
  }
}
window.autoShiftDirectPubPlanTask = autoShiftDirectPubPlanTask;

function removeDirectPubPlanTask(idx) {
  if (DIRECT_PUB_PLAN_TASKS[idx]) {
    DIRECT_PUB_PLAN_TASKS.splice(idx, 1);
    DIRECT_PUB_PLAN_TASKS.forEach((t, i) => { t.plan_no = i + 1; });
    renderDirectPubPlanTable();
    const badgeEl = document.getElementById('directPubPlanTaskCountBadge');
    if (badgeEl) {
      badgeEl.innerText = '（已调整，剩余 ' + DIRECT_PUB_PLAN_TASKS.length + ' 个任务）';
    }
  }
}

function onDirectPubPlanItemTimeChange(idx, newVal) {
  if (DIRECT_PUB_PLAN_TASKS[idx]) {
    const minAllowed = Date.now() + 2 * 3600 * 1000;
    const dt = new Date(newVal);
    if (!newVal || isNaN(dt.getTime()) || dt.getTime() < minAllowed) {
      if (typeof showToast === 'function') {
        showToast('⚠️ 平台官方定时要求提前至少 2 小时，不足 2 小时或过期时间系统将默认转为立即发布', 'warning');
      }
    }
    DIRECT_PUB_PLAN_TASKS[idx].publish_time = newVal;
    renderDirectPubPlanTable();
  }
}

function updateDirectPubSummary() {
  const summaryEl = document.getElementById('directPubSelectedSummary');
  const countBadgeEl = document.getElementById('directPubVideoCountBadge');
  const checkedBoxes = Array.from(document.querySelectorAll('.direct-pub-video-check:checked')).filter(ck => !ck.disabled);
  const validCheckedVideos = checkedBoxes
    .map(ck => DIRECT_PUB_VIDEOS[parseInt(ck.value, 10)])
    .filter(v => v && !v.is_published);
  const checkedAccBoxes = Array.from(document.querySelectorAll('.direct-pub-acc-check:checked'));

  if (countBadgeEl) {
    countBadgeEl.innerText = '已选 ' + validCheckedVideos.length + ' 部';
  }

  // 视频或账号勾选变动时，提醒重新确定排期
  if (DIRECT_PUB_PLAN_GENERATED) {
    onDirectPubTimeSlotChanged();
  }

  if (!summaryEl) return;
  if (validCheckedVideos.length === 0) {
    summaryEl.innerText = '未选择成片（请勾选至少1部未发布成片）';
    summaryEl.style.color = '#f87171';
  } else if (checkedAccBoxes.length === 0) {
    summaryEl.innerText = '已选 ' + validCheckedVideos.length + ' 部成片，未选择目标账号';
    summaryEl.style.color = '#f87171';
  } else {
    // 按照平台消重规则计算任务总数：每个成片在同一平台仅发 1 个账号
    const platMap = {};
    checkedAccBoxes.forEach(b => {
      const p = normalizePlatformName(b.dataset.platform || 'douyin');
      platMap[p] = (platMap[p] || 0) + 1;
    });
    const platCount = Object.keys(platMap).length;
    const totalTasks = validCheckedVideos.length * platCount;
    const hasSamePlatMulti = Object.values(platMap).some(c => c > 1);
    const modeHint = hasSamePlatMulti ? '（同平台多账号错峰轮播，单片绝不重发）' : '';
    summaryEl.innerText = '已选 ' + validCheckedVideos.length + ' 部成片 × ' + checkedAccBoxes.length + ' 个账号（共 ' + totalTasks + ' 个任务' + modeHint + '）';
    summaryEl.style.color = '#34d399';
  }
}

async function submitDirectPublish() {
  const checkedVideoBoxes = Array.from(document.querySelectorAll('.direct-pub-video-check:checked')).filter(ck => !ck.disabled);
  const checkedAccBoxes = Array.from(document.querySelectorAll('.direct-pub-acc-check:checked'));
  const btn = document.getElementById('btnDirectPubSubmit');
  const notice = document.getElementById('directPubStatusNotice');

  if (checkedVideoBoxes.length === 0) {
    alert('请先勾选要发布的成片视频（支持多选，仅未发布过的成片可发布）！');
    return;
  }
  const selectedVideos = checkedVideoBoxes
    .map(b => DIRECT_PUB_VIDEOS[parseInt(b.value, 10)])
    .filter(v => directPubVideoSelectable(v));

  if (selectedVideos.length === 0) {
    alert('所选成片均已成功发布过，禁止重复发布！请选择未发布的新成片。');
    return;
  }

  const accountIds = checkedAccBoxes.map(b => b.value);
  if (accountIds.length === 0) {
    alert('请至少勾选一个目标发布账号！');
    return;
  }

  // 严密安全门禁：检查所选账号的本地登录态是否正常
  const unreadyAccs = [];
  accountIds.forEach(aid => {
    const st = DIRECT_PUB_ACCOUNT_LOGIN_STATUS && DIRECT_PUB_ACCOUNT_LOGIN_STATUS[aid];
    if (st && !st.is_logged_in) {
      unreadyAccs.push((st.name || aid) + ' (' + (st.detail || '未登录') + ')');
    }
  });
  if (unreadyAccs.length > 0) {
    const ok = confirm(
      '⚠️ 目标账号登录态未就绪拦截：\n\n' +
      '检测到以下勾选的目标账号本地登录态尚未就绪或已过期：\n' +
      '• ' + unreadyAccs.join('\n• ') + '\n\n' +
      '直接提交将导致浏览器无法进入发布后台！\n' +
      '建议先点击对应账号右侧的【唤起】完成扫码或登录。\n\n' +
      '是否仍要继续强行发布？'
    );
    if (!ok) return;
  }

  const modeRadios = document.getElementsByName('directPubExecMode');
  let execMode = 'now';
  for (const r of modeRadios) {
    if (r.checked) {
      execMode = r.value;
      break;
    }
  }

  const isExecuteNow = (execMode === 'now');

  // 确保排期清单已就绪（按同平台消重规则分配任务）
  if (!DIRECT_PUB_PLAN_GENERATED || DIRECT_PUB_PLAN_TASKS.length === 0) {
    generateDirectPubPlan();
  }
  if (DIRECT_PUB_PLAN_TASKS.length === 0) {
    alert('排期计划生成失败，请检查选中的成片与账号！');
    return;
  }

  // 严密安全门禁：单账号单日限1条与同窗口（<3小时）撞车自动自愈顺延
  const accDatesSeen = {};
  let hadCollision = false;
  DIRECT_PUB_PLAN_TASKS.forEach((t, idx) => {
    if (!t.publish_time) return;
    const dt = new Date(t.publish_time);
    if (isNaN(dt.getTime())) return;
    const aid = String(t.account_id);
    const dStr = formatLocalDateOnly(dt);
    if (!accDatesSeen[aid]) accDatesSeen[aid] = [];
    accDatesSeen[aid].push({ task: t, dt: dt, dStr: dStr, idx: idx });
  });

  for (const aid in accDatesSeen) {
    const list = accDatesSeen[aid];
    if (list.length > 1) {
      for (let i = 0; i < list.length; i++) {
        for (let j = i + 1; j < list.length; j++) {
          const itemA = list[i];
          const itemB = list[j];
          const diffMs = Math.abs(itemA.dt.getTime() - itemB.dt.getTime());
          if (itemA.dStr === itemB.dStr || diffMs < 3.0 * 3600 * 1000) {
            hadCollision = true;
            // 自动顺延 itemB 至下一天
            const nextDt = new Date(itemB.dt.getTime() + 24 * 3600 * 1000);
            itemB.task.publish_time = formatLocalDatetimeInput(nextDt);
            itemB.task.schedule_notice = '🛡️ 安全水闸自愈：已自动跨天顺延至 ' + formatLocalDateOnly(nextDt);
            itemB.dt = nextDt;
            itemB.dStr = formatLocalDateOnly(nextDt);
          }
        }
      }
    }
  }

  if (hadCollision) {
    renderDirectPubPlanTable();
  }

  // 严密安全门禁：校验同一个视频是否被错误发布到了同一个平台
  const seenVideoPlat = new Set();
  for (const t of DIRECT_PUB_PLAN_TASKS) {
    const p = normalizePlatformName(t.platform);
    const key = (t.video_path || t.title) + '::' + p;
    if (seenVideoPlat.has(key)) {
      alert('排期计划校验失败：成片《' + t.title + '》在【' + (p === 'douyin' ? '抖音' : '视频号') + '】平台分配了多个账号！\n同平台禁止重复发布相同成片，请调整后再提交。');
      return;
    }
    seenVideoPlat.add(key);
  }

  const nowMs = Date.now();
  let immediatePlanTasks = [];
  let scheduledPlanTasks = [];

  // 规则：不足 2 小时默认立即发布，>= 2 小时设置平台官方定时排期
  DIRECT_PUB_PLAN_TASKS.forEach(t => {
    const dt = new Date(t.publish_time);
    const isUnder2h = (isExecuteNow && !t.preset_task_id) || !t.publish_time || isNaN(dt.getTime()) || (dt.getTime() - nowMs) < (2.0 * 3600 * 1000);
    if (isUnder2h) {
      immediatePlanTasks.push(t);
    } else {
      scheduledPlanTasks.push(t);
    }
  });

  const sampleTitle = selectedVideos[0].title || '';
  const titleHint = selectedVideos.length === 1 ? ('《' + sampleTitle + '》') : ('《' + sampleTitle + '》等 ' + selectedVideos.length + ' 部成片');
  
  let confirmMsg = '';
  const presetPlanTasks = DIRECT_PUB_PLAN_TASKS.filter(t => t.preset_task_id);
  const presetLines = presetPlanTasks.map(t => '• ' + directPubPlatZh(normalizePlatformName(t.platform)) + '·' + String(t.account_name || t.account_id).split('\n').pop().replace(/（[^）]*）\s*$/, '').trim() + '：《' + t.title + '》 ' + String(t.publish_time || '立即').replace('T', ' ')).join('\n');
  if (presetPlanTasks.length > 0 && presetPlanTasks.length === DIRECT_PUB_PLAN_TASKS.length) {
    confirmMsg = '确认按预设任务发布？共 ' + presetPlanTasks.length + ' 个任务（已发布/已定时的平台已自动跳过）：\n\n' + presetLines +
      '\n\n（离现在 2 小时以上的设平台定时，不足 2 小时的立即发布；系统将在后台自动打开浏览器执行，请勿移动鼠标）';
  } else if (isExecuteNow) {
    confirmMsg = '确认立即启动浏览器将 ' + titleHint + ' 分配发布至 ' + accountIds.length + ' 个账号（共 ' + DIRECT_PUB_PLAN_TASKS.length + ' 个任务，同平台防重单发）？\n（系统将在后台自动按顺序打开浏览器发布，请勿移动鼠标）';
  } else {
    if (immediatePlanTasks.length > 0 && scheduledPlanTasks.length > 0) {
      confirmMsg = '确认提交待发布任务排期清单？\n\n' +
        '• ⚡ 立即发布: ' + immediatePlanTasks.length + ' 个任务（排期距当前不足 2 小时，已默认转为立即发布）\n' +
        '• 📅 平台定时: ' + scheduledPlanTasks.length + ' 个任务（已满足提前 2 小时要求，后台设置平台官方定时）\n' +
        '• 任务总数: ' + DIRECT_PUB_PLAN_TASKS.length + ' 个（同平台防重单发）\n\n' +
        '（系统将在后台自动打开浏览器执行，请勿移动鼠标）';
    } else if (immediatePlanTasks.length > 0 && scheduledPlanTasks.length === 0) {
      confirmMsg = '确认提交待发布任务清单？\n\n' +
        '• 全部 ' + immediatePlanTasks.length + ' 个任务将【立即发布】（排期距当前不足 2 小时，已默认转为立即发布）\n\n' +
        '（系统将在后台自动打开浏览器执行立即发布，请勿移动鼠标）';
    } else {
      const times = scheduledPlanTasks.map(t => t.publish_time).filter(Boolean).sort();
      const rangeStr = times.length > 1 ? (times[0] + ' ~ ' + times[times.length - 1]) : (times[0] || '');
      confirmMsg = '确认立即启动浏览器为 ' + titleHint + ' 在 ' + accountIds.length + ' 个账号后台设置官方定时发布？\n\n' +
        '• 任务总数: ' + scheduledPlanTasks.length + ' 个（同平台防重单发）\n' +
        '• 排期跨度: ' + rangeStr + '\n\n' +
        '（系统将在后台立即自动打开浏览器上传并在平台后台设置定时排期，设置完成后由官方云端排期托管，本地无需等待）';
    }
  }

  if (!await confirm(confirmMsg)) return;

  btn.disabled = true;
  btn.innerText = '正在提交...';
  if (notice) {
    notice.style.display = 'block';
    notice.className = 'status info';
    notice.innerText = isExecuteNow
      ? ('正在创建 ' + DIRECT_PUB_PLAN_TASKS.length + ' 个发布任务并启动浏览器立即发布...')
      : (immediatePlanTasks.length > 0 && scheduledPlanTasks.length > 0
          ? ('正在创建 ' + DIRECT_PUB_PLAN_TASKS.length + ' 个任务（' + immediatePlanTasks.length + ' 个立即发布，' + scheduledPlanTasks.length + ' 个平台定时）并启动浏览器执行...')
          : (immediatePlanTasks.length > 0
              ? ('正在创建 ' + DIRECT_PUB_PLAN_TASKS.length + ' 个任务并启动浏览器立即发布...')
              : ('正在创建 ' + DIRECT_PUB_PLAN_TASKS.length + ' 个排期任务并启动浏览器依次设置平台定时...')));
  }

  try {
    const payload = {
      account_ids: accountIds,
      videos: selectedVideos,
      publish_time: isExecuteNow ? null : (DIRECT_PUB_PLAN_TASKS[0]?.publish_time || null),
      execute_now: isExecuteNow,
      task_plan: DIRECT_PUB_PLAN_TASKS.map(t => {
        const dt = new Date(t.publish_time);
        const isUnder2h = (isExecuteNow && !t.preset_task_id) || !t.publish_time || isNaN(dt.getTime()) || (dt.getTime() - nowMs) < (2.0 * 3600 * 1000);
        return {
          ...t,
          is_immediate: isUnder2h,
          publish_time: isUnder2h ? '' : (t.publish_time ? t.publish_time.replace('T', ' ') + (t.publish_time.length === 16 ? ':00' : '') : '')
        };
      })
    };

    const res = await api('matrix_direct_publish', payload);

    if (!res || !res.success) {
      throw new Error(res ? res.error : '创建发布任务失败');
    }

    const taskIds = res.task_ids || [];
    if (taskIds.length > 0) {
      // 回填 task_id 至当前排期表格，并标记初始状态
      taskIds.forEach((tid, i) => {
        if (DIRECT_PUB_PLAN_TASKS[i]) {
          DIRECT_PUB_PLAN_TASKS[i].task_id = tid;
          DIRECT_PUB_PLAN_TASKS[i].exec_status = '排期中';
          DIRECT_PUB_PLAN_TASKS[i].exec_message = '任务已创建，等待后台调度浏览器...';
        }
      });
      renderDirectPubPlanTable();

      btn.disabled = true;
      btn.innerText = '⏳ 正在调起浏览器发布...';

      // 启动实时轮询跟踪与反馈
      startDirectPubStatusPolling(taskIds);
    } else {
      if (notice) {
        notice.className = 'status success';
        notice.innerText = '✅ ' + (res.message || '发布任务已提交成功！');
      }
      btn.disabled = false;
      btn.innerText = '🚀 确认提交发布';
    }

    if (typeof fastMixLoadPublishSummary === 'function') {
      fastMixLoadPublishSummary();
    }
    if (typeof loadPublishReceiptHistory === 'function') {
      loadPublishReceiptHistory();
    }
    if (typeof fastMixRefreshStatus === 'function') {
      fastMixRefreshStatus();
    }
  } catch (err) {
    if (notice) {
      notice.className = 'status error';
      notice.innerText = '❌ 提交发布异常: ' + (err ? err.message : '');
    }
    btn.disabled = false;
    btn.innerText = '🚀 确认提交发布';
    alert('提交发布失败: ' + (err ? err.message : ''));
  }
}

// ══════════════════════════════════════════════════════════════
// ⚡ 矩阵发布批次实时状态轮询与结果反馈引擎
// ══════════════════════════════════════════════════════════════
window.DIRECT_PUB_POLL_INTERVAL = null;

function startDirectPubStatusPolling(taskIds) {
  if (window.DIRECT_PUB_POLL_INTERVAL) {
    clearInterval(window.DIRECT_PUB_POLL_INTERVAL);
    window.DIRECT_PUB_POLL_INTERVAL = null;
  }

  const notice = document.getElementById('directPubStatusNotice');
  const btn = document.getElementById('btnDirectPubSubmit');
  let isPolling = false;
  let pollCount = 0;
  const maxPolls = 150; // 最长监测 5 分钟 (150 * 2s)

  const pollStatus = async () => {
    if (isPolling) return; // 严格防并发：上一轮未完成绝不堆叠发起新请求
    isPolling = true;
    pollCount++;

    try {
      if (pollCount > maxPolls) {
        clearInterval(window.DIRECT_PUB_POLL_INTERVAL);
        window.DIRECT_PUB_POLL_INTERVAL = null;
        if (btn) {
          btn.disabled = false;
          btn.innerText = '🚀 确认提交发布';
        }
        if (notice) {
          notice.className = 'status warning';
          notice.innerHTML = '<div style="font-weight:700">⏱️ 发布状态轮询监测已达 5 分钟上限，请点击下方「刷新台账」查看最终发布结果。</div>';
        }
        return;
      }

      const res = await api('matrix_batch_publish_status', { task_ids: taskIds });
      if (!res || !res.success) return;

      const total = res.total || taskIds.length;
      const finished = res.finished_count || 0;
      const successN = res.success_count || 0;
      const skippedN = res.skipped_count || 0;
      const failedN = res.failed_count || 0;
      const percent = total > 0 ? Math.round((finished / total) * 100) : 0;

      // 1. 同步任务状态至排期确认单 DIRECT_PUB_PLAN_TASKS 并实时重新渲染表格
      const statusTasks = res.tasks || [];
      const taskMap = {};
      statusTasks.forEach(st => { taskMap[String(st.id)] = st; });

      DIRECT_PUB_PLAN_TASKS.forEach(planTask => {
        const st = taskMap[String(planTask.task_id)];
        if (st) {
          planTask.exec_status = st.status;
          planTask.exec_message = st.message;
          planTask.exec_success = st.is_success;
          planTask.exec_skipped = st.is_skipped;
          planTask.exec_failed = st.is_failed;
          planTask.publish_url = st.publish_url;
        }
      });
      renderDirectPubPlanTable();

      // 2. 渲染动态状态卡片与进度条
      if (notice) {
        notice.style.display = 'block';

        if (!res.is_all_finished) {
          // 正在执行中
          if (btn) {
            btn.disabled = true;
            btn.innerText = '⏳ 发布中 (' + finished + '/' + total + ')...';
          }
          notice.className = 'status info';
          notice.innerHTML =
            '<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px">' +
              '<div style="display:flex; align-items:center; gap:8px">' +
                '<span style="display:inline-block; width:12px; height:12px; border:2px solid #38bdf8; border-top-color:transparent; border-radius:50%; animation:spin 1s linear infinite"></span>' +
                '<span style="font-weight:700; font-size:13px; color:#38bdf8">🚀 正在通过后台浏览器执行矩阵发布...</span>' +
                '<span style="font-size:12px; color:var(--text-secondary)">(' + finished + '/' + total + ' 已完成)</span>' +
              '</div>' +
              '<div style="display:flex; gap:10px; font-size:11px">' +
                '<span style="color:#10b981; font-weight:600">✅ 成功 ' + successN + '</span>' +
                '<span style="color:#f59e0b; font-weight:600">🛑 跳过 ' + skippedN + '</span>' +
                '<span style="color:#f43f5e; font-weight:600">❌ 失败 ' + failedN + '</span>' +
              '</div>' +
            '</div>' +
            '<div style="background:rgba(255,255,255,0.08); height:6px; border-radius:3px; overflow:hidden; margin-bottom:6px">' +
              '<div style="width:' + percent + '%; height:100%; background:linear-gradient(90deg, #38bdf8, #10b981); transition:width 0.4s ease"></div>' +
            '</div>' +
            '<div style="font-size:11px; color:#94a3b8; display:flex; justify-content:space-between">' +
              '<span>后台正按顺序依次调起浏览器完成上传、Gemini合规审核与平台定时排期设置，请勿移动鼠标抢占窗口。</span>' +
              '<span style="font-weight:700; color:#38bdf8">' + percent + '%</span>' +
            '</div>';
        } else {
          // 全部完成，停止轮询，弹出结算卡片
          clearInterval(window.DIRECT_PUB_POLL_INTERVAL);
          window.DIRECT_PUB_POLL_INTERVAL = null;

          if (btn) {
            btn.disabled = false;
            btn.innerText = '🚀 确认提交发布';
          }

          const hasIssues = (failedN > 0 || skippedN > 0);
          notice.className = hasIssues ? 'status warning' : 'status success';

          // 构建详细结算原因列表
          let issueListHtml = '';
          statusTasks.forEach(st => {
            const rowTitle = escapeHtml(st.title || '成片视频');
            const rowAcc = escapeHtml(st.account_name || '平台账号');
            const rowMsg = escapeHtml(st.message || '');
            if (st.is_failed) {
              issueListHtml += '<div style="padding:5px 0; border-bottom:1px solid rgba(255,255,255,0.05); display:flex; gap:8px; align-items:flex-start">' +
                '<span style="color:#f43f5e; font-weight:700; flex-shrink:0; font-size:11px">❌ 拦截失败</span>' +
                '<span style="color:var(--text); font-weight:600; flex-shrink:0">《' + rowTitle + '》(' + rowAcc + '):</span>' +
                '<span style="color:#f87171; flex:1">' + (rowMsg || '安全或系统拦截') + '</span>' +
              '</div>';
            } else if (st.is_skipped) {
              issueListHtml += '<div style="padding:5px 0; border-bottom:1px solid rgba(255,255,255,0.05); display:flex; gap:8px; align-items:flex-start">' +
                '<span style="color:#f59e0b; font-weight:700; flex-shrink:0; font-size:11px">🛑 防重跳过</span>' +
                '<span style="color:var(--text); font-weight:600; flex-shrink:0">《' + rowTitle + '》(' + rowAcc + '):</span>' +
                '<span style="color:#fbbf24; flex:1">' + (rowMsg || '同平台历史已发布') + '</span>' +
              '</div>';
            } else if (st.is_success) {
              const ptHint = st.publish_time ? ('平台官方定时 [' + st.publish_time + ']') : '立即公开发布';
              issueListHtml += '<div style="padding:5px 0; border-bottom:1px solid rgba(255,255,255,0.05); display:flex; gap:8px; align-items:flex-start">' +
                '<span style="color:#10b981; font-weight:700; flex-shrink:0; font-size:11px">✅ 发布成功</span>' +
                '<span style="color:var(--text); font-weight:600; flex-shrink:0">《' + rowTitle + '》(' + rowAcc + '):</span>' +
                '<span style="color:#34d399; flex:1">' + ptHint + ' - ' + (rowMsg || '已成功入库') + '</span>' +
              '</div>';
            }
          });

          notice.innerHTML =
            '<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px">' +
              '<div style="display:flex; align-items:center; gap:8px">' +
                '<span style="font-size:16px">' + (hasIssues ? '⚠️' : '🎉') + '</span>' +
                '<span style="font-weight:700; font-size:14px; color:' + (hasIssues ? '#f59e0b' : '#34d399') + '">' +
                  (hasIssues ? '本批次发布执行完成（包含拦截或防重跳过）' : '本批次发布任务已全部成功完成！') +
                '</span>' +
              '</div>' +
              '<div style="display:flex; gap:8px">' +
                '<button type="button" class="btn btn-secondary btn-small" onclick="loadPublishReceiptHistory(); if(typeof fastMixLoadPublishSummary===\'function\') fastMixLoadPublishSummary();" style="font-size:11px; padding:2px 8px">🔄 刷新台账</button>' +
                '<button type="button" class="btn btn-secondary btn-small" onclick="document.getElementById(\'directPubStatusNotice\').style.display=\'none\'" style="font-size:11px; padding:2px 8px">✕ 关闭</button>' +
              '</div>' +
            '</div>' +
            '<div style="display:flex; gap:16px; margin-bottom:10px; background:rgba(0,0,0,0.25); padding:8px 12px; border-radius:6px; font-size:12px">' +
              '<div>🎯 <span style="color:var(--dim)">总任务数:</span> <b style="color:var(--text)">' + total + '</b></div>' +
              '<div>✅ <span style="color:var(--dim)">成功:</span> <b style="color:#10b981">' + successN + '</b></div>' +
              '<div>🛑 <span style="color:var(--dim)">跳过:</span> <b style="color:#f59e0b">' + skippedN + '</b></div>' +
              '<div>❌ <span style="color:var(--dim)">拦截/失败:</span> <b style="color:#f43f5e">' + failedN + '</b></div>' +
            '</div>' +
            '<div style="font-size:12px; max-height:160px; overflow-y:auto; background:rgba(0,0,0,0.2); padding:6px 10px; border-radius:6px">' +
              issueListHtml +
            '</div>';

          // 自动刷新可用成片与历史回执
          if (typeof fastMixLoadPublishSummary === 'function') fastMixLoadPublishSummary();
          if (typeof loadPublishReceiptHistory === 'function') loadPublishReceiptHistory();
          if (typeof loadPublishableVideos === 'function') loadPublishableVideos();
        }
      }
    } catch (pollErr) {
      console.warn('[startDirectPubStatusPolling] 轮询异常:', pollErr);
    } finally {
      isPolling = false;
    }
  };

  pollStatus();
  window.DIRECT_PUB_POLL_INTERVAL = setInterval(pollStatus, 2000);
}

// 混剪子页签切换时自动触发快速发布数据初始化
(function() {
  const _origSwitch = window.switchFastMixSubTab;
  window.switchFastMixSubTab = function(tabName) {
    if (typeof _origSwitch === 'function') {
      try { _origSwitch.apply(this, arguments); } catch (e) { console.error(e); }
    }
    if (tabName === 'publishing') {
      setTimeout(() => {
        try {
          loadPublishableVideos();
          loadDirectPubAccounts();
          initDirectPubDefaultTimeSlots();
        } catch (err) {}
      }, 50);
    }
  };
})();

// ══════════════════════════════════════════════════════════════
// ☁️ 谷歌云盘素材挂载与拉取交互引擎 (Google Drive Integration)
// ══════════════════════════════════════════════════════════════
window.GDRIVE_MODAL_STATE = {
  isOpen: false,
  currentRelPath: '本机归档/03_图片',
  filterType: 'all',
  folders: [],
  files: [],
  selectedPaths: new Set(),
  isImporting: false,
  status: null,
};

async function openGoogleDriveModal(initRelPath) {
  let modal = document.getElementById('googleDriveModal');
  if (!modal) {
    modal = document.createElement('div');
    modal.id = 'googleDriveModal';
    modal.style.cssText = 'position:fixed; inset:0; background:rgba(0,0,0,0.85); z-index:11500; display:flex; align-items:center; justify-content:center; padding:16px; backdrop-filter:blur(6px)';
    modal.onclick = e => { if (e.target === modal && !window.GDRIVE_MODAL_STATE.isImporting) closeGoogleDriveModal(); };
    document.body.appendChild(modal);
  }

  if (initRelPath !== undefined && initRelPath !== null) {
    window.GDRIVE_MODAL_STATE.currentRelPath = initRelPath;
  }
  window.GDRIVE_MODAL_STATE.selectedPaths.clear();
  window.GDRIVE_MODAL_STATE.isOpen = true;

  renderGoogleDriveModalSkeleton();
  await loadGoogleDriveData();
}

function closeGoogleDriveModal() {
  const modal = document.getElementById('googleDriveModal');
  if (modal) modal.remove();
  window.GDRIVE_MODAL_STATE.isOpen = false;
}

function renderGoogleDriveModalSkeleton() {
  const modal = document.getElementById('googleDriveModal');
  if (!modal) return;
  modal.innerHTML = `
    <div style="background:var(--card, #1e293b); border-radius:14px; width:920px; max-width:96vw; height:85vh; max-height:820px; overflow:hidden; padding:20px 24px; border:1px solid rgba(66,133,244,0.3); display:flex; flex-direction:column; box-shadow:0 25px 50px -12px rgba(0,0,0,0.7)">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; border-bottom:1px solid rgba(255,255,255,0.08); padding-bottom:12px">
        <div style="display:flex; align-items:center; gap:10px">
          <span style="font-size:24px">☁️</span>
          <div>
            <h3 style="margin:0; font-size:16px; font-weight:700; color:#60a5fa; display:flex; align-items:center; gap:8px">
              Google Drive 谷歌云盘素材挂载与拉取
              <span id="gdriveAccountTag" style="font-size:11px; padding:2px 8px; border-radius:12px; background:rgba(59,130,246,0.15); color:#93c5fd; border:1px solid rgba(59,130,246,0.3)">读取中...</span>
            </h3>
            <div style="font-size:11px; color:var(--dim, #94a3b8); margin-top:2px">
              macOS 本地挂载直联 · 毫秒级云端素材拉取与预览 · 确保出片时 100% 本地极速渲染
            </div>
          </div>
        </div>
        <button onclick="closeGoogleDriveModal()" style="background:none; border:none; color:var(--dim, #94a3b8); font-size:24px; cursor:pointer; line-height:1">×</button>
      </div>

      <!-- Quick Folders -->
      <div id="gdriveQuickFolders" style="display:flex; gap:8px; overflow-x:auto; padding-bottom:8px; margin-bottom:10px; flex-shrink:0"></div>

      <!-- Breadcrumbs & Filter Bar -->
      <div style="display:flex; justify-content:space-between; align-items:center; gap:12px; background:rgba(0,0,0,0.25); padding:8px 12px; border-radius:8px; margin-bottom:12px; flex-shrink:0; flex-wrap:wrap">
        <div id="gdriveBreadcrumbs" style="display:flex; align-items:center; gap:6px; font-size:12px; color:var(--dim, #94a3b8); flex:1; min-width:240px; overflow-x:auto"></div>
        <div style="display:flex; gap:6px; align-items:center">
          <div style="display:flex; background:rgba(255,255,255,0.05); border-radius:6px; padding:2px">
            <button class="btn btn-small" id="gdriveFilter_all" onclick="setGoogleDriveFilter('all')" style="padding:3px 8px; font-size:11px; background:#3b82f6; color:#fff">全部</button>
            <button class="btn btn-small" id="gdriveFilter_video" onclick="setGoogleDriveFilter('video')" style="padding:3px 8px; font-size:11px; background:transparent; color:var(--dim)">视频</button>
            <button class="btn btn-small" id="gdriveFilter_image" onclick="setGoogleDriveFilter('image')" style="padding:3px 8px; font-size:11px; background:transparent; color:var(--dim)">图片</button>
          </div>
          <button class="btn btn-secondary btn-small" onclick="toggleGoogleDriveSelectAll()" style="padding:3px 8px; font-size:11px">全选/反选</button>
        </div>
      </div>

      <!-- Content Area (Grid) -->
      <div id="gdriveContentArea" style="flex:1; overflow-y:auto; padding-right:4px">
        <div style="text-align:center; padding:60px 20px; color:var(--dim, #94a3b8)">
          <div style="font-size:24px; margin-bottom:8px">⏳</div>
          <div>正在加载云盘目录...</div>
        </div>
      </div>

      <!-- Mode Explainer Banner -->
      <div style="background:rgba(59,130,246,0.08); border:1px solid rgba(59,130,246,0.25); border-radius:8px; padding:8px 12px; margin-top:8px; display:flex; align-items:center; justify-content:space-between; flex-shrink:0; flex-wrap:wrap; gap:6px">
        <div style="font-size:11px; color:#93c5fd; display:flex; align-items:center; gap:6px">
          <span style="font-size:14px">⚡</span>
          <span><b>模式 A（推荐）</b>：无需等待下载，PIL / FFmpeg 直联云端文件流进行零拷贝渲染出片，0 本地磁盘占用</span>
        </div>
        <div style="font-size:11px; color:var(--dim); display:flex; align-items:center; gap:4px">
          <span>📦 模式 B：冷冻复制选定素材至本地素材库</span>
        </div>
      </div>

      <!-- Footer Actions -->
      <div style="display:flex; justify-content:space-between; align-items:center; margin-top:10px; border-top:1px solid rgba(255,255,255,0.08); padding-top:10px; flex-shrink:0; flex-wrap:wrap; gap:10px">
        <div id="gdriveSelectionStats" style="font-size:12px; color:var(--dim, #94a3b8)">已选择 0 项素材</div>
        <div style="display:flex; gap:10px; align-items:center">
          <button id="btnGdriveUseDirectly" class="btn btn-primary" onclick="useGoogleDriveDirectly(window.GDRIVE_MODAL_STATE.currentRelPath)" style="padding:8px 18px; font-size:12px; font-weight:700; background:linear-gradient(135deg,#0284c7,#2563eb); color:#fff; box-shadow:0 2px 8px rgba(37,99,235,0.4); border:none" title="启用模式 A：无需本地下载，零拷贝直接将当前云盘目录作为混剪素材">⚡ 模式 A：零拷贝直接混剪（设为当前出片目录）</button>
          <button id="btnGdriveImport" class="btn btn-secondary" onclick="gdriveImportSelected()" style="padding:8px 14px; font-size:12px; background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.15)">📦 模式 B：拉取选定项至本地</button>
        </div>
      </div>
    </div>
  `;
}

async function loadGoogleDriveData() {
  try {
    const statusRes = await api('gdrive_status');
    if (!statusRes || !statusRes.success || !statusRes.mounted) {
      const area = document.getElementById('gdriveContentArea');
      if (area) {
        area.innerHTML = `
          <div style="text-align:center; padding:60px 20px; color:#f87171">
            <div style="font-size:28px; margin-bottom:8px">⚠️</div>
            <div style="font-weight:600; font-size:14px">Google Drive 未挂载</div>
            <div style="font-size:12px; color:var(--dim); margin-top:6px">请在 Mac 上启动 Google Drive 客户端，挂载点为 ~/Library/CloudStorage/GoogleDrive-your-email@example.com</div>
          </div>`;
      }
      return;
    }

    window.GDRIVE_MODAL_STATE.status = statusRes;
    const tag = document.getElementById('gdriveAccountTag');
    if (tag) {
      tag.textContent = `${statusRes.account} (${statusRes.quota_total})`;
    }

    const quickEl = document.getElementById('gdriveQuickFolders');
    if (quickEl && Array.isArray(statusRes.quick_folders)) {
      quickEl.innerHTML = statusRes.quick_folders.map(q => {
        const isActive = window.GDRIVE_MODAL_STATE.currentRelPath === q.rel_path;
        return `
          <button onclick="gdriveNavigate('${escapeHtml(q.rel_path)}')" class="btn btn-small" style="padding:4px 10px; font-size:11px; white-space:nowrap; border-radius:14px; background:${isActive ? 'rgba(59,130,246,0.25)' : 'rgba(255,255,255,0.05)'}; color:${isActive ? '#60a5fa' : 'var(--text)'}; border:1px solid ${isActive ? 'rgba(59,130,246,0.5)' : 'transparent'}">
            ${escapeHtml(q.title)}
          </button>`;
      }).join('') + `
        <button onclick="gdriveNavigate('')" class="btn btn-small" style="padding:4px 10px; font-size:11px; white-space:nowrap; border-radius:14px; background:rgba(255,255,255,0.05); color:var(--text)">
          🏠 根目录
        </button>`;
    }

    await gdriveFetchCurrentFolder();
  } catch (err) {
    const area = document.getElementById('gdriveContentArea');
    if (area) {
      area.innerHTML = `<div style="text-align:center; padding:40px; color:#f87171">加载失败: ${escapeHtml(err.message || String(err))}</div>`;
    }
  }
}

function renderGoogleDriveBreadcrumbs(relPath) {
  const bcEl = document.getElementById('gdriveBreadcrumbs');
  if (!bcEl) return;
  const parts = (relPath || '').split('/').filter(Boolean);
  let html = `<span onclick="gdriveNavigate('')" style="cursor:pointer; color:#60a5fa; font-weight:600">☁️ 根目录</span>`;
  let accumulated = '';
  parts.forEach((p, idx) => {
    accumulated += (accumulated ? '/' : '') + p;
    const isLast = idx === parts.length - 1;
    const curPath = accumulated;
    html += ` <span style="color:var(--dim)">/</span> `;
    if (isLast) {
      html += `<span style="color:var(--text); font-weight:600">${escapeHtml(p)}</span>`;
    } else {
      html += `<span onclick="gdriveNavigate('${escapeHtml(curPath)}')" style="cursor:pointer; color:#60a5fa">${escapeHtml(p)}</span>`;
    }
  });
  bcEl.innerHTML = html;
}

async function gdriveFetchCurrentFolder() {
  const relPath = window.GDRIVE_MODAL_STATE.currentRelPath;
  const filterType = window.GDRIVE_MODAL_STATE.filterType;
  const area = document.getElementById('gdriveContentArea');
  if (area) {
    area.innerHTML = `
      <div style="text-align:center; padding:60px 20px; color:var(--dim, #94a3b8)">
        <div style="font-size:24px; margin-bottom:8px">⏳</div>
        <div>正在扫描云盘目录...</div>
      </div>`;
  }

  renderGoogleDriveBreadcrumbs(relPath);

  // 更新快捷按钮选中态
  const quickEl = document.getElementById('gdriveQuickFolders');
  if (quickEl && window.GDRIVE_MODAL_STATE.status) {
    const quicks = window.GDRIVE_MODAL_STATE.status.quick_folders || [];
    quickEl.innerHTML = quicks.map(q => {
      const isActive = window.GDRIVE_MODAL_STATE.currentRelPath === q.rel_path;
      return `
        <button onclick="gdriveNavigate('${escapeHtml(q.rel_path)}')" class="btn btn-small" style="padding:4px 10px; font-size:11px; white-space:nowrap; border-radius:14px; background:${isActive ? 'rgba(59,130,246,0.25)' : 'rgba(255,255,255,0.05)'}; color:${isActive ? '#60a5fa' : 'var(--text)'}; border:1px solid ${isActive ? 'rgba(59,130,246,0.5)' : 'transparent'}">
          ${escapeHtml(q.title)}
        </button>`;
    }).join('') + `
      <button onclick="gdriveNavigate('')" class="btn btn-small" style="padding:4px 10px; font-size:11px; white-space:nowrap; border-radius:14px; background:${!window.GDRIVE_MODAL_STATE.currentRelPath ? 'rgba(59,130,246,0.25)' : 'rgba(255,255,255,0.05)'}; color:${!window.GDRIVE_MODAL_STATE.currentRelPath ? '#60a5fa' : 'var(--text)'}">
        🏠 根目录
      </button>`;
  }

  const res = await api('gdrive_list_folder', { rel_path: relPath, filter_type: filterType });
  if (!res || !res.success) {
    if (area) {
      area.innerHTML = `<div style="text-align:center; padding:40px; color:#f87171">${escapeHtml((res && res.error) || '读取目录失败')}</div>`;
    }
    return;
  }

  window.GDRIVE_MODAL_STATE.folders = res.folders || [];
  window.GDRIVE_MODAL_STATE.files = res.files || [];
  renderGoogleDriveItems();
}

function renderGoogleDriveItems() {
  const area = document.getElementById('gdriveContentArea');
  if (!area) return;

  const folders = window.GDRIVE_MODAL_STATE.folders;
  const files = window.GDRIVE_MODAL_STATE.files;

  if (!folders.length && !files.length) {
    area.innerHTML = `
      <div style="text-align:center; padding:60px 20px; color:var(--dim, #94a3b8)">
        <div style="font-size:24px; margin-bottom:8px">📂</div>
        <div>当前目录下暂无子文件夹或媒体文件</div>
      </div>`;
    updateGoogleDriveSelectionStats();
    return;
  }

  let html = '';

  // 1. Folders section
  if (folders.length) {
    html += `
      <div style="margin-bottom:14px">
        <div style="font-size:11px; font-weight:700; color:var(--dim, #94a3b8); margin-bottom:6px">📁 子文件夹 (${folders.length})</div>
        <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(180px, 1fr)); gap:8px">
          ${folders.map(f => `
            <div onclick="gdriveNavigate('${escapeHtml(f.rel_path)}')" style="cursor:pointer; display:flex; align-items:center; gap:8px; padding:8px 10px; background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); border-radius:8px; transition:all .15s" onmouseenter="this.style.borderColor='rgba(59,130,246,0.5)'" onmouseleave="this.style.borderColor='rgba(255,255,255,0.08)'">
              <span style="font-size:18px">📁</span>
              <div style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:12px; color:var(--text, #e2e8f0); font-weight:500" title="${escapeHtml(f.name)}">
                ${escapeHtml(f.name)}
              </div>
            </div>
          `).join('')}
        </div>
      </div>`;
  }

  // 2. Files section
  if (files.length) {
    html += `
      <div>
        <div style="font-size:11px; font-weight:700; color:var(--dim, #94a3b8); margin-bottom:6px">🎬 媒体素材 (${files.length})</div>
        <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(150px, 1fr)); gap:10px">
          ${files.map(f => {
            const isSelected = window.GDRIVE_MODAL_STATE.selectedPaths.has(f.abs_path);
            const isVideo = f.type === 'video';
            const thumbUrl = f.media_url || '';
            let mediaPreview = '';
            if (thumbUrl) {
              if (isVideo) {
                mediaPreview = `<video src="${escapeHtml(thumbUrl)}" style="width:100%; height:85px; object-fit:cover; border-radius:6px; background:#000" muted preload="metadata"></video>`;
              } else {
                mediaPreview = `<img src="${escapeHtml(thumbUrl)}" style="width:100%; height:85px; object-fit:cover; border-radius:6px; background:#000" loading="lazy" />`;
              }
            } else {
              mediaPreview = `
                <div style="width:100%; height:85px; display:flex; align-items:center; justify-content:center; background:rgba(0,0,0,0.3); border-radius:6px; font-size:24px">
                  ${isVideo ? '🎬' : '🖼️'}
                </div>`;
            }

            return `
              <div onclick="gdriveToggleSelect('${escapeHtml(f.abs_path)}')" style="cursor:pointer; position:relative; padding:6px; background:${isSelected ? 'rgba(59,130,246,0.15)' : 'rgba(255,255,255,0.03)'}; border:2px solid ${isSelected ? '#3b82f6' : 'rgba(255,255,255,0.06)'}; border-radius:8px; transition:all .15s">
                <div style="position:absolute; top:8px; right:8px; z-index:2; width:20px; height:20px; border-radius:4px; background:${isSelected ? '#3b82f6' : 'rgba(0,0,0,0.6)'}; display:flex; align-items:center; justify-content:center; color:#fff; font-size:12px; font-weight:700; border:1px solid rgba(255,255,255,0.3)">
                  ${isSelected ? '✓' : ''}
                </div>
                ${mediaPreview}
                <div style="margin-top:6px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:11px; color:var(--text, #e2e8f0); font-weight:600" title="${escapeHtml(f.name)}">
                  ${escapeHtml(f.name)}
                </div>
                <div style="display:flex; justify-content:space-between; font-size:10px; color:var(--dim, #94a3b8); margin-top:2px">
                  <span>${escapeHtml(f.size_human)}</span>
                  <span>${escapeHtml(f.ext.toUpperCase())}</span>
                </div>
              </div>`;
          }).join('')}
        </div>
      </div>`;
  }

  area.innerHTML = html;
  updateGoogleDriveSelectionStats();
}

function gdriveNavigate(relPath) {
  window.GDRIVE_MODAL_STATE.currentRelPath = relPath;
  gdriveFetchCurrentFolder();
}

function setGoogleDriveFilter(type) {
  window.GDRIVE_MODAL_STATE.filterType = type;
  ['all', 'video', 'image'].forEach(t => {
    const el = document.getElementById(`gdriveFilter_${t}`);
    if (el) {
      if (t === type) {
        el.style.background = '#3b82f6';
        el.style.color = '#fff';
      } else {
        el.style.background = 'transparent';
        el.style.color = 'var(--dim)';
      }
    }
  });
  gdriveFetchCurrentFolder();
}

function gdriveToggleSelect(absPath) {
  if (window.GDRIVE_MODAL_STATE.selectedPaths.has(absPath)) {
    window.GDRIVE_MODAL_STATE.selectedPaths.delete(absPath);
  } else {
    window.GDRIVE_MODAL_STATE.selectedPaths.add(absPath);
  }
  renderGoogleDriveItems();
}

function toggleGoogleDriveSelectAll() {
  const files = window.GDRIVE_MODAL_STATE.files || [];
  if (!files.length) return;
  const allSelected = files.every(f => window.GDRIVE_MODAL_STATE.selectedPaths.has(f.abs_path));
  if (allSelected) {
    files.forEach(f => window.GDRIVE_MODAL_STATE.selectedPaths.delete(f.abs_path));
  } else {
    files.forEach(f => window.GDRIVE_MODAL_STATE.selectedPaths.add(f.abs_path));
  }
  renderGoogleDriveItems();
}

function updateGoogleDriveSelectionStats() {
  const count = window.GDRIVE_MODAL_STATE.selectedPaths.size;
  const statEl = document.getElementById('gdriveSelectionStats');
  if (statEl) {
    statEl.textContent = `已选择 ${count} 项素材`;
  }
}

function checkAndUpdateModeABadge() {
  const dirInput = document.getElementById('fastMixMaterialDir');
  const badge = document.getElementById('fastMixModeABadge');
  if (!dirInput || !badge) return;
  const val = dirInput.value.trim();
  const isGdrive = val.includes('GoogleDrive') || val.includes('CloudStorage');
  if (isGdrive) {
    let relPart = '';
    const match = val.match(/GoogleDrive-[^/]+\/(.+)$/);
    if (match && match[1]) {
      relPart = ' · ' + match[1].replace('我的云端硬盘/', '');
    }
    badge.textContent = `⚡ 模式 A：零拷贝直联${relPart}`;
    badge.style.display = 'inline-block';
  } else {
    badge.style.display = 'none';
  }
}
window.checkAndUpdateModeABadge = checkAndUpdateModeABadge;

async function useGoogleDriveDirectly(relPath) {
  let path = relPath;
  if (!path && window.GDRIVE_MODAL_STATE && window.GDRIVE_MODAL_STATE.currentRelPath) {
    path = window.GDRIVE_MODAL_STATE.currentRelPath;
  }
  if (!path) path = '本机归档/03_图片';

  let absPath = '';
  if (window.GDRIVE_MODAL_STATE.status && window.GDRIVE_MODAL_STATE.status.root_path) {
    absPath = window.GDRIVE_MODAL_STATE.status.root_path + '/' + path.replace(/^\//, '');
  } else {
    absPath = '/path/to/home/Library/CloudStorage/GoogleDrive-your-email@example.com/我的云端硬盘/' + path.replace(/^\//, '');
  }

  const dirInput = document.getElementById('fastMixMaterialDir');
  if (dirInput) {
    dirInput.value = absPath;
  }
  try {
    localStorage.setItem('agri_mode_a_gdrive_path', absPath);
    localStorage.setItem('agri_mode_a_rel_path', path);
  } catch (_) {}

  checkAndUpdateModeABadge();
  closeGoogleDriveModal();
  showToast(`⚡ 模式 A 激活：已零拷贝直连谷歌云盘 [${path}]，就绪出片！`, 'success');

  if (dirInput) {
    dirInput.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  if (typeof fastMixScanMaterials === 'function') {
    fastMixScanMaterials();
  }
}

async function gdriveImportSelected() {
  const selected = Array.from(window.GDRIVE_MODAL_STATE.selectedPaths);
  if (!selected.length) {
    return showToast('请至少选择一个要拉取的素材', 'warning');
  }

  const btn = document.getElementById('btnGdriveImport');
  if (btn) {
    btn.disabled = true;
    btn.textContent = '⏳ 正在拉取中...';
  }
  window.GDRIVE_MODAL_STATE.isImporting = true;

  try {
    const res = await api('gdrive_import_materials', {
      source_paths: selected,
      target_subfolder: ''
    });

    if (res && res.success) {
      showToast(`成功拉取 ${res.imported_count} 个云盘素材到本地素材库！`, 'success');
      const dirInput = document.getElementById('fastMixMaterialDir');
      if (dirInput) {
        dirInput.value = res.dest_dir;
      }
      closeGoogleDriveModal();
      if (typeof fastMixScanMaterials === 'function') {
        fastMixScanMaterials();
      }
      if (typeof materialOverviewLoadLibrary === 'function') {
        materialOverviewLoadLibrary();
      }
    } else {
      showToast((res && res.error) || '导入失败', 'error');
    }
  } catch (err) {
    showToast('拉取异常: ' + (err.message || String(err)), 'error');
  } finally {
    window.GDRIVE_MODAL_STATE.isImporting = false;
    if (btn) {
      btn.disabled = false;
      btn.textContent = '🚀 拉取选定素材并设为出片目录';
    }
  }
}

// ══════════════════════════════════════════════════════════════
// 🤖 谷歌云盘全盘智能寻材与端到端自动化出片引擎 (Autonomous Material Discovery & Creation)
// ══════════════════════════════════════════════════════════════
window.GDRIVE_AUTO_DISCOVER_STATE = {
  isOpen: false,
  isSearching: false,
  isApplying: false,
  isCreating: false,
  items: [],
  selectedIds: new Set(),
  lastQuery: null,
};

function fastMixOpenAutoDiscoverModal(defaultTopic, defaultCopywriting) {
  let modal = document.getElementById('gdriveAutoDiscoverModal');
  if (!modal) {
    modal = document.createElement('div');
    modal.id = 'gdriveAutoDiscoverModal';
    modal.style.cssText = 'position:fixed; inset:0; background:rgba(0,0,0,0.85); z-index:11600; display:flex; align-items:center; justify-content:center; padding:16px; backdrop-filter:blur(6px)';
    modal.onclick = e => {
      if (e.target === modal && !window.GDRIVE_AUTO_DISCOVER_STATE.isSearching && !window.GDRIVE_AUTO_DISCOVER_STATE.isCreating) {
        fastMixCloseAutoDiscoverModal();
      }
    };
    document.body.appendChild(modal);
  }

  // 获取已有主题文案作为初始填充建议
  let initialTopic = defaultTopic || '';
  let initialCopy = defaultCopywriting || '';
  if (!initialTopic) {
    const landEl = document.getElementById('fastmix_ownerLandDetails');
    if (landEl && landEl.value.trim()) {
      initialCopy = landEl.value.trim();
      const firstLine = initialCopy.split('\n')[0].replace(/[#*📝🌾\s]/g, '').trim();
      initialTopic = firstLine.slice(0, 30);
    }
  }

  window.GDRIVE_AUTO_DISCOVER_STATE.isOpen = true;
  window.GDRIVE_AUTO_DISCOVER_STATE.items = [];
  window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds.clear();

  renderAutoDiscoverModalSkeleton(initialTopic, initialCopy);
}
window.fastMixOpenAutoDiscoverModal = fastMixOpenAutoDiscoverModal;

function fastMixCloseAutoDiscoverModal() {
  const modal = document.getElementById('gdriveAutoDiscoverModal');
  if (modal) modal.remove();
  window.GDRIVE_AUTO_DISCOVER_STATE.isOpen = false;
}
window.fastMixCloseAutoDiscoverModal = fastMixCloseAutoDiscoverModal;

function renderAutoDiscoverModalSkeleton(initialTopic, initialCopy) {
  const modal = document.getElementById('gdriveAutoDiscoverModal');
  if (!modal) return;
  modal.innerHTML = `
    <div style="background:var(--card, #1e293b); border-radius:14px; width:980px; max-width:96vw; height:90vh; max-height:860px; overflow:hidden; padding:20px 24px; border:1px solid rgba(16,185,129,0.35); display:flex; flex-direction:column; box-shadow:0 25px 50px -12px rgba(0,0,0,0.75)">
      <!-- Modal Header -->
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; border-bottom:1px solid rgba(255,255,255,0.08); padding-bottom:12px; flex-shrink:0">
        <div style="display:flex; align-items:center; gap:10px">
          <span style="font-size:26px">🤖</span>
          <div>
            <h3 style="margin:0; font-size:16px; font-weight:700; color:#34d399; display:flex; align-items:center; gap:8px">
              Google Drive 全盘智能寻材与自动化出片
              <span style="font-size:11px; padding:2px 8px; border-radius:12px; background:rgba(16,185,129,0.15); color:#6ee7b7; border:1px solid rgba(16,185,129,0.3)">AI 语义匹配 · 零拷贝直联</span>
            </h3>
            <div style="font-size:11px; color:var(--dim, #94a3b8); margin-top:2px">
              跨 5TB 谷歌云盘 2700+ 高清媒体资产，毫秒级实体匹配优选素材，一键注入素材池或端到端智能合成出片
            </div>
          </div>
        </div>
        <button onclick="fastMixCloseAutoDiscoverModal()" style="background:none; border:none; color:var(--dim, #94a3b8); font-size:24px; cursor:pointer; line-height:1">×</button>
      </div>

      <!-- Presets & Search Input Form -->
      <div style="background:rgba(0,0,0,0.25); border-radius:10px; padding:12px 14px; margin-bottom:12px; flex-shrink:0; border:1px solid rgba(255,255,255,0.05)">
        <!-- Quick Preset Tags -->
        <div style="display:flex; align-items:center; gap:6px; margin-bottom:10px; flex-wrap:wrap">
          <span style="font-size:11px; color:var(--dim); font-weight:600">⚡ 常用题材模板：</span>
          <button type="button" class="btn btn-small" onclick="autoDiscoverApplyPreset('土地流转')" style="padding:2px 8px; font-size:11px; border-radius:10px; background:rgba(59,130,246,0.15); color:#93c5fd; border:1px solid rgba(59,130,246,0.3)">🌾 土地招商流转</button>
          <button type="button" class="btn btn-small" onclick="autoDiscoverApplyPreset('农机大棚')" style="padding:2px 8px; font-size:11px; border-radius:10px; background:rgba(16,185,129,0.15); color:#6ee7b7; border:1px solid rgba(16,185,129,0.3)">🚜 农机与大棚温室</button>
          <button type="button" class="btn btn-small" onclick="autoDiscoverApplyPreset('水利电力')" style="padding:2px 8px; font-size:11px; border-radius:10px; background:rgba(245,158,11,0.15); color:#fcd34d; border:1px solid rgba(245,158,11,0.3)">⚡ 水电管网配套</button>
          <button type="button" class="btn btn-small" onclick="autoDiscoverApplyPreset('田园风光')" style="padding:2px 8px; font-size:11px; border-radius:10px; background:rgba(168,85,247,0.15); color:#d8b4fe; border:1px solid rgba(168,85,247,0.3)">🏡 田园林盘航拍</button>
        </div>

        <div style="display:grid; grid-template-columns:1fr 1.6fr; gap:12px; margin-bottom:10px">
          <div>
            <label style="font-size:11px; font-weight:600; color:#e2e8f0; display:block; margin-bottom:4px">🎯 创作选题 / 业务关键词：</label>
            <input id="autoDiscoverTopicInput" class="styled-input" style="width:100%; box-sizing:border-box; font-size:12px; padding:7px 10px; border-radius:6px; background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.12); color:#fff" placeholder="例如：青白江土地招商流转、优质高标准农田" value="${escapeHtml(initialTopic)}" />
          </div>
          <div>
            <label style="font-size:11px; font-weight:600; color:#e2e8f0; display:block; margin-bottom:4px">📝 脚本文案 / 口播内容（支持整段输入提取实体）：</label>
            <input id="autoDiscoverCopyInput" class="styled-input" style="width:100%; box-sizing:border-box; font-size:12px; padding:7px 10px; border-radius:6px; background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.12); color:#fff" placeholder="例如：地势平坦、深井水源充足、变压器直达地头，适宜规模化设施农业种植..." value="${escapeHtml(initialCopy)}" />
          </div>
        </div>

        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px">
          <div style="display:flex; align-items:center; gap:12px; flex-wrap:wrap">
            <div style="display:flex; align-items:center; gap:6px; font-size:11px; color:var(--dim)">
              <span>媒体类型:</span>
              <select id="autoDiscoverMediaType" style="padding:4px 8px; border-radius:6px; font-size:11px; background:rgba(255,255,255,0.08); border:1px solid rgba(255,255,255,0.15); color:#fff">
                <option value="all">全部媒体 (优先视频)</option>
                <option value="video">仅动效视频 (mp4/mov)</option>
                <option value="image">仅高清图片 (jpg/png)</option>
              </select>
            </div>
            <div style="display:flex; align-items:center; gap:6px; font-size:11px; color:var(--dim)">
              <span>候选数量:</span>
              <select id="autoDiscoverCount" style="padding:4px 8px; border-radius:6px; font-size:11px; background:rgba(255,255,255,0.08); border:1px solid rgba(255,255,255,0.15); color:#fff">
                <option value="8">8 个素材</option>
                <option value="12">12 个素材</option>
                <option value="15" selected>15 个素材 (推荐)</option>
                <option value="20">20 个素材</option>
                <option value="30">30 个素材</option>
              </select>
            </div>
          </div>
          <button id="btnRunAutoDiscover" class="btn btn-primary" onclick="fastMixRunAutoDiscover()" style="padding:6px 18px; font-size:12px; font-weight:700; background:linear-gradient(135deg,#10b981,#059669); color:#fff; border:none; box-shadow:0 2px 8px rgba(16,185,129,0.35); cursor:pointer">
            🔍 开始全盘智能寻材
          </button>
        </div>
      </div>

      <!-- Results Area Header -->
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; flex-shrink:0">
        <div id="autoDiscoverStatusText" style="font-size:12px; color:var(--dim, #94a3b8)">
          等待发起寻材。输入关键词后点击开始，系统将毫秒级全盘智能优选镜头。
        </div>
        <div id="autoDiscoverSelectionControls" style="display:none; gap:6px; align-items:center">
          <button class="btn btn-secondary btn-small" onclick="autoDiscoverToggleSelectAll()" style="padding:3px 8px; font-size:11px">全选/反选</button>
        </div>
      </div>

      <!-- Results Scroll Area -->
      <div id="autoDiscoverResultsArea" style="flex:1; overflow-y:auto; padding-right:4px; border:1px solid rgba(255,255,255,0.06); border-radius:8px; background:rgba(0,0,0,0.15); padding:10px">
        <div style="text-align:center; padding:80px 20px; color:var(--dim, #94a3b8)">
          <div style="font-size:32px; margin-bottom:8px">💡</div>
          <div style="font-size:13px; font-weight:600">全盘自动寻材 · 零拷贝极速出片</div>
          <div style="font-size:11px; margin-top:4px; color:var(--dim); max-width:480px; margin-left:auto; margin-right:auto">
            系统具备农田实体语义词库，自动计算【文件名匹配 + 目录价值加权 + 视频优先级 + 文件规格 + 时效性】多维综合得分。
          </div>
        </div>
      </div>

      <!-- Footer Action Bar -->
      <div style="display:flex; justify-content:space-between; align-items:center; margin-top:12px; border-top:1px solid rgba(255,255,255,0.08); padding-top:12px; flex-shrink:0; flex-wrap:wrap; gap:10px">
        <div id="autoDiscoverStats" style="font-size:12px; color:var(--dim, #94a3b8)">尚未检索到素材</div>
        <div style="display:flex; gap:10px; align-items:center">
          <button id="btnAutoDiscoverApplyPool" class="btn btn-secondary" onclick="fastMixApplyDiscoveredToPool()" disabled style="padding:8px 16px; font-size:12px; background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.15); font-weight:600; cursor:not-allowed; opacity:0.5">
            📥 注入素材池 (零拷贝直联)
          </button>
          <button id="btnAutoDiscoverCreateMix" class="btn btn-primary" onclick="fastMixRunAutoCreate()" disabled style="padding:8px 20px; font-size:12px; font-weight:700; background:linear-gradient(135deg,#0284c7,#2563eb); color:#fff; border:none; box-shadow:0 2px 8px rgba(37,99,235,0.4); cursor:not-allowed; opacity:0.5">
            🚀 一键全自动端到端出片
          </button>
        </div>
      </div>
    </div>
  `;
}

function autoDiscoverApplyPreset(type) {
  const tInput = document.getElementById('autoDiscoverTopicInput');
  const cInput = document.getElementById('autoDiscoverCopyInput');
  if (!tInput || !cInput) return;
  if (type === '土地流转') {
    tInput.value = '青白江优质土地招商流转实录';
    cInput.value = '成片优质高标准农田土地招商，流转手续清晰，机耕道、深井水源与变电配套齐全，适合规模型产业入驻';
  } else if (type === '农机大棚') {
    tInput.value = '现代农业园区智能温室大棚与先进农机装备作业';
    cInput.value = '高标准连栋温室大棚作业实况，配备水肥一体化与大马力拖拉机现代农机装备，自动化种植高效运营';
  } else if (type === '水利电力') {
    tInput.value = '高标准农田变电站与深井节水灌溉设施实况';
    cInput.value = '三相动力电直通地头，配电变压器、机井泵房与水利渠系全线贯通，农业灌溉供电全保障';
  } else if (type === '田园风光') {
    tInput.value = '川西林盘田园综合体自然风光与生态航拍';
    cInput.value = '航拍秀美乡村田园风光，绿树成荫生态优美，适宜农文旅产业投资入驻，乡村振兴宜居宜业示范项目';
  }
}
window.autoDiscoverApplyPreset = autoDiscoverApplyPreset;

async function fastMixRunAutoDiscover() {
  const tInput = document.getElementById('autoDiscoverTopicInput');
  const cInput = document.getElementById('autoDiscoverCopyInput');
  const mSelect = document.getElementById('autoDiscoverMediaType');
  const cntSelect = document.getElementById('autoDiscoverCount');
  const btn = document.getElementById('btnRunAutoDiscover');
  const statusEl = document.getElementById('autoDiscoverStatusText');
  const area = document.getElementById('autoDiscoverResultsArea');

  const topic = tInput ? tInput.value.trim() : '';
  const copywriting = cInput ? cInput.value.trim() : '';
  const media_type = mSelect ? mSelect.value : 'all';
  const count = cntSelect ? parseInt(cntSelect.value, 10) : 15;

  if (!topic && !copywriting) {
    showToast('请输入创作主题或脚本文案', 'warning');
    if (tInput) tInput.focus();
    return;
  }

  window.GDRIVE_AUTO_DISCOVER_STATE.isSearching = true;
  if (btn) {
    btn.disabled = true;
    btn.textContent = '⏳ 正在全盘智能检索...';
  }
  if (statusEl) {
    statusEl.innerHTML = '<span style="color:#60a5fa">⏳ 正在遍历 Google Drive 5TB 云端目录并执行 NLP 实体打分...</span>';
  }
  if (area) {
    area.innerHTML = `
      <div style="text-align:center; padding:60px 20px; color:var(--dim, #94a3b8)">
        <div style="font-size:28px; margin-bottom:8px">🤖</div>
        <div style="font-size:13px; font-weight:600">正在分析语义与全盘匹配素材...</div>
        <div style="font-size:11px; margin-top:4px; color:var(--dim)">扫描 2,700+ 云端资产 · 计算多维综合权值 · 毫秒级返回优选序列</div>
      </div>
    `;
  }

  try {
    const res = await api('gdrive_auto_discover', {
      topic,
      copywriting,
      count,
      media_type,
    });

    if (res && res.success) {
      window.GDRIVE_AUTO_DISCOVER_STATE.items = res.items || [];
      window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds = new Set((res.items || []).map(it => it.id));
      window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery = res.query || {};

      renderAutoDiscoverResults(res);
      showToast(`🎯 智能寻材完成：全盘检索 ${res.total_scanned} 项，命中 ${res.matched_count} 项，精选前 ${res.count} 项！`, 'success');
    } else {
      if (area) {
        area.innerHTML = `
          <div style="text-align:center; padding:60px 20px; color:#f87171">
            <div style="font-size:28px; margin-bottom:8px">⚠️</div>
            <div style="font-weight:600">${escapeHtml(res && res.error ? res.error : '检索失败')}</div>
          </div>
        `;
      }
      showToast((res && res.error) || '检索失败', 'error');
    }
  } catch (err) {
    if (area) {
      area.innerHTML = `
        <div style="text-align:center; padding:60px 20px; color:#f87171">
          <div style="font-size:28px; margin-bottom:8px">❌</div>
          <div style="font-weight:600">请求异常: ${escapeHtml(err.message || String(err))}</div>
        </div>
      `;
    }
    showToast('寻材请求异常: ' + (err.message || String(err)), 'error');
  } finally {
    window.GDRIVE_AUTO_DISCOVER_STATE.isSearching = false;
    if (btn) {
      btn.disabled = false;
      btn.textContent = '🔍 重新全盘智能寻材';
    }
  }
}
window.fastMixRunAutoDiscover = fastMixRunAutoDiscover;

function renderAutoDiscoverResults(res) {
  const area = document.getElementById('autoDiscoverResultsArea');
  const statusEl = document.getElementById('autoDiscoverStatusText');
  const ctrlEl = document.getElementById('autoDiscoverSelectionControls');
  const btnApply = document.getElementById('btnAutoDiscoverApplyPool');
  const btnCreate = document.getElementById('btnAutoDiscoverCreateMix');

  const items = res.items || [];
  const kws = (res.query && res.query.keywords) || [];
  const kwBadges = kws.map(k => `<span style="display:inline-block; padding:1px 6px; font-size:10px; border-radius:8px; background:rgba(16,185,129,0.2); color:#6ee7b7; margin-right:4px">${escapeHtml(k)}</span>`).join('');

  if (statusEl) {
    statusEl.innerHTML = `
      <span>全盘扫描 <b>${res.total_scanned}</b> 项素材 · 智能命中 <b>${res.matched_count}</b> 项 · 提取实体关键词: ${kwBadges || '全类'}</span>
    `;
  }
  if (ctrlEl) ctrlEl.style.display = items.length ? 'flex' : 'none';

  if (!items.length) {
    if (area) {
      area.innerHTML = `
        <div style="text-align:center; padding:60px 20px; color:var(--dim)">
          <div style="font-size:28px; margin-bottom:8px">🔍</div>
          <div>未找到匹配度大于阈值的云端素材，建议尝试更换选题词或更丰富的文案</div>
        </div>
      `;
    }
    if (btnApply) { btnApply.disabled = true; btnApply.style.cursor = 'not-allowed'; btnApply.style.opacity = '0.5'; }
    if (btnCreate) { btnCreate.disabled = true; btnCreate.style.cursor = 'not-allowed'; btnCreate.style.opacity = '0.5'; }
    return;
  }

  // 渲染素材卡片网格
  if (area) {
    area.innerHTML = `
      <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(220px, 1fr)); gap:12px">
        ${items.map(it => {
          const isSelected = window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds.has(it.id);
          const isVid = it.type === 'video';
          const scoreColor = it.score >= 80 ? '#10b981' : (it.score >= 50 ? '#3b82f6' : '#f59e0b');
          const reasons = (it.matched_keywords || []).map(r => `<span style="display:inline-block; font-size:10px; padding:1px 4px; border-radius:4px; background:rgba(255,255,255,0.08); color:#cbd5e1; margin-right:3px; margin-bottom:2px">${escapeHtml(r)}</span>`).join('');

          let mediaPreview = '';
          if (it.media_url) {
            if (isVid) {
              mediaPreview = `<video src="${escapeHtml(it.media_url)}" preload="metadata" style="width:100%; height:110px; object-fit:cover; display:block" muted></video>`;
            } else {
              mediaPreview = `<img src="${escapeHtml(it.media_url)}" loading="lazy" style="width:100%; height:110px; object-fit:cover; display:block" />`;
            }
          } else {
            mediaPreview = `
              <div style="width:100%; height:110px; display:flex; align-items:center; justify-content:center; background:rgba(0,0,0,0.3); font-size:32px">
                ${isVid ? '🎬' : '🖼️'}
              </div>`;
          }

          return `
            <div onclick="autoDiscoverToggleItem('${it.id}')" style="background:${isSelected ? 'rgba(16,185,129,0.12)' : 'rgba(255,255,255,0.03)'}; border:1px solid ${isSelected ? 'rgba(16,185,129,0.5)' : 'rgba(255,255,255,0.08)'}; border-radius:10px; overflow:hidden; cursor:pointer; transition:all 0.15s ease; position:relative; display:flex; flex-direction:column">
              <!-- Score Badge -->
              <div style="position:absolute; top:6px; left:6px; z-index:2; padding:2px 6px; border-radius:6px; font-size:11px; font-weight:700; background:rgba(0,0,0,0.7); color:${scoreColor}; border:1px solid ${scoreColor}">
                🎯 ${it.score}分
              </div>
              <!-- Checkbox Indicator -->
              <div style="position:absolute; top:6px; right:6px; z-index:2; width:20px; height:20px; border-radius:50%; background:${isSelected ? '#10b981' : 'rgba(0,0,0,0.6)'}; border:2px solid ${isSelected ? '#fff' : 'rgba(255,255,255,0.4)'}; display:flex; align-items:center; justify-content:center; color:#fff; font-size:12px; font-weight:bold">
                ${isSelected ? '✓' : ''}
              </div>

              <!-- Media Preview -->
              <div style="position:relative; background:#0f172a">
                ${mediaPreview}
                <div style="position:absolute; bottom:4px; right:6px; padding:1px 5px; font-size:10px; border-radius:4px; background:rgba(0,0,0,0.7); color:#fff">
                  ${isVid ? '📹 视频' : '🖼️ 图片'} · ${it.size_human}
                </div>
              </div>

              <!-- Details & Tags -->
              <div style="padding:8px 10px; flex:1; display:flex; flex-direction:column; justify-content:space-between">
                <div style="font-size:12px; font-weight:600; color:#fff; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-bottom:4px" title="${escapeHtml(it.name)}">
                  ${escapeHtml(it.name)}
                </div>
                <div style="font-size:10px; color:var(--dim); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-bottom:6px" title="${escapeHtml(it.rel_path)}">
                  📂 ${escapeHtml(it.rel_path)}
                </div>
                <div style="display:flex; flex-wrap:wrap">
                  ${reasons}
                </div>
              </div>
            </div>
          `;
        }).join('')}
      </div>
    `;
  }

  updateAutoDiscoverStats();
}

function updateAutoDiscoverStats() {
  const statsEl = document.getElementById('autoDiscoverStats');
  const btnApply = document.getElementById('btnAutoDiscoverApplyPool');
  const btnCreate = document.getElementById('btnAutoDiscoverCreateMix');
  const total = window.GDRIVE_AUTO_DISCOVER_STATE.items.length;
  const selCount = window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds.size;

  if (statsEl) {
    statsEl.innerHTML = `已优选 <b>${selCount}</b> / ${total} 项云端素材 · 零拷贝直连出片`;
  }

  const hasSel = selCount > 0;
  if (btnApply) {
    btnApply.disabled = !hasSel;
    btnApply.style.cursor = hasSel ? 'pointer' : 'not-allowed';
    btnApply.style.opacity = hasSel ? '1' : '0.5';
  }
  if (btnCreate) {
    btnCreate.disabled = !hasSel;
    btnCreate.style.cursor = hasSel ? 'pointer' : 'not-allowed';
    btnCreate.style.opacity = hasSel ? '1' : '0.5';
  }
}

function autoDiscoverToggleItem(id) {
  if (window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds.has(id)) {
    window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds.delete(id);
  } else {
    window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds.add(id);
  }
  if (window.GDRIVE_AUTO_DISCOVER_STATE.items.length) {
    renderAutoDiscoverResults({
      items: window.GDRIVE_AUTO_DISCOVER_STATE.items,
      total_scanned: (window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery && window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery.total_scanned) || 2798,
      matched_count: (window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery && window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery.matched_count) || window.GDRIVE_AUTO_DISCOVER_STATE.items.length,
      count: window.GDRIVE_AUTO_DISCOVER_STATE.items.length,
      query: window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery || {},
    });
  }
}
window.autoDiscoverToggleItem = autoDiscoverToggleItem;

function autoDiscoverToggleSelectAll() {
  const items = window.GDRIVE_AUTO_DISCOVER_STATE.items || [];
  if (!items.length) return;
  const allSel = items.every(it => window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds.has(it.id));
  if (allSel) {
    window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds.clear();
  } else {
    items.forEach(it => window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds.add(it.id));
  }
  renderAutoDiscoverResults({
    items: window.GDRIVE_AUTO_DISCOVER_STATE.items,
    total_scanned: (window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery && window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery.total_scanned) || 2798,
    matched_count: (window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery && window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery.matched_count) || window.GDRIVE_AUTO_DISCOVER_STATE.items.length,
    count: window.GDRIVE_AUTO_DISCOVER_STATE.items.length,
    query: window.GDRIVE_AUTO_DISCOVER_STATE.lastQuery || {},
  });
}
window.autoDiscoverToggleSelectAll = autoDiscoverToggleSelectAll;

async function fastMixApplyDiscoveredToPool() {
  const selIds = window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds;
  const items = (window.GDRIVE_AUTO_DISCOVER_STATE.items || []).filter(it => selIds.has(it.id));
  if (!items.length) {
    showToast('请至少勾选一项素材', 'warning');
    return;
  }

  const btn = document.getElementById('btnAutoDiscoverApplyPool');
  if (btn) {
    btn.disabled = true;
    btn.textContent = '⏳ 正在注入素材池...';
  }

  try {
    const res = await api('gdrive_apply_to_pool', {
      items: items,
      clear_existing: false,
      pool_category: 'GoogleDrive智能寻材',
    });

    if (res && res.success) {
      showToast(`✅ 成功将 ${res.added_count} 项云端素材零拷贝注入素材池！总池数：${res.total_pool_count}`, 'success');
      fastMixCloseAutoDiscoverModal();

      // 刷新素材库与文件列表
      if (typeof fastMixListMaterialFiles === 'function') {
        fastMixListMaterialFiles();
      }
      if (typeof materialOverviewLoadLibrary === 'function') {
        materialOverviewLoadLibrary();
      }
    } else {
      showToast((res && res.error) || '注入素材池失败', 'error');
    }
  } catch (err) {
    showToast('注入异常: ' + (err.message || String(err)), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '📥 注入素材池 (零拷贝直联)';
    }
  }
}
window.fastMixApplyDiscoveredToPool = fastMixApplyDiscoveredToPool;

async function fastMixRunAutoCreate() {
  const selIds = window.GDRIVE_AUTO_DISCOVER_STATE.selectedIds;
  const items = (window.GDRIVE_AUTO_DISCOVER_STATE.items || []).filter(it => selIds.has(it.id));
  const tInput = document.getElementById('autoDiscoverTopicInput');
  const cInput = document.getElementById('autoDiscoverCopyInput');
  const topic = tInput ? tInput.value.trim() : '';
  const copywriting = cInput ? cInput.value.trim() : '';

  if (!items.length) {
    showToast('请至少勾选一项素材进行合成', 'warning');
    return;
  }

  const btn = document.getElementById('btnAutoDiscoverCreateMix');
  if (btn) {
    btn.disabled = true;
    btn.textContent = '⚡ 正在启动全自动出片引擎...';
  }

  try {
    const res = await api('gdrive_auto_create_mix', {
      topic,
      copywriting,
      material_count: items.length,
      template_id: 'ai_speed',
      media_type: 'all',
    });

    if (res && res.success) {
      showToast(`🎬 全自动出片启动成功！标题: 【${res.title}】，已匹配并锁定 ${res.materials_used_count} 个云端镜头`, 'success');
      fastMixCloseAutoDiscoverModal();

      // 切换到任务/合成列表并刷新
      if (typeof fastMixLoadTasks === 'function') {
        fastMixLoadTasks();
      }
      if (typeof loadPublishHistory === 'function') {
        loadPublishHistory();
      }
      const historyEl = document.getElementById('fastMixHistoryWrap') || document.getElementById('fastMixTasksContainer');
      if (historyEl) historyEl.scrollIntoView({ behavior: 'smooth' });
    } else {
      showToast((res && res.error) || '自动化出片启动失败', 'error');
    }
  } catch (err) {
    showToast('出片异常: ' + (err.message || String(err)), 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '🚀 一键全自动端到端出片';
    }
  }
}
window.fastMixRunAutoCreate = fastMixRunAutoCreate;

/* ═══════════════════════════════════════════════════════════════════════════
   🎬 实拍原片 ·「一鱼四吃」4条双平台安全区推广视频一键制作模块
   ═══════════════════════════════════════════════════════════════════════════ */
let REAL_SHOT_4PROMOS_TIMER = null;

async function initRealShotFourPromosPanel(overrideYlhId = '') {
  const sel = document.getElementById('realShot4PromosResourceSelect');
  const vInput = document.getElementById('realShot4PromosSourceVideo');
  if (!sel) return;

  // 1. 优先探测当前制作状态与历史成片，提取正在制作或最近制作的档案ID与主题
  let activeYlhId = overrideYlhId || (sel && sel.value) || '';
  let activeTheme = '';
  let renderedResults = null;

  let activeSpecs = null;
  let jobRunning = false;
  let statusYlh = '';

  try {
    const st = await api('matrix_real_shot_4promos_status');
    jobRunning = Boolean(st && st.status === 'running');
    statusYlh = (st && st.ylh_id) || '';
    if (st && st.ylh_id && !overrideYlhId) {
      activeYlhId = st.ylh_id;
    }
    if (st && st.theme) {
      activeTheme = st.theme;
    }
    if (st && Array.isArray(st.specs) && st.specs.length) {
      activeSpecs = st.specs;
    } else if (st && Array.isArray(st.results) && st.results.length) {
      activeSpecs = st.results.map((r, idx) => r.spec || {
        id: r.id || `promo_0${idx+1}`,
        title: r.title,
        copywriting: r.copywriting,
        clauses: r.clauses || [],
        voice: r.voice || r.voice_role,
        voice_name: r.voice_name,
        bgm: r.bgm,
        bgm_name: r.bgm_name,
        topic: r.topic,
        first_comment: r.first_comment,
        theme: r.theme || activeTheme,
        target_accounts_desc: r.target_accounts_desc,
      });
    }
    if (st && st.status === 'running') {
      const btn = document.getElementById('btnStartRealShot4Promos');
      if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ 正在合成 4 条成片...';
      }
      _updateRealShot4PromosProgressUI(st.progress || 10, st.message || '正在合成中...');
      // 🌟 增量展示：若后台已有部分成片提前落盘，立即在底部渲染已完成的成片卡片
      if (Array.isArray(st.results) && st.results.length) {
        window._lastRenderedPromoCount = st.results.length;
        renderRealShot4PromosCards(st.results);
      }
      _startRealShot4PromosPolling();
    } else if (st && Array.isArray(st.results) && st.results.length) {
      // 仅当状态返回的资源与当前选中资源一致时直接渲染
      if (!overrideYlhId || (st.ylh_id === overrideYlhId)) {
        renderedResults = st.results;
        window._lastRenderedPromoCount = st.results.length;
        if (!activeTheme) {
          activeTheme = st.theme || (st.results[0] && (st.results[0].theme || (st.results[0].spec && st.results[0].spec.theme))) || '';
        }
        renderRealShot4PromosCards(st.results);
      }
    }
  } catch (_) {}

  // 2. 若未从状态中探测到，检查本地缓存中的上次操作档案
  if (!activeYlhId) {
    try {
      activeYlhId = localStorage.getItem('real_shot_last_ylh_id') || '';
    } catch (_) {}
  }

  // 3. 拉取全部可用产业资源列表，并自动选中 activeYlhId
  try {
    const res = await api('matrix_real_shot_4promos_list');
    if (res && res.success && Array.isArray(res.items) && res.items.length) {
      if (!activeYlhId) {
        activeYlhId = res.default_ylh_id || 'YLHTD2026091501';
      }
      const exists = res.items.some(it => it.ylh_id === activeYlhId);
      if (!exists) {
        activeYlhId = res.default_ylh_id || res.items[0].ylh_id;
      }
      sel.innerHTML = res.items.map(it => {
        const yid = escapeHtml(it.ylh_id || '');
        const title = escapeHtml(it.title || yid);
        const vpath = escapeHtml(it.source_video || '');
        const selected = it.ylh_id === activeYlhId ? 'selected' : '';
        return `<option value="${yid}" data-video="${vpath}" ${selected}>${yid} · ${title}</option>`;
      }).join('');
      sel.value = activeYlhId;
      const opt = sel.options[sel.selectedIndex];
      if (opt && vInput && opt.getAttribute('data-video')) {
        vInput.value = opt.getAttribute('data-video');
      }
    }
  } catch (_) {}

  // 4. 从 MATRIX_STATE.mix_jobs 兜底查找成片（同时兼容 Array 列表与 Object 字典结构）
  if (!renderedResults) {
    const rawJobs = MATRIX_STATE?.mix_jobs;
    const jobsArr = Array.isArray(rawJobs) ? rawJobs : Object.values(rawJobs || {});
    const curYlh = (sel && sel.value) || activeYlhId || '';
    const targetJob = (curYlh && jobsArr.find(j => (j.id || j.job_id) === `job_${curYlh.toLowerCase()}_douyin4_latest`)) ||
      (activeYlhId && jobsArr.find(j => (j.id || j.job_id) === `job_${activeYlhId.toLowerCase()}_douyin4_latest`)) ||
      jobsArr.find(j => (j.id || j.job_id) === 'job_ylhtd2026110301_douyin4_latest') ||
      jobsArr.find(j => (j.id || j.job_id) === 'job_ylhtd2026091501_douyin4_latest') ||
      jobsArr.find(j => j && String(j.id || j.job_id || '').includes('_douyin4_'));

    if (targetJob && targetJob.result && Array.isArray(targetJob.result.results) && targetJob.result.results.length) {
      renderedResults = targetJob.result.results;
      const jobTheme = targetJob.theme || (targetJob.result && targetJob.result.theme) ||
        (renderedResults[0] && (renderedResults[0].theme || (renderedResults[0].spec && renderedResults[0].spec.theme)));
      if (jobTheme && !activeTheme) activeTheme = jobTheme;
      renderRealShot4PromosCards(renderedResults);
    }
  }

  // 5. 严格同步主题下拉选择器与当前成片一致
  const themeSel = document.getElementById('realShot4PromosThemeSelect');
  if (themeSel) {
    if (activeTheme) {
      themeSel.value = activeTheme;
    } else {
      activeTheme = themeSel.value || 'harvest';
    }
  } else if (!activeTheme) {
    activeTheme = 'harvest';
  }

  // 6. 初始化加载当前档案的默认素材列表与文案策划（确保素材选择器和文案抽屉均处于同步就绪状态）
  const curYlhId = (sel && sel.value) || activeYlhId || 'YLHTD2026091501';
  // 正在合成时停在那一批；其他时候默认选推荐的下一批
  if (statusYlh && statusYlh !== curYlhId) {
    jobRunning = false; // 在跑的是别的档案
    activeSpecs = null;
  }
  const runningBatch = (jobRunning && /^batch_(?:0[1-9]|[1-9]\d)$/.test(activeTheme || '') && curYlhId === activeYlhId) ? activeTheme : '';
  if (window.REAL_SHOT_BATCHES_YLH !== curYlhId) {
    await loadRealShotBatches(curYlhId, { autoSelect: !jobRunning, prefer: runningBatch });
  }
  const curBatch = _currentRealShotBatchId();
  if (curBatch) {
    _applyRealShotBatchMedia();
    if (curBatch !== activeTheme) activeSpecs = null; // 上次成片的文案是别的主题，换批次要重写
  } else {
    loadRealShotResourceMedia(curYlhId);
    if (/^batch_(?:0[1-9]|[1-9]\d)$/.test(activeTheme || '')) {
      activeSpecs = null;
      activeTheme = '';
    }
  }
  if (curYlhId === LIHUA_DEAL_YLH && !curBatch && !jobRunning
      && (!activeTheme || activeTheme === 'all_16' || LIHUA_FARMLAND_THEMES.indexOf(activeTheme) >= 0)) {
    activeTheme = 'lihua_deals';
    activeSpecs = null;
  }
  if (activeSpecs && activeSpecs.length && (!activeYlhId || curYlhId === activeYlhId)) {
    window.REAL_SHOT_CURRENT_SPECS = activeSpecs;
    renderRealShotSpecsDrawer(activeSpecs);
  } else {
    loadRealShotSpecs(curYlhId, activeTheme);
  }
}
window.initRealShotFourPromosPanel = initRealShotFourPromosPanel;

window.REAL_SHOT_SELECTED_MEDIA = [];
window.REAL_SHOT_CURRENT_SPECS = [];
let _realShotSpecsRequestSeq = 0;

// 文案取不到时清空卡片：旧主题的文案留在内存里，点生成就会被合成出去。
function _showRealShotSpecsMessage(message, isError = false) {
  const grid = document.getElementById('realShotSpecsGrid');
  if (grid) {
    grid.innerHTML = `<div style="grid-column:1 / -1; padding:25px; text-align:center; font-size:13px; font-weight:700; color:${isError ? '#fca5a5' : '#38bdf8'}">${escapeHtml(message)}</div>`;
  }
}

const LIHUA_DEAL_YLH = 'YLHTD2026091801';
const LIHUA_FARMLAND_THEMES = ['harvest', 'bargain', 'risk_control', 'greenhouse'];

function _lihuaDealTheme(yid, theme, explicitTheme, batchId, keepSelectedAll16) {
  if (yid !== LIHUA_DEAL_YLH || batchId) return theme;
  if (explicitTheme === 'all_16' || explicitTheme === 'ai_dynamic') return explicitTheme;
  if (theme === 'ai_dynamic') return 'ai_dynamic';
  const sel = document.getElementById('realShot4PromosThemeSelect');
  const menuHasDeals = !!(sel && Array.from(sel.options).some(o => o.value === 'lihua_deals'));
  if (keepSelectedAll16 && !explicitTheme && theme === 'all_16' && menuHasDeals) return 'all_16';
  if (!explicitTheme || LIHUA_FARMLAND_THEMES.indexOf(explicitTheme) >= 0
      || !theme || theme === 'all_16' || LIHUA_FARMLAND_THEMES.indexOf(theme) >= 0) {
    return 'lihua_deals';
  }
  return theme;
}

async function loadRealShotSpecs(ylhId = '', theme = '', shuffle = false) {
  const sel = document.getElementById('realShot4PromosResourceSelect');
  const themeSel = document.getElementById('realShot4PromosThemeSelect');
  const yid = ylhId || (sel ? sel.value : 'YLHTD2026091501') || 'YLHTD2026091501';
  const batchIdForTheme = _currentRealShotBatchId();
  let curTheme = theme || (themeSel ? themeSel.value : 'harvest') || 'harvest';
  curTheme = _lihuaDealTheme(yid, curTheme, theme, batchIdForTheme, true);
  const requestSeq = ++_realShotSpecsRequestSeq;
  window.REAL_SHOT_CURRENT_SPECS = [];
  _showRealShotSpecsMessage('正在准备文案；AI 现写的主题可能要 1~3 分钟，请稍候…');
  renderRealShotDedupInfo(null);

  try {
    const batchId = _currentRealShotBatchId();
    const res = await api('matrix_real_shot_specs_preview', {
      ylh_id: yid,
      theme: curTheme,
      shuffle: Boolean(shuffle),
      source_media: window.REAL_SHOT_SELECTED_MEDIA || [],
      batch_id: batchId,
    });
    if (requestSeq !== _realShotSpecsRequestSeq) return null; // 用户已切到别的主题，丢弃这次结果
    if (res && res.success && Array.isArray(res.specs) && res.specs.length) {
      window.REAL_SHOT_CURRENT_SPECS = res.specs;
      // 🌟 动态刷新主题下拉选项：根据选中的具体资源动态更新文案主题菜单（彻底告别固定写死草莓/晚稻）
      if (batchId) {
        // 选了批次时文案按批次主题写，主题下拉框不动
      } else if (Array.isArray(res.themes) && res.themes.length && themeSel) {
        const curSelectedTheme = (res.theme && res.theme !== 'ai_dynamic') ? res.theme : (themeSel.value || 'harvest');
        themeSel.innerHTML = res.themes.map(t => {
          const tid = escapeHtml(t.id || '');
          const tname = escapeHtml(t.name || tid);
          const selAttr = (t.id === curSelectedTheme || (curSelectedTheme === 'ai_dynamic' && t.id === 'ai_dynamic')) ? 'selected' : '';
          return `<option value="${tid}" ${selAttr}>${tname}</option>`;
        }).join('');
      } else if (res.theme && themeSel && res.theme !== 'ai_dynamic') {
        themeSel.value = res.theme;
      }
      renderRealShotSpecsDrawer(res.specs);
      renderRealShotDedupInfo(res.dedup);
      return res.specs;
    }
    const message = (res && res.error) || '文案加载失败，请重试';
    _showRealShotSpecsMessage(message, true);
    if (typeof showToast === 'function') showToast(message, 'error');
    return null;
  } catch (err) {
    console.error('loadRealShotSpecs failed:', err);
    if (requestSeq === _realShotSpecsRequestSeq) {
      _showRealShotSpecsMessage('文案加载失败：' + (err.message || err), true);
    }
    return null;
  }
}
window.loadRealShotSpecs = loadRealShotSpecs;

const REAL_SHOT_SICHUAN_VOICES = [
  { id: 'sichuan_real_master', name: '🌶️ 四川真人·勘验老把式', desc: '底气扎实·现场勘验' },
  { id: 'sichuan_real_policy', name: '🌶️ 四川真人·政策明白人', desc: '从容老练·政策避坑' },
  { id: 'sichuan_real_spicy', name: '🌶️ 四川真人·带货把式', desc: '明快热忱·爆款引流' },
  { id: 'sichuan_real_platform', name: '🌶️ 四川真人·平台直联', desc: '诚信刚正·平台直联' },
  { id: 'sichuan_real_agri', name: '🌶️ 四川真人·农技专家', desc: '温和亲切·农技指导' },
];

// 路径A防重提示：预览时就告诉用户哪里重复、素材还够不够。
function renderRealShotDedupInfo(dedup) {
  const grid = document.getElementById('realShotSpecsGrid');
  if (!grid || !grid.parentNode) return;
  let box = document.getElementById('realShotDedupInfo');
  if (!box) {
    box = document.createElement('div');
    box.id = 'realShotDedupInfo';
    box.style.cssText = 'margin:0 0 10px; padding:9px 12px; border-radius:8px; font-size:12px; line-height:1.7';
    grid.parentNode.insertBefore(box, grid);
  }
  const info = dedup || {};
  const lines = (info.conflicts || []).map(c => c.message);
  const blocked = info.blocked || [];
  const short = !!(info.needed && info.enough === false);
  const copyBad = (info.conflicts || []).some(c => c.field !== 'material');
  if (short) {
    lines.unshift(`可用素材只有 ${info.fresh_count} 个，这次需要至少 ${info.needed} 个` +
      (blocked.length ? `（选中的素材里有 ${blocked.length} 个不能用，原因见下）` : ''));
    blocked.slice(0, 8).forEach(b => lines.push(`素材不能用：${b.name.slice(0, 40)} —— ${b.reason}`));
  }
  const ok = !lines.length;
  box.style.display = (info.needed || lines.length) ? 'block' : 'none';
  box.style.background = ok ? 'rgba(16,185,129,.12)' : 'rgba(239,68,68,.12)';
  box.style.color = ok ? '#34d399' : '#fca5a5';
  const head = ok
    ? `防重检查通过：可用素材 ${info.fresh_count ?? '-'} 个${blocked.length ? `，已排除不能用的 ${blocked.length} 个（已发布用过或本批重复）` : ''}${info.topics_repaired ? `，已替换重复话题 ${info.topics_repaired} 个` : ''}`
    : (short && !copyBad
      ? '素材不够，现在生成会被拦下（文案查重已通过，不用换文案）：'
      : (short ? '素材不够、文案也有重复，现在生成会被拦下：' : '文案和用过的内容重复，现在生成会被拦下：'));
  const warnings = ok ? (info.warnings || []) : [];
  if (warnings.length) {
    box.style.background = 'rgba(245,158,11,.14)';
    box.style.color = '#fbbf24';
  }
  box.innerHTML = `<div style="font-weight:700">${escapeHtml(head)}</div>` +
    lines.slice(0, 12).map(l => `<div>· ${escapeHtml(l)}</div>`).join('') +
    (warnings.length
      ? `<div style="margin-top:4px;font-weight:700">提示：以下素材已用在已核销、还没发布的视频里，这次又选上了（不拦截，可以继续生成）</div>` +
        warnings.slice(0, 12).map(w => `<div>· ${escapeHtml(w.message)}</div>`).join('')
      : '') +
    ((info.conflicts || []).some(c => c.field !== 'material' && c.field !== 'topic')
      ? '<div style="margin-top:4px">文字和用过的内容重复：请点「换一批文案」重写；还重复就换主题，或选「AI 智能全新创作」。</div>' : '') +
    (short
      ? '<div style="margin-top:4px">素材不够：点素材栏的「🔄 恢复全量素材」，会载入整个公开素材库里还能用的素材（含切片库）；只选一个分批文件夹往往不够。</div>' : '');
}
window.renderRealShotDedupInfo = renderRealShotDedupInfo;

function renderRealShotSpecsDrawer(specs) {
  const grid = document.getElementById('realShotSpecsGrid');
  if (!grid || !Array.isArray(specs)) return;

  const colorThemes = [
    { name: '01 实景直推 · 翡翠生机', border: '#10b981', account: '🎵 抖音1号 + 📺 视频号1号' },
    { name: '02 算账对比 · 琥珀金秋', border: '#f59e0b', account: '🎵 抖音1号 + 📺 视频号1号' },
    { name: '03 交地避坑 · 科技风控', border: '#3b82f6', account: '🎵 抖音1号 + 📺 视频号1号' },
    { name: '04 同城人设 · 豆青乡村', border: '#059669', account: '🎵 抖音1号 + 📺 视频号1号' },
  ];

  const themeMeta16 = [
    { name: '01 现状实勘 · 半岛水系', border: '#10b981' },
    { name: '02 现状实勘 · 盛产桑园', border: '#10b981' },
    { name: '03 现状实勘 · 接盘捡漏', border: '#10b981' },
    { name: '04 现状实勘 · 航拍直击', border: '#10b981' },
    { name: '05 成本算账 · 算账明白', border: '#f59e0b' },
    { name: '06 成本算账 · 地租抵扣', border: '#f59e0b' },
    { name: '07 成本算账 · 为什么划算', border: '#f59e0b' },
    { name: '08 成本算账 · 成本精算', border: '#f59e0b' },
    { name: '09 农业风控 · 保底收购', border: '#3b82f6' },
    { name: '10 农业风控 · 园地红线', border: '#3b82f6' },
    { name: '11 农业风控 · 合规直签', border: '#3b82f6' },
    { name: '12 农业风控 · 路网实测', border: '#3b82f6' },
    { name: '13 设施招商 · 现成设施', border: '#059669' },
    { name: '14 设施招商 · 一手转让', border: '#059669' },
    { name: '15 设施招商 · 诚意转让', border: '#059669' },
    { name: '16 设施招商 · 免建工期', border: '#059669' },
  ];

  grid.innerHTML = specs.map((s, i) => {
    const meta = (specs.length > 4 ? (themeMeta16[i] || colorThemes[i % 4]) : colorThemes[i]) || colorThemes[0];
    const clausesText = Array.isArray(s.clauses) ? s.clauses.join('\n') : (s.clauses || '');
    const currentVoiceId = s.voice || REAL_SHOT_SICHUAN_VOICES[i % REAL_SHOT_SICHUAN_VOICES.length].id;
    const accountBadge = s.target_accounts_desc || meta.account;
    return `
      <div style="background:rgba(30,41,59,.9); border:1px solid ${meta.border}55; border-radius:8px; padding:10px; display:flex; flex-direction:column; gap:6px">
        <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid rgba(255,255,255,.08); padding-bottom:4px">
          <span style="font-size:12px; font-weight:700; color:${meta.border}">${escapeHtml(meta.name)}</span>
          <span style="font-size:10px; padding:1px 6px; border-radius:4px; background:rgba(255,255,255,.06); color:#cbd5e1" title="默认绑定发布账号">${escapeHtml(accountBadge)}</span>
        </div>
        <div>
          <div style="font-size:10px; color:#94a3b8; margin-bottom:2px">视频主标题（前台大字 + 抖音发布标题）：</div>
          <input id="realShotSpecTitle_${i}" type="text" class="styled-input" style="width:100%; height:28px; font-size:11px" value="${escapeHtml(s.title || '')}" oninput="onRealShotSpecEdited(${i})" />
        </div>
        <div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:2px">
            <span style="font-size:10px; color:#f59e0b; font-weight:700">🌶️ 纯正四川真人原声配音（5大角色随机匹配）：</span>
            <span style="font-size:9px; color:#34d399">字字对齐</span>
          </div>
          <select id="realShotSpecVoice_${i}" class="styled-input" style="width:100%; height:26px; font-size:11px; background:rgba(15,23,42,.95); color:#fde68a; border:1px solid rgba(245,158,11,.4)" onchange="onRealShotSpecEdited(${i})">
            ${REAL_SHOT_SICHUAN_VOICES.map(v => `<option value="${v.id}" ${currentVoiceId === v.id ? 'selected' : ''}>${v.name} （${v.desc}）</option>`).join('')}
          </select>
        </div>
        <div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:2px">
            <span style="font-size:10px; color:#38bdf8; font-weight:700">🎵 随机背景音乐（来自工作台bgm库·自动不重样）：</span>
            <span style="font-size:9px; color:#94a3b8">支持文件夹扩充</span>
          </div>
          <input id="realShotSpecBgm_${i}" type="text" class="styled-input" style="width:100%; height:26px; font-size:11px; font-family:monospace; background:rgba(15,23,42,.95); color:#7dd3fc; border:1px solid rgba(56,189,248,.35)" value="${escapeHtml(s.bgm || '')}" placeholder="随机音乐文件名 (如 upbeat_planting_diary.mp3)" oninput="onRealShotSpecEdited(${i})" title="背景音乐文件名，可直接向工作台bgm目录增删音频文件" />
        </div>
        <div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:2px">
            <div style="display:flex; align-items:center; gap:6px">
              <span style="font-size:10px; color:#38bdf8; font-weight:600">🎙️ 口播配音台词与字幕（8句）：</span>
              <span id="realShotClausesStats_${i}" style="font-size:9px"></span>
            </div>
            <button type="button" class="btn btn-secondary" onclick="syncRealShotClausesToCopy(${i})" style="padding:1px 6px; height:20px; font-size:9px" title="将当前口播台词连成完整段落并同步至下方发布文案">🔄 同步至发布文案</button>
          </div>
          <textarea id="realShotSpecClauses_${i}" class="styled-input" style="width:100%; height:96px; font-size:10px; font-family:monospace; line-height:1.45; resize:vertical" oninput="onRealShotSpecEdited(${i})">${escapeHtml(clausesText)}</textarea>
        </div>
        <div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:2px">
            <span style="font-size:10px; color:#94a3b8">📝 平台发布简介文案（发布时的作品描述与话题）：</span>
            <button type="button" class="btn btn-secondary" onclick="syncRealShotCopyToClauses(${i})" style="padding:1px 6px; height:20px; font-size:9px" title="将发布文案按标点智能切分为上方逐句口播台词">🔄 智能切分至口播</button>
          </div>
          <textarea id="realShotSpecCopy_${i}" class="styled-input" style="width:100%; height:48px; font-size:10px; line-height:1.35; resize:vertical" oninput="onRealShotSpecEdited(${i})">${escapeHtml(s.copywriting || '')}</textarea>
        </div>
        <div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:2px">
            <span style="font-size:10px; color:#c084fc; font-weight:700">🏷️ 短视频推荐话题（精准 5 个标签）：</span>
            <button type="button" class="btn btn-secondary" style="padding:1px 6px; height:20px; font-size:9px; color:#c084fc; border-color:rgba(192,132,252,.35)" data-vpc-copy="${escapeHtml(dailyVideoFormatTopics(s.topic || '', i))}">📋 一键复制话题</button>
          </div>
          <input id="realShotSpecTopic_${i}" type="text" class="styled-input" style="width:100%; height:26px; font-size:11px; color:#e9d5ff; background:rgba(15,23,42,.95); border:1px solid rgba(192,132,252,.35)" value="${escapeHtml(dailyVideoFormatTopics(s.topic || '', i))}" oninput="onRealShotSpecEdited(${i})" placeholder="#话题1 #话题2 #话题3 #话题4 #话题5" />
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center; font-size:9px; color:#64748b; margin-top:2px">
          <div style="display:flex; align-items:center; gap:8px">
            <span style="color:#fde68a">🌶️ ${escapeHtml(s.voice_name || '四川真人原声')}</span>
            <span style="color:#7dd3fc" title="${escapeHtml(s.bgm || '')}">🎵 ${escapeHtml((s.bgm || '随机BGM').replace(/\.[^/.]+$/, '').slice(0, 18))}</span>
          </div>
          <span style="color:#a7f3d0">双安全区 100% 居中合规</span>
        </div>
      </div>
    `;
  }).join('');
  specs.forEach((_, i) => updateRealShotClausesStats(i));
}
window.renderRealShotSpecsDrawer = renderRealShotSpecsDrawer;

function updateRealShotClausesStats(idx) {
  const clausesEl = document.getElementById(`realShotSpecClauses_${idx}`);
  const statsEl = document.getElementById(`realShotClausesStats_${idx}`);
  if (!clausesEl || !statsEl) return;
  const lines = clausesEl.value.split('\n').map(l => l.trim()).filter(Boolean);
  const totalChars = lines.join('').length;
  const estSec = Math.max(20, Math.min(28, Math.round(totalChars / 5.2 + lines.length * 0.15)));
  if (totalChars > 165) {
    statsEl.innerHTML = `<span style="color:#f59e0b; font-weight:600" title="单片字数偏多，后台将通过无损变速保底在28秒内">⚠️ ${lines.length}句共${totalChars}字·约${estSec}s (无损变速≤28s)</span>`;
  } else {
    statsEl.innerHTML = `<span style="color:#34d399; font-weight:600">⚡ ${lines.length}句共${totalChars}字·约${estSec}s (句句完整·黄金完播)</span>`;
  }
}
window.updateRealShotClausesStats = updateRealShotClausesStats;

function randomizeRealShotSichuanVoices() {
  if (!Array.isArray(window.REAL_SHOT_CURRENT_SPECS) || !window.REAL_SHOT_CURRENT_SPECS.length) {
    if (typeof loadRealShotSpecs === 'function') loadRealShotSpecs();
    return;
  }
  const pool = [...REAL_SHOT_SICHUAN_VOICES].sort(() => Math.random() - 0.5);
  window.REAL_SHOT_CURRENT_SPECS.forEach((s, idx) => {
    const v = pool[idx % pool.length];
    s.voice = v.id;
    s.voice_name = v.name;
    s.rate = '0%';
    s.pitch = '0Hz';
  });
  renderRealShotSpecsDrawer(window.REAL_SHOT_CURRENT_SPECS);
  if (typeof showToast === 'function') {
    showToast('🌶️ 已为 4 条视频随机重匹 5 大纯正四川真人原声音色！', 'success');
  }
}
window.randomizeRealShotSichuanVoices = randomizeRealShotSichuanVoices;

function syncRealShotClausesToCopy(idx) {
  const clausesEl = document.getElementById(`realShotSpecClauses_${idx}`);
  const copyEl = document.getElementById(`realShotSpecCopy_${idx}`);
  if (!clausesEl || !copyEl) return;
  const lines = clausesEl.value.split('\n').map(l => l.trim()).filter(Boolean);
  if (!lines.length) return;
  const cleanParagraph = lines.map(l => l.replace(/[，。！？、；：,.!?;:]+$/, '')).join('，') + '！';
  copyEl.value = cleanParagraph;
  onRealShotSpecEdited(idx);
  if (typeof showToast === 'function') {
    showToast(`成片 0${idx + 1}：已从口播台词同步至社媒发布文案`, 'success');
  }
}
window.syncRealShotClausesToCopy = syncRealShotClausesToCopy;

function syncRealShotCopyToClauses(idx) {
  const clausesEl = document.getElementById(`realShotSpecClauses_${idx}`);
  const copyEl = document.getElementById(`realShotSpecCopy_${idx}`);
  if (!clausesEl || !copyEl) return;
  const raw = copyEl.value.trim().replace(/#[^#\s]+/g, '').trim();
  if (!raw) return;
  const tokens = raw.split(/[。！？；\n]+/).map(s => s.trim()).filter(Boolean);
  if (tokens.length) {
    clausesEl.value = tokens.slice(0, 8).join('\n');
    onRealShotSpecEdited(idx);
    if (typeof showToast === 'function') {
      showToast(`成片 0${idx + 1}：已智能切分为 ${Math.min(8, tokens.length)} 句口播台词与字幕`, 'success');
    }
  }
}
window.syncRealShotCopyToClauses = syncRealShotCopyToClauses;

function onRealShotSpecEdited(idx) {
  if (!Array.isArray(window.REAL_SHOT_CURRENT_SPECS) || !window.REAL_SHOT_CURRENT_SPECS[idx]) return;
  const titleEl = document.getElementById(`realShotSpecTitle_${idx}`);
  const clausesEl = document.getElementById(`realShotSpecClauses_${idx}`);
  const copyEl = document.getElementById(`realShotSpecCopy_${idx}`);
  const topicEl = document.getElementById(`realShotSpecTopic_${idx}`);
  const voiceEl = document.getElementById(`realShotSpecVoice_${idx}`);
  const bgmEl = document.getElementById(`realShotSpecBgm_${idx}`);

  if (titleEl) window.REAL_SHOT_CURRENT_SPECS[idx].title = titleEl.value.trim();
  if (copyEl) window.REAL_SHOT_CURRENT_SPECS[idx].copywriting = copyEl.value.trim();
  if (topicEl) window.REAL_SHOT_CURRENT_SPECS[idx].topic = dailyVideoFormatTopics(topicEl.value.trim(), idx);
  if (voiceEl) {
    window.REAL_SHOT_CURRENT_SPECS[idx].voice = voiceEl.value;
    const vObj = REAL_SHOT_SICHUAN_VOICES.find(v => v.id === voiceEl.value);
    if (vObj) window.REAL_SHOT_CURRENT_SPECS[idx].voice_name = vObj.name;
  }
  if (bgmEl) {
    window.REAL_SHOT_CURRENT_SPECS[idx].bgm = bgmEl.value.trim();
    window.REAL_SHOT_CURRENT_SPECS[idx].bgm_name = bgmEl.value.trim().replace(/\.[^/.]+$/, '');
  }
  if (clausesEl) {
    const lines = clausesEl.value.split('\n').map(l => l.trim()).filter(Boolean);
    if (lines.length) window.REAL_SHOT_CURRENT_SPECS[idx].clauses = lines;
    updateRealShotClausesStats(idx);
  }
}
window.onRealShotSpecEdited = onRealShotSpecEdited;

function toggleRealShotSpecsDrawer() {
  const drawer = document.getElementById('realShotSpecsDrawer');
  const btn = document.getElementById('btnToggleRealShotSpecsDrawer');
  if (!drawer) return;
  const isOpen = drawer.style.display !== 'none';
  drawer.style.display = isOpen ? 'none' : 'block';
  if (btn) {
    btn.textContent = isOpen ? '✏️ 展开查看/微调 4 条文案 ▼' : '▲ 收起文案面板';
  }
  if (!isOpen && (!window.REAL_SHOT_CURRENT_SPECS || !window.REAL_SHOT_CURRENT_SPECS.length)) {
    loadRealShotSpecs();
  }
}
window.toggleRealShotSpecsDrawer = toggleRealShotSpecsDrawer;

async function onRealShotThemeChange() {
  const sel = document.getElementById('realShot4PromosThemeSelect');
  if (!sel) return;
  const val = sel.value;
  if (val === 'ai_dynamic') {
    await generateAiRealShotSpecs();
  } else {
    const loaded = await loadRealShotSpecs('', val, false);
    if (loaded && typeof showToast === 'function') {
      showToast('已切换文案主题，下方 4 条成片策划已同步更新', 'success');
    }
  }
}
window.onRealShotThemeChange = onRealShotThemeChange;

async function shuffleRealShotSpecs() {
  const btn = document.querySelector('button[onclick="shuffleRealShotSpecs()"]');
  const drawer = document.getElementById('realShotSpecsDrawer');
  const toggleBtn = document.getElementById('btnToggleRealShotSpecsDrawer');
  const grid = document.getElementById('realShotSpecsGrid');

  // 1. 若文案面板处于折叠状态，自动平滑展开，确保用户直观看到文案变化
  if (drawer && drawer.style.display === 'none') {
    drawer.style.display = 'block';
    if (toggleBtn) toggleBtn.textContent = '▲ 收起文案面板';
  }

  // 2. 按钮加载态与防重复点击
  const origHtml = btn ? btn.innerHTML : '🎲 换一批文案';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '🎲 正在切换...';
  }

  // 3. 抽屉网格增加轻微透明度渐变过渡动效
  if (grid) {
    grid.style.transition = 'opacity 0.15s ease';
    grid.style.opacity = '0.35';
  }

  try {
    const loaded = await loadRealShotSpecs('', '', true);
    if (grid) {
      grid.style.opacity = '1';
    }
    if (!loaded) return;
    const themeSel = document.getElementById('realShot4PromosThemeSelect');
    const themeName = (themeSel && themeSel.selectedOptions[0]) ? themeSel.selectedOptions[0].text.split('（')[0].trim() : '全新视角';
    if (typeof showToast === 'function') {
      showToast(`🎲 已换一批【${themeName}】差异化台词与四川话配音！`, 'success');
    }
  } catch (err) {
    if (typeof showToast === 'function') {
      showToast('换文案异常: ' + (err.message || err), 'error');
    }
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = origHtml;
    }
    if (grid) {
      grid.style.opacity = '1';
    }
  }
}
window.shuffleRealShotSpecs = shuffleRealShotSpecs;

async function generateAiRealShotSpecs() {
  const sel = document.getElementById('realShot4PromosResourceSelect');
  const themeSel = document.getElementById('realShot4PromosThemeSelect');
  const yid = (sel ? sel.value : 'YLHTD2026091501') || 'YLHTD2026091501';

  if (themeSel) themeSel.value = 'ai_dynamic';
  const requestSeq = ++_realShotSpecsRequestSeq;
  window.REAL_SHOT_CURRENT_SPECS = [];
  const drawer = document.getElementById('realShotSpecsDrawer');
  const btn = document.getElementById('btnToggleRealShotSpecsDrawer');
  if (drawer) drawer.style.display = 'block';
  if (btn) btn.textContent = '▲ 收起文案面板';

  const grid = document.getElementById('realShotSpecsGrid');
  if (grid) {
    grid.innerHTML = `
      <div style="grid-column: 1 / -1; padding: 25px; text-align: center; color: #38bdf8; font-size: 13px; font-weight: 600">
        🤖 AI 大模型正在针对《${yid}》及所选素材撰写 4 套原创爆款剧本，可能要 1~3 分钟...
      </div>
    `;
  }

  try {
    const res = await api('matrix_real_shot_ai_generate_specs', {
      ylh_id: yid,
      source_media: window.REAL_SHOT_SELECTED_MEDIA || [],
    });
    if (requestSeq !== _realShotSpecsRequestSeq) return;
    if (res && res.success && Array.isArray(res.specs) && res.specs.length) {
      window.REAL_SHOT_CURRENT_SPECS = res.specs;
      // 动态更新主题下拉
      if (Array.isArray(res.themes) && res.themes.length && themeSel) {
        themeSel.innerHTML = res.themes.map(t => {
          const tid = escapeHtml(t.id || '');
          const tname = escapeHtml(t.name || tid);
          const selAttr = t.id === 'ai_dynamic' ? 'selected' : '';
          return `<option value="${tid}" ${selAttr}>${tname}</option>`;
        }).join('');
      }
      renderRealShotSpecsDrawer(res.specs);
      renderRealShotDedupInfo(res.dedup);
      if (typeof showToast === 'function') {
        showToast('🎉 AI 智能原创剧本已生成！您可直接在下方微调文字', 'success');
      }
      return;
    }
    const message = (res && res.error) || 'AI 文案生成失败，请重试';
    _showRealShotSpecsMessage(message, true);
    if (typeof showToast === 'function') showToast(message, 'error');
  } catch (err) {
    if (requestSeq === _realShotSpecsRequestSeq) {
      _showRealShotSpecsMessage('AI 文案生成失败：' + (err.message || err), true);
    }
  }
}
window.generateAiRealShotSpecs = generateAiRealShotSpecs;

function _renderRealShotMediaChips() {
  const badge = document.getElementById('realShot4PromosMediaCountBadge');
  const chipsList = document.getElementById('realShotMediaChipsList');
  const vInput = document.getElementById('realShot4PromosSourceVideo');
  const list = window.REAL_SHOT_SELECTED_MEDIA || [];

  let vCount = 0;
  let imgCount = 0;
  list.forEach(p => {
    const lp = String(p).toLowerCase();
    if (lp.endsWith('.mp4') || lp.endsWith('.mov') || lp.endsWith('.mkv')) vCount++;
    else if (lp.endsWith('.jpg') || lp.endsWith('.jpeg') || lp.endsWith('.png') || lp.endsWith('.webp')) imgCount++;
  });

  if (badge) {
    const rawResp = window.REAL_SHOT_RAW_MEDIA_RESP || {};
    const pubCnt = Number(rawResp.published_count || 0);
    const ovCnt = Number(rawResp.overlap_count || 0);
    const warnSet = new Set([...(rawResp.videos || []), ...(rawResp.images || [])]
      .filter(x => x.state === 'warn').map(x => x.path));
    const warnSel = list.filter(p => warnSet.has(p)).length;
    const extra = (window.REAL_SHOT_MEDIA_IS_DEFAULT && pubCnt ? ` · 不选${pubCnt}个已发布用过` : '') +
      (warnSel ? ` · 其中${warnSel}个已核销未发布` : '');
    badge.textContent = `已载入 ${vCount}视频+${imgCount}图片 (${list.length}个${extra})`;
    badge.title = `已载入 ${vCount} 个视频，${imgCount} 张图片。` +
      (window.REAL_SHOT_MEDIA_IS_DEFAULT
        ? `默认从整个公开素材库（含切片库、分批库）挑出还能用的：已发布视频用过的 ${pubCnt} 个不选，和其他素材画面重叠的 ${ovCnt} 个不选；已核销还没发布的会选上，生成时只提示。原素材都不删除。`
        : '这是手动选的素材，生成前会按防重规则再查一遍。');
  }

  if (vInput && list.length) {
    vInput.value = list.join('; ');
  }

  if (chipsList) {
    if (!list.length) {
      chipsList.innerHTML = `<span style="font-size:11px; color:#64748b">暂未选择素材，点击右侧【📂 多选原片/图片】快速添加</span>`;
      return;
    }
    const maxShow = 6;
    const items = list.slice(0, maxShow).map((fp, i) => {
      const parts = fp.split('/');
      const fname = parts[parts.length - 1] || fp;
      const isVid = /\.(mp4|mov|mkv)$/i.test(fname);
      const icon = isVid ? '🎥' : '🖼️';
      const shortName = fname.length > 20 ? fname.slice(0, 10) + '…' + fname.slice(-8) : fname;
      return `
        <span style="display:inline-flex; align-items:center; gap:4px; font-size:11px; padding:3px 9px; border-radius:999px; background:#ffffff; border:1px solid #86efac; color:#14532d; font-weight:600; box-shadow:0 1px 2px rgba(0,0,0,.05)" title="${escapeHtml(fp)}">
          <span>${icon} ${escapeHtml(shortName)}</span>
          <button type="button" onclick="removeRealShotMediaItem(${i})" style="background:none; border:none; color:#dc2626; cursor:pointer; font-weight:800; padding:0 2px; font-size:13px; line-height:1" title="移除此项">×</button>
        </span>
      `;
    }).join('');

    const moreHtml = list.length > maxShow ? `<span style="font-size:11px; color:#0284c7; font-weight:800">+${list.length - maxShow}项</span>` : '';
    const resetBtn = `<button type="button" class="btn btn-secondary" onclick="reloadCurrentResourceMediaDefault()" style="padding:2px 8px; height:22px; font-size:10px; border-radius:4px" title="重置为当前资产库默认全部公开素材">🔄 恢复全量素材</button>`;
    const clearBtn = `<button type="button" class="btn btn-secondary" onclick="clearRealShotMediaList()" style="padding:2px 8px; height:22px; font-size:10px; border-radius:4px; color:#f87171" title="清空素材清单，以便重新自主勾选">🗑️ 清空</button>`;
    chipsList.innerHTML = items + moreHtml + resetBtn + ' ' + clearBtn;
  }
}
window._renderRealShotMediaChips = _renderRealShotMediaChips;

function clearRealShotMediaList() {
  window.REAL_SHOT_SELECTED_MEDIA = [];
  const vInput = document.getElementById('realShot4PromosSourceVideo');
  if (vInput) vInput.value = '';
  _renderRealShotMediaChips();
  if (typeof showToast === 'function') {
    showToast('已清空素材清单，请点击右侧【📂 多选原片/图片】自主挑选', 'info');
  }
}
window.clearRealShotMediaList = clearRealShotMediaList;

function removeRealShotMediaItem(index) {
  if (Array.isArray(window.REAL_SHOT_SELECTED_MEDIA)) {
    window.REAL_SHOT_SELECTED_MEDIA.splice(index, 1);
    _renderRealShotMediaChips();
  }
}
window.removeRealShotMediaItem = removeRealShotMediaItem;

// ---------------- 素材批次 ----------------
window.REAL_SHOT_BATCHES = [];
window.REAL_SHOT_BATCHES_YLH = '';

function _currentRealShotBatchId() {
  const bSel = document.getElementById('realShot4PromosBatchSelect');
  return (bSel && bSel.value) || '';
}

function _realShotBatchLabel(b) {
  const parts = [];
  if (b.videos) parts.push(`${b.videos}视频`);
  if (b.slices) parts.push(`${b.slices}切片`);
  if (b.images) parts.push(`${b.images}图`);
  let state = b.status_label || '';
  const st = b.states || {};
  if (st.blocked) state += ` · ${st.blocked}个已发布用过`;
  if (st.warn) state += ` · ${st.warn}个已核销未发布`;
  if ((b.runs || []).length) state += ` · 已做过${b.runs.length}次`;
  return `批次${b.no}｜${b.name}｜${b.count}个素材（${parts.join('/') || '空'}，可用${b.usable}）｜${state}`;
}

async function loadRealShotBatches(ylhId, opts = {}) {
  const bSel = document.getElementById('realShot4PromosBatchSelect');
  const hint = document.getElementById('realShotBatchHint');
  if (!bSel || !ylhId) return;
  const autoSelect = opts.autoSelect !== false;
  const keep = window.REAL_SHOT_BATCHES_YLH === ylhId ? bSel.value : '';
  bSel.innerHTML = '<option value="">不按批次（用下方全部素材）</option>';
  window.REAL_SHOT_BATCHES = [];
  window.REAL_SHOT_BATCHES_YLH = ylhId;
  if (hint) hint.textContent = '正在读取批次…';
  try {
    const res = await api('matrix_real_shot_batches', { ylh_id: ylhId });
    if (window.REAL_SHOT_BATCHES_YLH !== ylhId) return;
    const batches = (res && res.success && Array.isArray(res.batches)) ? res.batches : [];
    window.REAL_SHOT_BATCHES = batches;
    for (const b of batches) {
      const opt = document.createElement('option');
      opt.value = b.id;
      opt.textContent = _realShotBatchLabel(b);
      if (b.usable < 4) opt.disabled = true;
      bSel.appendChild(opt);
    }
    const prefer = opts.prefer && batches.some(b => b.id === opts.prefer) ? opts.prefer : '';
    const pick = prefer || ((keep && batches.some(b => b.id === keep && b.usable >= 4)) ? keep
      : (autoSelect ? (res.default_batch_id || '') : ''));
    bSel.value = pick;
    _syncRealShotBatchUi();
    if (hint && !batches.length) hint.textContent = '这个档案还没分批，上传素材后会自动分批';
  } catch (err) {
    if (hint) hint.textContent = '批次读取失败：' + (err.message || err);
  }
}
window.loadRealShotBatches = loadRealShotBatches;

function _syncRealShotBatchUi() {
  const batchId = _currentRealShotBatchId();
  const themeSel = document.getElementById('realShot4PromosThemeSelect');
  const hint = document.getElementById('realShotBatchHint');
  const btn16 = document.getElementById('btnStartRealShot16Promos');
  const b = (window.REAL_SHOT_BATCHES || []).find(x => x.id === batchId);
  if (themeSel) {
    themeSel.disabled = Boolean(batchId);
    themeSel.title = batchId
      ? (b && b.scene_pack ? '选了这一批，就合成 1 条，照片和视频混在一起'
        : (b && b.curated ? '选了这一批，就用已经核对过的四镜和口播' : '选了素材批次，文案按批次主题写'))
      : '';
  }
  if (btn16) btn16.disabled = Boolean(batchId);
  if (hint) {
    hint.textContent = b
      ? (b.scene_pack ? `这一批合成 1 条。${b.brief || ''}` : `文案主题：${b.name}。${b.brief || ''}`)
      : (window.REAL_SHOT_BATCHES.length ? '不按批次时，按下方素材和文案主题生成' : hint.textContent);
  }
}

function _applyRealShotBatchMedia() {
  const b = (window.REAL_SHOT_BATCHES || []).find(x => x.id === _currentRealShotBatchId());
  if (!b) return;
  window.REAL_SHOT_SELECTED_MEDIA = [...(b.media || [])];
  window.REAL_SHOT_MEDIA_IS_DEFAULT = false;
  _renderRealShotMediaChips();
}

async function onRealShotBatchChange() {
  const sel = document.getElementById('realShot4PromosResourceSelect');
  const ylhId = (sel && sel.value) || 'YLHTD2026091501';
  _syncRealShotBatchUi();
  if (_currentRealShotBatchId()) {
    _applyRealShotBatchMedia();
  } else {
    await loadRealShotResourceMedia(ylhId);
  }
  const loaded = await loadRealShotSpecs(ylhId);
  if (loaded && typeof showToast === 'function') {
    const picked = (window.REAL_SHOT_BATCHES || []).find(x => x.id === _currentRealShotBatchId());
    showToast(_currentRealShotBatchId()
      ? (picked && picked.scene_pack ? '已切到这一批，合成 1 条，照片和视频混在一起'
        : (picked && picked.curated ? '已切到这批素材，画面和口播按这一批核对过的四镜' : '已切到这批素材，4 条文案按批次主题重写'))
      : '已改回不按批次', 'success');
  }
}
window.onRealShotBatchChange = onRealShotBatchChange;

async function loadRealShotResourceMedia(ylhId) {
  if (!ylhId) return;
  try {
    const res = await api('matrix_real_shot_resource_media', { ylh_id: ylhId });
    if (res && res.success && Array.isArray(res.all_paths) && res.all_paths.length) {
      window.REAL_SHOT_RAW_MEDIA_RESP = res;
      // 默认选上还能用的：已发布用过、和其他素材画面重叠的不选；已核销未发布的选上（生成时只提示）。原素材不删除
      const freshVids = (res.videos || []).filter(v => !v.is_written_off).map(v => v.path);
      const freshImgs = (res.images || []).filter(m => !m.is_written_off).map(m => m.path);
      const freshAll = [...freshVids, ...freshImgs];
      window.REAL_SHOT_SELECTED_MEDIA = freshAll.length ? freshAll : [...res.all_paths];
      window.REAL_SHOT_MEDIA_IS_DEFAULT = true;
      _renderRealShotMediaChips();
    }
  } catch (_) {}
}
window.loadRealShotResourceMedia = loadRealShotResourceMedia;

function reloadCurrentResourceMediaDefault() {
  const sel = document.getElementById('realShot4PromosResourceSelect');
  const ylhId = (sel && sel.value) || 'YLHTD2026091501';
  loadRealShotResourceMedia(ylhId);
  if (typeof showToast === 'function') {
    showToast('已恢复当前土地档案全部公开实拍素材', 'success');
  }
}
window.reloadCurrentResourceMediaDefault = reloadCurrentResourceMediaDefault;

function onRealShot4PromosResourceChange() {
  const sel = document.getElementById('realShot4PromosResourceSelect');
  const vInput = document.getElementById('realShot4PromosSourceVideo');
  const themeSel = document.getElementById('realShot4PromosThemeSelect');
  if (!sel) return;
  const ylhId = sel.value || 'YLHTD2026091501';
  try { localStorage.setItem('real_shot_last_ylh_id', ylhId); } catch (_) {}
  const opt = sel.options[sel.selectedIndex];
  if (opt && vInput && opt.getAttribute('data-video')) {
    vInput.value = opt.getAttribute('data-video');
  }
  // 批次、素材和文案都由面板初始化按新档案重新加载（先读批次，选中推荐批次后再取素材和文案）
  window.REAL_SHOT_BATCHES_YLH = '';
  // 🌟 核心联动：切换资源档案时，同步刷新渲染对应档案的成片卡片
  initRealShotFourPromosPanel(ylhId);
}
window.onRealShot4PromosResourceChange = onRealShot4PromosResourceChange;

async function selectRealShot4PromosVideo() {
  try {
    const res = await api('select_file_ui', {
      prompt: '请选择业主实拍原片或现场实勘图片（按住 Shift 或 Cmd 键可多选）',
      file_types: ['public.movie', 'public.image', 'mp4', 'mov', 'mkv', 'jpg', 'jpeg', 'png', 'webp', 'heic'],
      allow_multiple: true,
      multiple: true,
    });
    if (res && res.success) {
      const added = res.paths || (res.path ? [res.path] : []);
      if (added.length) {
        if (!Array.isArray(window.REAL_SHOT_SELECTED_MEDIA)) {
          window.REAL_SHOT_SELECTED_MEDIA = [];
        }

        const currentList = window.REAL_SHOT_SELECTED_MEDIA;
        const allAlreadyPresent = added.every(p => currentList.includes(p));

        // 如果用户在系统全量默认素材列表中特意勾选了一部分核心素材（例如 17 项中勾选了 2~3 个）
        if (allAlreadyPresent && currentList.length > added.length) {
          window.REAL_SHOT_SELECTED_MEDIA = [...added];
          window.REAL_SHOT_MEDIA_IS_DEFAULT = false;
          _renderRealShotMediaChips();
          if (typeof showToast === 'function') {
            showToast(`🎯 已精准选用您勾选的 ${added.length} 个核心素材！（已剔除未选素材，点击【🔄 恢复全量素材】可随时恢复）`, 'success');
          }
          return;
        }

        // 追加或挑选素材
        let newCount = 0;
        added.forEach(p => {
          if (!window.REAL_SHOT_SELECTED_MEDIA.includes(p)) {
            window.REAL_SHOT_SELECTED_MEDIA.push(p);
            newCount++;
          }
        });
        window.REAL_SHOT_MEDIA_IS_DEFAULT = false;
        _renderRealShotMediaChips();

        if (typeof showToast === 'function') {
          if (newCount > 0) {
            showToast(`✅ 成功选入 ${added.length} 个素材（新增 ${newCount} 个，当前共 ${window.REAL_SHOT_SELECTED_MEDIA.length} 个）`, 'success');
          } else {
            showToast(`💡 您勾选的 ${added.length} 个素材已在当前清单中（无需重复添加，当前共 ${window.REAL_SHOT_SELECTED_MEDIA.length} 个）`, 'info');
          }
        }
      } else {
        if (typeof showToast === 'function') {
          showToast('未选择任何素材文件', 'info');
        }
      }
    } else if (res && res.error && res.error !== 'canceled') {
      if (typeof showToast === 'function') showToast(res.error, 'error');
    }
  } catch (e) {
    if (typeof showToast === 'function') showToast('选择素材失败: ' + (e.message || e), 'error');
  }
}
window.selectRealShot4PromosVideo = selectRealShot4PromosVideo;

async function selectRealShot4PromosFolder() {
  try {
    const res = await api('select_folder_ui', {
      prompt: '请选择素材文件夹（自动读取该文件夹及其子目录下的全部视频和图片素材）'
    });
    if (res && res.success && res.path) {
      const folderPath = res.path;
      const inputEl = document.getElementById('realShot4PromosSourceVideo');
      if (inputEl) inputEl.value = folderPath;

      // 扫描该文件夹内部所有视频和图片素材
      const scanRes = await api('matrix_real_shot_scan_folder', { folder_path: folderPath });
      if (scanRes && scanRes.success && Array.isArray(scanRes.media_files) && scanRes.media_files.length > 0) {
        window.REAL_SHOT_SELECTED_MEDIA = [...scanRes.media_files];
        window.REAL_SHOT_MEDIA_IS_DEFAULT = false;
        _renderRealShotMediaChips();
        const folderName = folderPath.split('/').filter(Boolean).pop() || '选中文件夹';
        if (typeof showToast === 'function') {
          showToast(`📁 已选定文件夹【${folderName}】，共扫描到 ${scanRes.media_files.length} 个多媒体素材！`, 'success');
        }
      } else {
        window.REAL_SHOT_SELECTED_MEDIA = [folderPath];
        _renderRealShotMediaChips();
        if (typeof showToast === 'function') {
          showToast(`⚠️ 已选定素材文件夹，但在该目录下未检测到 mp4/mov/jpg/png 文件`, 'warning');
        }
      }
    }
  } catch (e) {
    if (typeof showToast === 'function') showToast('选择素材文件夹失败: ' + (e.message || e), 'error');
  }
}
window.selectRealShot4PromosFolder = selectRealShot4PromosFolder;

function onRealShotHtmlFilePicked(input) {
  if (!input || !input.files || !input.files.length) return;
  const fileNames = Array.from(input.files).map(f => f.name);
  if (typeof showToast === 'function') {
    showToast(`浏览器已载入 ${fileNames.length} 个本地素材：${fileNames.slice(0, 3).join(', ')}${fileNames.length > 3 ? '等' : ''}`, 'info');
  }
}
window.onRealShotHtmlFilePicked = onRealShotHtmlFilePicked;

function _updateRealShot4PromosProgressUI(pct, msg, show = true) {
  const wrap = document.getElementById('realShot4PromosProgressWrap');
  const msgEl = document.getElementById('realShot4PromosProgressMsg');
  const pctEl = document.getElementById('realShot4PromosProgressPct');
  const barEl = document.getElementById('realShot4PromosProgressBar');
  if (wrap) wrap.style.display = show ? 'block' : 'none';
  if (msgEl && msg) msgEl.textContent = msg;
  if (pctEl) pctEl.textContent = `${Math.max(0, Math.min(100, Number(pct) || 0))}%`;
  if (barEl) barEl.style.width = `${Math.max(0, Math.min(100, Number(pct) || 0))}%`;
}

function _startRealShot4PromosPolling() {
  if (REAL_SHOT_4PROMOS_TIMER) clearInterval(REAL_SHOT_4PROMOS_TIMER);
  REAL_SHOT_4PROMOS_TIMER = setInterval(async () => {
    try {
      const st = await api('matrix_real_shot_4promos_status');
      if (!st || !st.success) return;
      _updateRealShot4PromosProgressUI(st.progress || 0, st.message || '');

      // 🌟 流式增量展示：合成一条显示一条，只要有已完成的成片即时上屏，无需等待 4 条全部完成
      if (Array.isArray(st.results) && st.results.length > 0) {
        if (window._lastRenderedPromoCount !== st.results.length) {
          window._lastRenderedPromoCount = st.results.length;
          renderRealShot4PromosCards(st.results);
          if (st.status === 'running' && typeof showToast === 'function') {
            const latest = st.results[st.results.length - 1];
            const tTitle = latest && (latest.title || latest.name) ? (latest.title || latest.name).slice(0, 14) : `成片 0${st.results.length}`;
            showToast(`✅ 第 ${st.results.length}/4 条成片合成就绪：《${tTitle}…》`, 'success');
          }
        }
      }

      // 🌟 实时同步正在制作视频的文案与标题到即时微调面板
      if (st.status === 'running' && Array.isArray(st.specs) && st.specs.length) {
        if (!window.REAL_SHOT_CURRENT_SPECS || !window.REAL_SHOT_CURRENT_SPECS.length || window.REAL_SHOT_CURRENT_SPECS[0]?.title !== st.specs[0]?.title) {
          window.REAL_SHOT_CURRENT_SPECS = st.specs;
          renderRealShotSpecsDrawer(st.specs);
        }
      }

      if (st.status === 'completed') {
        clearInterval(REAL_SHOT_4PROMOS_TIMER);
        REAL_SHOT_4PROMOS_TIMER = null;
        const btn = document.getElementById('btnStartRealShot4Promos');
        if (btn) {
          btn.disabled = false;
          btn.textContent = '🚀 一键制作 4 条推广视频';
        }
        if (st.ylh_id) {
          const resSel = document.getElementById('realShot4PromosResourceSelect');
          if (resSel && resSel.value !== st.ylh_id) {
            resSel.value = st.ylh_id;
            const opt = resSel.options[resSel.selectedIndex];
            const vInput = document.getElementById('realShot4PromosSourceVideo');
            if (opt && vInput && opt.getAttribute('data-video')) {
              vInput.value = opt.getAttribute('data-video');
            }
          }
          try { localStorage.setItem('real_shot_last_ylh_id', st.ylh_id); } catch (_) {}
          loadRealShotResourceMedia(st.ylh_id);
        }
        if (Array.isArray(st.results) && st.results.length) {
          window._lastRenderedPromoCount = st.results.length;
          // 同步成片的主题到下拉框与策划草案，确保文案面板与卡片100%一致
          const compTheme = st.theme || (st.results[0] && (st.results[0].theme || (st.results[0].spec && st.results[0].spec.theme)));
          if (compTheme) {
            const themeSel = document.getElementById('realShot4PromosThemeSelect');
            if (themeSel) themeSel.value = compTheme;
          }
          const curYlh = st.ylh_id || '';
          if (curYlh && compTheme && typeof loadRealShotSpecs === 'function') {
            loadRealShotSpecs(curYlh, compTheme);
          }
          const compSpecs = (Array.isArray(st.specs) && st.specs.length)
            ? st.specs
            : st.results.map((r, idx) => r.spec || {
                id: r.id || `promo_0${idx+1}`,
                title: r.title,
                copywriting: r.copywriting,
                clauses: r.clauses || [],
                voice: r.voice || r.voice_role,
                voice_name: r.voice_name,
                bgm: r.bgm,
                bgm_name: r.bgm_name,
                topic: r.topic,
                first_comment: r.first_comment,
                theme: r.theme || compTheme,
                target_accounts_desc: r.target_accounts_desc,
              });
          window.REAL_SHOT_CURRENT_SPECS = compSpecs;
          renderRealShotSpecsDrawer(compSpecs);
          renderRealShot4PromosCards(st.results);
        }
        if (typeof showToast === 'function') {
          showToast('🎉 4 条成片已生成，已同步到成片发布看板「待核销」，核销后进入「待发布」', 'success');
        }
        await matrixLoadState();
        try {
          if (typeof fastMixLoadPublishSummary === 'function') await fastMixLoadPublishSummary();
          if (typeof fastMixRenderCurrentFilterVideos === 'function') fastMixRenderCurrentFilterVideos();
          if (typeof updateFastMixFilterOptionLabels === 'function') updateFastMixFilterOptionLabels();
          if (Array.isArray(st.results) && st.results.length) renderRealShot4PromosCards(st.results);
        } catch (_) {}
        await dailyVideoWorkflowStatus();
      } else if (st.status === 'failed') {
        clearInterval(REAL_SHOT_4PROMOS_TIMER);
        REAL_SHOT_4PROMOS_TIMER = null;
        const btn = document.getElementById('btnStartRealShot4Promos');
        if (btn) {
          btn.disabled = false;
          btn.textContent = '🚀 一键制作 4 条推广视频';
        }
        if (typeof showToast === 'function') {
          showToast(st.message || '合成失败', 'error');
        }
      }
    } catch (_) {}
  }, 2500);
}

async function startRealShotFourPromos(customYlhId = '', customVideo = '', forcedTheme = '') {
  window._lastRenderedPromoCount = 0;
  const sel = document.getElementById('realShot4PromosResourceSelect');
  const vInput = document.getElementById('realShot4PromosSourceVideo');
  const ylh_id = customYlhId || (sel ? sel.value : 'YLHTD2026091501') || 'YLHTD2026091501';
  try { localStorage.setItem('real_shot_last_ylh_id', ylh_id); } catch (_) {}
  const rawSourceVideo = customVideo || (vInput ? vInput.value.trim() : '');

  // 获取当前多媒体素材清单（支持多视频+实拍图片混选）
  let mediaList = Array.isArray(window.REAL_SHOT_SELECTED_MEDIA) && window.REAL_SHOT_SELECTED_MEDIA.length
    ? [...window.REAL_SHOT_SELECTED_MEDIA]
    : [];
  if (rawSourceVideo) {
    const rawTokens = rawSourceVideo.split(/[,;\n\t]+/).map(s => s.trim()).filter(Boolean);
    for (const tok of rawTokens) {
      if (!mediaList.includes(tok)) mediaList.push(tok);
    }
  }

  // 提取首个有效视频作为主视频 fallback，严防将多选分号长串当作单一文件名抛出 Errno 63
  const primaryVideo = mediaList.find(p => /\.(mp4|mov|mkv|webm|avi|m4v)$/i.test(p))
    || (mediaList.length > 0 ? mediaList[0] : '');

  const themeSel = document.getElementById('realShot4PromosThemeSelect');
  const batchId = _currentRealShotBatchId();
  if (batchId && forcedTheme === 'all_16') {
    if (typeof showToast === 'function') showToast('选了素材批次只能做这批的 4 条；做 16 条请先把批次改成“不按批次”', 'error');
    return;
  }
  let theme = batchId || forcedTheme || (themeSel ? themeSel.value : 'harvest');
  if (ylh_id === LIHUA_DEAL_YLH && !batchId && forcedTheme !== 'all_16') {
    theme = _lihuaDealTheme(ylh_id, theme, forcedTheme, '', false);
  }
  const is16 = (theme === 'all_16');

  // 确保用户在界面上的最新微调已经回填
  if (Array.isArray(window.REAL_SHOT_CURRENT_SPECS)) {
    for (let i = 0; i < window.REAL_SHOT_CURRENT_SPECS.length; i++) {
      onRealShotSpecEdited(i);
    }
  }

  const btn4 = document.getElementById('btnStartRealShot4Promos');
  const btn16 = document.getElementById('btnStartRealShot16Promos');
  if (btn4) {
    btn4.disabled = true;
    btn4.textContent = is16 ? '⏳ 矩阵制作中...' : '⏳ 正在合成 4 条成片...';
  }
  if (btn16) {
    btn16.disabled = true;
    btn16.textContent = is16 ? '⏳ 正在合成 16 条全案矩阵成片...' : '⏳ 矩阵制作中...';
  }

  const oneShot = !is16 && Array.isArray(window.REAL_SHOT_CURRENT_SPECS) && window.REAL_SHOT_CURRENT_SPECS.length === 1;
  const startMsg = is16
    ? `🚀 正在启动《${ylh_id}》4×4=16 条全案矩阵推广视频合成（实勘/算账/风控/招商四大主题）...`
    : (oneShot
      ? `🚀 正在启动《${ylh_id}》1 条推广视频合成（照片和视频混用）...`
      : `🚀 正在启动《${ylh_id}》4 条推广视频合成（防雷同运镜 + 双平台安全区校验）...`);
  _updateRealShot4PromosProgressUI(5, startMsg, true);

  const payload = {
    ylh_id,
    source_video: primaryVideo,
    source_media: mediaList,
    theme,
  };
  if (batchId) payload.batch_id = batchId;
  const currentSpecs = window.REAL_SHOT_CURRENT_SPECS;
  const dealSpecsReady = theme === 'lihua_deals' && Array.isArray(currentSpecs) && currentSpecs.length === 4
    && currentSpecs.every(s => s && (s.locked_copy || s.theme === 'lihua_deals'));
  const oneDealBatch = ylh_id === LIHUA_DEAL_YLH && !!batchId && Array.isArray(currentSpecs) && currentSpecs.length === 1
    && currentSpecs[0] && (currentSpecs[0].locked_copy || currentSpecs[0].theme === 'lihua_deals');
  const sendCustom = oneDealBatch || (theme === 'lihua_deals' ? dealSpecsReady : (Array.isArray(currentSpecs) && currentSpecs.length >= 4));
  if (sendCustom) {
    payload.custom_specs = currentSpecs.map(s => {
      const item = { ...s };
      item.theme = theme;
      return item;
    });
  }

  const restoreBtns = () => {
    if (btn4) {
      btn4.disabled = false;
      btn4.textContent = '🎬 制作 4 条单主题';
    }
    if (btn16) {
      btn16.disabled = false;
      btn16.textContent = '🚀 一键制作 4×4=16 条矩阵全案视频';
    }
  };

  try {
    const res = await api('matrix_real_shot_4promos_start', payload);
    if (res && res.success) {
      _updateRealShot4PromosProgressUI(res.progress || 8, res.message || '后台合成中...');
      _startRealShot4PromosPolling();
    } else {
      restoreBtns();
      if (res && Array.isArray(res.dedup_conflicts) && res.dedup_conflicts.length) {
        renderRealShotDedupInfo({ conflicts: res.dedup_conflicts });
      }
      if (typeof showToast === 'function') {
        showToast((res && res.error) || '启动失败', 'error');
      }
    }
  } catch (err) {
    restoreBtns();
    if (typeof showToast === 'function') {
      showToast('请求异常: ' + (err.message || err), 'error');
    }
  }
}
window.startRealShotFourPromos = startRealShotFourPromos;

async function startRealShot16Promos() {
  const themeSel = document.getElementById('realShot4PromosThemeSelect');
  if (themeSel) {
    themeSel.value = 'all_16';
  }
  if (typeof loadRealShotSpecs === 'function') {
    await loadRealShotSpecs('', 'all_16', false);
  }
  return startRealShotFourPromos('', '', 'all_16');
}
window.startRealShot16Promos = startRealShot16Promos;

function renderRealShot4PromosCards(results) {
  const grid = document.getElementById('realShot4PromosResultGrid');
  if (!grid || !Array.isArray(results) || !results.length) return;
  grid.style.display = 'grid';
  grid.classList.add('path-a-promos-grid');
  
  // 规则满铺 4 列自适应：桌面宽屏下 4 列等宽充满容器，绝不留出多余空列
  if (window.innerWidth > 1280) {
    grid.style.gridTemplateColumns = results.length >= 4 ? 'repeat(4, minmax(0, 1fr))' : `repeat(${results.length}, minmax(0, 1fr))`;
  } else if (window.innerWidth > 768) {
    grid.style.gridTemplateColumns = 'repeat(2, minmax(0, 1fr))';
  } else {
    grid.style.gridTemplateColumns = '1fr';
  }

  const angleLabels = ['① 实景直推版', '② 算账对比版', '③ 实勘避坑版', '④ 同城急导版'];
  const themeNameMap = {
    harvest: { short: '🌾 现状抢收', full: '🌾 现状抢收·刚需直推' },
    bargain: { short: '💰 投资算账', full: '💰 投资算账·年底捡漏' },
    subsidies: { short: '📋 政策红利', full: '📋 政策红利·合规立项' },
    light_assets: { short: '🚜 共享农场', full: '🚜 共享农场·轻资产盘活' },
    ai_dynamic: { short: '🤖 AI智能剧本', full: '🤖 AI大模型智能原创剧本' },
    greenhouse: { short: '🌱 大棚基地', full: '🌱 大棚设施农业基地' },
  };

  const anyUnconfirmed = results.some(r => !(r.quality_confirmed && r.materials_written_off));
  const allConfirmed = results.every(r => Boolean(r.quality_confirmed && r.materials_written_off));

  const batchHeader = `
    <div style="grid-column:1/-1; display:flex; justify-content:space-between; align-items:center; background:#ffffff; border:1px solid #86efac; border-radius:10px; padding:12px 16px; margin-bottom:6px; flex-wrap:wrap; gap:10px; box-shadow:0 2px 10px rgba(16,185,129,.1)">
      <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap">
        <span style="font-size:14px; font-weight:800; color:#047857; display:inline-flex; align-items:center; gap:6px">🎬 路径A 实拍原片一鱼四吃成片库（共 ${results.length} 条）</span>
        <span style="font-size:11px; padding:3px 9px; border-radius:6px; background:#dbeafe; color:#1e40af; border:1px solid #93c5fd; font-weight:700">🎯 默认双端：抖音1号 + 视频号1号</span>
        ${allConfirmed
          ? '<span style="font-size:11px; color:#065f46; font-weight:700; background:#d1fae5; border:1px solid #86efac; padding:3px 8px; border-radius:6px; display:inline-flex; align-items:center; gap:4px">✅ 全部已合格核销 · 已入快速发布排期</span>'
          : '<span style="font-size:11px; color:#92400e; font-weight:700; background:#fef3c7; border:1px solid #fde68a; padding:3px 8px; border-radius:6px; display:inline-flex; align-items:center; gap:4px">⚠️ 待核销：核销后素材锁定不再二次混剪，且视频激活进入快速发布与排期</span>'}
      </div>
      <div style="display:flex; gap:10px; align-items:center">
        ${anyUnconfirmed ? `
          <button type="button" class="btn btn-primary" style="background:linear-gradient(135deg,#10b981,#059669); font-weight:700; font-size:12px; border:none; padding:6px 16px; border-radius:7px; box-shadow:0 2px 10px rgba(16,185,129,.35); color:#ffffff; cursor:pointer; display:inline-flex; align-items:center; gap:6px" onclick="confirmAllRealShotPromos()">
            ✅ 一键全部合格核销 (${results.length}条)
          </button>
        ` : `
          <button type="button" class="btn btn-secondary" style="color:#047857; border:1px solid #86efac; background:#f0fdf4; font-weight:700; font-size:12px; padding:6px 14px; border-radius:7px" onclick="if(typeof fastMixSwitchTab === 'function') fastMixSwitchTab('direct'); else window.location.hash='#pub-stage-direct'">
            ⚡ 查看成片快速发布与排期 ➔
          </button>
        `}
      </div>
    </div>
  `;

  const cardsHtml = results.map((r, idx) => {
    const isConfirmed = Boolean(r.quality_confirmed && r.materials_written_off);
    const pubState = _realShotPublishState(r.video_path || '', isConfirmed);
    const statusBadge = `<span title="${escapeHtml(pubState.tip)}" style="font-size:10px; color:${pubState.color}; background:${pubState.bg}; border:1px solid ${pubState.border}; padding:2px 7px; border-radius:5px; font-weight:700; white-space:nowrap; flex-shrink:0; display:inline-flex; align-items:center; gap:3px">${pubState.label}</span>`;

    const itemTheme = r.theme || (r.spec && r.spec.theme) || '';
    const themeInfo = themeNameMap[itemTheme] || (itemTheme ? { short: `📌 ${itemTheme}`, full: `主题: ${itemTheme}` } : null);
    const themeShort = themeInfo ? themeInfo.short : '';
    const themeLabel = themeShort;
    const themeFull = themeInfo ? themeInfo.full : '';
    const title = r.title || r.name || `推广视频 0${idx + 1}`;
    const copy = r.copywriting || r.description || '';
    const clauses = Array.isArray(r.clauses) && r.clauses.length
      ? r.clauses
      : (r.spec && Array.isArray(r.spec.clauses) ? r.spec.clauses : []);
    const clausesJoined = clauses.join('\n');
    const topicFormatted = dailyVideoFormatTopics(r.topic || (r.spec && r.spec.topic) || '', idx);
    const topicTags = topicFormatted.split(/\s+/).filter(Boolean);
    const topicTagsHtml = topicTags.map(t => `<span style="display:inline-flex; align-items:center; background:#f3e8ff; color:#6b21a8; border:1px solid #d8b4fe; padding:1px 6px; border-radius:4px; font-size:10px; font-weight:700; white-space:nowrap">${escapeHtml(t)}</span>`).join(' ');
    const firstComment = r.first_comment || '';
    const videoUrl = r.video_url || (r.media_id ? `/media/${r.media_id}` : '');
    const posterUrl = r.poster_url || '';
    const vpath = r.video_path || '';
    const dur = r.duration ? `${r.duration}s` : '';
    const ab = (r.safe_area_audit && r.safe_area_audit.actual_bounds) || {};
    const safeStr = ab.x_min != null
      ? `X:${ab.x_min}~${ab.x_max} · Y:${ab.y_min}~${ab.y_max}`
      : 'X:110~886 · Y:248~1420';
    const fullDouyinText = `${title}\n${copy}\n${topicFormatted}`.trim();
    const voiceName = r.voice_name || (r.spec && r.spec.voice_name) || '🌶️ 四川真人原声';
    const cleanVoiceName = String(voiceName)
      .replace(/^🌶️\s*/, '')
      .replace(/^四川真人(原声)?[·\s]*/, '四川·')
      .replace(/^🎙️\s*/, '')
      .trim() || '四川·真人原声';

    const rawTime = r.synthesized_at || r.created_at || r.confirmed_at || r.mtime || r.updated_at || '';
    let synthTime = '';
    if (rawTime) {
      if (typeof rawTime === 'number') {
        const d = new Date(rawTime > 1e11 ? rawTime : rawTime * 1000);
        if (!isNaN(d.getTime())) {
          const pad = n => String(n).padStart(2, '0');
          synthTime = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
        }
      } else {
        synthTime = String(rawTime).trim().replace('T', ' ').split('.')[0];
      }
    }

    const bgmRaw = r.bgm || (r.spec && r.spec.bgm) || (r.spec && r.spec.bgm_name) || '';
    const bgmClean = bgmRaw.replace(/\.[^/.]+$/, '');
    const bgmShort = bgmClean.length > 15 ? bgmClean.slice(0, 14) + '…' : (bgmClean || '精选背景音乐');
    const accTitle = '默认绑定发布：抖音1号 [dy_yulinghui_center] (芋灵辉·农业信息咨询中心) + 视频号1号 [wx_yulinghui_center] (芋灵辉.农业信息咨询中心)';

    return `
      <div class="path-a-promo-card" style="border:1px solid ${isConfirmed ? '#86efac' : '#fde68a'}">
        <!-- 第1行：成片版本定位 + 创作主题 + 核销状态 + 视频时长（两端对齐·绝不竖向折行） -->
        <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; min-width:0; padding-bottom:1px">
          <div style="display:flex; align-items:center; gap:5px; min-width:0; flex:1">
            <span style="font-size:11px; font-weight:800; color:#047857; background:#d1fae5; border:1px solid #86efac; padding:3px 8px; border-radius:6px; white-space:nowrap; flex-shrink:0">${escapeHtml(angleLabels[idx] || `成片 0${idx + 1}`)}</span>
            ${themeLabel ? `<span style="font-size:10px; color:#92400e; background:#fef3c7; border:1px solid #fde68a; padding:3px 7px; border-radius:6px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis" title="${escapeHtml(themeFull)}">${escapeHtml(themeLabel)}</span>` : ''}
          </div>
          <div style="display:flex; align-items:center; gap:5px; flex-shrink:0">
            ${statusBadge}
            ${dur ? `<span style="font-size:10px; font-weight:700; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; color:#0369a1; background:#e0f2fe; border:1px solid #bae6fd; padding:2px 6px; border-radius:4px; white-space:nowrap; flex-shrink:0" title="成片总时长: ${escapeHtml(dur)}">⏱️ ${escapeHtml(dur)}</span>` : ''}
          </div>
        </div>

        <!-- 第2行：双平台发布路由条（规整暗框·清晰呈现账号路由：抖音1号 + 视频号1号） -->
        <div style="display:flex; justify-content:space-between; align-items:center; background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px; padding:4px 8px; font-size:10px">
          <div style="display:flex; align-items:center; gap:5px; white-space:nowrap; flex-shrink:0">
            <span style="color:#64748b; font-size:10px; font-weight:600">双端首发:</span>
            <span style="color:#0d9488; font-weight:700; display:inline-flex; align-items:center; gap:2px">🎵 抖音1号</span>
            <span style="color:#cbd5e1">·</span>
            <span style="color:#c2410c; font-weight:700; display:inline-flex; align-items:center; gap:2px">🟧 视频号1号</span>
          </div>
          <span style="color:#1e293b; font-weight:700; font-size:10px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-left:4px" title="${escapeHtml(accTitle)}">芋灵辉·咨询</span>
        </div>

        <!-- 第3行：音画配置双格栅（50/50等宽平铺·四川话原声与BGM清晰对齐） -->
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:6px; font-size:10px">
          <div style="background:#fffbeb; border:1px solid #fde68a; border-radius:6px; padding:4px 7px; display:flex; align-items:center; justify-content:space-between; min-width:0" title="${escapeHtml(voiceName)}（纯正四川话·字字对齐）">
            <div style="display:flex; align-items:center; gap:3px; min-width:0; overflow:hidden">
              <span style="font-size:10px; flex-shrink:0">🎙️</span>
              <span style="font-size:10px; color:#92400e; font-weight:700; overflow:hidden; text-overflow:ellipsis; white-space:nowrap">${escapeHtml(cleanVoiceName)}</span>
            </div>
            <span style="font-size:9px; color:#047857; background:#d1fae5; border:1px solid #86efac; padding:0 4px; border-radius:3px; flex-shrink:0; font-weight:700">对齐</span>
          </div>
          <div style="background:#f0f9ff; border:1px solid #bae6fd; border-radius:6px; padding:4px 7px; display:flex; align-items:center; gap:3px; min-width:0" title="背景音乐: ${escapeHtml(bgmRaw)}">
            <span style="font-size:10px; flex-shrink:0">🎵</span>
            <span style="font-size:10px; color:#0369a1; font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap">${escapeHtml(bgmShort)}</span>
          </div>
        </div>

        <!-- 第4行：竖屏沉浸预览视窗 -->
        ${videoUrl ? `
          <div style="position:relative; width:100%; border-radius:8px; overflow:hidden; background:#000; box-shadow:0 3px 12px rgba(0,0,0,.15); border:1px solid #cbd5e1">
            <video controls preload="metadata" ${posterUrl ? `poster="${escapeHtml(posterUrl)}"` : ''} style="width:100%; aspect-ratio:9/16; max-height:285px; display:block; object-fit:contain; margin:0 auto; background:#000">
              <source src="${escapeHtml(videoUrl)}" type="video/mp4">
            </video>
          </div>
        ` : ''}

        <!-- 第5行：视频标题与双端安全区指标 -->
        <div style="font-size:12px; font-weight:800; color:#0f172a; line-height:1.38; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; min-height:33px" title="${escapeHtml(title)}">${escapeHtml(title)}</div>
        <div style="font-size:10px; color:#065f46; background:#f0fdf4; border:1px solid #bbf7d0; padding:3px 7px; border-radius:5px; display:flex; align-items:center; gap:4px; font-weight:600">
          <span style="flex-shrink:0">🛡️</span>
          <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap">双端安全区合规：${escapeHtml(safeStr)}</span>
        </div>

        <!-- 第6行：口播台词与字幕（字字同步） -->
        <div style="font-size:10px; color:#334155; background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px; padding:6px 8px; display:flex; flex-direction:column; gap:3px">
          <div style="display:flex; justify-content:space-between; align-items:center">
            <span style="color:#0369a1; font-weight:700">🎙️ 口播台词与字幕（字字同步）</span>
            <span style="font-size:9px; color:#64748b; font-weight:600">${clauses.length ? `共 ${clauses.length} 句` : '严格校准'}</span>
          </div>
          <div style="color:#1e293b; line-height:1.45; max-height:44px; overflow-y:auto; font-size:10px; font-weight:500">
            ${clauses.length ? escapeHtml(clauses.slice(0, 3).join(' / ') + (clauses.length > 3 ? ' …' : '')) : escapeHtml(copy || '配音与字幕已完成严格字字对应校验')}
          </div>
        </div>

        <!-- 第7行：短视频精选话题 -->
        <div style="font-size:10px; color:#334155; background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px; padding:6px 8px; display:flex; flex-direction:column; gap:4px">
          <div style="display:flex; justify-content:space-between; align-items:center">
            <span style="color:#6b21a8; font-weight:700">🏷️ 短视频精选话题（5个）：</span>
            <button type="button" class="btn btn-secondary btn-small" style="padding:1px 6px; height:18px; font-size:9px; color:#6b21a8; border-color:#d8b4fe; background:#f3e8ff; display:inline-flex; align-items:center; gap:2px; cursor:pointer" data-vpc-copy="${escapeHtml(topicFormatted)}" title="一键复制当前成片的 5 个话题标签">
              <span>📋</span><span>复制话题</span>
            </button>
          </div>
          <div style="display:flex; flex-wrap:wrap; gap:4px; line-height:1.4">
            ${topicTagsHtml}
          </div>
        </div>

        <!-- 第8行：操作按钮栏与快捷动作 -->
        <div style="margin-top:auto; display:flex; flex-direction:column; gap:6px">
          ${isConfirmed ? `
            <button type="button" class="btn btn-secondary btn-small" style="font-size:11px; padding:5px 10px; color:#065f46; border:1px solid #86efac; background:#d1fae5; font-weight:700; width:100%; border-radius:6px; cursor:pointer" onclick="if(typeof fastMixSwitchTab === 'function') fastMixSwitchTab('direct'); else window.location.hash='#pub-stage-direct'">⚡ 已核销 · 去发布排期 ➔</button>
          ` : `
            <button type="button" class="btn btn-primary btn-small" style="font-size:11px; padding:5px 10px; background:linear-gradient(135deg,#10b981,#059669); font-weight:700; border:none; box-shadow:0 2px 8px rgba(16,185,129,.35); color:#ffffff; width:100%; border-radius:6px; cursor:pointer" onclick="confirmSingleRealShotPromo(${idx}, '${escapeHtml(vpath)}', '${escapeHtml(title)}')">✅ 合格核销（锁定素材）</button>
          `}
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:5px">
            <button type="button" class="btn btn-primary btn-small" style="font-size:10px; padding:4px 6px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis" data-vpc-copy="${escapeHtml(fullDouyinText)}" title="一键复制完整文案与话题标签">📋 复制文案+话题</button>
            <button type="button" class="btn btn-secondary btn-small" style="font-size:10px; padding:4px 6px; color:#6b21a8; border-color:#d8b4fe; background:#f3e8ff; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis" data-vpc-copy="${escapeHtml(topicFormatted)}" title="一键复制当前成片的 5 个话题标签"># 复制话题</button>
          </div>
          <div style="display:grid; grid-template-columns:${firstComment ? '1fr 1fr' : '1fr'}; gap:5px">
            <button type="button" class="btn btn-secondary btn-small" style="font-size:10px; padding:4px 6px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; font-weight:600; color:#334155" data-vpc-copy="${escapeHtml(clausesJoined || fullDouyinText)}" title="复制口播逐句台词">🎙️ 复制口播台词</button>
            ${firstComment ? `<button type="button" class="btn btn-secondary btn-small" style="font-size:10px; padding:4px 6px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; font-weight:600; color:#334155" data-vpc-copy="${escapeHtml(firstComment)}" title="复制首评引导文案">💬 复制首评</button>` : ''}
          </div>
        </div>

        <!-- 第9行：合成时间与打开本地文件 -->
        <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; padding-top:4px; border-top:1px dashed #e2e8f0; font-size:10px">
          <div style="color:#64748b; display:flex; align-items:center; gap:3px; min-width:0; overflow:hidden" title="${synthTime ? `视频合成完成时间: ${escapeHtml(synthTime)}` : '视频合成时间'}">
            <span style="font-size:11px">⏱️</span>
            <span style="color:#64748b; font-size:10px; flex-shrink:0">合成:</span>
            <span style="color:#0369a1; font-family:monospace; font-size:10px; font-weight:700; overflow:hidden; text-overflow:ellipsis; white-space:nowrap">${escapeHtml(synthTime || '已就绪')}</span>
          </div>
          ${vpath ? `<button type="button" class="btn btn-secondary btn-small" style="font-size:10px; padding:2px 8px; flex-shrink:0; border-radius:4px; color:#1e293b; border-color:#cbd5e1" data-vpc-action="open-folder" data-vpc-path="${escapeHtml(vpath)}" title="在访达中定位视频原文件">📂 原片</button>` : ''}
        </div>
      </div>
    `;
  }).join('');

  grid.innerHTML = batchHeader + cardsHtml;
}
window.renderRealShot4PromosCards = renderRealShot4PromosCards;
// 看板里删了成片，路径A的成片卡片和素材状态也跟着刷新，删掉的片子不再出现。
function _refreshRealShotAfterDelete() {
  try {
    const sel = document.getElementById('realShot4PromosResourceSelect');
    const ylhId = (sel && sel.value) || '';
    if (!ylhId) return;
    if (typeof initRealShotFourPromosPanel === 'function') initRealShotFourPromosPanel(ylhId);
    if (typeof loadRealShotResourceMedia === 'function') loadRealShotResourceMedia(ylhId);
  } catch (_) {}
}
window._refreshRealShotAfterDelete = _refreshRealShotAfterDelete;

// 路径A卡片上显示这条片子在「成片发布」里的真实位置，和看板的分类一致。
function _realShotPublishState(videoPath, isConfirmed) {
  const tasks = Array.isArray(MATRIX_STATE && MATRIX_STATE.tasks) ? MATRIX_STATE.tasks : [];
  const name = String(videoPath || '').split('/').pop();
  const mine = videoPath ? tasks.filter(t => t && t.video_path && (t.video_path === videoPath || String(t.video_path).split('/').pop() === name)) : [];
  const has = (...ss) => mine.some(t => ss.includes(t.status));
  const green = { color: '#065f46', bg: '#d1fae5', border: '#86efac' };
  if (has('已发布', '已手动发布')) return { ...green, label: '📢 已发布', tip: '成片发布看板 →「已发布/排期」' };
  if (has('平台定时发布中')) return { ...green, label: '⏰ 平台定时中', tip: '成片发布看板 →「已发布/排期」' };
  if (has('发布中', '执行中')) return { ...green, label: '🚀 发布中', tip: '正在发布' };
  if (has('发布失败', '浏览器发布失败')) return { color: '#991b1b', bg: '#fee2e2', border: '#fca5a5', label: '❌ 发布失败', tip: '成片发布看板 →「发布失败」' };
  if (has('放弃发布')) return { color: '#92400e', bg: '#fef3c7', border: '#fde68a', label: '⏸ 放弃发布', tip: '成片发布看板 →「放弃发布」' };
  if (isConfirmed) return { ...green, label: has('排期中') ? '✅ 已核销 · 排期中' : '✅ 已核销 · 待发布', tip: '成片发布看板 →「待发布」' };
  return { color: '#92400e', bg: '#fef3c7', border: '#fde68a', label: '⚠️ 待核销', tip: '已同步到成片发布看板 →「待核销」，核销后进入「待发布」' };
}


async function confirmSingleRealShotPromo(idx, videoPath, title) {
  const sel = document.getElementById('realShot4PromosResourceSelect');
  const ylhId = (sel && sel.value) || '';
  if (!await confirm(`确认合格核销该条实拍成片？\n\n《${title || `成片 0${idx + 1}`}》\n\n核销后该片使用过的实拍素材将锁定不再二次混剪使用（原素材保留不删除），且该片将正式激活进入成片快速发布与排期！`)) return;
  try {
    const res = await api('matrix_confirm_real_shot_promo', {
      result_index: idx,
      video_path: videoPath,
      title: title,
      ylh_id: ylhId,
    });
    if (res && res.success) {
      showToast(res.message || '成片已合格核销，已激活进入发布排期！', 'success');
      // 1. 先全量同步最新 mix_jobs 与 tasks 台账
      await matrixLoadState();
      // 2. 刷新路径A成片卡片状态
      if (typeof initRealShotFourPromosPanel === 'function') {
        await initRealShotFourPromosPanel(ylhId);
      }
      // 3. 联动刷新下方矩阵成片看板与待发布列表
      if (typeof fastMixLoadPublishSummary === 'function') {
        await fastMixLoadPublishSummary();
      }
      if (typeof fastMixRenderCurrentFilterVideos === 'function') {
        fastMixRenderCurrentFilterVideos();
      }
      if (typeof updateFastMixFilterOptionLabels === 'function') {
        updateFastMixFilterOptionLabels();
      }
      try { if (typeof loadPublishableVideos === 'function') loadPublishableVideos(); } catch (_) {}
    } else {
      showToast((res && res.error) || '核销失败', 'error');
    }
  } catch (e) {
    showToast('核销异常: ' + (e.message || e), 'error');
  }
}
window.confirmSingleRealShotPromo = confirmSingleRealShotPromo;

async function confirmAllRealShotPromos() {
  const sel = document.getElementById('realShot4PromosResourceSelect');
  const ylhId = (sel && sel.value) || '';
  if (!await confirm(`确认一键批量合格核销当前全部实拍成片？\n\n核销后成片使用过的所有实拍素材将锁定不再二次混剪使用（原素材保留不删除），全部成片将正式激活进入成片快速发布与排期！`)) return;
  try {
    const res = await api('matrix_batch_confirm_real_shot_promos', { ylh_id: ylhId });
    if (res && res.success) {
      showToast(res.message || '已一键批量合格核销全部成片！', 'success');
      // 1. 先全量同步最新 mix_jobs 与 tasks 台账
      await matrixLoadState();
      // 2. 刷新路径A成片卡片状态
      if (typeof initRealShotFourPromosPanel === 'function') {
        await initRealShotFourPromosPanel(ylhId);
      }
      // 3. 联动刷新下方矩阵成片看板与待发布列表
      if (typeof fastMixLoadPublishSummary === 'function') {
        await fastMixLoadPublishSummary();
      }
      if (typeof fastMixRenderCurrentFilterVideos === 'function') {
        fastMixRenderCurrentFilterVideos();
      }
      if (typeof updateFastMixFilterOptionLabels === 'function') {
        updateFastMixFilterOptionLabels();
      }
      try { if (typeof loadPublishableVideos === 'function') loadPublishableVideos(); } catch (_) {}
    } else {
      showToast((res && res.error) || '批量核销失败', 'error');
    }
  } catch (e) {
    showToast('批量核销异常: ' + (e.message || e), 'error');
  }
}
window.confirmAllRealShotPromos = confirmAllRealShotPromos;


