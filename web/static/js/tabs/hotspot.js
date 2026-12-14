// ============================================
// 热点采集页签 JS
// ============================================

const HOTSPOT_API_BASE = '/api/hotspot';

function hotspotJsonBody(payload = {}) {
    return JSON.stringify({ _token: getStudioWriteToken?.() || '', ...payload });
}

function hotspotAuthHeaders(extra = {}) {
    return { 'X-Agri-Studio-Token': getStudioWriteToken?.() || '', ...extra };
}

function isUsableHotspotAsr(item) {
    const text = String((item && item.asr_text) || '').trim();
    const status = String((item && item.asr_status) || '').toLowerCase();
    const source = String((item && item.asr_source_type) || '').toLowerCase();
    if (!text) return false;
    if (source.includes('visible') || status === 'visible_text_extracted' || status === 'audio_asr_too_short') return false;
    return text.length >= 30 || !String((item && item.source) || '').includes('视频号');
}

function initHotspotTab() {
    console.log('[Hotspot] 初始化热点采集页签...');
    refreshHotspotStatus();
    filterHotspot(currentHotspotFilter);
    loadViralBreakdowns();
}

// === 热点采集 ===
async function collectHotspot(type) {
    const statusMap = {
        'douyin': 'hotspotDouyinStatus',
        'wechat': 'hotspotWechatStatus',
        'agri': 'hotspotAgriStatus'
    };
    const nameMap = {
        'douyin': '抖音热榜',
        'wechat': '视频号热点',
        'agri': '三农热点'
    };
    
    const statusEl = document.getElementById(statusMap[type]);
    statusEl.className = 'status info';
    statusEl.textContent = `🔄 正在采集${nameMap[type]}...`;
    
    try {
        const res = await fetch(`${HOTSPOT_API_BASE}/collect`, {
            method: 'POST',
            headers: hotspotAuthHeaders({ 'Content-Type': 'application/json' }),
            body: hotspotJsonBody({ type: type })
        });
        
        const data = await res.json();
        if (!res.ok || data.success === false) {
            throw new Error(data.error || data.message || `HTTP ${res.status}`);
        }
        statusEl.className = 'status success';
        statusEl.textContent = `✅ 采集完成，共 ${data.count || 0} 条热点`;
        refreshHotspotStatus();
        refreshHotspotList();
    } catch (e) {
        statusEl.className = 'status error';
        statusEl.textContent = '❌ 采集失败';
        console.error('[Hotspot] 采集失败:', e);
    }
}

async function collectDouyinHotVideos() {
    const statusEl = document.getElementById('hotspotDouyinStatus');
    statusEl.className = 'status info';
    statusEl.textContent = '🔄 正在启动抖音热门视频抓取任务，将使用账号 1 作为样本源...';

    try {
        const res = await fetch(`${HOTSPOT_API_BASE}/collect`, {
            method: 'POST',
            headers: hotspotAuthHeaders({ 'Content-Type': 'application/json' }),
            body: hotspotJsonBody({ type: 'douyin_hot_videos' })
        });
        const data = await res.json();
        if (!res.ok || !data.success) {
            throw new Error(data.error || data.message || '启动失败');
        }
        statusEl.className = 'status success';
        statusEl.textContent = `✅ ${data.message || '抖音热门视频抓取任务已启动'}`;
        showToast('热门视频抓取已移至热点采集页执行，后台完成后刷新榜单和拆解即可查看。', 'success');
        setTimeout(() => {
            refreshHotspotStatus();
            refreshHotspotList();
            loadViralBreakdowns();
        }, 3000);
    } catch (e) {
        statusEl.className = 'status error';
        statusEl.textContent = `❌ 抖音热门视频抓取启动失败: ${e.message}`;
        console.error('[Hotspot] 抓热门视频失败:', e);
    }
}

async function analyzeHotspot(type) {
    try {
        showToast('正在分析热点钩子、同款选题和15秒脚本...', 'info');
        const res = await fetch(`${HOTSPOT_API_BASE}/analyze`, {
            method: 'POST',
            headers: hotspotAuthHeaders({ 'Content-Type': 'application/json' }),
            body: hotspotJsonBody({ type })
        });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.error || 'AI分析失败');
        renderHotspotAnalysisResult(data);
        showToast('✅ 热点AI分析完成', 'success');
    } catch (e) {
        showToast(`❌ AI分析失败: ${e.message}`, 'error');
    }
}

function renderHotspotAnalysisResult(data) {
    const container = document.getElementById('aiTopicsContainer');
    if (!container) return;
    const hooks = (data.hook_analysis || []).map(h => `<li>${escapeHtml(h)}</li>`).join('');
    const topics = (data.same_style_topics || []).map(t => `<li>${escapeHtml(t)}</li>`).join('');
    safeSetHTML(container, `
        <div style="grid-column:1/-1; padding:15px; background:rgba(139,92,246,0.06); border:1px solid rgba(139,92,246,0.25); border-radius:10px; color:#e2e8f0;">
            <div style="font-weight:700; color:#c4b5fd; margin-bottom:8px;">🤖 热点AI分析 · ${escapeHtml(data.source || 'all')}</div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:15px;">
                <div><b>前三秒钩子</b><ul>${hooks || '<li>暂无可用热点</li>'}</ul></div>
                <div><b>同款选题</b><ul>${topics || '<li>暂无可用选题</li>'}</ul></div>
            </div>
            <pre style="white-space:pre-wrap; background:rgba(0,0,0,0.22); padding:10px; border-radius:8px; margin-top:10px;">${escapeHtml(data.short_script || '')}</pre>
        </div>`);
}

// === 定时采集 ===
let hotspotSchedulerRunning = false;
let hotspotSchedulerTimer = null;

async function startHotspotScheduler() {
    if (hotspotSchedulerRunning) return;
    
    const interval = parseInt(document.getElementById('hotspotInterval').value) * 60 * 1000;
    const statusEl = document.getElementById('hotspotSchedulerStatus');
    
    hotspotSchedulerRunning = true;
    statusEl.className = 'status success';
    statusEl.textContent = `✅ 定时采集已启动，间隔 ${interval / 60000} 分钟`;
    
    // 立即执行一次
    collectAllHotspots();
    
    // 设置定时器
    hotspotSchedulerTimer = setInterval(() => {
        if (hotspotSchedulerRunning) {
            collectAllHotspots();
        }
    }, interval);
}

function stopHotspotScheduler() {
    hotspotSchedulerRunning = false;
    if (hotspotSchedulerTimer) {
        clearInterval(hotspotSchedulerTimer);
        hotspotSchedulerTimer = null;
    }
    
    const statusEl = document.getElementById('hotspotSchedulerStatus');
    statusEl.className = 'status warning';
    statusEl.textContent = '⏹️ 定时采集已停止';
}

async function collectAllHotspots() {
    const types = [];
    if (document.getElementById('chkHotspotDouyin').checked) types.push('douyin');
    if (document.getElementById('chkHotspotWechat').checked) types.push('wechat');
    if (document.getElementById('chkHotspotAgri').checked) types.push('agri');
    
    for (const type of types) {
        await collectHotspot(type);
        await new Promise(r => setTimeout(r, 1000));
    }
}

async function refreshHotspotStatus() {
    try {
        const res = await fetch(`${HOTSPOT_API_BASE}/status`);
        if (res.ok) {
            const data = await res.json();
            document.getElementById('hotspotTotal').textContent = data.total || 0;
            document.getElementById('hotspotDouyin').textContent = data.douyin || 0;
            document.getElementById('hotspotWechat').textContent = data.wechat || 0;
            document.getElementById('hotspotTopics').textContent = data.topics || 0;
        }
    } catch (e) {
        document.getElementById('hotspotTotal').textContent = '--';
        document.getElementById('hotspotDouyin').textContent = '--';
        document.getElementById('hotspotWechat').textContent = '--';
        document.getElementById('hotspotTopics').textContent = '--';
    }
}

// === 热点列表 ===
let currentHotspotFilter = 'all';
window.hotspotVideos = [];

function hotspotMetricNumber(value) {
    if (value === null || value === undefined || value === '') return 0;
    if (typeof value === 'number') return value;
    const raw = String(value).replace(/,/g, '').trim();
    if (raw.endsWith('万')) return Math.round((parseFloat(raw) || 0) * 10000);
    if (raw.endsWith('千')) return Math.round((parseFloat(raw) || 0) * 1000);
    return Math.round(parseFloat(raw) || 0);
}

function hotspotMetricText(value) {
    const n = hotspotMetricNumber(value);
    if (n >= 10000) return `${(n / 10000).toFixed(1)}万`;
    return String(n || 0);
}

async function refreshHotspotList() {
    const tbody = document.getElementById('hotspotTableBody');
    safeSetHTML(tbody, '<tr><td colspan="6" style="padding:20px; text-align:center;">🔄 正在从本地数据库加载真实热点视频...</td></tr>');
    
    try {
        const res = await fetch(`${HOTSPOT_API_BASE}/list`);
        if (!res.ok) throw new Error('API returns error');
        
        const videos = await res.json();
        
        if (videos.length === 0) {
            safeSetHTML(tbody, '<tr><td colspan="6" style="padding:20px; text-align:center; color:var(--dim)">📭 本地库暂无真实数据，启动“曝光自动化”后，系统会自动拦截并采集真实的抖音视频元数据与 ASR 语音文案。</td></tr>');
            return;
        }

        let filtered = videos;
        // 只保留有ASR文案的视频 - 辉哥要求只采集有ASR文案的视频
        filtered = videos.filter(h => isUsableHotspotAsr(h));
        if (['douyin', 'wechat', 'agri'].includes(currentHotspotFilter)) {
            const sourceMap = { 'douyin': '抖音', 'wechat': '视频号', 'agri': '三农' };
            filtered = filtered.filter(h => h.source === sourceMap[currentHotspotFilter]);
        } else if (currentHotspotFilter === 'tech') {
            const keywords = ["种植", "施肥", "大棚", "养殖", "防病", "技术", "草莓", "水稻", "玉米", "果树", "作物", "蔬菜", "农艺", "农药", "配方", "防虫", "防灾", "灌溉", "土壤"];
            filtered = videos.filter(h => {
                const text = (h.title + " " + (h.asr_text || "")).toLowerCase();
                return keywords.some(k => text.includes(k));
            });
        } else if (currentHotspotFilter === 'policy') {
            const keywords = ["政策", "补贴", "确权", "流转", "宅基地", "承包", "红线", "一号文件", "三资", "集体", "土地", "确权", "法规", "户口", "规划", "退耕", "退林"];
            filtered = videos.filter(h => {
                const text = (h.title + " " + (h.asr_text || "")).toLowerCase();
                return keywords.some(k => text.includes(k));
            });
        } else if (currentHotspotFilter === 'tips') {
            const keywords = ["运营", "完播率", "变现", "自媒体", "起号", "剪辑", "爆款", "拆解", "口播", "技巧", "钩子", "播报", "账号", "流量", "粉丝", "涨粉"];
            filtered = videos.filter(h => {
                const text = (h.title + " " + (h.asr_text || "")).toLowerCase();
                return keywords.some(k => text.includes(k));
            });
        } else if (currentHotspotFilter === 'biz') {
            const keywords = ["合作社", "销售", "卖货", "农商", "农资", "电商", "赚钱", "带货", "特产", "创业", "网店", "代办", "留资", "销售额", "赚", "利润", "生意", "买卖"];
            filtered = videos.filter(h => {
                const text = (h.title + " " + (h.asr_text || "")).toLowerCase();
                return keywords.some(k => text.includes(k));
            });
        } else {
            filtered = videos;
        }

        filtered = filtered.slice(0, 5);

        // 重新分配 rank 排名
        filtered.forEach((h, idx) => {
            h.rank = idx + 1;
        });

        // Store globally to safely retrieve attributes on click without quotes/newline escaping issues!
        window.hotspotVideos = filtered;

        safeSetHTML(tbody, filtered.map((h, i) => {
            // 低粉爆款逻辑判定：粉丝数低于5万，但点赞量高（含有"万"或者数值大于2000）
            let isViralLowFollower = false
            const fol = hotspotMetricNumber(h.follower_count || h.followers)
            const likeCount = hotspotMetricNumber(h.like_count || h.digg_count || h.heat)
            const likeText = hotspotMetricText(likeCount || h.heat)
            if (fol > 0 && fol < 50000) {
                if (likeCount >= 10000) {
                    isViralLowFollower = true
                } else {
                    if (likeCount >= 2000) isViralLowFollower = true
                }
            }

            const badgeHtml = isViralLowFollower
                ? '<span style="display:inline-block; margin-left:8px; padding:1px 6px; background:linear-gradient(135deg,#f43f5e,#e11d48); border-radius:4px; font-size:10px; color:#fff; font-weight:bold">🔥 低粉爆款</span>'
                : ''

            const followerText = hotspotMetricText(fol)

            // HSL & Border tailored badge styles
            let badgeStyle = 'background:rgba(255,255,255,0.1); color:#cbd5e0; padding:2px 8px; border-radius:4px; font-size:11px'
            if (h.source === '抖音') {
                badgeStyle = 'background:rgba(244,63,94,0.12); color:#f43f5e; border:1px solid rgba(244,63,94,0.3); padding:2px 8px; border-radius:4px; font-size:11px'
            } else if (h.source === '视频号') {
                badgeStyle = 'background:rgba(16,185,129,0.12); color:#10b981; border:1px solid rgba(16,185,129,0.3); padding:2px 8px; border-radius:4px; font-size:11px'
            } else if (h.source === '三农') {
                badgeStyle = 'background:rgba(245,158,11,0.12); color:#f59e0b; border:1px solid rgba(245,158,11,0.3); padding:2px 8px; border-radius:4px; font-size:11px'
            }

            // ASR 文本展示控制 - 使用 index 传值解决转译导致崩溃
            const asrPreview = isUsableHotspotAsr(h)
                ? `<div style="margin-top:6px; font-size:11px; color:#818cf8; background:rgba(129,140,248,0.06); padding:6px; border-radius:6px; border:1px dashed rgba(129,140,248,0.2)">
                     🗣️ <b>真实音频全文ASR：</b>${escapeHtml(h.asr_text.slice(0, 80))}${h.asr_text.length > 80 ? '...' : ''}
                     <a href="javascript:void(0)" onclick="showFullAsrText(${i})" style="color:#a5b4fc; text-decoration:underline; margin-left:4px">查看完整</a>
                   </div>`
                : `<div style="margin-top:6px; font-size:11px; color:var(--dim); font-style:italic">🛡️ 未产出真实音频全文ASR${h.asr_status_reason ? `：${escapeHtml(h.asr_status_reason)}` : ''}</div>`

            return `
                <tr style="background:${isViralLowFollower ? 'rgba(244,63,94,0.02)' : 'transparent'}">
                    <td style="padding:12px 8px; border:1px solid #334155; text-align:center; font-weight:700; color:${h.rank <= 3 ? '#fb923c' : '#cbd5e0'}">${h.rank}</td>
                    <td style="padding:12px 8px; border:1px solid #334155; text-align:center">
                        <span style="${badgeStyle}">${h.source}</span>
                    </td>
                    <td style="padding:12px 8px; border:1px solid #334155;">
                        <div style="font-weight:600; color:#e2e8f0; display:flex; align-items:center">${escapeHtml(h.title)}${badgeHtml}</div>
                        <div style="font-size:11px; color:var(--dim); margin-top:4px">作者: <b>${escapeHtml(h.author_name || '未知')}</b></div>
                        <div style="display:flex; gap:8px; flex-wrap:wrap; margin-top:6px; font-size:11px">
                            <span style="padding:2px 7px; border-radius:4px; background:rgba(244,63,94,0.10); color:#fda4af; border:1px solid rgba(244,63,94,0.22)">粉丝 ${followerText}</span>
                            <span style="padding:2px 7px; border-radius:4px; background:rgba(251,146,60,0.10); color:#fdba74; border:1px solid rgba(251,146,60,0.22)">点赞 ${likeText}</span>
                        </div>
                        ${asrPreview}
                    </td>
                    <td style="padding:12px 8px; border:1px solid #334155; text-align:center; color:#fb923c; font-weight:600">${likeText}</td>
                    <td style="padding:12px 8px; border:1px solid #334155; text-align:center; color:var(--dim)">${h.time}</td>
                    <td style="padding:12px 8px; border:1px solid #334155; text-align:center">
                        <div style="display:flex; flex-direction:column; gap:6px;">
                            <button onclick="generateTopicFromHotspotByIndex(${i})" style="padding:6px 10px; font-size:11px; background:linear-gradient(135deg,#8b5cf6,#a78bfa); border:none; border-radius:6px; color:#fff; cursor:pointer">生成选题</button>
                        </div>
                    </td>
                </tr>
            `
        }).join(''));
    } catch (e) {
        safeSetHTML(tbody, '<tr><td colspan="6" style="padding:20px; text-align:center; color:var(--warn)">❌ 无法读取后端视频数据库。请确保 Flask 后端正常运行在 8899 端口。</td></tr>');
        console.error('[Hotspot] 加载失败:', e);
    }
}

function filterHotspot(type) {
    currentHotspotFilter = type;
    
    // Highlight the selected filter button
    const filterButtons = document.querySelectorAll('button[onclick^="filterHotspot"]');
    filterButtons.forEach(btn => {
        if (btn.getAttribute('onclick') === `filterHotspot('${type}')`) {
            btn.style.background = 'rgba(139, 92, 246, 0.25)';
            btn.style.borderColor = '#8b5cf6';
            btn.style.color = '#ffffff';
            btn.style.boxShadow = '0 0 8px rgba(139, 92, 246, 0.4)';
        } else {
            btn.style.background = '';
            btn.style.borderColor = '';
            btn.style.color = '';
            btn.style.boxShadow = '';
        }
    });

    refreshHotspotList();
}

// === AI 选题生成 ===
window.aiTopicVideos = [];

async function generateTopics() {
    const container = document.getElementById('aiTopicsContainer');
    safeSetHTML(container, '<div style="padding:20px; text-align:center; grid-column: 1/-1;">🤖 AI 正在分析热点并生成选题，请稍候...</div>');
    
    try {
        const sourceRes = await fetch(`${HOTSPOT_API_BASE}/list`);
        const videos = await sourceRes.json();
        const res = await fetch(`${HOTSPOT_API_BASE}/generate_topics`, {
            method: 'POST',
            headers: hotspotAuthHeaders({ 'Content-Type': 'application/json' }),
            body: hotspotJsonBody({ videos, count: 4, business_goal: '土地流转获客/农产品带货/农技私域/小程序转化' })
        });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.error || '生成选题失败');
        const topics = data.topics || [];
        if (!topics.length) {
            safeSetHTML(container, '<div style="padding:15px; background:rgba(255,255,255,0.02); border-radius:8px; border:1px solid #334155; grid-column:1/-1; text-align:center; color:var(--dim)">无可用高可信热点生成，请先采集或提升ASR质量。</div>');
            return;
        }
        window.aiTopicVideos = topics;
        safeSetHTML(container, topics.map((t, i) => `
            <div style="padding:15px; background:rgba(255,255,255,0.02); border-radius:8px; border:1px solid #334155;">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px">
                    <span style="padding:2px 8px; background:linear-gradient(135deg,#8b5cf6,#a78bfa); border-radius:4px; font-size:11px">AI选题</span>
                    <span style="font-size:12px; color:#fb923c">ASR ${(t.source_asr_quality ?? '').toString()}</span>
                </div>
                <h4 style="margin:0 0 8px 0; font-size:14px; color:#cbd5e0">${escapeHtml(t.title || t.hotspot_title || '')}</h4>
                <p style="margin:0 0 8px 0; font-size:12px; color:#fde68a; line-height:1.6">钩子：${escapeHtml(t.hook || '')}</p>
                <p style="margin:0; font-size:12px; color:var(--dim); line-height:1.6">${escapeHtml(t.script_outline || '')}</p>
                <div style="margin-top:8px; font-size:12px; color:#86efac;">转化：${escapeHtml(t.conversion_path || '')}</div>
                <div style="margin-top:12px; display:flex; gap:8px">
                    <button style="flex:1; padding:6px 12px; font-size:12px; background:linear-gradient(135deg,#4ade80,#22c55e); border:none; border-radius:6px; color:#fff; cursor:pointer" onclick="createVideoFromTopicByIndex(${i})">🎬 生成视频脚本</button>
                    <button style="padding:6px 12px; font-size:12px; background:rgba(255,255,255,0.1); border:1px solid #334155; border-radius:6px; color:#cbd5e0; cursor:pointer" onclick="navigator.clipboard.writeText('${escapeHtml((t.hook || '') + '\n' + (t.script_outline || ''))}'); showToast('✅ 选题已复制', 'success')">📋 复制</button>
                </div>
            </div>
        `).join(''));
        document.getElementById('hotspotTopics').textContent = topics.length;
    } catch (e) {
        safeSetHTML(container, `<div style="padding:20px; text-align:center; grid-column: 1/-1; color:var(--warn)">生成选题失败：${escapeHtml(e.message)}</div>`);
    }
}

// Helper functions for index-based click registration
function showFullAsrText(idx) {
    if (!window.hotspotVideos || !window.hotspotVideos[idx]) return;
    const text = window.hotspotVideos[idx].asr_text || '暂无语音转文字信息';
    showToast(text.slice(0, 240) + (text.length > 240 ? '...' : ''), 'info');
}

function generateTopicFromHotspotByIndex(idx) {
    if (!window.hotspotVideos || !window.hotspotVideos[idx]) return;
    const video = window.hotspotVideos[idx];
    generateTopicFromHotspot(video.title, video.asr_text || '');
}

function createVideoFromTopicByIndex(idx) {
    if (!window.aiTopicVideos || !window.aiTopicVideos[idx]) return;
    createVideoFromTopic(window.aiTopicVideos[idx].title);
}

async function generateTopicFromHotspot(hotspotTitle, asrText) {
    // 切换到“农技工作流”内部的“选题与深度文案”子模式，并填充输入内容
    const agriTabBtn = document.querySelector('[data-tab="agri-tech"]');
    if (agriTabBtn) {
        agriTabBtn.click();
        setTimeout(() => {
            if (typeof switchAgriMode === 'function') switchAgriMode('topic');
            const input = document.getElementById('customTopicUrl') || document.querySelector('#agriTopicMergedWorkflow input[type="text"]');
            if (input) {
                input.value = hotspotTitle;
                input.dispatchEvent(new Event('input', { bubbles: true }));
            }
            const textarea = document.getElementById('topicContent') || document.querySelector('#agriTopicMergedWorkflow textarea');
            if (textarea) {
                textarea.value = `语音文案：${asrText || '暂无语音转文字信息'}`;
                textarea.dispatchEvent(new Event('input', { bubbles: true }));
            }
            showToast('已切换至农技工作流的选题与深度文案，并填入热点信息！');
        }, 300);
    }
}

function createVideoFromTopic(topicTitle) {
    const agriTabBtn = document.querySelector('[data-tab="agri-tech"]');
    if (agriTabBtn) {
        agriTabBtn.click();
        setTimeout(() => {
            const input = document.getElementById('agriTitleInput') || document.querySelector('input[type="text"]');
            if (input) {
                input.value = topicTitle;
                input.dispatchEvent(new Event('input', { bubbles: true }));
            }
            showToast('已切换至农技工作流并填入主题');
        }, 300);
    }
}// 定时刷新状态
setInterval(() => {
    const visible = (typeof isStudioSubTabVisible === 'function')
        ? isStudioSubTabVisible('hotspot-collection')
        : false;
    if (visible) refreshHotspotStatus();
}, 60000);

async function loadViralBreakdowns() {
    const container = document.getElementById('viralBreakdownContainer');
    if (!container) return;

    safeSetHTML(container, '<div style="padding:20px; text-align:center; color:var(--dim)">🔄 正在加载热门视频拆解数据...</div>');
    
    try {
        const res = await fetch(`${HOTSPOT_API_BASE}/viral_breakdowns`);
        if (!res.ok) throw new Error('API Error');
        const list = await res.json();
        
        if (list.length === 0) {
            safeSetHTML(container, '<div style="padding:20px; text-align:center; color:var(--dim)">📭 暂无热门视频拆解数据，请先采集或刷新热点视频库。</div>');
            return;
        }
        
        safeSetHTML(container, list.map((b, i) => {
            const followerText = b.followers || hotspotMetricText(b.follower_count)
            const likeText = b.digg_count || hotspotMetricText(b.like_count)
            const asrText = isUsableHotspotAsr(b) ? b.asr_text : ''
            const asrBlock = asrText
                ? `<div style="margin-bottom:12px">
                        <span style="color:#a5b4fc; font-weight:bold; display:block; margin-bottom:4px">🗣️ ASR语音文案：</span>
                        <div style="background:rgba(129,140,248,0.06); padding:10px; border-radius:6px; border-left:3px solid #818cf8; white-space:pre-wrap">${escapeHtml(asrText)}</div>
                   </div>`
                : `<div style="margin-bottom:12px; color:var(--dim); font-size:12px">🗣️ ASR语音文案：暂无${b.asr_status_reason ? `（${escapeHtml(b.asr_status_reason)}）` : ''}</div>`
            return `
            <div style="background:rgba(255,255,255,0.02); border:1px solid #334155; border-radius:10px; padding:15px; margin-bottom:10px; transition: all 0.3s ease;">
                <!-- Header -->
                <div style="display:flex; justify-content:space-between; align-items:center; cursor:pointer;" onclick="toggleBreakdown('${b.id}')">
                    <div style="flex:1">
                        <span style="display:inline-block; padding:2px 8px; background:linear-gradient(135deg,#f43f5e,#e11d48); border-radius:4px; font-size:11px; font-weight:bold; margin-right:8px; color:#fff">🔥 热门拆解 #${i+1}</span>
                        <span style="font-weight:600; font-size:14px; color:#f1f5f9">${escapeHtml(b.title)}</span>
                        <a href="${b.video_url || 'https://www.douyin.com/search/' + encodeURIComponent(b.title)}" target="_blank" style="display:inline-flex; align-items:center; margin-left:12px; padding:2px 8px; background:rgba(251,146,60,0.15); border:1px solid rgba(251,146,60,0.3); border-radius:6px; font-size:11px; color:#fb923c; text-decoration:none; gap:4px; font-weight:normal; transition:all 0.2s;" onmouseover="this.style.background='rgba(251,146,60,0.3)'" onmouseout="this.style.background='rgba(251,146,60,0.15)'" onclick="event.stopPropagation();">
                            ▶️ 播放原视频
                        </a>
                        <div style="font-size:12px; color:var(--dim); margin-top:6px">
                            作者: <b style="color:#cbd5e0">${escapeHtml(b.author || '未知')}</b> | 粉丝数: <b style="color:#f43f5e">${followerText}</b> | 点赞: <b style="color:#fb923c">${likeText}</b> | 评论: <b style="color:#38bdf8">${b.comment_count}</b>
                        </div>
                    </div>
                    <div id="arrow_${b.id}" style="font-size:16px; color:var(--dim); transition: transform 0.2s">▼</div>
                </div>

                <!-- Body (Collapsed by default) -->
                <div id="body_${b.id}" style="display:none; margin-top:15px; border-top:1px solid #334155; padding-top:15px; font-size:13px; line-height:1.6; color:#cbd5e0">
                    ${asrBlock}
                    <div style="margin-bottom:12px">
                        <span style="color:#fb7185; font-weight:bold; display:block; margin-bottom:4px">🎥 拍摄方式与镜头运用：</span>
                        <div style="background:rgba(0,0,0,0.2); padding:10px; border-radius:6px; border-left:3px solid #fb7185">${escapeHtml(b.filming_method || '')}</div>
                    </div>

                    <div style="margin-bottom:12px">
                        <span style="color:#38bdf8; font-weight:bold; display:block; margin-bottom:4px">💡 内容选题与内容方向：</span>
                        <div style="background:rgba(0,0,0,0.2); padding:10px; border-radius:6px; border-left:3px solid #38bdf8">${escapeHtml(b.content_direction || '')}</div>
                    </div>

                    <div>
                        <span style="color:#4ade80; font-weight:bold; display:block; margin-bottom:4px">🧠 资深运营专家全方位剖析：</span>
                        <div style="background:rgba(74,222,128,0.05); padding:10px; border-radius:6px; border:1px solid rgba(74,222,128,0.2); border-left:4px solid #4ade80; color:#e2e8f0; white-space: pre-wrap;">${escapeHtml(b.operator_analysis || '')}</div>
                    </div>
                </div>
            </div>
        `}).join(''));
    } catch (e) {
        safeSetHTML(container, '<div style="padding:20px; text-align:center; color:var(--warn)">❌ 无法加载深度拆解数据。</div>');
        console.error(e);
    }
}

function toggleBreakdown(id) {
    const body = document.getElementById(`body_${id}`);
    const arrow = document.getElementById(`arrow_${id}`);
    if (body.style.display === 'none') {
        body.style.display = 'block';
        arrow.style.transform = 'rotate(180deg)';
    } else {
        body.style.display = 'none';
        arrow.style.transform = 'rotate(0deg)';
    }
}

// ============================================
// 自定义短视频拆解 - 上传视频生成提示词
// ============================================
let currentUploadedVideo = null;

function handleVideoUpload(event) {
    const file = event.target.files[0];
    if (!file) return;
    
    currentUploadedVideo = file;
    
    // 更新上传信息显示
    const infoEl = document.getElementById('videoUploadInfo');
    safeSetHTML(infoEl, `<span style="color:#4ade80; font-weight:600;">✅ 已选择：${escapeHtml(file.name)} (${(file.size / (1024*1024)).toFixed(2)} MB)</span>`);
    
    // 立即开始拆解
    analyzeUploadedVideo();
}

async function analyzeUploadedVideo() {
    if (!currentUploadedVideo) {
        showToast('请先选择视频文件', 'warning');
        return;
    }
    
    // 获取用户配置
    const promptCount = parseInt(document.getElementById('promptCountInput').value) || 2;
    
    // 显示加载状态
    document.getElementById('videoAnalysisLoading').style.display = 'block';
    document.getElementById('videoAnalysisResult').style.display = 'none';
    
    try {
        const formData = new FormData();
        formData.append('_token', getStudioWriteToken?.() || '');
        formData.append('video', currentUploadedVideo);
        formData.append('prompt_count', promptCount);
        
        const res = await fetch(`${HOTSPOT_API_BASE}/analyze_uploaded_video`, {
            method: 'POST',
            headers: hotspotAuthHeaders(),
            body: formData
        });
        
        document.getElementById('videoAnalysisLoading').style.display = 'none';
        
        if (!res.ok) {
            throw new Error('服务器返回错误');
        }
        
        const data = await res.json();
        if (!data.success) {
            throw new Error(data.error || '拆解失败');
        }
        
        displayVideoAnalysisResult(data);
        document.getElementById('videoAnalysisResult').style.display = 'block';
        showToast('✅ 视频拆解完成，已生成同款风格提示词', 'success');
        
    } catch (e) {
        document.getElementById('videoAnalysisLoading').style.display = 'none';
        showToast(`❌ 拆解失败: ${e.message}`, 'error');
        console.error('[VideoAnalysis] 拆解失败:', e);
    }
}

function displayVideoAnalysisResult(data) {
    // 显示拆解结果
    const breakdownHtml = `
        <div style="background:rgba(255,255,255,0.02); border:1px solid #334155; border-radius:10px; padding:15px;">
            <div style="margin-bottom:12px;">
                <span style="color:#8b5cf6; font-weight:bold; font-size:14px; display:block; margin-bottom:8px;">
                    📊 视频基础信息拆解
                </span>
                <div style="display:grid; grid-template-columns: repeat(4, 1fr); gap:10px; font-size:12px;">
                    <div style="background:rgba(0,0,0,0.2); padding:8px; border-radius:6px;">
                        <div style="color:var(--dim)">时长</div>
                        <div style="color:#cbd5e0; font-weight:600; margin-top:2px;">${data.duration.toFixed(1)} 秒</div>
                    </div>
                    <div style="background:rgba(0,0,0,0.2); padding:8px; border-radius:6px;">
                        <div style="color:var(--dim)">分辨率</div>
                        <div style="color:#cbd5e0; font-weight:600; margin-top:2px;">${data.width} × ${data.height}</div>
                    </div>
                    <div style="background:rgba(0,0,0,0.2); padding:8px; border-radius:6px;">
                        <div style="color:var(--dim)">比例</div>
                        <div style="color:#cbd5e0; font-weight:600; margin-top:2px;">${(data.width / data.height).toFixed(2)} (${data.ratio_type})</div>
                    </div>
                    <div style="background:rgba(0,0,0,0.2); padding:8px; border-radius:6px;">
                        <div style="color:var(--dim)">帧数</div>
                        <div style="color:#cbd5e0; font-weight:600; margin-top:2px;">${data.total_frames} 帧</div>
                    </div>
                </div>
            </div>
            
            <div style="margin-bottom:12px;">
                <span style="color:#fb7185; font-weight:bold; font-size:14px; display:block; margin-bottom:8px;">
                    🎥 结构与节奏分析
                </span>
                <div style="background:rgba(0,0,0,0.2); padding:10px; border-radius:6px; border-left:3px solid #fb7185; color:#e2e8f0; white-space:pre-wrap;">
${escapeHtml(data.structure_analysis)}
                </div>
            </div>
            
            <div style="margin-bottom:0;">
                <span style="color:#38bdf8; font-weight:bold; font-size:14px; display:block; margin-bottom:8px;">
                    🗣️ 音频文案识别
                </span>
                <div style="background:rgba(0,0,0,0.2); padding:10px; border-radius:6px; border-left:3px solid #38bdf8; color:#e2e8f0; white-space:pre-wrap;">
${data.asr_text ? escapeHtml(data.asr_text) : '<span style="color:var(--dim)">未识别到有效音频内容（可能原视频静音或音量太小）</span>'}
                </div>
            </div>
        </div>
    `;
    
    safeSetHTML(document.getElementById('videoBreakdownResult'), breakdownHtml);
    
    // 显示生成的提示词
    const promptsHtml = data.prompts.map((p, idx) => `
        <div style="background:rgba(139, 92, 246, 0.05); border:1px solid rgba(139, 92, 246, 0.3); border-radius:10px; padding:15px; margin-bottom:12px;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
                <span style="color:#a78bfa; font-weight:bold; font-size:14px;">
                    🎬 同款风格提示词 ${idx + 1}
                </span>
                <button class="btn btn-secondary" style="padding:4px 10px; font-size:12px;" 
                        onclick="copyPromptToClipboard(${idx})">📋 复制</button>
            </div>
            <div style="background:rgba(0,0,0,0.2); padding:12px; border-radius:6px;">
                <pre id="prompt_${idx}" style="margin:0; color:#e2e8f0; font-size:12px; line-height:1.6; white-space:pre-wrap; font-family:inherit;">${escapeHtml(p)}</pre>
            </div>
        </div>
    `).join('');
    
    safeSetHTML(document.getElementById('promptResultContainer'), promptsHtml);
}

function copyPromptToClipboard(idx) {
    const preEl = document.getElementById(`prompt_${idx}`);
    const text = preEl.textContent;
    
    navigator.clipboard.writeText(text).then(() => {
        showToast('✅ 提示词已复制到剪贴板，可以直接粘贴到AI视频生成工具', 'success');
    }).catch(() => {
        showToast('❌ 复制失败，请手动复制', 'error');
    });
}


window.destroyHotspotTab = function() {
    try { if (typeof hotspotSchedulerTimer !== 'undefined' && hotspotSchedulerTimer) { clearInterval(hotspotSchedulerTimer); clearTimeout(hotspotSchedulerTimer); hotspotSchedulerTimer = null; } } catch(e) {}
    try { if (typeof window.hotspotSchedulerTimer !== 'undefined' && window.hotspotSchedulerTimer) { clearInterval(window.hotspotSchedulerTimer); clearTimeout(window.hotspotSchedulerTimer); window.hotspotSchedulerTimer = null; } } catch(e) {}
};
