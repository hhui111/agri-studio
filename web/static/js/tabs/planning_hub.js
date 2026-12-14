/* ② 选题脚本：页内模板切换，不跳出 ①–④ 编号页签 */

const PLANNING_HUB_TEMPLATES = {
  'hotspot-collection': {
    label: '热点二创',
    url: '/tabs/hotspot.html?v=20260917_matrix_ia',
    initName: 'initHotspotTab'
  },
  'agri-tech': {
    label: '农技科普',
    url: '/tabs/agri.html?v=20260917_matrix_ia',
    initName: 'initAgriTab'
  },
  'promo-workflow': {
    label: '资源宣传',
    url: '/tabs/promo.html?v=20260917_matrix_ia',
    initName: 'initPromoTab'
  }
};

async function initContentPlanningHubTab() {
  if (window.__pendingPlanningTemplate) {
    const tpl = window.__pendingPlanningTemplate;
    window.__pendingPlanningTemplate = null;
    await planningHubOpenTemplate(tpl);
    return;
  }
  if (!window.__planningHubActiveTemplate) {
    planningHubShowGallery();
  }
}
window.initContentPlanningHubTab = initContentPlanningHubTab;

function planningHubShowGallery() {
  const gallery = document.getElementById('planningHubGallery');
  const workspace = document.getElementById('planningHubWorkspace');
  const chrome = document.getElementById('planningHubChrome');
  if (gallery) gallery.style.display = '';
  if (workspace) {
    if (window.__planningHubActiveTemplate && typeof teardownSubTab === 'function') {
      teardownSubTab(window.__planningHubActiveTemplate);
    }
    workspace.style.display = 'none';
    workspace.innerHTML = '';
  }
  if (chrome) chrome.style.display = 'none';
  window.__planningHubActiveTemplate = null;
}
window.planningHubShowGallery = planningHubShowGallery;

async function planningHubOpenTemplate(id) {
  const meta = PLANNING_HUB_TEMPLATES[id];
  if (!meta) return;
  const gallery = document.getElementById('planningHubGallery');
  const workspace = document.getElementById('planningHubWorkspace');
  const chrome = document.getElementById('planningHubChrome');
  const title = document.getElementById('planningHubTemplateTitle');
  if (!workspace) return;
  if (window.__planningHubActiveTemplate && window.__planningHubActiveTemplate !== id && typeof teardownSubTab === 'function') {
    teardownSubTab(window.__planningHubActiveTemplate);
  }
  if (gallery) gallery.style.display = 'none';
  if (chrome) chrome.style.display = 'flex';
  if (title) title.textContent = meta.label;
  workspace.style.display = 'block';
  safeSetHTML(workspace, '<div style="padding:24px;color:var(--dim);text-align:center">正在载入模板…</div>');
  try {
    const res = await fetch(meta.url + '&t=' + Date.now());
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const html = await res.text();
    const parser = new DOMParser();
    const doc = parser.parseFromString(html, 'text/html');
    const content = doc.querySelector('.tab-content') || doc.body;
    safeSetHTML(workspace, content.innerHTML || html);
    window.__planningHubActiveTemplate = id;
    if (meta.initName && typeof window[meta.initName] === 'function') {
      await window[meta.initName]();
    }
  } catch (err) {
    safeSetHTML(workspace, `<div class="status error">模板加载失败：${escapeHtml(err.message || err)}</div>`);
  }
}
window.planningHubOpenTemplate = planningHubOpenTemplate;
