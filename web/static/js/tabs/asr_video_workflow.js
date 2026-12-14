// asr_video_workflow.js

async function apiCall(req, msg) {
    if (msg && typeof showToast === 'function') {
        showToast(msg, 'info');
    }
    const { action, ...data } = req;
    return await api(action, data);
}

let currentExposureRecords = [];
let currentAsrJob = null;
let currentStep2Tab = 1;
let currentStep3Tab = 1;
let lastCheckedImageUrls = {};
let lastCheckedVideoUrls = {};
let lastSelectionDetails = {};

// v10.32：ASR job 持久化到 sessionStorage，页签切换/刷新可恢复
const ASR_JOB_STORAGE_KEY = 'asr_video_workflow_currentJob_v1';

function saveCurrentAsrJob() {
  try {
    if (currentAsrJob && currentAsrJob.job_id) {
      sessionStorage.setItem(ASR_JOB_STORAGE_KEY, JSON.stringify(currentAsrJob));
    } else {
      sessionStorage.removeItem(ASR_JOB_STORAGE_KEY);
    }
  } catch (_) {}
}

function restoreCurrentAsrJob() {
  try {
    const raw = sessionStorage.getItem(ASR_JOB_STORAGE_KEY);
    if (raw) {
      const obj = JSON.parse(raw);
      if (obj && obj.job_id) return obj;
    }
  } catch (_) {}
  return null;
}
window.saveCurrentAsrJob = saveCurrentAsrJob;
window.restoreCurrentAsrJob = restoreCurrentAsrJob;

// v10.32：ASR Step 3.5 Vision 帧检 —— 随机抽 6 张 scene_XX_selected.jpg 调 vision 审计
async function asrRunVisionQA() {
  if (!currentAsrJob || !currentAsrJob.job_id) {
    if (typeof showToast === 'function') showToast('尚未生成 ASR 全案，无法进行 Vision 帧检', 'warning');
    return;
  }
  const box = document.getElementById('asrVisionQAResult');
  if (box) {
    box.style.display = 'block';
    safeSetHTML(box, '<span style="color:#94a3b8">⏳ 正在抽样并调用 vision 审计模型...（一般 20-40 秒）</span>');
  }
  const scriptText = (currentAsrJob.videos || []).map(v => v.voiceover_text || '').join(' ').slice(0, 300);
  try {
    const res = await api('asr_pipeline_vision_qa', {
      job_id: currentAsrJob.job_id,
      sample_limit: 6,
      script_text: scriptText,
    });
    if (!res || !res.success) {
      safeSetHTML(box, `<span style="color:#f87171">❌ Vision 帧检失败：${escapeHtml(res && res.error || '未知错误')}</span>`);
      return;
    }
    const eva = res.eval || {};
    const score = eva.score || 0;
    const passed = !!eva.success && score >= 60 && !(eva.issues || []).length;
    const color = passed ? '#34d399' : (score >= 40 ? '#fbbf24' : '#f87171');
    const issues = (eva.issues || []).slice(0, 5).map(x => `• ${escapeHtml(String(x))}`).join('<br>');
    const sampledCount = (eva.sampled_files || []).length;
    if (box) {
      safeSetHTML(box, `
        <div style="display:flex; align-items:center; gap:8px; margin-bottom:6px">
          <span style="font-weight:700; color:${color}">${passed ? '✅ 通过' : (score >= 40 ? '⚠️ 有警告' : '❌ 未通过')}</span>
          <span style="color:var(--dim); font-size:11px">采样 ${sampledCount} 张 · 得分 ${score}</span>
        </div>
        ${eva.reason ? `<div style="font-size:12px; color:var(--dim); margin-bottom:4px">${escapeHtml(String(eva.reason)).slice(0,200)}</div>` : ''}
        ${issues ? `<div style="font-size:11px; color:#fbbf24; line-height:1.6">${issues}</div>` : ''}
      `);
    }
  } catch (e) {
    safeSetHTML(box, `<span style="color:#f87171">Vision 帧检请求异常：${escapeHtml(e.message || String(e))}</span>`);
  }
}
window.asrRunVisionQA = asrRunVisionQA;
// 审证状态：{ [videoId]: {verdict, score, issues, evidence, revised_voiceover} }
let asrVerifyState = {};
// 溯源状态：{ [videoId]: {claims:[...], summary} }
let asrSourcingState = {};

async function initAsrVideoWorkflowTab() {
    console.log("[ASR Video Workflow] init");
    togglePipelineHint();
    // v10.32：从 sessionStorage 恢复上次未跑完的 job（刷新页面/切换页签能续显）
    try {
        const restored = restoreCurrentAsrJob();
        if (restored && restored.job_id) {
            currentAsrJob = restored;
            const statusEl = document.getElementById('asrScriptArea');
            if (statusEl) statusEl.style.display = 'block';
            // 主动拉一次 media 状态，让 Step 3.5 图/视频进度立刻恢复；未到终态则继续自动轮询
            if (typeof checkMediaStatus === 'function') {
                try {
                    const st = await checkMediaStatus(true);
                    const s = String(st || '').toLowerCase();
                    if (s && !['completed', 'complete', 'done', 'success', 'failed', 'error', 'cancelled', 'stopped'].includes(s)) {
                        startAsrMediaPolling();
                    }
                } catch (_) {}
            }
            if (typeof showToast === 'function') {
                showToast(`已恢复上次 ASR 任务：${restored.job_id}`, 'info');
            }
        }
    } catch (e) {
        console.warn('[ASR Video Workflow] 恢复 currentAsrJob 异常', e);
    }
    await loadExposureAsrList();
    refreshEvolutionBadge();
}

function setAsrStep(step) {
    for (let i = 1; i <= 3; i++) {
        const el = document.getElementById(`asrStep${i}`);
        if (!el) continue;
        if (i < step) {
            el.className = 'step completed';
        } else if (i === step) {
            el.className = 'step active';
            el.style.display = 'block';
        } else {
            el.className = 'step locked';
        }
    }
}

async function loadExposureAsrList() {
    try {
        const res = await apiCall({ action: 'list_exposure_status' }, '正在拉取曝光自动化抓取记录...');
        if (!res.success) throw new Error(res.error || '获取失败');
        
        currentExposureRecords = res.data || [];
        // 构建分类筛选器选项
        const cats = new Set();
        currentExposureRecords.forEach(r => {
            if (r.asr_text && r.asr_text.trim().length > 0) {
                const c = r.category_cn || '未分类';
                if (c) cats.add(c);
            }
        });
        const catSel = document.getElementById('asrCategoryFilter');
        safeSetHTML(catSel, '<option value="">全部分类</option>');
        [...cats].sort().forEach(c => {
            const opt = document.createElement('option');
            opt.value = c;
            opt.textContent = c;
            catSel.appendChild(opt);
        });
        renderAsrOptions();
    } catch (e) {
        if (typeof showToast === 'function') {
            showToast('拉取失败: ' + e.message, 'error');
        }
    }
}

function renderAsrOptions() {
    const select = document.getElementById('exposureAsrSelect');
    const catFilter = document.getElementById('asrCategoryFilter').value;
    const platFilter = document.getElementById('asrPlatformFilter').value;
    const oldVal = select.value; // 记住当前选中索引
    
    // 筛选
    let filtered = currentExposureRecords.filter(r => {
        if (!r.asr_text || !r.asr_text.trim()) return false;
        if (catFilter && (r.category_cn || '未分类') !== catFilter) return false;
        if (platFilter && (r.platform || '') !== platFilter) return false;
        return true;
    });
    // 按视频真实发布时间倒序
    filtered.sort((a, b) => (b.publish_ts || b.timestamp || 0) - (a.publish_ts || a.timestamp || 0));
    
    safeSetHTML(select, '<option value="">-- 请选择带ASR的近期记录 --</option>');
    filtered.forEach((r, idx) => {
        const opt = document.createElement('option');
        opt.value = idx;
        const cat = r.category_cn || '未分类';
        const pub = r.publish_text || '-';
        const plat = `[${r.platform || '未知'}]`;
        const title = r.title || '无标题';
        opt.textContent = `${plat} [${cat}] ${pub} ${title} - ${r.asr_text.substring(0, 20)}...`;
        select.appendChild(opt);
    });
    
    // 尝试恢复选中
    if (oldVal !== "") {
        select.value = oldVal;
    }
}

function onSelectExposureAsr() {
    const select = document.getElementById('exposureAsrSelect');
    const idx = select.value;
    if (idx === "") {
        document.getElementById('asrInputText').value = "";
        return;
    }
    // 与 renderAsrOptions 完全一致的筛选+排序，保证索引对齐
    const catFilter = document.getElementById('asrCategoryFilter').value;
    const platFilter = document.getElementById('asrPlatformFilter').value;
    let filtered = currentExposureRecords.filter(r => {
        if (!r.asr_text || !r.asr_text.trim()) return false;
        if (catFilter && (r.category_cn || '未分类') !== catFilter) return false;
        if (platFilter && (r.platform || '') !== platFilter) return false;
        return true;
    });
    filtered.sort((a, b) => (b.publish_ts || b.timestamp || 0) - (a.publish_ts || a.timestamp || 0));
    const r = filtered[parseInt(idx)];
    if (r && r.asr_text) {
        document.getElementById('asrInputText').value = r.asr_text;
    }
}

async function generateAsrScript() {
    const asrText = document.getElementById('asrInputText').value.trim();
    if (!asrText) {
        if (typeof showToast === 'function') showToast('文本不能为空', 'error');
        return;
    }

    // 读视频数量（1-6）
    const countEl = document.getElementById('asrVideoCount');
    const videoCount = countEl ? parseInt(countEl.value, 10) : 3;

    // 🛤️ 读取 Step 1 选定的生成路径（辉哥 2026-07-24：路径必须在生成分镜提示词之前定好）
    let genPath = 'grok_only';
    for (let el of document.getElementsByName('asrGenPath')) {
        if (el.checked) { genPath = el.value; break; }
    }

    // ===== 前置溯源门禁（辉哥 2026-07-20）：先溯源，达标才生成 =====
    // 权威源（豆包搜索）优先 > ASR 博主库。软警告：不达标可强制放行。
    let evidenceBlock = '';
    {
        setAsrStep(2);
        document.getElementById('asrScriptArea').style.display = 'none';
        const loadingEl = document.getElementById('asrGenLoading');
        loadingEl.style.display = 'block';
        safeSetHTML(loadingEl, '🔎 正在对素材做前置溯源（豆包搜索权威源优先，约 15-40 秒）...');
        try {
            const pres = await apiCall({
                action: 'asr_pipeline_presource',
                asr_text: asrText
            }, '前置溯源中：抽取关键论断 → 豆包搜索权威核实...');
            const d = (pres && pres.data) || {};
            evidenceBlock = d.evidence_block || '';
            if (!d.pass) {
                loadingEl.style.display = 'none';
                const msg = `⚠️ 溯源未达标\n\n${d.summary || ''}\n\n` +
                    `权威命中 ${d.high || 0} 条 / 共 ${d.total || 0} 条论断，达标度 ${Math.round((d.score || 0) * 100)}%。\n\n` +
                    `点「确定」= 强制生成（文案缺权威支撑，慎用）\n点「取消」= 返回补充素材（推荐）`;
                if (!await confirm(msg)) {
                    setAsrStep(1);
                    return;
                }
            } else {
                if (typeof showToast === 'function') showToast(`✅ 溯源达标（${d.summary || ''}），开始生成`, 'success');
            }
        } catch (e) {
            // 溯源异常不阻塞（软门禁）
            console.warn('前置溯源异常，放行:', e);
        }
    }

    setAsrStep(2);
    document.getElementById('asrScriptArea').style.display = 'none';
    document.getElementById('asrGenLoading').style.display = 'block';

    try {
        const res = await apiCall({
            action: 'asr_pipeline_generate_prompts',
            asr_text: asrText,
            video_count: videoCount,
            gen_path: genPath,
            evidence_block: evidenceBlock
        }, `正在生成 ${videoCount} 个视频文案（路径 ${genPath === 'grok_only' ? 'A·生图+运镜' : genPath === 'comfy_grok' ? 'B·纯文生视频' : 'C·主播实景口播'}），并在后端完成 3 轮真实性&科学性审证...`);

        if (!res.success) throw new Error(res.error || '生成失败');

        document.getElementById('asrGenLoading').style.display = 'none';
        document.getElementById('asrScriptArea').style.display = 'block';

        currentAsrJob = res.data || {};
        // 记住本次生成路径，Step 3 自动锁定为同一路径，避免二次误选
        currentAsrJob.pipeline_mode = genPath;
        currentStep2Tab = 1;
        try { saveCurrentAsrJob(); } catch (_) {}
        currentStep3Tab = 1;
        lastCheckedImageUrls = {};
        lastCheckedVideoUrls = {};
        lastSelectionDetails = {};

        // 动态渲染视频 tab 按钮
        renderVideoTabs();
        switchStep2Tab(1);
        switchStep3Tab(1);
        // Step 3 路径锁定为 Step 1 所选，视觉高亮同步
        if (typeof onAsrGenPathChange === 'function') { try { onAsrGenPathChange(); } catch (_) {} }

        // 后端已在输出文案前完成内部 3 轮审证闭环；这里直接接管审证结果
        asrVerifyState = {};
        const backendVerifications = Array.isArray(currentAsrJob.verifications) ? currentAsrJob.verifications : [];
        backendVerifications.forEach(r => { asrVerifyState[r.id] = r; });
        asrSourcingState = {};
        renderAsrVerifyCards();
        renderAsrSourcingCards();
        const sVerify = document.getElementById('asrStepVerify');
        if (sVerify) {
            sVerify.className = 'step active';
            sVerify.style.display = 'block';
        }
        const s3Init = document.getElementById('asrStep3');
        const verifySummary = currentAsrJob.verification_summary || {};
        const hasReject = (verifySummary.reject || 0) > 0;
        if (s3Init) {
            s3Init.className = hasReject ? 'step locked' : 'step active';
            if (!hasReject) s3Init.style.display = 'block';
        }
        const srcInit = document.getElementById('asrSourcingArea');
        if (srcInit) srcInit.style.display = hasReject ? 'none' : 'block';
        const sumEl = document.getElementById('asrVerifySummary');
        if (sumEl) {
            const rounds = currentAsrJob.internal_verification_rounds || (currentAsrJob.verification_history || []).length || 0;
            safeSetHTML(sumEl, )
                `✅ 已在生成阶段完成内部审证闭环 ${rounds || 1} 轮 · ` +
                `共 <b>${verifySummary.total || backendVerifications.length || 0}</b> 集 · ` +
                `<span style="color:#22c55e">pass ${verifySummary.pass || 0}</span> · ` +
                `<span style="color:#f59e0b">warn ${verifySummary.warn || 0}</span> · ` +
                `<span style="color:#f87171">reject ${verifySummary.reject || 0}</span>`;
        }
        const loopLog = document.getElementById('asrAutoLoopLog');
        if (loopLog) {
            const hist = currentAsrJob.verification_history || [];
            safeSetHTML(loopLog, hist.length)
                ? hist.map(h => `R${h.round}:P${h.pass}/W${h.warn}/R${h.reject}`).join(' · ')
                : '后端已审证';
        }
        refreshEvolutionBadge();

    } catch (e) {
        document.getElementById('asrGenLoading').style.display = 'none';
        if (typeof showToast === 'function') showToast('文案与分镜生成出错: ' + e.message, 'error');
        setAsrStep(1);
    }
}

// 动态渲染视频 tab 按钮（Step 2 和 Step 3 都用）
function renderVideoTabs() {
    if (!currentAsrJob || !currentAsrJob.videos) return;
    const count = currentAsrJob.videos.length;

    const step2TabsDiv = document.getElementById('asrStep2Tabs');
    if (step2TabsDiv) {
        step2TabsDiv.innerHTML = '';
        for (let i = 1; i <= count; i++) {
            const btn = document.createElement('button');
            btn.className = (i === currentStep2Tab) ? 'btn btn-primary' : 'btn btn-secondary';
            btn.id = `step2TabBtn_${i}`;
            btn.style.cssText = 'flex:1; font-size:12px; padding:6px; min-width:100px';
            btn.textContent = `视频 ${i}`;
            btn.onclick = () => switchStep2Tab(i);
            step2TabsDiv.appendChild(btn);
        }
    }

    const step3TabsDiv = document.getElementById('asrStep3Tabs');
    if (step3TabsDiv) {
        step3TabsDiv.innerHTML = '';
        for (let i = 1; i <= count; i++) {
            const btn = document.createElement('button');
            btn.className = (i === currentStep3Tab) ? 'btn btn-primary' : 'btn btn-secondary';
            btn.id = `step3TabBtn_${i}`;
            btn.style.cssText = 'flex:1; font-size:12px; padding:6px; min-width:100px';
            btn.textContent = `视频 ${i} 预览`;
            btn.onclick = () => switchStep3Tab(i);
            step3TabsDiv.appendChild(btn);
        }
    }
}

// 从 pipe 分隔字符串里拆出各段
function parsePromptString(p) {
    const seg = { comfyPos: '', comfyNeg: '', grokPos: '', grokNeg: '', textVideo: '' };
    if (!p) return seg;
    const parts = p.split('|');
    parts.forEach(part => {
        const trimmed = part.trim();
        if (trimmed.startsWith('Image_Neg:')) {
            seg.comfyNeg = trimmed.replace('Image_Neg:', '').trim();
        } else if (trimmed.startsWith('Image:')) {
            seg.comfyPos = trimmed.replace('Image:', '').trim();
        } else if (trimmed.startsWith('ComfyUI_Neg:')) {
            seg.comfyNeg = trimmed.replace('ComfyUI_Neg:', '').trim();
        } else if (trimmed.startsWith('ComfyUI:')) {
            seg.comfyPos = trimmed.replace('ComfyUI:', '').trim();
        } else if (trimmed.startsWith('Grok_Neg:')) {
            seg.grokNeg = trimmed.replace('Grok_Neg:', '').trim();
        } else if (trimmed.startsWith('Grok_Pos:')) {
            seg.grokPos = trimmed.replace('Grok_Pos:', '').trim();
        } else if (trimmed.startsWith('Grok:')) {
            seg.grokPos = trimmed.replace('Grok:', '').trim();
        } else if (trimmed.startsWith('TextVideo:')) {
            seg.textVideo = trimmed.replace('TextVideo:', '').trim();
        }
    });
    return seg;
}

// 把各段拼回 pipe 字符串（保持下游 API 兼容）；TextVideo 段（B 路径纯文生视频）存在时保留在末尾
function stitchPromptString(seg) {
    const comfyPos = (seg.comfyPos || '').trim();
    const comfyNeg = (seg.comfyNeg || '').trim();
    const grokPos = (seg.grokPos || '').trim();
    const grokNeg = (seg.grokNeg || '').trim();
    const textVideo = (seg.textVideo || '').trim();
    // B 路径纯文生视频：只有 textVideo、没有图片/运镜段时，只输出 TextVideo:（干净，下游按 TextVideo 解析）
    if (textVideo && !comfyPos && !grokPos) {
        return `TextVideo: ${textVideo}`;
    }
    let out = `Image: ${comfyPos} | Image_Neg: ${comfyNeg} | Grok_Pos: ${grokPos} | Grok_Neg: ${grokNeg}`;
    if (textVideo) out += ` | TextVideo: ${textVideo}`;
    return out;
}

function switchStep2Tab(idx) {
    currentStep2Tab = idx;
    // 更新按钮样式
    const count = currentAsrJob && currentAsrJob.videos ? currentAsrJob.videos.length : 3;
    for (let i = 1; i <= count; i++) {
        const btn = document.getElementById(`step2TabBtn_${i}`);
        if (btn) {
            btn.className = (i === idx) ? 'btn btn-primary' : 'btn btn-secondary';
        }
    }

    if (!currentAsrJob || !currentAsrJob.videos || !currentAsrJob.videos[idx - 1]) return;
    const video = currentAsrJob.videos[idx - 1];

    document.getElementById('newVideoTitle').value = video.title || '';
    document.getElementById('newVideoHashtags').value = (video.hashtags || []).map(t => t.startsWith('#') ? t : '#' + t).join(' ') || '';
    document.getElementById('newVoiceoverText').value = video.voiceover_text || '';

    const prompts = video.image_prompts || [];
    const listDiv = document.getElementById('asrPromptsList');
    listDiv.innerHTML = '';
    const genPath = (currentAsrJob.gen_path || currentAsrJob.pipeline_mode || 'grok_only');

    // 🛤️ 路径 B（comfy_grok = Grok 直接文生视频）：每段只显示一个「文生视频提示词」框，不显示图片/运镜/反向
    if (genPath === 'comfy_grok') {
        prompts.forEach((p, pIdx) => {
            const seg = parsePromptString(p);
            const tv = seg.textVideo || seg.comfyPos || p;
            const card = document.createElement('div');
            card.style.cssText = 'background:rgba(0,0,0,0.2); padding:12px; border-radius:8px; border:1px solid var(--border);';
            safeSetHTML(card, `
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px">
                    <div style="color:#22d3ee; font-size:13px; font-weight:600">🎬 视频 ${pIdx + 1} 段 · Grok 直接文生视频提示词</div>
                    <button class="btn btn-primary" onclick="copyFieldById('promptTextVideo_${pIdx}')" style="font-size:10px; padding:2px 8px; height:20px">📋 复制该段提示词</button>
                </div>
                <textarea id="promptTextVideo_${pIdx}" rows="5" style="width:100%; padding:6px; font-size:12px; background:var(--bg); border:1px solid var(--border); border-radius:4px; color:var(--text); resize:vertical" oninput="syncPromptField(${pIdx}, 'textVideo', this.value)">${tv}</textarea>
            `);
            listDiv.appendChild(card);
        });
        return;
    }

    // 🛤️ 路径 A（grok_only = Grok 文生图 → 图生视频）：显示图片正向 + 视频运镜
    prompts.forEach((p, pIdx) => {
        const seg = parsePromptString(p);
        const shotLabel = ['环境全景', '人物中景', '特写', '场景互动'][pIdx] || `分镜 ${pIdx + 1}`;
        const card = document.createElement('div');
        card.style.cssText = 'background:rgba(0,0,0,0.2); padding:12px; border-radius:8px; border:1px solid var(--border);';
        safeSetHTML(card, `
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px">
                <div style="color:var(--accent); font-size:13px; font-weight:600">分镜 ${pIdx + 1} · ${shotLabel}</div>
                <button class="btn btn-secondary" onclick="copyShotAll(${pIdx})" style="font-size:10px; padding:2px 8px; height:20px">📋 复制该分镜全部</button>
            </div>

            <div style="margin-bottom:8px">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:3px">
                    <span style="font-size:11px; color:var(--accent2); font-weight:600">🎨 Grok 生图正向 prompt</span>
                    <button class="btn btn-primary" onclick="copyImageAll(${pIdx})" style="font-size:10px; padding:1px 8px; height:20px" title="正向+反向一起复制">📋 正+反一起复制</button>
                </div>
                <textarea id="promptComfyPos_${pIdx}" rows="3" style="width:100%; padding:6px; font-size:12px; background:var(--bg); border:1px solid var(--border); border-radius:4px; color:var(--text); resize:vertical" oninput="syncPromptField(${pIdx}, 'comfyPos', this.value)">${seg.comfyPos}</textarea>
            </div>

            <div style="margin-bottom:8px">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:3px">
                    <span style="font-size:11px; color:#22c55e; font-weight:600">🎥 图生视频运镜 prompt</span>
                    <button class="btn btn-primary" onclick="copyVideoAll(${pIdx})" style="font-size:10px; padding:1px 8px; height:20px" title="正向+反向一起复制，粘到 Grok/可灵 一次搞定">📋 正+反一起复制</button>
                </div>
                <textarea id="promptGrokPos_${pIdx}" rows="2" style="width:100%; padding:6px; font-size:12px; background:var(--bg); border:1px solid var(--border); border-radius:4px; color:var(--text); resize:vertical" oninput="syncPromptField(${pIdx}, 'grokPos', this.value)">${seg.grokPos}</textarea>
            </div>

            <details style="margin-top:6px">
                <summary style="cursor:pointer; font-size:10px; color:var(--dim)">反向词（负面 prompt · 通用，一般不改；上方按钮已含反向）</summary>
                <div style="margin-top:6px">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:3px">
                        <span style="font-size:10px; color:#fca5a5">🚫 图片反向</span>
                        <button class="btn btn-secondary" onclick="copyPromptSegment(${pIdx}, 'comfyNeg')" style="font-size:10px; padding:1px 6px; height:18px">📋 仅反向</button>
                    </div>
                    <textarea id="promptComfyNeg_${pIdx}" rows="2" style="width:100%; padding:5px; font-size:11px; background:var(--bg); border:1px solid var(--border); border-radius:4px; color:#fca5a5; resize:vertical" oninput="syncPromptField(${pIdx}, 'comfyNeg', this.value)">${seg.comfyNeg}</textarea>
                    <div style="display:flex; justify-content:space-between; align-items:center; margin:6px 0 3px">
                        <span style="font-size:10px; color:#fca5a5">🚫 视频反向</span>
                        <button class="btn btn-secondary" onclick="copyPromptSegment(${pIdx}, 'grokNeg')" style="font-size:10px; padding:1px 6px; height:18px">📋 仅反向</button>
                    </div>
                    <textarea id="promptGrokNeg_${pIdx}" rows="1" style="width:100%; padding:5px; font-size:11px; background:var(--bg); border:1px solid var(--border); border-radius:4px; color:#fca5a5; resize:vertical" oninput="syncPromptField(${pIdx}, 'grokNeg', this.value)">${seg.grokNeg}</textarea>
                </div>
            </details>
        `);
        listDiv.appendChild(card);
    });
}

function switchStep3Tab(idx) {
    currentStep3Tab = idx;
    const count = currentAsrJob && currentAsrJob.videos ? currentAsrJob.videos.length : 3;
    for (let i = 1; i <= count; i++) {
        const btn = document.getElementById(`step3TabBtn_${i}`);
        if (btn) {
            btn.className = (i === idx) ? 'btn btn-primary' : 'btn btn-secondary';
        }
    }
    renderCurrentPreviews();
}

// ============ 手动流：编辑同步 & 一键复制 ============

// 用户改标题/话题/口播时，同步回 currentAsrJob（保存最新值）
function syncCurrentVideoField(field, value) {
    if (!currentAsrJob || !currentAsrJob.videos) return;
    const video = currentAsrJob.videos[currentStep2Tab - 1];
    if (!video) return;
    if (field === 'hashtags_raw') {
        // 拆回数组格式，兼容旧代码
        video.hashtags = value.split(/\s+/).filter(x => x).map(t => t.startsWith('#') ? t : '#' + t);
    } else {
        video[field] = value;
    }
}

// 用户改分镜 prompt 某一段时，同步回 currentAsrJob（重新拼接完整 pipe 字符串）
function syncPromptField(shotIdx, segField, value) {
    if (!currentAsrJob || !currentAsrJob.videos) return;
    const video = currentAsrJob.videos[currentStep2Tab - 1];
    if (!video || !video.image_prompts || !video.image_prompts[shotIdx]) return;
    const seg = parsePromptString(video.image_prompts[shotIdx]);
    seg[segField] = value;
    video.image_prompts[shotIdx] = stitchPromptString(seg);
}

// 复制某个输入框/文本域的内容
function copyFieldById(elemId) {
    const el = document.getElementById(elemId);
    if (!el) return;
    copyToClipboard(el.value || el.innerText || '');
}

// 复制某分镜的某一段
function copyPromptSegment(shotIdx, segField) {
    const idMap = {
        comfyPos: `promptComfyPos_${shotIdx}`,
        comfyNeg: `promptComfyNeg_${shotIdx}`,
        grokPos: `promptGrokPos_${shotIdx}`,
        grokNeg: `promptGrokNeg_${shotIdx}`,
    };
    const el = document.getElementById(idMap[segField]);
    if (!el) return;
    copyToClipboard(el.value || '');
}

// 【图片】正向 + 反向一起复制（粘到 ComfyUI 的 positive/negative 两栏用）
function copyImageAll(shotIdx) {
    const pos = document.getElementById(`promptComfyPos_${shotIdx}`);
    const neg = document.getElementById(`promptComfyNeg_${shotIdx}`);
    const posText = pos ? (pos.value || '').trim() : '';
    const negText = neg ? (neg.value || '').trim() : '';
    const combined = `【正向 Positive】\n${posText}\n\n【反向 Negative】\n${negText}`;
    copyToClipboard(combined);
    if (typeof showToast === 'function') {
        showToast(`已复制图片正+反 (${posText.length}+${negText.length} 字符)`, 'success');
    }
}

// 【视频】正向 + 反向一起复制（粘到 Grok/可灵 的 prompt/negative 两栏用）
function copyVideoAll(shotIdx) {
    const pos = document.getElementById(`promptGrokPos_${shotIdx}`);
    const neg = document.getElementById(`promptGrokNeg_${shotIdx}`);
    const posText = pos ? (pos.value || '').trim() : '';
    const negText = neg ? (neg.value || '').trim() : '';
    const combined = `【正向 Positive】\n${posText}\n\n【反向 Negative】\n${negText}`;
    copyToClipboard(combined);
    if (typeof showToast === 'function') {
        showToast(`已复制视频正+反 (${posText.length}+${negText.length} 字符)`, 'success');
    }
}

// 复制某分镜全部四段（用于粘到需要完整信息的地方）
function copyShotAll(shotIdx) {
    const parts = [];
    const comfyPos = document.getElementById(`promptComfyPos_${shotIdx}`);
    const grokPos = document.getElementById(`promptGrokPos_${shotIdx}`);
    const comfyNeg = document.getElementById(`promptComfyNeg_${shotIdx}`);
    const grokNeg = document.getElementById(`promptGrokNeg_${shotIdx}`);
    if (comfyPos && comfyPos.value.trim()) parts.push(`【图片正向】\n${comfyPos.value.trim()}`);
    if (grokPos && grokPos.value.trim()) parts.push(`【视频运镜】\n${grokPos.value.trim()}`);
    if (comfyNeg && comfyNeg.value.trim()) parts.push(`【图片反向】\n${comfyNeg.value.trim()}`);
    if (grokNeg && grokNeg.value.trim()) parts.push(`【视频反向】\n${grokNeg.value.trim()}`);
    copyToClipboard(parts.join('\n\n'));
}

// 复制当前视频的全部（标题+话题+口播+4 分镜的 8 段 prompt）
function copyCurrentVideoAll() {
    if (!currentAsrJob || !currentAsrJob.videos) return;
    const video = currentAsrJob.videos[currentStep2Tab - 1];
    if (!video) return;

    const lines = [];
    lines.push(`==== 视频 ${currentStep2Tab} ====`);
    lines.push(`【标题】${document.getElementById('newVideoTitle').value || ''}`);
    lines.push(`【话题】${document.getElementById('newVideoHashtags').value || ''}`);
    lines.push(`\n【口播文案】\n${document.getElementById('newVoiceoverText').value || ''}`);

    const shotLabels = ['环境全景', '人物中景', '特写', '场景互动'];
    (video.image_prompts || []).forEach((p, i) => {
        const seg = parsePromptString(p);
        // 读页面上最新的编辑值（可能用户改了但还没触发 sync）
        const cp = document.getElementById(`promptComfyPos_${i}`);
        const gp = document.getElementById(`promptGrokPos_${i}`);
        const comfyPos = cp ? cp.value : seg.comfyPos;
        const grokPos = gp ? gp.value : seg.grokPos;
        lines.push(`\n---- 分镜 ${i + 1} · ${shotLabels[i] || ''} ----`);
        lines.push(`[图片 prompt] ${comfyPos}`);
        lines.push(`[视频 prompt] ${grokPos}`);
    });
    copyToClipboard(lines.join('\n'));
}

async function triggerMediaGeneration() {
    if (!currentAsrJob || !currentAsrJob.videos || currentAsrJob.videos.length === 0) {
        if (typeof showToast === 'function') showToast('没有可用的分镜提示词', 'error');
        return;
    }

    const btn = document.getElementById('btnTriggerMedia');
    if (btn) btn.disabled = true;

    // 读生成路径：grok_only=纯 Grok 两步（文生图→图生视频）；comfy_grok=Grok 直接文生视频
    let pipelineMode = 'grok_only';
    for (let el of document.getElementsByName('pipelineMode')) {
        if (el.checked) { pipelineMode = el.value; break; }
    }
    const comfyMode = 'manual';  // 历史字段占位，B 路径已改 Grok 直接文生视频，后端不再读取

    setAsrStep(3);
    const logDiv = document.getElementById('mediaGenStatusLog');
    const pathLabel = pipelineMode === 'grok_only' ? '路径 A · 纯 Grok 两步（文生图 → 图生视频）'
        : pipelineMode === 'grok_digital_human' ? '路径 C · 主播实景口播（Grok 多图输入）'
        : '路径 B · Grok 直接文生视频（3 段）';
    safeSetHTML(logDiv, `🚀 正在提交生成任务（${pathLabel}）...\n`);

    lastCheckedImageUrls = {};
    lastCheckedVideoUrls = {};
    lastSelectionDetails = {};
    renderCurrentPreviews();

    try {
        const reqData = {
            action: 'asr_pipeline_trigger_media',
            job_id: currentAsrJob.job_id,
            pipeline_mode: pipelineMode,
            comfy_mode: comfyMode
        };
        // 记录本次实际生成路径，供「前往手工出片」按正确段数校验：
        // B(comfy_grok)/C(grok_digital_human) 每条只产 3/1 段，A(grok_only) 产 4 段（4分镜各1视频）。
        currentAsrJob.pipeline_mode = pipelineMode;
        currentAsrJob.videos.forEach(v => {
            reqData[`video_${v.id}_prompts`] = v.image_prompts;
            // C 线路（主播实景口播）：传口播文案 + 实景图 + 选中主播
            if (pipelineMode === 'grok_digital_human') {
                reqData[`video_${v.id}_voiceover`] = v.voiceover_text || '';
                reqData[`video_${v.id}_title`] = v.title || '';
                reqData[`video_${v.id}_scene_images`] = AVATAR_SCENE_IMAGES || [];
                reqData[`video_${v.id}_avatar`] = (document.getElementById('avatarSceneAvatar') || {}).value || '';
            }
        });

        const res = await apiCall(reqData, '正在启动素材生成...');
        if (!res.success) throw new Error(res.error || '提交生成失败');

        safeSetHTML(logDiv, logDiv.innerHTML + (`✅ 任务已提交！Job ID: ${currentAsrJob.job_id}\n`));
        safeSetHTML(logDiv, logDiv.innerHTML + (`执行路径: ${pathLabel}\n`));
        // 启动自动轮询：每 5 秒拉一次生成状态，终态自动停止
        if (typeof startAsrMediaPolling === 'function') startAsrMediaPolling();
        const videoTotal = currentAsrJob.videos.length;
        const sceneTotal = currentAsrJob.videos.reduce((sum, v) => sum + ((v.image_prompts || []).length), 0);
        if (pipelineMode === 'comfy_grok') {
            safeSetHTML(logDiv, logDiv.innerHTML + (`后台依次跑：Grok 直接文生视频，每条视频生成 3 段（共 ${videoTotal} 条 × 3 段素材）。请点"刷新状态"查看进度。\n`));
        } else {
            safeSetHTML(logDiv, logDiv.innerHTML + (`后台依次跑：Grok 文生图 ${sceneTotal} 张分镜图 → Grok 图生视频 ${sceneTotal} 段（共 ${videoTotal} 条成片素材）。请点"刷新状态"查看进度。\n`));
        }
        
    } catch (e) {
        safeSetHTML(logDiv, logDiv.innerHTML + (`❌ 提交失败: ${e.message}\n`));
        if (typeof showToast === 'function') showToast('触发生成失败', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

// Step 1 生成路径切换：高亮卡片 + 同步到 Step 3 的路径单选（保持全流程一致）
function onAsrGenPathChange() {
    let mode = 'grok_only';
    for (let el of document.getElementsByName('asrGenPath')) {
        if (el.checked) { mode = el.value; break; }
    }
    const setCard = (id, selected, color) => {
        const card = document.getElementById(id);
        if (!card) return;
        card.style.borderColor = selected ? color : 'var(--border)';
        card.style.background = selected
            ? (color === '#34d399' ? 'rgba(16,185,129,0.12)' : color === '#a78bfa' ? 'rgba(139,92,246,0.12)' : 'rgba(34,211,238,0.10)')
            : 'rgba(255,255,255,0.025)';
    };
    setCard('genPathCardA', mode === 'grok_only', '#34d399');
    setCard('genPathCardB', mode === 'comfy_grok', '#22d3ee');
    setCard('genPathCardC', mode === 'grok_digital_human', '#a78bfa');
    // 同步 Step 3 素材操作台的路径单选，避免生成用A却在Step3选了B导致错位
    for (let el of document.getElementsByName('pipelineMode')) {
        el.checked = (el.value === mode);
    }
    if (typeof togglePipelineHint === 'function') { try { togglePipelineHint(); } catch (_) {} }
}

function togglePipelineHint() {
    let mode = 'grok_only';
    for (let el of document.getElementsByName('pipelineMode')) {
        if (el.checked) { mode = el.value; break; }
    }
    const row = document.getElementById('comfyModeConfigRow');
    if (row) row.style.display = 'none';  // B 已改为 Grok 直接文生视频，不再需要 ComfyUI 启动配置
    const grokCard = document.getElementById('pipelineGrokCard');
    const comfyCard = document.getElementById('pipelineComfyCard');
    const setCardState = (card, selected, color) => {
        if (!card) return;
        card.style.borderColor = selected ? color : 'var(--border)';
        card.style.background = selected ? (
            color === '#34d399' ? 'rgba(16,185,129,0.12)'
            : color === '#a78bfa' ? 'rgba(139,92,246,0.12)'
            : 'rgba(34,211,238,0.10)') : 'rgba(255,255,255,0.025)';
        card.style.transform = selected ? 'translateY(-1px)' : 'none';
        card.style.boxShadow = selected ? `0 8px 24px ${color}18` : 'none';
    };
    setCardState(grokCard, mode === 'grok_only', '#34d399');
    setCardState(comfyCard, mode === 'comfy_grok', '#22d3ee');
    setCardState(document.getElementById('pipelineDigitalHumanCard'), mode === 'grok_digital_human', '#a78bfa');
    // 只读路径展示条（Step3 不再选路径，只显示 Step1 已选的路径）
    const badge = document.getElementById('asrStep3PathBadge');
    const desc = document.getElementById('asrStep3PathDesc');
    const META = {
        grok_only: { t: 'A · Grok 全自动', d: 'Grok 文生图 → 720P/10秒图生视频。', c: '#6ee7b7', bg: 'rgba(16,185,129,0.14)', bd: 'rgba(52,211,153,0.3)' },
        comfy_grok: { t: 'B · Grok 直接文生视频', d: '跳过生图，Grok 直接用提示词生成 3 段视频。', c: '#67e8f9', bg: 'rgba(34,211,238,0.14)', bd: 'rgba(34,211,238,0.3)' },
        grok_digital_human: { t: 'C · 主播实景口播', d: '上传实景图+主播三视图，Grok 生成主播在真实场地自然口播的视频，自带声音+对齐字幕。', c: '#c4b5fd', bg: 'rgba(139,92,246,0.14)', bd: 'rgba(167,139,250,0.3)' },
    };
    const m = META[mode] || META.grok_only;
    if (badge) { badge.textContent = m.t; badge.style.color = m.c; badge.style.background = m.bg; badge.style.borderColor = m.bd; }
    if (desc) desc.textContent = m.d;
    // C 线路：显示主播实景配置区 + 懒加载主播下拉
    const avatarRow = document.getElementById('avatarSceneConfigRow');
    if (avatarRow) {
        avatarRow.style.display = (mode === 'grok_digital_human') ? 'block' : 'none';
        if (mode === 'grok_digital_human') loadAvatarSceneAvatars();
    }
}

// 已上传的实景图（绝对路径），供 triggerMediaGeneration 使用
let AVATAR_SCENE_IMAGES = [];

async function loadAvatarSceneAvatars() {
    const sel = document.getElementById('avatarSceneAvatar');
    if (!sel || sel.dataset.loaded === '1') return;
    try {
        const res = await api('list_avatars');
        const avatars = (res && res.avatars) || [];
        if (!avatars.length) {
            safeSetHTML(sel, '<option value="">（素材库无主播形象，请先在素材管理上传）</option>');
            return;
        }
        safeSetHTML(sel, avatars.map(a => `<option value="${escapeHtml(a.name)}">${escapeHtml(a.name)}</option>`).join(''));
        sel.dataset.loaded = '1';
    } catch (e) {
        safeSetHTML(sel, '<option value="">加载主播失败</option>');
    }
}

async function onAvatarSceneImagesPicked() {
    const input = document.getElementById('avatarSceneImages');
    const preview = document.getElementById('avatarSceneImagesPreview');
    if (!input || !input.files || !input.files.length) return;
    AVATAR_SCENE_IMAGES = [];
    safeSetHTML(preview, '<span style="font-size:12px; color:var(--dim)">上传中...</span>');
    const uploaded = [];
    for (const file of input.files) {
        try {
            const fd = new FormData();
            fd.append('file', file);
            fd.append('type', 'avatar');  // 实景图按图片存入素材库，返回绝对路径
            const resp = await fetch('/upload_file', { method: 'POST', body: fd });
            const j = await resp.json();
            if (j && j.success && j.path) uploaded.push(j.path);
        } catch (_) {}
    }
    AVATAR_SCENE_IMAGES = uploaded;
    if (preview) {
        safeSetHTML(preview, uploaded.length)
            ? uploaded.map(p => `<span style="font-size:11px; padding:2px 8px; border-radius:10px; background:rgba(139,92,246,0.18); color:#c4b5fd">🏞️ ${escapeHtml(p.split('/').pop())}</span>`).join('')
            : '<span style="font-size:12px; color:#f87171">上传失败，请重试</span>';
    }
    if (typeof showToast === 'function') showToast(`实景图已上传 ${uploaded.length} 张`, uploaded.length ? 'success' : 'error');
}

function toggleComfyModeHint() {
    // 历史遗留函数：ComfyUI 启动方式配置块已移除（B 路径改用 Grok 直接文生视频）。保留空实现防旧调用点报错。
}

// ===== 素材生成进度自动轮询 =====
// 任务运行期间每 5 秒拉一次状态，终态（完成/失败）自动停止，避免手动刷新。
let ASR_MEDIA_POLL_TIMER = null;
let ASR_MEDIA_LAST_STATUS = '';
let ASR_MEDIA_POLL_FAILS = 0;

function startAsrMediaPolling() {
    if (ASR_MEDIA_POLL_TIMER) return;
    ASR_MEDIA_LAST_STATUS = '';
    ASR_MEDIA_POLL_FAILS = 0;
    ASR_MEDIA_POLL_TIMER = window.setInterval(async () => {
        // 页签不可见时跳过本轮，切回后自动恢复
        const rootEl = document.getElementById('asr-video-pipeline');
        const visible = !rootEl || rootEl.offsetParent !== null;
        if (!visible) return;
        const st = await checkMediaStatus();
        if (st === 'error') {
            ASR_MEDIA_POLL_FAILS++;
            if (ASR_MEDIA_POLL_FAILS >= 5) { stopAsrMediaPolling('连续请求失败，已停止自动刷新'); return; }
        } else {
            ASR_MEDIA_POLL_FAILS = 0;
        }
        const s = String(st || '').toLowerCase();
        if (['completed', 'complete', 'done', 'success', 'failed', 'error', 'cancelled', 'stopped'].includes(s)) {
            stopAsrMediaPolling();
        }
    }, 5000);
}

function stopAsrMediaPolling(reason) {
    if (ASR_MEDIA_POLL_TIMER) { window.clearInterval(ASR_MEDIA_POLL_TIMER); ASR_MEDIA_POLL_TIMER = null; }
    if (reason && typeof showToast === 'function') showToast(reason, 'info');
}
window.stopAsrMediaPolling = stopAsrMediaPolling;

async function checkMediaStatus() {
    if (!currentAsrJob || !currentAsrJob.job_id) return null;
    let statusText = null;
    try {
        const res = await apiCall({
            action: 'asr_pipeline_check_media',
            job_id: currentAsrJob.job_id
        });

        const logDiv = document.getElementById('mediaGenStatusLog');
        if (res.success && res.data) {
            statusText = String(res.data.status || '');
            // 仅在状态变化时写日志，防止轮询刷屏
            if (logDiv && statusText && statusText !== ASR_MEDIA_LAST_STATUS) {
                safeSetHTML(logDiv, logDiv.innerHTML + (`[状态更新] ${statusText}\n`));
                logDiv.scrollTop = logDiv.scrollHeight;
                ASR_MEDIA_LAST_STATUS = statusText;
            }

            if (res.data.image_urls) {
                lastCheckedImageUrls = res.data.image_urls;
            }
            if (res.data.video_urls) lastCheckedVideoUrls = res.data.video_urls;
            if (res.data.selection_details) lastSelectionDetails = res.data.selection_details;
            renderCurrentPreviews();
        }
    } catch (e) {
        console.error(e);
        return 'error';
    }
    return statusText;
}

function renderCurrentPreviews() {
    const listDiv = document.getElementById('asrMediaPreviews');
    if (!listDiv) return;
    listDiv.innerHTML = '';
    
    if (!currentAsrJob || !currentAsrJob.videos || !currentAsrJob.videos[currentStep3Tab - 1]) return;
    const video = currentAsrJob.videos[currentStep3Tab - 1];
    const prompts = video.image_prompts || [];
    const imageUrls = lastCheckedImageUrls[`video_${currentStep3Tab}`] || [null, null, null, null];
    const videoUrls = lastCheckedVideoUrls[`video_${currentStep3Tab}`] || [null, null, null, null];
    const selections = lastSelectionDetails[`video_${currentStep3Tab}`] || [null, null, null, null];
    
    prompts.forEach((p, idx) => {
        let comfyPos = "";
        let comfyNeg = "";
        let grokPos = "";
        let grokNeg = "";
        
        const parts = p.split("|");
        parts.forEach(part => {
            if (part.includes("Image_Neg:")) {
                comfyNeg = part.replace("Image_Neg:", "").trim();
            } else if (part.includes("Image:")) {
                comfyPos = part.replace("Image:", "").trim();
            } else if (part.includes("ComfyUI_Neg:")) {
                comfyNeg = part.replace("ComfyUI_Neg:", "").trim();
            } else if (part.includes("ComfyUI:")) {
                comfyPos = part.replace("ComfyUI:", "").trim();
            } else if (part.includes("Grok_Pos:") || part.includes("Grok:")) {
                grokPos = part.replace("Grok_Pos:", "").replace("Grok:", "").trim();
            } else if (part.includes("Grok_Neg:")) {
                grokNeg = part.replace("Grok_Neg:", "").trim();
            }
        });

        const imgUrl = imageUrls[idx] || '';
        const videoUrl = videoUrls[idx] || '';
        const selection = selections[idx] || null;
        const hasImg = !!imgUrl;
        const selectionBadge = selection && selection.selected_candidate
            ? `候选 ${selection.selected_candidate}/4 · ${selection.method === 'vlm_theme_match' ? '主题AI优选' : '本地质量优选'}`
            : 'AI优选图';

        safeSetHTML(listDiv, listDiv.innerHTML + (`
            <div style="display:grid; grid-template-columns: 150px 1fr 110px; gap:15px; background:rgba(255,255,255,0.03); border:1px solid var(--border); border-radius:10px; padding:12px; align-items:center;">
                <!-- Left: exact scene-selected image -->
                <div style="text-align:center">
                    <div style="font-size:12px; color:var(--text); font-weight:700; margin-bottom:6px">分镜 ${idx + 1} · ${selectionBadge}</div>
                    ${hasImg ?
                        `<img src="${imgUrl}" style="width:112px; height:168px; object-fit:cover; border-radius:8px; border:2px solid #34d399; box-shadow:0 8px 22px rgba(16,185,129,.18)" alt="分镜${idx + 1} AI优选图">` :
                        `<div style="width:112px; height:168px; background:rgba(0,0,0,0.3); border:1px solid var(--border); border-radius:8px; display:flex; align-items:center; justify-content:center; color:var(--dim); font-size:24px; margin:0 auto">🎨</div>`
                    }
                    ${!hasImg
                        ? '<div style="font-size:10px; color:var(--warn); margin-top:5px">等待该分镜4选1...</div>'
                        : `<div style="font-size:10px; color:#34d399; margin-top:5px">✓ 已固定绑定分镜 ${idx + 1}</div>`}
                    ${videoUrl
                        ? `<a href="${videoUrl}" target="_blank" style="display:block; font-size:10px; color:#22d3ee; margin-top:4px; text-decoration:none">▶ 对应视频 media_${idx + 1}.mp4 已下载</a>`
                        : '<div style="font-size:10px; color:var(--dim); margin-top:4px">视频待生成</div>'}
                </div>

                <!-- Middle: Video Prompts -->
                <div style="display:flex; flex-direction:column; gap:6px;">
                    <div>
                        <span style="font-size:12px; color:var(--accent2); font-weight:bold; display:block">🎥 正向视频提示词 (Grok_Pos)</span>
                        <div id="grokPosText_${idx}" style="font-size:12px; background:rgba(0,0,0,0.15); padding:6px; border-radius:4px; color:var(--text); max-height:50px; overflow-y:auto; word-break:break-all">${grokPos || '暂无'}</div>
                    </div>
                    <div>
                        <span style="font-size:11px; color:#ef4444; font-weight:bold; display:block">🚫 反向视频提示词 (Grok_Neg)</span>
                        <div id="grokNegText_${idx}" style="font-size:11px; background:rgba(0,0,0,0.15); padding:4px; border-radius:4px; color:#fca5a5; max-height:40px; overflow-y:auto; word-break:break-all">${grokNeg || '暂无'}</div>
                    </div>
                </div>

                <!-- Right: Action Buttons -->
                <div style="display:flex; flex-direction:column; gap:8px; align-items:stretch;">
                    <button class="btn btn-secondary" style="font-size:11px; padding:4px; height:auto;" onclick="copyToClipboard(document.getElementById('grokPosText_${idx}').innerText)">📋 复制正向</button>
                    <button class="btn btn-secondary" style="font-size:11px; padding:4px; height:auto; color:#fca5a5;" onclick="copyToClipboard(document.getElementById('grokNegText_${idx}').innerText)">📋 复制反向</button>
                </div>
            </div>
        `));
    });
}

function copyToClipboard(text) {
    if (!text || text === '暂无') {
        showToast('内容为空，无法复制', 'warning');
        return;
    }
    navigator.clipboard.writeText(text).then(() => {
        showToast('✅ 提示词已复制到剪贴板！', 'success');
    }).catch(err => {
        showToast('复制失败: ' + err, 'error');
    });
}

function openAsrFolder() {
    // 有当前 job → 打 job 目录；没有 → 打通用 output 根目录，永不灰锁
    const path = (currentAsrJob && currentAsrJob.job_id)
        ? `~/csMVP/output/${currentAsrJob.job_id}`
        : `~/csMVP/output`;
    api('open_folder', { path }).then(res => {
        if (res && !res.success) showToast(res.error || '打开失败', 'error');
    });
}

async function exportAsrExcel() {
    if (!currentAsrJob) {
        showToast('没有可导出的数据', 'warning');
        return;
    }
    try {
        const res = await apiCall({
            action: 'asr_pipeline_export_excel',
            job: currentAsrJob
        }, '正在导出 Excel...');
        if (res.success) {
            showToast('📊 导出成功！已保存至 Downloads 文件夹', 'success');
        } else {
            throw new Error(res.error || '导出失败');
        }
    } catch (e) {
        showToast('导出出错: ' + e.message, 'error');
    }
}

async function goToFastMixWithAsrJob() {
    if (!currentAsrJob || !currentAsrJob.videos || !currentAsrJob.job_id) {
        if (typeof showToast === 'function') showToast('尚未生成 ASR 全案，无法带入', 'warning');
        return;
    }

    // 【门禁】必须通过真实性&科学性审证
    const videos = currentAsrJob.videos || [];
    const unverified = videos.filter(v => !asrVerifyState[v.id]);
    const rejected = videos.filter(v => (asrVerifyState[v.id] || {}).verdict === 'reject');
    const warned = videos.filter(v => (asrVerifyState[v.id] || {}).verdict === 'warn');

    if (unverified.length > 0) {
        if (typeof showToast === 'function') {
            showToast(`还有 ${unverified.length} 集未审证，请先点「🧪 一键审证」`, 'error');
        }
        const el = document.getElementById('asrStepVerify');
        if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        return;
    }
    if (rejected.length > 0) {
        if (typeof showToast === 'function') {
            showToast(`有 ${rejected.length} 集被审证拒绝 (reject)，禁止导入。请修改文案后重新审证`, 'error');
        }
        const el = document.getElementById('asrStepVerify');
        if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        return;
    }
    if (warned.length > 0) {
        const ok = await window.confirm(`有 ${warned.length} 集为 warn（建议人工确认），仍然导入混剪？`);
        if (!ok) return;
    }

    // 按实际生成路径决定每集应产出的视频段数：
    //   B(comfy_grok)=前 3 段文生视频；C(grok_digital_human)=1 段口播；A(grok_only)=4 分镜各 1 段。
    // 兜底：路径未知（页面刷新后恢复的旧 job 无 pipeline_mode）时，以磁盘实际产出的视频段数为准，
    // 只要该集至少有 1 段有效视频且不缺段（连续从 media_1 起）即放行，避免误判"素材不够"。
    const _asrExpectedSegments = (v, index) => {
        const promptsLen = Array.isArray(v.image_prompts) ? v.image_prompts.length : 4;
        const mode = currentAsrJob.pipeline_mode;
        if (mode === 'comfy_grok') return Math.max(1, Math.min(promptsLen, 3));
        if (mode === 'grok_digital_human') return 1;
        if (mode === 'grok_only') return Math.max(1, promptsLen);
        // 路径未知：以实际已生成的视频段数为期望（至少 1 段）
        const urls = lastCheckedVideoUrls[`video_${index + 1}`] || [];
        const produced = urls.filter(Boolean).length;
        return produced > 0 ? produced : Math.max(1, promptsLen);
    };

    // 每一集必须先完成全部分镜视频，再把「集 -> 分镜槽 -> 本地视频」固化后交给混剪。
    // 混剪后端会再次核验路径必须位于本 job 对应 video_N 目录，防止跨集串料。
    const incompleteEpisodes = videos.map((v, index) => {
        const sceneCount = _asrExpectedSegments(v, index);
        const urls = lastCheckedVideoUrls[`video_${index + 1}`] || [];
        return urls.filter(Boolean).length >= sceneCount ? null : `第${index + 1}集(${urls.filter(Boolean).length}/${sceneCount})`;
    }).filter(Boolean);
    if (incompleteEpisodes.length) {
        if (typeof showToast === 'function') {
            showToast(`视频素材尚未全部生成：${incompleteEpisodes.join('、')}，禁止进入混剪`, 'error');
        }
        return;
    }

    const rows = currentAsrJob.videos.map((v, index) => {
        const tags = Array.isArray(v.hashtags)
            ? v.hashtags.map(t => t.startsWith('#') ? t : '#' + t).join(' ')
            : (v.hashtags || '');
        const episodeIndex = index + 1;
        const sceneCount = _asrExpectedSegments(v, index);
        const materialPaths = Array.from(
            { length: sceneCount },
            (_, slotIndex) => `~/csMVP/output/${currentAsrJob.job_id}/video_${episodeIndex}/media_${slotIndex + 1}.mp4`,
        );
        return {
            title: v.title || '',
            copywriting: v.voiceover_text || '',
            topic: tags || '',
            material_tag: '',
            raw: {
                source_job_id: currentAsrJob.job_id,
                source_video_index: episodeIndex,
                source_bundle_id: `${currentAsrJob.job_id}:video_${episodeIndex}`,
                material_source: 'asr_grok_scene_bound',
                material_align: 'sentence_slot',
                path_lane: 'ai',
                material_paths: materialPaths,
                material_slots: materialPaths.map((path, slotIndex) => ({
                    slot_index: slotIndex,
                    media_index: slotIndex + 1,
                    path,
                    anchor: `分镜${slotIndex + 1}`,
                })),
            },
        };
    });

    // 切到"AI 极速混剪"主页签（尝试多种入口，兼容不同分组）
    try {
        if (typeof goMatrixSub === 'function') {
            await goMatrixSub('ai-fast-mix');
        } else if (typeof switchTab === 'function') {
            await switchTab('ai-fast-mix');
        } else if (typeof switchSubTab === 'function') {
            await switchSubTab('content-acquisition', 'ai-fast-mix');
        }
        if (typeof window.loadSingleTabHtml === 'function') {
            try { await window.loadSingleTabHtml('ai-fast-mix'); } catch (e) { console.warn('loadSingleTabHtml 失败', e); }
        }
    } catch (e) {
        console.warn('切换到混剪页签失败:', e);
    }

    // 等待混剪 JS 就绪（懒加载 tab 首次要几秒）
    const ready = await new Promise(resolve => {
        const start = Date.now();
        const tick = () => {
            if (typeof window.fastMixAddRow === 'function' && typeof window.fastMixRenderRows === 'function') {
                return resolve(true);
            }
            if (Date.now() - start >= 20000) return resolve(false);
            setTimeout(tick, 150);
        };
        tick();
    });

    if (!ready) {
        if (typeof showToast === 'function') showToast('混剪页尚未加载完成，请手动点开该页签后重试', 'error');
        return;
    }

    // 直接替换整表，避免混剪页空表自动补一行占位导致第一行空白。
    if (typeof window.fastMixReplaceRows === 'function') {
        window.fastMixReplaceRows(rows);
    } else {
        rows.forEach(r => window.fastMixAddRow(r));
    }

    // 目录仅用于界面展示；实际选材由每行 raw.material_slots 严格锁定。
    const matDir = `~/csMVP/output/${currentAsrJob.job_id}`;
    const matDirInput = document.getElementById('fastMixMaterialDir');
    if (matDirInput) {
        matDirInput.value = matDir;
        // 触发一次 input 事件让下游扫描逻辑感知（如有）
        matDirInput.dispatchEvent(new Event('input', { bubbles: true }));
        matDirInput.dispatchEvent(new Event('change', { bubbles: true }));
    }

    // 切到"文案与素材配置"字页签
    if (typeof window.switchFastMixSubTab === 'function') {
        window.switchFastMixSubTab('content');
    }
    setTimeout(() => {
        const anchor = document.getElementById('fastMixRows');
        if (anchor && anchor.scrollIntoView) anchor.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 200);

    if (typeof showToast === 'function') {
        showToast(`✅ 已严格绑定 ${rows.length} 集标题、文案与各自分镜视频`, 'success');
    }
}

// ============ 真实性 & 科学性审证（含自动闭环） ============

async function verifyAsrScripts(_isInternalLoop) {
    if (!currentAsrJob || !Array.isArray(currentAsrJob.videos) || !currentAsrJob.videos.length) {
        if (typeof showToast === 'function') showToast('还没有可审证的口播文案', 'warning');
        return;
    }
    const btn = document.getElementById('btnVerifyAsr');
    if (btn && !_isInternalLoop) { btn.disabled = true; btn.textContent = '🔄 审证中...'; }
    const sumEl = document.getElementById('asrVerifySummary');
    safeSetHTML(sumEl, '⏳ 正在稽核每集口播（真实性 / 科学性 / 合规）...');

    let summary = { total: 0, pass: 0, warn: 0, reject: 0 };
    try {
        const payload = currentAsrJob.videos.map(v => ({
            id: v.id,
            title: v.title || '',
            voiceover_text: v.voiceover_text || '',
            hashtags: v.hashtags || [],
        }));
        const res = await apiCall({ action: 'asr_pipeline_verify', videos: payload }, null);
        if (!res.success) throw new Error(res.error || '审证失败');

        const list = (res.data && res.data.verifications) || [];
        asrVerifyState = {};
        list.forEach(r => { asrVerifyState[r.id] = r; });

        summary = res.data.summary || {};
        if (sumEl) {
            safeSetHTML(sumEl, )
                `共 <b>${summary.total || 0}</b> 集 · ` +
                `<span style="color:#22c55e">pass ${summary.pass || 0}</span> · ` +
                `<span style="color:#f59e0b">warn ${summary.warn || 0}</span> · ` +
                `<span style="color:#f87171">reject ${summary.reject || 0}</span>`;
        }
        renderAsrVerifyCards();
        refreshEvolutionBadge();

        // Step3 解锁条件：无 reject
        const s3 = document.getElementById('asrStep3');
        const srcArea = document.getElementById('asrSourcingArea');
        if (s3) {
            if ((summary.reject || 0) === 0) {
                s3.className = 'step active';
                s3.style.display = 'block';
                if (srcArea) srcArea.style.display = 'block';
                if (!_isInternalLoop && typeof showToast === 'function') {
                    showToast('✅ 审证通过，Step 3 已解锁；可点「🔎 一键溯源」拉取来源与依据', 'success');
                }
            } else {
                s3.className = 'step locked';
                if (srcArea) srcArea.style.display = 'none';
                asrSourcingState = {};
                renderAsrSourcingCards();
                if (!_isInternalLoop && typeof showToast === 'function') {
                    showToast(`⛔ 有 ${summary.reject} 集被拒绝`, 'error');
                }
            }
        }
    } catch (e) {
        if (typeof showToast === 'function') showToast('审证出错: ' + e.message, 'error');
        safeSetHTML(sumEl, '<span style="color:#f87171">审证失败：' + e.message + '</span>');
        if (btn) { btn.disabled = false; btn.textContent = '🧪 一键审证'; }
        return;
    }

    // 【自动闭环】若开启且仍有 reject，自动采纳修订版并重审
    const autoOn = document.getElementById('asrAutoLoopEnabled');
    const maxRoundsEl = document.getElementById('asrAutoLoopMaxRounds');
    const logEl = document.getElementById('asrAutoLoopLog');
    const isAutoLoopEntry = !_isInternalLoop && autoOn && autoOn.checked;

    if (isAutoLoopEntry && (summary.reject || 0) > 0) {
        const maxRounds = Math.max(1, Math.min(6, parseInt(maxRoundsEl && maxRoundsEl.value || '3', 10)));
        await runAutoLoop(maxRounds, logEl);
        if (btn) { btn.disabled = false; btn.textContent = '🧪 一键审证'; }
        return;
    }

    if (btn) { btn.disabled = false; btn.textContent = '🧪 一键审证'; }
}

async function runAutoLoop(maxRounds, logEl) {
    for (let round = 1; round <= maxRounds; round++) {
        // 找到所有 reject 且有 revised_voiceover 的集
        const rejects = (currentAsrJob.videos || []).filter(v => {
            const r = asrVerifyState[v.id];
            return r && r.verdict === 'reject' && r.revised_voiceover && r.revised_voiceover !== v.voiceover_text;
        });
        if (!rejects.length) {
            safeSetHTML(logEl, `🔁 闭环第 ${round-1}/${maxRounds} 轮结束 · 无可修复项`);
            break;
        }

        safeSetHTML(logEl, `🔁 闭环第 ${round}/${maxRounds} 轮 · 自动采纳 ${rejects.length} 集修订版...`);

        // 静默采纳修订（不清整个 sourcing state，简单直接覆盖 voiceover_text）
        rejects.forEach(v => {
            const r = asrVerifyState[v.id];
            v.voiceover_text = r.revised_voiceover;
            // 若当前 Step2 编辑的是这一集，同步 UI
            if (currentStep2Tab === v.id) {
                const ta = document.getElementById('newVoiceoverText');
                if (ta) ta.value = r.revised_voiceover;
            }
        });

        // 采纳后重审
        safeSetHTML(logEl, `🔁 闭环第 ${round}/${maxRounds} 轮 · 重新审证中...`);
        await verifyAsrScripts(true);   // 递归入内部循环模式，不再触发外层自动逻辑

        // 检查是否已经全部无 reject
        const stillRejected = (currentAsrJob.videos || []).filter(v => {
            const r = asrVerifyState[v.id];
            return r && r.verdict === 'reject';
        });
        if (!stillRejected.length) {
            safeSetHTML(logEl, `✅ 闭环第 ${round}/${maxRounds} 轮成功 · 全部通过`);
            if (typeof showToast === 'function') showToast(`✅ 自动闭环 ${round} 轮后全部通过`, 'success');
            return;
        }

        // 判断修订版是否卡在原地（LLM 给的修订版没修好）
        const noProgress = stillRejected.every(v => {
            const r = asrVerifyState[v.id];
            return !r.revised_voiceover || r.revised_voiceover === v.voiceover_text;
        });
        if (noProgress) {
            safeSetHTML(logEl, `⏹ 闭环第 ${round}/${maxRounds} 轮 · 修订版无进展，停止自动循环`);
            break;
        }
    }

    // 最终仍有 reject
    const finalRejects = (currentAsrJob.videos || []).filter(v => {
        const r = asrVerifyState[v.id];
        return r && r.verdict === 'reject';
    });
    if (finalRejects.length && typeof showToast === 'function') {
        showToast(`⚠️ 自动闭环达上限，仍有 ${finalRejects.length} 集需人工介入`, 'warning');
        safeSetHTML(logEl, logEl.innerHTML + (` · ⚠️ ${finalRejects.length} 集需人工介入`));
    }
}


function renderAsrVerifyCards() {
    const wrap = document.getElementById('asrVerifyCards');
    if (!wrap) return;
    wrap.innerHTML = '';
    if (!currentAsrJob || !Array.isArray(currentAsrJob.videos)) return;

    currentAsrJob.videos.forEach(v => {
        const r = asrVerifyState[v.id];
        const card = document.createElement('div');
        card.style.cssText = 'background:rgba(0,0,0,0.2); padding:12px; border-radius:8px; border:1px solid var(--border)';

        if (!r) {
            safeSetHTML(card, `
                <div style="display:flex; justify-content:space-between; align-items:center">
                    <div><b>视频 ${v.id}</b> · ${escapeHtml(v.title || '')}</div>
                    <span style="color:var(--dim); font-size:12px">⏸ 未审证</span>
                </div>`);
            wrap.appendChild(card);
            return;
        }

        const badge = {
            pass:   ['#22c55e', '✅ pass'],
            warn:   ['#f59e0b', '⚠️ warn'],
            reject: ['#f87171', '⛔ reject'],
        }[r.verdict] || ['#94a3b8', r.verdict];

        const issuesHtml = (r.issues || []).length
            ? '<ul style="margin:6px 0 0 18px; padding:0; color:#fca5a5; font-size:12px">' +
              r.issues.map(i => `<li>${escapeHtml(i)}</li>`).join('') + '</ul>'
            : '<div style="color:var(--dim); font-size:12px; margin-top:4px">无问题</div>';

        const revisedDiff = (r.revised_voiceover && r.revised_voiceover !== (v.voiceover_text || ''))
            ? `<div style="margin-top:8px">
                    <div style="font-size:11px; color:var(--accent2); margin-bottom:3px">🛠 AI 修订版口播</div>
                    <textarea readonly rows="3" style="width:100%; padding:6px; font-size:12px; background:var(--bg); border:1px solid var(--border); border-radius:4px; color:var(--text)">${escapeHtml(r.revised_voiceover)}</textarea>
                    <button class="btn btn-primary" onclick="adoptAsrRevision(${v.id})" style="margin-top:6px; font-size:11px; padding:3px 10px; height:24px">📥 采用修订版覆盖到 Step 2</button>
               </div>`
            : '<div style="margin-top:6px; color:var(--dim); font-size:11px">✓ 无需修订</div>';

        safeSetHTML(card, `
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px">
                <div><b>视频 ${v.id}</b> · ${escapeHtml(v.title || '')}</div>
                <span style="color:${badge[0]}; font-weight:600">${badge[1]} · ${r.score}/100</span>
            </div>
            <div style="font-size:12px; color:var(--dim)">${escapeHtml(r.evidence || '')}</div>
            ${issuesHtml}
            ${revisedDiff}
        `);
        wrap.appendChild(card);
    });
}

function adoptAsrRevision(videoId) {
    if (!currentAsrJob || !Array.isArray(currentAsrJob.videos)) return;
    const v = currentAsrJob.videos.find(x => x.id === videoId);
    const r = asrVerifyState[videoId];
    if (!v || !r || !r.revised_voiceover) return;
    v.voiceover_text = r.revised_voiceover;
    // 若当前 Step2 就在这一集，把编辑框也刷新
    if (currentStep2Tab === videoId) {
        const ta = document.getElementById('newVoiceoverText');
        if (ta) ta.value = r.revised_voiceover;
    }
    if (typeof showToast === 'function') {
        showToast(`✅ 视频${videoId} 已采用修订版，请重新审证以刷新判定`, 'success');
    }
    // 采用后标记为需要重审
    delete asrVerifyState[videoId];
    delete asrSourcingState[videoId];
    renderAsrVerifyCards();
    renderAsrSourcingCards();
    const s3 = document.getElementById('asrStep3');
    if (s3) s3.className = 'step locked';
    const srcArea = document.getElementById('asrSourcingArea');
    if (srcArea) srcArea.style.display = 'none';
}

// ============ 溯源检索（审证通过后） ============

async function sourcingAsrScripts() {
    if (!currentAsrJob || !Array.isArray(currentAsrJob.videos)) {
        if (typeof showToast === 'function') showToast('还没有可溯源的口播', 'warning');
        return;
    }
    // 只对审证通过 (pass/warn) 的集做溯源
    const targets = currentAsrJob.videos.filter(v => {
        const r = asrVerifyState[v.id];
        return r && (r.verdict === 'pass' || r.verdict === 'warn');
    });
    if (!targets.length) {
        if (typeof showToast === 'function') showToast('请先完成审证（reject 不参与溯源）', 'warning');
        return;
    }

    const btn = document.getElementById('btnSourcingAsr');
    const sumEl = document.getElementById('asrSourcingSummary');
    if (btn) { btn.disabled = true; btn.textContent = '🔄 溯源中...'; }

    // v10.11.1 —— 改为逐集调用，避免单次 payload 过大导致 fetch 超时/连接中断
    const total = targets.length;
    const gathered = [];
    let failed = 0;
    let failMsg = '';
    for (let i = 0; i < total; i++) {
        const v = targets[i];
        if (sumEl) {
            safeSetHTML(sumEl, `⏳ 溯源中 ${i + 1}/${total}：<span style="color:#a3b5d0">${(v.title || v.id || '').slice(0, 40)}</span>（本地农业库 + 权威联网双源检索，约 10-25 秒/集）`);
        }
        if (btn) btn.textContent = `🔄 ${i + 1}/${total}`;
        try {
            const res = await apiCall({
                action: 'asr_pipeline_sourcing',
                videos: [{ id: v.id, title: v.title || '', voiceover_text: v.voiceover_text || '' }],
            }, null);
            if (!res.success) throw new Error(res.error || '溯源失败');
            const list = (res.data && res.data.sourcings) || [];
            list.forEach(r => { asrSourcingState[r.id] = r; gathered.push(r); });
            // 增量刷新卡片，让辉哥即时看到已完成的
            renderAsrSourcingCards();
        } catch (e) {
            failed++;
            failMsg = e && e.message ? e.message : String(e);
            console.error('[sourcing] 单集失败', v.id, e);
        }
    }

    // 汇总
    const totalClaims = gathered.reduce((s, r) => s + (r.claims || []).length, 0);
    const hi = gathered.reduce((s, r) => s + (r.claims || []).filter(c => c.confidence === 'high').length, 0);
    const me = gathered.reduce((s, r) => s + (r.claims || []).filter(c => c.confidence === 'medium').length, 0);
    const lo = gathered.reduce((s, r) => s + (r.claims || []).filter(c => c.confidence === 'low').length, 0);
    if (sumEl) {
        let html =
            `本次溯源 <b>${gathered.length}/${total}</b> 集 / <b>${totalClaims}</b> 条论断 · ` +
            `<span style="color:#22c55e">高置信 ${hi}</span> · ` +
            `<span style="color:#f59e0b">中 ${me}</span> · ` +
            `<span style="color:#f87171">低/无源 ${lo}</span>` +
            (lo > 0 ? ' <span style="color:#f87171">← 建议人工复核或删除该论断</span>' : '');
        if (failed > 0) {
            html += ` <span style="color:#f87171">· 有 ${failed} 集失败（${failMsg}），可再点一次「🔎 一键溯源」重试失败集</span>`;
        }
        safeSetHTML(sumEl, html);
    }
    renderAsrSourcingCards();
    if (typeof showToast === 'function') {
        if (failed === 0) showToast('✅ 溯源完成，查看每集的来源与依据', 'success');
        else showToast(`⚠️ 溯源完成：${gathered.length} 成功 / ${failed} 失败`, 'warning');
    }
    if (btn) { btn.disabled = false; btn.textContent = '🔎 一键溯源'; }
}

// ============ 🧠 自主进化 · 学习闭环 ============

async function refreshEvolutionBadge() {
    try {
        const res = await api('asr_learning_status', {});
        if (!res || !res.success) return;
        const d = res.data || {};
        const rEl = document.getElementById('evoRejects');
        const pEl = document.getElementById('evoPasses');
        const hEl = document.getElementById('evoLessonsHint');
        if (rEl) rEl.textContent = d.total_rejects || 0;
        if (pEl) pEl.textContent = d.total_passes || 0;
        if (hEl) {
            if (d.has_lessons) {
                const ago = d.last_lessons_at
                    ? Math.floor((Date.now()/1000 - d.last_lessons_at) / 3600) + 'h 前'
                    : '';
                safeSetHTML(hEl, `<span style="color:#a855f7">✓ 已积累避雷通则</span> · <span style="color:var(--dim)">更新 ${ago}</span> · 距下次自动重炼还差 <b>${Math.max(0, (d.lessons_trigger_every||5) - (d.rejects_since_lessons||0))}</b> 条 reject`);
            } else {
                safeSetHTML(hEl, `<span style="color:var(--dim)">未积累避雷通则（累积 ${d.rejects_since_lessons||0}/${d.lessons_trigger_every||5} 条 reject 后自动生成）</span>`);
            }
        }
    } catch (e) { /* 静默 */ }
}

async function showEvolutionLessons() {
    try {
        const res = await api('asr_learning_status', {});
        if (!res || !res.success) throw new Error(res && res.error || '');
        const d = res.data || {};
        if (!d.has_lessons) {
            if (typeof showToast === 'function') showToast('暂无避雷通则。累积 5 条 reject 或点「🔄 立即重炼」', 'warning');
            return;
        }
        const w = window.open('', '_blank', 'width=680,height=760,scrollbars=yes');
        if (w) {
            const html = `<html><head><title>ASR 避雷通则</title>
                <style>body{font-family:-apple-system,PingFang SC,sans-serif; padding:20px; line-height:1.7; background:#0f172a; color:#e2e8f0}
                h1{color:#a855f7} li{margin:6px 0}</style></head>
                <body><pre style="white-space:pre-wrap; font-family:inherit">${(d.lessons_preview || '').replace(/[<>&]/g, c => ({'<':'&lt;','>':'&gt;','&':'&amp;'}[c]))}</pre></body></html>`;
            w.document.write(html); w.document.close();
        }
    } catch (e) {
        if (typeof showToast === 'function') showToast('查看失败: ' + e.message, 'error');
    }
}

async function refreshEvolutionLessons() {
    if (!await confirm('立即用历史 reject 案例重炼避雷通则？会调用一次 LLM')) return;
    if (typeof showToast === 'function') showToast('🔄 正在重炼避雷通则...', 'info');
    try {
        const res = await api('asr_learning_refresh_lessons', {});
        if (!res || !res.success) throw new Error(res && res.error || '重炼失败');
        const d = res.data || {};
        if (d.refreshed) {
            if (typeof showToast === 'function') showToast(`✅ 已基于 ${d.reject_count} 条 reject 重炼通则`, 'success');
        } else {
            if (typeof showToast === 'function') showToast(`未刷新：${d.reason || ''}`, 'warning');
        }
        refreshEvolutionBadge();
    } catch (e) {
        if (typeof showToast === 'function') showToast('重炼失败: ' + e.message, 'error');
    }
}

function renderAsrSourcingCards() {
    const wrap = document.getElementById('asrSourcingCards');
    if (!wrap) return;
    wrap.innerHTML = '';
    if (!currentAsrJob || !Array.isArray(currentAsrJob.videos)) return;

    currentAsrJob.videos.forEach(v => {
        const verify = asrVerifyState[v.id];
        // reject 或未审证：不显示溯源
        if (!verify || verify.verdict === 'reject') return;

        const r = asrSourcingState[v.id];
        const card = document.createElement('div');
        card.style.cssText = 'background:rgba(0,0,0,0.2); padding:12px; border-radius:8px; border:1px solid var(--border)';

        if (!r) {
            safeSetHTML(card, `
                <div style="display:flex; justify-content:space-between; align-items:center">
                    <div><b>视频 ${v.id}</b> · ${escapeHtml(v.title || '')}</div>
                    <span style="color:var(--dim); font-size:12px">⏸ 未溯源</span>
                </div>`);
            wrap.appendChild(card);
            return;
        }

        const claimsHtml = (r.claims || []).map((c, ci) => {
            const conf = {
                high:   ['#22c55e', '高置信'],
                medium: ['#f59e0b', '中'],
                low:    ['#f87171', '低/无源'],
            }[c.confidence] || ['#94a3b8', c.confidence];
            const kindLabel = {
                policy: '政策', technique: '技术', data: '数据',
                institution: '机构', other: '其他',
            }[c.kind] || c.kind;
            const srcHtml = (c.sources || []).map(s => {
                const originBadge = s.origin === 'agri_rag'
                    ? '<span style="color:#22c55e; font-size:10px; padding:1px 4px; border:1px solid #22c55e; border-radius:3px">📚 本地库</span>'
                    : '<span style="color:#38bdf8; font-size:10px; padding:1px 4px; border:1px solid #38bdf8; border-radius:3px">🌐 权威网</span>';
                const scoreTxt = (s.score != null) ? ` · sim ${s.score}` : '';
                const linkHtml = s.url
                    ? `<a href="${escapeHtml(s.url)}" target="_blank" style="color:var(--accent); text-decoration:none">${escapeHtml(s.title || s.url)}</a>`
                    : `<span>${escapeHtml(s.title || '无标题')}</span>`;
                return `
                    <div style="padding:6px 8px; margin:4px 0; background:rgba(255,255,255,0.03); border-radius:4px; font-size:11px">
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:3px">
                            ${originBadge}
                            <span style="color:var(--dim)">${escapeHtml(s.date || '')}${scoreTxt}</span>
                        </div>
                        <div style="font-weight:600; margin-bottom:2px">${linkHtml}</div>
                        <div style="color:var(--dim); line-height:1.4">${escapeHtml(s.snippet || '')}</div>
                    </div>`;
            }).join('') || '<div style="color:#f87171; font-size:11px; padding:4px 0">⚠️ 未检索到来源，建议删除该论断或人工核实</div>';

            return `
                <div style="margin-top:8px; padding:8px; background:rgba(255,255,255,0.02); border-left:3px solid ${conf[0]}; border-radius:4px">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px">
                        <div style="font-size:12px"><span style="color:${conf[0]}; font-weight:600">${conf[1]}</span> · <span style="color:var(--dim)">${escapeHtml(kindLabel)}</span></div>
                        <span style="font-size:10px; color:var(--dim)">query: ${escapeHtml(c.query || '')}</span>
                    </div>
                    <div style="font-size:12px; color:var(--text); margin-bottom:4px">💡 ${escapeHtml(c.claim || '')}</div>
                    ${srcHtml}
                </div>`;
        }).join('') || '<div style="color:var(--dim); font-size:12px; padding:6px 0">未从口播中抽取到需外部溯源的论断（属于口语/常识陈述）</div>';

        safeSetHTML(card, `
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px">
                <div><b>视频 ${v.id}</b> · ${escapeHtml(v.title || '')}</div>
                <span style="color:var(--dim); font-size:12px">${escapeHtml(r.summary || '')}</span>
            </div>
            ${claimsHtml}
        `);
        wrap.appendChild(card);
    });
}

window.destroyAsrVideoWorkflowTab = function() {
    try { if (typeof ASR_MEDIA_POLL_TIMER !== 'undefined' && ASR_MEDIA_POLL_TIMER) { clearInterval(ASR_MEDIA_POLL_TIMER); clearTimeout(ASR_MEDIA_POLL_TIMER); ASR_MEDIA_POLL_TIMER = null; } } catch(e) {}
    try { if (typeof window.ASR_MEDIA_POLL_TIMER !== 'undefined' && window.ASR_MEDIA_POLL_TIMER) { clearInterval(window.ASR_MEDIA_POLL_TIMER); clearTimeout(window.ASR_MEDIA_POLL_TIMER); window.ASR_MEDIA_POLL_TIMER = null; } } catch(e) {}
};

