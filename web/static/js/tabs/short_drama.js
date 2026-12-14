/**
 * 🎬 产业短剧平台（Short Drama）工作台交互与全自动生产管线 (Short Drama Studio JS)
 * 支持工作台二级导航联动、成片播放器控制、一键粗剪合流与自动化探针质检
 */
function dramaFetchHeaders(extra = {}) {
  const token = (typeof getStudioWriteToken === 'function') ? getStudioWriteToken() : '';
  return {
    'Content-Type': 'application/json',
    'X-Agri-Studio-Token': token,
    ...extra
  };
}

async function dramaApi(action, data = {}) {
  // 1. 优先复用全局 window.api，具备自动带Token + 403自愈刷新重试能力
  if (typeof window.api === 'function') {
    try {
      return await window.api(action, data);
    } catch (e) {
      return { success: false, error: e.message };
    }
  }

  // 2. 独立闭环自愈调用
  const getToken = () => (typeof getStudioWriteToken === 'function') ? getStudioWriteToken() : '';
  const makeCall = async (curToken) => {
    return await fetch('/api', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Agri-Studio-Token': curToken
      },
      body: JSON.stringify({ action, _token: curToken, ...data })
    });
  };

  let token = getToken();
  let r = await makeCall(token);
  let errorPayload = null;
  if (!r.ok) {
    try { errorPayload = await r.clone().json(); } catch (_) {}
    if (r.status === 403 && errorPayload && (
      errorPayload.error_code === 'FORBIDDEN_WRITE' ||
      errorPayload.error_code === 'FORBIDDEN_READ' ||
      errorPayload.error_code === 'AGRI_FORBIDDEN_ORIGIN'
    )) {
      if (typeof refreshStudioWriteToken === 'function') {
        token = await refreshStudioWriteToken();
        r = await makeCall(token);
      }
    }
  }

  try {
    return await r.json();
  } catch (e) {
    return { success: false, error: `HTTP ${r.status} ${r.statusText}` };
  }
}
window.dramaApi = dramaApi;

async function dramaUploadFootage(formData) {
  const getToken = () => (typeof getStudioWriteToken === 'function') ? getStudioWriteToken() : '';
  let token = getToken();
  if (token) {
    formData.set('_token', token);
  }
  const makeUpload = async (curToken) => {
    const headers = {};
    if (curToken) {
      headers['X-Agri-Studio-Token'] = curToken;
    }
    return await fetch('/api/short_drama/upload_footage', {
      method: 'POST',
      headers: headers,
      body: formData
    });
  };

  let r = await makeUpload(token);
  let errorPayload = null;
  if (!r.ok) {
    try { errorPayload = await r.clone().json(); } catch (_) {}
    if (r.status === 403 && errorPayload && (
      errorPayload.error_code === 'FORBIDDEN_WRITE' ||
      errorPayload.error_code === 'FORBIDDEN_READ'
    )) {
      if (typeof refreshStudioWriteToken === 'function') {
        token = await refreshStudioWriteToken();
        if (token) formData.set('_token', token);
        r = await makeUpload(token);
      }
    }
  }

  try {
    return await r.json();
  } catch (e) {
    return { success: false, error: `HTTP ${r.status} ${r.statusText}` };
  }
}
window.dramaUploadFootage = dramaUploadFootage;

(function() {
  const API_ENDPOINT = '/api';
  window.dramaProjectEpisodesMap = window.dramaProjectEpisodesMap || {};

  function safeMediaUrl(rawUrl) {
    if (!rawUrl) return '';
    const s = String(rawUrl).trim();
    if (!s) return '';
    if (s.includes('%')) return s.replace(/ /g, '%20');
    try { return encodeURI(s).replace(/#/g, '%23'); } catch (e) { return s; }
  }
  window.safeDramaMediaUrl = safeMediaUrl;

  function syncEpisodeDropdownForProject(projectName, episodesList) {
    const epSelect = document.getElementById('sd-episode-select');
    const eps = (Array.isArray(episodesList) && episodesList.length > 0)
      ? episodesList
      : (window.dramaProjectEpisodesMap[projectName] || [{ id: 'EP01', label: 'EP01（首集实战）' }]);
    if (projectName && Array.isArray(episodesList) && episodesList.length > 0) {
      window.dramaProjectEpisodesMap[projectName] = episodesList;
    }
    let curEp = window.currentDramaEpisode || localStorage.getItem('agri_drama_episode') || 'EP01';
    if (!eps.some(e => e.id === curEp)) {
      curEp = eps[0].id || 'EP01';
      window.currentDramaEpisode = curEp;
      try { localStorage.setItem('agri_drama_episode', curEp); } catch (e) {}
    }
    if (epSelect) {
      safeSetHTML(epSelect, eps.map(e =>
        `<option value="${e.id}" ${e.id === curEp ? 'selected' : ''}>${e.label || e.id}</option>`
      ).join(''));
      epSelect.value = curEp;
    }
    return curEp;
  }

  function getCurrentProject() {
    return window.currentDramaProject || localStorage.getItem('agri_drama_project') || 'SD04_灵地';
  }
  window.getCurrentProject = getCurrentProject;

  function getCurrentEpisode() {
    const curP = getCurrentProject();
    const knownEps = window.dramaProjectEpisodesMap[curP];
    const rawEp = window.currentDramaEpisode || localStorage.getItem('agri_drama_episode') || (document.getElementById('sd-episode-select') ? document.getElementById('sd-episode-select').value : 'EP01') || 'EP01';
    if (Array.isArray(knownEps) && knownEps.length > 0 && !knownEps.some(e => e.id === rawEp)) {
      return knownEps[0].id || 'EP01';
    }
    return rawEp;
  }
  window.getCurrentEpisode = getCurrentEpisode;
  window.API_ENDPOINT = API_ENDPOINT;

  window.switchDramaEpisode = async function(episodeVal) {
    window.currentDramaEpisode = episodeVal;
    try {
      localStorage.setItem('agri_drama_episode', episodeVal);
    } catch(e) {}
    const epSelect = document.getElementById('sd-episode-select');
    if (epSelect && epSelect.value !== episodeVal) epSelect.value = episodeVal;

    const curP = getCurrentProject();
    const badge = document.getElementById('sd-current-project-badge');
    if (badge) {
      if (curP.includes('秋收夺网') || curP.includes('SD02')) {
        badge.innerText = `SD02《秋收夺网》${episodeVal}`;
      } else if (curP.includes('破局') || curP.includes('SD01')) {
        badge.innerText = `SD01《破局》${episodeVal}`;
      } else if (curP.includes('茶山突围') || curP.includes('SD03')) {
        badge.innerText = `SD03《茶山突围》${episodeVal}`;
      } else if (curP.includes('灵地') || curP.includes('SD04')) {
        badge.innerText = `SD04《灵地》${episodeVal}`;
      } else {
        badge.innerText = `${curP} ${episodeVal}`;
      }
    }
    const shotsHeader = document.getElementById('sd-shots-header-title');
    if (shotsHeader) {
      shotsHeader.innerText = `${episodeVal} 分镜头物料工场 · 底层视觉控制指令与素材库`;
    }
    await window.loadDramaScript(null, episodeVal);
    await window.refreshDramaStatus();
    if (typeof window.loadDramaStoryboards === 'function') await window.loadDramaStoryboards(null, episodeVal);
    if (typeof window.loadDramaGates === 'function') window.loadDramaGates();
    if (typeof window.showToast === 'function') {
      window.showToast(`已切换至 ${episodeVal}`);
    }
  };

  window.switchDramaProject = async function(projectName) {
    window.currentDramaProject = projectName;
    try {
      localStorage.setItem('agri_drama_project', projectName);
    } catch(e) {}

    // 先刷新工程状态以获取新剧目的真实分集清单并同步下拉框，彻底阻断跨剧目分集串号
    await window.refreshDramaStatus();
    const epVal = syncEpisodeDropdownForProject(projectName, window.dramaProjectEpisodesMap[projectName]);

    const badge = document.getElementById('sd-current-project-badge');
    const desc = document.getElementById('sd-current-project-desc');
    const activeTag = document.getElementById('sd-active-project-tag');
    const projSelect = document.getElementById('sd-project-select');
    const epSelect = document.getElementById('sd-episode-select');
    if (projSelect) projSelect.value = projectName;
    if (epSelect) epSelect.value = epVal;
    if (activeTag) activeTag.innerText = projectName;

    if (projectName.includes('秋收夺网') || projectName.includes('SD02')) {
      if (badge) badge.innerText = `SD02《秋收夺网》${epVal}`;
      if (desc) desc.innerText = '蒲江红阳红心猕猴桃保卫战 ｜ 9:16 竖屏电影级实战';
    } else if (projectName.includes('破局') || projectName.includes('SD01')) {
      if (badge) badge.innerText = `SD01《破局》${epVal}`;
      if (desc) desc.innerText = '产业博弈与蜜柑保卫战 ｜ 9:16 竖屏电影级实战';
    } else if (projectName.includes('茶山突围') || projectName.includes('SD03')) {
      if (badge) badge.innerText = `SD03《茶山突围》${epVal}`;
      if (desc) desc.innerText = '明前高山雀舌出口保卫战 ｜ 9:16 竖屏电影级实战';
    } else if (projectName.includes('灵地') || projectName.includes('SD04')) {
      if (badge) badge.innerText = `SD04《灵地》${epVal}`;
      if (desc) desc.innerText = '一地两价与农业信息透明破局 ｜ 9:16 竖屏正能量喜剧';
    } else {
      if (badge) badge.innerText = `${projectName} ${epVal}`;
      if (desc) desc.innerText = '自适应题材短剧实战 ｜ 9:16 竖屏';
    }

    const shotsHeader = document.getElementById('sd-shots-header-title');
    if (shotsHeader) {
      shotsHeader.innerText = `${epVal} 分镜头物料工场 · 底层视觉控制指令与素材库`;
    }
    const shotsBinding = document.getElementById('sd-shots-binding-desc');
    if (shotsBinding) {
      shotsBinding.innerText = `已与《${projectName.split('_')[1] || projectName}》及角色道具沙箱完成深度上下文强绑定`;
    }

    const projLabel = document.getElementById('sd-assets-project-name');
    if (projLabel) projLabel.innerText = projectName;

    // 联动触发各页签的数据拉取以刷新本地UI
    if (typeof window.loadDramaScript === 'function') await window.loadDramaScript(projectName, epVal);
    if (typeof window.loadDramaAssets === 'function') await window.loadDramaAssets();
    if (typeof window.loadDramaStoryboards === 'function') await window.loadDramaStoryboards(projectName, epVal);
    if (typeof window.loadDramaGates === 'function') window.loadDramaGates();
  };

  function currentSubTabId() {
    try {
      const activeBtn = document.querySelector('#sub-tabs .sub-tab-btn.active');
      if (activeBtn) return activeBtn.getAttribute('data-tab');
    } catch(e){}
    return 'sd-prompts';
  }

  function switchInnerTab(tabName) {
    const panels = document.querySelectorAll('.sd-subpanel');
    panels.forEach(p => p.style.display = 'none');
    
    const targetPanel = document.getElementById('sd-panel-' + tabName);
    if (targetPanel) {
      targetPanel.style.display = 'block';
    }
    if (tabName === 'prompts') {
      if (typeof window.loadDramaStoryboards === 'function') {
        window.loadDramaStoryboards();
      }
    }
    if (tabName === 'gates') {
      if (typeof window.loadDramaGates === 'function') {
        window.loadDramaGates();
      }
    }
    if (tabName === 'actors') {
      if (typeof window.loadDramaAssets === 'function') {
        window.loadDramaAssets();
      }
    }
    if (tabName === 'history') {
      if (typeof window.initShortDramaHistoryTab === 'function') {
        window.initShortDramaHistoryTab();
      } else if (typeof window.createUniversalHistoryLedger === 'function') {
        window.SHORT_DRAMA_HISTORY_LEDGER = window.createUniversalHistoryLedger({
          mountId: 'sd-history-ledger-mount',
          botId: 'short-drama',
          botName: '产业短剧平台 (短剧制片官)',
          themeColor: '#e11d48',
          lightBg: '#fff1f2'
        });
      }
    }

    // 同步工作台顶层二级子页签选中状态
    const subTabBtns = document.querySelectorAll('#short-drama-studio .workflow-sub-tab-btn, #sub-tabs .sub-tab-btn');
    subTabBtns.forEach(btn => {
      const tabId = btn.getAttribute('data-subtab') || btn.getAttribute('data-tab');
      if (tabId === 'sd-' + tabName) {
        btn.classList.add('active');
      } else if (tabId && tabId.startsWith('sd-')) {
        btn.classList.remove('active');
      }
    });

    // 同步短剧固定栏内部的子导航按钮高亮
    const sdNavBtns = document.querySelectorAll('.sd-subnav-btn');
    sdNavBtns.forEach(btn => {
      const target = btn.getAttribute('data-sd-target');
      if (target === tabName) {
        btn.classList.add('active');
        btn.style.background = '#38bdf8';
        btn.style.borderColor = '#38bdf8';
        btn.style.color = '#0f172a';
        btn.style.fontWeight = '700';
      } else {
        btn.classList.remove('active');
        btn.style.background = 'rgba(148, 163, 184, 0.1)';
        btn.style.borderColor = 'rgba(148, 163, 184, 0.2)';
        btn.style.color = '#cbd5e1';
        btn.style.fontWeight = '600';
      }
    });
  }

  window.switchDramaSubTab = function(tabName) {
    let cur = tabName;
    if (tabName.startsWith('sd-')) {
      cur = tabName.replace('sd-', '');
    }
    switchInnerTab(cur);
    try {
      localStorage.setItem('agri_drama_last_tab', cur);
    } catch(e) {}
  };

  // ==========================================
  // 生视频大模型中英文复合提示词与纯净化复制引擎 (可灵/即梦/Runway/Luma 工业级出片)
  // 严格遵循铁律：中文正向 + 英文 Prompt + Negative Prompt 负向排他词 完整复合输出
  // ==========================================
  window.extractPromptParts = function(raw) {
    if (!raw) return { 
      zh: '', 
      en: '', 
      neg: '--no watermark, text, blurry, deformed hands, cartoon, low quality, extra limbs, bad anatomy',
      composite: ''
    };
    const text = ('' + raw).replace(/\r\n/g, '\n');

    // 1. 抓取最纯净的英文段落（支持主角中文对白及跨行解析）
    let en = '';
    const enMatch = text.match(/(?:【英文正向提示词[^】]*】|英文正向[:：]|【英文Prompt】)\s*([\s\S]*?)(?=(?:【负向|负向提示词|负向排他词|Negative|--no|$))/i);
    if (enMatch && enMatch[1].trim()) {
      let rawEn = enMatch[1].replace(/[*`>#]/g, '').trim();
      rawEn = rawEn.split(/•|·|--no|负向排他词|Negative/i)[0].trim();
      en = rawEn.replace(/^[：:\s\-]+/, '').replace(/[\s\-]+$/, '').trim();
    } else {
      const vMatch = text.match(/Vertical\s+9:16[\s\S]*?(?=(?:【负向|负向提示词|负向排他词|Negative|--no|•|·|$))/i);
      if (vMatch) {
        let rawEn = vMatch[0].replace(/[*`>#]/g, '').trim();
        en = rawEn.replace(/^[：:\s\-]+/, '').replace(/[\s\-]+$/, '').trim();
      }
    }

    // 2. 抓取最纯净的中文段落
    let zh = '';
    const zhBlock = text.match(/(?:【中文正向提示词[^】]*】|中文正向[:：]|中文提示词[:：])\s*([\s\S]*?)(?=(?:【英文|英文正向|Vertical|【负向|$))/i);
    if (zhBlock && zhBlock[1].trim()) {
      let rawZh = zhBlock[1].replace(/[*`>#]/g, '').trim();
      rawZh = rawZh.split(/•|·|英文正向|Vertical|--no/i)[0].trim();
      zh = rawZh.replace(/^[：:\s\-]+/, '').replace(/[\s\-]+$/, '').trim();
    } else {
      const zhMatch = text.match(/竖屏\s*9:16[\s\S]*?(?=(?:【英文|英文正向|Vertical|【负向|--no|$))/i);
      if (zhMatch) {
        let rawZh = zhMatch[0].replace(/[*`>#]/g, '').trim();
        rawZh = rawZh.split(/•|·|英文正向|Vertical|--no/i)[0].trim();
        zh = rawZh.replace(/^[：:\s\-]+/, '').replace(/[\s\-]+$/, '').trim();
      }
    }

    // 3. 负向提示词抓取、深度清理与去重
    let neg = '';
    const negMatches = text.match(/(?:--no\b|负向排他词|Negative Prompt|负向提示词)[：:\s]*([a-zA-Z0-9,\s\-]+)/gi);
    const tokenSet = new Set();
    const defaultTokens = ['watermark', 'text', 'blurry', 'deformed hands', 'cartoon', 'low quality', 'extra limbs', 'bad anatomy'];

    if (negMatches) {
      negMatches.forEach(nm => {
        const pureWords = nm.replace(/^(?:--no\b|负向排他词|Negative Prompt|负向提示词)[：:\s]*/i, '').trim();
        pureWords.split(',').forEach(w => {
          let cleanW = w.trim().replace(/^(?:--no\s*|no\s+)+/i, '').trim();
          if (cleanW && cleanW.length < 30 && !/Vertical|medium shot|cashmere|48-year|Chinese tea|bamboo/i.test(cleanW)) {
            tokenSet.add(cleanW.toLowerCase());
          }
        });
      });
    }

    if (tokenSet.size === 0) {
      defaultTokens.forEach(t => tokenSet.add(t));
    }

    neg = '--no ' + Array.from(tokenSet).join(', ');

    // 4. 组装绝对无重复的标准中英文负向复合提示词
    const composite = `【中文正向提示词】\n${zh}\n\n【英文正向提示词 (Prompt)】\n${en}\n\n【负向提示词 (Negative Prompt)】\n${neg}`;

    return {
      zh: zh,
      en: en,
      neg: neg,
      composite: composite
    };
  };

  // 专用于生视频模型的纯净复合复制函数 (支持 composite / zh / en / neg)
  window.copyPureDramaPrompt = function(btn, promptId, type) {
    const el = document.getElementById(promptId);
    let rawText = '';
    if (el) {
      rawText = el.innerText || el.textContent || '';
    }
    // 兜底：从最近的卡片或祖先节点查找
    if (!rawText && btn) {
      const card = btn.closest('.sd-shot-card-item');
      if (card) {
        const pEl = card.querySelector('[id^="prompt_sd_"]');
        if (pEl) rawText = pEl.innerText || pEl.textContent || '';
      }
    }

    const parts = window.extractPromptParts(rawText);
    
    let copyContent = '';
    let typeName = '';
    
    if (type === 'h3') {
      if (btn) {
        const card = btn.closest('.sd-shot-card-item');
        if (card) {
          const h3El = card.querySelector('.sd-shot-h3-prompt-content');
          if (h3El) copyContent = (h3El.innerText || h3El.textContent || '').trim();
          if (!copyContent) copyContent = (card.getAttribute('data-prompt-h3') || '').trim();
        }
      }
      if (!copyContent) {
        const h3Match = rawText.match(/(【景别与运镜】[\s\S]*)/);
        copyContent = h3Match ? h3Match[1].trim() : (parts.zh || cleanMarkdownSymbols(rawText));
      }
      typeName = 'Miller H3 六段式 (@图片/@音频) 提示词';
    } else if (type === 'zh') {
      copyContent = parts.zh || cleanMarkdownSymbols(rawText);
      typeName = '中文正向提示词';
    } else if (type === 'en') {
      copyContent = parts.en || parts.zh;
      typeName = '英文正向 Prompt';
    } else if (type === 'neg') {
      copyContent = parts.neg || '--no watermark, text, low quality, blurry';
      typeName = '负向排他词 (--no)';
    } else {
      // 默认核心：中英文集负向提示词的复合提示词！
      copyContent = parts.composite || cleanMarkdownSymbols(rawText);
      typeName = '中英复合提示词 (含负向词)';
    }
    
    if (!copyContent) {
      if (typeof window.showToast === 'function') {
        window.showToast('提示词内容为空，请先规划或生成分镜！', 'warning');
      } else {
        alert('提示词内容为空，请先规划或生成分镜！');
      }
      return;
    }
    
    const toastMsg = `✅ 已复制【${typeName}】！工业级复合结构，可直接贴入大模型生成！`;
    window.safeCopyText(copyContent, btn, toastMsg);
  };
  
  // 保持兼容旧调用的 copyDramaPrompt，默认一律复制最完整的复合提示词！
  window.copyDramaPrompt = function(btn, promptId) {
    window.copyPureDramaPrompt(btn, promptId, 'composite');
  };

  // ========== 短剧自主运行与视听交付核心 API 调用 ==========

  // 1. 获取工程状态
  window.loadDramaScript = async function(projectOverride, episodeOverride) {
    const proj = projectOverride || getCurrentProject();
    const ep = episodeOverride || getCurrentEpisode();
    if (!proj) return;
    try {
      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({ action: 'short_drama_get_script', project: proj, episode: ep })
      });
      const data = await res.json();
      if (data.success && data.script) {
        if (document.getElementById('sd-script-title-input')) {
          document.getElementById('sd-script-title-input').value = data.script.title || '';
        }
        if (document.getElementById('sd-script-synopsis-input')) {
          document.getElementById('sd-script-synopsis-input').value = data.script.synopsis || '';
        }
        if (document.getElementById('sd-script-beats-input')) {
          let beatsVal = data.script.beats || '';
          if (Array.isArray(beatsVal)) {
            beatsVal = beatsVal.map((b, idx) => {
              if (typeof b === 'object' && b !== null) {
                const timeStr = b.time ? `⏱️ [${b.time}] ` : '';
                const sceneStr = b.scene ? `${b.scene} ｜ ` : '';
                const emoStr = b.emotion ? `情绪: ${b.emotion} ｜ ` : '';
                const contentStr = b.content || JSON.stringify(b);
                return `${timeStr}${sceneStr}${emoStr}${contentStr}`;
              }
              return String(b);
            }).join('\n\n');
          }
          document.getElementById('sd-script-beats-input').value = beatsVal;
        }
      }
    } catch (e) {
      console.warn("加载剧本失败:", e);
    }
  };

  window.refreshDramaStatus = async function() {
    const statusBox = document.getElementById('sd-pipeline-status-text');
    safeSetHTML(statusBox, '<span style="color: #38bdf8;">🔄 正在扫描本地工程资产...</span>');

    try {
      const curProject = getCurrentProject();
      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_get_status',
          project: curProject
        })
      });
      const data = await res.json();
      if (data.success) {
        renderDramaStatus(data);
      } else {
        safeSetHTML(statusBox, `<span style="color: #ef4444;">❌ 扫描失败: ${data.error || '未知错误'}</span>`);
      }
    } catch (err) {
      safeSetHTML(statusBox, `<span style="color: #ef4444;">❌ 网络或服务异常: ${err.message}</span>`);
    }
  };

  function renderDramaStatus(data) {
    const passedEl = document.getElementById('sd-stat-passed');
    const pendingEl = document.getElementById('sd-stat-pending');
    const statusBox = document.getElementById('sd-pipeline-status-text');
    const selector = document.getElementById('sd-video-selector');
    const projSelect = document.getElementById('sd-project-select');
    const badge = document.getElementById('sd-current-project-badge');
    const desc = document.getElementById('sd-current-project-desc');
    const activeTag = document.getElementById('sd-active-project-tag');

    window.currentDramaProject = data.project || getCurrentProject();
    if (activeTag) activeTag.innerText = window.currentDramaProject;

    // 动态同步可用项目与分集列表到下拉框
    if (projSelect && data.available_projects && Array.isArray(data.available_projects)) {
      data.available_projects.forEach(p => {
        if (p.id && Array.isArray(p.episodes)) {
          window.dramaProjectEpisodesMap[p.id] = p.episodes;
        }
      });
      safeSetHTML(projSelect, data.available_projects.map(p =>
        `<option value="${p.id}" ${p.id === data.project ? 'selected' : ''}>${p.name}</option>`
      ).join(''));
      projSelect.value = data.project;

      const syncedEp = syncEpisodeDropdownForProject(data.project, data.available_episodes);
      const curP = data.available_projects.find(p => p.id === data.project);
      if (curP) {
        const baseTitle = curP.name.replace(/\s*EP\d+.*$/i, '').trim();
        if (badge) badge.innerText = `${baseTitle} ${syncedEp}`;
        if (desc) desc.innerText = curP.desc;
      }
    }

    if (passedEl) passedEl.innerText = data.total_passed_shots !== undefined ? data.total_passed_shots : (data.passed_shots ? data.passed_shots.length : '0');
    if (pendingEl) pendingEl.innerText = (data.pending_shots ? data.pending_shots.length : 0);
    if (statusBox) {
      safeSetHTML(statusBox, `<span style="color: #4ade80;">✅ 工程就绪</span> ｜ 活跃剧本: <strong>${data.project}</strong> ｜ 同步时间: ${data.last_sync}`);
    }

    // 填充视频播放器下拉列表（确保不同项目间彻底隔离，无成片时及时清空画面）
    if (selector) {
      if (data.rendered_videos && data.rendered_videos.length > 0) {
        const prevVal = selector.value;
        selector.innerHTML = '';
        data.rendered_videos.forEach(v => {
          const opt = document.createElement('option');
          opt.value = safeMediaUrl(`/short_drama_media/${data.project}/${v.rel_path}`);
          opt.innerText = `🎬 ${v.name} (${v.size_mb} MB - ${v.mtime ? v.mtime.split(' ')[0] : ''})`;
          selector.appendChild(opt);
        });
        // 保持当前选中的视频或切到首选视频
        let targetUrl = selector.options[0].value;
        if (prevVal && Array.from(selector.options).some(o => o.value === prevVal)) {
          targetUrl = prevVal;
          selector.value = prevVal;
        }
        window.switchDramaVideo(targetUrl, false);
      } else {
        selector.innerHTML = '<option value="">📁 当前项目暂无合成成片 (请前往执行 L4 多镜头渲染组装)</option>';
        window.switchDramaVideo('', false);
      }
    }
  }

  // 2. 切换播放器视频（无视频时彻底清除旧帧并展示空态提示，后台刷新不自动抢播避免请求中断）
  window.switchDramaVideo = function(videoUrl, autoPlay = true) {
    const player = document.getElementById('sd-video-player');
    const source = document.getElementById('sd-video-source');
    const emptyHint = document.getElementById('sd-video-empty-hint');
    if (!player || !source) return;
    try { player.pause(); } catch (e) {}
    if (!videoUrl) {
      source.removeAttribute('src');
      player.removeAttribute('src');
      try { player.load(); } catch (e) {}
      if (emptyHint) emptyHint.style.display = 'flex';
      return;
    }
    if (emptyHint) emptyHint.style.display = 'none';
    const nextSrc = safeMediaUrl(videoUrl);
    if (source.getAttribute('src') !== nextSrc) {
      source.setAttribute('src', nextSrc);
      try { player.load(); } catch (e) {}
    }
    if (autoPlay) {
      player.play().catch(() => {});
    }
  };

  // 3. 触发 L4 级一键全自动工业母带合成 (含 Whisper 字幕与 BGM 闪避)
  window.runDramaRender = async function() {
    const btn = document.getElementById('btn-run-render');
    const statusBox = document.getElementById('sd-pipeline-status-text');
    const origHtml = btn ? btn.innerHTML : '';
    const proj = getCurrentProject();
    const ep = getCurrentEpisode();

    if (btn) {
      btn.disabled = true;
      safeSetHTML(btn, '⚙️ L4 工业级全自动母带合成中...');
      btn.style.opacity = '0.7';
    }
    if (statusBox) {
      safeSetHTML(statusBox, `<span style="color: #38bdf8;">⏳ 正在执行 ${proj} ${ep} 基准转码 ➔ Whisper 语音识别与对白校准 ➔ 柠檬黄描边字幕烧录 ➔ 情绪 BGM 侧链闪避混音 ➔ 第34条合规标识印记...</span>`);
    }

    try {
      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_render',
          project: proj,
          episode: ep,
          enable_subtitles: true,
          enable_bgm: true,
          enable_cta: true,
          enable_grade: !!(document.getElementById('sd-opt-grade') || { checked: true }).checked,
          enable_cut_check: !!(document.getElementById('sd-opt-cutcheck') || { checked: true }).checked,
          enable_head_tail_trim: !!(document.getElementById('sd-opt-trim') || { checked: true }).checked,
          enable_reaction_cutaway: !!(document.getElementById('sd-opt-jlcut') || { checked: true }).checked,
          upscale_1080: !!(document.getElementById('sd-opt-1080') || {}).checked
        })
      });
      const data = await res.json();
      if (data.success) {
        const stepsStr = (data.steps_done || []).join(' ➔ ');
        if (statusBox) {
          const escT = (t) => String(t == null ? '' : t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
          let postHtml = '';
          if ((data.trim_notes || []).length) postHtml += `<div style="margin-top:4px;color:#0284c7;">✂️ 去头去尾精剪：${data.trim_notes.map(escT).join('；')}</div>`;
          if ((data.cutaway_notes || []).length) postHtml += `<div style="margin-top:4px;color:#7c3aed;">🎭 J/L-Cut 反应镜头覆叠：${data.cutaway_notes.map(escT).join('；')}</div>`;
          if ((data.grade_notes || []).length) postHtml += `<div style="margin-top:4px;">🎨 校色：${data.grade_notes.map(escT).join('；')}</div>`;
          const cc = data.cut_check;
          if (cc) {
            const bad = (cc.cuts || []).filter((c) => (c.issues || []).length);
            postHtml += `<div style="margin-top:4px;">✂️ 切点抽查 ${(cc.cuts || []).length} 处，${bad.length ? `<span style="color:#f59e0b;">${bad.length} 处需要看</span>` : '<span style="color:#4ade80;">没发现黑帧、闪帧</span>'}</div>`;
            bad.forEach((c) => { postHtml += `<div style="margin-left:14px;">切点 ${c.cut}（${c.time}s）：${(c.issues || []).map(escT).join('；')}</div>`; });
            if ((cc.luma_jumps || []).length) postHtml += `<div style="margin-left:14px;color:#94a3b8;">相邻镜头明暗差较大（同一场应接近，换场可忽略）：${cc.luma_jumps.map(escT).join('；')}</div>`;
            postHtml += `<div style="margin-left:14px;color:#94a3b8;">抽查图：${escT(cc.dir)}</div>`;
          }
          if (data.upscaled_path) postHtml += `<div style="margin-top:4px;">🔍 1080 版：${escT(data.upscaled_path)}</div>`;
          safeSetHTML(statusBox, `<span style="color: #4ade80;">${data.message}</span> ｜ 阶段: <strong>${stepsStr}</strong> ｜ 产物: <strong>${data.output_name}</strong> (${data.size_mb} MB)${postHtml}`);
        }
        // 自动刷新工程并切到最新成片
        await window.refreshDramaStatus();
        if (typeof window.loadDramaStoryboards === 'function') await window.loadDramaStoryboards(proj, ep);
        const selector = document.getElementById('sd-video-selector');
        if (selector && selector.options.length > 0) {
          selector.selectedIndex = 0;
          window.switchDramaVideo(selector.value);
        }
        // 自动触发一次质检验收
        window.runDramaQA();
      } else {
        if (statusBox) {
          safeSetHTML(statusBox, `<span style="color: #ef4444;">❌ 合成失败: ${data.error}</span>`);
        }
      }
    } catch (err) {
      if (statusBox) {
        safeSetHTML(statusBox, `<span style="color: #ef4444;">❌ 合成异常: ${err.message}</span>`);
      }
    } finally {
      if (btn) {
        btn.disabled = false;
        safeSetHTML(btn, origHtml);
        btn.style.opacity = '1';
      }
    }
  };

  // 3.1 一键推入 8899 矩阵待发布队列 (L4 运营交付闭环)
  window.handoverToMatrix = async function() {
    const btn = document.getElementById('btn-handover-matrix');
    const statusBox = document.getElementById('sd-pipeline-status-text');
    const origHtml = btn ? btn.innerHTML : '';
    const proj = getCurrentProject();
    const ep = getCurrentEpisode();

    if (!await confirm(`确认将当前已验收的短剧成片 (${proj} ${ep}) 一键推入 8899 矩阵待发布队列吗？\n\n该操作将自动完成矩阵发布台账登记，并推入微信视频号与抖音主号的排期池。8900 依赖已完全归档废弃。`)) {
      return;
    }

    if (btn) {
      btn.disabled = true;
      safeSetHTML(btn, '⏳ 正在推送至 8899 矩阵库...');
      btn.style.opacity = '0.7';
    }

    const selector = document.getElementById('sd-video-selector');
    const curVideoUrl = selector ? selector.value : '';

    try {
      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_handover',
          project: proj,
          episode: ep,
          video_path: curVideoUrl
        })
      });
      const data = await res.json();
      if (data.success) {
        const hashStr = (data.hashtags || []).join(' ');
        alert(`${data.message}\n\n交接单号: ${data.handover_id || 'HD_OK'}\n成片: ${data.video_name} (${data.size_mb} MB, ${data.duration_sec}s)\n合规标识: ${data.compliance_badge || 'AI生成内容 · 依规公示'}\n文案话题: ${hashStr}\n已推送账号: ${(data.target_accounts || []).join('、')}`);
        if (statusBox) {
          safeSetHTML(statusBox, `<span style="color: #4ade80;">🚀 成片已交接至 8899 矩阵发布池</span> ｜ 单号: <strong>${data.handover_id || 'HD_OK'}</strong> ｜ 目标账号: <strong>${(data.target_accounts || []).join('、')}</strong> ｜ 时间: ${data.handover_time}`);
        }
        await window.refreshDramaStatus();
        if (typeof window.loadDramaStoryboards === 'function') await window.loadDramaStoryboards(proj, ep);
      } else {
        alert('交接失败: ' + (data.error || '未知错误'));
      }
    } catch (err) {
      alert('网络异常: ' + err.message);
    } finally {
      if (btn) {
        btn.disabled = false;
        safeSetHTML(btn, origHtml);
        btn.style.opacity = '1';
      }
    }
  };

  // 3.2 提取角色声纹基准
  window.triggerExtractVoiceprint = async function() {
    const charSelect = document.getElementById('sd-voice-char-select');
    const statusMsg = document.getElementById('sd-voiceprint-status-msg');
    const charName = charSelect ? charSelect.value : '刁龙';

    safeSetHTML(statusMsg, `<span style="color: #38bdf8;">⏳ 正在从【${charName}】口播视频提取 32kHz 纯净干音声纹...</span>`);

    try {
      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_extract_voiceprint',
          project: getCurrentProject(),
          character_name: charName
        })
      });
      const data = await res.json();
      if (data.success) {
        if (statusMsg) {
          safeSetHTML(statusMsg, `<span style="color: #4ade80;">✅ 声纹提取就绪: ${charName}_latest.wav (${data.size_kb} KB)</span>`);
        }
      } else {
        safeSetHTML(statusMsg, `<span style="color: #ef4444;">❌ 提取失败: ${data.error}</span>`);
      }
    } catch (e) {
      safeSetHTML(statusMsg, `<span style="color: #ef4444;">❌ 异常: ${e.message}</span>`);
    }
  };

  // 3.3 一键克隆同款旁白与内心戏独白
  window.triggerCloneMonologue = async function() {
    const charSelect = document.getElementById('sd-voice-char-select');
    const textInput = document.getElementById('sd-monologue-input');
    const cbDsp = document.getElementById('sd-cb-inner-dsp');
    const btn = document.getElementById('btn-clone-monologue');
    const playerBox = document.getElementById('sd-monologue-player-container');
    const playerAudio = document.getElementById('sd-monologue-audio');
    const metaBox = document.getElementById('sd-monologue-meta');

    const charName = charSelect ? charSelect.value : '刁龙';
    const text = textInput ? textInput.value.trim() : '';
    const applyDsp = cbDsp ? cbDsp.checked : true;

    if (!text) {
      alert('请输入该角色的内心独白文案！');
      return;
    }

    if (btn) {
      btn.disabled = true;
      btn.innerText = '⏳ 正在调度本地克隆引擎...';
      btn.style.opacity = '0.7';
    }

    try {
      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_clone_monologue',
          project: getCurrentProject(),
          character_name: charName,
          text: text,
          apply_inner_dsp: applyDsp
        })
      });
      const data = await res.json();
      if (data.success) {
        if (playerBox) playerBox.style.display = 'block';
        if (metaBox) metaBox.innerText = `🎙️ 【${charName}】内心独白克隆成功 ｜ 采样: 32kHz ｜ 滤镜: ${data.applied_dsp ? '近场清晰度+空间残响' : '干音'}`;
        if (playerAudio) {
          playerAudio.src = data.media_url;
          playerAudio.play().catch(() => {});
        }
      } else {
        alert('克隆失败: ' + data.error);
      }
    } catch (err) {
      alert('调用异常: ' + err.message);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerText = '🚀 一键合成同款内心戏';
        btn.style.opacity = '1';
      }
    }
  };

  // 4. 触发自动化探针质检
  window.runDramaQA = async function() {
    const btn = document.getElementById('btn-run-qa');
    const qaBox = document.getElementById('sd-qa-result-box');
    const selector = document.getElementById('sd-video-selector');
    const curVideoUrl = selector ? selector.value : '';
    const origHtml = btn ? btn.innerHTML : '';

    if (btn) {
      btn.disabled = true;
      safeSetHTML(btn, '🔍 正在执行探针质检...');
      btn.style.opacity = '0.7';
    }
    if (qaBox) {
      safeSetHTML(qaBox, '<div style="color: #94a3b8; font-size: 13px;">正在调度 ffprobe 执行流信息提取与沙箱门禁复核...</div>');
    }

    try {
      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_qa',
          project: getCurrentProject(),
          video_path: curVideoUrl
        })
      });
      const data = await res.json();
      if (data.success) {
        renderQAResult(data);
      } else {
        safeSetHTML(qaBox, `<div style="color: #ef4444; font-size: 13px;">❌ 质检异常: ${data.error}</div>`);
      }
    } catch (err) {
      safeSetHTML(qaBox, `<div style="color: #ef4444; font-size: 13px;">❌ 质检探针失败: ${err.message}</div>`);
    } finally {
      if (btn) {
        btn.disabled = false;
        safeSetHTML(btn, origHtml);
        btn.style.opacity = '1';
      }
    }
  };

  function renderQAResult(data) {
    const qaBox = document.getElementById('sd-qa-result-box');
    if (!qaBox) return;

    let itemsHtml = '';
    (data.checks || []).forEach(c => {
      const badgeColor = c.passed ? '#10b981' : '#ef4444';
      const icon = c.passed ? '✅' : '❌';
      itemsHtml += `
        <div style="display: flex; justify-content: space-between; align-items: center; background: rgba(15, 23, 42, 0.6); padding: 8px 12px; border-radius: 6px; border: 1px solid rgba(148, 163, 184, 0.1);">
          <div>
            <div style="font-weight: 600; font-size: 12px; color: #f8fafc;">${icon} ${c.item}</div>
            <div style="font-size: 11px; color: #94a3b8; margin-top: 2px;">标准: ${c.spec} ｜ 实测: <span style="color: #38bdf8;">${c.actual}</span></div>
          </div>
          <span style="font-size: 11px; font-weight: 700; color: ${badgeColor}; border: 1px solid ${badgeColor}; padding: 2px 6px; border-radius: 4px;">
            ${c.passed ? 'PASS' : 'FAIL'}
          </span>
        </div>
      `;
    });

    let manualHtml = '';
    if (data.manual_checklist && data.manual_checklist.length > 0) {
      manualHtml = `
        <div style="margin-top: 12px; padding-top: 10px; border-top: 1px dashed rgba(148, 163, 184, 0.2);">
          <div style="font-size: 11.5px; font-weight: 700; color: #cbd5e1; margin-bottom: 6px; display: flex; align-items: center; gap: 6px;">
            <span>📋</span><span>人工复核标准清单 (出片前双重确认):</span>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px;">
            ${data.manual_checklist.map(m => `
              <div style="background: rgba(30, 41, 59, 0.5); padding: 6px 10px; border-radius: 6px; border: 1px solid rgba(148, 163, 184, 0.08); font-size: 11px;">
                <div style="font-weight: 600; color: #f1f5f9;">${m.name}</div>
                <div style="color: #94a3b8; font-size: 10px; margin-top: 1px;">${m.desc} (规范: <span style="color: #38bdf8;">${m.standard}</span>)</div>
              </div>
            `).join('')}
          </div>
        </div>
      `;
    }

    const badgeColor = data.all_passed ? '#4ade80' : '#f59e0b';
    const complianceBadge = data.article_34_compliance !== false
      ? `<span style="background: rgba(16, 185, 129, 0.15); color: #10b981; border: 1px solid #10b981; padding: 2px 8px; border-radius: 4px; font-weight: 700; font-size: 11px;">🛡️ 广电令第34条: ${data.compliance_badge || '依规公示已核验'}</span>`
      : `<span style="background: rgba(239, 68, 68, 0.15); color: #ef4444; border: 1px solid #ef4444; padding: 2px 8px; border-radius: 4px; font-weight: 700; font-size: 11px;">⚠️ 广电令第34条: 标识待补</span>`;

    safeSetHTML(qaBox, `
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; flex-wrap: wrap; gap: 6px;">
        <div style="display: flex; align-items: center; gap: 8px;">
          <span style="font-weight: 700; color: ${badgeColor}; font-size: 13px;">${data.verdict}</span>
          ${complianceBadge}
        </div>
        <span style="font-size: 11px; color: #94a3b8;">成片: <strong>${data.target_file || '最新母带'}</strong> ｜ 时长: ${data.duration_sec}s ｜ 探针时间: ${data.audited_at}</span>
      </div>
      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px;">
        ${itemsHtml}
      </div>
      ${manualHtml}
    `);
  }

  // 初始化入口（防重复全量重刷导致子页签二次点击才切换）
  window.initShortDramaTab = async function(forceReload = false) {
    const scriptPanel = document.getElementById('sd-panel-script');
    if (scriptPanel && scriptPanel.dataset.sdInited === '1' && !forceReload) {
      return;
    }
    if (scriptPanel) scriptPanel.dataset.sdInited = '1';

    let innerName = 'script';
    try {
      const activeSubBtn = document.querySelector('#short-drama-studio .workflow-sub-tab-btn.active');
      const subId = activeSubBtn && activeSubBtn.getAttribute('data-subtab');
      if (subId && subId.startsWith('sd-')) {
        innerName = subId.replace('sd-', '');
      } else {
        const savedTab = localStorage.getItem('agri_drama_last_tab');
        if (savedTab) innerName = savedTab;
      }
    } catch(e) {}
    
    switchInnerTab(innerName);

    // 自动拉取短剧资产与状态，联动页签自愈
    if (typeof window.initDramaActorsDelegation === 'function') window.initDramaActorsDelegation();
    await window.refreshDramaStatus();
    if (typeof window.loadDramaScript === 'function') await window.loadDramaScript();
    if (typeof window.loadDramaAssets === 'function') await window.loadDramaAssets();
    if (typeof window.loadDramaStoryboards === 'function') await window.loadDramaStoryboards();
  };

  // 专属分镜素材/截图上传与即时预览控制器
  window.triggerShotUpload = function(shotId) {
    const input = document.getElementById('sd-shot-input-' + shotId);
    if (input) {
      input.click();
    }
  };

  window.uploadShotAsset = async function(input, shotId) {
    const file = input.files && input.files[0];
    if (!file) return;

    const previewBox = document.getElementById('sd-shot-preview-' + shotId);
    const statusText = document.getElementById('sd-shot-upload-status-' + shotId);
    if (statusText) statusText.innerText = '⏳ 上传中...';

    const formData = new FormData();
    formData.append('file', file);
    formData.append('shot_id', shotId);
    formData.append('project', getCurrentProject());

    try {
      const data = await dramaUploadFootage(formData);
      if (data && data.success) {
        if (statusText) statusText.innerText = '✅ 上传成功';
        if (previewBox) {
          previewBox.style.display = 'block';
          if (data.is_image) {
            safeSetHTML(previewBox, `
              <div style="position: relative; border-radius: 6px; overflow: hidden; border: 1px solid rgba(56,189,248,0.4); max-height: 140px; background: #000;">
                <img alt="关键帧截图" src="${data.media_url}" style="width: 100%; height: 140px; object-fit: contain;" />
                <span style="position: absolute; bottom: 4px; left: 4px; background: rgba(15,23,42,0.8); color: #38bdf8; font-size: 10px; padding: 2px 6px; border-radius: 4px;">关键帧截图</span>
              </div>
            `);
          } else {
            safeSetHTML(previewBox, `
              <div style="position: relative; border-radius: 6px; overflow: hidden; border: 1px solid rgba(56,189,248,0.4); max-height: 140px; background: #000;">
                <video src="${data.media_url}" controls style="width: 100%; height: 140px; object-fit: contain;"></video>
                <span style="position: absolute; bottom: 4px; left: 4px; background: rgba(15,23,42,0.8); color: #4ade80; font-size: 10px; padding: 2px 6px; border-radius: 4px;">视频预览</span>
              </div>
            `);
          }
        }
        // 刷新顶部资产状态
        window.refreshDramaStatus();
    window.loadDramaStoryboards();
      } else {
        if (statusText) statusText.innerText = '❌ ' + (data.error || '上传失败');
      }
    } catch (err) {
      if (statusText) statusText.innerText = '❌ 网络异常';
    }
  };

  // ========== CLIProxyAPI 大模型智能创作弹窗控制 ==========
  window.openDramaAIModal = function(defaultTarget) {
    const modal = document.getElementById('sd-ai-modal');
    const select = document.getElementById('sd-ai-target-select');
    if (select) {
      const aliasMap = { assets: 'characters', actors: 'characters', prompts: 'shots' };
      const mapped = aliasMap[defaultTarget] || defaultTarget || 'script';
      const exists = Array.from(select.options).some(o => o.value === mapped);
      select.value = exists ? mapped : 'script';
    }
    if (modal) {
      modal.style.display = 'flex';
    }
  };

  window.closeDramaAIModal = function() {
    const modal = document.getElementById('sd-ai-modal');
    if (modal) modal.style.display = 'none';
  };

  window.submitDramaAIGenerate = async function() {
    const targetSelect = document.getElementById('sd-ai-target-select');
    const instrInput = document.getElementById('sd-ai-instruction-input');
    const btn = document.getElementById('sd-btn-ai-submit');
    const resContainer = document.getElementById('sd-ai-result-container');
    const resText = document.getElementById('sd-ai-result-text');
    const resMeta = document.getElementById('sd-ai-result-meta');
    const footer = document.getElementById('sd-ai-result-footer');

    const target = targetSelect ? targetSelect.value : 'script';
    const instruction = instrInput ? instrInput.value.trim() : '';

    const startTime = Date.now();
    let timerId = null;

    if (btn) {
      btn.disabled = true;
      btn.innerText = '⏳ Gemini 4 深度思考中 (0s)...';
      btn.style.opacity = '0.7';
    }
    if (footer) footer.style.display = 'none';
    if (resContainer) resContainer.style.display = 'block';
    if (resMeta) resMeta.innerHTML = `<span style="color: #7c3aed;">⏳ 正在连接本地 CLIProxyAPI (gemini-4-argon 深度思考专线)...</span>`;
    if (resText) resText.innerText = '正在调度本地 CLIProxyAPI (gemini-4-argon 深度思考) 智创短剧专业物料...\n\n⏳ Gemini 4 正在深度构思剧情冲突、因果对白与分镜头控制包中... (0s)';

    timerId = setInterval(() => {
      const elapsed = Math.round((Date.now() - startTime) / 1000);
      if (btn) btn.innerText = `⏳ Gemini 4 深度思考中 (${elapsed}s)...`;
      if (resText && resText.innerText.includes('Gemini 4 正在深度构思')) {
        resText.innerText = `正在调度本地 CLIProxyAPI (gemini-4-argon 深度思考) 智创短剧专业物料...\n\n⏳ Gemini 4 正在深度构思剧情冲突、因果对白与分镜头控制包中... (${elapsed}s)`;
      }
    }, 1000);

    try {
      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_ai_generate',
          target: target,
          action_type: 'generate',
          instruction: instruction,
          project: getCurrentProject(),
          episode: (typeof getCurrentEpisode === 'function' ? getCurrentEpisode() : 'EP01')
        })
      });
      const data = await res.json();
      clearInterval(timerId);
      const elapsed = Math.round((Date.now() - startTime) / 1000);

      if (data.success) {
        const cleaned = cleanMarkdownSymbols(data.text || '已成功生成。');
        
        if (resText) resText.innerText = cleaned;
        if (resMeta) resMeta.innerHTML = `<span style="background: rgba(16,185,129,0.15); color: #059669; padding: 2px 8px; border-radius: 4px; font-weight: 700;">✅ 创作完成</span> ｜ 核心模型: <strong style="color: #7c3aed;">${data.model || 'gemini-4-argon'}</strong> (深度推理) ｜ 耗时: <strong>${elapsed}s</strong>`;
        
        // 自动将生成的分镜解析并渲染到底部面板
        if (target === 'shots') {
          window.parseAndRenderShots(cleaned);
          if (footer) {
            footer.style.display = 'block';
            footer.innerHTML = `
              <div style="background: rgba(16,185,129,0.1); border: 1px solid rgba(16,185,129,0.3); border-radius: 8px; padding: 10px 14px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
                <span style="color: #065f46; font-size: 12px; font-weight: 700;">🎉 Gemini 4 Argon 已自适应规划完成全量分镜头，并已自动同步入库下方分镜工作台！</span>
                <button onclick="window.closeDramaAIModal(); const c = document.getElementById('sd-shots-container'); if(c) c.scrollIntoView({behavior: 'smooth'});" style="background: #10b981; color: #fff; font-weight: 700; font-size: 12px; border: none; padding: 6px 14px; border-radius: 6px; cursor: pointer;">
                  ⬇️ 前往查看分镜卡片 (收起弹窗)
                </button>
              </div>
            `;
          }
        } else if (target === 'script' || target === 'beats') {
          if (footer) {
            footer.style.display = 'block';
            footer.innerHTML = `
              <div style="background: rgba(124,58,237,0.08); border: 1px solid rgba(124,58,237,0.25); border-radius: 8px; padding: 10px 14px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
                <span style="color: #6d28d9; font-size: 12px; font-weight: 700;">💡 点击右侧按钮，可将本次 Gemini 4 创作内容一键填入剧本并自动保存：</span>
                <button onclick="window.applyResultToCurrentTab('${target}')" style="background: #7c3aed; color: #fff; font-weight: 700; font-size: 12px; border: none; padding: 6px 14px; border-radius: 6px; cursor: pointer;">
                  ⚡️ 一键填入剧本并保存
                </button>
              </div>
            `;
          }
        } else if (target === 'characters' || target === 'props' || target === 'assets') {
          if (footer) {
            footer.style.display = 'block';
            footer.innerHTML = `
              <div style="background: rgba(124,58,237,0.08); border: 1px solid rgba(124,58,237,0.25); border-radius: 8px; padding: 10px 14px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
                <span style="color: #6d28d9; font-size: 12px; font-weight: 700;">💡 点击右侧按钮，可将本次 Gemini 4 人设与道具内容一键灌入专属沙箱：</span>
                <button onclick="window.applyResultToCurrentTab('${target}')" style="background: #7c3aed; color: #fff; font-weight: 700; font-size: 12px; border: none; padding: 6px 14px; border-radius: 6px; cursor: pointer;">
                  ⚡️ 一键填入沙箱并保存
                </button>
              </div>
            `;
          }
        }

      } else {
        if (resText) resText.innerText = '❌ 生成失败: ' + (data.error || '未知错误');
      }
    } catch (err) {
      clearInterval(timerId);
      if (resText) resText.innerText = '❌ 调用异常: ' + err.message;
    } finally {
      clearInterval(timerId);
      if (btn) {
        btn.disabled = false;
        btn.innerText = '🚀 启动 Gemini 4 深度智创';
        btn.style.opacity = '1';
      }
    }
  };

  // 一键将 AI 结果自动回填到当前工程对应的输入框并持久化保存
  window.applyResultToCurrentTab = async function(target) {
    const resText = document.getElementById('sd-ai-result-text');
    if (!resText) return;
    const cleanText = resText.innerText.trim();
    if (target === 'script') {
      const synInput = document.getElementById('sd-script-synopsis-input');
      if (synInput) synInput.value = cleanText;
      await window.saveDramaScriptToLocal();
      window.closeDramaAIModal();
    } else if (target === 'beats') {
      const beatsInput = document.getElementById('sd-script-beats-input');
      if (beatsInput) beatsInput.value = cleanText;
      await window.saveDramaScriptToLocal();
      window.closeDramaAIModal();
    } else if (target === 'characters' || target === 'props' || target === 'assets') {
      const assetsInput = document.getElementById('sd-assets-text-input');
      if (assetsInput) assetsInput.value = cleanText;
      if (typeof window.switchDramaSubTab === 'function') {
        window.switchDramaSubTab('actors');
      }
      if (typeof window.saveDramaAssets === 'function') {
        await window.saveDramaAssets(true);
      }
      window.closeDramaAIModal();
    }
  };

  // 清理 Markdown 装饰标记（标题 #、加粗 **、斜体 * 等），直接呈现干净排版文本
  function cleanMarkdownSymbols(raw) {
    if (!raw) return "";
    let s = String(raw);
    // 移除标题井号
    s = s.replace(/(^|\n)\s*#{1,6}\s+/g, "$1");
    // 移除代码块围栏
    s = s.replace(/```[\w+\-]*\s*\n?/g, "").replace(/```/g, "");
    // 剥离 **加粗** 或 __加粗__
    s = s.replace(/\*\*(.+?)\*\*/gs, "$1").replace(/__(.+?)__/gs, "$1");
    // 转换列表前缀 * 或 - 为友好圆点 •
    s = s.replace(/(^|\n)\s*[\*\-]\s+/g, "$1• ");
    // 移除孤立星号与斜体标记
    s = s.replace(/\*/g, "");
    // 移除横线分割线
    s = s.replace(/(^|\n)\s*[-=_]{3,}\s*($|\n)/g, "$1");
    // 收尾多余空行
    s = s.replace(/\n{3,}/g, "\n\n");
    return s.trim();
  }

  window.copyDramaAIResult = function() {
    const resText = document.getElementById('sd-ai-result-text');
    if (!resText) return;
    const cleanText = resText.innerText;
    
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(cleanText).then(() => {
        alert('✅ Gemini 4 创作内容已成功复制到剪贴板！');
      });
    } else {
      prompt('请按 Cmd+C 复制结果：', cleanText);
    }
  };

  window.saveDramaScriptToLocal = async function() {
    const title = document.getElementById('sd-script-title-input') ? document.getElementById('sd-script-title-input').value : '';
    const synopsis = document.getElementById('sd-script-synopsis-input') ? document.getElementById('sd-script-synopsis-input').value : '';
    const beats = document.getElementById('sd-script-beats-input') ? document.getElementById('sd-script-beats-input').value : '';
    const proj = getCurrentProject();
    const ep = getCurrentEpisode();

    try {
      localStorage.setItem(`sd_script_title_${proj}_${ep}`, title);
      localStorage.setItem(`sd_script_synopsis_${proj}_${ep}`, synopsis);
      localStorage.setItem(`sd_script_beats_${proj}_${ep}`, beats);

      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_save_script',
          project: proj,
          episode: ep,
          title: title,
          synopsis: synopsis,
          beats: beats
        })
      });
      const data = await res.json();
      if (data.success) {
        alert(`💾 剧本修改 (${proj} ${ep}) 已成功持久化至工作台与工程目录！`);
      } else {
        alert('本地已缓存，服务端保存提示: ' + (data.error || '未知错误'));
      }
    } catch(e) {
      alert('保存完成 (本地): ' + e.message);
    }
  };

  window.promptCreateNewDrama = async function() {
    const projId = await prompt('请输入新剧目编号与英文/中文代号 (例如: SD03_茶山突围):', 'SD03_茶山突围');
    if (!projId || !projId.trim()) return;
    const title = await prompt('请输入新短剧完整剧名 (例如: SD03《茶山突围》EP01):', 'SD03《茶山突围》EP01');
    const desc = await prompt('请输入一句话简介 (例如: 川茶早春抢单战 ｜ 9:16 竖屏电影级实战):', '川茶早春抢单战 ｜ 9:16 竖屏电影级实战');
    
    try {
      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_create_project',
          project_id: projId.trim(),
          title: title ? title.trim() : projId.trim(),
          desc: desc ? desc.trim() : ''
        })
      });
      const data = await res.json();
      if (data.success) {
        alert(data.message);
        await window.switchDramaProject(projId.trim());
      } else {
        alert('创建失败: ' + data.error);
      }
    } catch(e) {
      alert('网络请求异常: ' + e.message);
    }
  };

  // ========== 分镜出场角色标签与多选联动管理 (根据当前剧本动态读取) ==========
  window.getCurrentDramaActorMeta = function() {
    const meta = {};
    if (window.currentDramaCharacters && Array.isArray(window.currentDramaCharacters)) {
      const colorPalette = [
        { color: '#0284c7', bg: '#e0f2fe' },
        { color: '#16a34a', bg: '#dcfce7' },
        { color: '#2563eb', bg: '#dbeafe' },
        { color: '#d97706', bg: '#fef3c7' },
        { color: '#9333ea', bg: '#f3e8ff' },
        { color: '#e11d48', bg: '#ffe4e6' }
      ];
      window.currentDramaCharacters.forEach((c, idx) => {
        const pal = colorPalette[idx % colorPalette.length];
        const rawName = (c.name || '').trim();
        const cleanName = rawName.replace(/[\(（][^\)）]*[\)）]/g, '').trim() || rawName;
        const cid = c.id || rawName;
        const item = {
          id: cid,
          name: cleanName || rawName,
          rawName: rawName,
          role: c.archetype || c.role || '主要角色',
          color: pal.color,
          bg: pal.bg,
          thumb: safeMediaUrl(c.avatar_thumb_url || c.avatar_url || c.model_sheet_url || '')
        };
        meta[cid] = item;
        if (rawName && !meta[rawName]) meta[rawName] = item;
        if (cleanName && !meta[cleanName]) meta[cleanName] = item;
        if (c.alias) {
          meta[c.alias] = item;
          const cleanAlias = c.alias.replace(/[\(（][^\)）]*[\)）]/g, '').trim();
          if (cleanAlias) meta[cleanAlias] = item;
        }
        // 支持后缀与常见前缀匹配，例如 char_01_zhou 匹配 char_02_zhou
        const idParts = cid.split('_');
        if (idParts.length >= 2) {
          const suffix = idParts[idParts.length - 1]; // 如 'zhou', 'chen', 'zhao', 'diao', 'he'
          if (suffix && !meta['suffix_' + suffix]) meta['suffix_' + suffix] = item;
        }
      });
    }
    return meta;
  };

  window.buildDramaShotCharTagsHtml = function(shotId, charIds) {
    if (!charIds || charIds.length === 0) {
      return `<span style="font-size: 11px; color: #94a3b8; background: #f1f5f9; padding: 2px 8px; border-radius: 4px;">（空镜头/场景景别）</span>`;
    }
    const currentMeta = window.getCurrentDramaActorMeta();
    return charIds.map(cid => {
      let meta = currentMeta[cid];
      if (!meta) {
        // 尝试通过 ID 后缀或名称模糊匹配
        const idParts = (cid || '').split('_');
        const suffix = idParts[idParts.length - 1];
        if (suffix && currentMeta['suffix_' + suffix]) {
          meta = currentMeta['suffix_' + suffix];
        } else {
          // 检查是否有名称包含或匹配
          const foundKey = Object.keys(currentMeta).find(k => k.includes(cid) || cid.includes(k));
          if (foundKey) meta = currentMeta[foundKey];
        }
      }
      if (!meta) {
        // 如果依然没有元数据，尝试美化显示，去除类似 char_01_ 等前缀
        const niceName = cid.replace(/^char_\d+_/i, '').trim();
        meta = { name: niceName || cid, role: '出场角色', color: '#475569', bg: '#f1f5f9', thumb: '' };
      }
      const initChar = ((meta.name || '角').trim())[0] || '角';
      const thumbHtml = meta.thumb
        ? `<span style="position:relative;width:18px;height:18px;border-radius:50%;overflow:hidden;display:inline-flex;align-items:center;justify-content:center;background:#1e293b;color:#38bdf8;font-size:10px;font-weight:800;margin-right:4px;flex-shrink:0;"><span style="display:none">${initChar}</span><img src="${meta.thumb}" alt="" loading="lazy" decoding="async" style="width:100%;height:100%;object-fit:cover;" onerror="this.style.display='none';if(this.previousElementSibling)this.previousElementSibling.style.display='inline'"></span>`
        : '';
      return `<span style="display: inline-flex; align-items: center; background: ${meta.bg}; color: ${meta.color}; border: 1px solid ${meta.color}40; font-size: 11.5px; font-weight: 700; padding: 2px 9px; border-radius: 12px; box-shadow: 0 1px 2px rgba(0,0,0,0.03);">
        ${thumbHtml}<span>${meta.name}</span>
      </span>`;
    }).join('');
  };

  window.toggleShotCharSelector = function(shotId) {
    const selectorBox = document.getElementById('sd-shot-char-selector-' + shotId);
    const card = document.getElementById('sd-shot-block-' + shotId);
    if (!selectorBox || !card) return;

    if (selectorBox.style.display === 'block') {
      selectorBox.style.display = 'none';
      return;
    }

    let currentCharIds = [];
    try {
      currentCharIds = JSON.parse(card.getAttribute('data-characters') || '[]');
    } catch(e) {}

    const currentMeta = window.getCurrentDramaActorMeta();
    let optionsHtml = '<div style="font-size: 11px; font-weight: 800; color: #334155; margin-bottom: 6px;">勾选本分镜出场角色（严格关联当前剧本动态角色库）：</div><div style="display: flex; gap: 12px; flex-wrap: wrap;">';
    
    for (const [cId, meta] of Object.entries(currentMeta)) {
      const isChecked = currentCharIds.includes(cId) || currentCharIds.includes(meta.name) ? 'checked' : '';
      optionsHtml += `
        <label style="display: inline-flex; align-items: center; gap: 4px; font-size: 12px; font-weight: 600; color: #1e293b; cursor: pointer; background: #ffffff; padding: 4px 8px; border-radius: 6px; border: 1px solid #e2e8f0;">
          <input type="checkbox" value="${cId}" ${isChecked} onchange="window.updateShotCharacters('${shotId}')" style="accent-color: #15803d; cursor: pointer;">
          <span>${meta.name}</span>
          <span style="font-size: 10px; color: #64748b;">(${meta.role})</span>
        </label>
      `;
    }
    optionsHtml += '</div>';

    safeSetHTML(selectorBox, optionsHtml);
    selectorBox.style.display = 'block';
  };

  window.updateShotCharacters = function(shotId) {
    const selectorBox = document.getElementById('sd-shot-char-selector-' + shotId);
    const card = document.getElementById('sd-shot-block-' + shotId);
    const tagsBox = document.getElementById('sd-shot-char-tags-' + shotId);
    if (!selectorBox || !card || !tagsBox) return;

    const checkedBoxes = selectorBox.querySelectorAll('input[type="checkbox"]:checked');
    const selectedCharIds = Array.from(checkedBoxes).map(cb => cb.value);

    card.setAttribute('data-characters', JSON.stringify(selectedCharIds));
    safeSetHTML(tagsBox, window.buildDramaShotCharTagsHtml(shotId, selectedCharIds));

    // 收集当前所有分镜卡片并自动持久化，保留角色绑定
    window.syncAndSaveAllShots();
  };

  // 动态同步更新所有已渲染分镜卡片中的角色标签（当角色档案异步返回后触发）
  window.refreshShotCardsCharacterTags = function() {
    const container = document.getElementById('sd-shots-container');
    if (!container) return;
    const cards = container.querySelectorAll('.sd-shot-card-item');
    cards.forEach(card => {
      const sId = card.getAttribute('data-shot-id');
      const tagsBox = document.getElementById('sd-shot-char-tags-' + sId);
      if (!tagsBox) return;
      let charIds = [];
      try {
        charIds = JSON.parse(card.getAttribute('data-characters') || '[]');
      } catch(e) {}

      // 如果当前为空，尝试从卡片内的提示词与文字自适应提取
      if (!charIds || charIds.length === 0) {
        const promptEl = card.querySelector('[id^="prompt_sd_"]');
        const promptText = promptEl ? promptEl.innerText : '';
        const cardText = card.innerText || '';
        const activeChars = window.currentDramaCharacters || [];
        activeChars.forEach(c => {
          if (c.name && (promptText.includes(c.name) || cardText.includes(c.name))) {
            charIds.push(c.id || c.name);
          }
        });
        if (charIds.length > 0) {
          card.setAttribute('data-characters', JSON.stringify(charIds));
        }
      }

      safeSetHTML(tagsBox, window.buildDramaShotCharTagsHtml(sId, charIds));
    });
  };

  window.syncAndSaveAllShots = function() {
    const container = document.getElementById('sd-shots-container');
    if (!container) return;
    const cards = container.querySelectorAll('.sd-shot-card-item');
    const shotsList = [];
    cards.forEach(card => {
      const sId = card.getAttribute('data-shot-id');
      let charIds = [];
      try {
        charIds = JSON.parse(card.getAttribute('data-characters') || '[]');
      } catch(e) {}
      const promptEl = card.querySelector('[id^="prompt_sd_"]');
      const promptText = promptEl ? promptEl.innerText.trim() : '';
      
      shotsList.push({
        id: sId,
        character_ids: charIds,
        prompt: promptText
      });
    });
    if (shotsList.length > 0) {
      window.saveCurrentShots(shotsList);
    }
  };

  // ========== 自适应分镜数量管理与动态增删 ==========
  window.manualAddDramaShot = async function() {
    const container = document.getElementById('sd-shots-container');
    const nextIdx = container ? (container.querySelectorAll('.sd-shot-card-item').length + 1) : 1;
    const shotNumStr = nextIdx < 10 ? '0' + nextIdx : '' + nextIdx;
    if (!await confirm(`确认在当前分镜列表末尾新增空白分镜 [SHOT_${shotNumStr}] 吗？`)) return;
    window.addDramaShotCard();
    window.syncAndSaveAllShots();
  };

  function escDramaText(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, ch => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
  }

  function renderSpeakerVoiceLocks(locks) {
    if (!locks || !locks.length) return '';
    return locks.map(lk => {
      const name = escDramaText(lk.name);
      const line = escDramaText(lk.line || '');
      const source = escDramaText(lk.source || '');
      const faceName = lk.identity_file ? String(lk.identity_file).split('/').pop() : '';
      const voiceName = lk.voice_file ? String(lk.voice_file).split('/').pop() : '';
      const files = escDramaText([
        faceName ? ('身份板 ' + faceName) : (lk.channel === 'onscreen' ? '缺身份板' : ''),
        voiceName ? ('声纹 ' + voiceName) : ''
      ].filter(Boolean).join('，'));
      const fileNote = files ? ` 文件：${files}。` : '';
      if (lk.channel === 'offscreen' && !source) {
        return `<div style="margin-top: 4px; padding: 4px 8px; background: #fff1f2; border: 1px solid #fecdd3; border-radius: 4px; font-size: 11px; color: #9f1239; line-height: 1.45;">⛔ <strong>【${name}】画外音早于第一次现场开口</strong>，还没有可锁定的音色。须先有现场首句，禁止另配一条声音。${fileNote}</div>`;
      }
      if (lk.channel === 'offscreen') {
        const state = lk.timbre_ready
          ? `已有音色 ${source}「${line}」`
          : `必须沿用 ${source}「${line}」，但这条声纹还没落盘`;
        return `<div style="margin-top: 4px; padding: 4px 8px; background: ${lk.timbre_ready ? '#eff6ff' : '#fff1f2'}; border: 1px solid ${lk.timbre_ready ? '#bfdbfe' : '#fecdd3'}; border-radius: 4px; font-size: 11px; color: ${lk.timbre_ready ? '#1e3a8a' : '#9f1239'}; line-height: 1.45;">🎯 <strong>【${name}】画外音沿用现场首句</strong>：${state}。${fileNote}</div>`;
      }
      if ((lk.occurrence || 1) <= 1) {
        return `<div style="margin-top: 4px; padding: 4px 8px; background: #fef3c7; border: 1px solid #fde68a; border-radius: 4px; font-size: 11px; color: #92400e; line-height: 1.45;">👑 <strong>【${name}】第 1 次开口，本镜建立音色</strong>「${line}」。此后同一角色必须沿用这一条。${fileNote}</div>`;
      }
      if (lk.timbre_ready) {
        return `<div style="margin-top: 4px; padding: 4px 8px; background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 4px; font-size: 11px; color: #166534; line-height: 1.45;">🎯 <strong>【${name}】第 ${lk.occurrence} 次开口，已有音色</strong>：${source}「${line}」。${fileNote}</div>`;
      }
      return `<div style="margin-top: 4px; padding: 4px 8px; background: #fff1f2; border: 1px solid #fecdd3; border-radius: 4px; font-size: 11px; color: #9f1239; line-height: 1.45;">⛔ <strong>【${name}】第 ${lk.occurrence} 次开口</strong>，必须使用已有音色 ${source}「${line}」。该声纹还没落盘，禁止换一条新音色生成视频。${fileNote}</div>`;
    }).join('');
  }

  window.addDramaShotCard = function(shotData) {
    const container = document.getElementById('sd-shots-container');
    if (!container) return;

    const currentCards = container.querySelectorAll('.sd-shot-card-item');
    const nextIdx = currentCards.length + 1;
    const shotNumStr = nextIdx < 10 ? '0' + nextIdx : '' + nextIdx;
    
    const sId = (shotData && shotData.id) ? shotData.id : ('SHOT_' + shotNumStr);
    const sTitle = (shotData && (shotData.title || (shotData.shot_type ? `Shot ${shotNumStr} ｜ ${shotData.shot_type}` : ''))) ? (shotData.title || `Shot ${shotNumStr} ｜ ${shotData.shot_type}`) : `Shot ${shotNumStr} ｜ 自适应分镜`;
    let sSec = (shotData && (shotData.sec || shotData.suggested_duration || shotData.duration)) ? String(shotData.sec || shotData.suggested_duration || shotData.duration).replace('s', '') : '6.0';
    if (!isNaN(parseFloat(sSec)) && parseFloat(sSec) < 3.0) {
      sSec = '5.0'; // 工业级防呆：AI视频模型最小建议生成时长为5.0秒，防止切片秒数误填
    }
    const sDesc = (shotData && (shotData.desc || (shotData.shot_type ? `景别: ${shotData.shot_type} ｜ 核心动作: ${(shotData.visual_description || '').slice(0, 50)}` : shotData.visual_description))) || '景别: 中近景 ｜ 核心动作推进';
    let sPrompt = (shotData && shotData.prompt) ? shotData.prompt : (
      (shotData && (shotData.prompt_zh || shotData.prompt_en)) ?
      `【中文正向提示词】\n${shotData.prompt_zh || ''}\n\n【英文正向提示词 (Prompt)】\n${shotData.prompt_en || ''}\n\n【负向提示词 (Negative Prompt)】\n${shotData.negative_prompt || ''}` :
      `【中文正向提示词】\n竖屏 9:16，电影级写实质感，4k超高清。\n\n【英文正向提示词 (Prompt)】\nVertical 9:16, cinematic realistic lighting, high resolution, detailed cinematic movie shot.\n\n【负向提示词 (Negative Prompt)】\n--no watermark, text, low quality, blurry`
    );
    
    // 声音架构提取 (1. 对话视频大模型直出 2. 旁白音色提取二次合成)
    let sDialogue = (shotData && shotData.dialogue) ? shotData.dialogue : '';
    let sMonologue = (shotData && shotData.monologue) ? shotData.monologue : '';
    let sNarrator = (shotData && shotData.narrator) ? shotData.narrator : '';
    if (!sDialogue && sPrompt) {
      const dMatch = sPrompt.match(/(?:角色对话|原生角色对白|对白|台词)[：:\s]+([^\n]+)/i);
      if (dMatch) sDialogue = dMatch[1].replace(/^[#*>\-\s:]+/g, '').replace(/\*\*/g, '').trim();
    }
    if (!sMonologue && sPrompt) {
      const mMatch = sPrompt.match(/(?:主角旁白|内心独白|画外旁白|旁白)[：:\s]+([^\n]+)/i);
      if (mMatch) sMonologue = mMatch[1].replace(/^[#*>\-\s:]+/g, '').replace(/\*\*/g, '').trim();
    }

    // 智能锁定具体旁白角色与纯净台词
    let narratorName = sNarrator;
    let displayMonologue = sMonologue;
    if (sMonologue && sMonologue !== '无' && sMonologue !== '无。') {
      const nameMatch = sMonologue.match(/^(?:【?([^\s:：(（【】]+)】?)(?:[（(][^）)]*[)）])?[:：\s]+["“']?(.*?)["”']?$/);
      if (nameMatch) {
        if (!narratorName) narratorName = nameMatch[1].trim();
        displayMonologue = nameMatch[2].trim();
      }
      if (!narratorName) {
        const activeChars = window.currentDramaCharacters || [];
        const protagonist = activeChars.find(c => c.role_type === '主角' || (c.role && c.role.includes('主角'))) || activeChars[0];
        if (protagonist && protagonist.name) {
          narratorName = protagonist.name;
        } else {
          const curProj = getCurrentProject();
          if (curProj.includes('灵地')) narratorName = '沈拓';
          else if (curProj.includes('茶山')) narratorName = '陈云深';
          else narratorName = '陈锋';
        }
      }
      if (!displayMonologue.startsWith('“') && !displayMonologue.startsWith('"')) {
        displayMonologue = `“${displayMonologue}”`;
      }
    }

    // 检查是否有已有素材（后端返回或 LocalStorage 缓存）
    let sMediaUrl = (shotData && shotData.media_url) ? shotData.media_url : '';
    let sIsImage = (shotData && shotData.is_image !== undefined) ? shotData.is_image : false;
    
    // 如果后端未返回，尝试从 localStorage 恢复
    const cachedMedia = localStorage.getItem('drama_shot_media_' + getCurrentProject() + '_' + sId);
    if (!sMediaUrl && cachedMedia) {
      try {
        const parsed = JSON.parse(cachedMedia);
        sMediaUrl = parsed.url;
        sIsImage = parsed.is_image;
      } catch(e) {}
    }

    // 解析当前分镜出场角色（优先读取已有绑定，否则根据当前剧本角色库自适应匹配）
    let charIds = (shotData && shotData.character_ids) ? shotData.character_ids : [];
    if (!Array.isArray(charIds)) charIds = [charIds];
    if (charIds.length === 0 && shotData && shotData.characters && Array.isArray(shotData.characters)) {
      charIds = shotData.characters;
    }
    if (charIds.length === 0) {
      const activeChars = window.currentDramaCharacters || [];
      const corpus = `${sPrompt || ''} ${sDesc || ''} ${sDialogue || ''} ${sTitle || ''}`;
      activeChars.forEach(c => {
        if (c.name && corpus.includes(c.name)) {
          charIds.push(c.id || c.name);
        }
      });
    }
    // 固化到当前卡片数据
    if (shotData) shotData.character_ids = charIds;

    // Miller H3 六段式提示词与三种说话形态提取
    const sPromptH3 = (shotData && shotData.prompt_h3) ? shotData.prompt_h3 : '';
    const sSpeechType = (shotData && shotData.speech_type) ? shotData.speech_type : (
      (sMonologue && sMonologue !== '无' && sMonologue !== '无。' && (!sDialogue || sDialogue === '无')) ? '内心独白' : '说'
    );
    const sLightingLock = (shotData && shotData.lighting_lock) ? shotData.lighting_lock : '';
    const speechTypeBadge = sSpeechType === '内心独白'
      ? `<span style="background:#e0f2fe;color:#0369a1;border:1px solid #7dd3fc;font-size:11.5px;font-weight:800;padding:2px 8px;border-radius:6px;">💭 形态: 内心独白 (嘴唇紧闭+冰蓝括号字幕)</span>`
      : (sSpeechType === '画外音'
        ? `<span style="background:#f1f5f9;color:#334155;border:1px solid #cbd5e1;font-size:11.5px;font-weight:800;padding:2px 8px;border-radius:6px;">🎙️ 形态: 画外音 (不见说话人+石板白字幕)</span>`
        : `<span style="background:#dcfce7;color:#166534;border:1px solid #86efac;font-size:11.5px;font-weight:800;padding:2px 8px;border-radius:6px;">🗣️ 形态: 说 (现场开口+柠檬黄字幕)</span>`);

    const cardDiv = document.createElement('div');
    cardDiv.className = 'sd-shot-card-item';
    cardDiv.id = 'sd-shot-block-' + sId;
    cardDiv.setAttribute('data-shot-id', sId);
    cardDiv.setAttribute('data-characters', JSON.stringify(charIds));
    if (sPromptH3) cardDiv.setAttribute('data-prompt-h3', sPromptH3);
    cardDiv.style.cssText = 'background: #ffffff; border: 1.5px solid #e2e8f0; border-radius: 12px; padding: 20px; position: relative; box-shadow: 0 4px 16px rgba(0,0,0,0.04); transition: all 0.2s ease;';
    
    const promptElId = 'prompt_sd_' + sId.toLowerCase();
    const voiceLocks = (shotData && Array.isArray(shotData.speaker_voice_locks)) ? shotData.speaker_voice_locks : [];
    window.__dramaVoiceLockMap = window.__dramaVoiceLockMap || {};
    const voiceLockKey = ((typeof getCurrentEpisode === 'function') ? getCurrentEpisode() : 'EP01') + '::' + sId;
    window.__dramaVoiceLockMap[voiceLockKey] = voiceLocks;
    const voiceLockHtml = renderSpeakerVoiceLocks(voiceLocks);
    const narrLock = voiceLocks.find(lk => lk.name === narratorName);
    const narrSource = (narrLock && narrLock.source)
      ? narrLock.source
      : ((shotData && shotData.voice_anchor_source) ? shotData.voice_anchor_source : '');

    // 构建角色标签展示 HTML
    const charTagsHtml = window.buildDramaShotCharTagsHtml(sId, charIds);


    // 构建初始预览 HTML
    let previewHtml = '';
    let previewDisplay = 'none';
    if (sMediaUrl) {
      previewDisplay = 'block';
      if (sIsImage) {
        previewHtml = `
          <div style="position: relative; border-radius: 6px; overflow: hidden; border: 1px solid rgba(56,189,248,0.4); max-height: 160px; background: #000;">
            <img alt="分镜物料" src="${safeMediaUrl(sMediaUrl)}" loading="lazy" decoding="async" style="width: 100%; height: 160px; object-fit: contain;" />
            <span style="position: absolute; bottom: 4px; left: 4px; background: rgba(15,23,42,0.8); color: #38bdf8; font-size: 10px; padding: 2px 6px; border-radius: 4px;">已生成图片</span>
          </div>
        `;
      } else {
        previewHtml = `
          <div style="position: relative; border-radius: 6px; overflow: hidden; border: 1px solid rgba(56,189,248,0.4); max-height: 160px; background: #000;">
            <video src="${safeMediaUrl(sMediaUrl)}" controls preload="none" style="width: 100%; height: 160px; object-fit: contain;"></video>
            <span style="position: absolute; bottom: 4px; left: 4px; background: rgba(15,23,42,0.8); color: #4ade80; font-size: 10px; padding: 2px 6px; border-radius: 4px;">已生成视频</span>
          </div>
        `;
      }
    }

    safeSetHTML(cardDiv, `
      <!-- 卡片顶部：第 1 行【镜号、标题与右上角高能操作按钮组】横向通栏对齐 -->
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; border-bottom: 1.5px solid #f1f5f9; padding-bottom: 12px; gap: 16px; flex-wrap: wrap;">
        <!-- 镜号与主标题 -->
        <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap; flex-shrink: 0;">
          <span style="background: #15803d; color: #ffffff; font-size: 13px; font-weight: 800; padding: 4px 12px; border-radius: 6px; letter-spacing: 0.5px; white-space: nowrap; box-shadow: 0 2px 4px rgba(21, 128, 61, 0.2);">${sId}</span>
          <span style="font-size: 16px; font-weight: 800; color: #0f172a; letter-spacing: 0.2px;">${sTitle}</span>
        </div>

        <!-- 右上角操作按钮组：向上对齐，与下方文字彻底物理隔离绝不重叠 -->
        <div style="display: flex; gap: 6px; align-items: center; flex-shrink: 0; white-space: nowrap; flex-wrap: wrap;">
          <button type="button" class="sd-shot-action-btn" data-drama-action="copy-shot-prompt" data-prompt-id="${promptElId}" data-mode="h3" style="background: #7c3aed; color: #ffffff; font-weight: 800; font-size: 12px; border: none; padding: 6px 12px; border-radius: 8px; cursor: pointer; display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; flex-shrink: 0; box-shadow: 0 2px 6px rgba(124, 58, 237, 0.25); transition: all 0.15s ease;" title="【Miller H3 六段式】一键复制含 @图片/@音频 引用与固定声纹锚点的六段式提示词">
            <span>🎛️</span><span>复制 H3 六段词 (@素材)</span>
          </button>
          <button type="button" class="sd-shot-action-btn" data-drama-action="copy-shot-prompt" data-prompt-id="${promptElId}" data-mode="composite" style="background: #15803d; color: #ffffff; font-weight: 800; font-size: 12px; border: none; padding: 6px 12px; border-radius: 8px; cursor: pointer; display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; flex-shrink: 0; box-shadow: 0 2px 6px rgba(21, 128, 61, 0.25); transition: all 0.15s ease;" title="【工业级一键复制】中英文集负向提示词的复合提示词！可直接贴入可灵/Runway">
            <span>⚡</span><span>复制中英+负向复合词</span>
          </button>
          <button type="button" class="sd-shot-action-btn" data-drama-action="copy-shot-prompt" data-prompt-id="${promptElId}" data-mode="zh" style="background: #f0fdf4; color: #166534; border: 1px solid #bbf7d0; font-weight: 700; font-size: 11.5px; padding: 5px 10px; border-radius: 8px; cursor: pointer; display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; flex-shrink: 0; transition: all 0.15s ease;" title="复制纯净中文正向提示词">
            <span>🇨🇳</span><span>中文正向</span>
          </button>
          <button type="button" class="sd-shot-action-btn" data-drama-action="copy-shot-prompt" data-prompt-id="${promptElId}" data-mode="en" style="background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; font-weight: 700; font-size: 11.5px; padding: 5px 10px; border-radius: 8px; cursor: pointer; display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; flex-shrink: 0; transition: all 0.15s ease;" title="复制纯净英文摄影级提示词">
            <span>🌐</span><span>英文正向</span>
          </button>
          <button type="button" class="sd-shot-action-btn" data-drama-action="copy-shot-prompt" data-prompt-id="${promptElId}" data-mode="neg" style="background: #f8fafc; color: #64748b; border: 1px solid #e2e8f0; font-weight: 600; font-size: 11px; padding: 5px 8px; border-radius: 8px; cursor: pointer; display: inline-flex; align-items: center; gap: 3px; white-space: nowrap; flex-shrink: 0; transition: all 0.15s ease;" title="单独复制负向排他词 (--no)">
            <span>🚫</span><span>负向词</span>
          </button>
          <button type="button" class="sd-shot-action-btn" data-drama-action="remove-shot" data-shot-id="${sId}" style="background: #fff1f2; color: #e11d48; border: 1px solid #fecdd3; font-size: 11px; font-weight: 700; padding: 5px 8px; border-radius: 8px; cursor: pointer; display: inline-flex; align-items: center; gap: 3px; white-space: nowrap; flex-shrink: 0; transition: all 0.15s ease;" title="移除该分镜">
            <span>🗑️</span><span>删镜</span>
          </button>
        </div>
      </div>

      <!-- 卡片顶部：第 2 行【时长、详细动作视线推进与登场角色】独立成行展开，享有 100% 宽度，绝不与按钮拥挤重叠 -->
      <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px 14px; margin-bottom: 16px;">
        <div style="display: flex; gap: 10px; align-items: center; flex-wrap: wrap;">
          <span style="background: #fef3c7; color: #92400e; font-size: 12px; font-weight: 700; padding: 3px 10px; border-radius: 6px; border: 1px solid #fde68a; white-space: nowrap; display: inline-flex; align-items: center; gap: 4px;">⏱️ 建议时长: ${sSec}秒</span>
          ${speechTypeBadge}
          ${sLightingLock ? `<span style="background:#fef9c3;color:#854d0e;border:1px solid #fde047;font-size:11px;font-weight:700;padding:2px 8px;border-radius:6px;">☀️ 光效锁: ${sLightingLock}</span>` : ''}
          <span style="font-size: 12px; color: #334155; line-height: 1.5; font-weight: 500; flex: 1;">🎬 ${sDesc}</span>
        </div>
        <!-- 🎭 登场角色标签可视化栏 -->
        <div style="margin-top: 8px; padding-top: 8px; border-top: 1px dashed #cbd5e1; display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
          <span style="font-size: 11.5px; font-weight: 800; color: #334155; display: inline-flex; align-items: center; gap: 4px;">
            🎭 登场角色:
          </span>
          <div id="sd-shot-char-tags-${sId}" style="display: inline-flex; gap: 6px; align-items: center; flex-wrap: wrap;">
            ${charTagsHtml}
          </div>
          <button type="button" class="sd-shot-action-btn" data-drama-action="toggle-shot-char-selector" data-shot-id="${sId}" style="font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 6px; border: 1px dashed #94a3b8; background: #ffffff; color: #475569; cursor: pointer; display: inline-flex; align-items: center; gap: 3px; transition: all 0.15s ease;" title="点击调整当前分镜出场角色">
            <span>✏️</span><span>调整角色</span>
          </button>
          <div id="sd-shot-char-selector-${sId}" style="display: none; width: 100%; margin-top: 6px; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 8px 12px;"></div>
        </div>
      </div>

      <!-- 卡片主体：左侧视听指令与声音架构编辑区，右侧素材工场与预览区 -->
      <div style="display: grid; grid-template-columns: 1.4fr 1fr; gap: 20px; align-items: stretch;">
        <div>
          <!-- 声音架构铁律展示区 (1. 对话生视频模型直出 2. 旁白提取音色二次合成) -->
          <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px 12px; margin-bottom: 12px;">
            <div style="font-size: 11px; font-weight: 800; color: #334155; margin-bottom: 6px; display: flex; align-items: center; justify-content: space-between;">
              <span>🎙️ 声音架构规划 (双轨分流)</span>
              <span style="font-size: 10px; color: #64748b; font-weight: normal;">生视频对白直出 + 旁白音色克隆</span>
            </div>
            <div style="font-size: 12px; color: #166534; background: #f0fdf4; border: 1px solid #bbf7d0; padding: 5px 8px; border-radius: 6px; margin-bottom: 5px; line-height: 1.5;">
              <span style="font-weight: 700;">🗣️ 角色对话 (视频生成模型直接生成): </span>
              <span>${sDialogue ? sDialogue : '（本镜头为反应镜头/无开口台词）'}</span>
              ${voiceLockHtml}
              ${(!voiceLocks.length && shotData && shotData.is_voice_anchor_provider) ? `
              <div style="margin-top: 4px; padding: 4px 8px; background: #fef3c7; border: 1px solid #fde68a; border-radius: 4px; font-size: 11px; color: #92400e; display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 4px;">
                <span>👑 <strong>【${shotData.voice_anchor_character || '该角色'}】全剧声纹母盘采集源</strong>（首次开口：“${shotData.voice_anchor_line || ''}”）</span>
                <span style="font-size: 10px; color: #b45309; font-weight: 600;">💡 铁律：首句定音色 · 回传后萃取母盘供全片调用</span>
              </div>
              ` : ''}
            </div>
            ${sMonologue && sMonologue !== '无' && sMonologue !== '无。' ? `
            <div style="font-size: 12px; color: #1e40af; background: #eff6ff; border: 1px solid #bfdbfe; padding: 6px 10px; border-radius: 6px; line-height: 1.5;">
              <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 3px; flex-wrap: wrap; gap: 4px;">
                <span style="font-weight: 700; color: #1e3a8a;">🎙️ 主角旁白 (后期音色克隆二次合成):</span>
                ${(sDialogue && (sDialogue.includes(narratorName + '：') || sDialogue.includes(narratorName + ':'))) ? `
                <span style="display: inline-flex; align-items: center; gap: 4px; background: #2563eb; color: #ffffff; font-size: 11px; font-weight: 800; padding: 2px 8px; border-radius: 4px; box-shadow: 0 1px 3px rgba(37,99,235,0.2);">
                  <span>🎯 音色源锁定:</span>
                  <span style="text-decoration: underline; text-underline-offset: 2px;">【${narratorName}】</span>
                </span>
                ` : `
                <span style="display: inline-flex; align-items: center; gap: 4px; background: #dbeafe; color: #1e40af; border: 1px solid #93c5fd; font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 4px;">
                  <span>🔗 依赖声纹母盘:</span>
                  <span style="text-decoration: underline; text-underline-offset: 2px;">【${narratorName}】(${narrSource ? '源自 ' + narrSource : '尚无现场首句音色'})</span>
                </span>
                `}
              </div>
              <div style="color: #1e293b; padding-left: 2px;">
                <span style="font-weight: 700; color: #2563eb;">${narratorName}（旁白）: </span>
                <span style="color: #0f172a; font-weight: 500;">${displayMonologue}</span>
              </div>
              ${!(sDialogue && (sDialogue.includes(narratorName + '：') || sDialogue.includes(narratorName + ':'))) ? `
              <div style="margin-top: 5px; padding: 4px 8px; background: #fffbeb; border: 1px solid #fef3c7; border-radius: 4px; font-size: 11px; color: #b45309; line-height: 1.4; display: flex; align-items: center; gap: 4px;">
                <span>⚠️</span>
                <span><strong>错位防御警示</strong>：${(!sDialogue || sDialogue === '（本镜头为反应镜头/无开口台词）') ? `本镜现场为反应镜头无开口台词，无【${narratorName}】原声` : `本镜现场仅【${(shotData.characters || []).filter(n => n !== narratorName).join('、') || '其他角色'}】开口对白，无【${narratorName}】原声`}，严禁从本镜抓取音频！${narratorName}旁白须调用【${narrSource || '其第一次现场开口'}】提取的声纹母盘二次克隆。</span>
              </div>
              ` : ''}
            </div>
            ` : `
            <div style="font-size: 12px; color: #64748b; background: #f8fafc; border: 1px solid #e2e8f0; padding: 5px 8px; border-radius: 6px; line-height: 1.5;">
              <span style="font-weight: 700; color: #475569;">🎙️ 主角旁白: </span>
              <span style="color: #94a3b8;">（本镜头无画外旁白，纯现场同期声）</span>
            </div>
            `}
          </div>

          <div style="font-size: 12px; font-weight: 700; color: #475569; margin-bottom: 6px; display: flex; align-items: center; gap: 6px;">
            <div style="display: flex; justify-content: space-between; align-items: center; width: 100%;">
              <div style="display: flex; align-items: center; gap: 6px;">
                <span>🎬</span><span>生视频大模型复合提示词 (中英正向 + 负向排他词)：</span>
              </div>
              <span style="font-size: 11px; color: #15803d; font-weight: 600; background: #f0fdf4; border: 1px solid #bbf7d0; padding: 1px 8px; border-radius: 4px;">✨ 点击右上角【复制中英+负向复合词】直接粘贴</span>
            </div>
          </div>
          <div style="background: #f8fafc; border: 1.5px solid #e2e8f0; border-radius: 8px; padding: 14px; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12px; line-height: 1.6; color: #1e293b; min-height: 140px; max-height: 220px; overflow-y: auto; white-space: pre-wrap;" id="${promptElId}" contenteditable="true">${sPrompt}</div>
          ${sPromptH3 ? `
          <div style="margin-top: 8px; background: #faf5ff; border: 1px solid #e9d5ff; border-radius: 8px; padding: 10px 12px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
              <span style="font-size: 11.5px; font-weight: 800; color: #6b21a8;">🎛️ Miller H3 六段式提示词 (含 @图片/@音频 引用与固定声纹锚点)：</span>
              <button type="button" class="sd-shot-action-btn" data-drama-action="copy-shot-prompt" data-prompt-id="${promptElId}" data-mode="h3" style="font-size: 10.5px; font-weight: 700; background: #7c3aed; color: #fff; border: none; padding: 2px 8px; border-radius: 4px; cursor: pointer;">📋 复制 H3 六段词</button>
            </div>
            <div class="sd-shot-h3-prompt-content" style="font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 11.5px; line-height: 1.5; color: #3b0764; max-height: 130px; overflow-y: auto; white-space: pre-wrap;">${sPromptH3}</div>
          </div>` : ''}
        </div>

        <div style="background: #f8fafc; border: 2px dashed #cbd5e1; border-radius: 10px; padding: 16px; display: flex; flex-direction: column; justify-content: space-between;">
          <div id="sd-shot-preview-${sId}" style="display: ${previewDisplay}; margin-bottom: 10px; border-radius: 8px; overflow: hidden; border: 1px solid #e2e8f0; background: #000;">
            ${previewHtml}
          </div>
          <div>
            <input type="file" id="sd-shot-input-${sId}" accept="image/*,video/mp4,video/quicktime,video/webm" style="display: none;" class="sd-shot-file-input" data-drama-file-action="upload-shot-asset" data-shot-id="${sId}">
            <button type="button" class="sd-shot-action-btn" data-drama-action="trigger-shot-upload" data-shot-id="${sId}" style="width: 100%; background: #15803d; color: #ffffff; border: none; padding: 11px 16px; border-radius: 8px; font-size: 13px; font-weight: 700; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 8px; box-shadow: 0 2px 8px rgba(21, 128, 61, 0.2); transition: all 0.2s ease;">
              <span>📷</span><span>上传本镜素材 (视频/图片)</span>
            </button>

            <div style="display: flex; gap: 10px; margin-top: 10px;">
              <button type="button" class="sd-shot-action-btn" data-drama-action="flow-generate" data-flow-mode="image" data-shot-id="${sId}" data-prompt-id="${promptElId}" style="flex: 1; background: #e0f2fe; color: #0284c7; border: 1px solid #bae6fd; padding: 8px 12px; border-radius: 8px; font-size: 12px; font-weight: 700; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 4px; white-space: nowrap;">
                <span>🌐</span><span>Flow生图</span>
              </button>
              <button type="button" class="sd-shot-action-btn" data-drama-action="flow-generate" data-flow-mode="video" data-shot-id="${sId}" data-prompt-id="${promptElId}" style="flex: 1; background: #f3e8ff; color: #7c3aed; border: 1px solid #e9d5ff; padding: 8px 12px; border-radius: 8px; font-size: 12px; font-weight: 700; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 4px; white-space: nowrap;">
                <span>🎬</span><span>Flow生视频</span>
              </button>
            </div>

            <div style="display: flex; justify-content: space-between; align-items: center; margin-top: 10px; padding-top: 8px; border-top: 1px dashed #e2e8f0;">
              <span id="sd-shot-upload-status-${sId}" style="font-size: 11px; color: #64748b;">${sMediaUrl ? '已挂载素材 · 支持原位重传替换' : '待上传本镜视频或关键帧'}</span>
              <span class="sd-shot-action-btn" data-drama-action="trigger-shot-upload" data-shot-id="${sId}" style="font-size: 11px; color: #15803d; cursor: pointer; text-decoration: underline; font-weight: 700;">${sMediaUrl ? '重新上传' : '上传素材'}</span>
            </div>
          </div>
        </div>
      </div>
    `);

    container.appendChild(cardDiv);
    updateShotsCountBadge();
    updateUploadShotSelect();
  };

  window.removeDramaShotCard = async function(shotId) {
    if (!await confirm('确定删除分镜 [' + shotId + '] 吗？')) return;
    const block = document.getElementById('sd-shot-block-' + shotId);
    if (block) block.remove();
    updateShotsCountBadge();
    updateUploadShotSelect();
  };

  function updateShotsCountBadge() {
    const container = document.getElementById('sd-shots-container');
    if (!container) return;
    const cards = container.querySelectorAll('.sd-shot-card-item, div[style*=\"background: rgba(30, 41, 59\"]');
    const badge = document.getElementById('sd-shots-badge');
    if (badge) {
      badge.innerText = `当前规划 ${cards.length} 镜 (动态自适应)`;
    }
  }

  function updateUploadShotSelect() {
    const select = document.getElementById('sd-upload-shot-select');
    const container = document.getElementById('sd-shots-container');
    if (!select || !container) return;
    const cards = container.querySelectorAll('.sd-shot-card-item');
    const prevVal = select.value;
    select.innerHTML = '';

    const optGen = document.createElement('option');
    optGen.value = '';
    optGen.innerText = '📁 通用镜头物料 (自动识别或未归类)';
    select.appendChild(optGen);

    cards.forEach(c => {
      const sId = c.getAttribute('data-shot-id');
      if (sId) {
        const opt = document.createElement('option');
        opt.value = sId;
        const titleEl = c.querySelector('span[style*="font-size: 16px"]');
        const title = titleEl ? titleEl.innerText : sId;
        opt.innerText = `🎬 ${sId} - ${title.slice(0, 28)}`;
        select.appendChild(opt);
      }
    });

    if (prevVal && Array.from(select.options).some(o => o.value === prevVal)) {
      select.value = prevVal;
    }
  }
  window.updateUploadShotSelect = updateUploadShotSelect;

  // 页面初始化时挂载自适应分镜数量
  document.addEventListener('DOMContentLoaded', () => {
    setTimeout(updateShotsCountBadge, 500);
  });

  // ========== Google Flow 外部素材生成交互 ==========
  window.triggerFlowGenerate = async function(shotId, mode, promptElId) {
    if (mode === 'video') {
      const epNow = (typeof getCurrentEpisode === 'function') ? getCurrentEpisode() : 'EP01';
      const locks = (window.__dramaVoiceLockMap && window.__dramaVoiceLockMap[epNow + '::' + shotId]) || [];
      const blocked = locks.filter(lk => ((lk.occurrence || 1) >= 2 || (lk.channel === 'offscreen' && lk.source)) && !lk.voice_file);
      const missingFace = locks.filter(lk => lk.channel === 'onscreen' && !lk.identity_ready);
      const earlyVoiceover = locks.filter(lk => lk.channel === 'offscreen' && !lk.source);
      if (blocked.length || earlyVoiceover.length || missingFace.length) {
        const lines = blocked.map(lk => `【${lk.name}】第 ${lk.occurrence} 次开口，必须使用 ${lk.source}「${lk.line}」的声纹文件。文件不在，不能换一条新音色。`);
        missingFace.forEach(lk => lines.push(`【${lk.name}】没有身份板，不能保证是同一个人。`));
        earlyVoiceover.forEach(lk => lines.push(`【${lk.name}】的画外音早于第一次现场开口，没有可锁定的音色。`));
        alert(lines.join('\n'), { type: 'warning', title: '音色未锁定' });
        return;
      }
    }
    const promptEl = document.getElementById(promptElId);
    if (!promptEl) {
      alert('未找到该分镜提示词元素');
      return;
    }
    const promptText = promptEl.innerText.trim();
    const statusText = document.getElementById('sd-shot-upload-status-' + shotId);
    const previewBox = document.getElementById('sd-shot-preview-' + shotId);

    const modeName = (mode === 'image') ? '图片' : '视频';
    if (!await confirm(`是否使用 Google Flow 生成分镜 [${shotId}] 的${modeName}素材？\n\n系统将自动执行【违规词平滑安全优化】并携带勾选角色的定妆底模特征。`)) {
      return;
    }

    if (statusText) statusText.innerText = `⏳ Google Flow ${modeName}生成中...`;

    // 提取当前卡片勾选出场的角色
    const card = document.getElementById('sd-shot-block-' + shotId);
    let charIds = [];
    try {
      charIds = JSON.parse(card.getAttribute('data-characters') || '[]');
    } catch(e) {}

    try {
      const res = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_flow_generate',
          project: getCurrentProject(),
          shot_id: shotId,
          episode: (typeof getCurrentEpisode === 'function') ? getCurrentEpisode() : 'EP01',
          mode: mode,
          prompt: promptText,
          character_ids: charIds
        })
      });
      const data = await res.json();
      if (data.success) {
        // 双保险保存：存入 LocalStorage
        try {
          localStorage.setItem('drama_shot_media_' + getCurrentProject() + '_' + shotId, JSON.stringify({
            url: data.media_url,
            is_image: !!data.is_image,
            time: Date.now()
          }));
        } catch(e) {}

        const repMsg = (data.safety_replacements && data.safety_replacements.length > 0) ? ` (已合规优化 ${data.safety_replacements.length} 处敏感词)` : '';
        if (statusText) statusText.innerText = `✅ Flow ${modeName}生成入库${repMsg}`;

        if (previewBox) {
          previewBox.style.display = 'block';
          if (data.is_image) {
            safeSetHTML(previewBox, `
              <div style="position: relative; border-radius: 6px; overflow: hidden; border: 1px solid rgba(56,189,248,0.4); max-height: 140px; background: #000;">
                <img alt="Flow 关键帧" src="${data.media_url}" style="width: 100%; height: 140px; object-fit: contain;" />
                <span style="position: absolute; bottom: 4px; left: 4px; background: rgba(15,23,42,0.8); color: #38bdf8; font-size: 10px; padding: 2px 6px; border-radius: 4px;">Flow 关键帧</span>
              </div>
            `);
          } else {
            safeSetHTML(previewBox, `
              <div style="position: relative; border-radius: 6px; overflow: hidden; border: 1px solid rgba(56,189,248,0.4); max-height: 140px; background: #000;">
                <video src="${data.media_url}" controls style="width: 100%; height: 140px; object-fit: contain;"></video>
                <span style="position: absolute; bottom: 4px; left: 4px; background: rgba(15,23,42,0.8); color: #4ade80; font-size: 10px; padding: 2px 6px; border-radius: 4px;">Flow 镜头视频</span>
              </div>
            `);
          }
        }
        window.refreshDramaStatus();
    window.loadDramaStoryboards();
      } else {
        if (statusText) statusText.innerText = `❌ Flow 失败: ${data.error}`;
        alert(`Google Flow 生成提示:\n${data.error}\n\n若未登录 Flow，可在终端运行 python flow_generator.py --login 进行一次性网页登录。`);
      }
    } catch (err) {
      if (statusText) statusText.innerText = `❌ 调用异常: ${err.message}`;
    }
  };

  // 根据当前编辑的故事梗概自动生成分秒节拍与情绪曲线
  window.generateDramaBeatsFromSynopsis = async function(triggerBtn) {
    const synopsisInput = document.getElementById("sd-script-synopsis-input");
    const beatsInput = document.getElementById("sd-script-beats-input");
    const btn = triggerBtn || document.getElementById("btn-generate-drama-beats");
    
    const synopsis = synopsisInput ? synopsisInput.value.trim() : "";
    if (!synopsis) {
      if (synopsisInput) {
        synopsisInput.style.border = "2px solid #ef4444";
        synopsisInput.scrollIntoView({ behavior: "smooth", block: "center" });
        setTimeout(() => { synopsisInput.style.border = "1px solid var(--border, #d7e2d9)"; }, 2000);
      }
      alert("请先在上方输入或点击【✨ 使用 CLIProxyAPI 重构剧本】生成【故事梗概与核心冲突设定】！");
      return;
    }
    
    const originalText = btn ? btn.innerHTML : "✨ 根据上方梗概智能提炼节拍";
    if (btn) {
      btn.innerHTML = "⏳ 正在智能提炼五段式节拍...";
      btn.disabled = true;
    }
    
    try {
      const data = await dramaApi("short_drama_ai_generate", {
        target: "beats",
        instruction: synopsis,
        project: window.currentDramaProject || ""
      });
      if (data && data.success && data.text) {
        let cleanText = cleanMarkdownSymbols(data.text);
        if (beatsInput) {
          beatsInput.value = cleanText;
          beatsInput.style.border = "2px solid #15803d";
          beatsInput.scrollIntoView({ behavior: "smooth", block: "center" });
          setTimeout(() => { beatsInput.style.border = "1px solid var(--border, #d7e2d9)"; }, 2000);
        }
      } else {
        alert("提炼失败: " + ((data && data.error) || "未知原因"));
      }
    } catch (e) {
      alert("调用异常: " + e.message);
    } finally {
      if (btn) {
        btn.innerHTML = originalText;
        btn.disabled = false;
      }
    }
  };

  // 根据当前故事梗概智能推演专属角色与道具沙箱
  window.inferDramaAssets = async function(triggerBtn) {
    const synopsisInput = document.getElementById("sd-script-synopsis-input");
    const assetsInput = document.getElementById("sd-assets-text-input");
    const syn = synopsisInput ? synopsisInput.value.trim() : "";
    if (!syn) {
      if (synopsisInput) {
        synopsisInput.style.border = "2px solid #ef4444";
        synopsisInput.scrollIntoView({ behavior: "smooth", block: "center" });
        setTimeout(() => { synopsisInput.style.border = "1px solid var(--border, #d7e2d9)"; }, 2000);
      }
      alert("请先在【实战剧本与节拍】完成【故事梗概与核心冲突设定】！");
      return;
    }
    const btn = triggerBtn || document.getElementById("btn-generate-drama-assets");
    const oldText = btn ? btn.innerHTML : "✨ 智能推演本剧角色与道具沙箱";
    if (btn) {
      btn.innerHTML = "⏳ 正在推演本剧专属角色与道具...";
      btn.disabled = true;
    }
    try {
      const data = await dramaApi("short_drama_ai_generate", {
        target: "assets",
        instruction: syn,
        project: window.currentDramaProject || ""
      });
      if (data && data.success && data.text) {
        if (assetsInput) {
          assetsInput.value = data.text;
          assetsInput.style.border = "2px solid #15803d";
          setTimeout(() => { assetsInput.style.border = "1px solid var(--border, #d7e2d9)"; }, 2000);
        }
        if (typeof window.saveDramaAssets === "function") {
          await window.saveDramaAssets(true);
        }
      } else {
        alert("推演失败: " + ((data && data.error) || "未知错误"));
      }
    } catch(e) {
      alert("推演请求异常: " + e.message);
    } finally {
      if (btn) {
        btn.innerHTML = oldText;
        btn.disabled = false;
      }
    }
  };

  // 页面就绪后自启动加载
  if (document.readyState === 'complete' || document.readyState === 'interactive') {
    setTimeout(window.initShortDramaTab, 100);
  } else {
    document.addEventListener('DOMContentLoaded', window.initShortDramaTab);
  }
})();

const safeMediaUrl = window.safeDramaMediaUrl || function(rawUrl) {
  if (!rawUrl) return '';
  const s = String(rawUrl).trim();
  if (!s) return '';
  if (s.includes('%')) return s.replace(/ /g, '%20');
  try { return encodeURI(s).replace(/#/g, '%23'); } catch (e) { return s; }
};

  // 安全剪贴板复制工具：同步 User Gesture 强保底 + 现代 Clipboard API 双轨并发
  window.safeCopyText = function(text, btn, toastMsg) {
    if (!text) return false;
    let copied = false;

    // 1. 同步执行隐藏只读 textarea + execCommand('copy') —— 兼容所有桌面浏览器，确保同步手势有效
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '0';
      ta.style.left = '0';
      ta.style.width = '2em';
      ta.style.height = '2em';
      ta.style.padding = '0';
      ta.style.border = 'none';
      ta.style.outline = 'none';
      ta.style.boxShadow = 'none';
      ta.style.background = 'transparent';
      ta.style.opacity = '0';
      ta.style.zIndex = '-9999';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      ta.setSelectionRange(0, text.length);
      copied = document.execCommand('copy');
      document.body.removeChild(ta);
    } catch (err) {
      console.warn('execCommand copy fallback attempt failed:', err);
    }

    // 2. 现代 Clipboard API 并发增强写入
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => {
        copied = true;
      }).catch(e => {
        console.warn('navigator.clipboard.writeText async attempt warning:', e);
      });
    }

    // 3. UI 即时视觉反馈与 Toast
    if (btn) {
      const origHtml = btn.innerHTML;
      btn.innerHTML = '<span>✅ 已复制</span>';
      btn.style.filter = 'brightness(1.15)';
      btn.style.boxShadow = '0 0 8px rgba(34,197,94,0.6)';
      setTimeout(() => {
        btn.innerHTML = origHtml;
        btn.style.filter = '';
        btn.style.boxShadow = '';
      }, 1500);
    }

    if (typeof showToast === 'function') {
      showToast(toastMsg || '✅ 已成功复制到剪贴板！', 'success');
    }

    return true;
  };

  // 专属角色生图提示词复制：支持同时复制正反向全套（默认）、仅正向、仅反向
  window.copyDramaActorPrompt = function(idx, mode = 'both', btn = null) {
    let cleanPrompt = '';
    let cleanNeg = '';
    let charName = '';

    // 双源获取：1. 内存数组优先
    const chars = window.currentDramaCharacters || [];
    const c = chars[idx];
    if (c) {
      charName = c.name || `角色${idx + 1}`;
      cleanPrompt = (c.prompt || '').replace(/^[\(\（\[\【]?\s*Prompt\s*[\)\）\]\】]?\s*[:：]?\s*/i, '').trim();
      cleanNeg = (c.negative_prompt || '').replace(/^[\(\（\[\【]?\s*(?:Negative\s*Prompt|负向排他词|负向词)\s*[\)\）\]\】]?\s*[:：]?\s*/i, '').trim();
    }

    // 2. DOM 兜底：如果内存未命中，直接从当前按钮所在的 DOM 卡片节点抓取
    if (!cleanPrompt && btn) {
      const card = btn.closest('.sd-actor-card-item');
      if (card) {
        const promptEl = card.querySelector('.sd-actor-prompt-content');
        if (promptEl) cleanPrompt = promptEl.textContent.trim();
        const negEl = card.querySelector('.sd-actor-neg-content');
        if (negEl) cleanNeg = negEl.textContent.trim();
        const nameEl = card.querySelector('.sd-actor-name-text');
        if (nameEl) charName = nameEl.textContent.trim();
      }
    }

    let textToCopy = '';
    let toastMsg = '';

    if (mode === 'idboard') {
      textToCopy = (c && c.identity_board_prompt) ? c.identity_board_prompt : cleanPrompt;
      toastMsg = `✅ 已复制【${charName}】8图角色身份板 Prompt (含1全身+3表情+4角度)！`;
    } else if (mode === 'both') {
      textToCopy = `【正面定妆 Prompt (EN)】\n${c.prompt_front_en || cleanPrompt}\n\n【三视图 Turnaround Prompt (EN)】\n${c.prompt_turnaround_en || cleanPrompt}`;
      toastMsg = `✅ 已复制【${charName}】正反双轨生图提示词（正面锁脸+三视图锁体）！`;
    } else if (mode === 'pos') {
      textToCopy = c.prompt_turnaround_en || cleanPrompt;
      toastMsg = `✅ 已复制【${charName}】三视图 Turnaround Prompt！`;
    } else if (mode === 'neg') {
      textToCopy = c.prompt_front_en || cleanPrompt;
      toastMsg = `✅ 已复制【${charName}】正面定妆肖像 Prompt！`;
    }

    if (!textToCopy) {
      if (typeof showToast === 'function') showToast('该角色暂无提示词', 'warning');
      return;
    }

    window.safeCopyText(textToCopy, btn, toastMsg);
  };

  // 专属道具提示词复制：支持生成图Prompt（默认）、三视图Prompt、额外界面/遥控器Prompt
  window.copyDramaPropPrompt = function(idx, mode = 'gen', btn = null) {
    let textToCopy = '';
    let propName = '';
    let label = '生成图Prompt';

    const props = window.currentDramaProps || [];
    const p = props[idx];
    if (p) {
      propName = p.name || `道具${idx + 1}`;
      if (mode === 'turnaround') {
        textToCopy = p.prompt_turnaround_en || p.prompt;
        label = '三视图Turnaround Prompt';
      } else if (mode === 'extra') {
        textToCopy = p.prompt_extra_en || p.prompt;
        label = '专属界面/遥控器 Prompt';
      } else {
        textToCopy = p.prompt_gen_en || p.prompt;
        label = '单品生成图 Prompt';
      }
    }

    if (!textToCopy && btn) {
      const card = btn.closest('.sd-prop-card-item');
      if (card) {
        const promptEl = card.querySelector('.sd-prop-prompt-content');
        if (promptEl) textToCopy = promptEl.textContent.trim();
        const nameEl = card.querySelector('.sd-prop-name-text');
        if (nameEl) propName = nameEl.textContent.trim();
      }
    }

    if (!textToCopy) {
      if (typeof showToast === 'function') showToast('该道具暂无该项提示词', 'warning');
      return;
    }

    window.safeCopyText(textToCopy, btn, `✅ 已复制【${propName}】的【${label}】！`);
  };

  // 全局/容器级事件委托调度，彻底免疫 safeSetHTML/DOMPurify 对内联 onclick 的剥离
  window.initDramaActorsDelegation = function() {
    const subpanel = document.getElementById('short_drama_studio-tab') || document.getElementById('short-drama-studio') || document;
    if (subpanel.__dramaDelegated) return;
    subpanel.__dramaDelegated = true;

    subpanel.addEventListener('click', function(e) {
      const actBtn = e.target.closest('[data-drama-action]');
      if (!actBtn) return;
      const action = actBtn.getAttribute('data-drama-action');

      if (action === 'copy-actor-prompt') {
        const idx = parseInt(actBtn.getAttribute('data-char-idx'), 10);
        const mode = actBtn.getAttribute('data-mode') || 'both';
        window.copyDramaActorPrompt(idx, mode, actBtn);
      } else if (action === 'copy-prop-prompt') {
        const idx = parseInt(actBtn.getAttribute('data-prop-idx'), 10);
        const mode = actBtn.getAttribute('data-mode') || 'gen';
        window.copyDramaPropPrompt(idx, mode, actBtn);
      } else if (action === 'copy-scene-prompt') {
        const idx = parseInt(actBtn.getAttribute('data-scene-idx'), 10);
        const mode = actBtn.getAttribute('data-mode') || 'main';
        window.copyDramaScenePrompt(idx, mode, actBtn);
      } else if (action === 'view-image') {
        const url = actBtn.getAttribute('data-img-url');
        if (url) window.open(url, '_blank');
      } else if (action === 'copy-shot-prompt') {
        const promptElId = actBtn.getAttribute('data-prompt-id');
        const mode = actBtn.getAttribute('data-mode') || 'composite';
        window.copyPureDramaPrompt(actBtn, promptElId, mode);
      } else if (action === 'remove-shot') {
        const shotId = actBtn.getAttribute('data-shot-id');
        if (shotId) window.removeDramaShotCard(shotId);
      } else if (action === 'toggle-shot-char-selector') {
        const shotId = actBtn.getAttribute('data-shot-id');
        if (shotId) window.toggleShotCharSelector(shotId);
      } else if (action === 'trigger-shot-upload') {
        const shotId = actBtn.getAttribute('data-shot-id');
        if (shotId) window.triggerShotUpload(shotId);
      } else if (action === 'flow-generate') {
        const shotId = actBtn.getAttribute('data-shot-id');
        const mode = actBtn.getAttribute('data-flow-mode') || 'image';
        const promptElId = actBtn.getAttribute('data-prompt-id');
        if (shotId) window.triggerFlowGenerate(shotId, mode, promptElId);
      }
    });

    subpanel.addEventListener('change', function(e) {
      const fileInput = e.target.closest('[data-drama-file-action]');
      if (!fileInput) return;
      const fAction = fileInput.getAttribute('data-drama-file-action');
      if (fAction === 'upload-modelsheet') {
        const charName = decodeURIComponent(fileInput.getAttribute('data-char-name') || '');
        window.uploadCharacterModelSheet(fileInput, charName);
      } else if (fAction === 'upload-avatar') {
        const charName = decodeURIComponent(fileInput.getAttribute('data-char-name') || '');
        window.uploadCharacterAvatar(fileInput, charName);
      } else if (fAction === 'upload-prop-image') {
        const propName = decodeURIComponent(fileInput.getAttribute('data-prop-name') || '');
        window.uploadPropImage(fileInput, propName);
      } else if (fAction === 'upload-scene-image') {
        const sceneName = decodeURIComponent(fileInput.getAttribute('data-scene-name') || '');
        const sceneView = fileInput.getAttribute('data-scene-view') || 'main';
        window.uploadSceneImage(fileInput, sceneName, sceneView);
      } else if (fAction === 'upload-shot-asset') {
        const shotId = fileInput.getAttribute('data-shot-id');
        if (shotId) window.uploadShotAsset(fileInput, shotId);
      }
    });
  };

  window.renderDramaActorsGallery = function(characters) {
    window.currentDramaCharacters = characters || [];
    const countBadge = document.getElementById('sd-actors-count-badge');
    if (countBadge) {
      safeSetHTML(countBadge, (characters && characters.length > 0)
        ? `🔒 ${characters.length}位专属角色（完全由剧本自适应驱动）`
        : '🔒 待推演剧本角色');
    }
    const grid = document.getElementById('sd-actors-cards-grid');
    if (!grid) return;
    if (!characters || characters.length === 0) {
      safeSetHTML(grid, '<div style="padding: 20px; text-align: center; color: #64748b; font-size: 12px; background: #f8fafc; border-radius: 8px; border: 1px dashed #cbd5e1; grid-column: 1 / -1;">本剧尚未录入或推演角色定妆档案。可点击右上角【✨ 智能推演本剧角色与道具沙箱】自动生成。</div>');
      return;
    }
    safeSetHTML(grid, characters.map((c, idx) => {
      const initialChar = ((c.name || '角').replace(/^角色\s*\d*[:：]?\s*/, '').trim())[0] || '角';
      const hasAvatar = !!(c.avatar_url && c.avatar_url.trim());
      const hasSheet = !!(c.model_sheet_url && c.model_sheet_url.trim());
      const rawAvatarSrc = hasAvatar ? (c.avatar_thumb_url || c.avatar_url) : (hasSheet ? c.model_sheet_url : '');
      const imgSrc = safeMediaUrl(rawAvatarSrc);
      const sheetSrc = safeMediaUrl(c.model_sheet_url || '');
      const imgPos = hasAvatar ? 'center 22%' : '18% 12%';
      const avatarHtml = imgSrc
        ? `<div style="position: relative; width: 100%; height: 100%; background: #0f172a; color: #38bdf8; font-size: 24px; font-weight: 800; display: flex; align-items: center; justify-content: center; user-select: none;">
             <span style="display:none">${initialChar}</span>
             <img src="${imgSrc}" alt="${c.name}" loading="lazy" decoding="async" style="width: 100%; height: 100%; object-fit: cover; object-position: ${imgPos};" onerror="this.style.display='none';if(this.previousElementSibling)this.previousElementSibling.style.display='inline'" />
           </div>`
        : `<div style="width: 100%; height: 100%; background: #0f172a; color: #38bdf8; font-size: 24px; font-weight: 800; display: flex; align-items: center; justify-content: center; user-select: none;">${initialChar}</div>`;

      const lockBadgeHtml = hasSheet
        ? `<span style="font-size: 11px; background: #f0fdf4; color: #166534; border: 1px solid #bbf7d0; padding: 1px 6px; border-radius: 4px; font-weight: 700; white-space: nowrap;">🔒 三视图已锁模</span>`
        : `<span style="font-size: 11px; background: #fef3c7; color: #92400e; border: 1px solid #fde68a; padding: 1px 6px; border-radius: 4px; font-weight: 700; white-space: nowrap;">⏳ 三视图待锁模</span>`;
      const sheetHtml = hasSheet
        ? `<div style="min-height: 140px; height: 180px; border-radius: 8px; overflow: hidden; border: 1px solid #cbd5e1; background: #0f172a; cursor: pointer; position: relative; display: flex; align-items: center; justify-content: center;" class="sd-actor-action-btn" data-drama-action="view-image" data-img-url="${sheetSrc}">
             <span style="color: #64748b; font-size: 11px;">📐 ${c.name} 三视图母盘</span>
             <img src="${sheetSrc}" alt="${c.name}三视图母盘" loading="lazy" decoding="async" style="position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; object-position: center; background: #0f172a;" onerror="this.style.display='none'" />
             <div style="position: absolute; bottom: 4px; right: 6px; background: rgba(0,0,0,0.7); color: #fff; font-size: 10px; font-weight: 600; padding: 2px 6px; border-radius: 4px; backdrop-filter: blur(2px);">🔍 点击看超清原图</div>
           </div>`
        : `<div style="height: 120px; border-radius: 6px; border: 1.5px dashed #cbd5e1; background: #f8fafc; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #64748b; font-size: 11px; gap: 4px;">
             <span style="font-size: 18px;">📐</span>
             <span style="font-weight: 600;">三视图母盘待锁模</span>
             <span style="font-size: 10px; color: #94a3b8;">(一键复制上方生图词生图后上传)</span>
           </div>`;

      const metaBadges = [];
      if (c.age) metaBadges.push(`<span style="background: #f1f5f9; color: #334155; padding: 1px 6px; border-radius: 3px; font-size: 11px;">${c.age}岁</span>`);
      if (c.gender) metaBadges.push(`<span style="background: #f1f5f9; color: #334155; padding: 1px 6px; border-radius: 3px; font-size: 11px;">${c.gender}</span>`);
      if (c.archetype) metaBadges.push(`<span style="background: #fef3c7; color: #92400e; padding: 1px 6px; border-radius: 3px; font-size: 11px;">${c.archetype}</span>`);

      const cleanPrompt = (c.prompt || '').replace(/^[\(\（\[\【]?\s*Prompt\s*[\)\）\]\】]?\s*[:：]?\s*/i, '').trim();
      const cleanNeg = (c.negative_prompt || '').replace(/^[\(\（\[\【]?\s*(?:Negative\s*Prompt|负向排他词|负向词)\s*[\)\）\]\】]?\s*[:：]?\s*/i, '').trim();

      return `
      <div class="sd-actor-card-item" style="background: #ffffff; border: 1.5px solid #e2e8f0; border-radius: 10px; padding: 16px; box-shadow: 0 2px 8px rgba(0,0,0,0.03); display: flex; flex-direction: column; justify-content: space-between; position: relative;">
        <div>
          <!-- 顶部头像与基础信息 -->
          <div style="display: flex; gap: 14px; align-items: flex-start; margin-bottom: 12px;">
            <div style="width: 68px; height: 68px; border-radius: 10px; overflow: hidden; border: 2px solid #15803d; flex-shrink: 0; background: #0f172a; box-shadow: 0 2px 6px rgba(0,0,0,0.1); position: relative;" title="正脸大头特写（支持上传单独正面肖像照）">
              ${avatarHtml}
              <label style="position: absolute; bottom: 0; left: 0; right: 0; background: rgba(15,23,42,0.82); color: #ffffff; font-size: 9.5px; font-weight: 700; text-align: center; padding: 2px 0; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 2px; backdrop-filter: blur(2px);" title="单独上传/更换高清正脸特写头像">
                <span>📷</span><span>换头像</span>
                <input type="file" accept="image/*" style="display: none;" class="sd-drama-file-input" data-drama-file-action="upload-avatar" data-char-name="${encodeURIComponent(c.name)}">
              </label>
            </div>
            <div style="flex: 1; min-width: 0;">
              <div style="display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 4px;">
                <span class="sd-actor-name-text" style="font-size: 15px; font-weight: 800; color: #0f172a;">${c.name}</span>
                ${lockBadgeHtml}
              </div>
              <div style="font-size: 12px; color: #15803d; font-weight: 700; margin-bottom: 4px;">${c.role || c.title || '核心登场角色'}</div>
              <div style="display: flex; gap: 5px; flex-wrap: wrap; align-items: center;">
                ${metaBadges.length > 0 ? metaBadges.join('') : '<span style="font-size: 11px; color: #94a3b8;">剧本专属角色</span>'}
              </div>
            </div>
          </div>

          <!-- 视觉锚点与服装特征 -->
          <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; font-size: 11.5px; line-height: 1.5;">
            <div style="color: #15803d; font-weight: 700; margin-bottom: 2px;">🎯 核心视觉锚点 (生视频强约束):</div>
            <div style="color: #1e293b;">${c.visual_anchors || c.costume || c.appearance || '暂无详细设定'}</div>
          </div>

          <!-- 固定声纹锚点 (voice_desc) -->
          ${c.voice_desc ? `
          <div style="background: #fefce8; border: 1px solid #fde047; border-radius: 6px; padding: 6px 10px; margin-bottom: 8px; font-size: 11.5px; line-height: 1.45;">
            <span style="color: #854d0e; font-weight: 800;">🎙️ 固定声纹锚点 (全剧一字不改): </span>
            <span style="color: #713f12; font-weight: 600;">${c.voice_desc}</span>
          </div>` : ''}

          <!-- 8图角色身份板提示词 -->
          ${c.identity_board_prompt ? `
          <div style="background: #faf5ff; border: 1px solid #e9d5ff; border-radius: 6px; padding: 7px 10px; margin-bottom: 8px; font-size: 11px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
              <span style="font-weight: 800; color: #6b21a8;">🪪 8图角色身份板 Prompt (1全身+3表情+4角度):</span>
              <button type="button" class="sd-actor-action-btn" data-drama-action="copy-actor-prompt" data-char-idx="${idx}" data-mode="idboard" style="font-size: 10px; font-weight: 700; background: #7c3aed; color: #ffffff; border: none; padding: 2px 7px; border-radius: 4px; cursor: pointer;">📋 复制8图身份板词</button>
            </div>
            <div style="color: #3b0764; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 10.5px; max-height: 48px; overflow-y: auto; background: #fff; padding: 4px 6px; border-radius: 4px; border: 1px solid #f3e8ff; white-space: pre-wrap;">${c.identity_board_prompt}</div>
          </div>` : ''}

          <!-- 生图提示词与一键正反向全套复制 -->
          ${cleanPrompt ? `
          <div style="background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 6px; padding: 8px 10px; margin-bottom: 10px; font-size: 11.5px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; flex-wrap: wrap; gap: 4px;">
              <span style="font-weight: 700; color: #1e40af; font-size: 11.5px;">🌐 三视图生图英文词 (Google Flow/FLUX):</span>
              <div style="display: flex; gap: 4px; align-items: center;">
                <button type="button" class="sd-actor-action-btn" data-drama-action="copy-actor-prompt" data-char-idx="${idx}" data-mode="both" style="font-size: 10.5px; font-weight: 700; background: #2563eb; color: #ffffff; border: none; padding: 3px 8px; border-radius: 4px; cursor: pointer; display: inline-flex; align-items: center; gap: 3px; box-shadow: 0 1px 2px rgba(37,99,235,0.25);" title="一键复制正反向全套提示词（推荐）">📋 复制正反向词</button>
                <button type="button" class="sd-actor-action-btn" data-drama-action="copy-actor-prompt" data-char-idx="${idx}" data-mode="pos" style="font-size: 10px; font-weight: 600; background: #ffffff; color: #1d4ed8; border: 1px solid #bfdbfe; padding: 2px 5px; border-radius: 3px; cursor: pointer;" title="仅复制正向英文生图词">仅正向</button>
                <button type="button" class="sd-actor-action-btn" data-drama-action="copy-actor-prompt" data-char-idx="${idx}" data-mode="neg" style="font-size: 10px; font-weight: 600; background: #ffffff; color: #991b1b; border: 1px solid #fecdd3; padding: 2px 5px; border-radius: 3px; cursor: pointer;" title="仅复制负向排他词">仅负向</button>
              </div>
            </div>
            <div class="sd-actor-prompt-content" style="color: #1e293b; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 11px; max-height: 65px; line-height: 1.45; overflow-y: auto; background: #ffffff; padding: 5px 8px; border-radius: 4px; border: 1px solid #dbeafe; white-space: pre-wrap; word-break: break-word;">${cleanPrompt}</div>
          </div>` : ''}

          ${cleanNeg ? `
          <div style="background: #fff1f2; border: 1px solid #fecdd3; border-radius: 6px; padding: 6px 10px; margin-bottom: 10px; font-size: 11px; color: #9f1239; line-height: 1.4; display: flex; justify-content: space-between; align-items: center; gap: 6px;">
            <div style="flex: 1;"><span style="font-weight: 700;">🚫 负向排他词: </span><span class="sd-actor-neg-content">${cleanNeg}</span></div>
            <button type="button" class="sd-actor-action-btn" data-drama-action="copy-actor-prompt" data-char-idx="${idx}" data-mode="neg" style="font-size: 9.5px; background: #ffe4e6; color: #9f1239; border: 1px solid #f43f5e; padding: 1.5px 6px; border-radius: 3px; cursor: pointer; flex-shrink: 0;" title="复制负向词">📋 复制负向</button>
          </div>` : ''}
        </div>

        <!-- 底部三视图母盘缩略与上传替换 -->
        <div style="border-top: 1px dashed #e2e8f0; padding-top: 10px; margin-top: 6px;">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
            <span style="font-size: 11px; font-weight: 700; color: #475569;">📐 三视图母盘 (支持上传生图产物):</span>
            <label style="font-size: 11px; color: #15803d; font-weight: 700; cursor: pointer; background: #f0fdf4; border: 1px solid #bbf7d0; padding: 2px 8px; border-radius: 4px; display: inline-flex; align-items: center; gap: 3px;">
              <span>📤</span><span>上传三视图</span>
              <input type="file" accept="image/*" style="display: none;" class="sd-drama-file-input" data-drama-file-action="upload-modelsheet" data-char-name="${encodeURIComponent(c.name)}">
            </label>
          </div>
          ${sheetHtml}
        </div>
      </div>
      `;
    }).join(''));

    // 挂载事件委托确保点击即触发
    window.initDramaActorsDelegation();
  };

  window.renderDramaPropsGallery = function(props) {
    window.currentDramaProps = props || [];
    const countBadge = document.getElementById('sd-props-count-badge');
    if (countBadge) {
      safeSetHTML(countBadge, (props && props.length > 0)
        ? `🛡️ ${props.length}件剧本专属道具沙箱（由剧情焦点决定）` 
        : '🛡️ 待提取剧情道具');
    }
    const grid = document.getElementById('sd-props-cards-grid');
    if (!grid) return;
    if (!props || props.length === 0) {
      safeSetHTML(grid, '<div style="padding: 16px; text-align: center; color: #64748b; font-size: 12px; background: #f8fafc; border-radius: 8px; border: 1px dashed #cbd5e1; grid-column: 1 / -1;">暂无专属道具档案。</div>');
      return;
    }
    safeSetHTML(grid, props.map((p, idx) => {
      const propDesc = p.desc || p.description || p.details || '暂无详细描述';
      const cleanPropPrompt = (p.prompt_gen_en || p.prompt || '').replace(/^[\(\（\[\【]?\s*Prompt\s*[\)\）\]\】]?\s*[:：]?\s*/i, '').trim()
        || `Cinematic product close-up, ${p.name}, ${propDesc}, rustic studio lighting, shallow depth of field, 8k resolution, documentary realism.`;
      const cleanTurnaroundPrompt = (p.prompt_turnaround_en || '').trim();
      const cleanExtraPrompt = (p.prompt_extra_en || '').trim();

      const hasImage = !!p.image_url;
      const propImgSrc = safeMediaUrl(p.image_url || '');
      const propImgHtml = hasImage
        ? `<div style="height: 100px; width: 140px; border-radius: 6px; overflow: hidden; border: 1px solid #cbd5e1; background: #0f172a; cursor: pointer; position: relative; display: flex; align-items: center; justify-content: center;" class="sd-prop-action-btn" data-drama-action="view-image" data-img-url="${propImgSrc}">
             <img src="${propImgSrc}" alt="${p.name}" loading="lazy" decoding="async" style="width: 100%; height: 100%; object-fit: contain; object-position: center;" onerror="this.style.display='none'" />
             <div style="position: absolute; bottom: 2px; right: 4px; background: rgba(0,0,0,0.7); color: #fff; font-size: 9px; padding: 1px 4px; border-radius: 3px;">🔍 点击看大图</div>
           </div>`
        : `<span style="font-size: 11px; color: #94a3b8;">参考图待上传 (可选)</span>`;

      return `
      <div class="sd-prop-card-item" style="background: #ffffff; border: 1.5px solid #e2e8f0; border-radius: 10px; padding: 14px; box-shadow: 0 2px 6px rgba(0,0,0,0.02); display: flex; flex-direction: column; justify-content: space-between; overflow: hidden;">
        <div>
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; gap: 8px; flex-wrap: wrap;">
            <span class="sd-prop-name-text" style="font-size: 14.5px; font-weight: 800; color: #0f172a; white-space: nowrap; flex: 1; min-width: 140px; overflow: hidden; text-overflow: ellipsis;" title="${p.name}">${p.name}</span>
            ${p.size_cm ? `<span style="font-size: 10.5px; background: #e0f2fe; color: #0369a1; border: 1px solid #bae6fd; padding: 2px 7px; border-radius: 4px; font-weight: 800; white-space: nowrap;">📏 ${p.size_cm}</span>` : ''}
            <span style="font-size: 11px; background: #fef3c7; color: #92400e; border: 1px solid #fde68a; padding: 2px 8px; border-radius: 4px; font-weight: 700; white-space: nowrap; max-width: 180px; overflow: hidden; text-overflow: ellipsis;">${p.category || '核心道具'}</span>
          </div>
          <div style="font-size: 11.5px; color: #475569; margin-bottom: 8px; line-height: 1.5;">${propDesc}</div>

          <!-- 1. 道具单品生成图提示词 (1:1 锁样子) -->
          <div style="background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; font-size: 11.5px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 5px; flex-wrap: wrap; gap: 4px;">
              <span style="font-size: 11px; font-weight: 700; color: #1e40af; display: flex; align-items: center; gap: 4px;">
                <span>📷</span><span>生成图 Prompt (1:1 锁样子):</span>
              </span>
              <button type="button" class="sd-prop-action-btn" data-drama-action="copy-prop-prompt" data-prop-idx="${idx}" data-mode="gen" style="font-size: 10px; font-weight: 700; background: #2563eb; color: #ffffff; border: none; padding: 2.5px 8px; border-radius: 4px; cursor: pointer; display: inline-flex; align-items: center; gap: 3px;" title="复制单品生成图提示词">📋 复制生成图词</button>
            </div>
            <div class="sd-prop-prompt-content" style="color: #1e293b; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 10.5px; max-height: 56px; line-height: 1.4; overflow-y: auto; background: #ffffff; padding: 4px 6px; border-radius: 4px; border: 1px solid #dbeafe; white-space: pre-wrap; word-break: break-word;">${cleanPropPrompt}</div>
          </div>

          <!-- 2. 道具三视图提示词 (16:9 锁结构) -->
          ${cleanTurnaroundPrompt ? `
          <div style="background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; font-size: 11.5px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 5px; flex-wrap: wrap; gap: 4px;">
              <span style="font-size: 11px; font-weight: 700; color: #166534; display: flex; align-items: center; gap: 4px;">
                <span>📐</span><span>三视图 Prompt (16:9 锁结构):</span>
              </span>
              <button type="button" class="sd-prop-action-btn" data-drama-action="copy-prop-prompt" data-prop-idx="${idx}" data-mode="turnaround" style="font-size: 10px; font-weight: 700; background: #16a34a; color: #ffffff; border: none; padding: 2.5px 8px; border-radius: 4px; cursor: pointer; display: inline-flex; align-items: center; gap: 3px;" title="复制道具三视图提示词">📋 复制三视图词</button>
            </div>
            <div style="color: #1e293b; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 10.5px; max-height: 56px; line-height: 1.4; overflow-y: auto; background: #ffffff; padding: 4px 6px; border-radius: 4px; border: 1px solid #dcfce7; white-space: pre-wrap; word-break: break-word;">${cleanTurnaroundPrompt}</div>
          </div>` : ''}

          <!-- 3. 额外扩展提示词（如手机屏幕界面稿、遥控器三视图） -->
          ${cleanExtraPrompt ? `
          <div style="background: #faf5ff; border: 1px solid #e9d5ff; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; font-size: 11.5px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 5px; flex-wrap: wrap; gap: 4px;">
              <span style="font-size: 11px; font-weight: 700; color: #6b21a8; display: flex; align-items: center; gap: 4px;">
                <span>✨</span><span>附加界面/部件 Prompt:</span>
              </span>
              <button type="button" class="sd-prop-action-btn" data-drama-action="copy-prop-prompt" data-prop-idx="${idx}" data-mode="extra" style="font-size: 10px; font-weight: 700; background: #7e22ce; color: #ffffff; border: none; padding: 2.5px 8px; border-radius: 4px; cursor: pointer; display: inline-flex; align-items: center; gap: 3px;" title="复制附加提示词">📋 复制附加词</button>
            </div>
            <div style="color: #1e293b; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 10.5px; max-height: 48px; line-height: 1.4; overflow-y: auto; background: #ffffff; padding: 4px 6px; border-radius: 4px; border: 1px solid #f3e8ff; white-space: pre-wrap; word-break: break-word;">${cleanExtraPrompt}</div>
          </div>` : ''}
        </div>
        <div style="border-top: 1px dashed #e2e8f0; padding-top: 8px; margin-top: 4px; display: flex; justify-content: space-between; align-items: center;">
          <div style="display: flex; align-items: center; gap: 8px;">
            ${propImgHtml}
          </div>
          <label style="font-size: 11px; color: #15803d; font-weight: 700; cursor: pointer; background: #f0fdf4; border: 1px solid #bbf7d0; padding: 2px 8px; border-radius: 4px; display: inline-flex; align-items: center; gap: 3px;">
            <span>📤</span><span>上传道具图</span>
            <input type="file" accept="image/*" style="display: none;" class="sd-drama-file-input" data-drama-file-action="upload-prop-image" data-prop-name="${encodeURIComponent(p.name)}">
          </label>
        </div>
      </div>
      `;
    }).join(''));

    // 挂载事件委托确保点击即触发
    window.initDramaActorsDelegation();
  };

  window.uploadCharacterModelSheet = async function(input, charName) {
    if (!input || !input.files || input.files.length === 0) return;
    const file = input.files[0];
    const proj = typeof getCurrentProject === 'function' ? getCurrentProject() : (window.currentDramaProject || 'SD01_破局');
    const formData = new FormData();
    formData.append('file', file);
    formData.append('project', proj);
    formData.append('asset_type', 'character_sheet');
    formData.append('character_name', charName || '');

    try {
      const btn = input.parentElement;
      const origText = btn.innerHTML;
      safeSetHTML(btn, '<span>⏳</span><span>上传中...</span>');
      const data = await dramaUploadFootage(formData);
      safeSetHTML(btn, origText);
      if (data && data.success) {
        if (typeof showToast === 'function') {
          showToast(data.message || `角色【${charName}】三视图上传成功！`, 'success');
        } else {
          alert(data.message || `角色【${charName}】三视图上传成功！`);
        }
        if (typeof window.loadDramaAssets === 'function') {
          window.loadDramaAssets();
        }
      } else {
        alert('上传失败: ' + ((data && data.error) || '未知错误'));
      }
    } catch (e) {
      alert('上传异常: ' + e.message);
    }
  };

  window.uploadCharacterAvatar = async function(input, charName) {
    if (!input || !input.files || input.files.length === 0) return;
    const file = input.files[0];
    const proj = typeof getCurrentProject === 'function' ? getCurrentProject() : (window.currentDramaProject || 'SD01_破局');
    const formData = new FormData();
    formData.append('file', file);
    formData.append('project', proj);
    formData.append('asset_type', 'character_avatar');
    formData.append('character_name', charName || '');

    try {
      const label = input.parentElement;
      const origText = label.innerHTML;
      safeSetHTML(label, '<span>⏳</span>');
      const data = await dramaUploadFootage(formData);
      safeSetHTML(label, origText);
      if (data && data.success) {
        if (typeof showToast === 'function') {
          showToast(data.message || `角色【${charName}】头像更新成功！`, 'success');
        } else {
          alert(data.message || `角色【${charName}】头像更新成功！`);
        }
        if (typeof window.loadDramaAssets === 'function') {
          window.loadDramaAssets();
        }
      } else {
        alert('上传失败: ' + ((data && data.error) || '未知错误'));
      }
    } catch (e) {
      alert('上传异常: ' + e.message);
    }
  };

  window.uploadPropImage = async function(input, propName) {
    if (!input || !input.files || input.files.length === 0) return;
    const file = input.files[0];
    const proj = typeof getCurrentProject === 'function' ? getCurrentProject() : (window.currentDramaProject || 'SD01_破局');
    const formData = new FormData();
    formData.append('file', file);
    formData.append('project', proj);
    formData.append('asset_type', 'prop_image');
    formData.append('prop_name', propName || '');
    formData.append('notes', propName || '');

    try {
      const btn = input.parentElement;
      const origText = btn.innerHTML;
      safeSetHTML(btn, '<span>⏳</span><span>上传中...</span>');
      const data = await dramaUploadFootage(formData);
      safeSetHTML(btn, origText);
      if (data && data.success) {
        if (typeof showToast === 'function') {
          showToast(data.message || `道具【${propName}】参考图上传成功！`, 'success');
        } else {
          alert(data.message || `道具【${propName}】参考图上传成功！`);
        }
        if (typeof window.loadDramaAssets === 'function') {
          window.loadDramaAssets();
        }
      } else {
        alert('上传失败: ' + ((data && data.error) || '未知错误'));
      }
    } catch (e) {
      alert('上传异常: ' + e.message);
    }
  };

  window.renderDramaScenesGallery = function(scenes) {
    window.currentDramaScenes = scenes || [];
    const countBadge = document.getElementById('sd-scenes-count-badge');
    if (countBadge) {
      safeSetHTML(countBadge, (scenes && scenes.length > 0)
        ? `🏞️ ${scenes.length}处场景空镜母盘（正反打机位 + 全场光效锁）`
        : '🏞️ 待提取场景空镜');
    }
    const grid = document.getElementById('sd-scenes-cards-grid');
    if (!grid) return;
    if (!scenes || scenes.length === 0) {
      safeSetHTML(grid, '<div style="padding: 16px; text-align: center; color: #64748b; font-size: 12px; background: #f8fafc; border-radius: 8px; border: 1px dashed #cbd5e1; grid-column: 1 / -1;">暂无场景片场空镜档案（点击上方智能推演或保存资产后自动生成正反打空镜设定）。</div>');
      return;
    }
    safeSetHTML(grid, scenes.map((sc, idx) => {
      const hasMain = !!(sc.image_main_url && sc.image_main_url.trim());
      const hasRev = !!(sc.image_reverse_url && sc.image_reverse_url.trim());
      const mainSrc = safeMediaUrl(sc.image_main_url || '');
      const revSrc = safeMediaUrl(sc.image_reverse_url || '');
      const mainImgHtml = hasMain
        ? `<img src="${mainSrc}" alt="${sc.name}-正打" loading="lazy" decoding="async" style="width:100%;height:110px;object-fit:cover;border-radius:6px;border:1px solid #cbd5e1;cursor:pointer;" data-drama-action="view-image" data-img-url="${mainSrc}">`
        : `<div style="height:110px;border-radius:6px;border:1px dashed #cbd5e1;background:#f8fafc;display:flex;align-items:center;justify-content:center;font-size:10.5px;color:#94a3b8;">正打空镜待上传</div>`;
      const revImgHtml = hasRev
        ? `<img src="${revSrc}" alt="${sc.name}-反打" loading="lazy" decoding="async" style="width:100%;height:110px;object-fit:cover;border-radius:6px;border:1px solid #cbd5e1;cursor:pointer;" data-drama-action="view-image" data-img-url="${revSrc}">`
        : `<div style="height:110px;border-radius:6px;border:1px dashed #cbd5e1;background:#f8fafc;display:flex;align-items:center;justify-content:center;font-size:10.5px;color:#94a3b8;">反打空镜待上传</div>`;

      return `
      <div class="sd-scene-card-item" style="background:#ffffff;border:1.5px solid #e2e8f0;border-radius:10px;padding:14px;box-shadow:0 2px 6px rgba(0,0,0,0.02);display:flex;flex-direction:column;justify-content:space-between;overflow:hidden;">
        <div>
          <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:6px;gap:8px;flex-wrap:wrap;">
            <span style="font-size:14.5px;font-weight:800;color:#0f172a;">🏞️ ${sc.name}</span>
            <span style="font-size:11px;background:#fef9c3;color:#854d0e;border:1px solid #fde047;padding:2px 8px;border-radius:4px;font-weight:700;max-width:100%;white-space:normal;word-break:break-word;">☀️ ${sc.lighting_lock || '统一色温光效锁'}</span>
          </div>
          <div style="font-size:11.5px;color:#334155;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:6px 8px;margin-bottom:8px;line-height:1.45;">
            <strong>🧭 空间机位方位锁：</strong>${sc.spatial_layout || sc.desc || '主视角与反打机位保持同一片场陈设与主光方向'}
          </div>
          <div style="background:#eff6ff;border:1px solid #bfdbfe;border-radius:6px;padding:7px 9px;margin-bottom:6px;font-size:11px;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
              <span style="font-weight:700;color:#1e40af;">📷 正打主视角空镜 Prompt (无人物):</span>
              <button type="button" class="sd-scene-action-btn" data-drama-action="copy-scene-prompt" data-scene-idx="${idx}" data-mode="main" style="font-size:10px;font-weight:700;background:#2563eb;color:#fff;border:none;padding:2px 7px;border-radius:4px;cursor:pointer;">📋 复制正打词</button>
            </div>
            <div style="font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:10.5px;max-height:46px;overflow-y:auto;background:#fff;padding:4px 6px;border-radius:4px;border:1px solid #dbeafe;white-space:pre-wrap;">${sc.prompt_main || ''}</div>
          </div>
          <div style="background:#f0fdf4;border:1px solid #bbf7d0;border-radius:6px;padding:7px 9px;margin-bottom:8px;font-size:11px;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
              <span style="font-weight:700;color:#166534;">🔄 180°反打机位空镜 Prompt (无人物):</span>
              <div style="display:flex;gap:4px;">
                <button type="button" class="sd-scene-action-btn" data-drama-action="copy-scene-prompt" data-scene-idx="${idx}" data-mode="reverse" style="font-size:10px;font-weight:700;background:#16a34a;color:#fff;border:none;padding:2px 7px;border-radius:4px;cursor:pointer;">📋 复制反打词</button>
                ${sc.prompt_wide ? `<button type="button" class="sd-scene-action-btn" data-drama-action="copy-scene-prompt" data-scene-idx="${idx}" data-mode="wide" style="font-size:10px;font-weight:700;background:#0284c7;color:#fff;border:none;padding:2px 7px;border-radius:4px;cursor:pointer;">📋 全景词</button>` : ''}
              </div>
            </div>
            <div style="font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:10.5px;max-height:46px;overflow-y:auto;background:#fff;padding:4px 6px;border-radius:4px;border:1px solid #dcfce7;white-space:pre-wrap;">${sc.prompt_reverse || ''}</div>
          </div>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;border-top:1px dashed #e2e8f0;padding-top:8px;">
          <div>
            ${mainImgHtml}
            <label style="margin-top:4px;font-size:10.5px;color:#1d4ed8;font-weight:700;cursor:pointer;background:#eff6ff;border:1px solid #bfdbfe;padding:2px 6px;border-radius:4px;display:flex;align-items:center;justify-content:center;gap:3px;">
              <span>📤</span><span>上传正打空镜</span>
              <input type="file" accept="image/*" style="display:none;" class="sd-drama-file-input" data-drama-file-action="upload-scene-image" data-scene-name="${encodeURIComponent(sc.name)}" data-scene-view="main">
            </label>
          </div>
          <div>
            ${revImgHtml}
            <label style="margin-top:4px;font-size:10.5px;color:#15803d;font-weight:700;cursor:pointer;background:#f0fdf4;border:1px solid #bbf7d0;padding:2px 6px;border-radius:4px;display:flex;align-items:center;justify-content:center;gap:3px;">
              <span>📤</span><span>上传反打空镜</span>
              <input type="file" accept="image/*" style="display:none;" class="sd-drama-file-input" data-drama-file-action="upload-scene-image" data-scene-name="${encodeURIComponent(sc.name)}" data-scene-view="reverse">
            </label>
          </div>
        </div>
      </div>`;
    }).join(''));
    window.initDramaActorsDelegation();
  };

  window.copyDramaScenePrompt = function(idx, mode = 'main', btn = null) {
    const scenes = window.currentDramaScenes || [];
    const sc = scenes[idx];
    if (!sc) return;
    let text = sc.prompt_main || '';
    let label = '正打主视角空镜 Prompt';
    if (mode === 'reverse') {
      text = sc.prompt_reverse || sc.prompt_main || '';
      label = '180°反打机位空镜 Prompt';
    } else if (mode === 'wide') {
      text = sc.prompt_wide || sc.prompt_main || '';
      label = '全景建立空镜 Prompt';
    }
    window.safeCopyText(text, btn, `✅ 已复制场景【${sc.name}】的【${label}】！`);
  };

  window.uploadSceneImage = async function(input, sceneName, sceneView = 'main') {
    if (!input || !input.files || input.files.length === 0) return;
    const file = input.files[0];
    const proj = typeof getCurrentProject === 'function' ? getCurrentProject() : (window.currentDramaProject || 'SD04_灵地');
    const formData = new FormData();
    formData.append('file', file);
    formData.append('project', proj);
    formData.append('asset_type', 'scene_image');
    formData.append('prop_name', sceneName || '');
    formData.append('notes', sceneView || 'main');
    try {
      const label = input.parentElement;
      const origHtml = label.innerHTML;
      safeSetHTML(label, '<span>⏳ 上传中...</span>');
      const data = await dramaUploadFootage(formData);
      safeSetHTML(label, origHtml);
      if (data && data.success) {
        if (typeof showToast === 'function') showToast(data.message || `场景【${sceneName}】空镜上传成功！`, 'success');
        if (typeof window.loadDramaAssets === 'function') window.loadDramaAssets();
      } else {
        alert('上传失败: ' + ((data && data.error) || '未知错误'));
      }
    } catch (e) {
      alert('上传异常: ' + e.message);
    }
  };

  window.loadDramaAssets = async function() {
    const proj = typeof getCurrentProject === 'function' ? getCurrentProject() : (window.currentDramaProject || 'SD01_破局');
    const endpoint = typeof API_ENDPOINT !== 'undefined' ? API_ENDPOINT : (window.API_ENDPOINT || '/api');
    if (!proj) return;
    const projLabel = document.getElementById('sd-assets-project-name');
    if (projLabel) projLabel.innerText = proj;
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({ action: 'short_drama_get_assets', project: proj })
      });
      const data = await res.json();
      if (data.success && data.assets) {
        if (data.assets.assets_text) {
          const textInput = document.getElementById('sd-assets-text-input');
          if (textInput) textInput.value = data.assets.assets_text;
        }
        // 缓存并渲染角色三视图、场景空镜和道具三件套
        window.currentDramaCharacters = data.assets.characters || [];
        window.currentDramaProps = data.assets.props || [];
        window.currentDramaScenes = data.assets.scenes || [];
        window.renderDramaActorsGallery(window.currentDramaCharacters);
        window.renderDramaScenesGallery(window.currentDramaScenes);
        window.renderDramaPropsGallery(window.currentDramaProps);

        // 同步刷新已加载的分镜卡片出场角色标签
        if (typeof window.refreshShotCardsCharacterTags === 'function') {
          window.refreshShotCardsCharacterTags();
        }
      }
    } catch (e) {
      console.warn("加载资产失败:", e);
    }
  };

  window.saveDramaAssets = async function(silent = false) {
    const proj = window.currentDramaProject || (typeof getCurrentProject === 'function' ? getCurrentProject() : 'SD01_破局');
    if (!proj) {
      if (!silent) alert("未选中任何短剧项目，请先新建或选择项目！");
      return;
    }
    const assetsInput = document.getElementById("sd-assets-text-input");
    const assetsText = assetsInput ? assetsInput.value.trim() : "";
    if (!assetsText) {
      if (!silent) alert("角色与道具内容不能为空！");
      return;
    }
    try {
      const data = await dramaApi("short_drama_save_assets", {
        project: proj,
        assets_text: assetsText,
        characters: [],
        props: []
      });
      if (data && data.success) {
        if (!silent) alert("✅ 角色与道具沙箱保存成功！已更新专属画廊与分镜出场角色！");
        if (typeof window.loadDramaAssets === 'function') {
          await window.loadDramaAssets();
        }
      } else {
        if (!silent) alert("保存失败: " + ((data && data.error) || "未知错误"));
      }
    } catch(e) {
      if (!silent) alert("保存请求异常: " + e.message);
    }
  };



  // 取出一镜里的七段式视频提示词（【画风】…【约束】），供导演闸门预审和人工提交 Flow 用
  function extractSevenPart(sec) {
    const start = sec.indexOf('【画风】');
    const cons = sec.indexOf('【约束】', start);
    if (start < 0 || cons < 0) return '';
    const tail = sec.slice(cons);
    const endRel = tail.search(/\n\s*\n|\n\s*(?:#|•|\*\s*\*\*|-\s*\*\*|【?镜号|【景别与运镜】)/);
    const block = sec.slice(start, endRel >= 0 ? cons + endRel : sec.length);
    return block.split('\n').map(l => l.replace(/^[\s>*\-•]+/, '').trim()).filter(Boolean).join('\n');
  }

  // 取出一镜里的 Miller H3 六段式视频提示词（【景别与运镜】…【收尾定格状态】）
  function extractH3SixPart(sec) {
    const start = sec.indexOf('【景别与运镜】');
    const endTag = sec.indexOf('【收尾定格状态】', start);
    if (start < 0 || endTag < 0) return '';
    const tail = sec.slice(endTag);
    const endRel = tail.search(/\n\s*\n|\n\s*(?:#|•|\*\s*\*\*|-\s*\*\*|【?镜号|【中文正向)/);
    const block = sec.slice(start, endRel >= 0 ? endTag + endRel : sec.length);
    return block.split('\n').map(l => l.replace(/^[\s>*\-•]+/, '').trim()).filter(Boolean).join('\n');
  }

  window.parseAndRenderShots = function(rawText) {
    const container = document.getElementById('sd-shots-container');
    if (!container) return;
    
    // 如果没有输入，则不操作
    if (!rawText || !rawText.trim()) return;

    safeSetHTML(container, ''); // 清空旧镜头
    
    // 按照 Markdown 标题或镜号拆分各个分镜 (支持带 # 或不带 #，支持 【镜号 1】、Shot 01、第1镜 等各种格式)
    const sections = rawText.split(/(?=\n\s*(?:#{1,6}\s*)?【?(?:镜号|SHOT|Shot|第)\s*[0-9A-Za-z一二三四五]+(?:镜)?】?)/i);
    let shotIdx = 1;
    const parsedShots = [];

    for (let sec of sections) {
      sec = sec.trim();
      if (!sec) continue;
      
      const firstLine = sec.split('\n')[0];
      if (!firstLine.match(/(?:镜号|SHOT|Shot|第\s*[0-9A-Za-z一二三四五]+\s*镜)/i)) {
        continue;
      }
      
      // 1. 提取标题
      let title = firstLine.replace(/^[#*\-\s\[\]【】]+/g, '').replace(/[【】]/g, '').trim();
      if (!title.startsWith('Shot') && !title.startsWith('镜号')) {
        title = 'Shot 0' + shotIdx + ' ｜ ' + title;
      }

      // 3. 提取视听动作描述
      const descLines = [];
      const lines = sec.split('\n');
      for (let l of lines) {
        if (l.match(/(景别|视线|动作|对峙|阶段|节拍)/) && !l.match(/(声音|对白|台词|旁白|提示词|Prompt)/)) {
          descLines.push(l.replace(/^[#*>\-\s:]+/g, '').replace(/\*\*/g, '').trim());
        }
      }
      const desc = descLines.length > 0 ? descLines.slice(0, 2).join(' ｜ ') : '自适应分镜';
      
      // 4. 声音架构铁律提取：角色对话 (视频大模型直接生成)
      let dialogue = '';
      const diaMatch = sec.match(/(?:角色对话|原生角色对白|对白|台词)[：:\s]+([^\n]+)/i);
      if (diaMatch) {
        dialogue = diaMatch[1].replace(/^[#*>\-\s:]+/g, '').replace(/\*\*/g, '').trim();
      }
      // 彻底剥离动作描写（如（怒拍桌子）、[冷笑]）与环境音效提示（如 怠速柴油引擎震颤、暴雨倾盆）
      if (dialogue) {
        dialogue = dialogue
          .replace(/[（\(\[\{【][^）\)\]\}】]*(?:怒|笑|哭|拍|站|走|坐|叹|哼|吼|指|看|拿|递|掏|摔|砸|咬牙|皱眉|愣|深吸|摇头|点头|挥手|挥拳|冲|退|震颤|引擎|雨声|雷声|风声|脚步)[^）\)\]\}】]*[）\)\]\}】]/g, '')
          .replace(/[（\(\[\{【][^）\)\]\}】]*[）\)\]\}】]/g, '') // 通用括号清理
          .trim();
      }

      // 5. 声音架构铁律提取：主角旁白 (提取视频音色二阶段合成)
      let monologue = '';
      let narrator = '';
      const monoMatch = sec.match(/(?:主角旁白|内心独白|画外旁白|旁白)[：:\s]+([^\n]+)/i);
      if (monoMatch) {
        monologue = monoMatch[1].replace(/^[#*>\-\s:]+/g, '').replace(/\*\*/g, '').trim();
        const nmMatch = monologue.match(/^(?:【?([^\s:：(（【】]+)】?)(?:[（(][^）)]*[)）])?[:：\s]+["“']?(.*?)["”']?$/);
        if (nmMatch) {
          narrator = nmMatch[1].trim();
        }
        monologue = monologue
          .replace(/[（\(\[\{【][^）\)\]\}】]*[）\)\]\}】]/g, '')
          .trim();
      }

      // 2. 提取或自适应计算秒数（遵循 3.2~3.5 字/秒节奏，严禁生硬截断）
      const secMatch = sec.match(/(\d+(?:\.\d+)?)\s*秒/);
      let seconds = "6.0";
      if (secMatch) {
        seconds = secMatch[1];
      } else {
        const totalChars = (dialogue + monologue).replace(/[^一-龥a-zA-Z0-9]/g, '').length;
        if (totalChars > 0) {
          // 按 3.3 字/秒测算最低安全时长，至少 4.0 秒
          seconds = Math.max(4.0, Math.ceil(totalChars / 3.3 * 10) / 10).toFixed(1);
        }
      }

      // 6. 复合提示词三元组提取 (中文正向 + 英文正向 + 负向排他词)
      const promptParts = window.extractPromptParts(sec);
      let enPrompt = promptParts.en;
      let zhPrompt = promptParts.zh;
      let negPrompt = promptParts.neg;

      // 【辉哥亲定铁律】：中文与英文提示词中主角的对话必须双向锁定，绝对不能用英文，负向词封死英文语音！
      if (dialogue) {
        let cleanDia = '';
        const qMatch = dialogue.match(/[“"]([^“”"]+)[”"]/);
        if (qMatch) {
          cleanDia = qMatch[1];
        } else {
          const cMatch = dialogue.match(/[：:]\s*(.+)/);
          cleanDia = cMatch ? cMatch[1].replace(/^[“"'\s]+|[”"'\s]+$/g, '') : dialogue.replace(/^[^（(]+[）)]\s*[：:]?\s*/, '').replace(/^[“"'\s]+|[”"'\s]+$/g, '');
        }
        cleanDia = cleanDia
          .replace(/[（\(\[\{【][^）\)\]\}】]*[）\)\]\}】]/g, '')
          .trim();

        if (cleanDia) {
          // 1. 中文提示词必须显式加上角色中文对话与对口型
          if (zhPrompt && !zhPrompt.includes(cleanDia)) {
            const zhInsertion = `，角色开口说自然中文对白：“${cleanDia}”，原生中文发音清晰，口型严格同步`;
            if (zhPrompt.includes("4k")) {
              zhPrompt = zhPrompt.replace(/，?\s*4k/i, `${zhInsertion}，4k`);
            } else {
              zhPrompt = `${zhPrompt}${zhInsertion}。`;
            }
          }

          // 2. 英文提示词里面主角的对话要用中文写出来，不能用英文，并显式指定原生中文发音
          if (enPrompt && !enPrompt.includes(cleanDia)) {
            const enDiaDirective = `, native Mandarin Chinese speech, character speaks clearly in Chinese aloud saying "${cleanDia}", authentic Chinese pronunciation, accurate Chinese lip-sync, strictly Chinese voice, no English spoken`;
            if (enPrompt.includes("photorealistic")) {
              enPrompt = enPrompt.replace(/,\s*photorealistic/i, `${enDiaDirective}, photorealistic`);
            } else if (enPrompt.includes("8k")) {
              enPrompt = enPrompt.replace(/,\s*8k/i, `${enDiaDirective}, 8k`);
            } else {
              enPrompt = `${enPrompt}${enDiaDirective}`;
            }
          }

          // 3. 负向提示词必须绝对封杀英文语音，防止视频模型调用默认英文解码
          if (negPrompt && !negPrompt.includes("English speech")) {
            negPrompt = negPrompt.replace(/^--no\s*/i, '--no English speech, English voice, English dubbing, ');
          }
        }
      }

      const compositePrompt = `【中文正向提示词】\n${zhPrompt}\n\n【英文正向提示词 (Prompt)】\n${enPrompt}\n\n【负向提示词 (Negative Prompt)】\n${negPrompt}`;

      const stMatch = sec.match(/说话形态[：:\s]*(说|内心独白|画外音)/);
      const speechType = stMatch ? stMatch[1] : ((monologue && monologue !== '无' && (!dialogue || dialogue === '无')) ? '内心独白' : '说');

      const shotObj = {
        id: 'SHOT_' + (shotIdx < 10 ? '0' + shotIdx : '' + shotIdx),
        title: title,
        sec: seconds,
        desc: desc,
        dialogue: dialogue,
        monologue: monologue,
        narrator: narrator,
        speech_type: speechType,
        prompt: compositePrompt,
        prompt7: extractSevenPart(sec),
        prompt_h3: extractH3SixPart(sec),
        board_text: sec.slice(0, 4000)
      };
      parsedShots.push(shotObj);
      window.addDramaShotCard(shotObj);
      shotIdx++;
    }

    if (parsedShots.length === 0) {
      window.addDramaShotCard({
        id: 'SHOT_01',
        title: 'Shot 01 ｜ 自适应全景开场',
        sec: '6.0',
        desc: '环境交代与危机降临',
        prompt: rawText.slice(0, 500)
      });
    }

    // 自动触发持久化保存到本工程
    window.saveCurrentShots(parsedShots);
  };

  window.saveCurrentShots = async function(shotsList) {
    try {
      const proj = typeof getCurrentProject === 'function' ? getCurrentProject() : (window.currentDramaProject || 'SD01_破局');
      const ep = typeof getCurrentEpisode === 'function' ? getCurrentEpisode() : (window.currentDramaEpisode || 'EP01');
      const endpoint = typeof API_ENDPOINT !== 'undefined' ? API_ENDPOINT : (window.API_ENDPOINT || '/api');
      if (!proj) return;
      await fetch(endpoint, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_save_storyboards',
          project: proj,
          episode: ep,
          shots: shotsList || []
        })
      });
    } catch(e) {
      console.warn('Auto save shots failed:', e);
    }
  };

  window.loadDramaStoryboards = async function(proj, episodeOverride) {
    try {
      const currentProj = proj || (typeof getCurrentProject === 'function' ? getCurrentProject() : (window.currentDramaProject || 'SD01_破局'));
      const currentEp = episodeOverride || (typeof getCurrentEpisode === 'function' ? getCurrentEpisode() : (window.currentDramaEpisode || 'EP01'));
      const endpoint = typeof API_ENDPOINT !== 'undefined' ? API_ENDPOINT : (window.API_ENDPOINT || '/api');
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: dramaFetchHeaders(),
        body: JSON.stringify({
          action: 'short_drama_get_storyboards',
          project: currentProj,
          episode: currentEp
        })
      });
      const data = await res.json();
      const container = document.getElementById('sd-shots-container');
      if (data.success && data.shots && data.shots.length > 0) {
        if (container) {
          container.innerHTML = '';
          data.shots.forEach(s => window.addDramaShotCard(s));
          if (typeof updateShotsCountBadge === 'function') updateShotsCountBadge();
        }
      } else if (container) {
        container.innerHTML = `<div style="padding: 28px; text-align: center; color: #64748b; background: #f8fafc; border-radius: 10px; border: 1.5px dashed #cbd5e1; font-size: 13px;">本集 (${currentEp}) 尚未生成分镜卡片，请点击右上角【✨ 大模型自适应规划与生成分镜】。</div>`;
        if (typeof updateShotsCountBadge === 'function') updateShotsCountBadge();
      }
    } catch(e) {
      console.warn('Load storyboards failed:', e);
    }
  };
