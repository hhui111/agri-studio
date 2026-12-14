/* Agri-Tech Tab Logic - scoped + safe + P1 production closure */

function agriSafeText(value, fallback = '') {
  const s = String(value ?? '').trim();
  return s || fallback;
}

function agriClear(el) {
  if (el) el.replaceChildren();
}

function agriMake(tag, text = '', style = '') {
  const el = document.createElement(tag);
  if (style) el.style.cssText = style;
  if (text !== '') el.textContent = text;
  return el;
}

function agriCurrentJob() {
  return JOB || {};
}

function agriAuditLabel(level) {
  if (level === 'red') return { text: '红灯：禁止发布', cls: 'error' };
  if (level === 'yellow') return { text: '黄灯：需补充限制条件', cls: 'warning' };
  return { text: '绿灯：可进入生产', cls: 'success' };
}

function renderAgriOpsBoard() {
  const box = document.getElementById('agriOpsBoard');
  if (!box) return;
  agriClear(box);
  const job = agriCurrentJob();
  const audit = job.content_audit || {};
  const auditLabel = agriAuditLabel(audit.level || 'yellow');
  const steps = [
    ['选题', Boolean(job.topic || job.title), job.topic || job.title || '未创建任务'],
    ['脚本分镜', Boolean(job.script_data), job.script_data ? '已生成三段式脚本' : '待生成'],
    ['素材生产', Boolean((job.prompts || []).length), `${(job.prompts || []).length || 0} 条视频提示词`],
    ['质检', Boolean(job.content_audit), auditLabel.text],
    ['发布复盘', false, '待接入矩阵发布/2-24-72h复盘']
  ];
  const header = agriMake('div', '', 'display:flex;justify-content:space-between;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:10px;');
  const title = agriMake('div');
  safeSetHTML(title, '<div style="font-size:15px;font-weight:800;color:var(--text)">🚜 农技视频生产总控</div><div style="font-size:12px;color:var(--dim);margin-top:4px">选题 → 脚本 → 素材 → 质检 → 数字人/剪辑 → 发布复盘</div>');
  const status = agriMake('span', auditLabel.text, `margin:0;font-size:12px;`);
  status.className = `status ${auditLabel.cls}`;
  header.append(title, status);
  box.appendChild(header);

  const grid = agriMake('div', '', 'display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;');
  steps.forEach(([name, ready, desc]) => {
    const card = agriMake('div', '', `background:var(--card2);border:1px solid ${ready ? 'rgba(74,222,128,.25)' : 'rgba(251,191,36,.22)'};border-radius:10px;padding:10px;`);
    card.append(
      agriMake('div', `${ready ? '✅' : '⏳'} ${name}`, 'font-size:12px;font-weight:800;color:var(--text);'),
      agriMake('div', desc, 'font-size:11px;color:var(--dim);margin-top:6px;line-height:1.5;')
    );
    grid.appendChild(card);
  });
  box.appendChild(grid);

  const actions = agriMake('div', '', 'display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;');
  actions.append(
    agriButton('🔥 选题导入', () => switchAgriMode('topic')),
    agriButton('📦 打开任务目录', openFolder),
    agriButton('🔐 进入矩阵发布', () => switchTab?.('ai-fast-mix'), true)
  );
  box.appendChild(actions);
}

function agriButton(text, onClick, primary = false) {
  const btn = document.createElement('button');
  btn.className = primary ? 'btn btn-primary btn-small' : 'btn btn-secondary btn-small';
  btn.style.cssText = 'font-size:12px;padding:6px 10px;';
  btn.textContent = text;
  btn.addEventListener('click', onClick);
  return btn;
}

function renderAgriArtifactOverview(job = agriCurrentJob()) {
  const box = document.getElementById('agriArtifactOverview');
  if (!box) return;
  agriClear(box);
  const artifacts = job.artifact_overview || [];
  const wrap = agriMake('div', '', 'margin-top:16px;background:rgba(255,255,255,.02);border:1px solid var(--border);border-radius:12px;padding:12px;');
  wrap.appendChild(agriMake('div', '📌 产出物总览', 'font-size:13px;font-weight:800;color:var(--text);margin-bottom:8px;'));
  const grid = agriMake('div', '', 'display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;');
  (artifacts.length ? artifacts : [
    { name: '选题标题', ready: Boolean(job.topic) },
    { name: '口播脚本', ready: Boolean(job.script_data) },
    { name: '视频提示词', ready: Boolean((job.prompts || []).length) },
    { name: '农技合规质检', ready: Boolean(job.content_audit) }
  ]).forEach(item => {
    grid.appendChild(agriMake('div', `${item.ready ? '✅' : '⬜'} ${item.name}`, `font-size:12px;color:${item.ready ? 'var(--accent)' : 'var(--dim)'};background:var(--card2);border:1px solid var(--border);border-radius:8px;padding:8px;`));
  });
  wrap.appendChild(grid);
  box.appendChild(wrap);
}

function renderAgriCompliance(job = agriCurrentJob()) {
  const box = document.getElementById('agriComplianceBox');
  if (!box) return;
  agriClear(box);
  const audit = job.content_audit || {};
  const label = agriAuditLabel(audit.level || 'yellow');
  const wrap = agriMake('div', '', 'margin-top:16px;background:rgba(251,191,36,.06);border:1px solid rgba(251,191,36,.2);border-radius:12px;padding:12px;');
  const badge = agriMake('span', label.text, 'font-size:12px;margin-bottom:8px;display:inline-flex;');
  badge.className = `status ${label.cls}`;
  wrap.appendChild(badge);
  const lines = [];
  (audit.must_fix || []).forEach(x => lines.push(`必须修改：${x}`));
  (audit.suggestions || []).forEach(x => lines.push(`建议：${x}`));
  if (audit.disclaimer) lines.push(`免责声明：${audit.disclaimer}`);
  if (!lines.length) lines.push('暂无明显合规风险，发布前仍需人工复核。');
  lines.forEach(x => wrap.appendChild(agriMake('div', x, 'font-size:12px;color:var(--dim);line-height:1.7;')));
  box.appendChild(wrap);
}

async function doStep1() {
  const topic = document.getElementById('topicInput').value.trim();
  if (!topic) return showToast('请输入主题', 'error');
  const btn = document.getElementById('btnGenScript');
  btn.disabled = true;
  btn.textContent = '正在策划...';
  try {
    const res = await api('gen_script', { topic });
    if (res.success && res.script_data) {
      JOB = res;
      fillAgriJobToUI(res);
      setAgriPrimaryStep(2);
      renderAgriOpsBoard();
      renderAgriArtifactOverview(res);
      renderAgriCompliance(res);
      showToast('策划全案已生成', 'success');
    } else {
      showToast('生成失败: ' + (res.error || '脚本数据解析失败'), 'error');
    }
  } catch (e) {
    console.error('[Agri] doStep1 Error:', e);
    showToast('发生错误: ' + e.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = '重新生成';
  }
}

function fillAgriJobToUI(job) {
  if (document.getElementById('hookText')) document.getElementById('hookText').value = job.script_data?.hook || '';
  if (document.getElementById('contentText')) document.getElementById('contentText').value = job.script_data?.content || '';
  if (document.getElementById('endingText')) document.getElementById('endingText').value = job.script_data?.ending || '';
  if (document.getElementById('scriptArea')) document.getElementById('scriptArea').style.display = 'block';
  renderPrompts(job.prompts || job.video_prompts || []);
  if (document.getElementById('promptsArea')) document.getElementById('promptsArea').style.display = 'block';
}

function renderPrompts(prompts) {
  const list = document.getElementById('promptsList');
  if (!list) return;
  agriClear(list);
  (prompts || []).forEach((p, i) => {
    const card = agriMake('div', '', 'background:rgba(255,255,255,0.03);padding:10px;border-radius:8px;border:1px solid var(--border);');
    card.appendChild(agriMake('div', `视频 ${i + 1} 提示词`, 'font-size:11px;color:var(--accent2);margin-bottom:5px;'));
    card.appendChild(agriMake('div', p, 'font-size:13px;line-height:1.7;'));
    card.appendChild(agriButton('📋 复制', () => copyText(p)));
    list.appendChild(card);
  });
}

async function renderPart(part) {
  const avatar = document.getElementById('avatarSelectStep3')?.value || document.getElementById('avatarSelectStep2')?.value || '';
  const driving = document.getElementById('drivingVideoSelectStep3')?.value || document.getElementById('drivingVideoSelectStep2')?.value || '';
  const script = document.getElementById(part + 'Text')?.value || '';
  if (!JOB.job_id) return showToast('请先生成或导入农技任务', 'error');
  addAgriLog(`🎬 正在开始合成 ${part.toUpperCase()} 部分...`, 'info');
  try {
    const res = await api('render_part', { job_id: JOB.job_id, part, script, avatar_name: avatar, driving_video: driving });
    if (res.success) {
      addAgriLog(`✅ ${part.toUpperCase()} 合成成功：${res.final_video || res.output}`, 'success');
      await refreshAssets();
      const session = await api('get_session');
      if (session.success && session.job) {
        JOB = session.job;
        renderAgriOpsBoard();
        renderAgriArtifactOverview(JOB);
      }
    } else {
      addAgriLog(`❌ ${part.toUpperCase()} 失败: ${res.error || res.output}`, 'err');
    }
  } catch (e) {
    addAgriLog(`❌ 网络错误: ${e.message}`, 'err');
  }
}

async function batchRemoveWatermark() {
  if (!JOB.job_id) return showToast('请先生成或导入农技任务', 'error');
  const res = await api('list_work_videos', { job_id: JOB.job_id });
  const videos = res.videos || [];
  if (videos.length === 0) return showToast('工作目录中没有视频素材', 'error');
  addAgriLog(`🚿 开始批量去水印 (${videos.length} 个视频)...`, 'info');
  for (const vid of videos) {
    const name = vid.split('/').pop();
    if (name.includes('clean_') || name.includes('final') || name.includes('去水印')) continue;
    addAgriLog(`⏳ 正在处理: ${name}...`);
    const r = await api('remove_watermark', { job_id: JOB.job_id, video_path: vid });
    if (r.success) addAgriLog(`✅ 已完成: ${(r.output_path || r.output || '').split('/').pop()}`, 'success');
    else addAgriLog(`❌ 失败: ${name} · ${r.error || ''}`, 'err');
  }
  refreshAssets();
}

async function refreshAssets() {
  if (!JOB.job_id) return;
  const res = await api('list_work_videos', { job_id: JOB.job_id });
  const list = document.getElementById('finalAssetsList');
  if (!list) return;
  agriClear(list);
  (res.videos || []).forEach(v => {
    const name = v.split('/').pop();
    let label = '素材';
    if (name.includes('hook')) label = '开头';
    if (name.includes('ending')) label = '结尾';
    if (name.includes('clean') || name.includes('去水印')) label = '无水印内容';
    const row = agriMake('div', '', 'display:flex;justify-content:space-between;align-items:center;background:rgba(0,0,0,0.2);padding:8px 12px;border-radius:6px;border:1px solid var(--border);gap:8px;');
    row.appendChild(agriMake('span', `[${label}] ${name}`, 'font-size:12px;color:var(--text);'));
    row.appendChild(agriButton('预览', () => api('open_folder', { path: v }).then(r => { if (r && !r.success) showToast(r.error || '打开失败', 'error'); })));
    list.appendChild(row);
  });
  renderAgriArtifactOverview({ ...JOB, artifact_overview: res.artifact_overview || JOB.artifact_overview });
}

function addAgriLog(msg, type = '') {
  const panel = document.getElementById('renderLogs');
  if (!panel) return;
  const div = document.createElement('div');
  div.className = type === 'err' ? 'log-err' : (type === 'success' ? 'log-ok' : '');
  div.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
  panel.appendChild(div);
  panel.scrollTop = panel.scrollHeight;
}
// keep legacy handler name, but route to scoped log
function addLog(msg, type = '') { addAgriLog(msg, type); }

function setAgriPrimaryStep(n) {
  const steps = document.querySelectorAll('#agriPrimaryWorkflow > .step');
  steps.forEach((s, i) => {
    if (i + 1 < n) { s.className = 'step done'; s.classList.remove('locked'); }
    else if (i + 1 === n) { s.className = 'step active'; s.classList.remove('locked'); }
    else { s.className = 'step locked'; }
  });
}
// legacy compatibility
function setStep(n) { setAgriPrimaryStep(n); }

async function updateAgriPreviews() {
  const avatar = document.getElementById('avatarSelectStep2')?.value || document.getElementById('avatarSelectStep3')?.value || '';
  const driving = document.getElementById('drivingVideoSelectStep2')?.value || document.getElementById('drivingVideoSelectStep3')?.value || '';
  const box = document.getElementById('avatarPreviewBox');
  if (avatar && box) {
    agriClear(box);
    const img = document.createElement('img');
    try { img.src = await mediaUrlFromPath(avatar, 'agri_avatar'); }
    catch (e) { img.alt = '形象预览注册失败'; }
    img.style.cssText = 'width:100%;height:100%;object-fit:contain;';
    box.appendChild(img);
  }
  const vid = document.getElementById('drivingPreviewVid');
  const label = document.getElementById('drivingPreviewLabel');
  if (driving && vid && label) {
    try { vid.src = await mediaUrlFromPath(driving, 'agri_driving_video'); }
    catch (e) { vid.removeAttribute('src'); label.textContent = '驱动视频预览注册失败'; }
    vid.style.display = 'block';
    vid.muted = true;
    vid.controls = true;
    label.style.display = 'none';
  }
}

function switchAgriMode(mode) {
  const agriPrimaryWorkflow = document.getElementById('agriPrimaryWorkflow');
  const agriTopicMergedWorkflow = document.getElementById('agriTopicMergedWorkflow');
  const agriWatermarkMergedWorkflow = document.getElementById('agriWatermarkMergedWorkflow');
  const btnSwitchAgriPrimary = document.getElementById('btnSwitchAgriPrimary');
  const btnSwitchAgriTopic = document.getElementById('btnSwitchAgriTopic');
  const btnSwitchAgriWatermark = document.getElementById('btnSwitchAgriWatermark');
  if (!agriPrimaryWorkflow || !agriTopicMergedWorkflow || !agriWatermarkMergedWorkflow) return;
  agriPrimaryWorkflow.style.display = mode === 'primary' ? 'block' : 'none';
  agriTopicMergedWorkflow.style.display = mode === 'topic' ? 'block' : 'none';
  agriWatermarkMergedWorkflow.style.display = mode === 'watermark' ? 'block' : 'none';
  if (btnSwitchAgriPrimary) btnSwitchAgriPrimary.className = mode === 'primary' ? 'btn btn-primary' : 'btn btn-secondary';
  if (btnSwitchAgriTopic) btnSwitchAgriTopic.className = mode === 'topic' ? 'btn btn-primary' : 'btn btn-secondary';
  if (btnSwitchAgriWatermark) btnSwitchAgriWatermark.className = mode === 'watermark' ? 'btn btn-primary' : 'btn btn-secondary';
  if (mode === 'topic' && typeof initTopicTab === 'function') initTopicTab();
  if (mode === 'watermark' && typeof initWatermarkTab === 'function') initWatermarkTab();
}

window.openAgriWatermarkMode = function() {
  switchAgriMode('watermark');
};

async function initAgriTab() {
  await refreshAvatarList();
  await refreshDrivingVideoList();
  const session = await api('get_session');
  if (session.success && session.job) {
    JOB = session.job;
    if (JOB.script_data) {
      fillAgriJobToUI(JOB);
      setAgriPrimaryStep(2);
      refreshAssets();
    }
  }
  renderAgriOpsBoard();
  renderAgriArtifactOverview(JOB);
  renderAgriCompliance(JOB);
  updateAgriPreviews();
  if (typeof initTopicTab === 'function') initTopicTab();
}

async function refreshAvatarList() {
  const res = await api('list_avatars');
  const fill = sel => {
    if (!sel) return;
    agriClear(sel);
    (res.avatars || []).forEach(a => {
      const opt = document.createElement('option');
      opt.value = a.full_path;
      opt.textContent = a.name;
      sel.appendChild(opt);
    });
  };
  fill(document.getElementById('avatarSelectStep2'));
  fill(document.getElementById('avatarSelectStep3'));
}

async function refreshDrivingVideoList() {
  const res = await api('list_driving_videos');
  const fill = sel => {
    if (!sel) return;
    agriClear(sel);
    (res.videos || []).forEach(v => {
      const opt = document.createElement('option');
      opt.value = v.full_path;
      opt.textContent = v.name;
      sel.appendChild(opt);
    });
  };
  fill(document.getElementById('drivingVideoSelectStep2'));
  fill(document.getElementById('drivingVideoSelectStep3'));
}

function openFolder() {
  if (!JOB.job_dir) return showToast('暂无任务目录，请先生成任务', 'warning');
  api('open_folder', { path: JOB.job_dir }).then(res => {
    if (res && !res.success) showToast(res.error || '打开失败', 'error');
    else if (res && res.warning) showToast(res.warning, 'warning');
  });
}

async function agriCreateJobFromTopicScript() {
  const title = document.getElementById('topicHook')?.value?.slice(0, 32) || '农技选题';
  const hook = document.getElementById('topicHook')?.value || '';
  const content = document.getElementById('topicContent')?.value || '';
  const ending = document.getElementById('topicEnding')?.value || '';
  const prompts = Array.from(document.querySelectorAll('#topicVideoPrompts [data-prompt]')).map(el => el.getAttribute('data-prompt')).filter(Boolean);
  const res = await api('agri_create_job_from_script', { title, hook, content, ending, video_prompts: prompts });
  if (res.success) {
    JOB = res;
    switchAgriMode('primary');
    fillAgriJobToUI(res);
    setAgriPrimaryStep(2);
    renderAgriOpsBoard();
    renderAgriArtifactOverview(res);
    renderAgriCompliance(res);
    showToast('已送入农技工作流', 'success');
  } else showToast(res.error || '导入失败', 'error');
}

async function agriGoToFastMix() {
  // 把 agri 当前三段口播作为一行送去手工出片，避免"断头"
  const title = document.getElementById('topicHook')?.value?.slice(0, 32) || '农技选题';
  const hook = document.getElementById('topicHook')?.value || '';
  const content = document.getElementById('topicContent')?.value || '';
  const ending = document.getElementById('topicEnding')?.value || '';
  const merged = [hook, content, ending].filter(Boolean).join('\n\n');
  if (!merged) {
    showToast('还没有生成脚本，无法带入', 'warning');
    return;
  }
  const row = {
    title: title,
    copywriting: merged,
    topic: '#三农 #农业技术',
    material_tag: '',
  };
  // 复用 asr 那套跳转+灌行模式
  try {
    if (typeof goMatrixSub === 'function') await goMatrixSub('ai-fast-mix');
    else if (typeof switchTab === 'function') await switchTab('ai-fast-mix');
    if (typeof window.loadSingleTabHtml === 'function') {
      try { await window.loadSingleTabHtml('ai-fast-mix'); } catch (e) {}
    }
  } catch (e) {}
  // 等混剪 JS 就绪
  const ready = await new Promise(resolve => {
    const start = Date.now();
    const tick = () => {
      if (typeof window.fastMixAddRow === 'function' && typeof window.fastMixRenderRows === 'function') return resolve(true);
      if (Date.now() - start >= 20000) return resolve(false);
      setTimeout(tick, 150);
    };
    tick();
  });
  if (!ready) {
    showToast('混剪页尚未加载完成，请手动点开该页签后重试', 'error');
    return;
  }
  const rowsList = document.getElementById('fastMixRows');
  if (rowsList && rowsList.children.length === 1) {
    const first = rowsList.children[0];
    const inputs = first.querySelectorAll('textarea, input');
    const allEmpty = Array.from(inputs).every(el => !(el.value || '').trim());
    if (allEmpty && typeof window.fastMixClearRows === 'function') window.fastMixClearRows();
  }
  window.fastMixAddRow(row);
  if (typeof window.switchFastMixSubTab === 'function') window.switchFastMixSubTab('content');
  setTimeout(() => {
    const anchor = document.getElementById('fastMixRows');
    if (anchor && anchor.scrollIntoView) anchor.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, 200);
  showToast('✅ 已将当前三段脚本带入 ④ 成片发布，可继续选素材出片', 'success');
}

function copyToClipboard(text) { copyText(text); showToast('已复制到剪贴板'); }
async function resetAll() { if (await confirm('确定重置？')) { await api('reset_session'); location.reload(); } }
