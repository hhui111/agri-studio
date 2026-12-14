/* Topic & Script Tab Logic */

async function refreshTopics() {
    const btn = document.getElementById('btnRefreshTopics');
    const list = document.getElementById('topicList');
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 正在抓取热点...');
    
    safeSetHTML(list, '<div style="text-align:center; padding:30px; color:var(--accent)"><span class="spinner"></span> 正在连接全网搜索热点...</div>');
    document.getElementById('topicScriptArea').style.display = 'none';
    document.getElementById('topicLoading').style.display = 'none';
    
    try {
        const res = await api('get_trending_topics');
        if (res.success) {
            safeSetHTML(list, res.topics.map(t => `
                <div class="result-box" style="cursor:pointer; transition:all 0.2s; border-left:4px solid var(--accent); display:flex; justify-content:space-between; align-items:center" onclick="selectTopic('${t.title.replace(/'/g, "\\'")}')" onmouseover="this.style.borderColor='var(--accent)'" onmouseout="this.style.borderColor='var(--border)'">
                    <div style="flex:1">
                        <div style="font-weight:600; font-size:16px; margin-bottom:6px; color:var(--accent)">${escapeHtml(t.title)}</div>
                        <div style="font-size:13px; color:var(--dim)">背景：${escapeHtml(t.background)}</div>
                        <div style="margin-top:8px; display:flex; gap:6px">
                            ${t.keywords.map(k => `<span style="background:var(--card); padding:2px 8px; border-radius:4px; font-size:11px; color:var(--accent2)">#${k}</span>`).join('')}
                        </div>
                    </div>
                    <button class="btn btn-secondary" onclick="copyTopicHashtags(this, ${JSON.stringify(t.keywords).replace(/"/g, '&quot;')}, event)" style="padding:6px 12px; font-size:12px; margin-left:15px; flex-shrink:0">📋 复制话题</button>
                </div>
            `).join(''));
        }
    } catch (e) {
        showToast('获取选题失败，请检查网络', 'error')
    }

    btn.disabled = false
    safeSetHTML(btn, '🔄 刷新热点')
}

async function selectTopic(title) {
    document.getElementById('topic-step-2').classList.remove('locked')
    document.getElementById('topic-step-2').classList.add('active')
    document.getElementById('topicList').parentElement.parentElement.classList.remove('active')
    document.getElementById('topicList').parentElement.parentElement.classList.add('done')

    document.getElementById('topicScriptArea').style.display = 'none'
    document.getElementById('topicLoading').style.display = 'block'

    window.scrollTo({ top: document.getElementById('topic-step-2').offsetTop - 20, behavior: 'smooth' })

    try {
        const res = await api('generate_topic_script', {title: title})
        if (res.success) {
            const data = res.data
            document.getElementById('topicHook').value = data.hook
            document.getElementById('topicContent').value = data.content
            document.getElementById('topicEnding').value = data.ending

            // Sources
            safeSetHTML(document.getElementById('sourceList'), data.sources.map(s => `
                <a href="${escapeHtml(s.url)}" target="_blank" class="btn btn-secondary" style="padding:4px 12px; font-size:11px; border-color:var(--accent2); color:var(--accent2)">
                    🌐 ${s.name}
                </a>
            `).join(''))

            // Video Prompts
            const promptsBox = document.getElementById('topicVideoPrompts')
            promptsBox.replaceChildren()
            (data.video_prompts || []).forEach((p, i) => {
                const row = document.createElement('div')
                row.dataset.prompt = p
                row.style.cssText = 'display:flex; gap:10px; align-items:flex-start; margin-bottom:10px; padding:10px; background:rgba(255,255,255,0.03); border-radius:8px; border:1px solid rgba(255,255,255,0.05)'
                const text = document.createElement('div')
                text.style.cssText = 'flex:1; font-size:12px; line-height:1.6'
                const bold = document.createElement('b')
                bold.style.color = 'var(--accent2)'
                bold.textContent = `场景 ${i+1}: `
                text.appendChild(bold)
                text.appendChild(document.createTextNode(p))
                const btn = document.createElement('button')
                btn.className = 'btn btn-secondary'
                btn.style.cssText = 'padding:4px 12px; font-size:11px; white-space:nowrap; border-radius:6px'
                btn.textContent = '📋 复制'
                btn.addEventListener('click', () => copySingleTopicPrompt(btn, p))
                row.append(text, btn)
                promptsBox.appendChild(row)
            })

            // Cover Prompt
            document.getElementById('topicCoverPrompt').innerText = data.cover_prompt

            document.getElementById('topicLoading').style.display = 'none'
            document.getElementById('topicScriptArea').style.display = 'block'
        } else {
            showToast(res.error || '生成文案失败', 'error')
            resetTopicWorkflow()
        }
    } catch (e) {
        showToast('系统错误：' + e.message, 'error')
        resetTopicWorkflow()
    }
}

function copyFullScript() {
    const h = document.getElementById('topicHook').value
    const c = document.getElementById('topicContent').value
    const e = document.getElementById('topicEnding').value
    const text = `【开头勾子】\n${h}\n\n【核心内容】\n${c}\n\n【结尾引导】\n${e}`
    copyText(text)
    showToast('全篇脚本已复制到剪贴板')
}

function copyTopicCover() {
    const text = document.getElementById('topicCoverPrompt').innerText
    const suffix = '，尺寸比例为9:16'
    copyText(text + suffix)
    showToast('封面提示词已复制（已包含 9:16 比例）')
}

function copySingleTopicPrompt(btn, text) {
    const suffix = '，尺寸比例为9:16'
    copyText(text + suffix, btn)
    const oldText = btn.innerHTML
    safeSetHTML(btn, '✅ 已复制')
    btn.style.borderColor = 'var(--accent)'
    btn.style.color = 'var(--accent)'
    setTimeout(() => {
        safeSetHTML(btn, oldText)
        btn.style.borderColor = ''
        btn.style.color = ''
    }, 2000)
}

function copyTopicHashtags(btn, keywords, event) {
    if (event) event.stopPropagation()
    const hashtags = keywords.map(k => `#${k}`).join(' ')
    copyText(hashtags, btn)
    const oldText = btn.innerHTML
    safeSetHTML(btn, '✅ 已复制话题')
    btn.style.borderColor = 'var(--accent)'
    btn.style.color = 'var(--accent)'
    setTimeout(() => {
        safeSetHTML(btn, oldText)
        btn.style.borderColor = ''
        btn.style.color = ''
    }, 2000)
}

function generateFromCustomUrl() {
    const urlInput = document.getElementById('customTopicUrl')
    const url = urlInput.value.trim()
    if (!url) {
        showToast('请输入或粘贴一个网页链接！', 'error')
        return
    }
    if (!url.startsWith('http://') && !url.startsWith('https://')) {
        showToast('链接格式不正确，必须以 http:// 或 https:// 开头！', 'error')
        return
    }
    selectTopic(url)
}

function resetTopicWorkflow() {
    document.getElementById('topic-step-2').classList.add('locked')
    document.getElementById('topic-step-1').classList.add('active')
    document.getElementById('topicScriptArea').style.display = 'none'
    const urlInput = document.getElementById('customTopicUrl')
    if (urlInput) urlInput.value = ''
    refreshTopics()
}

// Init
function initTopicTab() {
    const list = document.getElementById('topicList')
    if (list && !list.dataset.ready) {
        list.dataset.ready = '1'
        safeSetHTML(list, '<div style="text-align:center; padding:30px; color:var(--dim)">点击刷新获取最新热点...</div>')
    }
}