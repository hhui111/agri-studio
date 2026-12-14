// 😺 动态表情包定制与量产工坊前端交互逻辑 (Emoji Custom Studio)
let EMOJI_STORYBOARDS = [];
let EMOJI_NICHE_PRESETS = [];
let EMOJI_GPT26_PLAYS = [];
let EMOJI_GPT26_POWERS = [];
let EMOJI_MONETIZATION_7 = [];
let EMOJI_MONETIZATION_BENCHMARKS = [];
let EMOJI_WECHAT_CHECKLIST = [];
let EMOJI_ACTIVE_PLAY_ID = 1;
let EMOJI_ACTIVE_STATIC_POWER_ID = 'char_lock';
let EMOJI_ACTIVE_COMPANION_MODE = 'banner';
let EMOJI_CURRENT_CATEGORY = 'ALL';
let EMOJI_SHEET_STYLE = 'cartoon'; // 'cartoon' | 'realistic'
let EMOJI_PROMPT4_MODE = 'grid';   // 'grid' | 'transparent' | 'english'
let EMOJI_UPLOADED_GRIDS = [];     // [{ name, image_data }]
let EMOJI_GALLERY_ITEMS = [];
let EMOJI_ACTIVE_SAMPLE_SLUG = '01_wocaoniubi';

async function initEmojiCustomTab() {
    console.log("[Emoji Custom Studio] Initializing...");
    try {
        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'emoji_studio_get_state' })
        });
        const json = await res.json();
        if (json.success && json.data) {
            EMOJI_STORYBOARDS = json.data.storyboards || [];
            EMOJI_NICHE_PRESETS = json.data.niche_presets || [];
            EMOJI_GPT26_PLAYS = json.data.gpt26_10_plays || [];
            EMOJI_GPT26_POWERS = json.data.gpt26_3_powers || [];
            EMOJI_MONETIZATION_7 = json.data.monetization_7_channels || [];
            EMOJI_MONETIZATION_BENCHMARKS = json.data.monetization_3_benchmarks || [];
            EMOJI_WECHAT_CHECKLIST = json.data.wechat_10_checklist || [];
            EMOJI_GALLERY_ITEMS = json.data.sample_gifs || [];

            const codeV1 = document.getElementById('emCodeMakeGifV1');
            const codeV2 = document.getElementById('emCodeMakeGifV2');
            const codeV3 = document.getElementById('emCodeMakeGifV3');
            if (codeV1 && json.data.make_gif_py) codeV1.value = json.data.make_gif_py;
            if (codeV2 && json.data.make_gif_v2_py) codeV2.value = json.data.make_gif_v2_py;
            if (codeV3 && json.data.make_gif_v3_py) codeV3.value = json.data.make_gif_v3_py;

            if (json.data.gpt26_config) {
                const cfg = json.data.gpt26_config;
                const bEl = document.getElementById('emGpt26BaseUrl');
                const mEl = document.getElementById('emGpt26Model');
                const cEl = document.getElementById('emGpt26CharTag');
                if (bEl && cfg.api_base_url) bEl.value = cfg.api_base_url;
                if (mEl && cfg.model) mEl.value = cfg.model;
                if (cEl && cfg.char_tag) cEl.value = cfg.char_tag;
            }
        }
    } catch (e) {
        console.warn("[Emoji Custom Studio] Failed to fetch initial state:", e);
    }

    renderEmojiStoryboardTable();
    if (EMOJI_STORYBOARDS.length > 0) {
        selectStoryboardRow(0, false);
    }
    renderGpt26PlaysBar();
    triggerGpt26Build(false);
    selectGpt26StaticPower('char_lock');
    switchWechatCompanionPrompt('banner');
    renderMonetization7Matrix();
    renderMonetization3Benchmarks();
    calcEmojiMonthlyRevenue();
    renderWechat10Checklist();
    validateWechatSubmissionRedlines();
    buildEmojiPrompt1();
    buildEmojiPrompt2();
    buildEmojiPrompt3();
    buildEmojiPrompt4();
    buildEmojiPrompt5();
    buildEmojiPrompt6();
    buildEmojiEcomPrompt();
    buildEmojiStressPrompt();
    generateEmojiListingCopy(true);
    renderEmojiGifGallery();
    runEmojiMakeWechatKit(true);
    runEmojiQaCheck('01_wocaoniubi', true);
}

function scrollToEmojiSection(secId) {
    const el = document.getElementById(secId);
    if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
}

function showEmojiNotice(msg, type = 'success') {
    if (typeof window.showToast === 'function') {
        window.showToast(msg, type);
    } else {
        alert(msg);
    }
}

function copyEmojiText(textareaId, label = '内容') {
    const el = document.getElementById(textareaId);
    if (!el) return;
    const text = el.value || el.innerText || '';
    navigator.clipboard.writeText(text).then(() => {
        showEmojiNotice(`✅ 已复制【${label}】到剪贴板！`, 'success');
    }).catch(() => {
        el.select();
        document.execCommand('copy');
        showEmojiNotice(`✅ 已复制【${label}】！`, 'success');
    });
}

// ============================================================================
// 第一步：提示词 1 · 角色设定图（sheet.png）
// ============================================================================
function switchEmojiSheetStyle(style) {
    EMOJI_SHEET_STYLE = style === 'realistic' ? 'realistic' : 'cartoon';
    const btnC = document.getElementById('btnSheetStyleCartoon');
    const btnR = document.getElementById('btnSheetStyleRealistic');
    const img = document.getElementById('emSheetPreviewImg');
    const lbl = document.getElementById('emSheetPreviewLabel');

    if (EMOJI_SHEET_STYLE === 'cartoon') {
        if (btnC) { btnC.style.background = '#0284c7'; btnC.style.color = '#fff'; btnC.style.borderColor = '#38bdf8'; }
        if (btnR) { btnR.style.background = '#0f172a'; btnR.style.color = '#cbd5e1'; btnR.style.borderColor = 'rgba(255,255,255,0.15)'; }
        if (img) img.src = '/static/emoji_studio/samples/sheet.png?t=' + Date.now();
        if (lbl) lbl.innerText = '🖼️ 定妆手册预览 (sheet.png · Q版粗黑描边 + 右下角4主色块)：';
    } else {
        if (btnR) { btnR.style.background = '#0284c7'; btnR.style.color = '#fff'; btnR.style.borderColor = '#38bdf8'; }
        if (btnC) { btnC.style.background = '#0f172a'; btnC.style.color = '#cbd5e1'; btnC.style.borderColor = 'rgba(255,255,255,0.15)'; }
        if (img) img.src = '/static/emoji_studio/samples/sheet_realistic.png?t=' + Date.now();
        if (lbl) lbl.innerText = '🖼️ 定妆手册预览 (sheet.png · Seedream 5.5 写实真猫毛发质感版)：';
    }
    buildEmojiPrompt1();
}

function buildEmojiPrompt1() {
    const mode = document.getElementById('emRoleOriginMode')?.value || 'photo';
    const count = document.getElementById('emPhotoCount')?.value || '4';
    const countWrap = document.getElementById('emPhotoCountWrap');
    const roleFeat = document.getElementById('emRoleFeatureInput')?.value || '保留这只猫的【毛色分布、花纹位置、眼睛颜色、脸型】，Q 版，头身比约 1:1';
    const anchor = document.getElementById('emAnchorInput')?.value || '左耳缺一个小角，脖子上挂一块空白工牌';

    if (countWrap) {
        countWrap.style.opacity = mode === 'photo' ? '1' : '0.45';
    }

    let firstLine = '';
    let roleLine = '';
    if (mode === 'photo') {
        const rangeStr = count === '1' ? '图1是同一只宠物的照片。请参考这张图' : `图1至图${count}是同一只猫的多角度照片。请综合参考这${count}张图`;
        firstLine = `${rangeStr}，画一张表情包角色设定表，作为后续所有表情的统一标准。`;
        roleLine = `角色：综合参考图，${roleFeat}。`;
    } else {
        firstLine = `设计一个原创表情包角色，人设是【${roleFeat}】，画一张角色设定表，作为后续所有表情的统一标准。`;
        roleLine = `角色：按上述原创人设绘制，Q 版，头身比约 1:1。`;
    }

    let styleLine = '';
    if (EMOJI_SHEET_STYLE === 'realistic') {
        styleLine = `风格：保留真实猫咪的毛发质感和光影，毛发根根分明，眼睛有自然的反光，Q 版比例，头身比约 1:1，干净的柔光，不要描边。`;
    } else {
        styleLine = `风格：粗黑描边，纯色填充，轻微阴影，主色不超过 4 种，在画布右下角用 4 个小色块标出这 4 种主色。`;
    }

    const prompt = [
        firstLine,
        ``,
        `版式：横向画布（16:9）。上排从左到右画三个全身像：正面、四分之三侧面、背面，三个等高、脚底对齐。下排画 4 个头部特写：大笑、生气、大哭、震惊。`,
        roleLine,
        `辨识锚点：【${anchor}】，每一个视图里都必须清楚可见。`,
        styleLine,
        `背景：纯白背景，除了右下角色块外，不要任何文字和标注。`
    ].join('\n');

    const out = document.getElementById('emPrompt1Textarea');
    if (out) out.value = prompt;
}

function handleCustomSheetUpload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = function(e) {
        const img = document.getElementById('emSheetPreviewImg');
        if (img) img.src = e.target.result;
        showEmojiNotice('✅ 已加载您的自定义角色设定表 sheet.png！', 'success');
    };
    reader.readAsDataURL(file);
}

// ============================================================================
// 第二 & 第三步：提示词 2（爆款选题）+ 提示词 3（四拍拆解）+ 16条分镜表
// ============================================================================
function buildEmojiPrompt2() {
    const ctx = document.getElementById('emChatContextInput')?.value || '我常聊的是工作对接群与朋友吐槽群，说话风格嘴硬心软带点自嘲';
    const prompt = [
        `我想做一套自己真的会用的微信表情包。下面是我最近的几段聊天记录/常聊场景（已删掉对方姓名和隐私信息）：`,
        ``,
        `【${ctx}】`,
        ``,
        `请帮我找出 16 个聊天缺口：在这些对话里，我想表达一个态度，但打字太长、太正式、或者不好意思直说的时刻。`,
        ``,
        `每个缺口输出一行：`,
        `场景 | 对方大概说了什么 | 我真实想表达的态度 | 能替我说出来的短句`,
        ``,
        `要求：`,
        `1. 短句 2~5 个字，像我平时说话的口吻，可以带一点嘴硬或自嘲`,
        `2. 覆盖四类：接话类、情绪类、收尾类、拒绝类。拒绝类至少 3 个，这类最难打字，也最常用`,
        `3. 不照搬网络热梗原文，热梗过时快，也容易和别人撞车`,
        `4. 不涉及明星、影视、品牌、地域和政治`
    ].join('\n');
    const out = document.getElementById('emPrompt2Textarea');
    if (out) out.value = prompt;
}

function buildEmojiPrompt3() {
    const roleFeat = document.getElementById('emRoleFeatureInput')?.value || '一只嘴硬心软、总在摸鱼的金渐层橘猫，Q版';
    const anchor = document.getElementById('emAnchorInput')?.value || '左耳缺一个小角，脖子上挂空白工牌';
    const phrases = EMOJI_STORYBOARDS.map((s, idx) => `${idx + 1}. ${s.phrase}`).join('、') || '1.卧槽牛逼、2.过于炸裂、3.我人麻了...';

    const prompt = [
        `你是二维动画导演。下面是一个表情包角色和 16 句短句，请为每一句设计一个 4 帧循环的表演。`,
        ``,
        `角色：【${roleFeat}，辨识锚点：${anchor}】`,
        `短句：【${phrases}】`,
        ``,
        `每一句按四拍设计：`,
        `第1帧 预备：主动作开始前，往反方向蓄力，比如要跳先下蹲、要甩头先低头`,
        `第2帧 爆发：动作最夸张的一瞬间，表情拉到最大`,
        `第3帧 余波：动作带出来的惯性，耳朵、尾巴、工牌还在甩`,
        `第4帧 回落：回到接近第1帧的姿态，保证循环播放时首尾接得上`,
        ``,
        `要求：`,
        `1. 每句只做一个主动作，聊天窗口太小，两个动作挤在一起看不清`,
        `2. 只写画得出来的东西：肢体角度、眼睛形状、嘴型、道具位置。不要写好可爱、很生动这类画不出来的词`,
        `3. 每一帧都写明辨识锚点的位置`,
        ``,
        `用表格输出：序号 | 短句 | 第1帧 | 第2帧 | 第3帧 | 第4帧`
    ].join('\n');
    const out = document.getElementById('emPrompt3Textarea');
    if (out) out.value = prompt;
}

function filterEmojiStoryboards(cat) {
    EMOJI_CURRENT_CATEGORY = cat || 'ALL';
    document.querySelectorAll('#emCategoryFilterBar .em-cat-btn').forEach(btn => {
        const bCat = btn.getAttribute('data-cat');
        if (bCat === EMOJI_CURRENT_CATEGORY) {
            btn.style.background = '#0284c7';
            btn.style.color = '#ffffff';
            btn.style.fontWeight = '700';
        } else {
            btn.style.background = '#0f172a';
            btn.style.color = '#cbd5e1';
            btn.style.fontWeight = '400';
        }
    });
    renderEmojiStoryboardTable();
}

function renderEmojiStoryboardTable() {
    const tbody = document.getElementById('emStoryboardTableBody');
    if (!tbody) return;

    const catColors = {
        '拒绝类': { bg: 'rgba(239,68,68,0.18)', fg: '#fca5a5' },
        '情绪类': { bg: 'rgba(245,158,11,0.18)', fg: '#fde047' },
        '接话类': { bg: 'rgba(59,130,246,0.18)', fg: '#93c5fd' },
        '收尾类': { bg: 'rgba(16,185,129,0.18)', fg: '#86efac' }
    };

    const rowsHtml = EMOJI_STORYBOARDS.map((item, idx) => {
        if (EMOJI_CURRENT_CATEGORY === 'PACK8' && !item.pack8_recommended) {
            return '';
        }
        if (EMOJI_CURRENT_CATEGORY !== 'ALL' && EMOJI_CURRENT_CATEGORY !== 'PACK8' && item.category !== EMOJI_CURRENT_CATEGORY) {
            return '';
        }
        const badge = catColors[item.category] || { bg: 'rgba(148,163,184,0.2)', fg: '#cbd5e1' };
        const mw = item.meaning_word || (item.phrase || '').slice(0, 4);
        const packTag = item.pack8_recommended ? `<span style="display:inline-block; margin-left:4px; font-size:10px; padding:1px 4px; border-radius:3px; background:rgba(16,185,129,0.2); color:#6ee7b7;">8张包</span>` : '';
        return `<tr style="border-bottom:1px solid rgba(255,255,255,0.06);">
            <td style="padding:8px 10px; font-weight:700; color:#94a3b8;">#${String(item.id || idx + 1).padStart(2, '0')}</td>
            <td style="padding:8px 10px;">
                <span style="padding:2px 6px; border-radius:4px; font-size:11px; background:${badge.bg}; color:${badge.fg}; font-weight:600;">${item.category || '神梗'}</span>
            </td>
            <td style="padding:8px 10px; font-weight:700; color:#fbbf24; font-size:13px;">${item.phrase || ''}${packTag}</td>
            <td style="padding:8px 10px;">
                <input type="text" value="${mw}" oninput="updateStoryboardMeaningWord(${idx}, this.value)" style="width:82px; background:#1e293b; border:1px solid rgba(52,211,153,0.4); color:#6ee7b7; padding:3px 6px; border-radius:4px; font-size:12px; font-weight:700; text-align:center;">
            </td>
            <td style="padding:8px 10px; color:#cbd5e1; font-size:11.5px;">
                <div>${item.scene || ''}</div>
                <div style="color:#94a3b8; margin-top:2px;">态度：${item.attitude || ''}</div>
            </td>
            <td style="padding:8px 10px; color:#e2e8f0; font-size:11.5px;">${item.f1 || ''}</td>
            <td style="padding:8px 10px; color:#fef08a; font-size:11.5px;">${item.f2 || ''}</td>
            <td style="padding:8px 10px; color:#e2e8f0; font-size:11.5px;">${item.f3 || ''}</td>
            <td style="padding:8px 10px; color:#a7f3d0; font-size:11.5px;">${item.f4 || ''}</td>
            <td style="padding:8px 10px; text-align:center;">
                <button type="button" onclick="selectStoryboardRow(${idx}, true)" style="padding:4px 8px; font-size:11.5px; border-radius:5px; background:#d97706; color:#fff; border:none; cursor:pointer; font-weight:600;">
                    👉 填入提示词4
                </button>
            </td>
        </tr>`;
    }).join('');

    if (typeof window.safeSetHTML === 'function') {
        window.safeSetHTML(tbody, rowsHtml, 'TBODY');
    } else {
        tbody.innerHTML = rowsHtml;
    }
    validateMeaningWords();
}

function updateStoryboardMeaningWord(idx, val) {
    if (!EMOJI_STORYBOARDS[idx]) return;
    EMOJI_STORYBOARDS[idx].meaning_word = (val || '').trim();
    validateMeaningWords();
}

function validateMeaningWords() {
    const badge = document.getElementById('emMeaningWordStatusBadge');
    if (!badge) return;
    const seen = new Set();
    let overLen = 0;
    let dupWords = [];
    EMOJI_STORYBOARDS.forEach(item => {
        const w = (item.meaning_word || '').trim();
        if (w.length > 4 || w.length === 0) overLen++;
        if (w && seen.has(w)) dupWords.push(w);
        if (w) seen.add(w);
    });
    if (overLen === 0 && dupWords.length === 0) {
        badge.style.color = '#34d399';
        badge.innerHTML = `✅ 微信4字含义词检测：${EMOJI_STORYBOARDS.length}/${EMOJI_STORYBOARDS.length} 全部 ≤4字且无重复（用户打字输入法自动联想弹窗！）`;
    } else {
        badge.style.color = '#fca5a5';
        badge.innerHTML = `⚠️ 含义词红线告警：${overLen > 0 ? overLen + '个超4字或为空 ' : ''}${dupWords.length > 0 ? '重复词[' + dupWords.join(',') + ']' : ''}（微信规定必填≤4字且严禁重复）`;
    }
}

function selectStoryboardRow(idx, scroll = true) {
    const item = EMOJI_STORYBOARDS[idx];
    if (!item) return;

    const pEl = document.getElementById('emP4Phrase');
    const enEl = document.getElementById('emP4EnPhrase');
    const f1El = document.getElementById('emP4F1');
    const f2El = document.getElementById('emP4F2');
    const f3El = document.getElementById('emP4F3');
    const f4El = document.getElementById('emP4F4');

    if (pEl) pEl.value = item.phrase || '';
    if (enEl) enEl.value = item.en_phrase || 'OMG Legend';
    if (f1El) f1El.value = item.f1 || '';
    if (f2El) f2El.value = item.f2 || '';
    if (f3El) f3El.value = item.f3 || '';
    if (f4El) f4El.value = item.f4 || '';

    buildEmojiPrompt4();
    triggerGpt26Build(false);
    if (scroll) {
        scrollToEmojiSection('emStep4');
        showEmojiNotice(`✅ 已将 #${item.id}「${item.phrase}」(含义词:${item.meaning_word || ''}) 填入提示词 4 与 GPT 2.6 引擎！`, 'info');
    }
}

async function triggerEmojiAiTopics() {
    const btn = document.getElementById('btnAiGenerateTopics');
    const roleDesc = document.getElementById('emRoleFeatureInput')?.value || '';
    const anchorDesc = document.getElementById('emAnchorInput')?.value || '';
    const chatContext = document.getElementById('emChatContextInput')?.value || '';

    if (btn) {
        btn.disabled = true;
        btn.innerText = '⏳ 正在挖掘 16 个聊天缺口并拆解 4 拍动作...';
    }
    try {
        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                action: 'emoji_studio_ai_generate',
                mode: 'topics',
                role_desc: roleDesc,
                anchor_desc: anchorDesc,
                chat_context: chatContext
            })
        });
        const json = await res.json();
        if (json.success && json.data?.storyboards) {
            EMOJI_STORYBOARDS = json.data.storyboards;
            renderEmojiStoryboardTable();
            buildEmojiPrompt3();
            selectStoryboardRow(0, false);
            showEmojiNotice('✅ 已更新 16 条爆款神梗与 4 帧导演动作拆解表！', 'success');
        }
    } catch (e) {
        showEmojiNotice('生成异常：' + e.message, 'error');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerText = '⚡ AI 根据聊天上下文重生成 16 条分镜';
        }
    }
}

// ============================================================================
// 第四步：提示词 4 · 四宫格出图（标准2×2版 / 透明底静态封面版 / 英文出海版）
// ============================================================================
function switchPrompt4Mode(mode) {
    EMOJI_PROMPT4_MODE = mode || 'grid';
    const bGrid = document.getElementById('btnP4ModeGrid');
    const bTrans = document.getElementById('btnP4ModeTrans');
    const bEn = document.getElementById('btnP4ModeEn');
    const title = document.getElementById('emP4OutputTitle');

    [bGrid, bTrans, bEn].forEach(b => {
        if (b) {
            b.style.background = '#0f172a';
            b.style.color = '#cbd5e1';
            b.style.borderColor = 'rgba(255,255,255,0.2)';
            b.style.fontWeight = '400';
        }
    });

    if (EMOJI_PROMPT4_MODE === 'transparent') {
        if (bTrans) { bTrans.style.background = '#0284c7'; bTrans.style.color = '#fff'; bTrans.style.borderColor = '#38bdf8'; bTrans.style.fontWeight = '600'; }
        if (title) title.innerText = '💎 生成的【提示词 4 · 透明底静态表情 / 微信上架封面与图标版】（取第2帧爆发态）：';
    } else if (EMOJI_PROMPT4_MODE === 'english') {
        if (bEn) { bEn.style.background = '#10b981'; bEn.style.color = '#052e16'; bEn.style.borderColor = '#34d399'; bEn.style.fontWeight = '700'; }
        if (title) title.innerText = '🌍 生成的【提示词 4 · 英文/多语言出海换字版】（上传中文四宫格作为图1直接换字）：';
    } else {
        if (bGrid) { bGrid.style.background = '#d97706'; bGrid.style.color = '#fff'; bGrid.style.borderColor = '#fbbf24'; bGrid.style.fontWeight = '600'; }
        if (title) title.innerText = '📝 生成的【提示词 4 · 标准 2×2 四宫格动图版】（上传 sheet.png 作为图1）：';
    }
    buildEmojiPrompt4();
}

function buildEmojiPrompt4() {
    const anchor = document.getElementById('emAnchorInput')?.value || '左耳缺角和工牌';
    const phrase = document.getElementById('emP4Phrase')?.value || '卧槽牛逼';
    const enPhrase = document.getElementById('emP4EnPhrase')?.value || 'OMG Legend';
    const f1 = document.getElementById('emP4F1')?.value || '';
    const f2 = document.getElementById('emP4F2')?.value || '';
    const f3 = document.getElementById('emP4F3')?.value || '';
    const f4 = document.getElementById('emP4F4')?.value || '';

    let text = '';
    if (EMOJI_PROMPT4_MODE === 'transparent') {
        text = [
            `图1是角色设定表。按图1的角色画一张单格表情图（用于静态表情或微信表情封面/图标）。`,
            ``,
            `身份锁：角色外形、配色、描边、比例和图1完全一致；【${anchor}】清楚可见。`,
            `画面动作：【${f2}】`,
            `文字锁：顶部写「${phrase}」，粗圆体，黑字加白色粗描边。`,
            `背景：输出透明背景 PNG，角色和文字以外的所有区域全部透明，没有底色、卡片、边框和地面投影。`
        ].join('\n');
    } else if (EMOJI_PROMPT4_MODE === 'english') {
        text = [
            `以图1为准，只把四格顶部的中文「${phrase}」全部换成英文「${enPhrase}」，其他一律不变。`,
            ``,
            `文字要求：四格里都写「${enPhrase}」，拼写完全准确，粗圆体，黑字加白色粗描边，四格里文字的位置、大小、字形完全相同，居中放在原来中文文字的位置。原来的中文要完全清除，不留残影。`,
            `保持不变：四只猫的姿势、表情、大小、位置，毛色斑纹，${anchor}，四宫格的排列，以及纯白背景，全部和图1保持一致。`
        ].join('\n');
    } else {
        text = [
            `图1是角色设定表。按图1的角色画一张 2×2 四宫格，作为一个循环动图的 4 个关键帧。`,
            ``,
            `身份锁：四格是同一个角色，外形、配色、描边、比例和图1完全一致；【${anchor}】四格都要清楚可见。`,
            `版式锁：四格大小相等，严格 2×2 排列，格子之间没有分隔线、边框和编号。四格里角色的脚底在同一高度，身体在格子正中，大小一致。`,
            `帧顺序：左上，右上，左下，右下。`,
            `第1帧：【预备：${f1}】`,
            `第2帧：【爆发：${f2}】`,
            `第3帧：【余波：${f3}】`,
            `第4帧：【回落：${f4}】`,
            `文字锁：四格顶部都写「${phrase}」，粗圆体，黑字加白色粗描边，四格里文字的内容、位置、大小、字形完全相同。`,
            `背景：四格都是纯白色。`
        ].join('\n');
    }

    const out = document.getElementById('emPrompt4Textarea');
    if (out) out.value = text;
}

function copyAll16GridPrompts() {
    const anchor = document.getElementById('emAnchorInput')?.value || '左耳缺角和工牌';
    const blocks = EMOJI_STORYBOARDS.map((item, idx) => {
        const num = String(item.id || idx + 1).padStart(2, '0');
        return [
            `==================== 表情 ${num}：${item.phrase}（存为 grids/${num}.png） ====================`,
            `图1是角色设定表。按图1的角色画一张 2×2 四宫格，作为一个循环动图的 4 个关键帧。`,
            `身份锁：四格是同一个角色，外形、配色、描边、比例和图1完全一致；【${anchor}】四格都要清楚可见。`,
            `版式锁：四格大小相等，严格 2×2 排列，格子之间没有分隔线、边框和编号。四格里角色的脚底在同一高度，身体在格子正中，大小一致。`,
            `帧顺序：左上，右上，左下，右下。`,
            `第1帧：【预备：${item.f1}】`,
            `第2帧：【爆发：${item.f2}】`,
            `第3帧：【余波：${item.f3}】`,
            `第4帧：【回落：${item.f4}】`,
            `文字锁：四格顶部都写「${item.phrase}」，粗圆体，黑字加白色粗描边，四格里文字的内容、位置、大小、字形完全相同。`,
            `背景：四格都是纯白色。`
        ].join('\n');
    }).join('\n\n');

    navigator.clipboard.writeText(blocks).then(() => {
        showEmojiNotice('✅ 已复制全套 16 张四宫格批量提示词清单！', 'success');
    });
}

function previewSampleGrid(slug) {
    EMOJI_ACTIVE_SAMPLE_SLUG = slug;
    const img = document.getElementById('emStep4GridPreview');
    if (img) {
        img.src = `/static/emoji_studio/samples/grid_${slug}.png?t=` + Date.now();
    }
}

// ============================================================================
// 第五步（对应PDF第七章）：全自动切图拼 GIF 引擎 (make_gif.py / make_gif_v2.py)
// ============================================================================
function handleEmojiGridFilesSelect(event) {
    const files = Array.from(event.target.files || []);
    if (!files.length) return;

    EMOJI_UPLOADED_GRIDS = [];
    const titleEl = document.getElementById('emUploadStatusTitle');
    if (titleEl) titleEl.innerText = `⏳ 正在读取 ${files.length} 张四宫格图片...`;

    let loaded = 0;
    files.slice(0, 16).forEach((file, idx) => {
        const reader = new FileReader();
        reader.onload = function(e) {
            const baseName = file.name.replace(/\.[^.]+$/, '') || `grid_${String(idx + 1).padStart(2, '0')}`;
            EMOJI_UPLOADED_GRIDS.push({
                name: baseName,
                image_data: e.target.result
            });
            loaded++;
            if (loaded === Math.min(files.length, 16)) {
                if (titleEl) titleEl.innerText = `✅ 已就绪 ${EMOJI_UPLOADED_GRIDS.length} 张四宫格图，点击下方按钮立即切帧拼 GIF！`;
                runEmojiMakeGif();
            }
        };
        reader.readAsDataURL(file);
    });
}

async function runEmojiMakeGif(sampleSlug = null) {
    const btn = document.getElementById('btnRunMakeGif');
    const size = parseInt(document.getElementById('emGifSize')?.value || '240', 10);
    const delay = parseInt(document.getElementById('emGifDelay')?.value || '120', 10);
    const loopMode = document.getElementById('emGifLoopMode')?.value || 'pingpong';
    const alignMode = document.getElementById('emGifAlignMode')?.value || 'v2';
    const transparentBg = Boolean(document.getElementById('emGifTransparentBg')?.checked);
    const dualSpeed = Boolean(document.getElementById('emGifDualSpeed')?.checked);

    if (btn) {
        btn.disabled = true;
        btn.innerText = '⏳ 正在切 2×2 四宫格并压缩至 500KB 内...';
    }

    try {
        const payload = {
            action: 'emoji_studio_make_gif',
            size: size,
            delay: delay,
            max_kb: 500,
            loop_mode: loopMode,
            square_crop: true,
            auto_align: alignMode === 'v2',
            transparent_bg: transparentBg,
            dual_speed: dualSpeed
        };

        if (sampleSlug) {
            EMOJI_ACTIVE_SAMPLE_SLUG = sampleSlug;
            payload.items = [{ name: sampleSlug, sample_slug: sampleSlug }];
        } else if (EMOJI_UPLOADED_GRIDS.length > 0) {
            payload.items = EMOJI_UPLOADED_GRIDS;
        }

        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const json = await res.json();
        if (json.success && json.data?.results?.length) {
            const results = json.data.results;
            if (sampleSlug && EMOJI_GALLERY_ITEMS.length > 0) {
                // 更新或插入单张结果并选中展示
                EMOJI_GALLERY_ITEMS = results.concat(EMOJI_GALLERY_ITEMS.filter(x => x.slug !== sampleSlug)).slice(0, 12);
            } else {
                EMOJI_GALLERY_ITEMS = results;
            }
            renderEmojiGifGallery();
            selectActiveGifItem(0);

            const logEl = document.getElementById('emMakeGifTerminalLog');
            if (logEl) {
                logEl.textContent = results.map(r => `gif/${r.title || r.slug}.gif  ${Math.round(r.kb)}KB  ${r.colors}色  ${r.flag}`).join('\n');
            }
            showEmojiNotice(`✅ 成功切出 ${results.length} 张动态 GIF（${transparentBg ? '真透明通道 · ' : ''}全部 ≤ 500KB 微信标准）！`, 'success');
        } else {
            showEmojiNotice('切帧失败：' + (json.error || '未知错误'), 'error');
        }
    } catch (e) {
        showEmojiNotice('请求异常：' + e.message, 'error');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerText = '🚀 一键切帧合成 240×240 动态 GIF（自动压进微信 500KB）';
        }
    }
}

function renderEmojiGifGallery() {
    const grid = document.getElementById('emGifGalleryGrid');
    if (!grid) return;

    const html = EMOJI_GALLERY_ITEMS.map((item, idx) => {
        const kbText = `${item.kb}KB · ${item.colors || 128}色`;
        return `<div onclick="selectActiveGifItem(${idx})" style="background:#1e293b; border-radius:8px; padding:8px; text-align:center; cursor:pointer; border:1px solid rgba(255,255,255,0.12);">
            <img src="${item.gif_url}?t=${Date.now()}" style="width:76px; height:76px; object-fit:contain; background:#ffffff; border-radius:6px; display:block; margin:0 auto;">
            <div style="font-size:11.5px; font-weight:700; color:#f8fafc; margin-top:6px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${item.title || item.slug}</div>
            <div style="font-size:10.5px; color:#34d399; margin-top:2px;">${kbText} · ${item.flag || 'OK'}</div>
        </div>`;
    }).join('');

    if (typeof window.safeSetHTML === 'function') {
        window.safeSetHTML(grid, html);
    } else {
        grid.innerHTML = html;
    }
}

function selectActiveGifItem(idx) {
    const item = EMOJI_GALLERY_ITEMS[idx];
    if (!item) return;

    const ts = Date.now();
    const titleEl = document.getElementById('emActiveGifTitle');
    const gifImg = document.getElementById('emLiveGifImg');
    const badgeEl = document.getElementById('emLiveGifBadge');
    const dlClean = document.getElementById('emDownloadCleanGifBtn');
    const dlWm = document.getElementById('emDownloadWatermarkGifBtn');

    if (titleEl) titleEl.innerText = `🎬 当前动图成品预览：${item.title || item.slug}`;
    if (gifImg) gifImg.src = `${item.gif_url}?t=${ts}`;
    if (badgeEl) badgeEl.innerText = `${item.size || 240}×${item.size || 240} · ${item.kb}KB · ${item.colors || 128}色 ${item.flag || 'OK'}`;
    if (dlClean) {
        dlClean.href = item.gif_url;
        dlClean.download = `${item.title || item.slug}.gif`;
    }
    if (dlWm) {
        dlWm.href = item.preview_gif_url || item.gif_url;
        dlWm.download = `预览水印_${item.title || item.slug}.gif`;
    }

    if (Array.isArray(item.frame_urls) && item.frame_urls.length === 4) {
        for (let i = 0; i < 4; i++) {
            const fImg = document.getElementById(`emFrameImg${i + 1}`);
            if (fImg) fImg.src = `${item.frame_urls[i]}?t=${ts}`;
        }
    }
}

function setEmojiPreviewBg(color) {
    const box = document.getElementById('emGifStageBox');
    if (box) box.style.background = color;
}

function toggleEmojiScriptModal() {
    const drawer = document.getElementById('emScriptDrawer');
    if (!drawer) return;
    drawer.style.display = drawer.style.display === 'none' ? 'block' : 'none';
}

// ============================================================================
// 第六步：提示词 5（AI 自动质检 5 项找茬）+ 提示词 6（单格精准修改 & 进阶）
// ============================================================================
function buildEmojiPrompt5() {
    const anchor = document.getElementById('emAnchorInput')?.value || '左耳缺角、工牌';
    const text = [
        `图1是角色设定表，图2是一张四宫格动图帧。请像玩找茬一样，逐格对照图1检查图2，只报告问题，不需要夸。`,
        ``,
        `检查五项：`,
        `1. 身份：配色、花纹、眼睛，以及辨识锚点【${anchor}】，有没有变化或消失`,
        `2. 位置：四格里角色的大小、脚底高度、左右位置是否一致，不一致会让动图抖`,
        `3. 文字：四格文字是否一字不差、位置是否一致，有没有错字`,
        `4. 版式：有没有分隔线、边框、编号或多余元素`,
        `5. 循环：第4格的姿态能不能自然接回第1格`,
        ``,
        `输出：格子位置（左上/右上/左下/右下） | 问题 | 处理方式（只修这一格 / 整张重抽）`,
        `最后一行给结论：通过 / 局部修 / 重抽`
    ].join('\n');
    const out = document.getElementById('emPrompt5Textarea');
    if (out) out.value = text;
}

async function runEmojiQaCheck(sampleSlug = null, silent = false) {
    const btn = document.getElementById('btnRunQaCheck');
    const anchor = document.getElementById('emAnchorInput')?.value || '左耳缺角、蓝绳空白工牌';
    const phrase = document.getElementById('emP4Phrase')?.value || '卧槽牛逼';

    if (btn) {
        btn.disabled = true;
        btn.innerText = '⏳ 正在逐格比对 5 项指标...';
    }

    try {
        const payload = {
            action: 'emoji_studio_qa_check',
            sample_slug: sampleSlug || EMOJI_ACTIVE_SAMPLE_SLUG || '01_wocaoniubi',
            phrase: phrase,
            anchor: anchor
        };
        if (!sampleSlug && EMOJI_UPLOADED_GRIDS.length > 0) {
            payload.image_data = EMOJI_UPLOADED_GRIDS[0].image_data;
        }

        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const json = await res.json();
        if (json.success && json.data) {
            const d = json.data;
            const badge = document.getElementById('emQaConclusionBadge');
            const summary = document.getElementById('emQaSummaryText');
            const tbody = document.getElementById('emQaTableBody');

            if (badge) {
                badge.innerText = `结论：${d.conclusion}`;
                badge.style.background = d.conclusion === '通过' ? '#065f46' : (d.conclusion === '局部修' ? '#92400e' : '#991b1b');
            }
            if (summary) summary.innerText = d.summary || '';

            if (tbody && Array.isArray(d.reports)) {
                const rows = d.reports.map(r => {
                    const color = r.status === '通过' ? '#34d399' : '#fbbf24';
                    return `<tr style="border-bottom:1px solid rgba(255,255,255,0.06);">
                        <td style="padding:6px; font-weight:700; color:#f8fafc;">${r.label}</td>
                        <td style="padding:6px; color:#cbd5e1;">${r.problem}</td>
                        <td style="padding:6px; text-align:right; font-weight:600; color:${color};">${r.action}</td>
                    </tr>`;
                }).join('');
                if (typeof window.safeSetHTML === 'function') {
                    window.safeSetHTML(tbody, rows, 'TBODY');
                } else {
                    tbody.innerHTML = rows;
                }
            }
            if (!silent) {
                showEmojiNotice(`✅ 四宫格 5 项自动找茬完成：${d.conclusion}`, 'success');
            }
        }
    } catch (e) {
        if (!silent) showEmojiNotice('质检异常：' + e.message, 'error');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerText = '🔎 立即执行四宫格 5 项质检';
        }
    }
}

function switchStep6Tab(tab) {
    const pCell = document.getElementById('emS6PanelCell');
    const pEcom = document.getElementById('emS6PanelEcom');
    const pStress = document.getElementById('emS6PanelStress');
    const bCell = document.getElementById('btnS6Cell');
    const bEcom = document.getElementById('btnS6Ecom');
    const bStress = document.getElementById('btnS6Stress');

    if (pCell) pCell.style.display = tab === 'cell' ? 'block' : 'none';
    if (pEcom) pEcom.style.display = tab === 'ecommerce' ? 'block' : 'none';
    if (pStress) pStress.style.display = tab === 'stress' ? 'block' : 'none';

    [bCell, bEcom, bStress].forEach(b => {
        if (b) {
            b.style.background = '#1e293b';
            b.style.color = '#cbd5e1';
        }
    });
    if (tab === 'cell' && bCell) { bCell.style.background = '#e11d48'; bCell.style.color = '#fff'; }
    if (tab === 'ecommerce' && bEcom) { bEcom.style.background = '#0284c7'; bEcom.style.color = '#fff'; }
    if (tab === 'stress' && bStress) { bStress.style.background = '#d97706'; bStress.style.color = '#fff'; }
}

function buildEmojiPrompt6() {
    const cell = document.getElementById('emP6TargetCell')?.value || '右下';
    const modDesc = document.getElementById('emP6ModifyDesc')?.value || '猫爪上方的金色硬币换成一小叠粉色钞票，猫的嘴角咧开、露出得意的笑';
    const allCells = ['左上', '右上', '左下', '右下'];
    const otherThree = allCells.filter(c => c !== cell).join('、');

    const text = [
        `以图1为准，只修改【${cell}】这一格，其他三格保持完全不变。`,
        ``,
        `修改：${cell}这一格里，【${modDesc}】。`,
        `保持：${cell}这一格里猫的身体姿势、大小、位置、蓝色挂绳和工牌、顶部文字都不变；${otherThree}三格的所有内容都不变；纯白背景不变。`
    ].join('\n');
    const out = document.getElementById('emPrompt6Textarea');
    if (out) out.value = text;
}

function buildEmojiEcomPrompt() {
    const item = document.getElementById('emEcomItem')?.value || '杯身颜色从【玫红色】改成【炫酷黑】';
    const keep = document.getElementById('emEcomKeep')?.value || '杯子的形状、Logo 的位置和样式、杯盖、材质质感、拍摄角度、光影和背景';
    const text = [
        `以图1的商品为准，只把${item}。`,
        `保持不变：${keep}。`
    ].join('\n');
    const out = document.getElementById('emEcomPromptTextarea');
    if (out) out.value = text;
}

function buildEmojiStressPrompt() {
    const expr = document.getElementById('emStressRoundSelect')?.value || '大笑：眯眼，嘴巴张大';
    const text = `以图1为准，只把猫的表情改成【${expr}】，其他一律不变：毛色、斑纹、眼睛颜色、脸型、耳朵、蓝绳工牌、坐姿、大小、位置、画风和纯白背景都和图1保持一致。`;
    const out = document.getElementById('emStressPromptTextarea');
    if (out) out.value = text;
}

// ============================================================================
// 第七步：两路搞钱（闲鱼话术 + 微信表情开放平台上架文案 + 桌面初始化 + ZIP打包）
// ============================================================================
function copyEmojiScriptText(stepNum) {
    const map = {
        1: "您好！欢迎定制专属动态表情包~ 请发2~4张宝贝不同角度的清晰照片（正面、侧面最好），再顺手发几句您平时最爱说的口头禅或常聊截图（隐私可打码），我会先为您定制多角度定妆设定表和16个专属秒回神梗！",
        2: "亲，这是为您定制的角色多角度定妆表（包含Q版粗描边和真实毛发质感两版），您看毛色花纹、眼神和脖子上的专属小工牌细节满意吗？确认定妆后我们立马开始制作16张四拍丝滑动态表情包！",
        3: "久等啦！您的全套16张240×240微信标准动态表情包（已全部压进500KB审核线内）+ 透明底静态头像已打包发您！保存在手机相册后直接点微信「添加单个表情」就能秒发啦，有问题随时找我微调，好用欢迎推荐给身边朋友呀~",
        4: "【手机微信添加专属动态表情包 3 步教程】\n1. 若在微信聊天窗直接收到我发的动图：长按动图 -> 点击「添加到表情」即可一秒入库！\n2. 若已保存到手机相册：打开任意微信聊天窗口 -> 点击右下角「😊表情」图标 -> 切换到第二个「❤️爱心收藏夹」 -> 点击左上角「➕号」 -> 滑到底部点「➕」从手机相册勾选这16张GIF动图即可！\n3. 全套动图已严格按微信官方 240×240 标准压制在 500KB 以内，秒添加不卡审！"
    };
    const txt = map[stepNum] || map[1];
    navigator.clipboard.writeText(txt).then(() => {
        showEmojiNotice(`✅ 已复制话术到剪贴板！`, 'success');
    });
}

async function generateEmojiListingCopy(silent = false) {
    try {
        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                action: 'emoji_studio_ai_generate',
                mode: 'wechat_copy',
                brand_name: '摸鱼金渐层打工喵'
            })
        });
        const json = await res.json();
        if (json.success && json.data) {
            const d = json.data;
            const out = document.getElementById('emListingCopyTextarea');
            if (out) {
                out.value = [
                    `【微信表情开放平台上架信息】`,
                    `▸ 表情名称（8字内）：${d.wechat_title}`,
                    `▸ 表情简介（80字内）：${d.wechat_intro}`,
                    `▸ 赞赏致谢语：${d.wechat_thanks}`,
                    ``,
                    `【闲鱼 ¥85/套 爆款商品标题与详情】`,
                    `▸ 标题：${d.xianyu_title}`,
                    `${d.xianyu_desc}`
                ].join('\n');
            }
            if (!silent) showEmojiNotice('✅ 已生成微信表情上架文案与闲鱼爆款商品详情！', 'success');
        }
    } catch (e) {
        console.warn(e);
    }
}

async function initEmojiDesktopWorkspace() {
    const banner = document.getElementById('emojiDesktopInitBanner');
    try {
        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                action: 'emoji_studio_init_documents_folder',
                folder_name: '我的表情包'
            })
        });
        const json = await res.json();
        if (json.success && json.data) {
            const d = json.data;
            const targetPath = d.documents_path || d.workspace_path || d.desktop_path;
            if (banner) {
                banner.style.display = 'block';
                banner.innerText = `✅ 已在您的文稿目录成功建好【${targetPath}】（含 grids/、gif/、static/、sheet.png、make_gif.py、make_gif_v2.py、make_gif_v3_transparent.py），并自动实测切出 4 张动图！`;
            }
            const logEl = document.getElementById('emMakeGifTerminalLog');
            if (logEl && d.run_log) {
                logEl.textContent = d.run_log;
            }
            showEmojiNotice(`✅ 已在文稿目录创建：${targetPath}`, 'success');
        } else {
            showEmojiNotice('创建失败：' + (json.error || '未知错误'), 'error');
        }
    } catch (e) {
        showEmojiNotice('请求异常：' + e.message, 'error');
    }
}

async function exportEmojiFullZip() {
    try {
        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'emoji_studio_export_zip' })
        });
        const json = await res.json();
        if (json.success && json.data?.zip_url) {
            const a = document.createElement('a');
            a.href = json.data.zip_url;
            a.download = json.data.zip_name || '我的表情包全套资产.zip';
            document.body.appendChild(a);
            a.click();
            a.remove();
            showEmojiNotice('✅ 全套表情包资产 + 开源切帧脚本 ZIP 已开始下载！', 'success');
        }
    } catch (e) {
        showEmojiNotice('打包异常：' + e.message, 'error');
    }
}

function resetEmojiStudioSamples() {
    EMOJI_UPLOADED_GRIDS = [];
    const titleEl = document.getElementById('emUploadStatusTitle');
    if (titleEl) titleEl.innerText = '点击选择或拖拽 1~16 张 2×2 四宫格图片至此';
    initEmojiCustomTab();
    showEmojiNotice('🔄 已恢复金渐层全套实测样片与 16 条导演分镜！', 'info');
}

// ============================================================================
// 新增升级模块 1：5 大高变现垂直人设一键切换
// ============================================================================
function applyEmojiNichePreset(presetId) {
    const p = EMOJI_NICHE_PRESETS.find(x => x.id === presetId);
    if (!p) return;

    const rEl = document.getElementById('emRoleFeatureInput');
    const aEl = document.getElementById('emAnchorInput');
    const cEl = document.getElementById('emChatContextInput');
    const nEl = document.getElementById('emInputAlbumName');
    const gEl = document.getElementById('emInputGuideWord');
    const originEl = document.getElementById('emRoleOriginMode');

    if (originEl) originEl.value = presetId === 'golden_cat' ? 'photo' : 'original';
    if (rEl) rEl.value = p.role_feature || '';
    if (aEl) aEl.value = p.anchor || '';
    if (cEl) cEl.value = p.chat_context || '';
    if (nEl) nEl.value = (p.brand_name || '麻酱猫') + '日常';
    if (gEl) gEl.value = p.appreciate_guide || '投喂小鱼干，帮喵续命！';

    buildEmojiPrompt1();
    buildEmojiPrompt2();
    buildEmojiPrompt3();
    buildEmojiPrompt4();
    buildEmojiPrompt5();
    triggerGpt26Build(false);
    selectGpt26StaticPower(EMOJI_ACTIVE_STATIC_POWER_ID);
    switchWechatCompanionPrompt(EMOJI_ACTIVE_COMPANION_MODE);
    validateWechatSubmissionRedlines();
    showEmojiNotice(`✅ 已切换垂直人设：【${p.name}】，全链路提示词已同步更新！`, 'success');
}

// ============================================================================
// 新增升级模块 2：GPT Image 2.6 十邪修武器库 & 预留 API 接口网关
// ============================================================================
function renderGpt26PlaysBar() {
    const bar = document.getElementById('emGpt26PlayButtonsBar');
    if (!bar || !EMOJI_GPT26_PLAYS.length) return;

    const html = EMOJI_GPT26_PLAYS.map(p => {
        const active = p.id === EMOJI_ACTIVE_PLAY_ID;
        const bg = active ? '#7e22ce' : '#0f172a';
        const border = active ? '#c084fc' : 'rgba(168,85,247,0.3)';
        return `<div onclick="selectGpt26Play(${p.id})" style="background:${bg}; border:1px solid ${border}; border-radius:7px; padding:7px 9px; cursor:pointer; transition:all 0.15s;">
            <div style="font-size:11.5px; font-weight:700; color:#f8fafc; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${p.title}</div>
            <div style="font-size:10.5px; color:#d8b4fe; margin-top:2px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${p.badge}</div>
        </div>`;
    }).join('');

    if (typeof window.safeSetHTML === 'function') {
        window.safeSetHTML(bar, html);
    } else {
        bar.innerHTML = html;
    }
}

function selectGpt26Play(playId) {
    EMOJI_ACTIVE_PLAY_ID = playId;
    renderGpt26PlaysBar();
    triggerGpt26Build(false);
}

async function triggerGpt26Build(callLive = false) {
    const roleDesc = document.getElementById('emRoleFeatureInput')?.value || '';
    const anchorDesc = document.getElementById('emAnchorInput')?.value || '';
    const phrase = document.getElementById('emP4Phrase')?.value || '卧槽牛逼';
    const charTag = document.getElementById('emGpt26CharTag')?.value || '@majiang_cat';
    const apiBase = document.getElementById('emGpt26BaseUrl')?.value || 'https://api.openai.com/v1';
    const apiKey = document.getElementById('emGpt26ApiKey')?.value || '';
    const model = document.getElementById('emGpt26Model')?.value || 'gpt-image-2.6';

    try {
        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                action: 'emoji_studio_gpt_image_26_generate',
                play_id: EMOJI_ACTIVE_PLAY_ID,
                role_desc: roleDesc,
                anchor_desc: anchorDesc,
                phrase: phrase,
                char_tag: charTag,
                api_base_url: apiBase,
                api_key: apiKey,
                model: model,
                call_live_api: callLive
            })
        });
        const json = await res.json();
        if (json.success && json.data) {
            const d = json.data;
            const pObj = d.play || {};
            const titleEl = document.getElementById('emGpt26ActivePlayTitle');
            const metaEl = document.getElementById('emGpt26ActivePlayMeta');
            const s1El = document.getElementById('emGpt26Step1Textarea');
            const s2El = document.getElementById('emGpt26Step2Textarea');
            const payEl = document.getElementById('emGpt26PayloadPreview');
            const badgeEl = document.getElementById('emGpt26ApiStatusBadge');

            if (titleEl && pObj.title) titleEl.innerText = `🎬 当前选中：${pObj.title}`;
            if (metaEl && pObj.ratio) metaEl.innerText = `${pObj.ratio} · ${pObj.fps_desc || ''} · 适用：${pObj.scene_use || ''}`;
            if (s1El) s1El.value = d.step1_prompt || '';
            if (s2El) s2El.value = d.step2_python_prompt || '';
            if (payEl && d.reserved_payload) {
                payEl.textContent = JSON.stringify(d.reserved_payload, null, 2);
            }
            if (badgeEl && d.api_message) {
                badgeEl.innerText = `🔌 ${d.api_message}`;
            }
            if (callLive) {
                showEmojiNotice(d.api_message || '已刷新 GPT Image 2.6 预留接口载荷！', 'info');
            }
        }
    } catch (e) {
        console.warn("[GPT 2.6 Builder]", e);
    }
}

async function saveGpt26ApiConfig() {
    const apiBase = document.getElementById('emGpt26BaseUrl')?.value || 'https://api.openai.com/v1';
    const apiKey = document.getElementById('emGpt26ApiKey')?.value || '';
    const model = document.getElementById('emGpt26Model')?.value || 'gpt-image-2.6';
    const charTag = document.getElementById('emGpt26CharTag')?.value || '@majiang_cat';

    try {
        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                action: 'emoji_studio_gpt_image_26_save_config',
                api_base_url: apiBase,
                api_key: apiKey,
                model: model,
                char_tag: charTag
            })
        });
        const json = await res.json();
        if (json.success) {
            showEmojiNotice('✅ 已保存 GPT Image 2.6 预留 API 接口配置！待官方开放 API 后即可零改码直连。', 'success');
            triggerGpt26Build(false);
        }
    } catch (e) {
        showEmojiNotice('保存失败：' + e.message, 'error');
    }
}

// ============================================================================
// 新增升级模块 3：微信表情商店投稿配套 5 件套一键生成
// ============================================================================
async function runEmojiMakeWechatKit(silent = false) {
    const btn = document.getElementById('btnRunWechatKit');
    const grid = document.getElementById('emWechatKitGrid');
    const brandName = document.getElementById('emInputAlbumName')?.value || '麻酱打工喵';

    if (btn) {
        btn.disabled = true;
        btn.innerText = '⏳ 正在抠除白底生成微信投稿 5 件套...';
    }
    try {
        const payload = {
            action: 'emoji_studio_make_wechat_kit',
            sample_slug: EMOJI_ACTIVE_SAMPLE_SLUG || '01_wocaoniubi',
            brand_name: brandName
        };
        if (EMOJI_UPLOADED_GRIDS.length > 0) {
            payload.image_data = EMOJI_UPLOADED_GRIDS[0].image_data;
        }
        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const json = await res.json();
        if (json.success && json.data?.specs && grid) {
            const ts = Date.now();
            const checkerBg = 'repeating-conic-gradient(#1e293b 0% 25%, #0f172a 0% 50%) 50% / 14px 14px';
            const html = json.data.specs.map(sp => {
                return `<div style="background:#1e293b; border-radius:8px; padding:8px; text-align:center; border:1px solid rgba(255,255,255,0.1);">
                    <div style="height:82px; display:flex; align-items:center; justify-content:center; background:${checkerBg}; border-radius:6px; padding:4px;">
                        <img src="${sp.url}?t=${ts}" style="max-height:74px; max-width:100%; object-fit:contain;">
                    </div>
                    <div style="font-size:11.5px; font-weight:700; color:#f8fafc; margin-top:6px;">${sp.name}</div>
                    <div style="font-size:10.5px; color:#94a3b8; margin-top:2px;">${sp.desc}</div>
                    <a href="${sp.url}" download="${sp.filename}" style="display:inline-block; margin-top:5px; font-size:11px; color:#fbbf24; text-decoration:none; font-weight:600;">⬇️ 下载 ${sp.filename}</a>
                </div>`;
            }).join('');
            if (typeof window.safeSetHTML === 'function') {
                window.safeSetHTML(grid, html);
            } else {
                grid.innerHTML = html;
            }
            if (!silent) {
                showEmojiNotice('✅ 已生成微信表情开放平台投稿配套 5 件套（240透明封面+50大头图标+750×400无字横幅+赞赏图）！', 'success');
            }
        }
    } catch (e) {
        if (!silent) showEmojiNotice('生成 5 件套异常：' + e.message, 'error');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerText = '🎁 一键生成微信投稿配套 5 件套';
        }
    }
}

// ============================================================================
// 新增升级模块 4：微信投稿字数红线实时校验器 & 7 种变现矩阵渲染
// ============================================================================
function validateWechatSubmissionRedlines() {
    const nameVal = (document.getElementById('emInputAlbumName')?.value || '').trim();
    const copyVal = (document.getElementById('emInputCopyright')?.value || '').trim();
    const guideVal = (document.getElementById('emInputGuideWord')?.value || '').trim();
    const introVal = (document.getElementById('emInputAlbumIntro')?.value || '').trim();

    const cName = document.getElementById('emCntAlbumName');
    const cCopy = document.getElementById('emCntCopyright');
    const cGuide = document.getElementById('emCntGuideWord');
    const cIntro = document.getElementById('emCntIntro');
    const badge = document.getElementById('emWechatRedlineOverallBadge');

    const okName = nameVal.length > 0 && nameVal.length <= 8;
    const okCopy = copyVal.length > 0 && copyVal.length <= 10;
    const okGuide = guideVal.length >= 5 && guideVal.length <= 15;
    const okIntro = introVal.length > 0 && introVal.length <= 80;

    if (cName) { cName.innerText = `${nameVal.length}/8 ${okName ? '✅' : '❌超限'}`; cName.style.color = okName ? '#34d399' : '#f87171'; }
    if (cCopy) { cCopy.innerText = `${copyVal.length}/10 ${okCopy ? '✅' : '❌超限'}`; cCopy.style.color = okCopy ? '#34d399' : '#f87171'; }
    if (cGuide) { cGuide.innerText = `${guideVal.length}字(需5~15) ${okGuide ? '✅' : '❌'}`; cGuide.style.color = okGuide ? '#34d399' : '#f87171'; }
    if (cIntro) { cIntro.innerText = `${introVal.length}/80 ${okIntro ? '✅' : '❌超限'}`; cIntro.style.color = okIntro ? '#34d399' : '#f87171'; }

    const allOk = okName && okCopy && okGuide && okIntro;
    if (badge) {
        badge.innerText = allOk ? '全部符合微信审核红线 ✅' : '存在字数超限项 ⚠️';
        badge.style.background = allOk ? '#065f46' : '#991b1b';
    }
}

function renderMonetization7Matrix() {
    const grid = document.getElementById('emMonetization7Grid');
    if (!grid || !EMOJI_MONETIZATION_7.length) return;

    const html = EMOJI_MONETIZATION_7.map(ch => {
        return `<div style="background:#1e293b; border-radius:8px; padding:10px 12px; border:1px solid rgba(255,255,255,0.08);">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:4px; margin-bottom:4px;">
                <span style="font-size:12px; font-weight:700; color:#fbbf24;">${ch.name}</span>
                <span style="font-size:10.5px; color:#c084fc;">${ch.stars}</span>
            </div>
            <div style="font-size:11px; color:#34d399; font-weight:600; margin-bottom:4px;">💰 收益：${ch.income}</div>
            <div style="font-size:11px; color:#cbd5e1; line-height:1.45;">${ch.core_rule}</div>
        </div>`;
    }).join('');

    if (typeof window.safeSetHTML === 'function') {
        window.safeSetHTML(grid, html);
    } else {
        grid.innerHTML = html;
    }
}

// ============================================================================
// 新增升级模块 5：微信 4 字高频联想含义词智能映射 & 一键导出清单（源自麻酱 & 杰哥教程）
// ============================================================================
const HIGH_FREQ_MEANING_DICT = {
    '卧槽牛逼': '厉害', '牛哇': '厉害', '太强了': '厉害',
    '过于炸裂': '震惊', '瞳孔地震': '震惊',
    '我人麻了': '心累', '已老实': '老实', '绷不住了': '哈哈哈',
    '手在抖': '紧张', '得令': '收到', '收到捏': '收到', '好的收到': '收到',
    '尊嘟假嘟': '真的吗', '暗中观察': '吃瓜',
    '大佬带带': '谢谢', '谢谢投喂': '谢谢', '爱你': '比心',
    '先溜为敬': '拜拜', '我先溜了': '拜拜', '退朝': '晚安', '早点睡': '晚安',
    '都听你的': '好的', '行吧': '好的',
    '带薪摸鱼': '摸鱼', '在忙': '忙呢',
    '这得加钱': '加钱', '我真不行': '不行', '达咩': '拒绝',
    '想啥呢': '无语', '就你有嘴': '闭嘴', '我不站队': '路过'
};

const FALLBACK_HIGH_FREQ_POOL = [
    '收到', '谢谢', '好的', '哈哈哈', '拜拜', '晚安', '厉害', '吃瓜',
    '摸鱼', '加油', '加钱', '不行', '无语', '心累', '震惊', '紧张',
    '比心', '安排', '来了', '冲呀', '早安', '抱抱', '赞同', '求放过'
];

function autoMapWechatMeaningWords() {
    const used = new Set();
    EMOJI_STORYBOARDS.forEach((item, idx) => {
        const phrase = (item.phrase || '').trim();
        let candidate = HIGH_FREQ_MEANING_DICT[phrase] || (item.meaning_word || '').trim() || phrase.slice(0, 4);
        if (candidate.length > 4) candidate = candidate.slice(0, 4);
        if (!candidate || used.has(candidate)) {
            const replacement = FALLBACK_HIGH_FREQ_POOL.find(w => !used.has(w)) || `表情${idx + 1}`;
            candidate = replacement.slice(0, 4);
        }
        used.add(candidate);
        item.meaning_word = candidate;
    });
    renderEmojiStoryboardTable();
    showEmojiNotice('✅ 已完成 16 条微信 4 字高频联想词智能映射与去重（输入法打字秒弹窗）！', 'success');
}

function copyWechatMeaningWordTable() {
    const lines = [
        '【微信表情开放平台 (sticker.weixin.qq.com) 上传含义词对照表】',
        '规则：每张必填 ≤4字、同套不可重复、使用高频输入触发词',
        '--------------------------------------------------------',
        ...EMOJI_STORYBOARDS.map((item, idx) => {
            const num = String(item.id || idx + 1).padStart(2, '0');
            return `${num}.gif  |  微信后台填含义词：【${item.meaning_word || '收到'}】  |  画面文案：「${item.phrase || ''}」 (${item.category || ''})`;
        })
    ];
    navigator.clipboard.writeText(lines.join('\n')).then(() => {
        showEmojiNotice('✅ 已复制 16 条微信后台上传含义词对照清单！', 'success');
    });
}

// ============================================================================
// 新增升级模块 6：GPT Image 2.6 三大静态王炸新能力 & 微信配套图专属提示词
// ============================================================================
function selectGpt26StaticPower(powerId) {
    EMOJI_ACTIVE_STATIC_POWER_ID = powerId || 'char_lock';
    const pObj = EMOJI_GPT26_POWERS.find(x => x.id === EMOJI_ACTIVE_STATIC_POWER_ID) || EMOJI_GPT26_POWERS[0];
    const out = document.getElementById('emGpt26StaticPowerTextarea');
    if (!out || !pObj) return;

    const role = document.getElementById('emRoleFeatureInput')?.value || '一只戴橘色护目镜的狸花猫麻酱，Q版粗黑描边';
    const anchor = document.getElementById('emAnchorInput')?.value || '额头戴橘色护目镜、胸前闪电白毛';
    const phrase = document.getElementById('emP4Phrase')?.value || '卧槽牛逼';
    const charTag = document.getElementById('emGpt26CharTag')?.value || '@majiang_cat';

    out.value = (pObj.prompt || '')
        .replace(/\{role\}/g, role)
        .replace(/\{anchor\}/g, anchor)
        .replace(/\{phrase\}/g, phrase)
        .replace(/\{char_tag\}/g, charTag);
}

function switchWechatCompanionPrompt(mode) {
    EMOJI_ACTIVE_COMPANION_MODE = mode || 'banner';
    const out = document.getElementById('emWechatCompanionPromptTextarea');
    if (!out) return;

    const role = document.getElementById('emRoleFeatureInput')?.value || '图1设定表里的Q版主角';
    const anchor = document.getElementById('emAnchorInput')?.value || '左耳缺角、脖挂蓝绳空白工牌';

    const map = {
        banner: `【微信详情页横幅 750×400 专用提示词（严禁文字！）】参考图1的角色（${role}，锚点：${anchor}清楚可见），画一张 750×400 横版温馨剧场插画：画面展现角色在办公桌/沙发旁3个不同可爱姿态的日常互动，柔和暖色背景。硬性红线：画面内严禁出现任何汉字、英文字母、标点、水印或边框！`,
        guide: `【微信赞赏引导图 300×300 专用提示词】参考图1的角色（${role}，锚点：${anchor}清楚可见），画一张 1:1 赞赏引导插画：角色身体前倾，睁大水汪汪的星星眼，双手捧着一个空的小碗（或伸出粉嫩肉垫讨要小鱼干/咖啡），表情乖巧期待，干净暖色圆盘背景，不要任何文字。`,
        thanks: `【微信赞赏致谢图 300×300 专用提示词】参考图1的角色（${role}，锚点：${anchor}清楚可见），画一张 1:1 赞赏致谢插画：角色怀里紧紧抱着一条发光的黄金小鱼干（或一大杯冰美式），幸福地眯起月牙眼欢呼雀跃，周围飘满红色小爱心与小星星，干净浅绿圆盘背景，不要任何文字。`,
        cover: `【微信 240×240 透明封面 & 50×50 正脸图标提示词】参考图1的角色（${role}，锚点：${anchor}清楚可见），画一张 1:1 比例的正脸居中半身特写（用于240×240封面与50×50聊天底栏图标），表情自信微笑，主体占画布85%，真透明通道背景（Alpha=0），严禁任何文字和地面阴影。`
    };
    out.value = map[EMOJI_ACTIVE_COMPANION_MODE] || map.banner;
}

// ============================================================================
// 新增升级模块 7：3大真实玩家对标模型 + 矩阵收益计算器 + 微信10项防驳回自检表
// ============================================================================
function renderMonetization3Benchmarks() {
    const box = document.getElementById('emMonetization3BenchmarksGrid');
    if (!box || !EMOJI_MONETIZATION_BENCHMARKS.length) return;

    const html = EMOJI_MONETIZATION_BENCHMARKS.map(b => {
        return `<div onclick="applyEmojiNichePreset('${b.persona}')" style="background:#0f172a; padding:9px 11px; border-radius:6px; border:1px solid rgba(56,189,248,0.25); cursor:pointer;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:4px;">
                <b style="font-size:12px; color:#f8fafc;">${b.title}</b>
                <span style="font-size:11px; color:#34d399; font-weight:700;">💰 ${b.monthly_income}</span>
            </div>
            <div style="font-size:11px; color:#cbd5e1; margin-top:4px; line-height:1.45;">${b.strategy} <span style="color:#38bdf8; font-weight:600;">[点击载入同款人设]</span></div>
        </div>`;
    }).join('');

    if (typeof window.safeSetHTML === 'function') {
        window.safeSetHTML(box, html);
    } else {
        box.innerHTML = html;
    }
}

function calcEmojiMonthlyRevenue() {
    const sets = Math.max(1, parseInt(document.getElementById('emCalcSets')?.value || '10', 10));
    const dlPerSet = Math.max(0, parseInt(document.getElementById('emCalcDownloads')?.value || '10000', 10));
    const xianyuOrders = Math.max(0, parseInt(document.getElementById('emCalcXianyuOrders')?.value || '15', 10));
    const socialIncome = Math.max(0, parseInt(document.getElementById('emCalcSocialIncome')?.value || '800', 10));

    // 教程5实测：微信表情平均赞赏率 2%~3%（取中位数 2.5%），单次打赏均值 ¥2（平台 0 抽成）
    const totalDownloads = sets * dlPerSet;
    const tipUsers = Math.round(totalDownloads * 0.025);
    const wechatPassiveIncome = Math.round(tipUsers * 2.0);
    const xianyuActiveIncome = xianyuOrders * 85;
    const totalMonthly = wechatPassiveIncome + xianyuActiveIncome + socialIncome;
    const totalYearly = totalMonthly * 12;

    const banner = document.getElementById('emCalcResultBanner');
    if (banner) {
        banner.innerHTML = [
            `<div>🟢 <b>微信赞赏睡后收入</b>（${sets}套 × ${(dlPerSet/1000).toFixed(1)}k下载 × 2.5%打赏率 ≈ ${tipUsers}人打赏）：<b style="color:#34d399;">¥${wechatPassiveIncome.toLocaleString()}/月</b>（官方0抽成）</div>`,
            `<div>🐟 <b>闲鱼定制主动收入</b>（${xianyuOrders}单 × ¥85）：<b style="color:#fbbf24;">¥${xianyuActiveIncome.toLocaleString()}/月</b> &nbsp;|&nbsp; 📱 <b>小红书合集/商单</b>：<b style="color:#f472b6;">¥${socialIncome.toLocaleString()}/月</b></div>`,
            `<div style="margin-top:4px; padding-top:4px; border-top:1px dashed rgba(255,255,255,0.15); font-size:13px;">🔥 <b>预计月度综合总收益：<span style="color:#fde047;">¥${totalMonthly.toLocaleString()} / 月</span></b>（年化复利管道约 <b>¥${totalYearly.toLocaleString()}/年</b>）</div>`
        ].join('');
    }
}

function renderWechat10Checklist() {
    const grid = document.getElementById('emWechat10ChecklistGrid');
    if (!grid || !EMOJI_WECHAT_CHECKLIST.length) return;

    const html = EMOJI_WECHAT_CHECKLIST.map(item => {
        return `<label style="background:#0f172a; padding:8px 10px; border-radius:6px; border:1px solid rgba(255,255,255,0.08); display:flex; align-items:flex-start; gap:8px; cursor:pointer;">
            <input type="checkbox" class="em-wechat-chk" checked onchange="updateWechatChecklistBadge()" style="margin-top:3px;">
            <div>
                <div style="font-size:12px; font-weight:700; color:#f8fafc;">#${item.id} ${item.title}</div>
                <div style="font-size:11px; color:#94a3b8; margin-top:2px; line-height:1.4;">${item.desc}</div>
            </div>
        </label>`;
    }).join('');

    if (typeof window.safeSetHTML === 'function') {
        window.safeSetHTML(grid, html);
    } else {
        grid.innerHTML = html;
    }
    updateWechatChecklistBadge();
}

function updateWechatChecklistBadge() {
    const chks = Array.from(document.querySelectorAll('.em-wechat-chk'));
    const badge = document.getElementById('emChecklistProgressBadge');
    if (!badge || !chks.length) return;
    const passed = chks.filter(c => c.checked).length;
    const total = chks.length;
    if (passed === total) {
        badge.innerText = `已核对 ${passed}/${total} 项 · 可安全提审 🎉`;
        badge.style.background = '#065f46';
    } else {
        badge.innerText = `已核对 ${passed}/${total} 项 · 尚有 ${total - passed} 项待确认 ⚠️`;
        badge.style.background = '#991b1b';
    }
}

function toggleAllWechatChecklist(checked = true) {
    document.querySelectorAll('.em-wechat-chk').forEach(c => { c.checked = checked; });
    updateWechatChecklistBadge();
}

// 挂载全局函数供内联事件调用
window.initEmojiCustomTab = initEmojiCustomTab;
window.scrollToEmojiSection = scrollToEmojiSection;
window.copyEmojiText = copyEmojiText;
window.switchEmojiSheetStyle = switchEmojiSheetStyle;
window.buildEmojiPrompt1 = buildEmojiPrompt1;
window.handleCustomSheetUpload = handleCustomSheetUpload;
window.buildEmojiPrompt2 = buildEmojiPrompt2;
window.buildEmojiPrompt3 = buildEmojiPrompt3;
window.filterEmojiStoryboards = filterEmojiStoryboards;
window.updateStoryboardMeaningWord = updateStoryboardMeaningWord;
window.selectStoryboardRow = selectStoryboardRow;
window.triggerEmojiAiTopics = triggerEmojiAiTopics;
window.switchPrompt4Mode = switchPrompt4Mode;
window.buildEmojiPrompt4 = buildEmojiPrompt4;
window.copyAll16GridPrompts = copyAll16GridPrompts;
window.previewSampleGrid = previewSampleGrid;
window.handleEmojiGridFilesSelect = handleEmojiGridFilesSelect;
window.runEmojiMakeGif = runEmojiMakeGif;
window.selectActiveGifItem = selectActiveGifItem;
window.setEmojiPreviewBg = setEmojiPreviewBg;
window.toggleEmojiScriptModal = toggleEmojiScriptModal;
window.buildEmojiPrompt5 = buildEmojiPrompt5;
window.runEmojiQaCheck = runEmojiQaCheck;
window.switchStep6Tab = switchStep6Tab;
window.buildEmojiPrompt6 = buildEmojiPrompt6;
window.buildEmojiEcomPrompt = buildEmojiEcomPrompt;
window.buildEmojiStressPrompt = buildEmojiStressPrompt;
window.copyEmojiScriptText = copyEmojiScriptText;
window.generateEmojiListingCopy = generateEmojiListingCopy;
window.initEmojiDesktopWorkspace = initEmojiDesktopWorkspace;
window.exportEmojiFullZip = exportEmojiFullZip;
window.resetEmojiStudioSamples = resetEmojiStudioSamples;
window.applyEmojiNichePreset = applyEmojiNichePreset;
window.selectGpt26Play = selectGpt26Play;
window.triggerGpt26Build = triggerGpt26Build;
window.saveGpt26ApiConfig = saveGpt26ApiConfig;
window.runEmojiMakeWechatKit = runEmojiMakeWechatKit;
window.validateWechatSubmissionRedlines = validateWechatSubmissionRedlines;
window.autoMapWechatMeaningWords = autoMapWechatMeaningWords;
window.copyWechatMeaningWordTable = copyWechatMeaningWordTable;
window.selectGpt26StaticPower = selectGpt26StaticPower;
window.switchWechatCompanionPrompt = switchWechatCompanionPrompt;
window.calcEmojiMonthlyRevenue = calcEmojiMonthlyRevenue;
window.updateWechatChecklistBadge = updateWechatChecklistBadge;
window.toggleAllWechatChecklist = toggleAllWechatChecklist;
