// ==============================================================================
// 老程·造价管理 — 第一优先级 & 第二优先级 AI提效与广联达RPA 前端控制引擎
// ==============================================================================

window.LB_AI_EFF_LAST_MATCHED = [];
window.LB_AI_EFF_LAST_REPORT_MD = '';

window.initLbAiEfficiency = function() {
    if (typeof window.lbAiEffLoadKb === 'function') window.lbAiEffLoadKb();
    if (typeof window.lbAiEffLoadRpaJobs === 'function') window.lbAiEffLoadRpaJobs();
};

window.switchLbAiEffPanel = function(panelId, btn) {
    document.querySelectorAll('.lb-aieff-subpanel').forEach(el => {
        el.style.display = 'none';
    });
    document.querySelectorAll('.lb-aieff-pill').forEach(b => {
        b.style.background = '#f8fafc';
        b.style.color = '#334155';
        b.style.borderColor = '#cbd5e1';
        b.style.fontWeight = '500';
    });
    const target = document.getElementById('lb-aieff-panel-' + panelId);
    if (target) target.style.display = 'block';
    if (btn) {
        btn.style.background = '#0f766e';
        btn.style.color = '#ffffff';
        btn.style.borderColor = '#0f766e';
        btn.style.fontWeight = '700';
    }
    if (panelId === 'p1_match') window.lbAiEffLoadKb();
    if (panelId === 'p2_rpa') window.lbAiEffLoadRpaJobs();
};

function _lbEsc(s) {
    return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function _lbStripMd(text) {
    if (text === null || text === undefined) return '';
    return String(text)
        .replace(/\r\n/g, '\n')
        .replace(/<!--[\s\S]*?-->/g, '')
        .replace(/<br\s*\/?>/gi, '\n')
        .replace(/^[ \t]*```[a-zA-Z0-9_-]*[ \t]*$/gm, '')
        .replace(/!\[([^\]]*)\]\([^)]+\)/g, '$1')
        .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
        .replace(/^[ \t]*#{1,6}[ \t]+/gm, '')
        .replace(/^[ \t]*>[ \t]?/gm, '')
        .replace(/^[ \t]*([-*_])\1{2,}[ \t]*$/gm, '')
        .replace(/^([ \t]*)[-*+][ \t]+/gm, '$1• ')
        .replace(/\*\*([^\n*]+?)\*\*/g, '$1')
        .replace(/__([^\n_]+?)__/g, '$1')
        .replace(/~~([^\n~]+?)~~/g, '$1')
        .replace(/`([^`\n]+?)`/g, '$1')
        .replace(/\*\*/g, '')
        .replace(/\n{3,}/g, '\n\n')
        .trim();
}

function _lbFormatInlineMd(s) {
    const codeTokens = [];
    let raw = String(s ?? '').replace(/`([^`\n]+?)`/g, (_, code) => {
        const idx = codeTokens.length;
        codeTokens.push(code);
        return `\u0000CODE${idx}\u0000`;
    });
    let html = _lbEsc(raw);
    html = html.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (_, alt, url) => {
        const cleanAlt = (alt || '').trim();
        return cleanAlt ? `<span style="color:#64748b; font-size:0.95em;">[图示：${cleanAlt}]</span>` : '';
    });
    html = html.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, url) => {
        if (/^(https?:\/\/|\/)/i.test(url)) {
            return `<a href="${url}" target="_blank" rel="noopener" style="color:#2563eb; text-decoration:underline;">${label}</a>`;
        }
        return label;
    });
    html = html.replace(/\*\*([^\n*]+?)\*\*/g, '<strong style="font-weight:700; color:#0f172a;">$1</strong>');
    html = html.replace(/__([^\n_]+?)__/g, '<strong style="font-weight:700; color:#0f172a;">$1</strong>');
    html = html.replace(/~~([^\n~]+?)~~/g, '<del style="color:#94a3b8;">$1</del>');
    html = html.replace(/(?<![0-9*])\*([^\s*\n][^\n*]*?[^\s*\n]|[^\s*\n])\*(?![0-9*])/g, '<em>$1</em>');
    html = html.replace(/\*\*/g, '');
    html = html.replace(/\u0000CODE(\d+)\u0000/g, (_, idx) => {
        const code = codeTokens[Number(idx)] ?? '';
        return `<code style="background:#f1f5f9; color:#0f172a; padding:1px 4px; border-radius:3px; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:0.92em; border:1px solid #e2e8f0;">${_lbEsc(code)}</code>`;
    });
    return html;
}

function _lbRenderMdHtml(text) {
    if (text === null || text === undefined) return '';
    const raw = String(text)
        .replace(/\r\n/g, '\n')
        .replace(/\r/g, '\n')
        .replace(/<!--[\s\S]*?-->/g, '')
        .replace(/<br\s*\/?>/gi, '\n');
    const lines = raw.split('\n');
    const out = [];
    let i = 0;

    const isTableSep = (line) => /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line || '');
    const splitTableRow = (line) => {
        let s = String(line || '').trim();
        if (s.startsWith('|')) s = s.slice(1);
        if (s.endsWith('|')) s = s.slice(0, -1);
        return s.split('|').map(c => c.trim());
    };

    while (i < lines.length) {
        const line = lines[i];
        const trimmed = line.trim();

        if (!trimmed) {
            if (out.length && out[out.length - 1] !== '<div style="height:5px;"></div>') {
                out.push('<div style="height:5px;"></div>');
            }
            i++;
            continue;
        }

        // 围栏代码块 ```lang ... ```
        if (/^```/.test(trimmed)) {
            const codeLines = [];
            i++;
            while (i < lines.length && !/^```/.test(lines[i].trim())) {
                codeLines.push(lines[i]);
                i++;
            }
            if (i < lines.length && /^```/.test(lines[i].trim())) i++;
            out.push(`<pre style="margin:6px 0; padding:8px 10px; background:#f1f5f9; border:1px solid #e2e8f0; border-radius:5px; overflow-x:auto; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:11px; line-height:1.5; color:#0f172a; white-space:pre-wrap;"><code>${_lbEsc(codeLines.join('\n'))}</code></pre>`);
            continue;
        }

        // 水平分割线 --- / *** / ___
        if (/^([-*_])\1{2,}$/.test(trimmed)) {
            out.push('<hr style="border:none; border-top:1px solid #cbd5e1; margin:8px 0;" />');
            i++;
            continue;
        }

        // 标题 # ~ ######
        const hMatch = trimmed.match(/^(#{1,6})\s+(.+)$/);
        if (hMatch) {
            const level = hMatch[1].length;
            const hText = _lbFormatInlineMd(hMatch[2]);
            const styles = {
                1: 'font-size:15px; font-weight:800; color:#0f172a; margin:10px 0 5px; padding-bottom:3px; border-bottom:1px solid #e2e8f0;',
                2: 'font-size:13.5px; font-weight:800; color:#0f172a; margin:9px 0 4px; padding-bottom:2px; border-bottom:1px dashed #e2e8f0;',
                3: 'font-size:12.5px; font-weight:800; color:#1e293b; margin:8px 0 3px;',
                4: 'font-size:12px; font-weight:700; color:#1e3a8a; margin:7px 0 3px; padding-left:6px; border-left:3px solid #3b82f6;',
                5: 'font-size:11.5px; font-weight:700; color:#334155; margin:6px 0 2px;',
                6: 'font-size:11px; font-weight:700; color:#475569; margin:5px 0 2px;',
            };
            out.push(`<div style="${styles[level] || styles[4]}">${hText}</div>`);
            i++;
            continue;
        }

        // Markdown 表格
        if (trimmed.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) {
            const headers = splitTableRow(trimmed);
            const aligns = splitTableRow(lines[i + 1]).map(cell => {
                if (cell.startsWith(':') && cell.endsWith(':')) return 'center';
                if (cell.endsWith(':')) return 'right';
                return 'left';
            });
            i += 2;
            const bodyRows = [];
            while (i < lines.length && lines[i].trim() && lines[i].includes('|')) {
                bodyRows.push(splitTableRow(lines[i]));
                i++;
            }
            const thead = `<tr>${headers.map((h, idx) => `<th style="padding:5px 8px; border:1px solid #cbd5e1; background:#f1f5f9; color:#0f172a; font-weight:700; text-align:${aligns[idx] || 'left'};">${_lbFormatInlineMd(h)}</th>`).join('')}</tr>`;
            const tbody = bodyRows.map(row => `<tr>${headers.map((_, idx) => `<td style="padding:4px 8px; border:1px solid #e2e8f0; color:#334155; text-align:${aligns[idx] || 'left'};">${_lbFormatInlineMd(row[idx] ?? '')}</td>`).join('')}</tr>`).join('');
            out.push(`<div style="overflow-x:auto; margin:6px 0;"><table style="border-collapse:collapse; width:100%; font-size:11.5px; background:#fff;"><thead>${thead}</thead><tbody>${tbody}</tbody></table></div>`);
            continue;
        }

        // 引用块 > ...
        if (/^>\s?/.test(trimmed)) {
            const qLines = [];
            while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
                qLines.push(_lbFormatInlineMd(lines[i].trim().replace(/^>\s?/, '')));
                i++;
            }
            out.push(`<blockquote style="margin:6px 0; padding:5px 10px; border-left:3px solid #38bdf8; background:#f0f9ff; color:#334155; border-radius:0 4px 4px 0;">${qLines.join('<br/>')}</blockquote>`);
            continue;
        }

        // 无序列表 - / * / +
        if (/^[ \t]*[-*+]\s+/.test(line)) {
            const items = [];
            while (i < lines.length && /^[ \t]*[-*+]\s+/.test(lines[i])) {
                const m = lines[i].match(/^[ \t]*[-*+]\s+(.+)$/);
                if (m) items.push(`<li style="margin:2px 0;">${_lbFormatInlineMd(m[1])}</li>`);
                i++;
            }
            out.push(`<ul style="margin:4px 0; padding-left:18px; list-style:disc;">${items.join('')}</ul>`);
            continue;
        }

        // 有序列表 1. / 2.
        if (/^[ \t]*\d+\.\s+/.test(line)) {
            const items = [];
            while (i < lines.length && /^[ \t]*\d+\.\s+/.test(lines[i])) {
                const m = lines[i].match(/^[ \t]*\d+\.\s+(.+)$/);
                if (m) items.push(`<li style="margin:2px 0;">${_lbFormatInlineMd(m[1])}</li>`);
                i++;
            }
            out.push(`<ol style="margin:4px 0; padding-left:20px; list-style:decimal;">${items.join('')}</ol>`);
            continue;
        }

        // 普通段落行
        out.push(`<div style="margin:2px 0;">${_lbFormatInlineMd(trimmed)}</div>`);
        i++;
    }
    return out.join('');
}

window.lbStripMd = _lbStripMd;
window.lbRenderMdHtml = _lbRenderMdHtml;
window.lbFormatInlineMd = _lbFormatInlineMd;

function _lbDownloadUrl(filePath) {
    return '/api/budget/ai_eff/download?path=' + encodeURIComponent(filePath || '');
}

const LB_GENERIC_QUOTA_SUB = '通用清单定额底座 · AI审图组价对量 · 广联达2026双机协同';

function _lbQuotaTextUsable(text) {
    const value = String(text || '').trim();
    if (!value) return false;
    return !/未注明|需答疑|MISSING|未配置|待明确/.test(value);
}

function _lbReadJobConfig(job) {
    if (!job) return {};
    if (job._lbCfg && typeof job._lbCfg === 'object') return job._lbCfg;
    let cfg = {};
    try {
        if (typeof job.config_json === 'string' && job.config_json) cfg = JSON.parse(job.config_json) || {};
        else if (job.config && typeof job.config === 'object') cfg = job.config;
    } catch (e) {
        cfg = {};
    }
    job._lbCfg = cfg;
    return cfg;
}

function _lbJobQuotaLabel(job) {
    if (!job) return '';
    const cfg = _lbReadJobConfig(job);
    const spec = job.project_spec || cfg.project_spec || {};
    const profile = spec.pricing_profile || cfg.pricing_profile || job.pricing_profile || {};
    const hit = [
        profile.quota_rule, profile.quota_lib, profile.quota_name,
        spec.quota_rule, spec.quota_lib, profile.boq_rule, spec.boq_rule,
    ].map(v => String(v || '').trim()).find(_lbQuotaTextUsable);
    return hit || '';
}

function _lbQuotaSubtitle(job) {
    const rule = _lbJobQuotaLabel(job);
    if (!rule) return LB_GENERIC_QUOTA_SUB;
    return `${rule} · AI审图组价对量 · 广联达2026双机协同`;
}

function _lbSyncTopbarContext() {
    const job = window.LB_RPA_JOBS_READY ? _lbActiveJob() : null;
    const titleEl = document.getElementById('lb-current-project-title');
    const subEl = document.getElementById('lb-current-quota-subtitle');
    const name = job ? String(job.job_name || '').trim() : '';
    const title = name ? `老程·造价管理（${name}）` : '老程·造价管理';
    if (titleEl) {
        titleEl.textContent = title;
        titleEl.title = title;
    }
    const subtitle = _lbQuotaSubtitle(job);
    if (subEl) {
        subEl.textContent = subtitle;
        subEl.title = subtitle;
    }
    const rule = _lbJobQuotaLabel(job);
    document.querySelectorAll('[data-lb-quota-slot]').forEach(el => {
        const slot = el.getAttribute('data-lb-quota-slot');
        if (slot === 'gccp') {
            el.textContent = rule ? `4步工序 · ${rule} & 总造价闭合` : '4步工序 · 官方定额库 & 总造价闭合';
        } else if (slot === 'pricing') {
            el.textContent = rule
                ? `对上按${rule}组全费用综合单价；对下同步锁定目标责任成本与分项毛利红线`
                : '对上按清单定额规则组全费用综合单价；对下同步锁定目标责任成本与分项毛利红线';
        }
    });
}
window.lbSyncTopbarContext = _lbSyncTopbarContext;

// ------------------------------------------------------------------------------
// ------------------------------------------------------------------------------
// 8900 LLM 调用失败/降级明确弹窗提示
// ------------------------------------------------------------------------------
window._lbLastLlmAlertStatus = null;
window._lbLastLlmAlertScene = '';

window._lbShowLlmAlertModal = function(llmStatus, sceneTitle) {
    if (!llmStatus || (llmStatus.ok && !llmStatus.degraded && !llmStatus.fallback_used)) return;
    window._lbLastLlmAlertStatus = llmStatus;
    window._lbLastLlmAlertScene = sceneTitle || '大模型调用';

    let modal = document.getElementById('lb-llm-alert-modal');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'lb-llm-alert-modal';
        modal.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,0.68);z-index:10090;display:none;align-items:center;justify-content:center;padding:18px;backdrop-filter:blur(2px);';
        modal.innerHTML = `
            <div style="background:#fff;border-radius:12px;width:min(620px,94vw);max-height:82vh;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 24px 60px rgba(15,23,42,0.35);">
                <div id="lb-llm-alert-hd" style="padding:12px 16px;color:#fff;display:flex;justify-content:space-between;align-items:center;gap:12px;">
                    <div id="lb-llm-alert-title" style="font-size:14.5px;font-weight:800;"></div>
                    <button type="button" id="lb-llm-alert-close" style="padding:4px 10px;border-radius:6px;background:rgba(255,255,255,0.2);color:#fff;border:none;font-size:12px;font-weight:700;cursor:pointer;">✕ 关闭</button>
                </div>
                <div id="lb-llm-alert-body" style="padding:16px 18px;overflow:auto;font-size:13px;line-height:1.65;color:#1e293b;"></div>
                <div style="padding:10px 18px;background:#f8fafc;border-top:1px solid #e2e8f0;display:flex;justify-content:flex-end;">
                    <button type="button" id="lb-llm-alert-ok" style="padding:6px 16px;border-radius:6px;background:#0f172a;color:#fff;border:none;font-size:12.5px;font-weight:700;cursor:pointer;">我知道了</button>
                </div>
            </div>
        `;
        document.body.appendChild(modal);
        modal.addEventListener('click', (e) => {
            if (e.target === modal || e.target.id === 'lb-llm-alert-close' || e.target.id === 'lb-llm-alert-ok') {
                modal.style.display = 'none';
            }
        });
        window.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && modal.style.display !== 'none') modal.style.display = 'none';
        });
    }

    const isFail = !llmStatus.ok;
    const hd = document.getElementById('lb-llm-alert-hd');
    const titleEl = document.getElementById('lb-llm-alert-title');
    const bodyEl = document.getElementById('lb-llm-alert-body');
    hd.style.background = isFail ? '#b91c1c' : '#b45309';
    titleEl.textContent = isFail
        ? `❌ 大模型调用失败（${sceneTitle || 'AI 辅助'}）`
        : `⚠️ 主模型调用异常，已自动切换备用模型（${sceneTitle || 'AI 辅助'}）`;

    const errItems = (llmStatus.errors || []).map((err) => `
        <li style="margin:4px 0;padding:6px 8px;background:#fef2f2;border:1px solid #fecaca;border-radius:6px;color:#991b1b;font-family:monospace;font-size:12px;word-break:break-all;">${_lbEsc(err)}</li>
    `).join('');

    const activeModelHtml = llmStatus.ok && llmStatus.model
        ? `<div style="margin:8px 0;padding:8px 10px;border-radius:6px;background:#f0fdf4;border:1px solid #bbf7d0;color:#166534;font-size:12.5px;">✅ 当前实际生效模型：<b>${_lbEsc(llmStatus.provider || '')}/${_lbEsc(llmStatus.model)}</b></div>`
        : `<div style="margin:8px 0;padding:8px 10px;border-radius:6px;background:#fffbeb;border:1px solid #fde68a;color:#92400e;font-size:12.5px;">ℹ️ 当前结果已降级为<b>本地纯规则引擎</b>输出，请检查本机 WorkBuddy2API（127.0.0.1:8319）或备用云端通道状态。</div>`;

    bodyEl.innerHTML = `
        <div style="font-weight:700;color:#0f172a;margin-bottom:6px;">${_lbEsc(llmStatus.summary || (isFail ? '所有大模型通道调用失败' : '主模型失败并已切换备用模型'))}</div>
        ${activeModelHtml}
        ${errItems ? `<div style="margin-top:10px;font-weight:700;font-size:12.5px;color:#475569;">失败明细：</div><ul style="list-style:none;padding:0;margin:6px 0 0 0;">${errItems}</ul>` : ''}
    `;
    modal.style.display = 'flex';
};

function _lbRenderLlmStatusBadge(llmStatus, sceneTitle) {
    if (!llmStatus) return '';
    if (!llmStatus.ok) {
        return `<button type="button" onclick="window._lbShowLlmAlertModal(window._lbLastLlmAlertStatus, window._lbLastLlmAlertScene)" style="background:#dc2626;color:#fff;border:none;padding:2px 8px;border-radius:4px;font-size:11px;font-weight:700;margin-left:6px;cursor:pointer;">❌ 大模型失败(点击查看)</button>`;
    }
    if (llmStatus.fallback_used || llmStatus.degraded) {
        return `<button type="button" onclick="window._lbShowLlmAlertModal(window._lbLastLlmAlertStatus, window._lbLastLlmAlertScene)" style="background:#d97706;color:#fff;border:none;padding:2px 8px;border-radius:4px;font-size:11px;font-weight:700;margin-left:6px;cursor:pointer;">⚠️ 已切换备用模型:${_lbEsc(llmStatus.model || '')}(详情)</button>`;
    }
    return `<span style="background:#0f766e;color:#fff;padding:1px 6px;border-radius:4px;font-size:11px;margin-left:6px;">🤖 ${_lbEsc(llmStatus.provider || '')}/${_lbEsc(llmStatus.model || '')}</span>`;
}

// ------------------------------------------------------------------------------
// P1-1: AI 审图提取做法表与建模前参数
// ------------------------------------------------------------------------------
window.lbAiEffRunSpecExtract = async function() {
    const out = document.getElementById('lb-aieff-spec-result');
    const folder = (document.getElementById('lb-aieff-spec-folder')?.value || '').trim();
    const rawText = (document.getElementById('lb-aieff-spec-text')?.value || '').trim();
    const fileInput = document.getElementById('lb-aieff-spec-files');
    const useLlm = document.getElementById('lb-aieff-spec-llm')?.checked !== false;
    const liveJobForName = (typeof _lbActiveJob === 'function') ? _lbActiveJob() : null;
    const projName = (liveJobForName && liveJobForName.job_name) ? String(liveJobForName.job_name) : '当前工程';

    if (!folder && !rawText && (!fileInput || !fileInput.files.length)) {
        alert('请上传设计说明/做法表文件，粘贴文本，或选择项目图纸文件夹！');
        return;
    }

    out.innerHTML = '<div style="padding:24px; text-align:center; color:#0f766e; font-weight:600;">⏳ AI 正在穿透解析设计说明、建筑做法表与图纸答疑风险点...</div>';
    try {
        const fd = new FormData();
        fd.append('folder_path', folder);
        fd.append('raw_text', rawText);
        fd.append('project_name', projName);
        fd.append('use_llm', useLlm ? 'true' : 'false');
        if (fileInput && fileInput.files.length) {
            for (const f of fileInput.files) fd.append('files', f);
        }
        const res = await fetch('/api/budget/ai_eff/spec_extract', { method: 'POST', body: fd });
        const data = await res.json();
        if (data.status !== 'success') {
            out.innerHTML = `<div style="padding:14px; background:#fef2f2; color:#b91c1c; border-radius:8px;">❌ ${_lbEsc(data.message)}</div>`;
            return;
        }
        if (data.llm_status) {
            window._lbShowLlmAlertModal(data.llm_status, 'AI 审图提取做法表');
        }

        const paramsHtml = (data.modeling_params || []).map(p => `
            <tr style="border-bottom:1px solid #e2e8f0;">
                <td style="padding:7px 10px;"><span style="background:#e0f2fe; color:#0369a1; padding:2px 6px; border-radius:4px; font-size:11px;">${_lbEsc(p.category)}</span></td>
                <td style="padding:7px 10px; font-weight:600; color:#1e293b;">${_lbEsc(p.param)}</td>
                <td style="padding:7px 10px; color:#0f766e; font-weight:600;">${_lbEsc(p.value)}</td>
                <td style="padding:7px 10px; color:#475569; font-size:12px;">${_lbEsc(p.gtj_setting)}</td>
            </tr>`).join('') || '<tr><td colspan="4" style="text-align:center; padding:12px; color:#94a3b8;">未检出结构/建筑核心参数</td></tr>';

        const practHtml = (data.practices || []).map(pr => `
            <tr style="border-bottom:1px solid #e2e8f0;">
                <td style="padding:7px 10px; font-weight:700; color:#0369a1; font-family:monospace;">${_lbEsc(pr.code)}</td>
                <td style="padding:7px 10px;">${_lbEsc(pr.part)}</td>
                <td style="padding:7px 10px; color:#1e293b;">${_lbEsc(pr.layers)}</td>
                <td style="padding:7px 10px; color:#64748b; font-size:12px;">${_lbEsc(pr.quota_hint)}</td>
            </tr>`).join('') || '<tr><td colspan="4" style="text-align:center; padding:12px; color:#94a3b8;">暂未识别出编号做法表（可直接粘贴做法表文本再次提取）</td></tr>';

        const warnHtml = (data.rfi_warnings || []).map(w => `
            <div style="padding:8px 12px; border-radius:6px; margin-bottom:6px; background:${w.level === '高' ? '#fef2f2' : '#fffbeb'}; border-left:3px solid ${w.level === '高' ? '#dc2626' : '#d97706'};">
                <div style="font-weight:700; font-size:12px; color:${w.level === '高' ? '#991b1b' : '#92400e'};">[${_lbEsc(w.level)}风险] ${_lbEsc(w.issue)}</div>
                <div style="font-size:12px; color:#475569; margin-top:3px;">💬 答疑建议：${_lbEsc(w.suggestion)}</div>
            </div>`).join('');

        out.innerHTML = `
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; padding:10px 14px; background:#f0fdf4; border:1px solid #86efac; border-radius:8px; margin-bottom:12px;">
                <div style="font-size:12.5px; color:#166534;">
                    ✅ 解析完成！共扫描 <b>${(data.scanned_files || []).length}</b> 份文件（${data.total_chars} 字符）｜
                    建模参数 <b>${(data.modeling_params || []).length}</b> 项 ｜ 做法表 <b>${(data.practices || []).length}</b> 条 ｜ 答疑预警 <b>${(data.rfi_warnings || []).length}</b> 条
                    ${data.llm_status ? _lbRenderLlmStatusBadge(data.llm_status, 'AI 审图提取做法表') : (data.ai_enhanced ? '<span style="background:#0f766e; color:#fff; padding:1px 6px; border-radius:4px; font-size:11px; margin-left:6px;">大模型深度增强</span>' : '')}
                </div>
                <a href="${_lbDownloadUrl(data.excel_path)}" style="padding:5px 12px; background:#0f766e; color:#fff; border-radius:6px; font-size:12px; font-weight:600; text-decoration:none;">📥 下载《建模参数与做法表.xlsx》</a>
            </div>
            <h4 style="margin:8px 0 6px; font-size:13px; color:#1e293b;">1️⃣ 广联达 GTJ/GQI 建模前核心参数清单</h4>
            <div style="overflow-x:auto; border:1px solid #e2e8f0; border-radius:8px; margin-bottom:12px;">
                <table style="width:100%; border-collapse:collapse; font-size:12.5px;">
                    <thead><tr style="background:#f1f5f9; color:#475569; text-align:left;"><th style="padding:8px 10px;">类别</th><th style="padding:8px 10px;">参数名</th><th style="padding:8px 10px;">提取值</th><th style="padding:8px 10px;">广联达建模设置建议</th></tr></thead>
                    <tbody>${paramsHtml}</tbody>
                </table>
            </div>
            <h4 style="margin:8px 0 6px; font-size:13px; color:#1e293b;">2️⃣ 建筑 / 装饰做法表拆解</h4>
            <div style="overflow-x:auto; border:1px solid #e2e8f0; border-radius:8px; margin-bottom:12px;">
                <table style="width:100%; border-collapse:collapse; font-size:12.5px;">
                    <thead><tr style="background:#f1f5f9; color:#475569; text-align:left;"><th style="padding:8px 10px;">做法编号</th><th style="padding:8px 10px;">工程部位</th><th style="padding:8px 10px;">构造层次与规格</th><th style="padding:8px 10px;">定额套用方向</th></tr></thead>
                    <tbody>${practHtml}</tbody>
                </table>
            </div>
            <h4 style="margin:8px 0 6px; font-size:13px; color:#1e293b;">3️⃣ 图纸矛盾与招标答疑预警清单</h4>
            <div>${warnHtml || '<div style="color:#64748b; font-size:12px;">暂未检出高风险矛盾项。</div>'}</div>
        `;
    } catch (e) {
        out.innerHTML = `<div style="padding:14px; background:#fef2f2; color:#b91c1c; border-radius:8px;">❌ 请求异常：${_lbEsc(e.message)}</div>`;
    }
};

// ------------------------------------------------------------------------------
// P1-2: 历史造价库 RAG + 四川定额 AI 辅助套清单/组价
// ------------------------------------------------------------------------------
window.lbAiEffLoadKb = async function() {
    const badge = document.getElementById('lb-aieff-kb-count');
    try {
        const res = await fetch('/api/budget/ai_eff/history_kb?limit=20');
        const data = await res.json();
        if (data.status === 'success' && badge) {
            badge.textContent = `企业历史造价库：已沉淀 ${data.total} 条已审结子目`;
        }
    } catch (e) {}
};

window.lbAiEffImportHistoryKb = async function() {
    const fileInput = document.getElementById('lb-aieff-kb-upload');
    const projName = (document.getElementById('lb-aieff-kb-proj')?.value || '').trim();
    if (!fileInput || !fileInput.files.length) {
        alert('请先选择一份公司历年已审结的 GCCP/宏业/清单 Excel 文件！');
        return;
    }
    const fd = new FormData();
    fd.append('file', fileInput.files[0]);
    fd.append('project_name', projName);
    try {
        const res = await fetch('/api/budget/ai_eff/history_kb', { method: 'POST', body: fd });
        const data = await res.json();
        if (data.status === 'success') {
            alert(`✅ 成功清洗入库 ${data.inserted} 条历史造价子目（项目：${data.project_name}）！`);
            fileInput.value = '';
            window.lbAiEffLoadKb();
        } else {
            alert('❌ 入库失败：' + data.message);
        }
    } catch (e) {
        alert('❌ 请求异常：' + e.message);
    }
};

window.lbAiEffRunMatchBoq = async function() {
    const out = document.getElementById('lb-aieff-match-result');
    const fileInput = document.getElementById('lb-aieff-match-file');
    const rawLines = (document.getElementById('lb-aieff-match-lines')?.value || '').trim();
    if (!rawLines && (!fileInput || !fileInput.files.length)) {
        alert('请上传待组价的工程量清单 Excel，或在下方粘贴清单项！');
        return;
    }
    const quotaLabel = _lbJobQuotaLabel((typeof _lbActiveJob === 'function') ? _lbActiveJob() : null) || '官方定额库';
    out.innerHTML = `<div style="padding:24px; text-align:center; color:#0f766e; font-weight:600;">⏳ 正在检索企业历史造价库 + ${_lbEsc(quotaLabel)} + 市场底牌库进行智能匹配...</div>`;
    try {
        const fd = new FormData();
        fd.append('raw_lines', rawLines);
        fd.append('project_name', 'AI智能组价项目');
        if (fileInput && fileInput.files.length) fd.append('file', fileInput.files[0]);
        const res = await fetch('/api/budget/ai_eff/match_boq', { method: 'POST', body: fd });
        const data = await res.json();
        if (data.status !== 'success') {
            out.innerHTML = `<div style="padding:14px; background:#fef2f2; color:#b91c1c; border-radius:8px;">❌ ${_lbEsc(data.message)}</div>`;
            return;
        }
        window.LB_AI_EFF_LAST_MATCHED = data.results || [];
        const rowsHtml = window.LB_AI_EFF_LAST_MATCHED.map((r, i) => `
            <tr style="border-bottom:1px solid #e2e8f0;">
                <td style="padding:7px 8px; color:#64748b;">${i + 1}</td>
                <td style="padding:7px 8px; font-weight:600; color:#1e293b;">${_lbEsc(r.boq_name)}<div style="font-size:11px; color:#64748b; font-weight:400;">${_lbEsc(r.feature)}</div></td>
                <td style="padding:7px 8px; text-align:center;">${r.qty} ${_lbEsc(r.unit)}</td>
                <td style="padding:7px 8px; font-family:monospace; color:#0f766e; font-weight:700;">${_lbEsc(r.quota_code)}</td>
                <td style="padding:7px 8px;">${_lbEsc(r.quota_name)} <span style="font-size:11px; color:#0284c7;">(系数 ${r.conversion_ratio})</span></td>
                <td style="padding:7px 8px; text-align:right; font-weight:700; color:#0f766e;">¥${Number(r.est_unit_price || 0).toFixed(2)}</td>
                <td style="padding:7px 8px; text-align:right; font-weight:700; color:#1e293b;">¥${Number(r.est_total || 0).toLocaleString('zh-CN', {minimumFractionDigits:2})}</td>
                <td style="padding:7px 8px; text-align:center;">
                    <span style="padding:2px 6px; border-radius:4px; font-size:11px; font-weight:600; background:${r.confidence >= 70 ? '#dcfce7' : (r.confidence >= 45 ? '#fef3c7' : '#fee2e2')}; color:${r.confidence >= 70 ? '#166534' : (r.confidence >= 45 ? '#92400e' : '#991b1b')};">${r.confidence}%</span>
                    <div style="font-size:10px; color:#64748b; margin-top:2px;">${_lbEsc(r.match_source)}</div>
                </td>
            </tr>`).join('');

        out.innerHTML = `
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; padding:10px 14px; background:#f0fdf4; border:1px solid #86efac; border-radius:8px; margin-bottom:12px;">
                <div style="font-size:12.5px; color:#166534;">
                    ✅ 匹配完成：共 <b>${data.total_items}</b> 项（历史库命中 <b>${data.kb_hits}</b> 项 ｜ ${_lbEsc(quotaLabel)}命中 <b>${data.quota_hits}</b> 项）｜ 测算总价 <b style="font-size:14px;">¥${Number(data.total_est_amount || 0).toLocaleString('zh-CN', {minimumFractionDigits:2})}</b>
                </div>
                <div style="display:flex; gap:8px;">
                    <button onclick="window.lbAiEffApplyMatchedToProject()" style="padding:5px 12px; background:#0284c7; color:#fff; border:none; border-radius:6px; font-size:12px; font-weight:600; cursor:pointer;">🚀 一键写入当前项目组价台</button>
                    <a href="${_lbDownloadUrl(data.excel_path)}" style="padding:5px 12px; background:#0f766e; color:#fff; border-radius:6px; font-size:12px; font-weight:600; text-decoration:none;">📥 下载《AI智能组价底稿.xlsx》</a>
                </div>
            </div>
            <div style="overflow-x:auto; border:1px solid #e2e8f0; border-radius:8px; max-height:440px; overflow-y:auto;">
                <table style="width:100%; border-collapse:collapse; font-size:12.5px;">
                    <thead><tr style="background:#f1f5f9; color:#475569; text-align:left; position:sticky; top:0;">
                        <th style="padding:8px;">#</th><th style="padding:8px;">清单名称/特征</th><th style="padding:8px; text-align:center;">工程量</th>
                        <th style="padding:8px;">推荐定额号</th><th style="padding:8px;">推荐定额与折算</th><th style="padding:8px; text-align:right;">参考单价</th>
                        <th style="padding:8px; text-align:right;">测算合价</th><th style="padding:8px; text-align:center;">置信度/来源</th>
                    </tr></thead>
                    <tbody>${rowsHtml}</tbody>
                </table>
            </div>
        `;
    } catch (e) {
        out.innerHTML = `<div style="padding:14px; background:#fef2f2; color:#b91c1c; border-radius:8px;">❌ 请求异常：${_lbEsc(e.message)}</div>`;
    }
};

window.lbAiEffApplyMatchedToProject = async function() {
    if (!window.LB_AI_EFF_LAST_MATCHED.length) return;
    if (!confirm(`确定将这 ${window.LB_AI_EFF_LAST_MATCHED.length} 条 AI 组价结果批量写入当前项目组价台吗？`)) return;
    try {
        const res = await fetch('/api/budget/ai_eff/apply_matched', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ project_id: window.CURRENT_PROJECT_ID || 1, items: window.LB_AI_EFF_LAST_MATCHED })
        });
        const data = await res.json();
        if (data.status === 'success') {
            alert(`✅ 已写入 ${data.added_boq} 条清单项及 ${data.added_quota} 条定额子目！可前往【🚀 标前测算与组价】页签查看。`);
            if (typeof window.loadBoqItems === 'function') window.loadBoqItems();
        } else {
            alert('❌ 写入失败：' + data.message);
        }
    } catch (e) {
        alert('❌ 写入异常：' + e.message);
    }
};

// ------------------------------------------------------------------------------
// P1-3: 甲乙双版 AI 自动对量 & 指标体检
// ------------------------------------------------------------------------------
window.lbAiEffRunCompare = async function() {
    const out = document.getElementById('lb-aieff-compare-result');
    const fileA = document.getElementById('lb-aieff-cmp-a');
    const fileB = document.getElementById('lb-aieff-cmp-b');
    if (!fileA?.files?.length || !fileB?.files?.length) {
        alert('请同时上传 A版（甲方控制价/审定版）和 B版（乙方送审/投标版）两份 Excel！');
        return;
    }
    out.innerHTML = '<div style="padding:24px; text-align:center; color:#0f766e; font-weight:600;">⏳ 正在自动对齐甲乙双版工程量与单价、排查增漏项、进行单方造价体检并撰写审核报告初稿...</div>';
    try {
        const fd = new FormData();
        fd.append('file_a', fileA.files[0]);
        fd.append('file_b', fileB.files[0]);
        fd.append('label_a', document.getElementById('lb-aieff-cmp-label-a')?.value || '甲方控制价/审定版');
        fd.append('label_b', document.getElementById('lb-aieff-cmp-label-b')?.value || '乙方送审/投标版');
        fd.append('building_area', document.getElementById('lb-aieff-cmp-area')?.value || '0');
        fd.append('project_type', document.getElementById('lb-aieff-cmp-type')?.value || '精装办公');
        fd.append('use_llm', 'true');

        const res = await fetch('/api/budget/ai_eff/compare_boq', { method: 'POST', body: fd });
        const data = await res.json();
        if (data.status !== 'success') {
            out.innerHTML = `<div style="padding:14px; background:#fef2f2; color:#b91c1c; border-radius:8px;">❌ ${_lbEsc(data.message)}</div>`;
            return;
        }
        if (data.llm_status) {
            window._lbShowLlmAlertModal(data.llm_status, '甲乙双版对量与AI总工建议');
        }
        window.LB_AI_EFF_LAST_REPORT_MD = data.report_md || '';

        const healthHtml = (data.health_checks || []).map(h => {
            const isRed = h.level.includes('高') || h.level.includes('预警');
            return `<div style="flex:1; min-width:210px; padding:10px 12px; border-radius:8px; background:${isRed ? '#fef2f2' : '#f0fdf4'}; border:1px solid ${isRed ? '#fecaca' : '#bbf7d0'};">
                <div style="font-size:11.5px; color:#475569; font-weight:600;">${_lbEsc(h.metric)}</div>
                <div style="font-size:14px; font-weight:700; color:${isRed ? '#b91c1c' : '#15803d'}; margin:3px 0;">${_lbEsc(h.value_b)}</div>
                <div style="font-size:11px; color:#64748b;">基准：${_lbEsc(h.benchmark)}</div>
            </div>`;
        }).join('');

        const rowsHtml = (data.top_disputes || []).map((x, idx) => {
            const bg = Math.abs(x.amount_diff) >= 10000 || x.status.includes('多报') || x.status.includes('漏项') ? '#fef2f2' : (Math.abs(x.amount_diff) >= 1000 ? '#fffbeb' : '#fff');
            return `<tr style="border-bottom:1px solid #e2e8f0; background:${bg};">
                <td style="padding:7px 8px;">${idx + 1}</td>
                <td style="padding:7px 8px; font-weight:600; color:#1e293b;">${_lbEsc(x.name)}</td>
                <td style="padding:7px 8px; text-align:right;">${x.qty_a} → ${x.qty_b}</td>
                <td style="padding:7px 8px; text-align:right;">¥${x.total_a.toLocaleString('zh-CN', {minimumFractionDigits:2})}</td>
                <td style="padding:7px 8px; text-align:right;">¥${x.total_b.toLocaleString('zh-CN', {minimumFractionDigits:2})}</td>
                <td style="padding:7px 8px; text-align:right; font-weight:700; color:${x.amount_diff > 0 ? '#dc2626' : '#059669'};">${x.amount_diff >= 0 ? '+' : ''}¥${x.amount_diff.toLocaleString('zh-CN', {minimumFractionDigits:2})}</td>
                <td style="padding:7px 8px; text-align:center;"><span style="padding:2px 6px; border-radius:4px; font-size:11px; background:#e2e8f0; color:#334155;">${_lbEsc(x.status)}</span></td>
            </tr>`;
        }).join('');

        out.innerHTML = `
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; padding:10px 14px; background:#eff6ff; border:1px solid #bfdbfe; border-radius:8px; margin-bottom:12px;">
                <div style="font-size:13px; color:#1e3a8a;">
                    ⚖️ A版总额 <b>¥${data.sum_a.toLocaleString('zh-CN', {minimumFractionDigits:2})}</b> ｜ B版总额 <b>¥${data.sum_b.toLocaleString('zh-CN', {minimumFractionDigits:2})}</b> ｜ 净差额 <b style="color:${data.net_diff > 0 ? '#dc2626' : '#059669'};">${data.net_diff >= 0 ? '+' : ''}¥${data.net_diff.toLocaleString('zh-CN', {minimumFractionDigits:2})} (${data.audit_cut_rate}%)</b>
                    ${_lbRenderLlmStatusBadge(data.llm_status, '甲乙双版对量与AI总工建议')}
                </div>
                <div style="display:flex; gap:8px;">
                    <button onclick="window.lbAiEffCopyReport()" style="padding:5px 12px; background:#0284c7; color:#fff; border:none; border-radius:6px; font-size:12px; font-weight:600; cursor:pointer;">📋 复制审核报告初稿</button>
                    <a href="${_lbDownloadUrl(data.excel_path)}" style="padding:5px 12px; background:#0f766e; color:#fff; border-radius:6px; font-size:12px; font-weight:600; text-decoration:none;">📥 下载《红黄标色对量核对表.xlsx》</a>
                </div>
            </div>
            <div style="display:flex; gap:10px; flex-wrap:wrap; margin-bottom:12px;">${healthHtml}</div>
            <h4 style="margin:6px 0; font-size:13px; color:#1e293b;">🔥 Top 争议项明细（按绝对金额差降序）</h4>
            <div style="overflow-x:auto; border:1px solid #e2e8f0; border-radius:8px; max-height:340px; overflow-y:auto; margin-bottom:12px;">
                <table style="width:100%; border-collapse:collapse; font-size:12px;">
                    <thead><tr style="background:#f1f5f9; color:#475569; text-align:left; position:sticky; top:0;">
                        <th style="padding:8px;">#</th><th style="padding:8px;">项目名称</th><th style="padding:8px; text-align:right;">工程量(A→B)</th>
                        <th style="padding:8px; text-align:right;">A版合价</th><th style="padding:8px; text-align:right;">B版合价</th>
                        <th style="padding:8px; text-align:right;">金额差(B-A)</th><th style="padding:8px; text-align:center;">定性</th>
                    </tr></thead>
                    <tbody>${rowsHtml}</tbody>
                </table>
            </div>
            <h4 style="margin:6px 0; font-size:13px; color:#1e293b;">📝 工程造价对量审核报告（AI初稿）</h4>
            <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:12px 14px; font-size:12px; line-height:1.65; color:#334155; max-height:280px; overflow-y:auto;">${_lbRenderMdHtml(data.report_md)}</div>
        `;
    } catch (e) {
        out.innerHTML = `<div style="padding:14px; background:#fef2f2; color:#b91c1c; border-radius:8px;">❌ 请求异常：${_lbEsc(e.message)}</div>`;
    }
};

window.lbAiEffCopyReport = function() {
    if (!window.LB_AI_EFF_LAST_REPORT_MD) return;
    navigator.clipboard.writeText(_lbStripMd(window.LB_AI_EFF_LAST_REPORT_MD)).then(() => alert('✅ 已复制《审核报告初稿》到剪贴板！'));
};

// ------------------------------------------------------------------------------
// P2-1: CAD 自动拆图洗图 & 广联达导图预处理
// ------------------------------------------------------------------------------
window.lbAiEffRunCadWash = async function() {
    const out = document.getElementById('lb-aieff-cad-result');
    const folder = (document.getElementById('lb-aieff-cad-folder')?.value || '').trim();
    const fileInput = document.getElementById('lb-aieff-cad-files');
    const removeJunk = document.getElementById('lb-aieff-cad-junk')?.checked !== false;
    const renameLayers = document.getElementById('lb-aieff-cad-rename')?.checked !== false;

    if (!folder && (!fileInput || !fileInput.files.length)) {
        alert('请选择项目图纸文件夹或上传 DXF/DWG/PDF 图纸文件！');
        return;
    }
    out.innerHTML = '<div style="padding:24px; text-align:center; color:#0f766e; font-weight:600;">⏳ 正在执行图纸专业拆图、杂图参照隔离与 DXF 矢量图层洗图...</div>';
    try {
        const fd = new FormData();
        fd.append('folder_path', folder);
        fd.append('remove_junk', removeJunk ? 'true' : 'false');
        fd.append('rename_layers', renameLayers ? 'true' : 'false');
        if (fileInput && fileInput.files.length) {
            for (const f of fileInput.files) fd.append('files', f);
        }
        const res = await fetch('/api/budget/ai_eff/cad_wash', { method: 'POST', body: fd });
        const data = await res.json();
        if (data.status !== 'success') {
            out.innerHTML = `<div style="padding:14px; background:#fef2f2; color:#b91c1c; border-radius:8px;">❌ ${_lbEsc(data.message)}</div>`;
            return;
        }
        const bucketCards = Object.entries(data.bucket_summary || {}).map(([k, v]) => `
            <div style="flex:1; min-width:140px; padding:8px 10px; border-radius:8px; background:${k.startsWith('99') ? '#fef2f2' : '#f8fafc'}; border:1px solid ${k.startsWith('99') ? '#fecaca' : '#e2e8f0'};">
                <div style="font-size:11px; color:#64748b;">${_lbEsc(k)}</div>
                <div style="font-size:17px; font-weight:700; color:${k.startsWith('99') ? '#dc2626' : '#0f766e'};">${v} 份</div>
            </div>`).join('');

        const detailRows = (data.details || []).slice(0, 80).map(r => `
            <tr style="border-bottom:1px solid #e2e8f0;">
                <td style="padding:6px 8px; font-weight:600; color:#1e293b;">${_lbEsc(r.file_name)}</td>
                <td style="padding:6px 8px; text-align:center;"><span style="background:#e0f2fe; color:#0369a1; padding:1px 6px; border-radius:4px; font-size:11px;">${_lbEsc(r.ext)}</span></td>
                <td style="padding:6px 8px; font-size:12px;">${_lbEsc(r.bucket)}</td>
                <td style="padding:6px 8px; font-size:12px; color:#0f766e;">${_lbEsc(r.action)}</td>
                <td style="padding:6px 8px; font-size:11.5px; color:#64748b;">${_lbEsc(r.wash_note)} (${r.size_kb} KB)</td>
            </tr>`).join('');

        out.innerHTML = `
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; padding:10px 14px; background:#f0fdf4; border:1px solid #86efac; border-radius:8px; margin-bottom:12px;">
                <div style="font-size:12.5px; color:#166534;">
                    ✅ 洗图拆图完成！共处理 <b>${data.total_files}</b> 份图纸（隔离杂图/参照 <b>${data.isolated_junk_count}</b> 份 ｜ DXF矢量洗净 <b>${data.dxf_washed_count}</b> 份）
                    <div style="font-size:11px; color:#475569; margin-top:2px; font-family:monospace;">📁 广联达规范导图包目录：${_lbEsc(data.pack_dir)}</div>
                </div>
                <div style="display:flex; gap:8px;">
                    <a href="${_lbDownloadUrl(data.excel_path)}" style="padding:5px 12px; background:#0f766e; color:#fff; border-radius:6px; font-size:12px; font-weight:600; text-decoration:none;">📥 下载《洗图清单.xlsx》</a>
                    <a href="${_lbDownloadUrl(data.oda_script_path)}" style="padding:5px 12px; background:#0284c7; color:#fff; border-radius:6px; font-size:12px; font-weight:600; text-decoration:none;">⚙️ 下载 DWG→DXF 批转脚本</a>
                </div>
            </div>
            <div style="display:flex; gap:8px; flex-wrap:wrap; margin-bottom:12px;">${bucketCards}</div>
            <div style="overflow-x:auto; border:1px solid #e2e8f0; border-radius:8px; max-height:340px; overflow-y:auto;">
                <table style="width:100%; border-collapse:collapse; font-size:12px;">
                    <thead><tr style="background:#f1f5f9; color:#475569; text-align:left; position:sticky; top:0;">
                        <th style="padding:8px;">文件名</th><th style="padding:8px; text-align:center;">格式</th>
                        <th style="padding:8px;">归类目录</th><th style="padding:8px;">预处理动作</th><th style="padding:8px;">备注</th>
                    </tr></thead>
                    <tbody>${detailRows}</tbody>
                </table>
            </div>
        `;
    } catch (e) {
        out.innerHTML = `<div style="padding:14px; background:#fef2f2; color:#b91c1c; border-radius:8px;">❌ 请求异常：${_lbEsc(e.message)}</div>`;
    }
};

// ------------------------------------------------------------------------------
// P2-2: 广联达分专业 SOP 闯关状态机 & 逐步硬门禁质检看板
// ------------------------------------------------------------------------------
window.LB_SOP_WORKFLOWS = {};
window.LB_RPA_JOBS_CACHE = [];
window.LB_ACTIVE_WF_KEY = 'GTJ_SOP_V1';

window.lbOnRpaSwChange = function(swVal) {
    const map = {
        'GTJ2026': 'GTJ_SOP_V1',
        '四川宏业N10': 'HY_SOP_V1',
        'GDQ2026': 'GDQ_SOP_V1',
        'GQI2026': 'GQI_SOP_V1',
        'GMA2026': 'GMA_SOP_V1',
        '四川GCCP6.0': 'GCCP_SOP_V1',
        '广联达2026全家桶': 'CORE_DIAG'
    };
    if (map[swVal]) {
        window.lbSelectSopWorkflow(map[swVal]);
    }
};

window.lbSelectSopWorkflow = function(wfKey) {
    const changed = window.LB_ACTIVE_WF_KEY && window.LB_ACTIVE_WF_KEY !== (wfKey || 'GTJ_SOP_V1');
    window.LB_ACTIVE_WF_KEY = wfKey || 'GTJ_SOP_V1';
    if (changed) {
        // 切换专业：重置步骤选中态并收起底部详情
        window.LB_ACTIVE_SOP_STEP_IDX = null;
        const detail = document.getElementById('lb-sop-step-detail');
        if (detail) detail.style.display = 'none';
    }
    const tplSel = document.getElementById('lb-aieff-rpa-tpl');
    if (tplSel && tplSel.value !== window.LB_ACTIVE_WF_KEY) {
        tplSel.value = window.LB_ACTIVE_WF_KEY;
    }
    const wf = window.LB_SOP_WORKFLOWS[window.LB_ACTIVE_WF_KEY];
    const swSel = document.getElementById('lb-aieff-rpa-sw');
    if (wf && swSel && wf.software) {
        swSel.value = wf.software;
    }
    document.querySelectorAll('[data-wf-card]').forEach(el => {
        const active = el.getAttribute('data-wf-card') === window.LB_ACTIVE_WF_KEY;
        el.style.border = active ? '2px solid #0f766e' : '1px solid #cbd5e1';
        el.style.background = active ? '#f0fdf4' : '#ffffff';
    });
    window.lbRenderSopPreview(window.LB_ACTIVE_WF_KEY);
};

window.LB_ACTIVE_SOP_STEP_IDX = window.LB_ACTIVE_SOP_STEP_IDX || null;

function _lbIsEngineeringJob(job) {
    if (!job) return false;
    if (String(job.current_step || '') === 'SELF_UPDATE') return false;
    if (String(job.workflow_key || '') === 'WORKER_SELF_UPDATE') return false;
    return true;
}

function _lbEngineeringJobs() {
    return (window.LB_RPA_JOBS_CACHE || []).filter(_lbIsEngineeringJob);
}

function _lbHdPdfCount(job) {
    const direct = job && job.hd_pdfs;
    if (Array.isArray(direct) && direct.length) return direct.length;
    const nested = job && job.project_spec && job.project_spec.hd_pdfs;
    return Array.isArray(nested) ? nested.length : 0;
}

function _lbEnsureActiveEngineeringJob() {
    const jobs = _lbEngineeringJobs();
    const current = jobs.find(j => Number(j.id) === Number(window.LB_ACTIVE_JOB_ID));
    if (current) return current;
    // 维护任务已剔除。无已选工程时，打开最新一条已有高清 PDF 的工程，
    // 避免空目录反测（0 份 PDF）盖住正测成果。
    const withPdf = jobs.find(j => _lbHdPdfCount(j) > 0);
    const pick = withPdf || jobs[0] || null;
    window.LB_ACTIVE_JOB_ID = pick ? pick.id : null;
    return pick;
}

function _lbJobStatusIcon(j) {
    const st = String((j && j.status) || '').toLowerCase();
    if (st === 'running') return '🔄';
    if (st === 'queued') return '⏳';
    if (st === 'ready') return '✅';
    if (st === 'blocked' || st === 'error') return '🛑';
    if (st === 'completed') return '🎉';
    if (st === 'script_done' || st === 'done') return '🟠';
    return '⚪';
}

function _lbJobStatusBadge(j) {
    // ROADMAP_8900 P0-2：优先展示三段可信度，而不是原始 status
    if (j && j.trust_label && j.trust_level !== 'not_started') {
        const st0 = String(j.status || '').toLowerCase();
        if (st0 === 'running' || st0 === 'queued') return st0 === 'running' ? '🔄 运行中' : '⏳ 排队中';
        return j.trust_label + (j.status_inflated ? ' ⚠️状态虚高' : '');
    }
    const st = String((j && j.status) || '').toLowerCase();
    if (st === 'running') return '🔄 运行中';
    if (st === 'queued') return '⏳ 排队中';
    if (st === 'ready') return '✅ 已就绪';
    if (st === 'blocked' || st === 'error') return '🛑 阻塞';
    if (st === 'completed') return '🎉 已完成';
    return '⚪ 待命';
}

function _lbRenderWorkbenchJobSelect() {
    const sel = document.getElementById('lb-workbench-job-select');
    if (!sel) return;
    const job = _lbEnsureActiveEngineeringJob();
    const jobs = _lbEngineeringJobs();
    const cur = job ? String(job.id) : '';
    sel.innerHTML = jobs.length
        ? jobs.map(j => {
            const icon = _lbJobStatusIcon(j);
            const metaParts = [];
            if (j.software) metaParts.push(j.software);
            if (j.current_step) metaParts.push(j.current_step);
            const metaStr = metaParts.length ? `（${_lbEsc(metaParts.join(' · '))}）` : '';
            const nameStr = _lbEsc(j.job_name || '未命名工程');
            return `<option value="${j.id}"${String(j.id) === cur ? ' selected' : ''}>${icon} ${nameStr}${metaStr}</option>`;
        }).join('')
        : '<option value="">暂无工程任务</option>';
    if (cur) sel.value = cur;
    _lbSyncTopbarContext();
}

function _lbActiveJob() {
    return _lbEnsureActiveEngineeringJob();
}

function _lbStepStatusLabel(st) {
    if (st === 'pass') return '已通过';
    if (st === 'blocked' || st === 'error') return '已拦截';
    if (st === 'running' || st === 'queued') return '进行中';
    return '待命';
}

window.lbToggleNewJobForm = function() {
    const el = document.getElementById('lb-new-job-form');
    if (!el) return;
    el.style.display = (el.style.display === 'none' || !el.style.display) ? 'block' : 'none';
};

window.lbSyncWorkflowBySoftware = function(sw) {
    const map = {
        GTJ2026: 'GTJ_SOP_V1',
        GQI2026: 'GQI_SOP_V1',
        GDQ2026: 'GDQ_SOP_V1',
        GMA2026: 'GMA_SOP_V1',
        '四川GCCP6.0': 'GCCP_SOP_V1',
        '四川宏业N10': 'HY_SOP_V1',
    };
    const key = map[sw] || 'GTJ_SOP_V1';
    const tpl = document.getElementById('lb-aieff-rpa-tpl');
    if (tpl) tpl.value = key;
    if (window.LB_SOP_WORKFLOWS && window.LB_SOP_WORKFLOWS[key]) {
        window.lbSelectSopWorkflow(key);
    }
};

window.lbOnSoftwareSelectChange = function(sw) {
    const swEl = document.getElementById('lb-aieff-rpa-sw');
    if (swEl && sw) swEl.value = sw;
    window.lbSyncWorkflowBySoftware(sw);
};

window.lbWorkbenchSelectJob = function(id) {
    window.LB_ACTIVE_JOB_ID = id ? Number(id) : null;
    const sel = document.getElementById('lb-workbench-job-select');
    if (sel) sel.value = id ? String(id) : '';
    const job = _lbActiveJob();
    if (job && job.workflow_key && window.LB_SOP_WORKFLOWS && window.LB_SOP_WORKFLOWS[job.workflow_key]) {
        window.LB_ACTIVE_WF_KEY = job.workflow_key;
    }
    window.lbRenderWorkbenchTaskbar();
    window.lbRenderSopPreview(window.LB_ACTIVE_WF_KEY || 'GTJ_SOP_V1');
    _lbSyncTopbarContext();
};

window.lbWorkbenchDeleteCurrentJob = async function() {
    const job = _lbActiveJob();
    if (!job || !job.id) {
        const tip = '当前未选中任何工程任务';
        if (window.showToast) window.showToast(tip, 'warning');
        else alert(tip);
        return;
    }
    const jobId = job.id;
    const jobName = job.job_name || `工程任务`;
    if (!confirm(`确定要彻底删除工程任务「${jobName}」吗？\n删除后不可恢复。`)) {
        return;
    }

    const delBtn = document.getElementById('lb-workbench-del-job-btn');
    const oldText = delBtn ? delBtn.textContent : '🗑️ 删除';
    if (delBtn) {
        delBtn.disabled = true;
        delBtn.textContent = '⏳ 删除中...';
    }

    try {
        const res = await fetch(`/api/budget/ai_eff/rpa_jobs/${jobId}`, {
            method: 'DELETE',
        });
        const data = await res.json();
        if (data && data.status === 'success') {
            window.LB_ACTIVE_JOB_ID = null;
            const tipMsg = `✅ 已成功删除工程任务「${jobName}」`;
            if (window.showToast) window.showToast(tipMsg, 'success');
            else alert(tipMsg);
            await window.lbAiEffLoadRpaJobs();
            const jobs = _lbEngineeringJobs();
            if (jobs.length > 0) {
                window.lbWorkbenchSelectJob(jobs[0].id);
            } else {
                window.lbWorkbenchSelectJob(null);
            }
        } else {
            const errTip = '删除失败：' + ((data && data.message) || '未知错误');
            if (window.showToast) window.showToast(errTip, 'error');
            else alert(errTip);
        }
    } catch (e) {
        const errTip = '删除请求异常：' + (e ? e.message : e);
        if (window.showToast) window.showToast(errTip, 'error');
        else alert(errTip);
    } finally {
        if (delBtn) {
            delBtn.disabled = false;
            delBtn.textContent = oldText;
        }
    }
};

// ===== 钢筋口径统一取数口：GTJ2026 F9 原生实测 + 22G101 平法补算 + 剪力墙墙身 =====
// 为什么必须有这一个函数：钢筋吨位现在有三个来源（GTJ 原生 / 22G101 平法补算 /
// 剪力墙墙身构造补算），前端每一处展示都必须走同一口径，否则「看板显示 111.9 t、
// 清单显示 45.1 t」这种自相矛盾的数字会直接毁掉交付物的可信度。这里只做**取数与降级**，
// 不做任何计算。
//   - 数据源优先级：任务 config_json.gfc_takeoff.rebar_supplement（补算引擎落库结果）
//     + config_json.gfc_takeoff.shear_wall_resolved（剪力墙补算落库结果）
//   - 补算缺失/失败 → 安全降级为纯 GTJ 原生值，hasSupplement=false，绝不报错
//   - 防双算：若 rebar_supplement 里已经带了 shear_wall_rebar_t（后端已合并），
//     这里一个数都不再加 —— 否则墙筋会被计两遍。
function _lbRebarSplit(cfg, qty) {
    const tk = (cfg || {}).gfc_takeoff || {};
    const q = qty || tk.qty_summary || {};
    const sup = tk.rebar_supplement || null;
    const sw = tk.shear_wall_resolved || null;
    const nativeT = Number(q.rebar_t || (Number(q.rebar_kg || 0) / 1000) || 0);
    const ok = sup && sup.status === 'success';
    const native = ok ? Number(sup.gtj_native_rebar_t || nativeT) : nativeT;
    let supplement = ok ? Number(sup.supplement_rebar_t || 0) : 0;
    // 剪力墙墙身分布筋：由 shear_wall_supplement 按 22G101 构造最小配筋率算出。
    // 它不属于柱/板/独基那套补算，必须单独并入总吨位，否则框剪结构的墙筋凭空消失
    // （德沁苑 1 区 55.670 t，占全楼钢筋 10.8%）。
    const swOk = sw && sw.status === 'success' && sw.triggered;
    const swRebarT = swOk ? Number(sw.rebar_t || 0) : 0;
    const alreadyMerged = ok && Number(sup.shear_wall_rebar_t || 0) > 0;
    const swAdded = (swRebarT > 0 && !alreadyMerged) ? swRebarT : 0;
    supplement += swAdded;
    const total = ok
        ? Number(sup.total_rebar_t || 0) + swAdded
        : (nativeT + swAdded);
    const pct = (v) => (total > 0 ? (v / total * 100) : 0);
    const breakdown = (ok && Array.isArray(sup.breakdown)) ? sup.breakdown.slice() : [];
    // 逐构件 pill 栏补出「剪力墙」项：让交付物上看得出这 55.67 t 从哪来。
    if (swAdded > 0) {
        const d = (sw && sw.rebar_detail) || {};
        breakdown.push({
            category: 'shear_wall',
            category_label: '剪力墙墙身',
            element_count: Number(sw.segments || 0),
            supplement_t: swAdded,
            skipped_by_native: false,
            formula_summary: String(d.basis || sw.formula
                || 'GB50011 §11.4.12 / 22G101-1 墙身分布筋构造最小配筋率 ρ=0.50%'),
        });
    }
    return {
        hasSupplement: (!!ok && supplement > 0) || swAdded > 0,
        nativeT, native, supplement, total,
        shearWallT: swAdded,
        nativePct: ok && sup.native_share_pct != null ? Number(sup.native_share_pct) : pct(native),
        supplementPct: ok && sup.supplement_share_pct != null
            ? (total > 0 ? supplement / total * 100 : 0)
            : pct(supplement),
        scope: (ok && Array.isArray(sup.native_scope)) ? sup.native_scope : [],
        scopeSource: (ok && sup.native_scope_source) || '',
        scopeAssumed: !!(ok && sup.native_scope_assumed),
        breakdown,
        warnings: (ok && Array.isArray(sup.warnings)) ? sup.warnings : [],
        engine: (ok && sup.engine_version) || '',
        kgPerM2: ok && sup.rebar_kg_per_m2 != null ? Number(sup.rebar_kg_per_m2) : null,
        buildingArea: ok && sup.building_area_m2 != null ? Number(sup.building_area_m2) : null,
        standard: (ok && sup.standard) || '',
        fingerprint: (ok && sup.fingerprint) || '',
    };
}

// 后端 API 返回的 rebar_source（snake_case，resolve_total_rebar_t 结构）→ 前端统一结构。
// 造价汇总接口与体检接口都用它，保证两个卡片的钢筋口径跟看板完全一致。
function _lbRebarSplitFromApi(rs) {
    if (!rs || rs.total_rebar_t == null) return null;
    const native = Number(rs.gtj_native_rebar_t || 0);
    const supplement = Number(rs.supplement_rebar_t || 0);
    const total = Number(rs.total_rebar_t || (native + supplement));
    if (!(total > 0)) return null;
    const pct = (v) => (total > 0 ? (v / total * 100) : 0);
    const byCat = (rs.by_category_t && typeof rs.by_category_t === 'object') ? rs.by_category_t : {};
    return {
        hasSupplement: !!rs.has_supplement && supplement > 0,
        native, supplement, total,
        nativePct: rs.native_share_pct != null ? Number(rs.native_share_pct) : pct(native),
        supplementPct: rs.supplement_share_pct != null ? Number(rs.supplement_share_pct) : pct(supplement),
        scope: Array.isArray(rs.native_scope) ? rs.native_scope : [],
        scopeSource: rs.native_scope_source || '',
        scopeAssumed: !!rs.native_scope_assumed,
        breakdown: [], warnings: [],
        byCategory: byCat,
        foundationT: rs.foundation_rebar_t != null
            ? Number(rs.foundation_rebar_t) : Number(byCat.foundation || 0),
        engine: rs.engine_version || '',
        kgPerM2: rs.rebar_kg_per_m2 != null ? Number(rs.rebar_kg_per_m2) : null,
        buildingArea: rs.building_area_m2 != null ? Number(rs.building_area_m2) : null,
        standard: rs.standard || '',
        fingerprint: rs.fingerprint || '',
    };
}

// ===== 独立基础补算口径（GTJ 原生 + 8900 几何补算）=====
//   - 数据源：config_json.gfc_takeoff.foundation_supplement（补算引擎落库结果）
//   - 仅在 GTJ 独基砼体积为 0 且有 GFC2 几何时触发；GTJ 已出量则一个数都不改（防双算）
//   - 补算缺失/失败 → 安全降级为纯 GTJ 原生值，hasSupplement=false，绝不报错
function _lbFoundationSplit(cfg, qty) {
    const q = qty || ((cfg || {}).gfc_takeoff || {}).qty_summary || {};
    const comp = (q.components || {}).foundation || {};
    const sup = ((cfg || {}).gfc_takeoff || {}).foundation_supplement || null;
    const nativeConc = Number(comp.concrete_m3 || 0);
    const nativeForm = Number(comp.formwork_m2 || 0);
    const count = Number(comp.count || 0);
    const ok = sup && sup.status === 'success' && sup.triggered;
    const supConc = ok ? Number(sup.supplement_concrete_m3 || 0) : 0;
    const supForm = ok ? Number(sup.supplement_formwork_m2 || 0) : 0;
    const totalConc = nativeConc + supConc;
    return {
        hasSupplement: ok && supConc > 0,
        nativeConc, nativeForm, count,
        supConc, supForm,
        totalConc, totalForm: nativeForm + supForm,
        sharePct: totalConc > 0 ? (supConc / totalConc * 100) : 0,
        grades: (ok && sup.concrete_grades) || comp.concrete_grades || {},
        gradeSource: (ok && sup.concrete_grade_source) || 'gtj_report',
        basis: (ok && sup.geometry_basis) || '',
        formula: (ok && sup.formula_summary) || '',
        warnings: (ok && Array.isArray(sup.warnings)) ? sup.warnings : [],
        engine: (ok && sup.engine_version) || '',
    };
}

// 后端 API 返回的 foundation_source（resolve_total_foundation 结构）→ 前端统一结构。
function _lbFoundationSplitFromApi(fs) {
    if (!fs || fs.concrete_m3 == null) return null;
    const supConc = Number(fs.supplement_concrete_m3 || 0);
    return {
        hasSupplement: !!fs.has_supplement && supConc > 0,
        nativeConc: Number(fs.gtj_native_concrete_m3 || 0),
        nativeForm: Number(fs.gtj_native_formwork_m2 || 0),
        count: Number(fs.foundation_count || 0),
        supConc, supForm: Number(fs.supplement_formwork_m2 || 0),
        totalConc: Number(fs.concrete_m3 || 0),
        totalForm: Number(fs.formwork_m2 || 0),
        sharePct: Number(fs.supplement_share_pct || 0),
        grades: fs.concrete_grades || {},
        gradeSource: fs.concrete_grade_source || '',
        basis: fs.geometry_basis || '',
        formula: fs.formula_summary || '',
        warnings: Array.isArray(fs.warnings) ? fs.warnings : [],
        engine: fs.engine_version || '',
    };
}

// 独基补算徽章：三处卡片复用（看板 / 造价 / 体检）
function _lbFoundationBadge(split, opts) {
    const o = opts || {};
    if (!split || !(split.count > 0)) return '';
    if (!split.hasSupplement) {
        if (split.nativeConc > 0) {
            return `<span title="GTJ【绘图输入工程量汇总表-独立基础】直接导出，未经任何加工" style="background:#f1f5f9; color:#475569; border:1px solid #cbd5e1; border-radius:4px; padding:1px 7px; font-size:10.5px; font-weight:700;">独基口径：GTJ F9 原生 ${split.nativeConc.toFixed(2)} m³</span>`;
        }
        return '';
    }
    const bg = o.bg || '#ecfdf5';
    const fg = o.fg || '#065f46';
    const bd = o.bd || '#a7f3d0';
    return `<span title="${_lbEsc(split.formula || 'GFC2 面式独基平面轮廓 × 阶高')}｜引擎 ${_lbEsc(split.engine || '-')}" style="background:${bg}; color:${fg}; border:1px solid ${bd}; border-radius:4px; padding:1px 7px; font-size:10.5px; font-weight:700;">独基补算：砼 ${split.supConc.toFixed(2)} m³ + 侧模 ${split.supForm.toFixed(2)} m²（占 ${split.sharePct.toFixed(0)}%）</span>`;
}

// 剪力墙拆分（cfg.gfc_takeoff 缓存 → 前端统一结构）。
// 为什么需要：GTJ2026 的 Gfc2ForceNormalWall 协议缺口让框剪结构整类不出墙量，
// 8900 按图纸墙几何透明补算。补算量必须与 GTJ 原生值分开呈现，绝不混成一个数。
function _lbShearWallSplit(cfg, qty) {
    const q = qty || ((cfg || {}).gfc_takeoff || {}).qty_summary || {};
    const comp = (q.components || {}).shear_wall || {};
    const tk = ((cfg || {}).gfc_takeoff || {});
    const sup = tk.shear_wall_resolved || null;
    const nativeConc = Number(comp.concrete_m3 || 0);
    const nativeForm = Number(comp.formwork_m2 || 0);
    const ok = sup && sup.status === 'success' && sup.triggered;
    const supConc = ok ? Number(sup.concrete_m3 || 0) : 0;
    const supForm = ok ? Number(sup.formwork_m2 || 0) : 0;
    const totalConc = nativeConc + supConc;
    const detail = (ok && sup.rebar_detail) || {};
    return {
        hasSupplement: ok && supConc > 0,
        nativeConc, nativeForm,
        supConc, supForm,
        totalConc, totalForm: nativeForm + supForm,
        sharePct: totalConc > 0 ? (supConc / totalConc * 100) : 0,
        segments: Number((ok && sup.segments) || 0),
        lengthM: Number((ok && sup.length_m) || 0),
        rebarT: Number((ok && sup.rebar_t) || 0),
        rebarRatio: Number(detail.ratio_total || 0),
        rebarBasis: String(detail.basis || ''),
        floors: (ok && Array.isArray(sup.floors_covered)) ? sup.floors_covered : [],
        formula: (ok && sup.formula) || '',
        engine: (ok && sup.engine_version) || '',
    };
}

// 后端 API 返回的 shear_wall_source → 前端统一结构
function _lbShearWallSplitFromApi(sw) {
    if (!sw || sw.concrete_m3 == null) return null;
    const detail = sw.rebar_detail || {};
    return {
        hasSupplement: !!sw.has_supplement,
        nativeConc: Number(sw.gtj_native_concrete_m3 || 0),
        nativeForm: Number(sw.gtj_native_formwork_m2 || 0),
        supConc: Number(sw.supplement_concrete_m3 || sw.concrete_m3 || 0),
        supForm: Number(sw.supplement_formwork_m2 || sw.formwork_m2 || 0),
        totalConc: Number(sw.concrete_m3 || 0),
        totalForm: Number(sw.formwork_m2 || 0),
        sharePct: Number(sw.supplement_share_pct || 0),
        segments: Number(sw.segments || 0),
        lengthM: Number(sw.length_m || 0),
        rebarT: Number(sw.rebar_t || 0),
        rebarRatio: Number(detail.ratio_total || 0),
        rebarBasis: String(detail.basis || ''),
        floors: Array.isArray(sw.floors_covered) ? sw.floors_covered : [],
        formula: sw.formula || '',
        engine: sw.engine_version || '',
    };
}

// 剪力墙补算徽章：三处卡片复用（看板 / 造价 / 体检）
function _lbShearWallBadge(split, opts) {
    const o = opts || {};
    if (!split) return '';
    if (!split.hasSupplement) {
        if (split.nativeConc > 0) {
            return `<span title="GTJ【绘图输入工程量汇总表-剪力墙】直接导出，未经任何加工" style="background:#f1f5f9; color:#475569; border:1px solid #cbd5e1; border-radius:4px; padding:1px 7px; font-size:10.5px; font-weight:700;">剪力墙口径：GTJ F9 原生 ${split.nativeConc.toFixed(2)} m³</span>`;
        }
        return '';
    }
    const bg = o.bg || '#eff6ff';
    const fg = o.fg || '#1e40af';
    const bd = o.bd || '#bfdbfe';
    const rbTxt = split.rebarT > 0 ? ` + 钢筋 ${split.rebarT.toFixed(3)} t` : '';
    return `<span title="${_lbEsc(split.formula || 'V = Σ(墙长×墙厚×墙净高)')}｜引擎 ${_lbEsc(split.engine || '-')}｜钢筋按 22G101 构造最小配筋率（不含边缘构件纵筋）" style="background:${bg}; color:${fg}; border:1px solid ${bd}; border-radius:4px; padding:1px 7px; font-size:10.5px; font-weight:700;">剪力墙补算：砼 ${split.supConc.toFixed(2)} m³ + 侧模 ${split.supForm.toFixed(2)} m²${rbTxt}（占 ${split.sharePct.toFixed(0)}%）</span>`;
}

// 钢筋来源徽章（小圆标），三处卡片复用：看板 / 造价 / 体检
function _lbRebarBadge(split, opts) {
    const o = opts || {};
    if (!split || !(split.total > 0)) return '';
    if (!split.hasSupplement) {
        return `<span title="GTJ2026 F9【钢筋统计汇总表】直接导出，未经任何加工" style="background:#f1f5f9; color:#475569; border:1px solid #cbd5e1; border-radius:4px; padding:1px 7px; font-size:10.5px; font-weight:700;">钢筋口径：GTJ F9 原生 ${split.total.toFixed(3)} t</span>`;
    }
    const bg = o.bg || '#f5f3ff';
    const fg = o.fg || '#6b21a8';
    const bd = o.bd || '#ddd6fe';
    return `<span title="原生 ${split.native.toFixed(3)} t（${split.nativePct.toFixed(1)}%，覆盖 ${(split.scope || []).join('/') || '—'}）+ 平法补算 ${split.supplement.toFixed(3)} t（${split.supplementPct.toFixed(1)}%）｜引擎 ${split.engine || '-'}" style="background:${bg}; color:${fg}; border:1px solid ${bd}; border-radius:4px; padding:1px 7px; font-size:10.5px; font-weight:700;">钢筋口径：GTJ 原生 ${split.native.toFixed(3)} t + 22G101 补算 ${split.supplement.toFixed(3)} t</span>`;
}

window.lbRenderWorkbenchTaskbar = function() {
    const box = document.getElementById('lb-workbench-taskbar');
    if (!box) return;
    const job = _lbActiveJob();
    if (!job) {
        box.innerHTML = '<div style="font-size:12.5px; color:#64748b;">尚未选择任务。点【➕ 新建工程项目】填写工程名称、图纸来源目录和工程总文件夹后创建。</div>';
        return;
    }
    const root = job.output_folder || (job.project_spec && job.project_spec.project_output_root) || '';
    const cfg = _lbReadJobConfig(job);
    const gfc = cfg.gfc_takeoff || null;
    const isGtj = String(job.software || '').toUpperCase().includes('GTJ');
    let gfcStrip = '';
    if (gfc) {
        const q = gfc.qty_summary || null;
        const split = _lbRebarSplit(cfg, q);
        const split_fd = _lbFoundationSplit(cfg, q);
        const split_sw = _lbShearWallSplit(cfg, q);
        // 摘要条的砼/模板口径：qty_summary 的 total_* 是 GTJ 原生值，不含任何补算。
        // 必须把补算量加进去再展示，并显式写出「原生 + 各补算来源」拆分 —— 否则会出现
        // 「实算混凝土 1110.07（含独基补算 190.08）」这种自相矛盾的文案。
        const fdOn = !!(split_fd && split_fd.hasSupplement);
        const swOn = !!(split_sw && split_sw.hasSupplement);
        const concNative = Number((q && q.total_concrete_m3) || 0);
        const formNative = Number((q && q.total_formwork_m2) || 0);
        const concSupTotal = (fdOn ? split_fd.supConc : 0) + (swOn ? split_sw.supConc : 0);
        const formSupTotal = (fdOn ? split_fd.supForm : 0) + (swOn ? split_sw.supForm : 0);
        const concSupParts = [];
        if (fdOn) concSupParts.push(`独基 ${split_fd.supConc.toFixed(2)}`);
        if (swOn) concSupParts.push(`剪力墙 ${split_sw.supConc.toFixed(2)}`);
        const formSupParts = [];
        if (fdOn) formSupParts.push(`独基 ${split_fd.supForm.toFixed(2)}`);
        if (swOn) formSupParts.push(`剪力墙 ${split_sw.supForm.toFixed(2)}`);
        // 严格区分 GTJ 原生实测 vs 8900 补算参考，严禁把补算混写成「实算总量」
        const qtyTxt = q && (q.total_concrete_m3 || q.total_formwork_m2 || q.total_masonry_m3)
            ? ` · GTJ原生砼 <b>${concNative.toFixed(2)} m³</b>`
              + (concSupTotal > 0 ? `<span style="color:#92400e; font-size:10.5px;">（+8900补算参考 ${concSupTotal.toFixed(2)}：${concSupParts.join(' + ')}）</span>` : '')
              + ` / 原生模 <b>${formNative.toFixed(2)} m²</b>`
              + (formSupTotal > 0 ? `<span style="color:#92400e; font-size:10.5px;">（+补算 ${formSupTotal.toFixed(2)}）</span>` : '')
              + (q.total_masonry_m3 ? ` / 砌体 <b>${Number(q.total_masonry_m3).toFixed(2)} m³</b>` : '')
              + ` / GTJ原生钢筋 <b>${split.native.toFixed(3)} t</b>`
              + (split.hasSupplement ? `<span style="color:#7c3aed; font-size:10.5px;">（+平法补算参考 ${split.supplement.toFixed(3)} t）</span>` : '')
            : '';
        const wallPart = gfc.walls ? ` / <b>${gfc.walls}</b>墙` : '';

        // 历史 GFC2 缺失项红旗诊断（防止误用于正式组价）
        const gfcRedFlags = [];
        const compMap = (q && q.components) || {};
        if (Number(gfc.beams || 0) > 0 && Number((compMap.beam && compMap.beam.concrete_m3) || 0) <= 0) {
            gfcRedFlags.push(`梁编译 ${gfc.beams} 根但 GTJ 实测砼/模为空`);
        }
        if (split.hasSupplement && split.native <= 0) {
            gfcRedFlags.push(`GTJ 原生钢筋为 0.000 t（当前 ${split.supplement.toFixed(3)} t 全靠 8900 平法估算）`);
        }
        if (Number(gfc.walls || 0) > 0 && Number((compMap.shear_wall && compMap.shear_wall.concrete_m3) || 0) <= 0) {
            gfcRedFlags.push(`剪力墙 GFC2 导入为 0（无原生量）`);
        }
        const gfcRedFlagBanner = gfcRedFlags.length ? `
            <div style="margin-top:6px; padding:6px 10px; background:#fef2f2; border:1px solid #fecaca; border-radius:6px; font-size:11px; color:#991b1b; line-height:1.55;">
                <b>🛑 不可用于正式组价（GFC2 协议缺口实测证据）：</b>${gfcRedFlags.map(_lbEsc).join('；')}。
                请改走主线：<b>两层识图三级复核锁定基线 → GTJ2026 原生 CAD 识别 → 合法性/云检查 → 8900 独立逐构件复核</b>。
            </div>` : '';

        // —— 工程量参考看板（历史 GFC2 路径，默认折叠防误用） ——
        let qtyBoard = '';
        if (q && q.components) {
            const c = q.components || {};
            const num = (v, d) => {
                const n = Number(v || 0);
                return n > 0 ? n.toFixed(d) : '<span style="color:#cbd5e1;">—</span>';
            };
            const cnt = (v) => (Number(v || 0) > 0 ? String(Number(v)) : '<span style="color:#cbd5e1;">—</span>');
            const mkRow = (label, key) => {
                const o = c[key] || {};
                return `<tr>
                    <td style="padding:3px 8px; border-bottom:1px solid #fde68a; font-weight:700; color:#78350f;">${label}</td>
                    <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${num(o.concrete_m3, 2)}</td>
                    <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${num(o.formwork_m2, 2)}</td>
                    <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${num(o.masonry_m3, 2)}</td>
                    <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${num(o.area_m2, 2)}</td>
                    <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${cnt(o.count)}</td>
                </tr>`;
            };
            const fdObj = c.foundation || {};
            const fdSplit = split_fd;
            const fdPending = !fdSplit.hasSupplement
                && Number(fdObj.concrete_m3 || 0) <= 0 && Number(fdObj.count || 0) > 0;
            // 独基行：原生与补算参考严格分开
            const fdRow = fdSplit.hasSupplement ? `
                        <tr>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; font-weight:700; color:#92400e;">独立基础
                                <span style="background:#fef3c7; color:#92400e; border:1px solid #fcd34d; border-radius:3px; padding:0 4px; font-size:9.5px; font-weight:700;">8900 补算参考</span>
                            </td>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right; color:#92400e; font-weight:700;">原生 ${fdSplit.nativeConc.toFixed(2)}
                                <div style="font-size:9.5px; color:#b45309; font-weight:600;">+ 补算参考 ${fdSplit.supConc.toFixed(2)}</div>
                            </td>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right; color:#92400e; font-weight:700;">原生 ${Number(fdObj.formwork_m2 || 0).toFixed(2)}
                                <div style="font-size:9.5px; color:#b45309; font-weight:600;">+ 侧模参考 ${fdSplit.supForm.toFixed(2)}</div>
                            </td>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${num(fdObj.masonry_m3, 2)}</td>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${num(fdObj.area_m2, 2)}</td>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${cnt(fdObj.count)}</td>
                        </tr>` : mkRow('独立基础', 'foundation');
            // 剪力墙行：原生与补算参考严格分开
            const swObj = c.shear_wall || {};
            const swRow = (split_sw && split_sw.hasSupplement) ? `
                        <tr>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; font-weight:700; color:#92400e;">剪力墙
                                <span style="background:#fef3c7; color:#92400e; border:1px solid #fcd34d; border-radius:3px; padding:0 4px; font-size:9.5px; font-weight:700;">8900 补算参考</span>
                            </td>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right; color:#92400e; font-weight:700;">原生 ${split_sw.nativeConc.toFixed(2)}
                                <div style="font-size:9.5px; color:#b45309; font-weight:600;">+ 补算参考 ${split_sw.supConc.toFixed(2)}</div>
                            </td>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right; color:#92400e; font-weight:700;">原生 ${Number(swObj.formwork_m2 || 0).toFixed(2)}
                                <div style="font-size:9.5px; color:#b45309; font-weight:600;">+ 侧模参考 ${split_sw.supForm.toFixed(2)}</div>
                            </td>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${num(swObj.masonry_m3, 2)}</td>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${num(swObj.area_m2, 2)}</td>
                            <td style="padding:3px 8px; border-bottom:1px solid #fde68a; text-align:right;">${split_sw.segments ? split_sw.segments + ' 段' : cnt(swObj.count)}</td>
                        </tr>` : mkRow('剪力墙', 'shear_wall');
            const rebarSheet = q.rebar_detail && q.rebar_detail.sheet_name ? _lbEsc(q.rebar_detail.sheet_name) : '';
            const rebarMainRow = split.total > 0 ? `
                        <tr style="background:#faf5ff;">
                            <td style="padding:4px 8px; font-weight:800; color:#7c3aed;">现浇构件钢筋（原生 / 补算参考分列）</td>
                            <td colspan="4" style="padding:4px 8px; text-align:right; color:#7c3aed; font-weight:800;">原生 ${split.native.toFixed(3)} t ｜ 补算参考 ${split.supplement.toFixed(3)} t</td>
                            <td style="padding:4px 8px; text-align:right; color:#94a3b8; font-size:10.5px;">${rebarSheet}</td>
                        </tr>
                        ${split.hasSupplement ? `
                        <tr>
                            <td style="padding:2px 8px 2px 20px; color:#475569; font-size:11px;">├ GTJ2026 F9 原生实测</td>
                            <td colspan="4" style="padding:2px 8px; text-align:right; color:${split.native <= 0 ? '#dc2626' : '#475569'}; font-size:11px; font-weight:${split.native <= 0 ? '800' : '400'};">${split.native.toFixed(3)} t <span style="color:#94a3b8;">· ${split.nativePct.toFixed(1)}%</span></td>
                            <td style="padding:2px 8px; text-align:right; color:#94a3b8; font-size:10px;">覆盖 ${_lbEsc((split.scope || []).join('/') || '—')}</td>
                        </tr>
                        <tr>
                            <td style="padding:2px 8px 2px 20px; color:#6b21a8; font-size:11px;">└ 22G101 平法补算参考（不可替代 GTJ 原生）</td>
                            <td colspan="4" style="padding:2px 8px; text-align:right; color:#6b21a8; font-size:11px;">${split.supplement.toFixed(3)} t <span style="color:#94a3b8;">· ${split.supplementPct.toFixed(1)}%</span>${split.shearWallT > 0 ? `<div style="font-size:9.5px; color:#94a3b8; font-weight:600;">含剪力墙墙身 ${split.shearWallT.toFixed(3)} t</div>` : ''}</td>
                            <td style="padding:2px 8px; text-align:right; color:#94a3b8; font-size:10px;">22G101-1/-3</td>
                        </tr>` : ''}` : '';
            const rebarDetailHtml = (split.hasSupplement && split.breakdown.length) ? `
                <div style="margin-top:6px; padding:6px 9px; background:#faf5ff; border:1px solid #ddd6fe; border-radius:5px;">
                    <div style="font-size:11px; font-weight:800; color:#6b21a8; margin-bottom:4px;">🔍 22G101 平法补算逐构件参考明细（仅供参考，正式算量以 GTJ 原生识别为准）</div>
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        ${split.breakdown.map((b) => {
                            const isNative = !!b.skipped_by_native;
                            const t = isNative ? Number(b.gtj_native_t || 0) : Number(b.supplement_t || 0);
                            const c1 = isNative ? '#475569' : '#6b21a8';
                            const bgc = isNative ? '#f1f5f9' : '#f5f3ff';
                            const bdc = isNative ? '#cbd5e1' : '#ddd6fe';
                            const specs = Object.keys(b.rebar_spec || {}).slice(0, 3).join(' / ');
                            return `<span title="${_lbEsc(b.formula_summary || '')}${specs ? '｜规格：' + _lbEsc(specs) : ''}" style="background:${bgc}; color:${c1}; border:1px solid ${bdc}; border-radius:4px; padding:2px 7px; font-size:10.5px; line-height:1.5;">
                                <b>${_lbEsc(b.category_label || b.category || '')}</b> ${Number(b.element_count || 0)} 个 · <b>${t.toFixed(3)} t</b>
                                <span style="color:#94a3b8;">${isNative ? '（GTJ 原生）' : '（平法估算参考）'}</span>
                            </span>`;
                        }).join('')}
                    </div>
                    <div style="margin-top:4px; font-size:10px; color:#7c3aed; line-height:1.5;">
                        平法依据 ${_lbEsc(split.standard || '22G101-1 / 22G101-3')}；线密度 ρ=0.006165·d²；引擎 ${_lbEsc(split.engine || '-')}
                        ${split.kgPerM2 != null ? `　参考含钢量 ${split.kgPerM2.toFixed(2)} kg/m²${split.buildingArea ? `（建筑面积 ${split.buildingArea.toLocaleString('zh-CN', { minimumFractionDigits: 2 })} m²）` : ''}` : ''}
                        ${split.scopeAssumed ? '<span style="color:#b45309;">　⚠️ 原生覆盖范围按策略推定（GTJ 报表未分构件类别）</span>' : ''}
                    </div>
                </div>` : '';
            qtyBoard = `
            <details style="margin-top:8px; padding:8px 12px; background:#fffbeb; border:1px solid #fcd34d; border-radius:8px;">
                <summary style="cursor:pointer; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; font-size:12px; font-weight:800; color:#92400e; list-style:none;">
                    <span>⚠️ 历史 GFC2 参考结果 · 不可直接放行（点击展开明细 / 仅作历史对照）</span>
                    <span style="font-size:11px; font-weight:600; color:#b45309;">主线已切至：GTJ 原生建模 + 8900 独立复核 ▾</span>
                </summary>
                <div style="margin-top:8px; padding-top:8px; border-top:1px dashed #fcd34d;">
                ${gfcRedFlagBanner}
                <table style="width:100%; border-collapse:collapse; font-size:11.5px; color:#0f172a; margin-top:6px; background:#ffffff; border-radius:6px; overflow:hidden;">
                    <thead><tr style="background:#fef3c7;">
                        <th style="padding:4px 8px; text-align:left; border-bottom:2px solid #fcd34d; color:#92400e;">构件</th>
                        <th style="padding:4px 8px; text-align:right; border-bottom:2px solid #fcd34d; color:#92400e;">混凝土 m³</th>
                        <th style="padding:4px 8px; text-align:right; border-bottom:2px solid #fcd34d; color:#92400e;">模板 m²</th>
                        <th style="padding:4px 8px; text-align:right; border-bottom:2px solid #fcd34d; color:#92400e;">砌体 m³</th>
                        <th style="padding:4px 8px; text-align:right; border-bottom:2px solid #fcd34d; color:#92400e;">面积 m²</th>
                        <th style="padding:4px 8px; text-align:right; border-bottom:2px solid #fcd34d; color:#92400e;">数量</th>
                    </tr></thead>
                    <tbody>
                        ${mkRow('柱', 'column')}
                        ${mkRow('梁', 'beam')}
                        ${mkRow('现浇板', 'slab')}
                        ${mkRow('砌体墙', 'wall')}
                        ${swRow}
                        ${mkRow('门', 'door')}
                        ${mkRow('窗', 'window')}
                        ${fdRow}
                        ${rebarMainRow}
                    </tbody>
                </table>
                ${rebarDetailHtml}
                ${fdSplit.hasSupplement ? `<div style="margin-top:6px; padding:6px 9px; background:#fffbeb; border:1px solid #fde68a; border-radius:5px; font-size:11px; color:#92400e; line-height:1.55;">
                    🏗️ <b>独立基础几何补算参考</b>：GTJ 实测 <b>${fdSplit.count} 个</b>独基，汇总表砼/模为 0；8900 几何估算参考砼 <b>${fdSplit.supConc.toFixed(3)} m³</b>、侧模 <b>${fdSplit.supForm.toFixed(3)} m²</b>（不混入 GTJ 原生量）。
                </div>` : ''}
                ${fdPending ? `<div style="margin-top:6px; font-size:11px; color:#b45309; background:#fffbeb; border:1px solid #fde68a; border-radius:5px; padding:4px 8px;">⚠️ 独立基础：GTJ 实测 <b>${Number(fdObj.count)} 个</b>，砼体积为 0，不参与组价。</div>` : ''}
                ${swOn ? `<div style="margin-top:6px; padding:6px 9px; background:#fffbeb; border:1px solid #fde68a; border-radius:5px; font-size:11px; color:#92400e; line-height:1.55;">
                    🧱 <b>剪力墙几何补算参考</b>：GFC2 导入为 0（协议缺口）；8900 几何估算参考砼 <b>${split_sw.supConc.toFixed(3)} m³</b>、侧模 <b>${split_sw.supForm.toFixed(3)} m²</b>（不混入 GTJ 原生量，正式算量必须由 GTJ 原生 CAD 识别生成）。
                </div>` : ''}
                <div style="margin-top:8px; display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
                    <button type="button" class="cs-btn-secondary" style="border-color:#d97706; color:#92400e; background:#ffffff;" onclick="window.lbAiEffPushToBoq(${job.id}, this)">🧪 历史参考试算：转清单套四川2025定额</button>
                    <span style="font-size:11px; color:#b45309;">⚠️ 仅限基于历史 GFC2 参考试算，严禁直接作为正式招标/结算依据</span>
                </div>
                <div id="lb-boq-result-${job.id}"></div>
                <div id="lb-model-audit-${job.id}"></div>
                </div>
            </details>`;
        }

        gfcStrip = `
        <div style="margin-top:8px; padding:6px 10px; background:#fffbeb; border:1px solid #fde68a; border-radius:6px; font-size:11.5px; color:#92400e; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
            <span>⚠️ <b>历史 GFC2 参考（不可放行）</b>：${gfc.floors || 0}层 / ${gfc.columns || 0}柱 / ${gfc.beams || 0}梁 / ${gfc.slabs || 0}板${wallPart}（${gfc.compile_seconds || 0}s）${qtyTxt}</span>
            ${gfc.download_url ? `<a href="${_lbEsc(gfc.download_url)}" target="_blank" style="color:#b45309; font-weight:700; text-decoration:none;">⬇️ 下载历史 .gfc2</a>` : ''}
        </div>${qtyBoard}`;
    }
    box.innerHTML = `
        <div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; align-items:center;">
            <div>
                <div style="font-size:14px; font-weight:800; color:#0f172a;">${_lbEsc(job.job_name || '')}</div>
                <div style="font-size:11.5px; color:#475569; margin-top:2px;">图纸来源：<span style="font-family:monospace;">${_lbEsc(job.source_folder || '未填写')}</span></div>
            </div>
            <div style="font-size:11px; font-weight:700; color:#0f766e;">${_lbEsc(job.software || '')} · ${_lbEsc(job.status || '')}</div>
        </div>
        <div style="margin-top:8px; display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
            <span style="font-size:12px; font-weight:700; color:#334155; white-space:nowrap;">工程总文件夹</span>
            <input type="text" id="lb-job-outdir-${job.id}" value="${_lbEsc(root)}" class="cs-input-mono" style="flex:1; min-width:240px;" placeholder="工程总文件夹路径 output_folder" />
            <button type="button" class="cs-btn-blue" onclick="window.lbSaveJobOutputDir(${job.id})">💾 保存路径</button>
            ${isGtj ? `<button type="button" class="cs-btn-secondary" style="font-size:11.5px; color:#64748b;" title="历史实验路径，GFC2会丢钢筋，仅作参考对比" onclick="window.lbAiEffRunGfcTakeoff(${job.id}, this)">🧪 历史GFC2参考</button>` : ''}
        </div>
        <div id="lb-job-dr-baseline-${job.id}" style="margin-top:8px;"></div>${gfcStrip}`;

    // 该任务已有组价成果（push_to_boq 时回写 boq_project_id）→ 选中即自动拉取全费用造价汇总
    const boqPid = gfc && gfc.boq_project_id ? Number(gfc.boq_project_id) : 0;
    if (boqPid > 0) {
        window._lbLoadCostSummary(boqPid, { targetId: `lb-boq-result-${job.id}` });
    }
    // 有 qty_summary 即自动跑三道防线模型体检
    if (gfc && gfc.qty_summary && gfc.qty_summary.components) {
        window._lbLoadModelAudit(job.id);
    }
    // 联动两层识图 + 三级复核门禁基线（S1 放行门禁 & S2 设参直引）
    if (typeof window._lbLoadDrawingBaseline === 'function') {
        window._lbLoadDrawingBaseline(job);
    }
};

window._lbLoadDrawingBaseline = async function(job) {
    if (!job || !job.id) return;
    const jobId = Number(job.id);
    const el = document.getElementById(`lb-job-dr-baseline-${jobId}`);
    if (!el) return;
    const qs = new URLSearchParams({
        job_name: String(job.job_name || ''),
        source_folder: String(job.source_folder || ''),
    });
    const headers = {};
    if (window.COST_STUDIO_TOKEN) headers['X-CostStudio-Token'] = window.COST_STUDIO_TOKEN;
    try {
        const res = await fetch(`/api/drawing_reader/job_baseline/${jobId}?${qs.toString()}`, { headers });
        const data = await res.json();
        if (Number(window.LB_ACTIVE_JOB_ID) !== jobId) return; // 防串台
        if (res.ok && data && data.status === 'success') {
            window._lbRenderDrawingBaseline(job, data);
        }
    } catch (e) {
        // 静默降级，不阻塞作业台主渲染
    }
};

window._lbBindDrawingBaseline = async function(jobId, runId) {
    const job = _lbActiveJob();
    const headers = { 'Content-Type': 'application/json' };
    if (window.COST_STUDIO_TOKEN) headers['X-CostStudio-Token'] = window.COST_STUDIO_TOKEN;
    try {
        const res = await fetch(`/api/drawing_reader/job_baseline/${Number(jobId)}/bind`, {
            method: 'POST',
            headers,
            body: JSON.stringify({
                run_id: String(runId || ''),
                job_name: job ? String(job.job_name || '') : '',
                source_folder: job ? String(job.source_folder || '') : '',
            }),
        });
        const data = await res.json();
        if (res.ok && data && data.status === 'success' && job && Number(job.id) === Number(jobId)) {
            window._lbRenderDrawingBaseline(job, data);
            if (window.showToast) window.showToast('✅ 已更新两层识图基线绑定', 'success');
        }
    } catch (e) {
        if (window.showToast) window.showToast('⚠️ 绑定失败：' + (e && e.message ? e.message : e), 'error');
    }
};

window._lbRenderDrawingBaseline = function(job, data) {
    const jobId = Number(job.id);
    const el = document.getElementById(`lb-job-dr-baseline-${jobId}`);
    if (!el) return;
    const avail = Array.isArray(data.available_runs) ? data.available_runs : [];
    const curRunId = String(data.run_id || '');
    const locked = !!data.s1_gate_ready;
    const revStatus = String(data.review_status || 'none');
    const bg = locked ? '#f0fdf4' : (revStatus === 'fuse_tripped' ? '#fef2f2' : '#f8fafc');
    const bd = locked ? '#86efac' : (revStatus === 'fuse_tripped' ? '#fecaca' : '#cbd5e1');
    const titleColor = locked ? '#166534' : (revStatus === 'fuse_tripped' ? '#991b1b' : '#1e293b');
    const gateBadge = locked
        ? `<span style="background:#16a34a;color:#fff;padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:700;">✅ S1 门禁已放行（基线已锁）</span>`
        : `<span style="background:#d97706;color:#fff;padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:700;">🔒 S1 门禁未放行（需三级复核锁版）</span>`;

    const optsHtml = `<option value="">-- 自动匹配 / 选择两层识图批次 --</option>` + avail.map((r) => {
        const rid = String(r.run_id || '');
        const sel = rid === curRunId ? ' selected' : '';
        return `<option value="${_lbEsc(rid)}"${sel}>${_lbEsc(r.project_name || rid)} · ${_lbEsc(r.review_label || '')}</option>`;
    }).join('');

    const sum = data.summary || {};
    const s2 = data.s2_specs || {};
    const s2Tags = [];
    if ((s2.seismic_grades || []).length) s2Tags.push(`抗震：${s2.seismic_grades.slice(0, 2).join(' / ')}`);
    if ((s2.concrete_grades || []).length) s2Tags.push(`砼标号：${s2.concrete_grades.slice(0, 6).join('、')}`);
    if ((s2.rebar_grades || []).length) s2Tags.push(`钢筋：${s2.rebar_grades.slice(0, 4).join('、')}`);
    const s2ClausesHtml = (s2.key_clauses || []).length ? `
        <details style="margin-top:6px; background:#ffffff; border:1px solid #e2e8f0; border-radius:6px; padding:6px 9px;">
            <summary style="cursor:pointer; font-size:11.5px; font-weight:700; color:#0f766e;">📋 S2 工程设置直引参数（来自两层识图总说明 · ${s2.key_clauses.length} 条强相关）</summary>
            <div style="margin-top:6px; font-size:11px; color:#334155; line-height:1.6;">
                ${s2Tags.length ? `<div style="margin-bottom:5px; padding:4px 7px; background:#f0fdfa; border-radius:4px; color:#115e59; font-weight:700;">${_lbEsc(s2Tags.join(' ｜ '))}</div>` : ''}
                ${s2.key_clauses.map((c) => `<div style="padding:3px 0; border-bottom:1px dashed #e2e8f0;"><span style="color:#64748b;font-family:monospace;">[${_lbEsc(c.sheet_id)}]</span> ${_lbEsc(c.text)}</div>`).join('')}
            </div>
        </details>` : '';

    const metaLine = data.bound
        ? `<div style="margin-top:4px; font-size:11px; color:#475569; display:flex; gap:10px; flex-wrap:wrap;">
            <span>复核状态：<b>${_lbEsc(data.review_label || '')}</b></span>
            <span>实拆：<b>${Number(sum.discipline_count || 0)}</b> 专业 / <b>${Number(sum.total_frames || 0)}</b> 图框</span>
            <span>目录对账：<b>${sum.catalog_acceptance_rate_pct != null ? sum.catalog_acceptance_rate_pct + '%' : '无目录'}</b></span>
            <span>强相关说明：<b>${Number(sum.cost_critical_clauses || 0)}</b> 条</span>
            ${data.baseline_sha256 ? `<span style="font-family:monospace; color:#15803d;">SHA256: ${_lbEsc(data.baseline_sha256.slice(0, 12))}…</span>` : ''}
           </div>`
        : `<div style="margin-top:4px; font-size:11px; color:#64748b;">尚未匹配到该工程的两层识图批次，请从右侧下拉绑定或前往「两层识图 L1+L2」执行首轮识图。</div>`;

    el.innerHTML = `
        <div style="padding:8px 11px; background:${bg}; border:1px solid ${bd}; border-radius:8px;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
                <div style="display:flex; align-items:center; gap:7px; flex-wrap:wrap;">
                    <span style="font-size:12px; font-weight:800; color:${titleColor};">📐 两层识图 & 三级复核门禁基线</span>
                    ${gateBadge}
                    ${data.bound && !data.is_explicit ? `<span style="font-size:10px; color:#64748b;">(自动匹配)</span>` : ''}
                </div>
                <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                    <select onchange="window._lbBindDrawingBaseline(${jobId}, this.value)" style="font-size:11px; padding:3px 6px; border:1px solid #cbd5e1; border-radius:5px; background:#fff; max-width:260px;">
                        ${optsHtml}
                    </select>
                    <button type="button" class="cs-btn-blue" style="padding:3px 9px; font-size:11px;" onclick="window.drOpenRunAndTab('${_lbEsc(curRunId)}', '${curRunId ? 'review' : 'layer1'}')">
                        ${curRunId ? '🔎 前往三级复核签审台' : '📐 前往两层识图'}
                    </button>
                </div>
            </div>
            ${metaLine}
            ${s2ClausesHtml}
        </div>`;
};

window.lbAiEffRunGfcTakeoff = async function(jobId, btnEl) {
    const oldText = btnEl ? btnEl.textContent : '';
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = '⏳ 编译并派发 GFC2…'; }
    try {
        const res = await fetch(`/api/budget/ai_eff/rpa_jobs/${encodeURIComponent(jobId)}/gfc_takeoff`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ dispatch: true, new_project: true, run_f9_export: true }),
        });
        const data = await res.json();
        if (data.status === 'success') {
            if (window.showToast) window.showToast('✅ ' + (data.message || 'GFC2 编译并派发成功'), 'success');
            else alert(data.message || 'GFC2 编译并派发成功');
            await window.lbAiEffLoadRpaJobs();
        } else {
            alert('❌ GFC 算量失败：' + (data.message || '未知错误'));
        }
    } catch (e) {
        alert('❌ 请求异常：' + e.message);
    } finally {
        if (btnEl) { btnEl.disabled = false; btnEl.textContent = oldText; }
    }
};

window.lbAiEffPushToBoq = async function(jobId, btnEl) {
    const oldText = btnEl ? btnEl.textContent : '';
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = '⏳ 生成清单并匹配四川2025定额…'; }
    const box = document.getElementById(`lb-boq-result-${jobId}`);
    if (box) {
        box.innerHTML = '<div style="margin-top:8px; font-size:12px; color:#7c3aed;">⏳ 正在读取 GTJ 实测工程量，按 GB50854 拆清单并检索宏业 SC25 土建定额…</div>';
    }
    try {
        const res = await fetch(`/api/budget/ai_eff/rpa_jobs/${encodeURIComponent(jobId)}/push_to_boq`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({}),
        });
        const data = await res.json();
        if (data.status !== 'success') {
            const msg = '❌ 转清单失败：' + (data.message || '未知错误');
            if (box) box.innerHTML = `<div style="margin-top:8px; padding:8px 10px; background:#fef2f2; border:1px solid #fecaca; border-radius:6px; font-size:12px; color:#b91c1c;">${_lbEsc(msg)}</div>`;
            if (window.showToast) window.showToast(msg, 'error'); else alert(msg);
            return;
        }
        window._lbRenderBoqResult(jobId, data, box);
        if (window.showToast) {
            window.showToast(`✅ 已生成 ${data.boq_count} 条清单，匹配 ${data.matched_quota_count} 条四川2025定额，总造价 ¥${Number(data.total_amount_yuan || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`, 'success');
        }
    } catch (e) {
        const msg = '❌ 请求异常：' + (e ? e.message : e);
        if (box) box.innerHTML = `<div style="margin-top:8px; font-size:12px; color:#b91c1c;">${_lbEsc(msg)}</div>`;
        if (window.showToast) window.showToast(msg, 'error'); else alert(msg);
    } finally {
        if (btnEl) { btnEl.disabled = false; btnEl.textContent = oldText; }
    }
};

window._lbRenderBoqResult = function(jobId, data, box) {
    const items = data.items || [];
    const rows = items.map((it, i) => {
        const pending = it.pending_note
            ? `<div style="font-size:10px; color:#b45309;">⚠ ${_lbEsc(it.pending_note)}</div>` : '';
        const quotaCell = it.matched
            ? `<b>${_lbEsc(it.quota_code || '')}</b> <span style="color:#475569;">${_lbEsc((it.quota_name || '').slice(0, 26))}</span>`
            : '<span style="color:#dc2626; font-weight:700;">未匹配</span>';
        return `<tr style="background:${i % 2 ? '#f8fafc' : '#ffffff'};">
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; font-family:monospace; font-size:10.5px;">${_lbEsc(it.code)}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; font-weight:700;">${_lbEsc(it.name)}${pending}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; color:#475569; font-size:10.5px;">${_lbEsc(it.feature || '')}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; text-align:right;">${Number(it.quantity || 0).toFixed(3)}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; text-align:center;">${_lbEsc(it.unit)}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; font-size:10.5px;">${quotaCell}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; text-align:right;">${it.matched ? Number(it.unit_price_yuan || 0).toFixed(2) : '—'}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; text-align:right; font-weight:700; color:#7c3aed;">${it.matched ? Number(it.amount_yuan || 0).toFixed(2) : '—'}</td>
        </tr>`;
    }).join('');

    const html = `
    <div style="margin-top:10px; padding:10px 12px; background:#faf5ff; border:1px solid #d8b4fe; border-radius:8px;">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
            <div style="font-size:12.5px; font-weight:800; color:#6b21a8;">
                ✅ 组价完成 · 项目 #${data.project_id}「${_lbEsc(data.project_name || '')}」
            </div>
            <div style="display:flex; gap:10px; flex-wrap:wrap; font-size:11.5px;">
                <span style="background:#ede9fe; color:#6b21a8; padding:2px 8px; border-radius:4px; font-weight:700;">清单 ${data.boq_count} 条</span>
                <span style="background:#dcfce7; color:#166534; padding:2px 8px; border-radius:4px; font-weight:700;">定额 ${data.matched_quota_count} 条</span>
                <span style="background:#fef3c7; color:#92400e; padding:2px 8px; border-radius:4px; font-weight:800;">总造价 ¥${Number(data.total_amount_yuan || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}</span>
                <span style="color:#64748b;">定额库 ${_lbEsc(data.quota_db || '')}</span>
            </div>
        </div>
        <div style="overflow-x:auto; border:1px solid #e2e8f0; border-radius:6px; background:#ffffff;">
            <table style="width:100%; border-collapse:collapse; font-size:11.5px; color:#0f172a;">
                <thead><tr style="background:#f3e8ff; position:sticky; top:0;">
                    <th style="padding:5px 6px; text-align:left; color:#6b21a8;">编码</th>
                    <th style="padding:5px 6px; text-align:left; color:#6b21a8;">清单名称</th>
                    <th style="padding:5px 6px; text-align:left; color:#6b21a8;">项目特征</th>
                    <th style="padding:5px 6px; text-align:right; color:#6b21a8;">工程量</th>
                    <th style="padding:5px 6px; text-align:center; color:#6b21a8;">单位</th>
                    <th style="padding:5px 6px; text-align:left; color:#6b21a8;">四川2025定额</th>
                    <th style="padding:5px 6px; text-align:right; color:#6b21a8;">综合单价</th>
                    <th style="padding:5px 6px; text-align:right; color:#6b21a8;">合价</th>
                </tr></thead>
                <tbody>${rows}</tbody>
            </table>
        </div>
        <div id="lb-cost-summary-${data.project_id}"></div>
        <div style="margin-top:8px; display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
            <a class="cs-btn-blue" href="/api/budget/export?project_id=${data.project_id}" target="_blank"
               style="text-decoration:none; display:inline-block;">📥 一键导出 4-Sheet 专业预算书 Excel</a>
            <button type="button" class="cs-btn-blue" onclick="window.switchCostWorkspace && window.switchCostWorkspace('pricing')">→ 去清单组价台查看</button>
            <span style="font-size:11px; color:#64748b;">幂等：重复点击只更新工程量与定额，不产生重复清单</span>
        </div>
    </div>`;
    if (box) box.innerHTML = html;
    window._lbLoadCostSummary(data.project_id);
};

// ===== 四川 2025 全费用造价汇总看板（分部分项 / 措施 / 主材调差 / 规费 / 增值税 9% / 单方造价）=====
const _lbMoney = (v) => Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const _lbPct = (v) => (Number(v || 0) * 100).toFixed(2) + '%';

window._lbLoadCostSummary = async function(projectId, opts) {
    opts = opts || {};
    const box = opts.target || document.getElementById(opts.targetId || `lb-cost-summary-${projectId}`);
    if (!box) return;
    box.innerHTML = `<div style="margin-top:10px; padding:8px 12px; background:#f8fafc; border:1px dashed #cbd5e1; border-radius:8px; font-size:11.5px; color:#64748b;">⏳ 正在计算四川 2025 全费用造价汇总（措施费 / 规费 / 增值税 / 主材调差）…</div>`;
    try {
        const res = await fetch(`/api/budget/projects/${projectId}/cost_summary`, {
            method: opts.body ? 'POST' : 'GET',
            headers: opts.body ? { 'Content-Type': 'application/json' } : undefined,
            body: opts.body ? JSON.stringify(opts.body) : undefined,
        });
        const data = await res.json();
        if (!res.ok || data.status !== 'success') {
            box.innerHTML = `<div style="margin-top:10px; padding:8px 12px; background:#fef2f2; border:1px solid #fecaca; border-radius:8px; font-size:11.5px; color:#b91c1c;">⚠️ 全费用汇总失败：${_lbEsc(data.message || ('HTTP ' + res.status))}</div>`;
            return;
        }
        window._lbRenderCostSummary(data, box);
    } catch (e) {
        box.innerHTML = `<div style="margin-top:10px; padding:8px 12px; background:#fef2f2; border:1px solid #fecaca; border-radius:8px; font-size:11.5px; color:#b91c1c;">⚠️ 全费用汇总请求异常：${_lbEsc(String((e && e.message) || e))}</div>`;
    }
};

window._lbRenderCostSummary = function(data, box) {
    const c = data.cost || {};
    const rates = data.fee_rates || {};
    const notes = data.fee_rate_notes || {};
    const adj = data.material_adjustment || {};
    const stats = adj.stats || {};
    const balanced = (data.check || {}).balanced;
    const unitCost = c.unit_cost_yuan_per_m2;
    const area = c.building_area;
    const missing = Number(stats.missing || 0);
    const matched = Number(stats.matched || 0);
    // 成都官方信息价期次：期号/库名/有效期/命中条数全部来自官方库 qkb 元数据，可回溯核销
    const ipSrc = adj.info_price_source || {};
    const officialMatched = Number(stats.chengdu_official_matched || 0);
    const ambiguous = Number(stats.ambiguous_spec || 0);
    // 钢筋口径徽章：让「这个总造价里的钢筋是多少吨、多少是 GTJ 实测、多少是平法补算」直接可读
    const rsSplit = _lbRebarSplitFromApi(data.rebar_source);
    // 独基补算徽章：独基砼/侧模的来源拆分
    const fdSplit = _lbFoundationSplitFromApi(data.foundation_source);
    // 剪力墙补算徽章：GTJ 因 Gfc2ForceNormalWall 协议缺口整类不出墙量，补算量必须单独可读
    const swSplit = _lbShearWallSplitFromApi(data.shear_wall_source);

    const mkRow = (idx, name, base, rate, amount, note, strong) => `<tr style="background:${strong ? '#f0fdfa' : '#ffffff'};">
        <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; text-align:center; color:#64748b;">${idx}</td>
        <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; font-weight:${strong ? 800 : 600}; color:#0f172a;">${name}</td>
        <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; color:#475569; font-size:10.5px;">${base}</td>
        <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; text-align:center; color:#475569;">${rate}</td>
        <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; text-align:right; font-weight:${strong ? 800 : 600}; font-family:monospace;">${_lbMoney(amount)}</td>
        <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; color:#64748b; font-size:10px; line-height:1.4;">${note || ''}</td>
    </tr>`;

    const rows = [
        mkRow('一', '分部分项工程费', '清单工程量 × 综合单价', '—', c.subtotal_yuan,
            `${data.boq_count || 0} 条清单 / ${data.quota_line_count || 0} 条定额子目`, false),
        mkRow('二', '措施项目费', '—', '—', c.measure_total_yuan, '', true),
        mkRow('2.1', '　安全文明施工费', '分部分项+其他项目+调差+规费', _lbPct(rates.safety_civilized), c.measure_safety_civilized_yuan,
            _lbEsc((notes.safety_civilized || {}).source || ''), false),
        mkRow('2.2', '　其他总价措施项目费', '分部分项工程费', _lbPct(rates.other_measure), c.measure_other_yuan,
            Number(rates.other_measure || 0) > 0 ? '' : '未配置（须按项目实际计取）', false),
        mkRow('三', '其他项目费', '—', '—', c.other_project_yuan, '', false),
        mkRow('四', '主材价差调差', 'Σ(成都信息价 − 定额基期价) × 数量', '—', c.material_adjustment_yuan,
            `命中 ${matched} 条（成都官方 ${officialMatched} 条） / 待补录 ${missing} 条`
            + (ambiguous > 0 ? `（其中规格歧义 ${ambiguous} 条）` : '')
            + (ipSrc.period_no ? `　期号：${_lbEsc(ipSrc.period_no)}` : ''), false),
        mkRow('五', '规费', '定额人工费', _lbPct(rates.regulatory), c.regulatory_yuan,
            Number(rates.regulatory || 0) > 0 ? '' : '未配置（须按企业资质等级核定）', false),
        mkRow('', '税前造价', '一 + 二 + 三 + 四 + 五', '—', c.pretax_yuan,
            balanced ? '✅ 勾稽闭合' : '⚠️ 勾稽异常', true),
        mkRow('六', '增值税', '税前造价', _lbPct(rates.vat), c.vat_yuan,
            _lbEsc((notes.vat || {}).source || ''), false),
        mkRow('', '含税工程总造价', '税前造价 + 增值税', '—', c.total_yuan, '★ 工程总造价', true),
        mkRow('', '单方造价', '含税总造价 ÷ 建筑面积', '—',
            unitCost === null || unitCost === undefined ? 0 : unitCost,
            area ? `建筑面积 ${Number(area).toLocaleString('zh-CN', { minimumFractionDigits: 2 })} m²` : '未提供建筑面积，不计算单方造价', false),
    ].join('');

    const html = `
    <div style="margin-top:10px; padding:10px 12px; background:#f0fdfa; border:1px solid #5eead4; border-radius:8px;">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
            <div style="font-size:12.5px; font-weight:800; color:#115e59;">💰 四川 2025 全费用造价汇总（一般计税法）</div>
            <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
                <span style="background:#0f766e; color:#ffffff; padding:4px 12px; border-radius:6px; font-size:13px; font-weight:800; letter-spacing:.3px;">
                    含税工程总造价 ¥${_lbMoney(c.total_yuan)}
                </span>
                ${unitCost !== null && unitCost !== undefined
                    ? `<span style="background:#ccfbf1; color:#115e59; padding:4px 10px; border-radius:6px; font-size:12px; font-weight:800;">单方造价 ¥${_lbMoney(unitCost)}/m²</span>`
                    : ''}
                ${_lbRebarBadge(rsSplit, { bg: '#ccfbf1', fg: '#115e59', bd: '#5eead4' })}
                ${_lbFoundationBadge(fdSplit, { bg: '#ecfdf5', fg: '#065f46', bd: '#a7f3d0' })}
                ${_lbShearWallBadge(swSplit, { bg: '#eff6ff', fg: '#1e40af', bd: '#bfdbfe' })}
            </div>
        </div>
        <div style="overflow-x:auto; border:1px solid #99f6e4; border-radius:6px; background:#ffffff;">
            <table style="width:100%; border-collapse:collapse; font-size:11.5px; color:#0f172a;">
                <thead><tr style="background:#ccfbf1;">
                    <th style="padding:5px 6px; text-align:center; color:#115e59; width:44px;">序号</th>
                    <th style="padding:5px 6px; text-align:left; color:#115e59; width:170px;">费用名称</th>
                    <th style="padding:5px 6px; text-align:left; color:#115e59;">计算基础</th>
                    <th style="padding:5px 6px; text-align:center; color:#115e59; width:70px;">费率</th>
                    <th style="padding:5px 6px; text-align:right; color:#115e59; width:120px;">金额(元)</th>
                    <th style="padding:5px 6px; text-align:left; color:#115e59;">备注 / 依据</th>
                </tr></thead>
                <tbody>${rows}</tbody>
            </table>
        </div>
        ${ipSrc.available ? `<div style="margin-top:6px; font-size:11px; color:#0f766e; background:#ecfdf5; border:1px solid #a7f3d0; border-radius:5px; padding:5px 8px; line-height:1.55;">
            🏛️ <b>成都官方信息价</b>：<b>${_lbEsc(ipSrc.source_name || '成都市站造价信息')}</b> · <b>${_lbEsc(ipSrc.period_no || '')}</b>（${_lbEsc(ipSrc.period_name || '')}，有效期 ${_lbEsc(String(ipSrc.valid_from || '').slice(0, 10))} ~ ${_lbEsc(String(ipSrc.valid_to || '').slice(0, 10))}）。
            主材 ${Number(stats.total || 0)} 条中官方库命中 <b>${officialMatched}</b> 条，真实调差 <b>¥${_lbMoney(c.material_adjustment_yuan)}</b>。
            官方库以<b>只读</b>方式接入（<code>mode=ro</code>），未做任何改动；库文件 <code>${_lbEsc(ipSrc.db_file || '')}</code>，md5 <code>${_lbEsc(String(ipSrc.db_md5 || '').slice(0, 12))}…</code>。
        </div>` : ''}
        ${missing > 0 ? `<div style="margin-top:6px; font-size:11px; color:#b45309; background:#fffbeb; border:1px solid #fde68a; border-radius:5px; padding:5px 8px; line-height:1.55;">
            ⚠️ 主材信息价：命中 <b>${matched}</b> 条，<b>${missing}</b> 条暂无合规信息价${ambiguous > 0 ? `（其中 <b>${ambiguous}</b> 条为<b>规格歧义</b>：同名称在官方库有多个强度等级/牌号，主材未标规格，按 0 计取不猜）` : ''}，已如实标注 <code>missing_info_price</code> 并按 <b>0</b> 计取（未编造信息价）。补录规格后重算即自动生效。
        </div>` : ''}
        ${Number(rates.other_measure || 0) === 0 || Number(rates.regulatory || 0) === 0 ? `<div style="margin-top:6px; font-size:11px; color:#0369a1; background:#f0f9ff; border:1px solid #bae6fd; border-radius:5px; padding:5px 8px; line-height:1.55;">
            ℹ️ 其他总价措施费 / 规费默认按 0 计列 —— 两项在四川现行费用定额中按工程类别与企业资质等级分档，须由项目配置费率后重算（接口支持 <code>fee_rates</code> 覆盖）。
        </div>` : ''}
        <div style="margin-top:8px; display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
            <a class="cs-btn-blue" href="/api/budget/export?project_id=${data.project_id}" target="_blank"
               style="text-decoration:none; display:inline-block;">📥 一键导出 4-Sheet 专业预算书 Excel</a>
            <span style="font-size:11px; color:#64748b;">Sheet1 单位工程造价汇总表 / Sheet2 清单定额组价 / Sheet3 主材价差调差表（含成都信息价期号与逐条溯源） / Sheet4 模型准确度体检报告（含钢筋来源拆分 + 独基补算拆分），四表金额同源勾稽</span>
        </div>
    </div>`;
    if (box) box.innerHTML = html;
};

// ===== 🛡️ 模型准确度自动体检报告（三道防线）=====
const _lbAuditMeta = {
    pass: { label: '绿灯通过', icon: '✅', bg: '#0f766e', fg: '#ffffff', rowBg: '#f0fdf4', text: '#166534' },
    warn: { label: '黄灯预警', icon: '🟡', bg: '#d97706', fg: '#ffffff', rowBg: '#fffbeb', text: '#92400e' },
    fail: { label: '红灯拦截', icon: '🔴', bg: '#dc2626', fg: '#ffffff', rowBg: '#fef2f2', text: '#b91c1c' },
    skipped: { label: '跳过', icon: '⏭', bg: '#94a3b8', fg: '#ffffff', rowBg: '#f8fafc', text: '#64748b' },
};

window._lbLoadModelAudit = async function(jobId, opts) {
    opts = opts || {};
    const box = opts.target || document.getElementById(`lb-model-audit-${jobId}`);
    if (!box) return;
    box.innerHTML = `<div style="margin-top:10px; padding:8px 12px; background:#f8fafc; border:1px dashed #cbd5e1; border-radius:8px; font-size:11.5px; color:#64748b;">⏳ 正在跑模型准确度三道防线体检（数量闭合 / 几何物理 / 单方含量红线）…</div>`;
    try {
        const res = await fetch(`/api/budget/ai_eff/rpa_jobs/${jobId}/model_audit`, {
            method: opts.body ? 'POST' : 'GET',
            headers: opts.body ? { 'Content-Type': 'application/json' } : undefined,
            body: opts.body ? JSON.stringify(opts.body) : undefined,
        });
        const data = await res.json();
        if (!res.ok || data.status !== 'success') {
            box.innerHTML = `<div style="margin-top:10px; padding:8px 12px; background:#fef2f2; border:1px solid #fecaca; border-radius:8px; font-size:11.5px; color:#b91c1c;">⚠️ 模型体检失败：${_lbEsc(data.message || ('HTTP ' + res.status))}</div>`;
            return;
        }
        window._lbRenderModelAudit(data, box);
    } catch (e) {
        box.innerHTML = `<div style="margin-top:10px; padding:8px 12px; background:#fef2f2; border:1px solid #fecaca; border-radius:8px; font-size:11.5px; color:#b91c1c;">⚠️ 模型体检请求异常：${_lbEsc(String((e && e.message) || e))}</div>`;
    }
};

window._lbRenderModelAudit = function(data, box) {
    const meta = _lbAuditMeta[data.overall_status] || _lbAuditMeta.skipped;
    const counts = data.counts || {};
    // 钢筋口径徽章：防线 3 的含钢量是按「GTJ 原生 + 22G101 平法补算」合计吨位算的，
    // 徽章把来源摊开，避免看到 kg/m³ 绿灯却不知道吨位怎么来的。
    const rsSplit = _lbRebarSplitFromApi(data.rebar_source);
    // 独基口径徽章：防线 1 的独基项与防线 3 的砼/模板单方都已并入几何补算，
    // 徽章把「补了多少、占比多少」摊开，避免看到砼量增加却不知道来源。
    const fdSplit = _lbFoundationSplitFromApi(data.foundation_source);
    // 剪力墙口径徽章：防线 1 的剪力墙专项与防线 3 的砼/模板单方都已并入几何补算，
    // 徽章把「补了多少、占比多少、钢筋按什么口径」摊开，避免看到绿灯却不知道来源。
    const swSplit = _lbShearWallSplitFromApi(data.shear_wall_source);
    // 全绿判定：零红灯零黄灯才算真正全绿（跳过项不计入，属数据缺失而非通过）
    const allGreen = Number(counts.fail || 0) === 0 && Number(counts.warn || 0) === 0
        && Number(counts.pass || 0) > 0;
    const layerNames = {
        1: '防线 1 · 三层数量闭合对账（GFC2 编译统计 vs GTJ 实导）',
        2: '防线 2 · 数字孪生几何与物理交叉验算',
        3: '防线 3 · 行业单方含量红线审计',
    };

    const rowOf = (c) => {
        const m = _lbAuditMeta[c.status] || _lbAuditMeta.skipped;
        const advice = c.action_advice
            ? `<div style="margin-top:3px; color:${m.text}; font-size:10px; line-height:1.5;"><b>建议：</b>${_lbEsc(c.action_advice)}</div>` : '';
        return `<tr style="background:${m.rowBg};">
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; text-align:center; white-space:nowrap;">${m.icon}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; font-weight:700; color:#0f172a;">${_lbEsc(c.item)}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; color:#334155; font-family:monospace; font-size:10.5px;">${_lbEsc(c.measured)}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; color:#64748b; font-size:10.5px;">${_lbEsc(c.benchmark)}</td>
            <td style="padding:4px 6px; border-bottom:1px solid #e2e8f0; color:#475569; font-size:10.5px; line-height:1.5;">
                <span style="color:${m.text}; font-weight:700;">${m.label}</span> · ${_lbEsc(c.diagnosis)}${advice}
            </td>
        </tr>`;
    };

    const sections = [1, 2, 3].map((L) => {
        const list = (data.checks || []).filter((c) => Number(c.defense_layer) === L);
        if (!list.length) return '';
        const passN = list.filter((c) => c.status === 'pass').length;
        const warnN = list.filter((c) => c.status === 'warn').length;
        const failN = list.filter((c) => c.status === 'fail').length;
        return `<div style="margin-top:9px;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; background:#f1f5f9; border-left:3px solid #0f766e; padding:3px 8px; border-radius:3px;">
                <span style="font-size:11.5px; font-weight:800; color:#334155;">${layerNames[L]}</span>
                <span style="font-size:10.5px; color:#64748b;">${failN ? `🔴 ${failN} ` : ''}${warnN ? `🟡 ${warnN} ` : ''}✅ ${passN}</span>
            </div>
            <div style="overflow-x:auto; border:1px solid #e2e8f0; border-top:none; border-radius:0 0 6px 6px; background:#ffffff;">
                <table style="width:100%; border-collapse:collapse; font-size:11.5px; color:#0f172a;">
                    <thead><tr style="background:#f8fafc;">
                        <th style="padding:4px 6px; width:38px; text-align:center; color:#475569; font-weight:700;">状态</th>
                        <th style="padding:4px 6px; width:190px; text-align:left; color:#475569; font-weight:700;">检查项</th>
                        <th style="padding:4px 6px; width:230px; text-align:left; color:#475569; font-weight:700;">实测值</th>
                        <th style="padding:4px 6px; width:130px; text-align:left; color:#475569; font-weight:700;">基准区间</th>
                        <th style="padding:4px 6px; text-align:left; color:#475569; font-weight:700;">诊断与整改建议</th>
                    </tr></thead>
                    <tbody>${list.map(rowOf).join('')}</tbody>
                </table>
            </div>
        </div>`;
    }).join('');

    const redList = (data.red_flags || []).length
        ? `<div style="margin-top:7px; padding:6px 9px; background:#fef2f2; border:1px solid #fecaca; border-radius:5px; font-size:11px; color:#b91c1c; line-height:1.6;">
            <b>🔴 拦截项（严禁直接用于报价）：</b>${data.red_flags.map((f) => _lbEsc(f.item)).join('；')}
        </div>` : '';
    const yellowList = (data.yellow_warnings || []).length
        ? `<div style="margin-top:6px; padding:6px 9px; background:#fffbeb; border:1px solid #fde68a; border-radius:5px; font-size:11px; color:#92400e; line-height:1.6;">
            <b>🟡 预警项（建议复核后再出量）：</b>${data.yellow_warnings.map((f) => _lbEsc(f.item)).join('；')}
        </div>` : '';

    const trend = data.trend;
    const hist = (data.history || []).slice(0, 6);
    const trendHtml = trend ? (() => {
        const dir = trend.direction;
        // not_comparable：体检引擎升级导致评分口径变了，分数差不能当模型好坏
        const isNC = dir === 'not_comparable' || trend.comparable === false;
        const color = isNC ? '#b45309' : (dir === 'improved' ? '#166534' : (dir === 'worsened' ? '#b91c1c' : '#64748b'));
        const bg = isNC ? '#fffbeb' : (dir === 'improved' ? '#f0fdf4' : (dir === 'worsened' ? '#fef2f2' : '#f8fafc'));
        const arrow = isNC ? '⚖' : (dir === 'improved' ? '↑' : (dir === 'worsened' ? '↓' : '→'));
        const sign = (v) => (Number(v) > 0 ? '+' : '');
        const sd = Number(trend.score_delta || 0);
        const ncNote = isNC && trend.note
            ? `<div style="margin-top:2px; font-size:10.5px; color:${color}; line-height:1.5;">${_lbEsc(trend.note)}</div>`
            : '';
        return `<div style="margin-top:6px; font-size:11px; color:${color}; background:${bg}; border:1px solid ${color}33; border-radius:5px; padding:4px 8px; line-height:1.55;">
            ${arrow} 较上次（${_lbEsc(window.fmtCostTime ? window.fmtCostTime(trend.prev_created_at, 'short') : (trend.prev_created_at || '').replace('T', ' ').slice(5, 16))}，${Number(trend.prev_score || 0).toFixed(1)} 分${isNC ? '，引擎 ' + _lbEsc(trend.prev_engine_version || '未知') + ' → ' + _lbEsc(trend.cur_engine_version || '') : ''}）：
            健康分 <b>${sign(sd)}${sd}</b>　红灯 <b>${sign(trend.fail_delta)}${trend.fail_delta}</b>
            黄灯 <b>${sign(trend.warn_delta)}${trend.warn_delta}</b>　绿灯 <b>${sign(trend.pass_delta)}${trend.pass_delta}</b>
            ${ncNote}
        </div>`;
    })() : `<div style="margin-top:6px; font-size:10.5px; color:#94a3b8;">首次体检，已记入质量台账（整改后再次体检即可看到前后对比）</div>`;

    const histHtml = hist.length ? `
        <div style="margin-top:7px; border-top:1px dashed #e2e8f0; padding-top:6px;">
            <div style="font-size:11px; font-weight:800; color:#475569; margin-bottom:4px;">📈 质量台账（最近 ${hist.length} 次体检，新→旧）</div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
                ${hist.map((h, i) => {
                    const m = _lbAuditMeta[h.overall_status] || _lbAuditMeta.skipped;
                    return `<span title="${_lbEsc(h.summary_text || '')}" style="font-size:10.5px; background:${m.rowBg}; color:${m.text}; border:1px solid ${m.bg}33; border-radius:4px; padding:2px 7px;">${i === 0 ? '<b>本次</b> ' : ''}${m.icon} ${Number(h.score || 0).toFixed(1)} 分 · ${_lbEsc(window.fmtCostTime ? window.fmtCostTime(h.created_at, 'short') : (h.created_at || '').replace('T', ' ').slice(5, 16))}</span>`;
                }).join('')}
            </div>
        </div>` : '';

    const html = `
    <div style="margin-top:10px; padding:10px 12px; background:#ffffff; border:1px solid ${meta.bg}33; border-radius:8px; box-shadow:0 1px 3px rgba(15,23,42,.06);">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
            <div style="font-size:12.5px; font-weight:800; color:#0f172a;">🛡️ 模型准确度自动体检报告（三道防线）</div>
            <button type="button" class="cs-btn-blue" style="padding:2px 10px; font-size:11px;" onclick="window._lbLoadModelAudit(${data.job_id})">🔄 重新体检</button>
        </div>
        <div style="margin-top:7px; display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
            <span style="background:${meta.bg}; color:${meta.fg}; padding:4px 12px; border-radius:6px; font-size:13px; font-weight:800; letter-spacing:.3px;">${meta.icon} ${meta.label}</span>
            <span style="background:#0f172a; color:#ffffff; padding:4px 10px; border-radius:6px; font-size:12px; font-weight:800;">健康分 ${data.score}/100</span>
            <span style="font-size:11.5px; color:#475569;">🔴 ${counts.fail || 0} · 🟡 ${counts.warn || 0} · ✅ ${counts.pass || 0} · ⏭ ${counts.skipped || 0}</span>
            ${allGreen ? `<span style="background:#dcfce7; color:#15803d; border:1px solid #86efac; padding:3px 10px; border-radius:6px; font-size:11.5px; font-weight:800;">✅ 三道防线全绿 · 可直接用于报价</span>` : ''}
            <span style="font-size:11px; color:#64748b;">${_lbEsc(data.structure_label || '')}　建筑面积 ${Number(data.building_area || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })} m²</span>
            ${_lbRebarBadge(rsSplit)}
            ${_lbFoundationBadge(fdSplit)}
            ${_lbShearWallBadge(swSplit)}
        </div>
        <div style="margin-top:5px; font-size:11px; color:#475569; line-height:1.55;">${_lbEsc(data.summary_text || '')}</div>
        ${redList}${yellowList}
        ${sections}
        ${fdSplit && fdSplit.hasSupplement ? `<div style="margin-top:7px; padding:6px 9px; background:#ecfdf5; border:1px solid #a7f3d0; border-radius:5px; font-size:11px; color:#065f46; line-height:1.6;">
            🏗️ <b>独立基础几何补算已并入体检口径</b>：GTJ 实测 <b>${fdSplit.count} 个</b>独基，原生砼 <b>${fdSplit.nativeConc.toFixed(3)} m³</b> → 补算后 <b>${fdSplit.totalConc.toFixed(3)} m³</b>（补算 ${fdSplit.supConc.toFixed(3)} m³，占 ${fdSplit.sharePct.toFixed(1)}%）、侧模 <b>${fdSplit.totalForm.toFixed(3)} m²</b>。
            防线 1「独基数量 vs 砼体积」与防线 3「砼/模板单方含量」均按补算后口径判定，来源已在实测值里逐项标注。
            <div style="margin-top:2px; font-size:10px; color:#047857;">${_lbEsc(fdSplit.formula || '')}　｜　引擎 ${_lbEsc(fdSplit.engine || '-')}</div>
        </div>` : ''}
        ${swSplit && swSplit.hasSupplement ? `<div style="margin-top:7px; padding:6px 9px; background:#eff6ff; border:1px solid #bfdbfe; border-radius:5px; font-size:11px; color:#1e40af; line-height:1.6;">
            🧱 <b>剪力墙几何补算已并入体检口径</b>：图纸解析出 <b>${swSplit.segments} 段</b>剪力墙（墙长 ${swSplit.lengthM.toFixed(1)} m，覆盖 ${swSplit.floors.length} 层），
            GTJ 原生砼 <b>${swSplit.nativeConc.toFixed(3)} m³</b> → 补算后 <b>${swSplit.totalConc.toFixed(3)} m³</b>
            （补算 ${swSplit.supConc.toFixed(3)} m³，占 ${swSplit.sharePct.toFixed(1)}%）、侧模 <b>${swSplit.totalForm.toFixed(3)} m²</b>${swSplit.rebarT > 0 ? `、钢筋 <b>${swSplit.rebarT.toFixed(3)} t</b>（22G101 构造最小配筋率）` : ''}。
            防线 1「剪力墙 编译数 vs GTJ 实导工程量」与防线 3「砼/模板单方含量」均按补算后口径判定，来源已在实测值里逐项标注。
            <div style="margin-top:2px; font-size:10px; color:#2563eb;">${_lbEsc(swSplit.formula || '')}　｜　引擎 ${_lbEsc(swSplit.engine || '-')}　｜　协议缺口：Gfc2ForceNormalWall 字段位序无公开规范</div>
        </div>` : ''}
        ${trendHtml}
        ${histHtml}
        <div style="margin-top:8px; font-size:10.5px; color:#94a3b8; line-height:1.5;">
            数据源：config_json.gfc_takeoff（GFC2 编译统计 + GTJ2026 实测工程量）；基准区间为行业经验值，可按结构类型与地区覆盖。体检引擎 v${_lbEsc(data.engine_version || '-')}　体检时间 ${_lbEsc(window.fmtCostTime ? window.fmtCostTime(data.audited_at) : (data.audited_at || '').replace('T', ' '))}
        </div>
    </div>`;
    if (box) box.innerHTML = html;
};

window.lbRenderSopPreview = function(wfKey) {
    const box = document.getElementById('lb-rpa-sop-preview');
    const nav = document.getElementById('lb-workbench-step-nav');
    if (!box && !nav) return;
    const wf = window.LB_SOP_WORKFLOWS[wfKey];
    if (!wf) return;
    const liveJob = _lbActiveJob();
    const liveStepMap = {};
    if (liveJob) (liveJob.steps_state || []).forEach(x => { liveStepMap[x.step_id] = x.status; });
    if (window.LB_ACTIVE_SOP_STEP_IDX === null || window.LB_ACTIVE_SOP_STEP_IDX === undefined) {
        window.LB_ACTIVE_SOP_STEP_IDX = 0;
    }
    const stepsHtml = (wf.steps || []).map((s, idx) => {
        const active = window.LB_ACTIVE_SOP_STEP_IDX === idx;
        return `
        <div onclick="window.lbShowSopStepDetail('${_lbEsc(wfKey)}', ${idx})"
             title="点击查看本步详细步骤流程"
             style="background:${active ? '#f5f3ff' : '#ffffff'}; border:1px solid ${active ? '#7c3aed' : '#e2e8f0'}; border-top:3px solid ${active ? '#7c3aed' : '#0f766e'}; border-radius:7px; padding:9px 11px; display:flex; flex-direction:column; gap:5px; cursor:pointer; transition:all .15s;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
                <span style="font-size:11px; font-weight:800; color:#0f766e; background:#ccfbf1; padding:1px 7px; border-radius:4px;">第 ${idx + 1} 步 · ${_lbEsc(s.step_id)}</span>
                <span style="font-size:10.5px; color:#b45309; font-weight:700;">🔒 ${_lbEsc(s.gate_name)}</span>
            </div>
            <div style="font-size:12px; font-weight:800; color:#0f172a; line-height:1.35;">${_lbEsc(s.title.replace(/^S\d+\s*/, ''))}</div>
            ${s.verify_method ? `<div style="font-size:10.5px; color:#0369a1; background:#f0f9ff; border:1px solid #bae6fd; border-radius:4px; padding:3px 6px;">🧪 检验方式：${_lbEsc(s.verify_method)}</div>` : ''}
            <div style="font-size:11px; color:#334155; line-height:1.5;">
                ${(s.gate_criteria || []).map((c, i) => `<div style="margin-bottom:2px;"><span style="color:#0f766e; font-weight:700;">${i + 1}.</span> ${_lbEsc(c)}</div>`).join('')}
            </div>
            ${(s.sub_steps && s.sub_steps.length) ? `<div style="margin-top:3px; font-size:10.5px; color:#7c3aed; font-weight:700;">▸ 点击查看 ${s.sub_steps.length} 个详细子步骤 ↓</div>` : ''}
        </div>`;
    }).join('');

    const navHtml = (wf.steps || []).map((s, idx) => {
        const active = window.LB_ACTIVE_SOP_STEP_IDX === idx;
        const st = liveStepMap[s.step_id] || 'pending';
        const lamp = st === 'pass' ? '🟢' : (st === 'blocked' || st === 'error' ? '🛑' : (st === 'running' || st === 'queued' ? '⏳' : '⚪'));
        const title = String(s.title || '').replace(/^S\d+(\.\d+)?\s*/, '');
        return `<button type="button" class="cs-wb-step${active ? ' active' : ''}" onclick="window.lbShowSopStepDetail('${_lbEsc(wfKey)}', ${idx})">
            <span><b>${_lbEsc(s.step_id)} ${_lbEsc(title)}</b><span>${_lbEsc(s.gate_name || '')}</span></span>
            <span>${lamp} ${_lbStepStatusLabel(st)}</span>
        </button>`;
    }).join('');
    if (nav) {
        nav.innerHTML = `<div style="font-size:12px; font-weight:800; color:#0f172a; padding:4px 6px 8px;">${_lbEsc(wf.name || '步骤')}</div>${navHtml}`;
    }
    if (box) {
        box.innerHTML = `<div style="font-size:12px; color:#64748b;">${_lbEsc(wf.name || '')} · ${(wf.steps || []).length} 步</div>`;
    }
    // 若已有选中步骤，重绘底部详情（保持选中态）；由 lbShowSopStepDetail 触发的重绘不再回调，避免递归
    if (window.LB_ACTIVE_SOP_STEP_IDX !== null && !window._lbSopDetailRendering) {
        const s = (wf.steps || [])[window.LB_ACTIVE_SOP_STEP_IDX];
        if (s) window.lbShowSopStepDetail(wfKey, window.LB_ACTIVE_SOP_STEP_IDX, true);
    }
};

// ==============================================================================
// 官方手册随步导学、实时检索与红灯排错处方卡片渲染引擎
// ==============================================================================

// 记录用户折叠/展开导读卡片偏好（默认折叠）
window._lbManualGuideExpanded = window._lbManualGuideExpanded || false;
window._lbManualSearchDebounce = null;

window.lbToggleManualGuideCard = function() {
    window._lbManualGuideExpanded = !window._lbManualGuideExpanded;
    const body = document.getElementById('lb-manual-guide-body');
    const toggleBtn = document.getElementById('lb-manual-guide-toggle-btn');
    if (body) {
        body.style.display = window._lbManualGuideExpanded ? 'block' : 'none';
    }
    if (toggleBtn) {
        toggleBtn.innerHTML = window._lbManualGuideExpanded ? '收起导读 ▴' : '展开精讲 ▾';
    }
};

window.lbSearchManualQuery = function(software, defaultStep, customQuery) {
    const input = document.getElementById('lb-manual-search-kw');
    const resultBox = document.getElementById('lb-manual-search-results');
    const kw = (customQuery !== undefined ? customQuery : (input ? input.value : '')).trim();
    if (input && customQuery !== undefined) {
        input.value = customQuery;
    }
    if (!resultBox) return;

    resultBox.style.display = 'block';
    resultBox.innerHTML = '<div style="font-size:11px; color:#64748b; padding:8px 0;"><span style="display:inline-block; animation:spin 1s linear infinite;">⏳</span> 正在毫秒级检索官方完整操作手册知识库...</div>';

    const params = new URLSearchParams();
    if (software) params.append('software', software);
    if (kw) {
        params.append('q', kw);
    } else if (defaultStep) {
        params.append('step', defaultStep);
    }
    params.append('limit', '4');

    fetch(`/api/budget/ai_eff/manuals/query?${params.toString()}`)
        .then(r => r.json())
        .then(data => {
            if (!data || data.status !== 'success' || !data.chunks || !data.chunks.length) {
                resultBox.innerHTML = `<div style="font-size:11.5px; color:#94a3b8; padding:8px 0;">未在【${_lbEsc(software || '全库')}】官方手册中检索到与“${_lbEsc(kw || defaultStep)}”直接匹配的条款。建议精简或替换关键词。</div>`;
                return;
            }
            const costMs = data.latency_ms !== undefined ? `${data.latency_ms}ms` : '<10ms';
            const html = `
                <div style="font-size:11px; color:#059669; font-weight:700; margin-bottom:6px; display:flex; justify-content:space-between;">
                    <span>✓ 找到 ${data.chunks.length} 条相关手册内容</span>
                    <button type="button" onclick="document.getElementById('lb-manual-search-results').style.display='none'" style="border:none; background:transparent; color:#64748b; cursor:pointer; font-size:10.5px;">✕ 关闭</button>
                </div>
                ${data.chunks.map((c, idx) => `
                    <div style="margin-bottom:8px; padding:8px 10px; background:#fff; border:1px solid #e2e8f0; border-radius:5px; box-shadow:0 1px 2px rgba(0,0,0,0.03);">
                        <div style="font-size:11.5px; font-weight:700; color:#1e293b; display:flex; justify-content:space-between; align-items:center;">
                            <span style="color:#0284c7;">📖 ${_lbEsc(_lbStripMd(c.chapter_path || ''))}</span>
                            <span style="font-size:10px; background:#f0f9ff; color:#0369a1; padding:1px 5px; border-radius:3px;">${_lbEsc(c.software || '')} · ${_lbEsc(c.sop_step || '')}</span>
                        </div>
                        <div id="lb-manual-ck-content-${idx}" style="font-size:11.5px; color:#334155; line-height:1.65; margin-top:5px; max-height:92px; overflow:hidden; word-break:break-word;">${_lbRenderMdHtml(c.content || '')}</div>
                        <div style="display:flex; justify-content:flex-end; margin-top:3px;">
                            <button type="button" onclick="const el=document.getElementById('lb-manual-ck-content-${idx}'); if(el.style.maxHeight==='none'){el.style.maxHeight='92px';this.innerText='展开全文 ▾';}else{el.style.maxHeight='none';this.innerText='收起 ▴';}" style="border:none; background:transparent; color:#2563eb; font-size:10.5px; cursor:pointer; font-weight:600;">展开全文 ▾</button>
                        </div>
                    </div>
                `).join('')}
            `;
            resultBox.innerHTML = html;
        })
        .catch(err => {
            resultBox.innerHTML = `<div style="font-size:11.5px; color:#dc2626; padding:6px 0;">检索异常: ${_lbEsc(String(err))}</div>`;
        });
};

function _lbRenderManualGuideCard(software, wfKey, s, liveStep) {
    const bp = (liveStep && liveStep.manual_blueprint) || (s && s.manual_blueprint) || {};
    const functions = bp.functions || [];
    const chapters = bp.manual_chapters || (liveStep && liveStep.manual_chapters) || [];
    const whyThisStep = bp.why_this_step || '';
    const pitfallTips = bp.pitfall_tips || '';
    const reviewPoints = bp.review_checkpoints || [];
    const sid = s ? s.step_id : '';
    const isExpanded = window._lbManualGuideExpanded;

    const fnBadges = functions.map(f => `<span style="display:inline-block; font-size:11px; font-weight:600; color:#0f766e; background:#f0fdfa; border:1px solid #99f6e4; border-radius:3px; padding:1px 6px; margin:2px 4px 2px 0;">${_lbFormatInlineMd(f)}</span>`).join('');
    const chBadges = chapters.map(ch => `<div style="font-size:11px; color:#2563eb; background:#eff6ff; border:1px solid #bfdbfe; border-radius:4px; padding:3px 8px; margin-top:4px; word-break:break-all;">📖 ${_lbFormatInlineMd(ch)}</div>`).join('');
    const reviewList = reviewPoints.map(p => `<li style="margin-bottom:2px;">${_lbFormatInlineMd(p)}</li>`).join('');

    // 快捷热搜词
    const hotWords = ['方格网', '检查回路', '原位标注', '调差', '扣减', '检查井', '降板', '电子标', '安全文明施工费'];
    const hotTags = hotWords.map(w => `<button type="button" onclick="window.lbSearchManualQuery('${_lbEsc(software)}', '${_lbEsc(sid)}', '${_lbEsc(w)}')" style="border:1px solid #cbd5e1; background:#fff; color:#475569; border-radius:12px; font-size:10px; padding:1px 7px; cursor:pointer; margin-right:4px;">${_lbEsc(w)}</button>`).join('');

    return `
        <div style="background:#f8fafc; border:1px solid #cbd5e1; border-left:4px solid #3b82f6; border-radius:6px; padding:8px 12px; margin-bottom:12px;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
                <div style="display:flex; align-items:center; gap:6px;">
                    <span style="font-size:13px; font-weight:800; color:#1e3a8a;">📖 官方操作手册随步导学 & 师带徒精讲</span>
                    <span style="font-size:10.5px; background:#dbeafe; color:#1e40af; padding:1px 7px; border-radius:10px; font-weight:700;">${_lbEsc(software || '广联达')} · ${_lbEsc(sid)}</span>
                </div>
                <button type="button" id="lb-manual-guide-toggle-btn" onclick="window.lbToggleManualGuideCard()" style="border:1px solid #93c5fd; background:#fff; color:#1d4ed8; border-radius:4px; font-size:11px; font-weight:700; padding:2px 8px; cursor:pointer;">
                    ${isExpanded ? '收起导读 ▴' : '展开精讲 ▾'}
                </button>
            </div>

            <div id="lb-manual-guide-body" style="display:${isExpanded ? 'block' : 'none'}; margin-top:10px; border-top:1px dashed #cbd5e1; padding-top:8px;">
                ${whyThisStep ? `
                    <div style="margin-bottom:8px;">
                        <div style="font-size:11.5px; font-weight:800; color:#334155; margin-bottom:2px;">💡 为什么做这步：</div>
                        <div style="font-size:11px; color:#475569; line-height:1.6; background:#fff; padding:6px 9px; border-radius:4px; border:1px solid #e2e8f0;">${_lbRenderMdHtml(whyThisStep)}</div>
                    </div>` : ''}

                ${functions.length ? `
                    <div style="margin-bottom:8px;">
                        <div style="font-size:11.5px; font-weight:800; color:#334155; margin-bottom:3px;">🛠️ 官方推荐功能路径：</div>
                        <div>${fnBadges}</div>
                    </div>` : ''}

                ${pitfallTips ? `
                    <div style="margin-bottom:8px;">
                        <div style="font-size:11.5px; font-weight:800; color:#b45309; margin-bottom:2px;">⚠️ 常见避坑口诀（防漏算/重算）：</div>
                        <div style="font-size:11px; color:#78350f; background:#fef3c7; border:1px solid #fde68a; padding:5px 9px; border-radius:4px; line-height:1.5;">${_lbRenderMdHtml(pitfallTips)}</div>
                    </div>` : ''}

                ${reviewPoints.length ? `
                    <div style="margin-bottom:8px;">
                        <div style="font-size:11.5px; font-weight:800; color:#166534; margin-bottom:2px;">🔍 专家复核要点：</div>
                        <ul style="margin:0; padding-left:18px; font-size:11px; color:#14532d; line-height:1.5;">${reviewList}</ul>
                    </div>` : ''}

                ${chapters.length ? `
                    <div style="margin-bottom:8px;">
                        <div style="font-size:11.5px; font-weight:800; color:#1e40af; margin-bottom:2px;">📚 官方手册对应章节：</div>
                        <div>${chBadges}</div>
                    </div>` : ''}

                <!-- 手册实时检索框 -->
                <div style="margin-top:10px; padding:8px 10px; background:#f1f5f9; border-radius:6px; border:1px solid #e2e8f0;">
                    <div style="font-size:11.5px; font-weight:800; color:#1e293b; margin-bottom:4px; display:flex; justify-content:space-between; align-items:center;">
                        <span>🔎 官方操作手册检索</span>
                        <span style="font-size:10px; color:#64748b;">支持六大软件官方操作手册全文检索</span>
                    </div>
                    <div style="display:flex; gap:6px; margin-bottom:5px;">
                        <input type="text" id="lb-manual-search-kw" placeholder="输入任意算量/计价术语，如“检查井”“方格网”“回路”“扣减”..." style="flex:1; padding:4px 8px; border:1px solid #cbd5e1; border-radius:4px; font-size:11.5px;" onkeydown="if(event.key==='Enter')window.lbSearchManualQuery('${_lbEsc(software)}', '${_lbEsc(sid)}');" />
                        <button type="button" onclick="window.lbSearchManualQuery('${_lbEsc(software)}', '${_lbEsc(sid)}')" style="padding:4px 12px; background:#2563eb; color:#fff; border:none; border-radius:4px; font-size:11.5px; font-weight:700; cursor:pointer;">检索手册</button>
                        <button type="button" onclick="window.lbSearchManualQuery('${_lbEsc(software)}', '${_lbEsc(sid)}', '')" style="padding:4px 8px; background:#fff; border:1px solid #cbd5e1; color:#475569; border-radius:4px; font-size:11px; cursor:pointer;" title="查当前工步官方条款">本步条款</button>
                    </div>
                    <div style="display:flex; align-items:center; flex-wrap:wrap; gap:4px; margin-top:4px;">
                        <span style="font-size:10.5px; color:#64748b;">快捷热搜：</span>
                        ${hotTags}
                    </div>
                    <div id="lb-manual-search-results" style="display:none; margin-top:8px; max-height:280px; overflow-y:auto; border-top:1px solid #cbd5e1; padding-top:6px;"></div>
                </div>
            </div>
        </div>
    `;
}

function _lbRenderPrescriptionCard(software, sid, prescriptions) {
    if (!prescriptions || !prescriptions.length) return '';
    return `
        <div style="background:#fff1f2; border:1px solid #fecdd3; border-left:4px solid #e11d48; border-radius:6px; padding:9px 12px; margin-top:8px; margin-bottom:8px;">
            <div style="font-size:12px; font-weight:800; color:#9f1239; display:flex; align-items:center; gap:6px; margin-bottom:6px;">
                <span>🩺 官方手册排错处方（门禁拦截指引）</span>
                <span style="font-size:10px; background:#ffe4e6; color:#be123c; padding:1px 6px; border-radius:3px;">${_lbEsc(software || '')} · ${_lbEsc(sid)}</span>
            </div>
            <div style="font-size:11px; color:#4c0519; margin-bottom:6px;">系统已从官方手册知识库中提取 Top 3 相关规范与操作自愈指引，请对照官方要求检查模型数据：</div>
            ${prescriptions.map((p, idx) => `
                <div style="background:#fff; border:1px solid #ffe4e6; border-radius:4px; padding:6px 9px; margin-bottom:5px;">
                    <div style="font-size:11px; font-weight:700; color:#b91c1c;">📍 ${_lbEsc(_lbStripMd(p.chapter || ''))}</div>
                    <div style="font-size:10.5px; color:#374151; line-height:1.55; margin-top:3px; max-height:85px; overflow-y:auto;">${_lbRenderMdHtml(p.snippet || '')}</div>
                </div>
            `).join('')}
        </div>
    `;
}

// 点击 SOP 预览中的某一步 → 底部详情区按先后次序展示该步的详细子步骤（含逐子步门禁与状态机约束）
window.lbShowSopStepDetail = function(wfKey, stepIdx, keepScroll) {
    const wf = window.LB_SOP_WORKFLOWS[wfKey];
    const box = document.getElementById('lb-sop-step-detail');
    if (!wf || !box) return;
    const steps = wf.steps || [];
    const s = steps[stepIdx];
    if (!s) return;
    window.LB_ACTIVE_SOP_STEP_IDX = stepIdx;

    // 重绘卡片以刷新选中高亮（lbRenderSopPreview 会回调本函数刷新详情，
    // 用 _rendering 标志阻止递归重建详情面板）
    const prevBox = document.getElementById('lb-rpa-sop-preview');
    if (prevBox && !window._lbSopDetailRendering) {
        window._lbSopDetailRendering = true;
        try { window.lbRenderSopPreview(wfKey); } finally { window._lbSopDetailRendering = false; }
    }

    // 关联到当前任务的该步运行态（若有 job）
    let liveJob = null;
    let liveStep = null;
    try {
        liveJob = _lbActiveJob();
        if (liveJob) liveStep = (liveJob.steps_state || []).find(x => x.step_id === s.step_id);
    } catch (e) {}
    const liveStepMap = {};
    if (liveJob) (liveJob.steps_state || []).forEach(x => { liveStepMap[x.step_id] = x.status; });

    const subDefs = s.sub_steps || [];
    const liveSubs = (liveStep && liveStep.sub_steps) || [];
    const liveMap = {};
    liveSubs.forEach(x => { liveMap[x.sub_id] = x; });

    // 上一步/下一步的实际状态 → 决定"锁定"提示
    const prevStep = stepIdx > 0 ? steps[stepIdx - 1] : null;
    const nextStep = stepIdx < steps.length - 1 ? steps[stepIdx + 1] : null;
    const stepStateIcon = sid => {
        const st = liveStepMap[sid];
        return st === 'pass' ? '🟢' : (st === 'blocked' ? '🛑' : '🔒');
    };
    const prevPassed = !prevStep || liveStepMap[prevStep.step_id] === 'pass';
    const chainHtml = `
        <div style="display:flex; align-items:center; flex-wrap:wrap; gap:6px; margin-bottom:10px; font-size:11px;">
            ${prevStep ? `<span style="padding:2px 8px; background:${prevPassed ? '#dcfce7' : '#fee2e2'}; border:1px solid ${prevPassed ? '#86efac' : '#fca5a5'}; border-radius:4px; color:${prevPassed ? '#166534' : '#991b1b'};">${stepStateIcon(prevStep.step_id)} 上一步 ${_lbEsc(prevStep.step_id)}：${_lbEsc(prevStep.gate_name)}</span><span style="color:#94a3b8;">— ${prevPassed ? '检验通过 →' : '未通过·本步锁定 ←'} </span>` : '<span style="padding:2px 8px; background:#dcfce7; border-radius:4px; color:#166534;">起点：本步为首步</span>'}
            <span style="padding:2px 9px; background:#ede9fe; border:1px solid #7c3aed; border-radius:4px; color:#5b21b6; font-weight:800;">当前 ${_lbEsc(s.step_id)}：${_lbEsc(s.gate_name)}</span>
            ${nextStep ? `<span style="color:#94a3b8;">— 本步通过后解锁 →</span><span style="padding:2px 8px; background:#f1f5f9; border:1px solid #cbd5e1; border-radius:4px; color:#475569;">${stepStateIcon(nextStep.step_id)} 下一步 ${_lbEsc(nextStep.step_id)}：${_lbEsc(nextStep.gate_name)}</span>` : '<span style="padding:2px 8px; background:#fef3c7; border-radius:4px; color:#92400e;">终点：全工序完成</span>'}
        </div>`;

    let stepsHtml;
    if (!subDefs.length) {
        stepsHtml = `<div style="font-size:12px; color:#64748b; padding:10px; background:#f8fafc; border-radius:6px;">本步暂未定义详细子步骤。${_lbEsc(s.operation || '')}</div>`;
    } else {
        stepsHtml = subDefs.map((ss, i) => {
            const live = liveMap[ss.sub_id] || {};
            let st = 'pending';
            if (live.status === 'pending') {
                st = 'pending';
            } else if (live.gate_passed === true || live.status === 'pass') {
                st = 'pass';
            } else if (live.status === 'blocked' || live.status === 'error' || (live.gate_passed === false && live.status && live.status !== 'pending')) {
                st = 'blocked';
            }
            const icon = st === 'pass' ? '🟢' : (st === 'blocked' ? '🛑' : '⚪');
            const badgeColor = st === 'pass' ? '#166534' : (st === 'blocked' ? '#991b1b' : '#64748b');
            const liveChecks = live.checks || [];
            const failedChecks = liveChecks.filter(c => !c.passed);
            let subChecksHtml = '';
            if (st === 'blocked' && failedChecks.length) {
                subChecksHtml = `<div style="margin-top:4px; padding-left:4px;">${failedChecks.map(c => `<div style="font-size:11px; color:#b91c1c;">✗ ${_lbEsc(c.item || '')}${c.detail ? `：${_lbEsc(c.detail)}` : ''}</div>`).join('')}</div>`;
            } else if (liveChecks.length) {
                const itemsHtml = liveChecks.map(c => `<div style="font-size:10.5px; color:${c.passed ? '#15803d' : '#b91c1c'};">${c.passed ? '✓' : '✗'} ${_lbEsc(c.item || '')}${c.detail ? `：${_lbEsc(c.detail)}` : ''}</div>`).join('');
                subChecksHtml = `<details style="margin-top:4px;"><summary style="font-size:10.5px; color:#64748b; cursor:pointer; user-select:none;">查看核验明细（${liveChecks.filter(c => c.passed).length}/${liveChecks.length} 项通过）</summary><div style="margin-top:3px; padding-left:6px; border-left:2px solid #e2e8f0;">${itemsHtml}</div></details>`;
            }
            const artHtml = liveJob ? renderSubstepArtifacts(ss.sub_id, liveJob, live) : '';
            const runnable = ss.sub_id === 'S1.1' || ss.sub_id === 'S1.2' || ss.sub_id === 'S1.3' || ss.sub_id === 'S1.4' || ss.sub_id === 'S1.5' || ss.sub_id === 'S1.6' || ss.sub_id === 'S1.7' || ss.sub_id === 'S1.8';
            const rerun = st === 'pass' || !!artHtml;
            const runLabel = rerun ? '重新执行' : '执行';
            const runBtn = liveJob
                ? `<button type="button" ${runnable ? '' : 'disabled'} onclick="window.lbRunJobSubstep(${liveJob.id}, '${_lbEsc(ss.sub_id)}', this)" style="padding:2px 9px; background:${runnable ? '#0f766e' : '#94a3b8'}; color:#fff; border:none; border-radius:4px; font-size:10.5px; font-weight:700; cursor:${runnable ? 'pointer' : 'not-allowed'};" title="${runnable ? (rerun ? '重新执行并刷新成果' : '执行本步骤') : '暂未开放'}">${runLabel}</button>`
                : '';

            // 子步若被拦截且存在官方排错处方，展示精简版提示条
            let subPrescriptionHtml = '';
            if (st === 'blocked' && live.manual_prescriptions && live.manual_prescriptions.length) {
                const subRx = live.manual_prescriptions[0];
                subPrescriptionHtml = `
                    <div style="margin-top:5px; padding:4px 8px; background:#fff1f2; border:1px solid #fecdd3; border-radius:4px; font-size:10.5px; color:#9f1239;">
                        <strong>排错建议：</strong>${_lbFormatInlineMd(subRx.chapter || '')}
                        ${subRx.snippet ? `<div style="color:#475569; margin-top:2px; font-size:10px; line-height:1.45; max-height:68px; overflow:hidden;">${_lbRenderMdHtml(subRx.snippet)}</div>` : ''}
                    </div>`;
            }

            const showOp = st === 'pending' && ss.operation;
            const summaryText = (live.gate_summary && live.gate_summary !== '待执行' && !/未到该微步/.test(live.gate_summary)) ? live.gate_summary : '';

            return `
            <div style="display:flex; gap:10px; align-items:stretch;">
                <div style="display:flex; flex-direction:column; align-items:center; min-width:26px;">
                    <div style="width:26px; height:26px; border-radius:50%; background:${st === 'pass' ? '#dcfce7' : (st === 'blocked' ? '#fee2e2' : '#ede9fe')}; border:1px solid ${st === 'pass' ? '#86efac' : (st === 'blocked' ? '#fca5a5' : '#c4b5fd')}; display:flex; align-items:center; justify-content:center; font-size:11px; font-weight:800; color:#5b21b6;">${i + 1}</div>
                    ${i < subDefs.length - 1 ? '<div style="flex:1; width:2px; background:linear-gradient(#c4b5fd,#c4b5fd); margin:2px 0;"></div>' : ''}
                </div>
                <div style="flex:1; margin-bottom:${i < subDefs.length - 1 ? '10px' : '0'}; padding:8px 11px; background:#fafafa; border:1px solid #e5e7eb; border-radius:6px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
                        <div style="font-size:12.5px; font-weight:800; color:#1e293b;">${icon} ${_lbEsc(ss.sub_id)} ${_lbEsc(ss.title)}</div>
                        <div style="display:flex; align-items:center; gap:6px;">
                            ${runBtn}
                            <span style="font-size:10.5px; font-weight:700; color:${badgeColor};">${st === 'pass' ? '已完成' : (st === 'blocked' ? '需处理' : '待执行')}</span>
                        </div>
                    </div>
                    ${showOp ? `<div style="font-size:11px; color:#64748b; margin-top:3px;">${_lbEsc(ss.operation)}</div>` : ''}
                    ${summaryText ? `<div style="font-size:11.5px; color:${badgeColor}; font-weight:600; margin-top:4px;">${_lbEsc(summaryText)}</div>` : ''}
                    ${subChecksHtml}
                    ${subPrescriptionHtml}
                    ${artHtml}
                </div>
            </div>`;
        }).join('');
    }

    const software = (liveJob && liveJob.software) || wf.software || '广联达';
    const guideHtml = _lbRenderManualGuideCard(software, wfKey, s, liveStep);

    // 门禁红灯拦截处方：父步处于 blocked/error，或者任一子步真正处于 blocked/error
    const firstBlockedSub = (liveSubs || []).find(x => x.status === 'blocked' || x.status === 'error' || (x.gate_passed === false && x.status && x.status !== 'pending'));
    const isStepBlocked = (liveStep && (liveStep.status === 'blocked' || liveStep.status === 'error')) || false;
    const isAnyBlocked = isStepBlocked || !!firstBlockedSub;
    let prescriptions = (liveStep && liveStep.manual_prescriptions) || [];
    if (!prescriptions.length && firstBlockedSub && firstBlockedSub.manual_prescriptions) {
        prescriptions = firstBlockedSub.manual_prescriptions;
    }
    const blockedStepId = (firstBlockedSub && firstBlockedSub.sub_id) || s.step_id;
    const prescriptionHtml = isAnyBlocked ? _lbRenderPrescriptionCard(software, blockedStepId, prescriptions) : '';

    box.style.display = 'block';
    box.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
            <div style="font-size:13px; font-weight:800; color:#5b21b6;">📋 第 ${stepIdx + 1} 步 ${_lbEsc(s.step_id)} 详细流程 — ${_lbEsc(s.gate_name)}</div>
            <div style="display:flex; gap:6px;">
                <button onclick="window.lbAutopilotStart('step:${_lbEsc(s.step_id)}', this)" style="padding:3px 10px; background:#7c3aed; color:#fff; border:none; border-radius:4px; font-size:11.5px; font-weight:600; cursor:pointer;" title="工作台从S1按门禁推进，跑到本步通过后自动停止，不进下一步">▶️ 本步自主运行</button>
                <button onclick="document.getElementById('lb-sop-step-detail').style.display='none'" style="padding:3px 8px; background:#fff; border:1px solid #cbd5e1; border-radius:4px; font-size:11.5px; cursor:pointer;">收起</button>
            </div>
        </div>
        ${chainHtml}
        ${guideHtml}
        ${prescriptionHtml}
        ${s.step_id === 'S1' && liveJob ? _lbRenderS1StageBar(liveJob, liveStep, subDefs) : ''}
        ${stepsHtml}
    `;
    if (!keepScroll) {
        try { box.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } catch (e) {}
    }
    window._lbS1DelivLoadingIds = window._lbS1DelivLoadingIds || {};
    if (liveJob && !(window.LB_S1_DELIV || {})[liveJob.id] && !window._lbS1DelivLoadingIds[liveJob.id]) {
        const reqJobId = liveJob.id;
        window._lbS1DelivLoadingIds[reqJobId] = true;
        fetch(`/api/budget/ai_eff/rpa_jobs/${reqJobId}/s1_deliverables`)
            .then(r => r.json())
            .then(data => {
                if (data && data.status === 'success') {
                    window.LB_S1_DELIV = window.LB_S1_DELIV || {};
                    window.LB_S1_DELIV[reqJobId] = data;
                    // 防串台：旧工程的慢响应回来时，用户可能已切到别的工程，此时只缓存不重绘
                    if (Number(window.LB_ACTIVE_JOB_ID) === Number(reqJobId)
                        && window.LB_ACTIVE_SOP_STEP_IDX === stepIdx) {
                        window.lbShowSopStepDetail(wfKey, stepIdx, true);
                    }
                }
            })
            .catch(() => {})
            .finally(() => { delete window._lbS1DelivLoadingIds[reqJobId]; });
    }
};

function _lbStepBadgeStyle(st) {
    if (st === 'pass') return 'background:#dcfce7; color:#166534; border:1px solid #86efac;';
    if (st === 'blocked' || st === 'error') return 'background:#fee2e2; color:#991b1b; border:1px solid #fca5a5;';
    if (st === 'running' || st === 'queued') return 'background:#e0f2fe; color:#0369a1; border:1px solid #7dd3fc;';
    return 'background:#f1f5f9; color:#64748b; border:1px solid #cbd5e1;';
}

function _lbStepIcon(st) {
    if (st === 'pass') return '🟢';
    if (st === 'blocked' || st === 'error') return '🛑';
    if (st === 'running' || st === 'queued') return '⏳';
    return '⚪';
}

function _lbGetToken() {
    let tok = window.COST_STUDIO_TOKEN || window.__COST_STUDIO_TOKEN__ || '';
    if (!tok) {
        try { tok = localStorage.getItem('cost_studio_token') || ''; } catch (e) {}
    }
    return String(tok || '').trim();
}

function _lbPdfViewUrl(jobId, fp) {
    const tok = _lbGetToken();
    return `/api/budget/ai_eff/rpa_jobs/${encodeURIComponent(jobId)}/view_pdf?path=${encodeURIComponent(fp)}${tok ? `&token=${encodeURIComponent(tok)}` : ''}`;
}

function _lbArtifactDownloadUrl(jobId, kind) {
    const tok = _lbGetToken();
    return `/api/budget/ai_eff/rpa_jobs/${encodeURIComponent(jobId)}/download_artifact?kind=${encodeURIComponent(kind)}${tok ? `&token=${encodeURIComponent(tok)}` : ''}`;
}

function _lbArtifactPreviewUrl(jobId, kind) {
    const tok = _lbGetToken();
    return `/api/budget/ai_eff/rpa_jobs/${encodeURIComponent(jobId)}/preview_artifact?kind=${encodeURIComponent(kind)}${tok ? `&token=${encodeURIComponent(tok)}` : ''}`;
}

function _lbEnsurePreviewModal() {
    let modal = document.getElementById('lb-artifact-preview-modal');
    if (modal) return modal;
    modal = document.createElement('div');
    modal.id = 'lb-artifact-preview-modal';
    modal.style.cssText = 'display:none; position:fixed; inset:0; z-index:100000; background:rgba(15,23,42,.6); backdrop-filter:blur(2px);';
    modal.innerHTML = `
        <div style="position:absolute; left:2vw; right:2vw; top:2vh; bottom:2vh; background:#fff; border-radius:10px; display:flex; flex-direction:column; box-shadow:0 25px 65px rgba(0,0,0,.35); overflow:hidden;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; padding:10px 16px; border-bottom:1px solid #e2e8f0; background:#f8fafc;">
                <div id="lb-preview-title" style="font-size:14px; font-weight:800; color:#0f172a;"></div>
                <div style="display:flex; gap:8px; align-items:center;">
                    <a id="lb-preview-newtab" href="#" target="_blank" style="display:none; padding:5px 12px; background:#1d4ed8; color:#fff; border-radius:5px; font-size:12px; font-weight:700; text-decoration:none;">在新标签页打开 ↗</a>
                    <button type="button" id="lb-preview-close" style="padding:5px 12px; background:#fff; border:1px solid #cbd5e1; border-radius:5px; font-size:12px; font-weight:700; color:#475569; cursor:pointer;">✕ 关闭</button>
                </div>
            </div>
            <div id="lb-preview-body" style="flex:1; overflow:auto; padding:12px; background:#fff;"></div>
        </div>`;
    document.body.appendChild(modal);
    modal.addEventListener('click', (ev) => { if (ev.target === modal) modal.style.display = 'none'; });
    const closeBtn = modal.querySelector('#lb-preview-close');
    if (closeBtn) closeBtn.addEventListener('click', () => { modal.style.display = 'none'; });
    window.addEventListener('keydown', (ev) => {
        if (ev.key === 'Escape' && modal.style.display !== 'none') {
            modal.style.display = 'none';
        }
    });
    window.closeLbFilePreview = function() {
        modal.style.display = 'none';
    };
    return modal;
}

function _lbRenderSheetTable(sheet) {
    const header = sheet.header || [];
    const rows = sheet.rows || [];
    const head = header.map(cell => `<th style="position:sticky; top:0; background:#e2e8f0; padding:4px 6px; border:1px solid #cbd5e1; font-size:11px; white-space:nowrap;">${_lbEsc(cell)}</th>`).join('');
    const body = rows.map(row => `<tr>${(row || []).map(cell => `<td style="padding:3px 6px; border:1px solid #e2e8f0; font-size:11px; white-space:nowrap;">${_lbEsc(cell)}</td>`).join('')}</tr>`).join('');
    const note = sheet.truncated ? `<div style="font-size:11px; color:#b45309; margin-bottom:6px;">行数较多，当前显示前 ${rows.length} 行。</div>` : '';
    return `${note}<div style="overflow:auto; max-height:68vh;"><table style="border-collapse:collapse;"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

window.lbPreviewPdf = function(jobId, fp, name) {
    const url = _lbPdfViewUrl(jobId, fp);
    const modal = _lbEnsurePreviewModal();
    const titleEl = modal.querySelector('#lb-preview-title');
    if (titleEl) titleEl.textContent = '📑 ' + (name || 'PDF 预览');
    const tab = modal.querySelector('#lb-preview-newtab');
    if (tab) {
        tab.style.display = 'inline-flex';
        tab.href = url;
    }
    const body = modal.querySelector('#lb-preview-body');
    if (body) {
        body.style.padding = '0';
        body.innerHTML = `<iframe src="${String(url).replace(/"/g, '%22')}" style="width:100%; height:100%; border:0; background:#fff;" title="PDF"></iframe>`;
    }
    modal.style.display = 'block';
};

window.lbPreviewArtifact = async function(jobId, kind, customTitle) {
    const modal = _lbEnsurePreviewModal();
    const defaultTitles = {
        excel: '📊 图纸梳理及造价相关数据提取表.xlsx',
        word: '📝 图纸会审与造价答疑问题记录.docx',
        s12_excel: '📊 跨图深度审图与矛盾缺漏诊断表.xlsx',
        s12_word: '📝 图纸会审与跨图矛盾专项答疑函.docx',
        s13_excel: '🗂️ S1.3_11类图纸专业分拣与导图路由表.xlsx',
        s14_excel: '📐 S1.4_总说明矢量直读与GTJ工程设置前置表.xlsx',
        s15_excel: '🏢 S1.5_楼层标高闭合与GTJ楼层设置录入表.xlsx',
        s16_excel: '🧱 S1.6_逐层砼砂浆强度与保护层矩阵表.xlsx',
        s17_excel: '🚪 S1.7_门窗表与GTJ关键导图清单.xlsx',
        s18_excel: '📐 S1.8_图纸1比1比例几何验证与异常标注台账.xlsx',
    };
    const titleEl = modal.querySelector('#lb-preview-title');
    const safeCustom = customTitle && !/\.json\b/i.test(String(customTitle)) ? customTitle : '';
    if (titleEl) titleEl.textContent = safeCustom || defaultTitles[kind] || '成果预览';
    const bodyEarly = modal.querySelector('#lb-preview-body');
    if (LB_HIDDEN_ARTIFACT_KINDS[String(kind || '').toLowerCase()] || /\.json$/i.test(String(kind || ''))) {
        if (bodyEarly) bodyEarly.innerHTML = '<div style="color:#64748b;">该类型不在细部成果预览范围内。</div>';
        modal.style.display = 'block';
        return;
    }
    const tab = modal.querySelector('#lb-preview-newtab');
    if (tab) tab.style.display = 'none';
    const body = modal.querySelector('#lb-preview-body');
    if (!body) return;
    body.style.padding = '12px';
    body.innerHTML = '<div style="padding:24px; color:#0f766e; font-weight:700;">正在读取…</div>';
    modal.style.display = 'block';
    try {
        const res = await fetch(_lbArtifactPreviewUrl(jobId, kind));
        const data = await res.json();
        if (!res.ok || !data || data.status !== 'success') {
            body.innerHTML = `<div style="color:#991b1b;">预览失败：${_lbEsc((data && data.message) || ('HTTP ' + res.status))}</div>`;
            return;
        }
        const isExcel = kind === 'excel' || kind === 's12_excel' || kind === 's13_excel' || kind === 's14_excel' || kind === 's15_excel' || kind === 's16_excel' || kind === 's17_excel' || kind === 's18_excel';
        const isWord = kind === 'word' || kind === 's12_word';
        if (titleEl && data.name && /\.(xlsx|xls|docx|doc|pdf)$/i.test(String(data.name)) && !/\.json\b/i.test(String(data.name))) {
            const prefix = isExcel ? '📊 ' : (isWord ? '📝 ' : '👁️ ');
            titleEl.textContent = prefix + data.name;
        }
        if (isExcel) {
            const sheets = data.sheets || [];
            if (!sheets.length) {
                body.innerHTML = '<div>工作簿没有工作表。</div>';
                return;
            }
            const tabs = sheets.map((sheet, index) => `<button type="button" data-sheet="${index}" style="padding:4px 10px; margin:0 6px 8px 0; border-radius:5px; border:1px solid #86efac; background:${index === 0 ? '#166534' : '#f0fdf4'}; color:${index === 0 ? '#fff' : '#166534'}; font-size:12px; font-weight:700; cursor:pointer;">${_lbEsc(sheet.name)} (${sheet.row_count || 0})</button>`).join('');
            const tables = sheets.map((sheet, index) => `<div data-sheet-panel="${index}" style="display:${index === 0 ? 'block' : 'none'};">${_lbRenderSheetTable(sheet)}</div>`).join('');
            body.innerHTML = `<div>${tabs}</div>${tables}`;
            body.querySelectorAll('[data-sheet]').forEach(btn => {
                btn.addEventListener('click', () => {
                    const idx = btn.getAttribute('data-sheet');
                    body.querySelectorAll('[data-sheet]').forEach(item => {
                        const on = item.getAttribute('data-sheet') === idx;
                        item.style.background = on ? '#166534' : '#f0fdf4';
                        item.style.color = on ? '#fff' : '#166534';
                    });
                    body.querySelectorAll('[data-sheet-panel]').forEach(panel => {
                        panel.style.display = panel.getAttribute('data-sheet-panel') === idx ? 'block' : 'none';
                    });
                });
            });
            return;
        }
        if (isWord) {
            const paras = (data.paragraphs || []).map(text => `<div style="margin:0 0 8px; font-size:13px; line-height:1.65; color:#1e293b;">${_lbRenderMdHtml(text)}</div>`).join('');
            const tables = (data.tables || []).map((table, tableIndex) => {
                const rows = (table.rows || []).map((row, rowIndex) => {
                    const tag = rowIndex === 0 ? 'th' : 'td';
                    const cells = (row || []).map(cell => `<${tag} style="padding:4px 6px; border:1px solid #cbd5e1; font-size:12px; text-align:left; ${rowIndex === 0 ? 'background:#e0f2fe;' : ''}">${_lbFormatInlineMd(cell)}</${tag}>`).join('');
                    return `<tr>${cells}</tr>`;
                }).join('');
                return `<div style="font-size:12px; font-weight:800; margin:12px 0 4px; color:#0369a1;">表 ${tableIndex + 1}</div><div style="overflow:auto;"><table style="border-collapse:collapse; width:100%;">${rows}</table></div>`;
            }).join('');
            body.innerHTML = `<h2 style="margin:0 0 10px; font-size:16px; color:#0f172a;">${_lbFormatInlineMd(data.title || data.name || '')}</h2>${paras}${tables}`;
            return;
        }
        body.innerHTML = '<div style="color:#64748b;">该成果请使用「下载原文件」查看。</div>';
    } catch (err) {
        body.innerHTML = `<div style="color:#991b1b;">预览失败：${_lbEsc(err && err.message ? err.message : err)}</div>`;
    }
};

window.lbConvertJobPdfs = async function(jobId, mode, btn, forceWinCad) {
    if (!jobId) return;
    const useWinCad = Boolean(forceWinCad);
    if (useWinCad) {
        const ok = confirm('将调度 Windows 工作站「广联达 CAD 快速看图 6.5」强制重转全套图纸为原生高清无重叠矢量 PDF（适用于天正未转 T3、冷门字体或复杂合图，耗时约 1~3 分钟），是否继续？');
        if (!ok) return;
    }
    const orig = btn ? btn.innerText : '';
    if (btn) {
        btn.disabled = true;
        btn.innerText = useWinCad ? '⏳ Windows原生CAD重转中...' : (mode === 'all' ? '⏳ 全套转高清PDF中...' : '⏳ 核心图转PDF中...');
    }
    try {
        const res = await fetch(`/api/budget/ai_eff/rpa_jobs/${encodeURIComponent(jobId)}/convert_pdfs`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ mode: mode || 'key', force: useWinCad, force_win_cad: useWinCad }),
        });
        const data = await res.json();
        if (data.status === 'success') {
            const cnt = (data.hd_pdf_summary && data.hd_pdf_summary.succeeded) || ((data.project_spec && data.project_spec.hd_pdfs) || []).length || (data.hd_pdfs || []).length;
            await window.lbAiEffLoadRpaJobs();
            try { window.lbInspectJobStep(jobId, 'S1'); } catch (e) {}
            alert(useWinCad
                ? `✅ Windows 原生 CAD 快速看图 6.5 重转完成！最新单图 PDF 已刷新，可直接点击在线高清缩放看图。`
                : `✅ 高清矢量 PDF 转换完成！本次成功生成 ${cnt} 份，可直接点击在线高清缩放看图。`);
        } else {
            alert(`❌ 转换失败：${data.message || '未知错误'}`);
        }
    } catch (e) {
        alert(`❌ 请求异常：${e}`);
    } finally {
        if (btn) { btn.disabled = false; btn.innerText = orig; }
    }
};

function _lbJsAttr(s) {
    return String(s ?? '').replace(/\\/g, '\\\\').replace(/'/g, "\\'");
}

function _lbFindLiveSub(job, subId) {
    const stepId = String(subId || '').split('.')[0];
    const step = ((job && job.steps_state) || []).find(s => s.step_id === stepId);
    return (((step && step.sub_steps) || []).find(x => x.sub_id === subId)) || null;
}

function _lbRenderS1StageBar(job, liveStep, subDefs) {
    if (!job) return '';
    const outFolder = job.output_folder || (job.project_spec && job.project_spec.project_output_root) || '';
    const total = (subDefs || []).length;
    const subs = (liveStep && liveStep.sub_steps) || [];
    const passed = subs.filter(x => x.gate_passed === true).length;
    const pct = total ? Math.min(100, Math.round((passed / total) * 100)) : 0;
    const rawStatus = (liveStep && liveStep.status) || 'pending';
    const statusLabel = (rawStatus === 'partial' || (passed > 0 && passed < total && rawStatus !== 'pass'))
        ? '推进中'
        : _lbStepStatusLabel(rawStatus);
    return `
        <div style="margin:0 0 8px; padding:7px 10px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px;">
            <div style="font-size:11.5px; color:#334155; line-height:1.45;">📁 项目总卷宗路径：${outFolder ? `<b style="font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-weight:700;">${_lbEsc(outFolder)}</b>` : '<span style="color:#94a3b8;">尚未写入</span>'}</div>
            <div style="margin-top:5px; display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                <span style="font-size:12px; font-weight:800; color:#0f172a;">S1 阶段总览</span>
                <span style="font-size:11.5px; color:#475569;">${passed}/${total || 0} 细部已通过 · ${_lbEsc(statusLabel)}</span>
                <div style="flex:1; min-width:96px; max-width:280px; height:6px; background:#e2e8f0; border-radius:99px; overflow:hidden;" title="S1 推进 ${pct}%">
                    <div style="width:${pct}%; height:100%; background:#0f766e;"></div>
                </div>
            </div>
        </div>`;
}

const LB_HIDDEN_ARTIFACT_KINDS = { spec: 1, inventory: 1, json: 1, s12_json: 1, s13_json: 1, s14_json: 1, s15_json: 1, s16_json: 1, s17_json: 1, s18_json: 1 };
const LB_PREVIEW_KINDS = { excel: 1, word: 1, s12_excel: 1, s12_word: 1, s13_excel: 1, s14_excel: 1, s15_excel: 1, s16_excel: 1, s17_excel: 1, s18_excel: 1 };

function _lbArtifactFileRow(jobId, file) {
    const kind = String(file.kind || '').toLowerCase();
    if (LB_HIDDEN_ARTIFACT_KINDS[kind]) return '';
    const name = String(file.name || file.title || '').replace(/^[📊📝📑🗂️📐🏢🧱🚪]\s*/, '');
    if (/\.json$/i.test(name)) return '';
    const styles = {
        excel: { accent: '#86efac', bar: '#16a34a', title: '#166534', intro: '#15803d', btn: '#166534', dl: '#15803d', mark: '📊' },
        word: { accent: '#7dd3fc', bar: '#0284c7', title: '#0369a1', intro: '#0369a1', btn: '#0369a1', dl: '#0284c7', mark: '📝' },
        s12_excel: { accent: '#fcd34d', bar: '#b45309', title: '#b45309', intro: '#b45309', btn: '#b45309', dl: '#d97706', mark: '📊' },
        s12_word: { accent: '#ddd6fe', bar: '#6d28d9', title: '#6d28d9', intro: '#6d28d9', btn: '#6d28d9', dl: '#7c3aed', mark: '📝' },
        s13_excel: { accent: '#99f6e4', bar: '#0f766e', title: '#0f766e', intro: '#0f766e', btn: '#0f766e', dl: '#0d9488', mark: '🗂️' },
        s14_excel: { accent: '#c7d2fe', bar: '#4338ca', title: '#3730a3', intro: '#4338ca', btn: '#4338ca', dl: '#4f46e5', mark: '📐' },
        s15_excel: { accent: '#bae6fd', bar: '#0284c7', title: '#0369a1', intro: '#0284c7', btn: '#0369a1', dl: '#0284c7', mark: '🏢' },
        s16_excel: { accent: '#e9d5ff', bar: '#9333ea', title: '#7e22ce', intro: '#9333ea', btn: '#7e22ce', dl: '#9333ea', mark: '🧱' },
        s17_excel: { accent: '#fed7aa', bar: '#ea580c', title: '#c2410c', intro: '#c2410c', btn: '#c2410c', dl: '#ea580c', mark: '🚪' },
        s18_excel: { accent: '#bfdbfe', bar: '#2563eb', title: '#1d4ed8', intro: '#1e40af', btn: '#1d4ed8', dl: '#2563eb', mark: '📐' },
    };
    const skin = styles[kind] || { accent: '#cbd5e1', bar: '#475569', title: '#1e293b', intro: '#475569', btn: '#334155', dl: '#475569', mark: '📎' };
    const titleText = name || '成果文件';
    const previewTitle = `${skin.mark} ${titleText}`;
    const intro = file.intro || file.summary || '';
    const sizeKb = file.size_kb || file.sizeKb || 0;
    const previewBtn = LB_PREVIEW_KINDS[kind]
        ? `<button type="button" onclick="window.lbPreviewArtifact(${Number(jobId)}, '${_lbEsc(kind)}', '${_lbJsAttr(previewTitle)}')" style="padding:5px 11px; background:${skin.btn}; color:#fff; border:none; border-radius:5px; font-size:11.5px; font-weight:700; cursor:pointer;">预览</button>`
        : '';
    const downloadHref = kind
        ? _lbArtifactDownloadUrl(jobId, kind)
        : _lbDownloadUrl(file.path || file.download_path || '');
    if (!previewBtn && !file.path && !file.download_path && !kind) return '';
    return `
        <div style="background:#ffffff; border:1px solid ${skin.accent}; border-left:4px solid ${skin.bar}; border-radius:6px; padding:8px 11px; margin-bottom:7px; display:flex; justify-content:space-between; align-items:center; gap:10px; box-shadow:0 1px 2px rgba(0,0,0,0.02);">
            <div style="flex:1; min-width:200px;">
                <div style="font-size:12.5px; font-weight:800; color:${skin.title}; display:flex; align-items:center; gap:6px;">
                    <span>${skin.mark}</span> ${_lbEsc(titleText)}
                    ${sizeKb ? `<span style="font-size:10.5px; font-weight:500; color:#94a3b8;">${sizeKb} KB</span>` : ''}
                </div>
                ${intro ? `<div style="font-size:11px; color:#64748b; margin-top:2px;">${_lbEsc(intro)}</div>` : ''}
            </div>
            <div style="display:flex; gap:6px; align-items:center; flex-shrink:0;">
                ${previewBtn}
                <a href="${downloadHref}" style="padding:5px 11px; background:${skin.dl}; color:#fff; border-radius:5px; font-size:11.5px; font-weight:700; text-decoration:none;">下载</a>
            </div>
        </div>`;
}

function _lbRenderHdPdfCard(job, deliv) {
    const spec = job.project_spec || null;
    const pdfs = (job.hd_pdfs || (spec && spec.hd_pdfs) || (deliv && deliv.hd_pdfs) || (deliv && deliv.hd_pdfs_sample) || []);
    const cat = (deliv && deliv.catalog_summary) || {};
    const splitSummary = (deliv && deliv.hd_pdfs_split_summary) || (spec && spec.hd_pdfs_split_summary) || (job && job.hd_pdfs_split_summary) || {};
    const hasCompositeSplit = !!((splitSummary && Number(splitSummary.split_from_composite_count || 0) > 0) || pdfs.some(p => p.is_subframe));
    const validN = (deliv && deliv.valid_dwg_count) || (job && job.valid_dwg_count) || 0;
    const rawN = (deliv && deliv.raw_pdfs_count) || validN;

    let cardTitleCover = '';
    if (hasCompositeSplit) {
        cardTitleCover = `${pdfs.length} 张单图（原图 ${rawN}/${validN}）`;
    } else {
        cardTitleCover = validN ? `${pdfs.length}/${validN} 份` : `${pdfs.length} 份`;
    }

    let catLine = '';
    if (cat.catalog_found) {
        const parts = [`目录核对 ${cat.total_reconciled_rows || 0} 项`, `齐全 ${cat.complete_count || 0}`];
        if (cat.missing_drawings_count) parts.push(`缺图 ${cat.missing_drawings_count}`);
        if (cat.unlisted_drawings_count) parts.push(`未列 ${cat.unlisted_drawings_count}`);
        if (cat.duplicate_drawings_count) parts.push(`重图 ${cat.duplicate_drawings_count}`);
        catLine = parts.join(' · ');
    } else {
        catLine = '未检测到图纸目录（已记入答疑清单）';
    }

    const discMap = new Map();
    pdfs.forEach(p => {
        const d = String(p.discipline || '').trim() || String(p.rel_source || p.source || '').split('/')[0] || '其他';
        discMap.set(d, (discMap.get(d) || 0) + 1);
    });
    const discOrder = {'建筑': 1, '结构': 2, '给排水': 3, '给水': 3, '排水': 3, '电气': 4, '暖通': 5, '市政': 6, '其他': 99};
    const sortedDiscs = Array.from(discMap.keys()).sort((a, b) => {
        const ra = discOrder[a] || 50;
        const rb = discOrder[b] || 50;
        if (ra !== rb) return ra - rb;
        return a.localeCompare(b, 'zh-CN');
    });

    const pdfLinks = pdfs.length
        ? pdfs.map(p => {
            const disc = String(p.discipline || '').trim() || String(p.rel_source || p.source || '').split('/')[0] || '其他';
            const fp = String(p.pdf_path || '');
            const rawLabel = String(p.label || p.source || p.rel_source || '').replace(/\.pdf$/i, '');
            const label = rawLabel.replace(/\.dwg$/i, '');
            const parentDwg = String(p.parent_dwg || '');
            const sheetNo = String(p.sheet_no || '');
            const sheetTitle = String(p.sheet_title || '');
            const pdfPage = Number(p.pdf_page || 1);
            const isSub = !!p.is_subframe;
            const searchStr = `${sheetNo} ${sheetTitle} ${label} ${parentDwg} ${disc} ${p.source || ''} ${p.rel_source || ''}`.toLowerCase();
            const hoverTitle = isSub
                ? `来源: ${parentDwg} · 第 ${pdfPage} 页${sheetNo && sheetNo !== '-' ? ` · 图号: ${sheetNo}` : ''}`
                : `图纸: ${parentDwg || p.source || label}`;
            const fpArg = encodeURIComponent(fp);
            const nameArg = encodeURIComponent(label);
            return `<span class="lb-s11-pdf" data-disc="${_lbEsc(disc)}" data-name="${_lbEsc(searchStr)}" style="display:inline-flex; align-items:center; gap:4px; margin:3px 6px 3px 0;">
                <a href="${_lbPdfViewUrl(job.id, fp)}" target="_blank" style="display:inline-flex; align-items:center; gap:4px; padding:3px 9px; background:#eff6ff; border:1px solid #93c5fd; border-radius:5px; font-size:11px; font-weight:600; color:#1d4ed8; text-decoration:none;" title="${_lbEsc(hoverTitle)}">📑 ${_lbEsc(label)} <span style="color:#64748b; font-weight:400;">(${p.size_kb || 0}KB)</span></a>
                <button type="button" onclick="window.lbPreviewPdf(${Number(job.id)}, decodeURIComponent('${fpArg}'), decodeURIComponent('${nameArg}'))" style="padding:3px 7px; background:#fff; color:#1d4ed8; border:1px solid #93c5fd; border-radius:5px; font-size:11px; cursor:pointer;" title="弹窗预览">👁️</button>
            </span>`;
        }).join('')
        : `<span style="font-size:11px; color:#64748b;">尚未生成高清 PDF。</span>`;
    const pdfOpen = !!((window.LB_S11_PDF_OPEN || {})[job.id]);
    return `
        <div style="background:#ffffff; border:1px solid #bfdbfe; border-left:4px solid #2563eb; border-radius:6px; padding:9px 12px; margin-bottom:8px; box-shadow:0 1px 2px rgba(0,0,0,0.03);">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <div style="flex:1; min-width:220px;">
                    <div style="font-size:12.5px; font-weight:800; color:#1e3a8a; display:flex; align-items:center; gap:6px;">
                        <span>📑</span> 高清审图 PDF（${_lbEsc(cardTitleCover)}）
                    </div>
                    <div style="font-size:11px; color:#64748b; margin-top:2px;">${_lbEsc(catLine)}</div>
                </div>
                <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
                    <button type="button" title="转PDF功能已统一迁移至「两层识图」按图框导出至原文件夹 pdf 子目录" onclick="const t=document.querySelector('[data-cs-ws=&quot;drawing_reader&quot;]'); if(t) t.click();" style="padding:4px 9px; background:#0284c7; color:#fff; border:none; border-radius:5px; font-size:11px; font-weight:700; cursor:pointer;">📐 前往「两层识图」按图框转PDF</button>
                    <button type="button" onclick="window.lbToggleS11PdfPanel(${job.id}, this)" style="padding:4px 9px; background:#f1f5f9; color:#1e293b; border:1px solid #cbd5e1; border-radius:5px; font-size:11px; font-weight:700; cursor:pointer;">${pdfOpen ? '收起' : `查看全部 (${pdfs.length})`}</button>
                </div>
            </div>
            <div id="lb-s11-pdf-panel-${job.id}" style="display:${pdfOpen ? 'block' : 'none'}; margin-top:8px; border-top:1px dashed #cbd5e1; padding-top:8px;">
                <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:6px;">
                    <input type="search" placeholder="搜索图名或图号" oninput="window.lbFilterS1Pdfs(this)" style="flex:1; min-width:140px; padding:4px 8px; border:1px solid #cbd5e1; border-radius:4px; font-size:12px;" />
                    <select onchange="window.lbFilterS1Pdfs(this)" style="padding:4px 8px; border:1px solid #cbd5e1; border-radius:4px; font-size:12px;">
                        <option value="">全部专业 (${pdfs.length}张)</option>
                        ${sortedDiscs.map(d => `<option value="${_lbEsc(d)}">${_lbEsc(d)} (${discMap.get(d)}张)</option>`).join('')}
                    </select>
                </div>
                <div id="lb-s11-pdf-list" style="max-height:240px; overflow-y:auto; padding:4px 0;">${pdfLinks}</div>
            </div>
        </div>`;
}

function _lbSubstepArtifactDomId(jobId, subId) {
    return 'lb-sub-art-' + jobId + '-' + String(subId || '').replace(/\./g, '_');
}

function _lbWrapSubstepArtifacts(job, subId, bodyHtml) {
    if (!bodyHtml) return '';
    const key = job.id + ':' + subId;
    window.LB_SUBSTEP_ART_OPEN = window.LB_SUBSTEP_ART_OPEN || {};
    const open = window.LB_SUBSTEP_ART_OPEN[key] !== false;
    return `
        <div style="margin-top:8px;">
            <div style="display:flex; justify-content:flex-end; margin-bottom:6px;">
                <button type="button" onclick="window.lbToggleSubstepArtifacts(${Number(job.id)}, '${_lbEsc(subId)}', this)" style="padding:3px 10px; background:#fff; color:#0f172a; border:1px solid #cbd5e1; border-radius:5px; font-size:11px; font-weight:700; cursor:pointer;">${open ? '收起成果' : '展开成果'}</button>
            </div>
            <div id="${_lbSubstepArtifactDomId(job.id, subId)}" style="display:${open ? 'block' : 'none'};">${bodyHtml}</div>
        </div>`;
}

function _lbArtifactLoadingLine() {
    return '<div style="margin-top:6px; font-size:11.5px; color:#0f766e; font-weight:700;">成果读取中…</div>';
}

function _lbRenderS11AtlasCard(job, deliv) {
    const spec = (job && job.project_spec) || {};
    const arc = spec.atlas_archive || {};
    const atlasCount = Number(deliv.atlas_count ?? arc.total_references ?? (spec.atlas_references || []).length ?? 0);
    const localHits = Number(deliv.atlas_local_hits ?? arc.local_original_hits ?? 0);
    const intro = atlasCount > 0
        ? `本项目提取 ${atlasCount} 本引用图集/规范（本地库原件命中 ${localHits} 本，已归档至项目「引用图集与规范」目录）`
        : '支持检索、预览与上传国标/地方图集及规范原件，一次入库全项目复用';
    return `
        <div style="background:#ffffff; border:1px solid #d8b4fe; border-left:4px solid #7c3aed; border-radius:6px; padding:9px 12px; margin-bottom:8px; box-shadow:0 1px 2px rgba(0,0,0,0.03);">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <div style="flex:1; min-width:220px;">
                    <div style="font-size:12.5px; font-weight:800; color:#5b21b6; display:flex; align-items:center; gap:6px;">
                        <span>📚</span> 引用图集与规范（8900 本地图集规范库）
                    </div>
                    <div style="font-size:11px; color:#64748b; margin-top:2px;">${_lbEsc(intro)}</div>
                </div>
                <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
                    <button type="button" onclick="window.lbOpenAtlasLibraryModal()" style="padding:4px 10px; background:#7c3aed; color:#fff; border:none; border-radius:5px; font-size:11px; font-weight:700; cursor:pointer;">打开图集规范库</button>
                </div>
            </div>
        </div>`;
}

window.lbOpenAtlasLibraryModal = function(initialQuery) {
    let modal = document.getElementById('lb-atlas-library-modal');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'lb-atlas-library-modal';
        modal.style.cssText = 'position:fixed; inset:0; background:rgba(15,23,42,0.55); z-index:9999; display:flex; align-items:center; justify-content:center; padding:18px;';
        modal.innerHTML = `
            <div style="background:#fff; width:min(960px, 95vw); max-height:88vh; border-radius:10px; box-shadow:0 20px 50px rgba(0,0,0,0.25); display:flex; flex-direction:column; overflow:hidden;">
                <div style="padding:12px 16px; background:#5b21b6; color:#fff; display:flex; justify-content:space-between; align-items:center;">
                    <div>
                        <div style="font-size:15px; font-weight:800;">📚 8900 本地图集规范文件库</div>
                        <div id="lb-atlas-lib-meta" style="font-size:11px; opacity:0.88; margin-top:2px;">正在加载本地库…</div>
                    </div>
                    <button type="button" onclick="document.getElementById('lb-atlas-library-modal').style.display='none'" style="background:rgba(255,255,255,0.18); color:#fff; border:none; border-radius:6px; padding:4px 10px; cursor:pointer; font-weight:700;">✕ 关闭</button>
                </div>
                <div style="padding:10px 16px; background:#f8fafc; border-bottom:1px solid #e2e8f0; display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
                    <input id="lb-atlas-q" type="search" placeholder="输入编号或关键词，如 16G101、12G614、GB50010、防水..." style="flex:1; min-width:200px; padding:5px 9px; border:1px solid #cbd5e1; border-radius:5px; font-size:12px;" onkeydown="if(event.key==='Enter')window.lbLoadAtlasLibrary();" />
                    <select id="lb-atlas-cat" onchange="window.lbLoadAtlasLibrary()" style="padding:5px 8px; border:1px solid #cbd5e1; border-radius:5px; font-size:12px;">
                        <option value="">全部分类</option>
                        <option value="国标图集">国标图集</option>
                        <option value="地方图集">地方图集</option>
                        <option value="国家及行业规范">国家及行业规范</option>
                        <option value="计价规范与定额标准">计价规范与定额标准</option>
                    </select>
                    <label style="font-size:11.5px; color:#334155; display:flex; align-items:center; gap:4px; cursor:pointer;">
                        <input id="lb-atlas-orig-only" type="checkbox" onchange="window.lbLoadAtlasLibrary()" /> 仅看本地原件
                    </label>
                    <button type="button" onclick="window.lbLoadAtlasLibrary()" style="padding:5px 12px; background:#2563eb; color:#fff; border:none; border-radius:5px; font-size:12px; font-weight:700; cursor:pointer;">检索</button>
                    <label style="padding:5px 11px; background:#0f766e; color:#fff; border-radius:5px; font-size:12px; font-weight:700; cursor:pointer;">
                        ➕ 上传原件入库
                        <input id="lb-atlas-upload-input" type="file" accept=".pdf,.docx,.doc,.xlsx,.xls,.md" style="display:none;" onchange="window.lbUploadAtlasFile(this)" />
                    </label>
                </div>
                <div id="lb-atlas-list" style="padding:12px 16px; overflow-y:auto; flex:1; font-size:12px;"></div>
            </div>`;
        modal.addEventListener('click', (e) => { if (e.target === modal) modal.style.display = 'none'; });
        document.body.appendChild(modal);
    }
    modal.style.display = 'flex';
    const qInput = document.getElementById('lb-atlas-q');
    if (qInput && initialQuery !== undefined) qInput.value = initialQuery;
    window.lbLoadAtlasLibrary();
};

window.lbLoadAtlasLibrary = async function() {
    const listEl = document.getElementById('lb-atlas-list');
    const metaEl = document.getElementById('lb-atlas-lib-meta');
    if (!listEl) return;
    const q = (document.getElementById('lb-atlas-q')?.value || '').trim();
    const cat = (document.getElementById('lb-atlas-cat')?.value || '').trim();
    const orig = !!document.getElementById('lb-atlas-orig-only')?.checked;
    listEl.innerHTML = '<div style="color:#64748b; padding:12px 0;">正在查询 8900 本地图集规范文件库…</div>';
    try {
        const params = new URLSearchParams({ q, category: cat, only_original: orig ? '1' : '0', limit: '80' });
        const resp = await fetch(`/api/budget/ai_eff/atlas/query?${params.toString()}`);
        const data = await resp.json();
        if (!data || data.status !== 'success') {
            listEl.innerHTML = `<div style="color:#dc2626;">查询失败：${_lbEsc(data?.message || '未知错误')}</div>`;
            return;
        }
        if (metaEl) {
            metaEl.textContent = `已索引 ${data.total_records || 0} 条（其中本地原件 ${data.original_files_count || 0} 份） · 总库目录：${data.library_root || ''}`;
        }
        const items = data.items || [];
        if (!items.length) {
            listEl.innerHTML = '<div style="color:#64748b; padding:14px 0;">未找到匹配的图集或规范，可点击右上角「➕ 上传原件入库」直接补充。</div>';
            return;
        }
        listEl.innerHTML = items.map(it => {
            const hasOrig = !!it.has_original_file;
            const badge = hasOrig
                ? '<span style="background:#dcfce7; color:#166534; padding:1px 6px; border-radius:4px; font-size:10.5px; font-weight:700;">本地原件</span>'
                : '<span style="background:#f1f5f9; color:#475569; padding:1px 6px; border-radius:4px; font-size:10.5px;">参考卡（待补PDF）</span>';
            const dlBtn = it.file_path
                ? `<a href="${_lbDownloadUrl(it.file_path)}" target="_blank" style="padding:3px 9px; background:${hasOrig ? '#0f766e' : '#e2e8f0'}; color:${hasOrig ? '#fff' : '#334155'}; border-radius:4px; font-size:11px; font-weight:700; text-decoration:none;">${hasOrig ? '下载/打开原件' : '查看参考卡'}</a>`
                : '';
            return `
                <div style="border:1px solid #e2e8f0; border-radius:6px; padding:8px 11px; margin-bottom:7px; background:#fff;">
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
                        <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                            <span style="font-weight:800; color:#1e3a8a; font-size:13px;">${_lbEsc(it.code)}</span>
                            <span style="font-weight:600; color:#0f172a;">${_lbEsc(it.title || '')}</span>
                            <span style="background:#eff6ff; color:#1d4ed8; padding:1px 6px; border-radius:4px; font-size:10.5px;">${_lbEsc(it.category || '')} · ${_lbEsc(it.specialty || '')}</span>
                            ${badge}
                        </div>
                        <div>${dlBtn}</div>
                    </div>
                    ${it.relevance ? `<div style="margin-top:5px; color:#334155; font-size:11.5px; line-height:1.5;"><strong>计量计价相关性：</strong>${_lbEsc(it.relevance)}</div>` : ''}
                    ${it.impact_scope ? `<div style="margin-top:2px; color:#475569; font-size:11px;"><strong>影响范围：</strong>${_lbEsc(it.impact_scope)}</div>` : ''}
                </div>`;
        }).join('');
    } catch (err) {
        listEl.innerHTML = `<div style="color:#dc2626;">请求异常：${_lbEsc(err?.message || err)}</div>`;
    }
};

window.lbUploadAtlasFile = async function(inputEl) {
    const file = inputEl && inputEl.files && inputEl.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
        const resp = await fetch('/api/budget/ai_eff/atlas/upload', { method: 'POST', body: fd });
        const data = await resp.json();
        if (data && data.status === 'success') {
            alert(`✅ 已成功入库：${data.code}（${data.title}）`);
            window.lbLoadAtlasLibrary();
        } else {
            alert(`入库失败：${data?.message || '未知错误'}`);
        }
    } catch (err) {
        alert(`上传异常：${err?.message || err}`);
    } finally {
        inputEl.value = '';
    }
};

function _lbRenderS11ArtifactBody(job, deliv, live) {
    const pdfs = (job.hd_pdfs || (job.project_spec && job.project_spec.hd_pdfs) || []);
    const excel = (deliv && deliv.excel) || {};
    const word = (deliv && deliv.word) || {};
    const done = (live && live.gate_passed === true) || !!excel.exists || !!word.exists || pdfs.length > 0;
    if (!done) return '';
    if (!deliv) return _lbArtifactLoadingLine();
    const sheetCount = excel.sheet_count || deliv.excel_sheet_count || 11;
    const excelSummary = excel.summary || deliv.excel_summary || `${sheetCount} 张造价专项表 · 含逐张图纸计量计价梳理、相关性与影响范围、引用图集规范清单`;
    const issuesCount = deliv.issues_count || word.issues_count || 0;
    const wordSummary = word.summary || deliv.word_summary || `聚焦实际图纸错、漏、矛盾点，共检出 ${issuesCount} 项需设计答复问题`;
    const rows = [
        excel.exists ? _lbArtifactFileRow(job.id, {
            kind: 'excel',
            name: excel.name || '图纸梳理及造价相关数据提取表.xlsx',
            intro: excelSummary,
            size_kb: excel.size_kb || deliv.excel_size_kb || 0,
        }) : '',
        word.exists ? _lbArtifactFileRow(job.id, {
            kind: 'word',
            name: word.name || '图纸会审与造价答疑问题记录.docx',
            intro: wordSummary,
            size_kb: word.size_kb || deliv.word_size_kb || 0,
        }) : '',
        _lbRenderHdPdfCard(job, deliv),
        _lbRenderS11AtlasCard(job, deliv),
    ].join('');
    return _lbWrapSubstepArtifacts(job, 'S1.1', rows);
}

function _lbRenderS12ArtifactBody(job, deliv, live) {
    const s12 = (deliv && deliv.s1_2) || {};
    const excel = s12.excel || {};
    const word = s12.word || {};
    const ready = s12.status === 'done' || !!excel.exists || !!word.exists;
    const done = (live && live.gate_passed === true) || ready;
    if (!done) return '';
    if (!deliv) return _lbArtifactLoadingLine();
    const counts = s12.counts || {};
    const p0 = counts.P0 || 0;
    const p1 = counts.P1 || 0;
    const p2 = counts.P2 || 0;
    const stats = `
        <div style="margin-bottom:7px; padding:6px 10px; background:#fff7ed; border:1px solid #fdba74; border-radius:6px; font-size:12px; font-weight:700;">
            <span style="color:${p0 ? '#991b1b' : '#64748b'};">严重阻断 ${p0}</span>
            <span style="color:#cbd5e1;"> · </span>
            <span style="color:${p1 ? '#b45309' : '#64748b'};">图纸冲突 ${p1}</span>
            <span style="color:#cbd5e1;"> · </span>
            <span style="color:${p2 ? '#92400e' : '#64748b'};">一般提示 ${p2}</span>
        </div>`;
    const rows = [
        stats,
        excel.exists ? _lbArtifactFileRow(job.id, {
            kind: 's12_excel',
            name: excel.name || '跨图深度审图与矛盾缺漏诊断表.xlsx',
            intro: excel.summary || '6 张跨图审图表 · 总说明冲突、标高闭合、门窗闭环、楼层覆盖与 GTJ 缺漏',
            size_kb: excel.size_kb || 0,
        }) : '',
        word.exists ? _lbArtifactFileRow(job.id, {
            kind: 's12_word',
            name: word.name || '图纸会审与跨图矛盾专项答疑函.docx',
            intro: word.summary || '图纸会审专项答疑函 · 含 P0/P1/P2 分级、原文依据与设计院/甲方签字栏',
            size_kb: word.size_kb || 0,
        }) : '',
    ].join('');
    return _lbWrapSubstepArtifacts(job, 'S1.2', rows);
}

function _lbRenderS13ArtifactBody(job, deliv, live) {
    const s13 = (deliv && deliv.s1_3) || {};
    const excel = s13.excel || {};
    const ready = s13.status === 'done' || !!excel.exists;
    const done = (live && live.gate_passed === true) || ready;
    if (!done) return '';
    if (!deliv) return _lbArtifactLoadingLine();

    const cov = s13.groups_covered !== undefined ? s13.groups_covered : 0;
    const tot = s13.groups_total || 11;
    const gtjN = s13.gtj_import_count !== undefined ? s13.gtj_import_count : 0;
    const exN = s13.excluded_count !== undefined ? s13.excluded_count : 0;
    const missing = s13.missing_required || [];

    const missingHtml = missing.length
        ? `<div style="margin-top:4px; font-size:11px; color:#991b1b; font-weight:700;">⚠️ 缺失核心必需组：${_lbEsc(missing.join(', '))}</div>`
        : '';

    const stats = `
        <div style="margin-bottom:8px; padding:8px 10px; background:#f0fdfa; border:1px solid #99f6e4; border-radius:6px; font-size:12px; font-weight:800; color:#0f766e;">
            <span>11 类覆盖 <b>${cov}/${tot}</b> 组</span>
            <span style="color:#99f6e4;"> · </span>
            <span>GTJ 拟导图 <b>${gtjN}</b> 份（含合图子图）</span>
            <span style="color:#99f6e4;"> · </span>
            <span style="color:#64748b;">隔离非土建/原图 <b>${exN}</b> 份</span>
            ${missingHtml}
        </div>`;

    const rows = [
        stats,
        excel.exists ? _lbArtifactFileRow(job.id, {
            kind: 's13_excel',
            name: excel.name || 'S1.3_11类图纸专业分拣与导图路由表.xlsx',
            intro: excel.summary || '4 张表 · 11类分组统计与门禁矩阵、逐图分拣与GTJ导图路由、合图子图框索引、非GTJ隔离表',
            size_kb: excel.size_kb || 0,
        }) : '',
    ].join('');
    return _lbWrapSubstepArtifacts(job, 'S1.3', rows);
}

function _lbRenderS14ArtifactBody(job, deliv, live) {
    const s14 = (deliv && deliv.s1_4) || {};
    const excel = s14.excel || {};
    const ready = s14.status === 'done' || !!excel.exists;
    const done = (live && live.gate_passed === true) || ready;
    if (!done) return '';
    if (!deliv) return _lbArtifactLoadingLine();

    const kp = s14.key_params || {};
    const reqReady = s14.required_ready !== undefined ? s14.required_ready : 0;
    const reqTot = s14.required_total || 5;
    const missing = s14.missing_required || [];

    const missingHtml = missing.length
        ? `<div style="margin-top:4px; font-size:11px; color:#991b1b; font-weight:700;">⚠️ 缺失硬门禁必需参数：${_lbEsc(missing.join(', '))}</div>`
        : '';

    const stats = `
        <div style="margin-bottom:8px; padding:8px 10px; background:#eef2ff; border:1px solid #c7d2fe; border-radius:6px; font-size:12px; font-weight:800; color:#3730a3;">
            <span>结构类型：<b>${_lbEsc(kp.structure_type || '—')}</b></span>
            <span style="color:#c7d2fe;"> · </span>
            <span>抗震设防：<b>${_lbEsc(kp.seismic_intensity || '—')} / ${_lbEsc(kp.seismic_grade || '—')}</b></span>
            <span style="color:#c7d2fe;"> · </span>
            <span>平法图集：<b>${_lbEsc(kp.flat_method_atlas || '—')}</b></span>
            <span style="color:#c7d2fe;"> · </span>
            <span>机械连接：<b>${_lbEsc(kp.rebar_mech_min_d || '—')}</b></span>
            <span style="color:#c7d2fe;"> · </span>
            <span style="color:${missing.length ? '#b91c1c' : '#15803d'};">必需项 <b>${reqReady}/${reqTot}</b></span>
            ${missingHtml}
        </div>`;

    const rows = [
        stats,
        excel.exists ? _lbArtifactFileRow(job.id, {
            kind: 's14_excel',
            name: excel.name || 'S1.4_总说明矢量直读与GTJ工程设置前置表.xlsx',
            intro: excel.summary || '3 张表 · GTJ工程设置1对1核心参数表、钢筋连接与锚固搭接规则表、总说明核心原文溯源表',
            size_kb: excel.size_kb || 0,
        }) : '',
    ].join('');
    return _lbWrapSubstepArtifacts(job, 'S1.4', rows);
}

function _lbRenderS15ArtifactBody(job, deliv, live) {
    const s15 = (deliv && deliv.s1_5) || {};
    const excel = s15.excel || {};
    const ready = s15.status === 'done' || !!excel.exists;
    const done = (live && live.gate_passed === true) || ready;
    if (!done) return '';
    if (!deliv) return _lbArtifactLoadingLine();

    const floorCount = s15.floor_count || 0;
    const above = s15.above_ground_floors || 0;
    const under = s15.underground_floors || 0;
    const pent = s15.penthouse_count || 0;
    const pentStr = pent > 0 ? `+局部出屋面${pent}层` : '';
    const underStr = under > 0 ? `+地下${under}层` : '';
    const aboveSum = typeof s15.above_ground_sum_m === 'number' ? s15.above_ground_sum_m.toFixed(3) : (s15.above_ground_sum_m || '0.000');
    const iod = typeof s15.indoor_outdoor_diff_m === 'number' ? s15.indoor_outdoor_diff_m.toFixed(3) : (s15.indoor_outdoor_diff_m || '0.000');
    const eave = typeof s15.eave_height_m === 'number' ? s15.eave_height_m.toFixed(3) : (s15.eave_height_m || '0.000');
    const err = s15.closure_error_mm !== undefined ? s15.closure_error_mm : 0.0;
    const status = s15.closure_status || (err <= 5.0 ? 'PASS' : 'WARN');
    const diff = s15.default_arch_struct_diff_mm !== undefined ? s15.default_arch_struct_diff_mm : -50;
    const highForm = s15.high_formwork_count || 0;

    const stats = `
        <div style="margin-bottom:8px; padding:8px 10px; background:#f0f9ff; border:1px solid #bae6fd; border-radius:6px; font-size:12px; font-weight:800; color:#0369a1;">
            <span>共 <b>${floorCount}</b> 层（地上${above}层${pentStr}${underStr}）</span>
            <span style="color:#bae6fd;"> · </span>
            <span>地上累计 <b>${aboveSum}m</b> + 室内外高差 <b>${iod}m</b> = <b>${eave}m</b></span>
            <span style="color:#bae6fd;"> · </span>
            <span>闭合误差 <b style="color:${status === 'PASS' ? '#15803d' : '#b45309'};">${err}mm (${_lbEsc(status)})</b></span>
            <span style="color:#bae6fd;"> · </span>
            <span>建结高差 <b>${diff}mm</b></span>
            <span style="color:#bae6fd;"> · </span>
            <span>超高模板 <b>${highForm}</b> 层</span>
        </div>`;

    const rows = [
        stats,
        excel.exists ? _lbArtifactFileRow(job.id, {
            kind: 's15_excel',
            name: excel.name || 'S1.5_楼层标高闭合与GTJ楼层设置录入表.xlsx',
            intro: excel.summary || '3 张表 · GTJ楼层设置1比1录入表、总高闭合与建结高差对账表、多源标高原始证据台账',
            size_kb: excel.size_kb || 0,
        }) : '',
    ].join('');
    return _lbWrapSubstepArtifacts(job, 'S1.5', rows);
}

function _lbRenderS16ArtifactBody(job, deliv, live) {
    const s16 = (deliv && deliv.s1_6) || {};
    const excel = s16.excel || {};
    const ready = s16.status === 'done' || !!excel.exists;
    const done = (live && live.gate_passed === true) || ready;
    if (!done) return '';
    if (!deliv) return _lbArtifactLoadingLine();

    const rowCount = s16.floor_rows_count || 0;
    const colSum = s16.column_grades_summary || '常规';
    const beamSum = s16.beam_slab_grades_summary || '常规';
    const fGrd = s16.foundation_grade || '-';
    const cGrd = s16.cushion_grade || '-';
    const wpGrd = s16.waterproof_grade || '-';
    const morSum = s16.mortar_summary || '-';
    const alertCount = s16.node_core_alert_count || 0;

    const alertBadge = alertCount > 0
        ? `<b style="color:#b91c1c; background:#fee2e2; padding:1px 5px; border-radius:3px;">高强预警 ${alertCount} 处</b>`
        : `<b style="color:#15803d;">常规同级</b>`;

    const stats = `
        <div style="margin-bottom:8px; padding:8px 10px; background:#faf5ff; border:1px solid #e9d5ff; border-radius:6px; font-size:12px; font-weight:800; color:#6b21a8;">
            <span>共 <b>${rowCount}</b> 行（含基础层）</span>
            <span style="color:#d8b4fe;"> · </span>
            <span>柱/墙 <b>${_lbEsc(colSum)}</b></span>
            <span style="color:#d8b4fe;"> · </span>
            <span>梁/板 <b>${_lbEsc(beamSum)}</b></span>
            <span style="color:#d8b4fe;"> · </span>
            <span>基础/垫层 <b>${_lbEsc(fGrd)}/${_lbEsc(cGrd)}</b></span>
            <span style="color:#d8b4fe;"> · </span>
            <span>抗渗 <b>${_lbEsc(wpGrd)}</b></span>
            <span style="color:#d8b4fe;"> · </span>
            <span>砂浆 <b>${_lbEsc(morSum)}</b></span>
            <span style="color:#d8b4fe;"> · </span>
            <span>核心区 <b>${alertBadge}</b></span>
        </div>`;

    const rows = [
        stats,
        excel.exists ? _lbArtifactFileRow(job.id, {
            kind: 's16_excel',
            name: excel.name || 'S1.6_逐层砼砂浆强度与保护层矩阵表.xlsx',
            intro: excel.summary || '3 张表 · GTJ逐层砼与砂浆1比1矩阵、保护层厚度与抗渗砂浆专项汇总、多源砼砂浆保护层原始证据台账',
            size_kb: excel.size_kb || 0,
        }) : '',
    ].join('');
    return _lbWrapSubstepArtifacts(job, 'S1.6', rows);
}

function _lbRenderS17ArtifactBody(job, deliv, live) {
    const s17 = (deliv && deliv.s1_7) || {};
    const excel = s17.excel || {};
    const ready = s17.status === 'done' || !!excel.exists;
    const done = (live && live.gate_passed === true) || ready;
    if (!done) return '';
    if (!deliv) return _lbArtifactLoadingLine();

    const dwCount = s17.doors_windows_count || 0;
    const keyCount = s17.key_drawings_count || 0;
    const anchor = s17.ground_floor_anchor || '-';
    const stg = s17.stage_drawing_counts || {};
    const s3_n = stg['S3_基础'] || 0;
    const s4_n = stg['S4_主体'] || 0;
    const s5_n = stg['S5_二构'] || 0;

    const stats = `
        <div style="margin-bottom:8px; padding:8px 10px; background:#fff7ed; border:1px solid #fed7aa; border-radius:6px; font-size:12px; font-weight:800; color:#c2410c;">
            <span>门窗品种 <b>${dwCount}</b> 种</span>
            <span style="color:#fdba74;"> · </span>
            <span>关键导图 <b>${keyCount}</b> 张</span>
            <span style="color:#fdba74;"> · </span>
            <span>批次 <b>S3:${s3_n} · S4:${s4_n} · S5:${s5_n}</b></span>
            <span style="color:#fdba74;"> · </span>
            <span style="font-size:11px; color:#9a3412;">基准: <b>${_lbEsc(anchor)}</b></span>
        </div>`;

    const rows = [
        stats,
        excel.exists ? _lbArtifactFileRow(job.id, {
            kind: 's17_excel',
            name: excel.name || 'S1.7_门窗表与GTJ关键导图清单.xlsx',
            intro: excel.summary || '3 张表 · GTJ门窗表1比1录入清单、GTJ关键导图队列与首层基准图、门窗表原始解析证据台账',
            size_kb: excel.size_kb || 0,
        }) : '',
    ].join('');
    return _lbWrapSubstepArtifacts(job, 'S1.7', rows);
}

function _lbRenderS18ArtifactBody(job, deliv, live) {
    const s18 = (deliv && deliv.s1_8) || {};
    const excel = s18.excel || {};
    const ready = s18.status === 'done' || !!excel.exists;
    const done = (live && live.gate_passed === true) || ready;
    if (!done) return '';
    if (!deliv) return _lbArtifactLoadingLine();

    const pct = s18.overall_1to1_pct != null ? s18.overall_1to1_pct + '%' : '-';
    const allKeyPct = s18.all_key_1to1_pct != null ? s18.all_key_1to1_pct + '%' : '-';
    const dims = Number(s18.overall_valid_dims || 0).toLocaleString();
    const non1to1 = s18.non_1to1_warning_count || 0;
    const overrides = Number(s18.total_override_count || 0).toLocaleString();
    const anchor = s18.anchor_status || '-';
    const keyCount = s18.key_drawings_count || 0;

    const stats = `
        <div style="margin-bottom:7px; padding:6px 10px; background:#eff6ff; border:1px solid #bfdbfe; border-radius:6px; font-size:12px; font-weight:700; color:#1d4ed8;">
            <span>主力图 1:1 比例 <b style="color:#15803d;">${pct}</b></span>
            <span style="color:#cbd5e1;"> · </span>
            <span>非1:1预警 <b style="color:${non1to1 > 0 ? '#b91c1c' : '#15803d'};">${non1to1}</b> 张</span>
            <span style="color:#cbd5e1;"> · </span>
            <span>改字不改图 <b style="color:${overrides !== '0' ? '#c2410c' : '#15803d'};">${overrides}</b> 条</span>
        </div>`;

    const rows = [
        stats,
        excel.exists ? _lbArtifactFileRow(job.id, {
            kind: 's18_excel',
            name: excel.name || 'S1.8_图纸1比1比例几何验证与异常标注台账.xlsx',
            intro: excel.summary || '3 张表 · 逐图1比1比例几何验证总表、非1比1缩放图与GTJ导图比例修正指南、改字不改图异常标注抽样台账',
            size_kb: excel.size_kb || 0,
        }) : '',
    ].join('');
    return _lbWrapSubstepArtifacts(job, 'S1.8', rows);
}

function _lbCollectFutureArtifactFiles(subId, deliv, live) {
    const d = deliv || {};
    const lists = [
        d.substep_files && d.substep_files[subId],
        d.artifacts_by_substep && d.artifacts_by_substep[subId],
        d[subId] && d[subId].files,
    ];
    const out = [];
    lists.forEach(list => {
        if (Array.isArray(list)) list.forEach(file => out.push(file));
    });
    if (!out.length && live && Array.isArray(live.evidence_files)) {
        live.evidence_files.forEach(fp => {
            const name = String(fp || '').split(/[\\/]/).pop();
            if (!name || /\.json$/i.test(name)) return;
            out.push({ name: name, intro: '本细部落盘成果', path: fp, size_kb: 0 });
        });
    }
    return out.filter(file => {
        if (!file || file.exists === false) return false;
        const kind = String(file.kind || file.type || '').toLowerCase();
        const name = String(file.name || file.title || '');
        if (LB_HIDDEN_ARTIFACT_KINDS[kind]) return false;
        if (/\.json$/i.test(name)) return false;
        return true;
    });
}

function _lbRenderFutureArtifactBody(subId, job, deliv, live) {
    const files = _lbCollectFutureArtifactFiles(subId, deliv, live);
    const done = (live && live.gate_passed === true) || files.length > 0;
    if (!done || !files.length) return '';
    const rows = files.map(file => {
        const kind = String(file.kind || file.type || '').toLowerCase();
        if (kind === 'hd_pdfs' || file.type === 'hd_pdfs') return _lbRenderHdPdfCard(job, deliv);
        return _lbArtifactFileRow(job.id, file);
    }).join('');
    return _lbWrapSubstepArtifacts(job, subId, rows);
}

function renderSubstepArtifacts(subId, job, live) {
    if (!job || !subId) return '';
    const resolved = (live && (live.sub_id || live.gate_passed !== undefined || live.checks || live.evidence_files))
        ? live
        : _lbFindLiveSub(job, subId);
    const deliv = (window.LB_S1_DELIV || {})[job.id] || null;
    if (subId === 'S1.1') return _lbRenderS11ArtifactBody(job, deliv, resolved);
    if (subId === 'S1.2') return _lbRenderS12ArtifactBody(job, deliv, resolved);
    if (subId === 'S1.3') return _lbRenderS13ArtifactBody(job, deliv, resolved);
    if (subId === 'S1.4') return _lbRenderS14ArtifactBody(job, deliv, resolved);
    if (subId === 'S1.5') return _lbRenderS15ArtifactBody(job, deliv, resolved);
    if (subId === 'S1.6') return _lbRenderS16ArtifactBody(job, deliv, resolved);
    if (subId === 'S1.7') return _lbRenderS17ArtifactBody(job, deliv, resolved);
    if (subId === 'S1.8') return _lbRenderS18ArtifactBody(job, deliv, resolved);
    return _lbRenderFutureArtifactBody(subId, job, deliv, resolved);
}
window.renderSubstepArtifacts = renderSubstepArtifacts;

window.lbToggleSubstepArtifacts = function(jobId, subId, btn) {
    const panel = document.getElementById(_lbSubstepArtifactDomId(jobId, subId));
    if (!panel) return;
    const open = panel.style.display === 'none';
    panel.style.display = open ? 'block' : 'none';
    window.LB_SUBSTEP_ART_OPEN = window.LB_SUBSTEP_ART_OPEN || {};
    window.LB_SUBSTEP_ART_OPEN[jobId + ':' + subId] = open;
    if (btn) btn.textContent = open ? '收起成果' : '展开成果';
};

window.lbToggleS11PdfPanel = function(jobId, btn) {
    const panel = document.getElementById('lb-s11-pdf-panel-' + jobId);
    if (!panel) return;
    const open = panel.style.display === 'none';
    panel.style.display = open ? 'block' : 'none';
    window.LB_S11_PDF_OPEN = window.LB_S11_PDF_OPEN || {};
    window.LB_S11_PDF_OPEN[jobId] = open;
    if (btn) btn.textContent = open ? '收起' : '查看全部';
};

window.lbFilterS1Pdfs = function(el) {
    const root = el && el.parentElement ? el.parentElement.parentElement : document;
    const q = (root.querySelector('input[type="search"]')?.value || '').trim().toLowerCase();
    const disc = root.querySelector('select')?.value || '';
    root.querySelectorAll('.lb-s11-pdf').forEach(a => {
        const name = a.getAttribute('data-name') || '';
        const d = a.getAttribute('data-disc') || '';
        const ok = (!q || name.indexOf(q) >= 0) && (!disc || d === disc);
        a.style.display = ok ? 'inline-flex' : 'none';
    });
};

window.lbInspectJobStep = function(jobId, stepId) {
    const box = document.getElementById('lb-rpa-gate-detail-box');
    if (!box) return;
    const job = (window.LB_RPA_JOBS_CACHE || []).find(j => Number(j.id) === Number(jobId));
    if (!job) return;
    const st = (job.steps_state || []).find(s => s.step_id === stepId);
    if (!st) return;

    const checksHtml = (st.checks || []).length
        ? st.checks.map(c => `<li style="margin:3px 0; color:${c.passed ? '#166534' : '#991b1b'};">${c.passed ? '✅' : '❌'} <b>${_lbEsc(c.item)}</b>：${_lbEsc(c.detail)}</li>`).join('')
        : (st.gate_criteria || []).map(c => `<li style="margin:3px 0; color:#475569;">▫️ 待核验标准：${_lbEsc(c)}</li>`).join('');

    const evHtml = (st.evidence_files || []).filter(fp => !/\.json$/i.test(String(fp))).map(fp => {
        const name = String(fp).split(/[\\/]/).pop();
        return `<a href="${_lbDownloadUrl(fp)}" target="_blank" style="display:inline-block; margin-right:6px; padding:2px 8px; background:#fff; border:1px solid #cbd5e1; border-radius:4px; font-size:11px; color:#0369a1; text-decoration:none;">📎 ${_lbEsc(name)}</a>`;
    }).join('');

    box.style.display = 'block';
    box.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
            <div style="font-size:13px; font-weight:800; color:#1e293b;">
                🔎 任务《${_lbEsc(job.job_name)}》— ${_lbEsc(st.title)} 【${_lbEsc(st.gate_name)}】
            </div>
            <div style="display:flex; gap:6px;">
                <button onclick="window.lbAiEffRunStep(${job.id}, '${_lbEsc(st.step_id)}')" style="padding:3px 10px; background:#0f766e; color:#fff; border:none; border-radius:4px; font-size:11.5px; font-weight:600; cursor:pointer;">▶️ 执行/重跑本步 (${_lbEsc(st.step_id)})</button>
                <button onclick="document.getElementById('lb-rpa-gate-detail-box').style.display='none'" style="padding:3px 8px; background:#fff; border:1px solid #cbd5e1; border-radius:4px; font-size:11.5px; cursor:pointer;">关闭</button>
            </div>
        </div>
        <div style="font-size:12px; font-weight:600; color:#334155; margin-bottom:4px;">结论：${_lbEsc(st.gate_summary || '待执行')}</div>
        ${st.operation ? `<div style="font-size:11.5px; color:#475569; margin-bottom:4px;">📌 工序动作：${_lbEsc(st.operation)}</div>` : ''}
        ${st.verify_method ? `<div style="font-size:11.5px; color:#0369a1; margin-bottom:4px;">🧪 检验方式：${_lbEsc(st.verify_method)}</div>` : ''}
        ${(st.sub_steps && st.sub_steps.length) ? `<div style="margin:6px 0; padding:7px 9px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px;">
            <div style="font-size:11.5px; font-weight:800; color:#7c3aed; margin-bottom:5px;">详细子步骤执行状态（${st.sub_steps.filter(x => x.gate_passed === true).length}/${st.sub_steps.length} 通过）</div>
            ${st.sub_steps.map(ss => {
                const sIcon = ss.gate_passed === true ? '🟢' : (ss.gate_passed === false ? '🛑' : '⚪');
                const sColor = ss.gate_passed === true ? '#166534' : (ss.gate_passed === false ? '#991b1b' : '#64748b');
                const sChecks = (ss.checks || []).map(c => `<div style="font-size:10.5px; color:${c.passed ? '#15803d' : '#b91c1c'}; padding-left:2px;">${c.passed ? '✓' : '✗'} ${_lbEsc(c.detail || '')}</div>`).join('');
                const sEv = (ss.evidence_files || []).filter(fp => !/\.json$/i.test(String(fp))).map(fp => { const n = String(fp).split(/[\\/]/).pop(); return `<a href="${_lbDownloadUrl(fp)}" target="_blank" style="font-size:10px; color:#0369a1; margin-right:6px;">📎 ${_lbEsc(n)}</a>`; }).join('');
                return `<div style="margin-bottom:6px; padding:5px 6px; background:#fff; border-left:3px solid ${ss.gate_passed === true ? '#86efac' : (ss.gate_passed === false ? '#fca5a5' : '#cbd5e1')}; border-radius:3px;">
                    <div style="font-size:11.5px; font-weight:700; color:${sColor};">${sIcon} ${_lbEsc(ss.sub_id)} ${_lbEsc(ss.title)}</div>
                    <div style="font-size:10.5px; color:#475569;">${_lbEsc(ss.operation || '')}</div>
                    <div style="font-size:10.5px; color:${sColor};">${_lbEsc(ss.gate_summary || '')}</div>
                    ${sChecks}${sEv ? `<div style="margin-top:2px;">${sEv}</div>` : ''}
                </div>`;
            }).join('')}
        </div>` : ''}
        <ul style="margin:4px 0 6px 18px; padding:0; font-size:12px;">${checksHtml}</ul>
        ${evHtml ? `<div style="margin-top:6px;">现场证据与报表：${evHtml}</div>` : ''}
    `;
    window._lbS1DelivLoadingIds = window._lbS1DelivLoadingIds || {};
    if (stepId === 'S1' && !(window.LB_S1_DELIV || {})[job.id] && !window._lbS1DelivLoadingIds[job.id]) {
        const reqJobId = job.id;
        window._lbS1DelivLoadingIds[reqJobId] = true;
        fetch(`/api/budget/ai_eff/rpa_jobs/${reqJobId}/s1_deliverables`)
            .then(r => r.json())
            .then(data => {
                if (data && data.status === 'success') {
                    window.LB_S1_DELIV = window.LB_S1_DELIV || {};
                    window.LB_S1_DELIV[reqJobId] = data;
                    // 防串台：仅当仍停留在该工程时才重绘
                    if (Number(window.LB_ACTIVE_JOB_ID) === Number(reqJobId)) {
                        window.lbInspectJobStep(jobId, stepId);
                    }
                }
            })
            .catch(() => {})
            .finally(() => { delete window._lbS1DelivLoadingIds[reqJobId]; });
    }
};

window.lbRunJobSubstep = async function(jobId, substepId, btn) {
    if (!jobId) { alert('任务 ID 无效'); return; }
    const orig = btn ? btn.innerText : '';
    if (btn) { btn.disabled = true; btn.innerText = '⏳ 执行中…'; }
    try {
        const res = await fetch(`/api/budget/ai_eff/rpa_jobs/${jobId}/run_substep`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ substep_id: substepId, force: false })
        });
        const data = await res.json();
        if (data.status === 'success') {
            if (window.showToast) window.showToast(`✅ 微步 ${substepId} 执行通过！成果已入总卷宗`, 'success');
            else alert(`✅ 微步 ${substepId} 执行通过！`);
        } else {
            alert(`⚠️ 微步 ${substepId} 提示/拦截：` + (data.message || (data.substep_result && data.substep_result.detail) || '未通过门禁'));
        }
        if (window.LB_S1_DELIV) delete window.LB_S1_DELIV[jobId];
        await window.lbAiEffLoadRpaJobs();
        try { window.lbInspectJobStep(jobId, 'S1'); } catch (e) {}
    } catch (e) {
        alert('❌ 请求异常：' + e.message);
    } finally {
        if (btn) { btn.disabled = false; btn.innerText = orig; }
    }
};

window.lbSaveJobOutputDir = async function(jobId) {
    const input = document.getElementById(`lb-job-outdir-${jobId}`);
    const val = (input?.value || '').trim();
    if (!val) { alert('工程总文件夹路径不能为空'); return; }
    try {
        const res = await fetch(`/api/budget/ai_eff/rpa_jobs/${jobId}/output_folder`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ output_folder: val })
        });
        const data = await res.json();
        if (data.status === 'success') {
            if (window.showToast) window.showToast(`✅ 已更新工程总文件夹路径！`, 'success');
            else alert('✅ 已保存总文件夹路径！');
            await window.lbAiEffLoadRpaJobs();
        } else {
            alert('❌ 保存失败：' + (data.message || '未知错误'));
        }
    } catch (e) {
        alert('❌ 请求异常：' + e.message);
    }
};

window._lbJobsPollingTimer = window._lbJobsPollingTimer || null;
function _lbCheckAndPollRunningJobs(jobs) {
    const anyRunning = (jobs || []).some(j => j.status === 'running' || j.status === 'queued');
    if (anyRunning) {
        if (!window._lbJobsPollingTimer) {
            window._lbJobsPollingTimer = setInterval(async () => {
                await window.lbAiEffLoadRpaJobs();
            }, 3000);
        }
    } else {
        if (window._lbJobsPollingTimer) {
            clearInterval(window._lbJobsPollingTimer);
            window._lbJobsPollingTimer = null;
        }
    }
}

// 加载 SOP 流程定义（供预览）+ 自主执行实时进度（替代原人工闯关看板）
window.lbAiEffLoadRpaJobs = async function() {
    try {
        const res = await fetch('/api/budget/ai_eff/rpa_jobs');
        const data = await res.json();
        if (data.status === 'success') {
            if (data.workflows && Object.keys(data.workflows).length) {
                window.LB_SOP_WORKFLOWS = data.workflows;
                window.lbSelectSopWorkflow(window.LB_ACTIVE_WF_KEY || 'GTJ_SOP_V1');
            }
            window.LB_RPA_JOBS_CACHE = data.jobs || [];
            window.LB_RPA_JOBS_READY = true;
            _lbRenderWorkbenchJobSelect();
            window.lbRenderWorkbenchTaskbar();
            window.lbRenderSopPreview(window.LB_ACTIVE_WF_KEY || 'GTJ_SOP_V1');
            _lbCheckAndPollRunningJobs(data.jobs || []);
        }
    } catch (e) {}
    await window.lbAutopilotLoadProgress();
};

// 自主执行统一入口：scope='full'=全流程 S1→S8；scope='step:Sx'=仅跑到该步（含前置门禁）
window.lbAutopilotStart = async function(scope, btnEl) {
    scope = scope || 'full';
    const src = (document.getElementById('lb-autopilot-src')?.value || '').trim();
    const outFolder = (document.getElementById('lb-autopilot-out')?.value || '').trim();
    const area = parseFloat(document.getElementById('lb-autopilot-area')?.value || '0') || 0;
    if (!src) { alert('请先填写图纸/工程目录'); return; }
    const wfKey = window.LB_ACTIVE_WF_KEY || 'GTJ_SOP_V1';
    const wf = (window.LB_SOP_WORKFLOWS || {})[wfKey] || {};
    const btn = btnEl || document.getElementById('lb-autopilot-btn');
    const oldText = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = '⏳ 启动中…'; }
    const scopeLabel = scope === 'full' ? '全流程 S1→S8' : ('单步 ' + scope.split(':', 1)[1]);
    try {
        const res = await fetch('/api/budget/ai_eff/autopilot/start', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                source_folder: src, output_folder: outFolder, building_area: area, scope: scope,
                software: wf.software || 'GTJ2026', template_key: wfKey,
                job_name: ('自主·' + scopeLabel + '·' + (src.split(/[\\/]/).pop() || wfKey))
            })
        });
        const data = await res.json();
        if (data.status === 'success') {
            if (window.showToast) window.showToast(`🤖 已启动${scopeLabel}自主运行 #${data.job_id}`, 'success');
            window.lbAutopilotLoadProgress();
        } else {
            alert('❌ 启动失败：' + (data.message || '未知错误'));
        }
    } catch (e) { alert('❌ 请求异常：' + e.message); }
    finally {
        if (btn) { btn.disabled = false; btn.textContent = oldText; }
    }
};

window.lbAutopilotLoadProgress = async function() {
    const box = document.getElementById('lb-autopilot-progress');
    const st = document.getElementById('lb-autopilot-status');
    if (!box) return;
    try {
        const res = await fetch('/api/budget/ai_eff/autopilot/progress');
        const data = await res.json();
        if (st) {
            st.textContent = data.autopilot_running ? '🟢 推进器运行中' : '🔴 推进器未运行';
            st.style.background = data.autopilot_running ? '#dcfce7' : '#fee2e2';
            st.style.color = data.autopilot_running ? '#166534' : '#991b1b';
        }
        const jobs = data.jobs || [];
        if (!jobs.length) {
            box.innerHTML = '<div style="font-size:12px; color:#94a3b8;">尚未启动自主执行。</div>';
            return;
        }
        box.innerHTML = jobs.map(j => {
            const steps = j.steps || [];
            const passed = steps.filter(s => s.status === 'pass').length;
            const pct = steps.length ? Math.round(passed / steps.length * 100) : 0;
            const chain = steps.map(s => {
                const c = s.status === 'pass' ? '#166534' : (s.status === 'blocked' ? '#991b1b' : '#64748b');
                const bg = s.status === 'pass' ? '#dcfce7' : (s.status === 'blocked' ? '#fee2e2' : '#f1f5f9');
                const ic = _lbStepIcon(s.status);
                return `<span title="${_lbEsc(s.gate_summary || '')}" style="display:inline-flex; align-items:center; gap:2px; padding:2px 6px; border-radius:4px; font-size:10.5px; font-weight:700; background:${bg}; color:${c}; margin:2px 3px 2px 0;">${ic} ${_lbEsc(s.step_id)}</span>`;
            }).join('');
            const logs = (j.autopilot_log || []).slice(-12).map(l => `<div style="font-size:10.5px; color:#475569; line-height:1.5;">· ${_lbEsc(window.fmtCostTime ? window.fmtCostTime(l.at) : String(l.at || '').replace('T', ' '))} ${_lbEsc(l.msg)}</div>`).join('');
            const statusColor = j.all_human_confirmed ? '#15803d' : (j.all_gates_passed ? '#a16207' : (j.status === 'blocked' ? '#b91c1c' : '#c2410c'));
            return `<div style="margin-bottom:12px; padding:10px 12px; background:#fafafa; border:1px solid #e5e7eb; border-radius:6px;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
                    <div style="font-size:12.5px; font-weight:800; color:#1e293b;">${_lbEsc(j.job_name)}</div>
                    <div style="font-size:11px; font-weight:700; color:${statusColor};">${_lbEsc(j.trust_label || j.status)} · ${passed}/${steps.length} 步 · ${pct}%${j.status_inflated ? ' · ⚠️' + _lbEsc(j.status_inflated_note) : ''}</div>
                </div>
                <div style="margin-top:5px; height:6px; background:#e5e7eb; border-radius:3px; overflow:hidden;"><div style="height:100%; width:${pct}%; background:#16a34a;"></div></div>
                <div style="margin-top:6px;">${chain}</div>
                <div style="margin-top:5px; font-size:11px; color:#64748b;">当前步骤：${_lbEsc(j.current_step)} · ${_lbEsc(j.last_result || '')}</div>
                <div style="margin-top:4px; font-size:11px; color:#64748b;">项目总文件夹：${_lbEsc(j.output_folder || '未设置')}</div>
                ${logs ? `<div style="margin-top:6px; padding:5px 8px; background:#fff; border:1px solid #e5e7eb; border-radius:4px; max-height:140px; overflow:auto;">${logs}</div>` : ''}
                <button onclick="window.lbAutopilotStop(${j.id})" style="margin-top:6px; padding:3px 8px; background:#fff; border:1px solid #ef4444; color:#ef4444; border-radius:4px; font-size:10.5px; cursor:pointer;">⏸ 停止自主推进</button>
            </div>`;
        }).join('');
    } catch (e) {
        box.innerHTML = '<div style="font-size:12px; color:#b91c1c;">进度加载失败：' + _lbEsc(e.message) + '</div>';
    }
};

window.lbAutopilotStop = async function(jobId) {
    if (!confirm('确定停止该任务的自主推进吗？')) return;
    try {
        await fetch('/api/budget/ai_eff/autopilot/stop', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ job_id: jobId })
        });
        window.lbAutopilotLoadProgress();
    } catch (e) {}
};

// 自动刷新进度（无人值守查看）
if (!window._lbAutopilotTimer) {
    window._lbAutopilotTimer = setInterval(() => {
        const box = document.getElementById('lb-autopilot-progress');
        if (box && box.offsetParent !== null) window.lbAutopilotLoadProgress();
    }, 4000);
}

window.lbAiEffRunStep = async function(jobId, stepId) {
    try {
        const res = await fetch(`/api/budget/ai_eff/rpa_jobs/${jobId}/step`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ step_id: stepId || '' })
        });
        const data = await res.json();
        if (data.status === 'blocked') {
            if (window.showToast) window.showToast(data.message, 'error');
            else alert(data.message);
        } else if (data.status === 'success') {
            const msg = data.gate ? data.gate.gate_summary : (data.message || '已派发执行');
            if (window.showToast) window.showToast(msg, data.gate && !data.gate.gate_passed ? 'error' : 'success');
            else alert(msg);
        } else {
            alert('❌ 调度异常：' + (data.message || '未知错误'));
        }
        await window.lbAiEffLoadRpaJobs();
        if (data.step_id) window.lbInspectJobStep(jobId, data.step_id);
        setTimeout(() => window.lbAiEffLoadRpaJobs(), 4500);
    } catch (e) {
        alert('❌ 请求异常：' + e.message);
    }
};

window.LB_CURRENT_FOLDER_TARGET = 'source';
window.LB_MODAL_CURRENT_PATH = '';
window.LB_MODAL_PARENT_PATH = '';

window.lbChooseFolder = async function(target) {
    target = target || 'source';
    window.LB_CURRENT_FOLDER_TARGET = target;
    const isSource = target === 'source';
    const statusEl = document.getElementById('lb-new-job-inspect-status');
    if (statusEl) {
        statusEl.className = 'cs-inspect-status loading';
        statusEl.style.display = 'flex';
        statusEl.innerHTML = `<span>⏳ 正在唤起系统文件夹选择器（Finder），请在弹出的系统窗口中选取文件夹…</span>`;
    }
    try {
        const res = await fetch('/api/budget/ai_eff/choose_folder', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ target })
        });
        const data = await res.json();
        if (data.status === 'success' && data.folder_path) {
            const path = data.folder_path;
            if (isSource) {
                const srcInput = document.getElementById('lb-aieff-rpa-src');
                if (srcInput) srcInput.value = path;
                await window.lbAiEffAutoInspectFolder(path);
            } else {
                const outInput = document.getElementById('lb-aieff-rpa-out');
                if (outInput) outInput.value = path;
                if (statusEl) {
                    statusEl.className = 'cs-inspect-status success';
                    statusEl.style.display = 'flex';
                    statusEl.innerHTML = `<span>✅ 已选择工程总文件夹：<code>${_lbEsc(path)}</code></span>`;
                }
            }
            return;
        } else if (data.status === 'cancelled') {
            if (statusEl) statusEl.style.display = 'none';
            return;
        }
    } catch (e) {
        console.warn('choose_folder error, fallback to web modal:', e);
    }
    window.lbOpenFolderModal(target);
};

window.lbAiEffAutoInspectFolder = async function(folderPath) {
    folderPath = (folderPath || (document.getElementById('lb-aieff-rpa-src')?.value || '')).trim();
    if (!folderPath) return;
    const statusEl = document.getElementById('lb-new-job-inspect-status');
    if (statusEl) {
        statusEl.className = 'cs-inspect-status loading';
        statusEl.style.display = 'flex';
        statusEl.innerHTML = `<span>⏳ 正在深度扫描图纸并自动提取工程名称与建筑面积…</span>`;
    }
    try {
        const res = await fetch('/api/budget/ai_eff/inspect_drawing_folder', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ folder_path: folderPath })
        });
        const data = await res.json();
        if (data.status === 'success') {
            const nameEl = document.getElementById('lb-aieff-rpa-name');
            const areaEl = document.getElementById('lb-aieff-rpa-area');
            const outEl = document.getElementById('lb-aieff-rpa-out');
            if (nameEl && data.project_name) {
                nameEl.value = data.project_name;
            }
            if (areaEl && data.building_area !== undefined && data.building_area !== null) {
                areaEl.value = data.building_area;
            }
            if (data.recommended_software) {
                const swEl = document.getElementById('lb-aieff-rpa-sw');
                if (swEl) swEl.value = data.recommended_software;
                const swToWfMap = {
                    GTJ2026: 'GTJ_SOP_V1',
                    GQI2026: 'GQI_SOP_V1',
                    GDQ2026: 'GDQ_SOP_V1',
                    GMA2026: 'GMA_SOP_V1',
                    '四川GCCP6.0': 'GCCP_SOP_V1',
                    '四川宏业N10': 'HONGYE_SOP_V1',
                };
                const wfKey = swToWfMap[data.recommended_software] || 'GTJ_SOP_V1';
                const tplEl = document.getElementById('lb-aieff-rpa-tpl');
                if (tplEl) tplEl.value = wfKey;
                // 当已选中现有任务时，禁止调用全局切换函数篡改当前主作业面工序树，仅当未选任务时才同步
                if (!window.LB_ACTIVE_JOB_ID) {
                    if (typeof window.lbOnSoftwareSelectChange === 'function') {
                        window.lbOnSoftwareSelectChange(data.recommended_software);
                    } else if (typeof window.lbSyncWorkflowBySoftware === 'function') {
                        window.lbSyncWorkflowBySoftware(data.recommended_software);
                    }
                }
            }
            if (outEl && (!outEl.value || outEl.value.includes('造价管理') || outEl.value === folderPath) && data.recommended_output_folder) {
                outEl.value = data.recommended_output_folder;
            }
            if (statusEl) {
                statusEl.className = 'cs-inspect-status success';
                statusEl.style.display = 'flex';
                const swLabels = {
                    GMA2026: 'GMA2026 · 市政算量',
                    GTJ2026: 'GTJ2026 · 土建算量',
                    GQI2026: 'GQI2026 · 安装算量',
                    GDQ2026: 'GDQ2026 · 装饰算量',
                    '四川GCCP6.0': '四川GCCP6.0 · 云计价',
                    '四川宏业N10': '四川宏业N10 · 清单计价'
                };
                const swDesc = swLabels[data.recommended_software] || `${data.recommended_software || '专业工程'}`;
                const areaOrSpecialty = (data.building_area && Number(data.building_area) > 0)
                    ? `建筑面积「<b>${data.building_area} ㎡</b>」`
                    : `识别专业「<b>${_lbEsc(swDesc)}</b>」`;
                statusEl.innerHTML = `<span>✨ <b>图纸提参成功</b>：自动填充工程名称「<b>${_lbEsc(data.project_name)}</b>」，${areaOrSpecialty}，扫描图纸 <b>${data.dwg_count || 0}</b> 份</span>`;
            }
        } else {
            if (statusEl) {
                statusEl.className = 'cs-inspect-status error';
                statusEl.style.display = 'flex';
                statusEl.innerHTML = `<span>⚠️ ${data.message || '图纸目录未能自动识别'}</span>`;
            }
        }
    } catch (e) {
        if (statusEl) {
            statusEl.className = 'cs-inspect-status error';
            statusEl.style.display = 'flex';
            statusEl.innerHTML = `<span>⚠️ 请求异常: ${_lbEsc(e.message)}</span>`;
        }
    }
};

window.lbOpenFolderModal = function(target) {
    window.LB_CURRENT_FOLDER_TARGET = target || 'source';
    const modal = document.getElementById('cs-folder-picker-modal');
    const title = document.getElementById('cs-folder-picker-title');
    if (title) {
        title.textContent = target === 'source' ? '📁 选择图纸文件夹' : '📁 选择工程总文件夹';
    }
    if (modal) modal.style.display = 'flex';
    window.lbBrowseFolder();
};

window.lbCloseFolderModal = function() {
    const modal = document.getElementById('cs-folder-picker-modal');
    if (modal) modal.style.display = 'none';
};

window.lbBrowseFolder = async function(dirPath) {
    const listEl = document.getElementById('cs-folder-picker-list');
    const curEl = document.getElementById('cs-folder-picker-cur');
    const upBtn = document.getElementById('cs-folder-picker-up');
    if (listEl) listEl.innerHTML = '<div style="padding:16px; text-align:center; color:#64748b;">正在读取目录…</div>';
    try {
        const url = dirPath ? `/api/budget/ai_eff/browse_dirs?path=${encodeURIComponent(dirPath)}` : '/api/budget/ai_eff/browse_dirs';
        const res = await fetch(url);
        const data = await res.json();
        if (data.status === 'success') {
            window.LB_MODAL_CURRENT_PATH = data.current_path || '';
            window.LB_MODAL_PARENT_PATH = data.parent_path || '';
            if (curEl) curEl.textContent = data.current_path || '';
            if (upBtn) upBtn.style.display = data.parent_path ? 'inline-block' : 'none';
            const dirs = data.directories || [];
            if (!dirs.length) {
                if (listEl) listEl.innerHTML = '<div style="padding:16px; text-align:center; color:#94a3b8;">该目录下无子文件夹</div>';
                return;
            }
            if (listEl) {
                listEl.innerHTML = dirs.map(d => `
                    <div class="cs-folder-item" onclick="window.lbBrowseFolder('${_lbEsc(d.path)}')">
                      <span style="display:flex; align-items:center; gap:6px;">
                        <span>📁</span>
                        <b>${_lbEsc(d.name)}</b>
                      </span>
                      <button type="button" class="cs-quick-btn" style="padding:2px 8px; font-size:11px;" onclick="event.stopPropagation(); window.lbPickFolderItem('${_lbEsc(d.path)}')">选中</button>
                    </div>
                `).join('');
            }
        } else {
            if (listEl) listEl.innerHTML = `<div style="padding:16px; text-align:center; color:#dc2626;">❌ ${data.message || '无法读取目录'}</div>`;
        }
    } catch (e) {
        if (listEl) listEl.innerHTML = `<div style="padding:16px; text-align:center; color:#dc2626;">❌ 请求失败: ${e.message}</div>`;
    }
};

window.lbBrowseFolderParent = function() {
    if (window.LB_MODAL_PARENT_PATH) {
        window.lbBrowseFolder(window.LB_MODAL_PARENT_PATH);
    }
};

window.lbPickFolderItem = function(path) {
    window.LB_MODAL_CURRENT_PATH = path;
    window.lbConfirmFolderSelection();
};

window.lbConfirmFolderSelection = function() {
    const path = window.LB_MODAL_CURRENT_PATH;
    if (!path) return;
    window.lbCloseFolderModal();
    const isSource = window.LB_CURRENT_FOLDER_TARGET === 'source';
    if (isSource) {
        const srcInput = document.getElementById('lb-aieff-rpa-src');
        if (srcInput) srcInput.value = path;
        window.lbAiEffAutoInspectFolder(path);
    } else {
        const outInput = document.getElementById('lb-aieff-rpa-out');
        if (outInput) outInput.value = path;
        const statusEl = document.getElementById('lb-new-job-inspect-status');
        if (statusEl) {
            statusEl.className = 'cs-inspect-status success';
            statusEl.style.display = 'flex';
            statusEl.innerHTML = `<span>✅ 已选择工程总文件夹：<code>${_lbEsc(path)}</code></span>`;
        }
    }
};

window.lbAiEffCreateRpaJob = async function() {
    const jobName = (document.getElementById('lb-aieff-rpa-name')?.value || '').trim();
    const software = document.getElementById('lb-aieff-rpa-sw')?.value || 'GTJ2026';
    const tplKey = document.getElementById('lb-aieff-rpa-tpl')?.value || window.LB_ACTIVE_WF_KEY || 'GTJ_SOP_V1';
    const srcFolder = (document.getElementById('lb-aieff-rpa-src')?.value || '').trim();
    const outFolder = (document.getElementById('lb-aieff-rpa-out')?.value || '').trim();
    const areaVal = parseFloat(document.getElementById('lb-aieff-rpa-area')?.value || '0') || 0;

    // 基本校验：source_folder 不能为空，为空时给出明确提示
    if (!srcFolder) {
        const tip = '请先填写或选择图纸来源目录 source_folder！';
        if (window.showToast) window.showToast(tip, 'warning');
        else alert(tip);
        const srcInput = document.getElementById('lb-aieff-rpa-src');
        if (srcInput) srcInput.focus();
        return;
    }

    const btn = document.getElementById('lb-aieff-rpa-create-btn');
    const oldText = btn ? btn.textContent : '创建任务';
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ 创建中...';
    }

    try {
        const res = await fetch('/api/budget/ai_eff/rpa_jobs', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                job_name: jobName,
                software,
                workflow_key: tplKey,
                template_key: tplKey,
                source_folder: srcFolder,
                output_folder: outFolder,
                building_area: areaVal
            })
        });
        const data = await res.json();
        if (data.status === 'success') {
            window.LB_ACTIVE_JOB_ID = data.id;
            const form = document.getElementById('lb-new-job-form');
            if (form) form.style.display = 'none';
            const finalName = data.job_name || jobName || '新任务';
            const tipMsg = data.deduplicated
                ? `ℹ️ 60秒内已存在相同工程任务，已自动为您切换到该任务`
                : (data.background_running
                    ? `✅ 已创建任务《${_lbEsc(finalName)}》，S1 审图已在后台并行启动，你可继续新建其他任务`
                    : `✅ 已创建任务《${_lbEsc(finalName)}》，已装载对应专业标准闯关流程`);
            if (window.showToast) window.showToast(tipMsg, data.deduplicated ? 'info' : 'success');
            else alert(tipMsg);
            await window.lbAiEffLoadRpaJobs();
            window.lbWorkbenchSelectJob(data.id);
        } else {
            alert('❌ 创建失败：' + (data.message || '未知错误'));
        }
    } catch (e) {
        alert('❌ 请求异常：' + e.message);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = oldText;
        }
    }
};

window.lbAiEffDeleteRpaJob = async function(id) {
    if (!confirm('确定删除该 RPA 闯关任务记录吗？')) return;
    await fetch('/api/budget/ai_eff/rpa_jobs/' + id, { method: 'DELETE' });
    window.lbAiEffLoadRpaJobs();
};

window.lbAiEffMergeExports = async function() {
    const out = document.getElementById('lb-aieff-merge-result');
    const fileInput = document.getElementById('lb-aieff-merge-files');
    if (!fileInput || !fileInput.files.length) {
        alert('请先选择 1 份或多份广联达导出的单体工程量/计价 Excel！');
        return;
    }
    out.innerHTML = '<div style="padding:18px; text-align:center; color:#0f766e; font-weight:600;">⏳ 正在清洗并合并多单体广联达导出报表...</div>';
    try {
        const fd = new FormData();
        fd.append('project_name', document.getElementById('lb-aieff-merge-proj')?.value || '多单体汇总工程');
        fd.append('building_area', document.getElementById('lb-aieff-merge-area')?.value || '0');
        for (const f of fileInput.files) fd.append('files', f);
        const res = await fetch('/api/budget/ai_eff/merge_exports', { method: 'POST', body: fd });
        const data = await res.json();
        if (data.status !== 'success') {
            out.innerHTML = `<div style="padding:12px; background:#fef2f2; color:#b91c1c; border-radius:8px;">❌ ${_lbEsc(data.message)}</div>`;
            return;
        }
        const mCards = (data.monomer_summaries || []).map(m => `
            <div style="flex:1; min-width:160px; padding:8px 12px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px;">
                <div style="font-size:12px; font-weight:700; color:#1e293b;">${_lbEsc(m.monomer)}</div>
                <div style="font-size:14px; font-weight:700; color:#0f766e; margin-top:2px;">¥${m.total_amount.toLocaleString('zh-CN', {minimumFractionDigits:2})}</div>
                <div style="font-size:11px; color:#64748b;">共 ${m.item_count} 项清单</div>
            </div>`).join('');

        out.innerHTML = `
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; padding:10px 14px; background:#f0fdf4; border:1px solid #86efac; border-radius:8px; margin-bottom:10px;">
                <div style="font-size:13px; color:#166534;">
                    ✅ 汇总完成：合并 <b>${data.monomer_count}</b> 个单体、对齐 <b>${data.merged_item_count}</b> 项分部分项 ｜ 总造价 <b>¥${data.grand_total.toLocaleString('zh-CN', {minimumFractionDigits:2})}</b>
                    ${data.unit_cost > 0 ? ` ｜ 综合单方造价 <b>¥${data.unit_cost.toLocaleString('zh-CN', {minimumFractionDigits:2})}/㎡</b>` : ''}
                </div>
                <a href="${_lbDownloadUrl(data.excel_path)}" style="padding:5px 12px; background:#0f766e; color:#fff; border-radius:6px; font-size:12px; font-weight:600; text-decoration:none;">📥 下载《多单体总控汇总表.xlsx》</a>
            </div>
            <div style="display:flex; gap:8px; flex-wrap:wrap;">${mCards}</div>
        `;
    } catch (e) {
        out.innerHTML = `<div style="padding:12px; background:#fef2f2; color:#b91c1c; border-radius:8px;">❌ 请求异常：${_lbEsc(e.message)}</div>`;
    }
};

(function _lbGuardBudgetProjectTitle() {
    if (!window.loadProjects || window.loadProjects._lbQuotaGuard) return;
    const orig = window.loadProjects;
    const wrapped = async function() {
        const ret = await orig.apply(this, arguments);
        try { _lbSyncTopbarContext(); } catch (e) {}
        return ret;
    };
    wrapped._lbQuotaGuard = true;
    window.loadProjects = wrapped;
})();
