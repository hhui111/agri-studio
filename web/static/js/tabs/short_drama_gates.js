/**
 * 🎬 短剧导演闸门面板：故事 → 首尾帧 → 提交前预审 → 成片终审 + Flow 点数预算
 * 后端：drama_director_gates.py（short_drama_gate_* 动作）
 */
(function () {
  const STAGE_NAMES = { story: '故事', board: '分镜', frames: '首尾帧', contrast: '构图明暗', presubmit: '预审', final: '终审', override: '人工放行', manual_pack: '人工提交包', manual_ingest: '人工入库' };
  let state = { shots: [], media: { images: [], videos: [] }, latest: {} };

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const proj = () => (typeof window.getCurrentProject === 'function' ? window.getCurrentProject() : 'SD04_灵地');
  const ep = () => (typeof window.getCurrentEpisode === 'function' ? window.getCurrentEpisode() : (localStorage.getItem('agri_drama_episode') || 'EP01'));
  const call = (action, data) => (typeof dramaApi === 'function' ? dramaApi(action, data) : window.api(action, data));

  function injectStyle() {
    if ($('sdg-style')) return;
    const st = document.createElement('style');
    st.id = 'sdg-style';
    st.textContent = `
      #sd-panel-gates .sdg-card{background:var(--card,#fff);border:1px solid var(--border,#d7e2d9);border-radius:12px;padding:16px 20px;margin-bottom:16px;color:var(--text,#1c2a22)}
      #sd-panel-gates .sdg-head{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:flex-start}
      #sd-panel-gates .sdg-title{margin:0 0 4px;font-size:16px}
      #sd-panel-gates .sdg-h4{margin:0 0 10px;font-size:14px}
      #sd-panel-gates .sdg-sub{font-size:12px;color:var(--text,#1c2a22);opacity:.85;line-height:1.6}
      #sd-panel-gates .sdg-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
      #sd-panel-gates .sdg-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px;font-size:12px}
      #sd-panel-gates .sdg-grid label{display:flex;flex-direction:column;gap:4px}
      #sd-panel-gates .sdg-input{background:var(--card2,#f8fafc);color:var(--text,#1c2a22);border:1px solid var(--border,#d7e2d9);border-radius:6px;padding:6px 8px;font-size:12px;box-sizing:border-box;max-width:100%}
      #sd-panel-gates .sdg-btn{border:1px solid var(--border,#d7e2d9);background:var(--card2,#f8fafc);color:var(--text,#1c2a22);border-radius:8px;padding:6px 12px;font-size:12px;cursor:pointer;font-weight:600}
      #sd-panel-gates .sdg-primary{background:#2563eb;border-color:#2563eb;color:#fff}
      #sd-panel-gates .sdg-warn{background:#d97706;border-color:#d97706;color:#fff}
      #sd-panel-gates .sdg-btn:disabled{opacity:.5;cursor:wait}
      #sd-panel-gates table{width:100%;border-collapse:collapse;font-size:12px}
      #sd-panel-gates th,#sd-panel-gates td{border-bottom:1px solid var(--border,#e2e8f0);padding:6px 8px;text-align:left;vertical-align:top}
      #sd-panel-gates .ok{color:#16a34a;font-weight:700}
      #sd-panel-gates .no{color:#dc2626;font-weight:700}
      #sd-panel-gates .stale{color:#d97706;font-weight:700}
      #sd-panel-gates .na{opacity:.45}
      #sd-panel-gates .sdg-issue{margin:4px 0;padding:6px 8px;border-radius:6px;background:rgba(220,38,38,.08)}
      #sd-panel-gates .sdg-minor{background:rgba(217,119,6,.08)}
      .sdg-overflow{overflow-x:auto}
    `;
    document.head.appendChild(st);
  }

  function badge(rec) {
    if (!rec) return '<span class="na">未审</span>';
    if (rec.stale && rec.passed) {
      return `<span class="stale" title="${esc(rec.stale_reason || rec.summary)}">⚠️ 改版待重审${rec.score != null ? ' · 旧' + esc(rec.score) : ''}</span>`;
    }
    const cls = rec.passed ? 'ok' : 'no';
    return `<span class="${cls}" title="${esc(rec.summary)}">${esc(rec.verdict)}${rec.score != null ? ' · ' + esc(rec.score) : ''}</span>`;
  }

  function renderStatus() {
    const L = state.latest || {};
    let html = `<div class="sdg-row" style="margin-bottom:8px">本集故事审核：${badge(L['ALL|story'])}　｜　分镜表审核：${badge(L['ALL|board'])}　｜　成片终审：${badge(L['ALL|final'])}</div>`;
    if (!state.shots.length) {
      $('sdg-status').innerHTML = html + '<div class="na">当前集没有分镜。</div>';
      return;
    }
    html += '<div class="sdg-overflow"><table><tr><th>镜头</th><th>标题</th><th>首尾帧</th><th>提交前预审</th><th>镜头终审</th></tr>';
    state.shots.forEach((s) => {
      const id = String(s.id || '').toUpperCase();
      html += `<tr><td>${esc(id)}</td><td>${esc(s.title || '')}</td><td>${badge(L[id + '|frames'])}</td><td>${badge(L[id + '|presubmit'])}</td><td>${badge(L[id + '|final'])}</td></tr>`;
    });
    $('sdg-status').innerHTML = html + '</table></div>';
  }

  function renderRecords(recs) {
    if (!recs || !recs.length) { $('sdg-records').innerHTML = '<span class="na">还没有闸门记录。</span>'; return; }
    let html = '<div class="sdg-overflow"><table><tr><th>时间</th><th>闸门</th><th>镜头</th><th>结论</th><th>四线程代理决策</th><th>硬伤</th><th>摘要</th><th>模型</th></tr>';
    recs.forEach((r) => {
      const proxyDec = (r.supervisor && r.supervisor.proxy_decision) || '—';
      html += `<tr><td>${esc(r.time)}</td><td>${esc(STAGE_NAMES[r.stage] || r.stage)}</td><td>${esc(r.shot_id)}</td><td>${badge(r)}</td><td><span class="sdg-sub">${esc(proxyDec)}</span></td><td>${(r.hard_issues || []).length}</td><td>${esc(r.summary)}</td><td>${esc(r.model || '')}</td></tr>`;
    });
    $('sdg-records').innerHTML = html + '</table></div>';
  }

  function renderPitfalls(pitfalls) {
    const el = $('sdg-pitfalls');
    if (!el) return;
    if (!pitfalls || !pitfalls.length) {
      el.innerHTML = '<span class="na">暂无历史踩坑记录。当某镜头从『不通过』修正后『通过』时，系统将自动提炼防呆规则沉淀至此。</span>';
      return;
    }
    let html = '<div class="sdg-overflow"><table><tr><th>分类</th><th>历史症状</th><th>永久防呆铁律 (Prevention Rule)</th></tr>';
    pitfalls.slice().reverse().forEach((p) => {
      html += `<tr><td><strong>${esc(p.category || '')}</strong><br><span class="na">${esc(p.id || '')}</span></td><td>${esc(p.symptom || '')}</td><td style="color:#0369a1;font-weight:600">${esc(p.prevention_rule || p.solution || '')}</td></tr>`;
    });
    el.innerHTML = html + '</table></div>';
  }

  function fillSelect(el, items, emptyLabel) {
    const cur = el.value;
    el.innerHTML = `<option value="">${esc(emptyLabel)}</option>` + items.map((m) => `<option value="${esc(m.rel)}">${esc(m.name)}</option>`).join('');
    if (cur) el.value = cur;
  }

  function shotText(s) {
    if (!s) return '';
    const parts = [];
    if (s.visual_description) parts.push('画面：' + s.visual_description);
    if (s.shot_type || s.camera_movement) parts.push('镜头：' + [s.shot_type, s.camera_movement].filter(Boolean).join('，'));
    if (s.character) parts.push('人物：' + (typeof s.character === 'string' ? s.character : JSON.stringify(s.character)));
    if (s.dialogue) parts.push('对白：' + s.dialogue);
    if (s.monologue) parts.push('独白：' + s.monologue);
    if (s.audio_description) parts.push('声音：' + s.audio_description);
    return parts.join('\n');
  }

  window.dramaGateStageChanged = function () {
    const st = $('sdg-stage').value;
    document.querySelectorAll('#sd-panel-gates .sdg-frames').forEach((e) => (e.style.display = ['frames', 'presubmit', 'contrast'].includes(st) ? '' : 'none'));
    document.querySelectorAll('#sd-panel-gates .sdg-contrast').forEach((e) => (e.style.display = st === 'contrast' ? '' : 'none'));
    if (st === 'board' && state.board && state.board.board && !$('sdg-content').value.trim()) $('sdg-content').value = state.board.board;
    document.querySelectorAll('#sd-panel-gates .sdg-video').forEach((e) => (e.style.display = st === 'final' ? '' : 'none'));
    if (st === 'story' && !$('sdg-content').value.trim()) {
      $('sdg-content').value = state.shots.map((s) => `【${s.id}】${s.title || ''}\n${shotText(s)}`).join('\n\n');
    }
  };

  function boardShot(id) {
    if (!id || !state.board) return null;
    return (state.board.shots || []).find((x) => String(x.id).toUpperCase() === String(id).toUpperCase()) || null;
  }

  window.loadDramaGateBoard = async function () {
    const r = await call('short_drama_gate_load_board', { project: proj(), episode: ep() });
    if (!r || !r.success) { $('sdg-board-info').textContent = '载入失败：' + ((r && r.error) || '没有分镜'); return; }
    state.board = r;
    const n7 = (r.shots || []).filter((x) => x.prompt7).length;
    const nh3 = (r.shots || []).filter((x) => x.prompt_h3).length;
    $('sdg-board-info').textContent = `${r.episode}：${(r.shots || []).length} 镜，${n7} 镜七段式 / ${nh3} 镜H3六段式，色表${r.has_palette ? '已有' : '缺'}`;
    const st = $('sdg-stage').value;
    if (st === 'presubmit' && boardShot($('sdg-shot').value)) {
      const bs = boardShot($('sdg-shot').value);
      const pmode = ($('sdg-provider-mode') && $('sdg-provider-mode').value) || 'flow';
      $('sdg-content').value = (pmode === 'h3_runninghub' && bs.prompt_h3) ? bs.prompt_h3 : (bs.prompt7 || $('sdg-content').value);
    } else {
      if (st !== 'board') $('sdg-stage').value = 'board';
      $('sdg-content').value = r.board || '';
      window.dramaGateStageChanged();
    }
  };

  window.loadDramaGateShotPrompt = async function (mode) {
    if (!state.board) {
      const r = await call('short_drama_gate_load_board', { project: proj(), episode: ep() });
      if (r && r.success) state.board = r;
    }
    const sid = $('sdg-shot').value;
    if (!sid) { alert('请先在上方『镜头』下拉框选择具体镜头（如 SHOT_01）'); return; }
    const bs = boardShot(sid) || state.shots.find((x) => String(x.id).toUpperCase() === sid);
    if (!bs) { alert('未找到该镜头数据'); return; }
    $('sdg-stage').value = 'presubmit';
    window.dramaGateStageChanged();
    if (mode === 'h3') {
      if ($('sdg-provider-mode')) $('sdg-provider-mode').value = 'h3_runninghub';
      $('sdg-content').value = bs.prompt_h3 || bs.prompt7 || bs.prompt || '';
    } else {
      if ($('sdg-provider-mode')) $('sdg-provider-mode').value = 'flow';
      $('sdg-content').value = bs.prompt7 || bs.prompt || '';
    }
  };

  window.dramaGateShotChanged = function () {
    const s = state.shots.find((x) => String(x.id).toUpperCase() === $('sdg-shot').value);
    const b7 = boardShot($('sdg-shot').value);
    const pmode = ($('sdg-provider-mode') && $('sdg-provider-mode').value) || 'flow';
    if ($('sdg-stage').value === 'presubmit' && (b7 || s)) {
      const src = b7 || s;
      $('sdg-content').value = (pmode === 'h3_runninghub' && src.prompt_h3) ? src.prompt_h3 : (src.prompt7 || src.video_prompt || src.prompt || shotText(s));
    } else if (s && !['story', 'board'].includes($('sdg-stage').value)) {
      $('sdg-content').value = s.video_prompt || s.prompt || shotText(s);
      const d = parseInt(s.duration || s.sec, 10);
      if ([4, 6, 8, 10].includes(d)) $('sdg-duration').value = String(d);
    }
  };

  window.loadDramaGates = async function () {
    injectStyle();
    if (!$('sd-panel-gates')) return;
    const curProj = proj();
    const curEp = ep();
    $('sdg-project').textContent = `${curProj} · ${curEp}`;
    const [ov, sb] = await Promise.all([
      call('short_drama_gate_overview', { project: curProj, episode: curEp }),
      call('short_drama_get_storyboards', { project: curProj, episode: curEp }),
    ]);
    if (!ov || !ov.success) { $('sdg-status').textContent = '加载失败：' + ((ov && ov.error) || '未知错误'); return; }
    state.latest = ov.latest || {};
    state.media = ov.media || { images: [], videos: [], audios: [] };
    state.shots = (sb && sb.shots) || [];
    $('sdg-routes').textContent = `文字 / 图片：${ov.routes.text_image}　｜　视频 + 声音：${ov.routes.video_audio}`;
    const b = ov.budget || {};
    $('sdg-budget').value = b.credit_budget || '';
    $('sdg-budget-text').textContent = b.credit_budget ? `已用 ${b.spent} / ${b.credit_budget}，剩 ${b.remaining}` : `未设预算（只记账，已用 ${b.spent || 0}）`;
    const shotSel = $('sdg-shot');
    const cur = shotSel.value;
    shotSel.innerHTML = '<option value="">整剧 / 不指定</option>' + state.shots.map((s) => `<option value="${esc(String(s.id).toUpperCase())}">${esc(s.id)} ${esc(s.title || '')}</option>`).join('');
    if (cur) shotSel.value = cur;
    fillSelect($('sdg-first'), state.media.images, '（不用首帧）');
    fillSelect($('sdg-last'), state.media.images, '（不用尾帧）');
    fillSelect($('sdg-video'), state.media.videos, '（选择视频）');
    const extra = $('sdg-extra');
    if (extra) extra.innerHTML = state.media.images.map((m) => `<option value="${esc(m.rel)}">${esc(m.name)}</option>`).join('');
    renderStatus();
    renderRecords(ov.records);
    renderPitfalls(ov.pitfalls);
    window.dramaGateStageChanged();
  };

  function formData() {
    return {
      project: proj(),
      episode: ep(),
      stage: $('sdg-stage').value,
      shot_id: $('sdg-shot').value,
      aspect: $('sdg-aspect').value,
      duration: $('sdg-duration').value,
      content: $('sdg-content').value,
      first_frame: $('sdg-first').value,
      last_frame: $('sdg-last').value,
      video_path: $('sdg-video').value,
      extra_frames: $('sdg-extra') ? Array.from($('sdg-extra').selectedOptions).map((o) => o.value).slice(0, 6) : [],
    };
  }

  function renderResult(rec) {
    const issues = (arr, cls) => (arr || []).map((i) => `<div class="sdg-issue ${cls}"><strong>${esc(i.where || '')}</strong> ${esc(i.issue || '')}<br><span class="sdg-sub">改法：${esc(i.fix || '')}</span></div>`).join('');
    const sup = rec.supervisor || {};
    const supChecks = (sup.supervisor_checklist || []).map((c) => `<span style="margin-right:10px;color:${c.ok ? '#16a34a' : '#d97706'}">${c.ok ? '✓' : '⚠'} ${esc(c.rule)}</span>`).join('');
    const supWarns = (sup.supervisor_warnings || []).map((w) => `<div class="sdg-issue sdg-minor">👀 监督员提醒：${esc(w)}</div>`).join('');
    const learnedHtml = rec.learned_pitfall ? `<div style="margin-top:6px;padding:6px 10px;background:#ecfdf5;border:1px solid #6ee7b7;border-radius:6px;font-size:12px;color:#065f46">🧠 <strong>错题自愈已入库 (pitfalls_bank.jsonl)</strong>：${esc(rec.learned_pitfall.prevention_rule)}</div>` : '';
    const fdiff = (rec.probe && rec.probe.frame_diff) || null;
    const fdiffHtml = fdiff ? `<div class="sdg-sub" style="margin-top:4px;font-weight:600">${esc(fdiff.note || '')}</div>` : '';

    $('sdg-result').innerHTML = `
      <div class="sdg-row"><span style="font-size:15px">${badge(rec)}</span><span class="sdg-sub">${esc(rec.stage_name)} · ${esc(rec.shot_id)} · ${esc(rec.model)} · ${esc(rec.seconds)}s</span>${sup.proxy_decision ? `<span style="background:rgba(37,99,235,0.1);color:#1d4ed8;padding:2px 8px;border-radius:6px;font-size:11px;font-weight:700">🤖 代理：${esc(sup.proxy_decision)}</span>` : ''}</div>
      ${supChecks ? `<div class="sdg-sub" style="margin-top:4px">${supChecks}</div>` : ''}
      ${fdiffHtml}
      <div class="sdg-sub" style="margin:6px 0">${esc(rec.summary)}</div>
      ${supWarns}
      ${learnedHtml}
      ${rec.hard_issues && rec.hard_issues.length ? '<div class="sdg-sub"><strong>硬伤</strong></div>' + issues(rec.hard_issues, '') : ''}
      ${rec.minor_issues && rec.minor_issues.length ? '<div class="sdg-sub"><strong>小问题</strong></div>' + issues(rec.minor_issues, 'sdg-minor') : ''}`;
  }

  window.makeDramaGatePushinLastFrame = async function () {
    const d = formData();
    if (!d.first_frame) { alert('请先在『首帧』下拉框选择一张首帧图片'); return; }
    const res = await call('short_drama_gate_pushin_last_frame', {
      project: d.project, shot_id: d.shot_id || 'SHOT_01', first_frame: d.first_frame, zoom_ratio: 0.80,
    });
    if (!res || !res.success) { alert('生成失败：' + ((res && res.error) || '')); return; }
    await window.loadDramaGates();
    $('sdg-last').value = res.rel;
    $('sdg-result').innerHTML = `<span class="ok">📐 ${esc(res.note)}</span><br><img src="${esc(res.url)}" style="max-width:220px;margin-top:6px;border-radius:8px;border:1px solid #cbd5e1">`;
  };

  window.runDramaGateFrameDiff = async function () {
    const d = formData();
    if (!d.first_frame || !d.last_frame) { alert('请先在『首帧』和『尾帧』下拉框各选一张图片'); return; }
    const res = await call('short_drama_gate_frame_diff', {
      project: d.project, shot_id: d.shot_id || 'SHOT_01', first_frame: d.first_frame, last_frame: d.last_frame,
    });
    if (!res || !res.success) { alert('叠影对比失败：' + ((res && res.error) || '')); return; }
    $('sdg-result').innerHTML = `<span class="${res.drift_warning ? 'no' : 'ok'}">${esc(res.note)}</span><br><img src="${esc(res.url)}" style="max-width:100%;margin-top:8px;border-radius:8px;border:1px solid #cbd5e1">`;
  };

  window.extractDramaGatePatchFrame = async function () {
    const d = formData();
    if (!d.video_path) {
      document.querySelectorAll('#sd-panel-gates .sdg-video').forEach((e) => (e.style.display = ''));
      alert('请先在『成片 / 镜头视频』下拉框选择要截帧补拍的视频');
      return;
    }
    const tSec = parseFloat(($('sdg-patch-sec') && $('sdg-patch-sec').value) || '2.5') || 2.5;
    const res = await call('short_drama_gate_extract_patch_frame', {
      project: d.project, shot_id: d.shot_id || 'SHOT_01', video_path: d.video_path, timestamp_sec: tSec,
    });
    if (!res || !res.success) { alert('截帧失败：' + ((res && res.error) || '')); return; }
    await window.loadDramaGates();
    $('sdg-first').value = res.rel;
    $('sdg-result').innerHTML = `<span class="ok">🩹 ${esc(res.note)}</span><br><img src="${esc(res.url)}" style="max-width:220px;margin-top:6px;border-radius:8px;border:1px solid #cbd5e1">`;
  };

  window.runDramaGateReview = async function () {
    const d = formData();
    if (d.stage === 'final' && !confirm('成片终审走 Google AI Studio 官方 API（按量计费，单次通常几分钱）。继续？')) return;
    const btn = $('sdg-run');
    btn.disabled = true; btn.textContent = '审核中…';
    $('sdg-result').innerHTML = '<span class="sdg-sub">四线程审核员 + 监督员正在核查，视频终审大约需要 20–60 秒…</span>';
    try {
      const res = await call('short_drama_gate_review', d);
      if (!res || !res.success) { $('sdg-result').innerHTML = `<span class="no">${esc((res && res.error) || '审核失败')}</span>`; return; }
      renderResult(res.record);
      window.loadDramaGates();
    } finally {
      btn.disabled = false; btn.textContent = '运行四线程审核 (主审+监督+代理)';
    }
  };

  window.submitDramaGateFlow = async function () {
    const d = formData();
    if (!d.shot_id) { alert('请先选择镜头'); return; }
    if (!confirm(`将把 ${d.shot_id} 提交到 Google Flow 生成视频（${$('sdg-model').value}，x1），会消耗 Flow 点数。\n只有提交前预审「通过」且提示词、首尾帧没改过才会真正提交。继续？`)) return;
    const btn = $('sdg-gen');
    btn.disabled = true; btn.textContent = 'Flow 生成中（几分钟）…';
    try {
      const res = await call('short_drama_flow_generate', {
        project: d.project, shot_id: d.shot_id, mode: 'video', prompt: d.content,
        aspect: d.aspect, duration: d.duration, model: $('sdg-model').value,
        first_frame: d.first_frame, last_frame: d.last_frame,
      });
      if (!res || !res.success) {
        $('sdg-result').innerHTML = `<span class="no">${res && res.gate_blocked ? '🚧 闸门拦截：' : ''}${esc((res && res.error) || '生成失败')}</span>`;
        return;
      }
      $('sdg-result').innerHTML = `<span class="ok">已生成并入库：${esc(res.filename)}</span><br><video src="${esc(res.media_url)}" controls style="max-width:320px;margin-top:8px;border-radius:8px"></video><div class="sdg-sub">下一步：在上方选「④ 成片终审」审这条镜头。</div>`;
      window.loadDramaGates();
    } finally {
      btn.disabled = false; btn.textContent = '提交 Flow 首尾帧生视频（需预审通过）';
    }
  };

  let pack = null;

  window.revealDramaGateRelPath = async function (rel) {
    if (!rel) return;
    const res = await call('short_drama_gate_reveal', { project: proj(), rel });
    if (!res || !res.success) alert('打开失败：' + ((res && res.error) || ''));
  };

  window.makeDramaGatePack = async function () {
    const d = formData();
    if (!d.shot_id) { alert('请先选择镜头'); return; }
    const providerMode = ($('sdg-provider-mode') && $('sdg-provider-mode').value) || 'flow';
    const h3Tier = ($('sdg-h3-tier') && $('sdg-h3-tier').value) || '1920p_pro';
    const btn = $('sdg-pack');
    btn.disabled = true;
    try {
      const res = await call('short_drama_gate_manual_pack', {
        project: d.project, episode: d.episode || ep(), shot_id: d.shot_id, prompt: d.content, aspect: d.aspect,
        duration: d.duration, model: $('sdg-model').value, first_frame: d.first_frame, last_frame: d.last_frame,
        provider_mode: providerMode, h3_tier: h3Tier,
      });
      if (!res || !res.success) {
        $('sdg-result').innerHTML = `<span class="no">${res && res.gate_blocked ? '🚧 闸门拦截：' : ''}${esc((res && res.error) || '生成提交包失败')}</span>`;
        $('sdg-manual').style.display = 'none';
        return;
      }
      pack = { ...res, shot_id: d.shot_id, content: d.content };
      const st = res.settings || {};
      const isH3 = res.provider_mode === 'h3_runninghub';
      if ($('sdg-m-title')) {
        $('sdg-m-title').textContent = isH3 ? '🖐 人工提交 RunningHub / 海螺 H3 剧组包 (@图片 + @音频1)' : '🖐 人工提交 Google Flow 出片包';
      }
      $('sdg-m-flow').href = res.flow_url;
      $('sdg-m-flow').textContent = isH3 ? '打开 RunningHub (H3 工作台)' : '打开 Google Flow';
      $('sdg-m-settings').textContent = isH3
        ? `H3 多图+音频参考 · ${st.aspect}${st.duration ? ' · ' + st.duration + ' 秒' : ''} · ${st.h3_tier || ''}`
        : `视频 · 帧 · ${st.aspect}${st.duration ? ' · ' + st.duration + ' 秒' : ''}${st.model ? ' · ' + st.model : ''} · x1`;
      $('sdg-m-first').textContent = res.first_frame_rel || '（不用首帧）';
      $('sdg-m-last').textContent = res.last_frame_rel;
      $('sdg-m-last-wrap').style.display = res.last_frame_rel ? '' : 'none';
      if ($('sdg-m-credits') && st.estimated_coins) $('sdg-m-credits').value = st.estimated_coins;

      const h3Box = $('sdg-m-h3-bindings');
      if (h3Box) {
        if (isH3 && res.h3_bindings && res.h3_bindings.length) {
          h3Box.innerHTML = '<div style="padding:10px 12px;background:rgba(14,165,233,0.08);border:1px solid rgba(14,165,233,0.3);border-radius:8px;font-size:12px">' +
            '<div style="font-weight:700;color:#0369a1;margin-bottom:6px">📎 H3 剧组多资产引用清单（按顺序拖入 @图片1~N 与 @音频1 上传槽，严禁正反打两张场景同时喂给同一镜）：</div>' +
            res.h3_bindings.map((b) => `<div style="margin:4px 0;display:flex;align-items:center;gap:8px;flex-wrap:wrap">` +
              `<code style="background:#e0f2fe;color:#075985;padding:1px 6px;border-radius:4px;font-weight:700">${esc(b.tag)}</code>` +
              `<span>${esc(b.role)}</span>` +
              (b.rel ? `<code class="sdg-sub">${esc(b.rel)}</code> <button class="sdg-btn" style="padding:2px 8px;font-size:11px" onclick="window.revealDramaGateRelPath('${esc(b.rel)}')">在访达中显示</button>` : '<span class="na">（待上传实体图/音频）</span>') +
              `</div>`).join('') +
            '</div>';
        } else {
          h3Box.innerHTML = '';
        }
      }

      $('sdg-m-prompt').value = res.prompt;
      $('sdg-m-copied').textContent = '';
      $('sdg-m-result').innerHTML = '';
      $('sdg-manual').style.display = '';
      $('sdg-result').innerHTML = `<span class="ok">提交包已生成：${esc(d.shot_id)}（${isH3 ? 'RunningHub H3' : 'Google Flow'}），按下方步骤人工生成。</span>`;
      $('sdg-manual').scrollIntoView({ behavior: 'smooth', block: 'start' });
    } finally {
      btn.disabled = false;
    }
  };

  window.copyDramaGatePrompt = async function () {
    const ta = $('sdg-m-prompt');
    try { await navigator.clipboard.writeText(ta.value); }
    catch (e) { ta.select(); document.execCommand('copy'); }
    $('sdg-m-copied').textContent = '已复制';
  };

  window.revealDramaGateFrame = async function (which) {
    if (!pack) return;
    const rel = which === 'last' ? pack.last_frame_rel : pack.first_frame_rel;
    if (!rel) return;
    const res = await call('short_drama_gate_reveal', { project: proj(), rel });
    if (!res || !res.success) alert('打开失败：' + ((res && res.error) || ''));
  };

  window.ingestDramaGateDownload = async function () {
    if (!pack) return;
    const runFinal = $('sdg-m-final').checked;
    const btn = $('sdg-m-ingest');
    btn.disabled = true; btn.textContent = runFinal ? '入库并终审中…' : '入库中…';
    $('sdg-m-result').innerHTML = runFinal ? '<span class="sdg-sub">终审员正在看片，大约 20–60 秒…</span>' : '';
    try {
      const res = await call('short_drama_gate_ingest', {
        project: proj(), episode: ep(), shot_id: pack.shot_id, credits: $('sdg-m-credits').value,
        run_final: runFinal, content: pack.prompt,
      });
      if (!res || !res.success) { $('sdg-m-result').innerHTML = `<span class="no">${esc((res && res.error) || '接收失败')}</span>`; return; }
      $('sdg-m-result').innerHTML = `<span class="ok">已入库：${esc(res.filename)}</span><span class="sdg-sub">（来自 下载/${esc(res.from)}）</span><br><video src="${esc(res.media_url)}" controls style="max-width:320px;margin-top:8px;border-radius:8px"></video>`;
      if (res.final) {
        if (res.final.success) renderResult(res.final.record);
        else $('sdg-result').innerHTML = `<span class="no">终审失败：${esc(res.final.error || '')}</span>`;
      }
      window.loadDramaGates();
    } finally {
      btn.disabled = false; btn.textContent = '接收下载';
    }
  };

  window.saveDramaGateBudget = async function () {
    const v = parseInt($('sdg-budget').value || '0', 10) || 0;
    const res = await call('short_drama_gate_set_budget', { project: proj(), credit_budget: v });
    if (res && res.success) window.loadDramaGates();
    else alert('保存失败：' + ((res && res.error) || ''));
  };
})();
