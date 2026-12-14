/* Policy Workflow Tab Logic */

async function parsePolicy() {
    const policy = document.getElementById('policyInput').value.trim();
    const planCount = document.getElementById('policyPlanCount').value;
    const btn = document.getElementById('btnParsePolicy');
    if (!policy) { showToast('请输入政策内容', 'error'); return; }
    
    btn.disabled = true;
    const oldHtml = btn.innerHTML;
    safeSetHTML(btn, '<span class="spinner"></span> 正在解析并分批生成全案...');
    
    try {
        const res = await api('generate_policy_plans', {policy, plan_count: planCount});
        if (res.success && Array.isArray(res.plans)) {
            POLICY_PLANS = res.plans;
            const tbody = document.getElementById('policyPlansBody');
            safeSetHTML(tbody, res.plans.map((p, i) => {
                const hashtags = Array.isArray(p.hashtags) ? p.hashtags.join(' ') : (p.hashtags || p.tags || p['话题'] || '#农业政策 #新农人')
                return `
                <tr>
                    <td style="padding:12px">${i+1}</td>
                    <td style="padding:12px; font-weight:bold">${p.title}</td>
                    <td style="padding:12px">${p.content}</td>
                    <td style="padding:12px; color:var(--accent2)">${hashtags}</td>
                </tr>`
            }).join(''));
            document.getElementById('policyPlansTableContainer').style.display = 'block';
            document.getElementById('btnExportPolicy').disabled = false;
            if (document.getElementById('btnGenVideoPrompts')) { document.getElementById('btnGenVideoPrompts').disabled = false; }
            document.getElementById('policy_s2').classList.remove('locked');
            document.getElementById('policy_s2').classList.add('active');
            
            // Map generated plans directly into the Fast Mix rows table
            if (typeof FAST_MIX_ROWS !== 'undefined') {
                FAST_MIX_ROWS = res.plans.map(p => ({
                    title: p.title || '',
                    copywriting: p.content || p.copywriting || '',
                    topic: Array.isArray(p.hashtags) ? p.hashtags.join(' ') : (p.hashtags || p.tags || p['话题'] || '#农业政策 #新农人'),
                    material_tag: ''
                }));
                if (typeof fastMixRenderRows === 'function') {
                    fastMixRenderRows();
                }
            }

            showToast('全案解析生成完成！已直接录入标题与文案，共 ' + res.plans.length + ' 条。');
        } else {
            showToast('解析生成失败: ' + (res.error || '未知错误'), 'error');
        }
    } catch (e) {
        showToast('网络请求出错: ' + e, 'error');
    } finally {
        btn.disabled = false;
        safeSetHTML(btn, oldHtml);
    }
}

async function generateVideoPrompts() { 
    var btn = document.getElementById('btnGenVideoPrompts'); 
    var promptCount = document.getElementById('policyPromptCount').value; 
    btn.disabled = true; 
    safeSetHTML(btn, '<span class="spinner"></span> 生成中...');
    try { 
        var res = await api('generate_policy_prompts', {plans: POLICY_PLANS, prompt_count: promptCount}); 
        if(res.success && Array.isArray(res.prompts)){ 
            POLICY_VIDEO_PROMPTS = res.prompts; 
            safeSetHTML(document.getElementById('videoPromptsList'), POLICY_VIDEO_PROMPTS.map((p,i)=>'<div class="prompt-card"><div class="num">'+(i+1)+'</div><textarea onchange="POLICY_VIDEO_PROMPTS['+i+']=this.value">'+p+'</textarea><button class="btn btn-small" onclick="copyPrompt('+i+')">📋 复制</button></div>').join(''));
            document.getElementById('policy_s3').classList.remove('locked'); 
            document.getElementById('policy_s3').classList.add('active'); 
            document.getElementById('btnRunVideoGen').disabled = false; 
        } else {
            showToast('生成失败: ' + (res.error || '返回数据格式异常'), 'error');
        }
    } catch (e) {
        showToast('网络请求出错: ' + e, 'error');
    } finally { 
        btn.disabled = false; 
        safeSetHTML(btn, '🎨 生成视频提示词');
    } 
}

async function runVideoGeneration() {
    var engineEl = document.getElementById('videoEngineSelect');
    var engine = engineEl ? engineEl.value : 'grok';
    if (engine === 'grok') { runGrokGeneration(); return; }
    showToast('该视频引擎当前未接通，请选择 Grok。', 'error');
}

async function runGrokGeneration() {
    if(!await confirm('确认在 Chrome 中启动 Grok？')) return;
    document.getElementById('btnRunVideoGen').disabled = true;
    var status = document.getElementById('grokStatus');
    var consoleBox = document.getElementById('grokConsole');
    status.style.display = 'block';
    consoleBox.style.display = 'block';
    var folder_name = document.getElementById('policyName').value.trim() || 'Grok_Videos';
    var res = await api('run_grok_generation', {prompts: POLICY_VIDEO_PROMPTS, folder_name: folder_name});
    if(res.success){
        safeSetHTML(status, '<span class="status success">✅ 已启动</span>');
        monitorGrokLogs('grokConsole');
    } else {
        showToast('启动失败: ' + res.error, 'error');
        document.getElementById('btnRunVideoGen').disabled = false;
    }
}

function monitorGrokLogs(elementId) {
    startLogStream('grok', elementId, true);
}

async function exportPolicyExcel() { var res = await api('export_policy_excel', {plans: POLICY_PLANS}); if(res.success) alert('Excel 已保存: ' + res.file_path); }

function copyPrompt(index) {
    var text = POLICY_VIDEO_PROMPTS[index];
    navigator.clipboard.writeText(text).then(() => {
        showToast('提示词已复制到剪贴板！');
    }).catch(err => {
        // 降级方案
        var textarea = document.createElement('textarea');
        textarea.value = text;
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand('copy');
        document.body.removeChild(textarea);
        showToast('提示词已复制到剪贴板！');
    });
}
