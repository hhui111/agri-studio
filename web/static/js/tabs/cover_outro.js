/* Cover & Outro Tab Logic */

function togglePreview(type) {
    const btnCover = document.getElementById('btnShowCoverPreview');
    const btnEnding = document.getElementById('btnShowEndingPreview');
    const coverMock = document.getElementById('coverMockup');
    const endingMock = document.getElementById('endingMockup');
    const coverConfigPanel = document.getElementById('coverConfigPanel');
    const endingConfigPanel = document.getElementById('endingConfigPanel');
    
    // Action bar buttons and safe guides
    const btnActionCover = document.getElementById('btnActionPreviewCover');
    const btnActionEnding = document.getElementById('btnActionPreviewEnding');
    const lblCoverSafeGuide = document.getElementById('lblCoverSafeGuide');
    const lblEndingSafeGuide = document.getElementById('lblEndingSafeGuide');
    const safeGuideHint = document.getElementById('coverOutroSafeGuideHint');
    
    if (type === 'cover') {
        btnCover.classList.add('active');
        btnEnding.classList.remove('active');

        coverMock.style.zIndex = '10';
        endingMock.style.zIndex = '1';
        coverMock.style.opacity = '1';
        coverMock.style.pointerEvents = 'auto';
        
        setTimeout(() => {
            if (btnCover.classList.contains('active')) {
                endingMock.style.opacity = '0';
                endingMock.style.pointerEvents = 'none';
            }
        }, 300);

        if (coverConfigPanel) {
            coverConfigPanel.style.display = 'block';
            coverConfigPanel.style.animation = 'fadeInSlide 0.25s ease forwards';
        }
        if (endingConfigPanel) endingConfigPanel.style.display = 'none';
        
        if (btnActionCover) {
            const currentCoverType = document.getElementById('coverType')?.value;
            btnActionCover.style.display = (currentCoverType === 'none') ? 'none' : '';
        }
        if (btnActionEnding) btnActionEnding.style.display = 'none';
        if (lblCoverSafeGuide) lblCoverSafeGuide.style.display = '';
        if (lblEndingSafeGuide) lblEndingSafeGuide.style.display = 'none';
        if (safeGuideHint) {
            safeGuideHint.innerHTML = '✅ <b>封面</b>已遵守<b>抖音+视频号双平台安全区</b>（顶部 280px 禁区 · 底部 400/320px 禁区）。';
        }
    } else {
        btnCover.classList.remove('active');
        btnEnding.classList.add('active');

        endingMock.style.zIndex = '10';
        coverMock.style.zIndex = '1';
        endingMock.style.opacity = '1';
        endingMock.style.pointerEvents = 'auto';

        setTimeout(() => {
            if (btnEnding.classList.contains('active')) {
                coverMock.style.opacity = '0';
                coverMock.style.pointerEvents = 'none';
            }
        }, 300);

        if (coverConfigPanel) coverConfigPanel.style.display = 'none';
        if (endingConfigPanel) {
            endingConfigPanel.style.display = 'block';
            endingConfigPanel.style.animation = 'fadeInSlide 0.25s ease forwards';
        }

        if (btnActionCover) btnActionCover.style.display = 'none';
        if (btnActionEnding) {
            const currentEndingType = document.getElementById('endingType')?.value;
            btnActionEnding.style.display = (currentEndingType === 'none' || currentEndingType === 'static') ? 'none' : '';
        }
        if (lblCoverSafeGuide) lblCoverSafeGuide.style.display = 'none';
        if (lblEndingSafeGuide) lblEndingSafeGuide.style.display = '';
        if (safeGuideHint) {
            safeGuideHint.innerHTML = '✅ <b>片尾</b>已遵守<b>抖音+视频号双平台安全区</b>（顶部 280px 禁区 · 底部 520px 禁区 · 左右 UI 栏避让）。所有元素在中心可视区。';
        }
        setTimeout(() => {
            ensureEndingRemotionAwake();
        }, 80);
    }
}

let endingRemotionAwakeBusy = false;

async function ensureEndingRemotionAwake(forceReload = false) {
    const et = currentEndingType();
    if (et === 'static' || et === 'none' || endingRemotionAwakeBusy) return;
    const video = document.getElementById('videoEndingRemotion');
    const img = document.getElementById('imgEndingPreview');
    if (img) {
        img.style.opacity = '0';
        setTimeout(() => { if (img.style.opacity === '0') img.style.display = 'none'; }, 300);
    }
    if (!video) return;

    const endingVideoSrcMap = {
        remotion: '/static/previews/ending_remotion.mp4',
        policy: '/static/previews/ending_policy.mp4',
        technique: '/static/previews/ending_technique.mp4',
        market: '/static/previews/ending_market.mp4',
        experience: '/static/previews/ending_experience.mp4',
    };
    const targetSrc = endingVideoSrcMap[et];
    if (targetSrc) {
        const cur = video.getAttribute('src') || video.currentSrc || '';
        const curClean = cur.split('?')[0];
        if (forceReload || !curClean.endsWith(targetSrc)) {
            video.src = targetSrc + '?t=' + Date.now();
            try { video.load?.(); } catch (_) {}
        }
        video.style.opacity = '1';
        video.muted = true;
        try {
            if (video.readyState === 0) video.load?.();
            if (!Number.isFinite(video.currentTime) || video.currentTime <= 0.01) {
                video.currentTime = 0.04;
            }
        } catch (_) {}
        try { await video.play(); } catch (_) {}
        return;
    }

    endingRemotionAwakeBusy = true;
    try {
        const res = await api('preview_ending_video', { ending_type: et });
        if (res && res.success && res.video_url) {
            await setRemotionPreviewVideo('videoEndingRemotion', 'imgEndingPreview', res.video_url);
        }
    } catch (_) {
    } finally {
        endingRemotionAwakeBusy = false;
    }
}

async function setRemotionPreviewVideo(videoId, imageId, videoUrl) {
    const video = document.getElementById(videoId);
    const img = document.getElementById(imageId);
    if (!video || !videoUrl) return false;
    if (img) {
        img.style.opacity = '0';
        img.style.display = 'none';
    }
    try { video.pause?.(); } catch (_) {}
    const url = videoUrl + (videoUrl.includes('?') ? '&' : '?') + 't=' + Date.now();
    video.style.opacity = '0';
    video.style.pointerEvents = 'none';
    video.muted = true;
    try { video.currentTime = 0; } catch (_) {}
    video.src = url;
    try { video.load?.(); } catch (_) {}
    await new Promise(resolve => {
        let done = false;
        const finish = () => {
            if (done) return;
            done = true;
            video.onloadeddata = null;
            video.oncanplay = null;
            video.onerror = null;
            resolve();
        };
        video.onloadeddata = finish;
        video.oncanplay = finish;
        video.onerror = finish;
        setTimeout(finish, 1800);
    });
    try { video.currentTime = 0; } catch (_) {}
    video.style.opacity = '1';
    video.style.pointerEvents = 'auto';
    try { await video.play(); } catch (_) {}
    return true;
}

function currentEndingType() {
    return document.getElementById('endingType')?.value || 'remotion';
}

function currentCoverType() {
    return document.getElementById('coverType')?.value || 'poster';
}

function hexToRgb(hex) {
    const result = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(hex);
    return result ? {
        r: parseInt(result[1], 16),
        g: parseInt(result[2], 16),
        b: parseInt(result[3], 16)
    } : null;
}

function getPreviewImageUrl(path) {
    if (!path) return '';
    const trimmed = path.trim();
    if (trimmed.startsWith('http://') || trimmed.startsWith('https://') || trimmed.startsWith('/static/') || trimmed.startsWith('/branding/')) {
        return trimmed;
    }
    if (trimmed.startsWith('/tmp/')) {
        return '';
    }
    // 项目内 assets/branding/xxx → /branding/xxx (Flask serve_branding)
    const brandingMatch = trimmed.match(/\/assets\/branding\/([^/]+)$/);
    if (brandingMatch) {
        return '/branding/' + encodeURIComponent(brandingMatch[1]);
    }
    if (trimmed.startsWith('/') || /^[a-zA-Z]:/.test(trimmed)) {
        return '';
    }
    return trimmed;
}

function setPreviewFallbackHint(targetId, message, show = true) {
    const target = document.getElementById(targetId);
    if (!target) return;
    let hint = target.querySelector('.preview-fallback-hint');
    if (!hint) {
        hint = document.createElement('div');
        hint.className = 'preview-fallback-hint';
        hint.style.cssText = 'position:absolute;left:10px;right:10px;bottom:10px;z-index:8;padding:6px 8px;border-radius:8px;background:rgba(251,191,36,0.88);color:#111827;font-size:11px;line-height:1.35;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,0.35);pointer-events:none';
        target.appendChild(hint);
    }
    hint.textContent = message;
    hint.style.display = show ? 'block' : 'none';
}

function wirePreviewImageFallback(img, fallbackTargetId, message, onFallback) {
    if (!img) return;
    img.onload = () => {
        setPreviewFallbackHint(fallbackTargetId, '', false);
        if (typeof onFallback === 'function') onFallback(false);
    };
    img.onerror = () => {
        img.removeAttribute('src');
        img.style.display = 'none';
        img.style.opacity = '0';
        setPreviewFallbackHint(fallbackTargetId, message, true);
        if (typeof onFallback === 'function') onFallback(true);
    };
}

function _getPreviewFallback() {
    let fixedTitle = '';
    let subtitle = '';
    let numberText = '';
    let videoTitle = '';
    let mainTitle = '';
    try {
        if (typeof window.FAST_MIX_ROWS !== 'undefined' && window.FAST_MIX_ROWS.length > 0) {
            const row = window.FAST_MIX_ROWS[0];
            const rowTitle = String(row?.title || '').trim();
            const rowCopy = String(row?.copywriting || '').trim();
            const rowTopic = String(row?.topic || '').trim();
            const fullText = (rowTitle + ' ' + rowCopy + ' ' + rowTopic).toLowerCase();

            // 1. 编号提取
            const rowNum = row?.cover_number || row?.raw?.cover_number || row?.raw?.resource_id || '';
            if (rowNum) {
                numberText = String(rowNum).startsWith('编号：') ? rowNum : `编号：${rowNum}`;
            }

            // 2. 规模、地类与动作提取（招商海报固定大字）
            const scaleMatch = (rowTitle + ' ' + rowCopy).match(/(\d+多?亩|\d+多?平米?|百亩|千亩)/);
            const resMatch = (rowTitle + ' ' + rowCopy).match(/(土地|耕地|水田|果园|苗圃|鱼塘|大棚|厂房|冷库|林地|荒山|基地|农庄|农场)/);
            const actMatch = (rowTitle + ' ' + rowCopy).match(/(出租|转让|招租|流转|转包|承包|转租|招商)/);

            if (scaleMatch && (resMatch || actMatch)) {
                fixedTitle = `${scaleMatch[1]}${resMatch ? resMatch[1] : '土地'}${actMatch ? actMatch[1] : '出租'}`;
            } else if (rowTitle) {
                const cleanShort = rowTitle.replace(/[【】\[\]（）()!！?？#＃\s]+/g, '').substring(0, 14);
                if (cleanShort) fixedTitle = cleanShort;
            }

            // 3. 地点 / 城市提取
            const locMatch = fullText.match(/(成都|青白江|双流|郫都|新都|金堂|简阳|眉山|仁寿|德阳|广汉|绵阳|乐山|宜宾|南充|自贡|达州|内江|遂宁|雅安|泸州|巴中|资阳)/);
            if (locMatch) {
                const city = locMatch[1];
                const distMatch = fullText.match(/(青白江|双流|郫都|新都|金堂|简阳|仁寿|广汉|蒲江|大邑|崇州|彭州|都江堰|温江|龙泉驿)/);
                if (distMatch && distMatch[1] !== city) {
                    subtitle = `${city} · ${distMatch[1]}`;
                } else {
                    subtitle = `${city} · 优质地源`;
                }
            } else {
                subtitle = '现场实勘 · 随时交地';
            }

            // 4. 钩子 / 视频标题
            if (rowTitle) {
                videoTitle = rowTitle.replace(/[【】\[\]（）()#＃]+/g, ' ').trim().substring(0, 14);
            } else {
                videoTitle = '真实地源 · 手续齐全';
            }

            mainTitle = rowTitle || '农田建设补贴新政·细则详解';

            // 也支持 resourceProfiles 补充编号
            const rowId = row?.raw?.resource_id;
            if (rowId && Array.isArray(window._resourceProfiles)) {
                const profile = window._resourceProfiles.find(p => p.ylh_id === rowId || p.id === rowId);
                if (profile && !numberText) {
                    numberText = `编号：${profile.ylh_id}`;
                }
            }
        }
    } catch (e) { console.warn('Preview fallback failed:', e); }
    return { fixedTitle, subtitle, numberText, videoTitle, mainTitle };
}

function updateLiveMockup() {
    if (typeof updateSubtitlePreview === 'function') {
        try { updateSubtitlePreview(); } catch (e) {}
    }
    const fallback = _getPreviewFallback();
    const coverType = document.getElementById('coverType')?.value || 'poster';
    
    // 动态提取默认值优先使用当前混剪列表中的第一条视频真实信息
    let defFixedTitle = fallback.fixedTitle || '25亩水田出租';
    let defTitle = fallback.mainTitle || fallback.videoTitle || '预览标题样例';
    let defSubtitle = fallback.subtitle || '现场实勘 · 随时交地';
    if (coverType === 'technique') {
        defFixedTitle = '—— 农技实操指南 ——';
        defSubtitle = '对症下药 · 科学管护';
    } else if (coverType === 'market') {
        defFixedTitle = '—— 市场行情快报 ——';
        defSubtitle = '紧盯产地 · 理性出货';
    } else if (coverType === 'experience') {
        defFixedTitle = '—— 农业创业避坑 ——';
        defSubtitle = '账没算透 · 别掏老本';
    } else if (coverType === 'policy') {
        defFixedTitle = '—— 政策权威解读 ——';
        defSubtitle = '依规申报 · 专款专用';
    }

    const badge = document.getElementById('coverBadge')?.value.trim() || '芋灵辉农业信息';
    const fixedTitle = document.getElementById('coverFixedTitle')?.value.trim() || defFixedTitle;
    const numberText = document.getElementById('coverNumberText')?.value.trim() || fallback.numberText || '';
    const title = document.getElementById('coverTitle')?.value.trim() || defTitle;
    const subtitle = document.getElementById('coverSubtitle')?.value.trim() || defSubtitle;
    
    // 【辉哥体验升级】如果输入框是空的，把底层的智能动态推断结果设为 placeholder 显示给用户看，明示动态按内容渲染
    if (document.getElementById('coverFixedTitle')) {
        document.getElementById('coverFixedTitle').placeholder = fallback.fixedTitle ? `(动态提取) ${fallback.fixedTitle}` : "（留空则根据每条视频标题/文案自动动态生成）";
    }
    if (document.getElementById('coverSubtitle')) {
        document.getElementById('coverSubtitle').placeholder = fallback.subtitle ? `(动态提取) ${fallback.subtitle}` : "（留空则根据每条视频地点/文案自动动态生成）";
    }
    if (document.getElementById('coverNumberText')) {
        document.getElementById('coverNumberText').placeholder = fallback.numberText ? `(动态提取) ${fallback.numberText}` : "编号文字（留空按系统规范自动编号）";
    }
    
    const endingTitle = document.getElementById('endingTitle')?.value.trim() || '芋灵辉 · 懂地更懂你';
    const endingSubtitle = document.getElementById('endingSubtitle')?.value.trim() || '科学种植 · 科技兴农';
    const endingGuide = document.getElementById('endingGuide')?.value.trim() || '✦ 点赞 · 收藏 · 关注 ✦';
    
    if (document.getElementById('mockCoverBadge')) document.getElementById('mockCoverBadge').innerText = badge;
    const mockFixedTitle = document.getElementById('mockCoverFixedTitle');
    const mockNumber = document.getElementById('mockCoverNumber');
    if (mockFixedTitle) {
        mockFixedTitle.innerText = fixedTitle;
        mockFixedTitle.style.display = fixedTitle ? 'block' : 'none';
    }
    if (mockNumber) {
        mockNumber.innerText = numberText;
        mockNumber.style.display = numberText ? 'block' : 'none';
    }
    if (document.getElementById('mockCoverTitle')) document.getElementById('mockCoverTitle').innerText = title;
    if (document.getElementById('mockCoverSubtitle')) document.getElementById('mockCoverSubtitle').innerText = subtitle;
    
    if (document.getElementById('mockEndingTitle')) document.getElementById('mockEndingTitle').innerText = endingTitle;
    if (document.getElementById('mockEndingSubtitle')) document.getElementById('mockEndingSubtitle').innerText = endingSubtitle;
    document.getElementById('mockEndingGuide').innerText = endingGuide;

    // Render Logos
    const coverLogo = document.getElementById('coverLogoPath')?.value.trim();
    const endingLogo = document.getElementById('endingLogoPath')?.value.trim() || coverLogo;
    
    const mockCoverLogoContainer = document.getElementById('mockCoverLogoContainer');
    const mockCoverLogo = document.getElementById('mockCoverLogo');
    if (mockCoverLogoContainer && mockCoverLogo) {
        if (coverLogo) {
            mockCoverLogo.style.display = 'block';
            mockCoverLogoContainer.style.display = 'flex';
            wirePreviewImageFallback(mockCoverLogo, 'mockCoverLogoContainer', 'Logo 加载失败，已隐藏并使用无 Logo 预览', (failed) => {
                if (failed) mockCoverLogoContainer.style.display = 'none';
            });
            mockCoverLogo.src = getPreviewImageUrl(coverLogo);
        } else {
            mockCoverLogoContainer.style.display = 'none';
            setPreviewFallbackHint('mockCoverLogoContainer', '', false);
        }
    }
    
    const mockEndingLogoDefault = document.getElementById('mockEndingLogoDefault');
    const mockEndingLogoImg = document.getElementById('mockEndingLogoImg');
    if (mockEndingLogoDefault && mockEndingLogoImg) {
        if (endingLogo) {
            mockEndingLogoImg.style.display = 'block';
            mockEndingLogoDefault.style.display = 'none';
            wirePreviewImageFallback(mockEndingLogoImg, 'mockEndingLogoRing', '片尾 Logo/二维码加载失败，已回退到默认麦穗图标', (failed) => {
                if (failed) {
                    mockEndingLogoImg.style.display = 'none';
                    mockEndingLogoDefault.style.display = 'inline';
                }
            });
            mockEndingLogoImg.src = getPreviewImageUrl(endingLogo);
        } else {
            mockEndingLogoImg.style.display = 'none';
            mockEndingLogoDefault.style.display = 'inline';
            setPreviewFallbackHint('mockEndingLogoRing', '', false);
        }
    }

    // Apply Live Mockup Styles
    const cBadgeColor = document.getElementById('coverBadgeColor')?.value || '#ffffff';
    const cBadgeBg = document.getElementById('coverBadgeBg')?.value || '#22c55e';
    const cBadgeSize = document.getElementById('coverBadgeSize')?.value || '28';
    const cTitleColor = document.getElementById('coverTitleColor')?.value || '#ffffff';
    const cFixedTitleColor = document.getElementById('coverFixedTitleColor')?.value || '#ffffff';
    const cTitleSize = document.getElementById('coverTitleSize')?.value || '60';
    const cTitleY = parseInt(document.getElementById('coverTitleY')?.value) || 930;
    const cFixedTitleSize = document.getElementById('coverFixedTitleSize')?.value || '54';
    const cSubtitleColor = document.getElementById('coverSubtitleColor')?.value || '#c8c8c8';
    const cSubtitleSize = document.getElementById('coverSubtitleSize')?.value || '36';
    const cNumberColor = document.getElementById('coverNumberColor')?.value || '#22c55e';
    const cNumberSize = document.getElementById('coverNumberSize')?.value || '30';
    const cCardBorder = document.getElementById('coverCardBorder')?.value || '#22c55e';
    const cCardBg = document.getElementById('coverCardBg')?.value || '#000000';
    
    const eTitleColor = document.getElementById('endingTitleColor')?.value || '#f5c850';
    const eTitleSize = document.getElementById('endingTitleSize')?.value || '48';
    const eSubtitleColor = document.getElementById('endingSubtitleColor')?.value || '#aaaaaa';
    const eSubtitleSize = document.getElementById('endingSubtitleSize')?.value || '30';
    const eGuideColor = document.getElementById('endingGuideColor')?.value || '#22c55e';
    const eGuideSize = document.getElementById('endingGuideSize')?.value || '30';
    const eRingColor = document.getElementById('endingRingColor')?.value || '#22c55e';
    const eBgColor1 = document.getElementById('endingBgColor1')?.value || '#0a2314';
    const eBgColor2 = document.getElementById('endingBgColor2')?.value || '#0f3c23';

    const cBadgeBold = document.getElementById('coverBadgeBold')?.checked || false;
    const cTitleBold = document.getElementById('coverTitleBold')?.checked || false;
    const cFixedTitleBold = document.getElementById('coverFixedTitleBold')?.checked || false;
    const cNumberBold = document.getElementById('coverNumberBold')?.checked || false;
    const cSubtitleBold = document.getElementById('coverSubtitleBold')?.checked || false;
    const eTitleBold = document.getElementById('endingTitleBold')?.checked || false;
    const eSubtitleBold = document.getElementById('endingSubtitleBold')?.checked || false;
    const eGuideBold = document.getElementById('endingGuideBold')?.checked || false;

    const mockBadge = document.getElementById('mockCoverBadge');
    if (mockBadge) {
        mockBadge.style.color = cBadgeColor;
        mockBadge.style.backgroundColor = cBadgeBg;
        mockBadge.style.fontSize = `${Math.round(parseInt(cBadgeSize) * 0.38)}px`;
        mockBadge.style.fontWeight = cBadgeBold ? 'bold' : 'normal';
    }
    const mockTitle = document.getElementById('mockCoverTitle');
    if (mockTitle) {
        mockTitle.style.color = cTitleColor;
        mockTitle.style.fontSize = `${Math.round(parseInt(cTitleSize) * 0.3)}px`;
        mockTitle.style.top = `${(cTitleY / 1920) * 100}%`;
        mockTitle.style.transform = 'translateY(-50%)';
        mockTitle.style.fontWeight = cTitleBold ? 'bold' : 'normal';
    }
    if (mockFixedTitle) {
        mockFixedTitle.style.color = cFixedTitleColor;
        mockFixedTitle.style.fontSize = `${Math.round(parseInt(cFixedTitleSize) * 0.3)}px`;
        mockFixedTitle.style.fontWeight = cFixedTitleBold ? 'bold' : 'normal';
    }
    if (mockNumber) {
        mockNumber.style.color = cNumberColor;
        mockNumber.style.fontSize = `${Math.round(parseInt(cNumberSize) * 0.3)}px`;
        mockNumber.style.fontWeight = cNumberBold ? 'bold' : 'normal';
    }
    const mockSubtitle = document.getElementById('mockCoverSubtitle');
    if (mockSubtitle) {
        mockSubtitle.style.color = cSubtitleColor;
        mockSubtitle.style.fontSize = `${Math.round(parseInt(cSubtitleSize) * 0.3)}px`;
        mockSubtitle.style.fontWeight = cSubtitleBold ? 'bold' : 'normal';
    }
    const coverPreview = document.getElementById('coverHtmlPreview');
    const coverCard = coverPreview?.querySelector('div[style*="flex:1"]');
    const currentCt = currentCoverType();
    let coverNoneBanner = document.getElementById('mockCoverNoneBanner');
    if (!coverNoneBanner && coverPreview) {
        coverNoneBanner = document.createElement('div');
        coverNoneBanner.id = 'mockCoverNoneBanner';
        coverNoneBanner.style.cssText = 'flex:1; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:8px; text-align:center; padding:20px;';
        coverNoneBanner.innerHTML = '<span style="font-size:38px">🚫</span><div style="font-size:16px; font-weight:bold; color:#e2e8f0; margin-top:6px">已选择不加封面</div><div style="font-size:12px; color:#94a3b8">合成时直接从素材正片开始</div>';
        coverPreview.appendChild(coverNoneBanner);
    }
    if (currentCt === 'none') {
        if (coverCard) coverCard.style.display = 'none';
        if (coverNoneBanner) coverNoneBanner.style.display = 'flex';
        if (coverPreview) coverPreview.style.background = '#0b0f17';
    } else {
        if (coverCard) coverCard.style.display = 'flex';
        if (coverNoneBanner) coverNoneBanner.style.display = 'none';
        if (coverPreview) {
            const pMain = document.getElementById('policyThemeMain')?.value || '#0d2b4e';
            const cMain = document.getElementById('coverThemeMain')?.value || '#faecc4';
            if (currentCt === 'poster') {
                coverPreview.style.background = `linear-gradient(180deg, ${cMain} 0%, #ecd0a6 100%)`;
            } else if (currentCt === 'policy') {
                coverPreview.style.background = `linear-gradient(180deg, ${pMain} 0%, #061a30 100%)`;
            } else if (currentCt === 'technique') {
                coverPreview.style.background = 'linear-gradient(180deg, #092e1b 0%, #103d24 100%)';
            } else if (currentCt === 'market') {
                coverPreview.style.background = 'linear-gradient(180deg, #1e1b4b 0%, #172554 100%)';
            } else if (currentCt === 'experience') {
                coverPreview.style.background = 'linear-gradient(180deg, #291807 0%, #3e200c 100%)';
            } else {
                coverPreview.style.background = `linear-gradient(180deg, ${cCardBg || '#0c2d1c'} 0%, #195032 100%)`;
            }
        }
        if (coverCard) {
            coverCard.style.borderColor = cCardBorder;
            const rgb = hexToRgb(cCardBg) || {r: 0, g: 0, b: 0};
            coverCard.style.backgroundColor = `rgba(${rgb.r}, ${rgb.g}, ${rgb.b}, 0.7)`;
        }
    }

    const mockETitle = document.getElementById('mockEndingTitle');
    if (mockETitle) {
        mockETitle.style.color = eTitleColor;
        mockETitle.style.fontSize = `${Math.round(parseInt(eTitleSize) * 0.3)}px`;
        mockETitle.style.fontWeight = eTitleBold ? 'bold' : 'normal';
    }
    const mockESubtitle = document.getElementById('mockEndingSubtitle');
    if (mockESubtitle) {
        mockESubtitle.style.color = eSubtitleColor;
        mockESubtitle.style.fontSize = `${Math.round(parseInt(eSubtitleSize) * 0.3)}px`;
        mockESubtitle.style.fontWeight = eSubtitleBold ? 'bold' : 'normal';
    }
    const mockEGuide = document.getElementById('mockEndingGuide');
    if (mockEGuide) {
        mockEGuide.style.color = eGuideColor;
        mockEGuide.style.fontSize = `${Math.round(parseInt(eGuideSize) * 0.3)}px`;
        mockEGuide.style.fontWeight = eGuideBold ? 'bold' : 'normal';
    }
    const mockRing = document.getElementById('endingHtmlPreview')?.querySelector('div > div:first-child');
    if (mockRing) {
        mockRing.style.borderColor = eRingColor;
    }
    const endingContainer = document.getElementById('endingHtmlPreview');
    const currentEt = currentEndingType();
    const mockEndingContent = endingContainer?.querySelector('div[style*="flex:1"]');
    let noneBanner = document.getElementById('mockEndingNoneBanner');
    if (!noneBanner && endingContainer) {
        noneBanner = document.createElement('div');
        noneBanner.id = 'mockEndingNoneBanner';
        noneBanner.style.cssText = 'flex:1; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:8px; text-align:center; padding:20px;';
        noneBanner.innerHTML = '<span style="font-size:38px">🚫</span><div style="font-size:16px; font-weight:bold; color:#e2e8f0; margin-top:6px">已选择不加片尾</div><div style="font-size:12px; color:#94a3b8">正片播放完毕后直接收尾</div>';
        endingContainer.appendChild(noneBanner);
    }
    if (currentEt === 'none') {
        if (mockEndingContent) mockEndingContent.style.display = 'none';
        if (noneBanner) noneBanner.style.display = 'flex';
        if (endingContainer) endingContainer.style.background = '#0b0f17';
    } else {
        if (mockEndingContent) mockEndingContent.style.display = 'flex';
        if (noneBanner) noneBanner.style.display = 'none';
        if (endingContainer) {
            endingContainer.style.background = `linear-gradient(180deg, ${eBgColor1} 0%, ${eBgColor2} 100%)`;
        }
    }

    // Any keystroke fades out static images and video layers to reveal HTML mockup for immediate editing feedback
    const imgCover = document.getElementById('imgCoverPreview');
    const imgEnding = document.getElementById('imgEndingPreview');
    const videoCover = document.getElementById('videoCoverRemotion');
    const videoEnding = document.getElementById('videoEndingRemotion');

    if (imgCover) imgCover.style.opacity = '0';
    if (imgEnding) imgEnding.style.opacity = '0';
    if (videoCover) {
        videoCover.style.opacity = '0';
        videoCover.style.pointerEvents = 'none';
    }
    if (videoEnding) {
        videoEnding.style.opacity = '0';
        videoEnding.style.pointerEvents = 'none';
    }

    // Synchronize style and text to AI Fast Mix video playback preview
    const playbackTitle = document.getElementById('playbackPreviewTitle');
    const playbackVideoTitle = document.getElementById('playbackPreviewVideoTitle');
    const playbackSubtitle = document.getElementById('playbackPreviewSubtitle');
    const playTitleY = parseInt(document.getElementById('playbackTitleY')?.value) || 300;
    const playVideoTitleY = parseInt(document.getElementById('playbackVideoTitleY')?.value) || 400;
    const playSubtitleY = parseInt(document.getElementById('playbackSubtitleY')?.value) || 485;

    const playTitleContainer = document.getElementById('playbackPreviewTitleContainer');
    const playVideoTitleContainer = document.getElementById('playbackPreviewVideoTitleContainer');
    const playSubtitleContainer = document.getElementById('playbackPreviewSubtitleContainer');
    if (playTitleContainer) {
        playTitleContainer.style.top = ((playTitleY / 1920) * 100) + '%';
    }
    const avoidOverlapWhenBelow = (currentY, anchorY, gap) => {
        if (currentY >= anchorY) return Math.max(currentY, anchorY + gap);
        return currentY;
    };
    const safeSubtitleY = avoidOverlapWhenBelow(playSubtitleY, playVideoTitleY, 45);
    if (playVideoTitleContainer) {
        playVideoTitleContainer.style.top = ((playVideoTitleY / 1920) * 100) + '%';
        playVideoTitleContainer.style.display = 'flex';
    }
    if (playSubtitleContainer) {
        playSubtitleContainer.style.top = ((safeSubtitleY / 1920) * 100) + '%';
    }

    if (playbackTitle) {
        playbackTitle.style.color = cFixedTitleColor;
        playbackTitle.style.fontWeight = cFixedTitleBold ? 'bold' : 'normal';
        playbackTitle.textContent = (fixedTitle || '封面固定标题') + ` (${playTitleY}px)`;
    }
    if (playbackVideoTitle) {
        playbackVideoTitle.style.color = cTitleColor;
        playbackVideoTitle.style.fontWeight = cTitleBold ? 'bold' : 'normal';
        playbackVideoTitle.textContent = title + ` (${playVideoTitleY}px)`;
        playbackVideoTitle.style.fontSize = `${Math.max(5, Math.round(parseInt(cTitleSize) * 0.12))}px`;
    }
    if (playbackSubtitle) {
        playbackSubtitle.style.color = cSubtitleColor;
        playbackSubtitle.style.fontWeight = cSubtitleBold ? 'bold' : 'normal';
        playbackSubtitle.textContent = subtitle + ` (${safeSubtitleY}px)`;
    }

    if (!window.isCoverOutroInit) {
        if (window.coverOutroSaveTimeout) {
            clearTimeout(window.coverOutroSaveTimeout);
        }
        window.coverOutroSaveTimeout = setTimeout(() => {
            saveCoverOutroConfig(false);
        }, 1000);
    }
}

async function initCoverOutroTab() {
    window.isCoverOutroInit = true;
    try {
        const res = await api('get_cover_outro_config');
        if (res.success && res.config) {
            const cfg = res.config;
            const coverBadgeEl = document.getElementById('coverBadge');
            const coverFixedTitleEl = document.getElementById('coverFixedTitle');
            const coverNumberTextEl = document.getElementById('coverNumberText');
            const coverTitleEl = document.getElementById('coverTitle');
            const coverSubtitleEl = document.getElementById('coverSubtitle');
            const coverLogoPathEl = document.getElementById('coverLogoPath');
            const coverBgPathEl = document.getElementById('coverBgPath');
            const coverTitleYEl = document.getElementById('coverTitleY');
            
            const endingTitleEl = document.getElementById('endingTitle');
            const endingSubtitleEl = document.getElementById('endingSubtitle');
            const endingGuideEl = document.getElementById('endingGuide');
            const endingLogoPathEl = document.getElementById('endingLogoPath');
            
            if (coverBadgeEl) coverBadgeEl.value = cfg.cover_badge || '芋灵辉农业';
            if (coverFixedTitleEl) coverFixedTitleEl.value = cfg.cover_fixed_title || '';
            // v10.7 政策封面 8 字段回填
            const p = (id, v) => { const el = document.getElementById(id); if (el) el.value = v || ''; };
            p('policyCategoryTag', cfg.policy_category_tag);
            p('policyMainTitle', cfg.policy_main_title);
            p('policyKeyPoint', cfg.policy_key_point);
            p('policyBullet1', cfg.policy_bullet1);
            p('policyBullet2', cfg.policy_bullet2);
            p('policyBullet3', cfg.policy_bullet3);
            p('policySourceText', cfg.policy_source_text);
            p('policyIssueNo', cfg.policy_issue_no);
            if (coverNumberTextEl) coverNumberTextEl.value = cfg.cover_number_text || '';
            if (coverTitleEl) coverTitleEl.value = cfg.cover_title || '';
            const coverTypeEl = document.getElementById('coverType');
            if (coverTypeEl) coverTypeEl.value = cfg.cover_type || 'poster';
            const endingTypeEl = document.getElementById('endingType');
            if (endingTypeEl) endingTypeEl.value = cfg.ending_type || 'remotion';
            const photoMotionEl = document.getElementById('photoMotionStyle');
            if (photoMotionEl) photoMotionEl.value = cfg.photo_motion_style || 'auto';
            const coverBgSourceEl = document.getElementById('coverBgSource');
            if (coverBgSourceEl) coverBgSourceEl.value = cfg.cover_bg_source || 'first_frame';
            const policyBgSourceEl = document.getElementById('policyBgSource');
            if (policyBgSourceEl) policyBgSourceEl.value = cfg.policy_bg_source || 'first_frame';
            const policyBgStatus = document.getElementById('policyBgStatus');
            if (policyBgStatus) {
                if (cfg.policy_bg_enabled && cfg.policy_bg_path) {
                    const fname = String(cfg.policy_bg_path).split('/').pop();
                    safeSetHTML(policyBgStatus, `✅ 已设置：<span style="color:#22c55e">${fname}</span>`);
                } else if ((cfg.policy_bg_source || 'first_frame') === 'first_frame') {
                    safeSetHTML(policyBgStatus, `🎞️ 合成时自动抽本行素材第一帧`);
                } else if ((cfg.policy_bg_source || 'first_frame') === 'none') {
                    safeSetHTML(policyBgStatus, `🎨 无背景，纯主题色渐变`);
                } else {
                    policyBgStatus.textContent = '未设置背景图';
                }
            }
            if (coverSubtitleEl) coverSubtitleEl.value = cfg.cover_subtitle || '';
            if (coverLogoPathEl) coverLogoPathEl.value = cfg.cover_logo_path || '';
            const coverLogoStatus = document.getElementById('coverLogoStatus');
            if (coverLogoStatus) {
                const p = String(cfg.cover_logo_path || '');
                if (p) {
                    const fname = p.split('/').pop();
                    safeSetHTML(coverLogoStatus, `✅ 已设置：<span style="color:#22c55e">${fname}</span>`);
                } else {
                    coverLogoStatus.textContent = '未设置 Logo';
                }
            }
            if (coverBgPathEl) coverBgPathEl.value = cfg.cover_bg_path || '';  // v10.19.x: 元素已下线，保留兜底
            if (coverTitleYEl) coverTitleYEl.value = cfg.cover_title_y || 930;
            
            const playbackTitleYEl = document.getElementById('playbackTitleY');
            const playbackVideoTitleYEl = document.getElementById('playbackVideoTitleY');
            const playbackSubtitleYEl = document.getElementById('playbackSubtitleY');
            if (playbackTitleYEl) playbackTitleYEl.value = cfg.playback_title_y !== undefined ? cfg.playback_title_y : 300;
            if (playbackVideoTitleYEl) playbackVideoTitleYEl.value = cfg.playback_video_title_y !== undefined ? cfg.playback_video_title_y : 400;
            if (playbackSubtitleYEl) playbackSubtitleYEl.value = cfg.playback_subtitle_y !== undefined ? cfg.playback_subtitle_y : 485;
            
            if (endingTitleEl) endingTitleEl.value = cfg.ending_title || '芋灵辉 · 懂地更懂你';
            if (endingSubtitleEl) endingSubtitleEl.value = cfg.ending_subtitle || '科学种植 · 科技兴农';
            if (endingGuideEl) endingGuideEl.value = cfg.ending_guide || '✦ 点赞 · 收藏 · 关注 ✦';
            if (endingLogoPathEl) endingLogoPathEl.value = cfg.ending_logo_path || '';
            const endingLogoStatus = document.getElementById('endingLogoStatus');
            if (endingLogoStatus) {
                const p = String(cfg.ending_logo_path || '');
                if (p) {
                    const fname = p.split('/').pop();
                    safeSetHTML(endingLogoStatus, `✅ 已设置：<span style="color:#22c55e">${fname}</span>`);
                } else {
                    endingLogoStatus.textContent = '未设置 · 将使用封面 Logo';
                }
            }

            // Loading Style Settings
            if (document.getElementById('coverTitleColor')) document.getElementById('coverTitleColor').value = cfg.cover_title_color || '#ffffff';
            if (document.getElementById('coverFixedTitleColor')) document.getElementById('coverFixedTitleColor').value = cfg.cover_fixed_title_color || '#ffffff';
            if (document.getElementById('coverTitleSize')) document.getElementById('coverTitleSize').value = cfg.cover_title_size || 60;
            if (document.getElementById('coverFixedTitleSize')) document.getElementById('coverFixedTitleSize').value = cfg.cover_fixed_title_size || 54;
            if (document.getElementById('coverNumberColor')) document.getElementById('coverNumberColor').value = cfg.cover_number_color || '#22c55e';
            if (document.getElementById('coverNumberSize')) document.getElementById('coverNumberSize').value = cfg.cover_number_size || 30;
            
            if (document.getElementById('coverFixedTitleBold')) document.getElementById('coverFixedTitleBold').checked = !!cfg.cover_fixed_title_bold;
            if (document.getElementById('coverNumberBold')) document.getElementById('coverNumberBold').checked = !!cfg.cover_number_bold;
            if (document.getElementById('coverTitleBold')) document.getElementById('coverTitleBold').checked = !!cfg.cover_title_bold;
            if (document.getElementById('coverSubtitleBold')) document.getElementById('coverSubtitleBold').checked = !!cfg.cover_subtitle_bold;
            if (document.getElementById('coverBadgeBold')) document.getElementById('coverBadgeBold').checked = cfg.cover_badge_bold !== undefined ? !!cfg.cover_badge_bold : true;
            if (document.getElementById('endingTitleBold')) document.getElementById('endingTitleBold').checked = cfg.ending_title_bold !== undefined ? !!cfg.ending_title_bold : true;
            if (document.getElementById('endingSubtitleBold')) document.getElementById('endingSubtitleBold').checked = !!cfg.ending_subtitle_bold;
            if (document.getElementById('endingGuideBold')) document.getElementById('endingGuideBold').checked = cfg.ending_guide_bold !== undefined ? !!cfg.ending_guide_bold : true;

            if (document.getElementById('coverSubtitleColor')) document.getElementById('coverSubtitleColor').value = cfg.cover_subtitle_color || '#c8c8c8';
            if (document.getElementById('coverSubtitleSize')) document.getElementById('coverSubtitleSize').value = cfg.cover_subtitle_size || 36;
            if (document.getElementById('coverBadgeColor')) document.getElementById('coverBadgeColor').value = cfg.cover_badge_color || '#ffffff';
            if (document.getElementById('coverBadgeSize')) document.getElementById('coverBadgeSize').value = cfg.cover_badge_size || 28;
            if (document.getElementById('coverBadgeBg')) document.getElementById('coverBadgeBg').value = cfg.cover_badge_bg || '#22c55e';
            if (document.getElementById('coverCardBorder')) document.getElementById('coverCardBorder').value = cfg.cover_card_border || '#22c55e';
            if (document.getElementById('coverCardBg')) document.getElementById('coverCardBg').value = cfg.cover_card_bg || '#000000';
            
            if (document.getElementById('endingTitleColor')) document.getElementById('endingTitleColor').value = cfg.ending_title_color || '#c62828';
            if (document.getElementById('endingTitleSize')) document.getElementById('endingTitleSize').value = cfg.ending_title_size || 82;
            if (document.getElementById('endingSubtitleColor')) document.getElementById('endingSubtitleColor').value = cfg.ending_subtitle_color || '#5c4020';
            if (document.getElementById('endingSubtitleSize')) document.getElementById('endingSubtitleSize').value = cfg.ending_subtitle_size || 42;
            if (document.getElementById('endingGuideColor')) document.getElementById('endingGuideColor').value = cfg.ending_guide_color || '#b8860b';
            if (document.getElementById('endingGuideSize')) document.getElementById('endingGuideSize').value = cfg.ending_guide_size || 48;
            if (document.getElementById('endingRingColor')) document.getElementById('endingRingColor').value = cfg.ending_ring_color || '#c62828';
            if (document.getElementById('endingBgColor1')) document.getElementById('endingBgColor1').value = cfg.ending_bg_color1 || '#faecc4';
            if (document.getElementById('endingBgColor2')) document.getElementById('endingBgColor2').value = cfg.ending_bg_color2 || '#f7dfae';
            const chkEndingSafe = document.getElementById('endingShowSafeGuide');
            if (chkEndingSafe) chkEndingSafe.checked = !!cfg.ending_show_safe_guide;

            // Remotion 封面主题色 & 背景状态 (v10.4)
            if (document.getElementById('coverThemeMain')) document.getElementById('coverThemeMain').value = cfg.cover_theme_main || '#faecc4';
            if (document.getElementById('coverThemeAccent')) document.getElementById('coverThemeAccent').value = cfg.cover_theme_accent || '#c62828';
            if (document.getElementById('coverThemeHighlight')) document.getElementById('coverThemeHighlight').value = cfg.cover_theme_highlight || '#b8860b';
            const chkSafe = document.getElementById('coverShowSafeGuide');
            if (chkSafe) chkSafe.checked = !!cfg.cover_show_safe_guide;
            const bgStatus = document.getElementById('coverBgStatus');
            if (bgStatus) {
                const cbs = cfg.cover_bg_source || 'first_frame';
                if (cfg.cover_bg_enabled && cfg.cover_bg_path && cbs !== 'none') {
                    const fname = String(cfg.cover_bg_path).split('/').pop();
                    safeSetHTML(bgStatus, `✅ 已设置：<span style="color:#22c55e">${fname}</span>`);
                } else if (cbs === 'first_frame') {
                    safeSetHTML(bgStatus, `🎞️ 合成时自动抽本行素材第一帧`);
                } else if (cbs === 'none') {
                    safeSetHTML(bgStatus, `🎨 无背景，纯主题色渐变`);
                } else {
                    bgStatus.textContent = '未设置背景图';
                }
            }
            
            updateLiveMockup();
            window.isCoverOutroInit = false;
            
            // v10.12【辉哥硬要求】封面预览 & 片尾预览默认显示"合成时选用的类型"
            // 页面加载完立即根据 cover_type / ending_type 触发对应的 Remotion 视频预览，
            // 静态 jpg 只作为极速兜底底图 —— 让辉哥打开页面就直观看到合成会用哪套。
            const _coverType = cfg.cover_type || 'poster';
            const _endingType = cfg.ending_type || 'remotion';
            // v10.12：按当前 cover_type 初始化 UI 分区显示（背景块/文案块/徽章/预览按钮）
            if (typeof applyCoverTypeUISwitch === 'function') applyCoverTypeUISwitch(_coverType);
            // 静默预加载：若当前 video 尚未设定 src，则直接复用静态预置视频，不触发后台沉重渲染
            const videoSrcMap = {
                poster: '/static/previews/cover_remotion.mp4',
                policy: '/static/previews/policy_remotion.mp4',
                technique: '/static/previews/cover_technique.mp4',
                market: '/static/previews/cover_market.mp4',
                experience: '/static/previews/cover_experience.mp4',
            };
            const endingVideoSrcMap = {
                remotion: '/static/previews/ending_remotion.mp4',
                policy: '/static/previews/ending_policy.mp4',
                technique: '/static/previews/ending_technique.mp4',
                market: '/static/previews/ending_market.mp4',
                experience: '/static/previews/ending_experience.mp4',
            };

            const _autoloadCoverPreview = () => {
                const video = document.getElementById('videoCoverRemotion');
                const img = document.getElementById('imgCoverPreview');
                if (_coverType in videoSrcMap && video) {
                    video.src = videoSrcMap[_coverType];
                    video.style.opacity = '1';
                    video.muted = true;
                    video.play?.().catch(() => {});
                    if (img) img.style.opacity = '0';
                }
            };
            const _autoloadEndingPreview = () => {
                const videoE = document.getElementById('videoEndingRemotion');
                const imgE = document.getElementById('imgEndingPreview');
                if (_endingType in endingVideoSrcMap && videoE) {
                    videoE.src = endingVideoSrcMap[_endingType];
                    videoE.style.opacity = '1';
                    videoE.muted = true;
                    videoE.play?.().catch(() => {});
                    if (imgE) imgE.style.opacity = '0';
                }
            };
            _autoloadCoverPreview();
            _autoloadEndingPreview();
            
            // Try loading existing generated static previews silently
            const t = Date.now();
            const imgC = document.getElementById('imgCoverPreview');
            const imgE = document.getElementById('imgEndingPreview');
            
            if (imgC) {
                wirePreviewImageFallback(imgC, 'coverMockup', '封面静态预览图加载失败，已自动回退为 HTML 实时预览');
                imgC.style.display = 'block';
                imgC.src = `/static/previews/cover_preview.jpg?t=${t}`;
                imgC.onload = () => {
                    setPreviewFallbackHint('coverMockup', '', false);
                    if (currentCoverType() !== 'none') {
                        imgC.style.opacity = '0';
                        imgC.style.display = 'none';
                        return;
                    }
                    imgC.style.display = 'block';
                    imgC.style.opacity = '1';
                };
            }
            if (imgE) {
                wirePreviewImageFallback(imgE, 'endingMockup', '片尾静态预览图加载失败，已自动回退为 HTML 实时预览');
                imgE.style.display = 'block';
                imgE.src = `/static/previews/ending_preview.jpg?t=${t}`;
                imgE.onload = () => {
                    setPreviewFallbackHint('endingMockup', '', false);
                    const et = currentEndingType();
                    if (et !== 'none' && et !== 'static') {
                        imgE.style.opacity = '0';
                        setTimeout(() => { if (imgE.style.opacity === '0') imgE.style.display = 'none'; }, 300);
                        return;
                    }
                    imgE.style.display = 'block';
                    imgE.style.opacity = '1';
                };
            }
        }
    } catch (e) {
        showToast('加载配置失败：' + e.message, 'error');
    }
}

async function saveCoverOutroConfig(showToastMsg = true) {
    const inputValue = (id, fallback = '') => document.getElementById(id)?.value?.trim() || fallback;
    const config = {
        cover_type: document.getElementById('coverType')?.value || 'poster',
        ending_type: document.getElementById('endingType')?.value || 'remotion',
        photo_motion_style: document.getElementById('photoMotionStyle')?.value || 'auto',
        cover_bg_source: document.getElementById('coverBgSource')?.value || 'first_frame',
        policy_bg_source: document.getElementById('policyBgSource')?.value || 'first_frame',
        cover_badge: inputValue('coverBadge'),
        cover_fixed_title: inputValue('coverFixedTitle'),
        cover_number_text: inputValue('coverNumberText'),
        cover_title: inputValue('coverTitle'),
        cover_subtitle: inputValue('coverSubtitle'),
        cover_logo_path: inputValue('coverLogoPath'),
        // v10.19.x: coverBgPath 输入框已下线，改由 uploadCoverBg/clearCoverBg 独立维护 cover_bg_path，避免空串覆盖
        ...(document.getElementById('coverBgPath') ? { cover_bg_path: inputValue('coverBgPath') } : {}),
        cover_title_y: parseInt(document.getElementById('coverTitleY')?.value) || 930,
        playback_title_y: parseInt(document.getElementById('playbackTitleY')?.value) || 300,
        playback_video_title_y: parseInt(document.getElementById('playbackVideoTitleY')?.value) || 400,
        playback_subtitle_y: parseInt(document.getElementById('playbackSubtitleY')?.value) || 485,
        
        ending_title: inputValue('endingTitle'),
        ending_subtitle: inputValue('endingSubtitle'),
        ending_guide: inputValue('endingGuide'),
        ending_logo_path: inputValue('endingLogoPath'),

        cover_title_color: document.getElementById('coverTitleColor')?.value || '#ffffff',
        cover_fixed_title_color: document.getElementById('coverFixedTitleColor')?.value || '#ffffff',
        cover_title_size: parseInt(document.getElementById('coverTitleSize')?.value) || 60,
        cover_fixed_title_size: parseInt(document.getElementById('coverFixedTitleSize')?.value) || 54,
        cover_number_color: document.getElementById('coverNumberColor')?.value || '#22c55e',
        cover_number_size: parseInt(document.getElementById('coverNumberSize')?.value) || 30,
        cover_subtitle_color: document.getElementById('coverSubtitleColor')?.value || '#c8c8c8',
        
        cover_fixed_title_bold: document.getElementById('coverFixedTitleBold')?.checked || false,
        cover_number_bold: document.getElementById('coverNumberBold')?.checked || false,
        cover_title_bold: document.getElementById('coverTitleBold')?.checked || false,
        cover_subtitle_bold: document.getElementById('coverSubtitleBold')?.checked || false,
        cover_badge_bold: document.getElementById('coverBadgeBold')?.checked || false,
        ending_title_bold: document.getElementById('endingTitleBold')?.checked || false,
        ending_subtitle_bold: document.getElementById('endingSubtitleBold')?.checked || false,
        ending_guide_bold: document.getElementById('endingGuideBold')?.checked || false,
        cover_subtitle_size: parseInt(document.getElementById('coverSubtitleSize')?.value) || 36,
        cover_badge_color: document.getElementById('coverBadgeColor')?.value || '#ffffff',
        cover_badge_size: parseInt(document.getElementById('coverBadgeSize')?.value) || 28,
        cover_badge_bg: document.getElementById('coverBadgeBg')?.value || '#22c55e',
        cover_card_border: document.getElementById('coverCardBorder')?.value || '#22c55e',
        cover_card_bg: document.getElementById('coverCardBg')?.value || '#000000',
        
        ending_title_color: document.getElementById('endingTitleColor')?.value || '#c62828',
        ending_title_size: parseInt(document.getElementById('endingTitleSize')?.value) || 82,
        ending_subtitle_color: document.getElementById('endingSubtitleColor')?.value || '#5c4020',
        ending_subtitle_size: parseInt(document.getElementById('endingSubtitleSize')?.value) || 42,
        ending_guide_color: document.getElementById('endingGuideColor')?.value || '#b8860b',
        ending_guide_size: parseInt(document.getElementById('endingGuideSize')?.value) || 48,
        ending_ring_color: document.getElementById('endingRingColor')?.value || '#c62828',
        ending_bg_color1: document.getElementById('endingBgColor1')?.value || '#faecc4',
        ending_bg_color2: document.getElementById('endingBgColor2')?.value || '#f7dfae',
        ending_show_safe_guide: document.getElementById('endingShowSafeGuide')?.checked || false,

        // Remotion 封面主题色 (v10.4 - 招商海报风)
        cover_theme_main: document.getElementById('coverThemeMain')?.value || '#faecc4',
        cover_theme_accent: document.getElementById('coverThemeAccent')?.value || '#c62828',
        cover_theme_highlight: document.getElementById('coverThemeHighlight')?.value || '#b8860b',
        // v10.5 双平台安全区调试开关
        cover_show_safe_guide: document.getElementById('coverShowSafeGuide')?.checked || false,
        // v10.7 政策封面 8 字段
        policy_category_tag: document.getElementById('policyCategoryTag')?.value || '',
        policy_main_title: document.getElementById('policyMainTitle')?.value || '',
        policy_key_point: document.getElementById('policyKeyPoint')?.value || '',
        policy_bullet1: document.getElementById('policyBullet1')?.value || '',
        policy_bullet2: document.getElementById('policyBullet2')?.value || '',
        policy_bullet3: document.getElementById('policyBullet3')?.value || '',
        policy_source_text: document.getElementById('policySourceText')?.value || '',
        policy_issue_no: document.getElementById('policyIssueNo')?.value || ''
    };
    
    try {
        const res = await api('save_cover_outro_config', { config: config });
        if (res.success) {
            if (showToastMsg) {
                showToast('配置保存成功！大片合成时将自动应用您的自定义包装。', 'success');
                await generateStaticPreviews(showToastMsg);
            }
        } else {
            if (showToastMsg) {
                showToast(res.error || '配置保存失败', 'error');
            }
        }
    } catch (e) {
        if (showToastMsg) {
            showToast('系统请求错误：' + e.message, 'error');
        }
    }
}

async function resetCoverOutroConfig() {
    if (!await confirm('确定要恢复封面及片尾设置为系统初始默认值吗？')) return;
    
    const config = {
        cover_badge: '芋灵辉农业',
        cover_fixed_title: '',
        cover_number_text: '',
        cover_type: 'poster',
        ending_type: 'remotion',
        cover_bg_source: 'first_frame',
        policy_bg_source: 'first_frame',
        cover_title: '',
        cover_subtitle: '✦ 精品招商 · 现场直拍 ✦',
        cover_logo_path: '',
        cover_bg_path: '',
        cover_title_y: 930,
        playback_title_y: 300,
        playback_video_title_y: 400,
        playback_subtitle_y: 485,
        
        ending_title: '芋灵辉 · 懂地更懂你',
        ending_subtitle: '科学种植 · 科技兴农',
        ending_guide: '✦ 点赞 · 收藏 · 关注 ✦',
        ending_logo_path: '',

        cover_title_color: '#ffffff',
        cover_fixed_title_color: '#ffffff',
        cover_title_size: 60,
        cover_fixed_title_size: 54,
        cover_number_color: '#22c55e',
        cover_number_size: 30,
        cover_subtitle_color: '#c8c8c8',
        
        cover_fixed_title_bold: false,
        cover_number_bold: false,
        cover_title_bold: false,
        cover_subtitle_bold: false,
        cover_badge_bold: true,
        ending_title_bold: true,
        ending_subtitle_bold: false,
        ending_guide_bold: true,
        cover_subtitle_size: 36,
        cover_badge_color: '#ffffff',
        cover_badge_size: 28,
        cover_badge_bg: '#22c55e',
        cover_card_border: '#22c55e',
        cover_card_bg: '#000000',
        
        ending_title_color: '#f5c850',
        ending_title_size: 48,
        ending_subtitle_color: '#aaaaaa',
        ending_subtitle_size: 30,
        ending_guide_color: '#22c55e',
        ending_guide_size: 30,
        ending_ring_color: '#22c55e',
        ending_bg_color1: '#0a2314',
        ending_bg_color2: '#0f3c23'
    };
    
    try {
        const res = await api('save_cover_outro_config', { config: config });
        if (res.success) {
            showToast('配置已重置为默认值。', 'success');
            initCoverOutroTab();
        }
    } catch (e) {
        showToast('配置重置失败: ' + e.message, 'error');
    }
}

async function generateStaticPreviews(showToastMsg = true) {
    const loading = document.getElementById('previewLoading');
    if (showToastMsg && loading) loading.style.display = 'flex';
    
    try {
        const res = await api('preview_cover_outro');
        if (res.success) {
            const imgCover = document.getElementById('imgCoverPreview');
            const imgEnding = document.getElementById('imgEndingPreview');
            
            imgCover.src = res.cover_url;
            imgEnding.src = res.ending_url;
            
            imgCover.onload = () => {
                imgCover.style.opacity = '1';
            };
            
            const et = currentEndingType();
            if (et !== 'none' && et !== 'static') {
                ensureEndingRemotionAwake(true);
            }
            
            imgEnding.onload = () => {
                const curEt = currentEndingType();
                if (curEt !== 'none' && curEt !== 'static') {
                    imgEnding.style.opacity = '0';
                    setTimeout(() => { if (imgEnding.style.opacity === '0') imgEnding.style.display = 'none'; }, 300);
                    ensureEndingRemotionAwake(true);
                } else {
                    imgEnding.style.opacity = '1';
                }
            };
        } else {
            if (showToastMsg) showToast('生成高精度大图失败：' + res.error, 'error');
        }
    } catch (e) {
        if (showToastMsg) showToast('渲染异常：' + e.message, 'error');
    } finally {
        if (loading) loading.style.display = 'none';
    }
}

async function previewRemotionEnding() {
    // 必须先将表单最新填写的标题/颜色/Logo等存盘，否则后端将读取旧参数
    await saveCoverOutroConfig(false);
    // 切到片尾预览页签
    if (typeof togglePreview === 'function') togglePreview('ending');
    const loading = document.getElementById('previewLoading');
    if (loading) {
        loading.style.display = 'flex';
        const p = loading.querySelector('p');
        if (p) p.textContent = '正在调用 Remotion 烘焙片尾… (首次约 7-10s，之后瞬时)';
    }
    try {
        const endingType = document.getElementById('endingType')?.value || 'remotion';
        const res = await api('preview_ending_video', { ending_type: endingType, force: true });
        if (!res || !res.success) {
            showToast('Remotion 预览失败：' + (res && res.error || 'unknown'), 'error');
            return;
        }
        const video = document.getElementById('videoEndingRemotion');
        if (!video) { showToast('videoEndingRemotion 元素不存在', 'error'); return; }
        await setRemotionPreviewVideo('videoEndingRemotion', 'imgEndingPreview', res.video_url);
        const sizeKb = Math.round((res.size_bytes || 0) / 1024);
        const hitMsg = res.cache_hit ? '命中秒级缓存' : '最新参数已渲染烘焙';
        showToast(`Remotion 片尾已就绪（${sizeKb} KB · ${hitMsg}）`, 'success');
    } catch (e) {
        showToast('预览异常：' + e.message, 'error');
    } finally {
        if (loading) {
            loading.style.display = 'none';
            const p = loading.querySelector('p');
            if (p) p.textContent = '正在渲染...';
        }
    }
}

// ==============================================
// Remotion 高级封面 (v10.4)
// ==============================================
async function previewRemotionCover() {
    await saveCoverOutroConfig(false);
    if (typeof togglePreview === 'function') togglePreview('cover');
    const loading = document.getElementById('previewLoading');
    if (loading) {
        loading.style.display = 'flex';
        const p = loading.querySelector('p');
        if (p) p.textContent = '正在调用 Remotion 烘焙封面… (首次约 15-25s，之后瞬时)';
    }
    try {
        let overrides = {};
        if (typeof _getPreviewFallback === 'function') {
            const fb = _getPreviewFallback();
            if (!document.getElementById('coverFixedTitle')?.value?.trim() && fb.fixedTitle) overrides.cover_fixed_title = fb.fixedTitle;
            if (!document.getElementById('coverSubtitle')?.value?.trim() && fb.subtitle) overrides.cover_subtitle = fb.subtitle;
            if (!document.getElementById('coverNumberText')?.value?.trim() && fb.numberText) overrides.cover_number_text = fb.numberText;
        }
        const activeRow = (typeof window.FAST_MIX_ROWS !== 'undefined' && window.FAST_MIX_ROWS.length > 0) ? window.FAST_MIX_ROWS[0] : null;
        const rowTitle = activeRow ? (activeRow.title || '') : '';
        const rowCopy = activeRow ? (activeRow.copywriting || '') : '';
        const rowTopic = activeRow ? (activeRow.topic || '') : '';
        const rowNum = activeRow ? (activeRow.cover_number || activeRow.raw?.cover_number || activeRow.raw?.resource_id || '') : '';
        const coverType = document.getElementById('coverType')?.value || 'poster';
        const res = await api('preview_cover_video', {
            cover_type: coverType,
            overrides,
            force: true,
            title: rowTitle,
            copywriting: rowCopy,
            topic: rowTopic,
            cover_number: rowNum,
        });
        if (!res || !res.success) {
            showToast('Remotion 封面预览失败：' + (res && res.error || 'unknown'), 'error');
            return;
        }
        const video = document.getElementById('videoCoverRemotion');
        if (!video) { showToast('videoCoverRemotion 元素不存在', 'error'); return; }
        await setRemotionPreviewVideo('videoCoverRemotion', 'imgCoverPreview', res.video_url);
        const sizeKb = Math.round((res.size_bytes || 0) / 1024);
        const hitMsg = res.cache_hit ? '命中秒级缓存' : '最新参数已渲染烘焙';
        showToast(`Remotion 封面已就绪（${sizeKb} KB · ${hitMsg}）`, 'success');
    } catch (e) {
        showToast('预览异常：' + e.message, 'error');
    } finally {
        if (loading) {
            loading.style.display = 'none';
            const p = loading.querySelector('p');
            if (p) p.textContent = '正在渲染...';
        }
    }
}

// ==============================================
// Remotion 政策解读/干货分享封面 (v10.7)
// ==============================================
async function previewRemotionPolicy() {
    await saveCoverOutroConfig(false);
    if (typeof togglePreview === 'function') togglePreview('cover');
    const loading = document.getElementById('previewLoading');
    if (loading) {
        loading.style.display = 'flex';
        const p = loading.querySelector('p');
        if (p) p.textContent = '正在调用 Remotion 烘焙政策封面… (首次约 15-25s)';
    }
    try {
        const activeRow = (typeof window.FAST_MIX_ROWS !== 'undefined' && window.FAST_MIX_ROWS.length > 0) ? window.FAST_MIX_ROWS[0] : null;
        const rowTitle = activeRow ? (activeRow.title || '') : '';
        const rowCopy = activeRow ? (activeRow.copywriting || '') : '';
        const rowTopic = activeRow ? (activeRow.topic || '') : '';
        const rowNum = activeRow ? (activeRow.cover_number || activeRow.raw?.cover_number || activeRow.raw?.resource_id || '') : '';
        const res = await api('preview_policy_video', {
            force: true,
            title: rowTitle,
            copywriting: rowCopy,
            topic: rowTopic,
            cover_number: rowNum,
        });
        if (!res || !res.success) {
            showToast('政策封面预览失败：' + (res && res.error || 'unknown'), 'error');
            return;
        }
        const video = document.getElementById('videoCoverRemotion');
        if (!video) { showToast('videoCoverRemotion 元素不存在', 'error'); return; }
        await setRemotionPreviewVideo('videoCoverRemotion', 'imgCoverPreview', res.video_url);
        const sizeKb = Math.round((res.size_bytes || 0) / 1024);
        showToast(`政策封面已就绪（${sizeKb} KB · 深蓝专业风）`, 'success');
    } catch (e) {
        showToast('预览异常：' + e.message, 'error');
    } finally {
        if (loading) {
            loading.style.display = 'none';
            const p = loading.querySelector('p');
            if (p) p.textContent = '正在渲染...';
        }
    }
}

// v10.7 AI 一键填充：根据标题/原文自动结构化为 8 字段
async function autofillPolicyFromTitle() {
    const src = (document.getElementById('policySourceTitle')?.value || '').trim();
    if (!src) { showToast('请先输入政策原文/主题', 'error'); return; }
    showToast('AI 正在结构化政策内容...', 'info');
    try {
        const res = await api('autofill_policy_cover', { source: src });
        if (!res || !res.success) {
            showToast('AI 填充失败：' + (res && res.error || '未知'), 'error');
            return;
        }
        const d = res.data || {};
        const fill = (id, v) => { const el = document.getElementById(id); if (el && v) el.value = v; };
        fill('policyCategoryTag', d.category_tag);
        fill('policyMainTitle', d.main_title);
        fill('policyKeyPoint', d.key_point);
        fill('policyBullet1', d.bullet1);
        fill('policyBullet2', d.bullet2);
        fill('policyBullet3', d.bullet3);
        fill('policySourceText', d.source_text);
        fill('policyIssueNo', d.issue_no);
        await saveCoverOutroConfig(false);
        showToast('✅ AI 已填充 8 个字段 · 可点"📢 预览"查看效果', 'success');
    } catch (e) {
        showToast('异常：' + e.message, 'error');
    }
}

async function uploadCoverBg(evt) {
    const file = evt.target.files && evt.target.files[0];
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) {
        showToast('背景图不能超过 8MB', 'error');
        return;
    }
    const reader = new FileReader();
    reader.onload = async (e) => {
        try {
            const res = await api('upload_cover_bg', { data_url: e.target.result });
            if (res && res.success) {
                showToast('背景图已上传', 'success');
                const bgStatus = document.getElementById('coverBgStatus');
                if (bgStatus) {
                    const fname = String(res.path || '').split('/').pop();
                    safeSetHTML(bgStatus, `✅ 已设置：<span style="color:#22c55e">${fname}</span>`);
                }
            } else {
                showToast('上传失败：' + (res && res.error || 'unknown'), 'error');
            }
        } catch (err) {
            showToast('上传异常：' + err.message, 'error');
        }
    };
    reader.readAsDataURL(file);
}

async function clearCoverBg() {
    if (!await confirm('确定清除封面背景图？（改为使用主题色纯色渐变）')) return;
    try {
        // 更新 config：关闭 cover_bg_enabled
        const cfgRes = await api('get_cover_outro_config');
        if (!cfgRes || !cfgRes.success) return;
        const cfg = cfgRes.config || {};
        cfg.cover_bg_enabled = false;
        cfg.cover_bg_path = '';
        await api('save_cover_outro_config', { config: cfg });
        const bgStatus = document.getElementById('coverBgStatus');
        if (bgStatus) bgStatus.textContent = '未设置背景图';
        showToast('背景图已清除', 'success');
    } catch (e) {
        showToast('清除异常：' + e.message, 'error');
    }
}

// v10.20 —— 封面/片尾 Logo 上传（落到 assets/branding，浏览器可实时预览）
async function _uploadLogoGeneric(evt, action, inputId, statusId, label) {
    const file = evt.target.files && evt.target.files[0];
    if (!file) return;
    if (file.size > 4 * 1024 * 1024) {
        showToast('Logo 文件不能超过 4MB', 'error');
        evt.target.value = '';
        return;
    }
    const reader = new FileReader();
    reader.onload = async (e) => {
        try {
            const res = await api(action, { data_url: e.target.result });
            if (res && res.success) {
                const pathInput = document.getElementById(inputId);
                if (pathInput) pathInput.value = res.path || '';
                const status = document.getElementById(statusId);
                if (status) {
                    const fname = String(res.path || '').split('/').pop();
                    safeSetHTML(status, `✅ 已设置：<span style="color:#22c55e">${fname}</span>`);
                }
                if (typeof updateLiveMockup === 'function') updateLiveMockup();
                showToast(label + ' 已上传，预览已刷新', 'success');
            } else {
                showToast('上传失败：' + (res && res.error || 'unknown'), 'error');
            }
        } catch (err) {
            showToast('上传异常：' + err.message, 'error');
        } finally {
            evt.target.value = '';
        }
    };
    reader.readAsDataURL(file);
}

async function uploadCoverLogo(evt) {
    return _uploadLogoGeneric(evt, 'upload_cover_logo', 'coverLogoPath', 'coverLogoStatus', '封面 Logo');
}

async function uploadEndingLogo(evt) {
    return _uploadLogoGeneric(evt, 'upload_ending_logo', 'endingLogoPath', 'endingLogoStatus', '片尾 Logo');
}

async function clearCoverLogo() {
    if (!await confirm('确定清除封面 Logo？')) return;
    try {
        const cfgRes = await api('get_cover_outro_config');
        if (!cfgRes || !cfgRes.success) return;
        const cfg = cfgRes.config || {};
        cfg.cover_logo_enabled = false;
        cfg.cover_logo_path = '';
        await api('save_cover_outro_config', { config: cfg });
        const el = document.getElementById('coverLogoPath');
        if (el) el.value = '';
        const status = document.getElementById('coverLogoStatus');
        if (status) status.textContent = '未设置 Logo';
        if (typeof updateLiveMockup === 'function') updateLiveMockup();
        showToast('封面 Logo 已清除', 'success');
    } catch (e) {
        showToast('清除异常：' + e.message, 'error');
    }
}

async function clearEndingLogo() {
    if (!await confirm('确定清除片尾 Logo？')) return;
    try {
        const cfgRes = await api('get_cover_outro_config');
        if (!cfgRes || !cfgRes.success) return;
        const cfg = cfgRes.config || {};
        cfg.ending_logo_enabled = false;
        cfg.ending_logo_path = '';
        await api('save_cover_outro_config', { config: cfg });
        const el = document.getElementById('endingLogoPath');
        if (el) el.value = '';
        const status = document.getElementById('endingLogoStatus');
        if (status) status.textContent = '未设置 · 将使用封面 Logo';
        if (typeof updateLiveMockup === 'function') updateLiveMockup();
        showToast('片尾 Logo 已清除', 'success');
    } catch (e) {
        showToast('清除异常：' + e.message, 'error');
    }
}

if (typeof window !== 'undefined') {
    window.uploadCoverLogo = uploadCoverLogo;
    window.uploadEndingLogo = uploadEndingLogo;
    window.clearCoverLogo = clearCoverLogo;
    window.clearEndingLogo = clearEndingLogo;
}

// v10.12 —— 封面类型切换时切换 UI 分区显示（背景块/文案块/预览按钮/顶部徽章）
function applyCoverTypeUISwitch(coverType) {
    const isPolicy = coverType === 'policy';
    const isNone = coverType === 'none';
    const isPoster = coverType === 'poster';
    const isTechnique = coverType === 'technique';
    const isMarket = coverType === 'market';
    const isExperience = coverType === 'experience';

    // 背景块
    const posterBg = document.getElementById('posterBgBlock');
    const policyBg = document.getElementById('policyBgBlock');
    if (posterBg) posterBg.style.display = (isPoster) ? '' : 'none';
    if (policyBg) policyBg.style.display = (!isPoster && !isNone) ? '' : 'none';

    // 文案块
    const posterText = document.getElementById('posterTextBlock');
    const policyText = document.getElementById('policyTextBlock');
    if (posterText) posterText.style.display = (isPoster) ? '' : 'none';
    if (policyText) policyText.style.display = (!isPoster && !isNone) ? '' : 'none';

    // 背景 section 副标题
    const subTitleMap = {
        poster: '招商海报',
        policy: '政策解读',
        technique: '农技实操',
        market: '市场行情',
        experience: '避坑实录',
        none: '未启用'
    };
    const bgSub = document.getElementById('coverBgSectionSubtitle');
    if (bgSub) bgSub.textContent = subTitleMap[coverType] || '主题封面';
    const bgSection = document.getElementById('coverBgSection');
    if (bgSection) bgSection.style.opacity = isNone ? '0.4' : '1';
    const themeSection = document.getElementById('coverThemeSection');
    if (themeSection) themeSection.style.opacity = isNone ? '0.4' : '1';

    // 预览按钮文字联动
    const btnActionCover = document.getElementById('btnActionPreviewCover');
    if (btnActionCover) {
        if (isNone) {
            btnActionCover.style.display = 'none';
        } else {
            btnActionCover.style.display = '';
            btnActionCover.textContent = `🎬 预览 ${subTitleMap[coverType] || '主题'}封面`;
        }
    }

    // 顶部徽章
    const badge = document.getElementById('coverActiveTypeBadge');
    if (badge) {
        const map = {
            poster: { text: '📌 招商海报', bg: 'rgba(198,40,40,0.15)', color: '#f87171', border: 'rgba(198,40,40,0.4)' },
            policy: { text: '📢 政策解读', bg: 'rgba(212,162,76,0.15)', color: '#d4a24c', border: 'rgba(212,162,76,0.4)' },
            technique: { text: '🌱 农技实操', bg: 'rgba(16,185,129,0.15)', color: '#10b981', border: 'rgba(16,185,129,0.4)' },
            market: { text: '📊 市场行情', bg: 'rgba(245,158,11,0.15)', color: '#f59e0b', border: 'rgba(245,158,11,0.4)' },
            experience: { text: '⚠️ 避坑实录', bg: 'rgba(239,68,68,0.15)', color: '#ef4444', border: 'rgba(239,68,68,0.4)' },
            none: { text: '🚫 不加封面', bg: 'rgba(140,140,140,0.15)', color: '#a3b5d0', border: 'rgba(140,140,140,0.35)' }
        };
        const m = map[coverType] || map.poster;
        badge.textContent = m.text;
        badge.style.background = m.bg;
        badge.style.color = m.color;
        badge.style.borderColor = m.border;
    }
}
if (typeof window !== 'undefined') window.applyCoverTypeUISwitch = applyCoverTypeUISwitch;

// v10.9 —— 合成时封面类型切换回调（秒级切换播放器与文案）
async function onCoverTypeChange() {
    const sel = document.getElementById('coverType');
    if (!sel) return;
    const coverType = sel.value;
    applyCoverTypeUISwitch(coverType); // 立即切分区显示

    // 联动匹配：自动选择对应主题的片尾（静默同步片尾配置与播放器预置，禁止跳到片尾页签，禁止并发保存）
    const endingSel = document.getElementById('endingType');
    if (endingSel) {
        let targetEnding = coverType;
        if (coverType === 'poster') targetEnding = 'remotion';
        if (coverType === 'none') targetEnding = 'none';
        
        const opts = Array.from(endingSel.options).map(o => o.value);
        if (opts.includes(targetEnding) && endingSel.value !== targetEnding) {
            endingSel.value = targetEnding;
            if (typeof onEndingTypeChange === 'function') {
                await onEndingTypeChange({ switchPreview: false, showToastNotice: false, autoSave: false });
            }
        }
    }


    // 清除预设模板字符，保持留空以启用全自动动态渲染
    const knownDefaults = [
        '', '✦ 精品招商 · 现场直拍 ✦', '—— 农技实操指南 ——', '看清叶背 · 莫乱配药',
        '—— 市场行情快报 ——', '走货迟缓 · 切忌盲目', '—— 农业创业避坑 ——',
        '账没算透 · 别掏老本', '✦ 农业投资 · 血泪避坑 ✦', '账没算透 · 先别掏钱',
        '—— 2026 最新政策解读 ——', '拿到真金白银', '青白江25亩土地出租',
        '现场实勘随时交付', '现场实勘·随时交地'
    ];
    
    const ftEl = document.getElementById('coverFixedTitle');
    const subEl = document.getElementById('coverSubtitle');
    if (ftEl && knownDefaults.includes(ftEl.value.trim())) {
        ftEl.value = '';
    }
    if (subEl && knownDefaults.includes(subEl.value.trim())) {
        subEl.value = '';
    }

    updateLiveMockup();

    // 立即秒级切换左侧播放器到对应类型的预置视频，杜绝画面滞后
    const video = document.getElementById('videoCoverRemotion');
    const imgC = document.getElementById('imgCoverPreview');
    const videoSrcMap = {
        poster: '/static/previews/cover_remotion.mp4',
        policy: '/static/previews/policy_remotion.mp4',
        technique: '/static/previews/cover_technique.mp4',
        market: '/static/previews/cover_market.mp4',
        experience: '/static/previews/cover_experience.mp4',
    };

    if (coverType in videoSrcMap) {
        if (video) {
            const targetSrc = videoSrcMap[coverType];
            if (!video.src.endsWith(targetSrc)) {
                video.src = targetSrc;
            }
            video.style.opacity = '1';
            video.muted = true;
            video.play?.().catch(() => {});
        }
        if (imgC) imgC.style.opacity = '0';
    } else {
        if (video) { video.pause?.(); video.removeAttribute('src'); video.style.opacity = '0'; }
        if (imgC) imgC.style.opacity = '0';
    }

    await saveCoverOutroConfig(false);
    const nameMap = {
        poster: '📌 招商海报封面',
        policy: '📢 政策解读封面',
        technique: '🌱 农技实操封面',
        market: '📊 市场行情封面',
        experience: '⚠️ 避坑实录封面',
        none: '🚫 不加封面'
    };
    const label = nameMap[coverType] || coverType;
    if (typeof showToast === 'function') {
        showToast('合成封面类型已切换为：' + label, 'success');
    }
    try {
        if (typeof togglePreview === 'function') togglePreview('cover');
    } catch (_) {}
}
if (typeof window !== 'undefined') window.onCoverTypeChange = onCoverTypeChange;

async function onEndingTypeChange(options = {}) {
    const isOptionsObj = options && typeof options === 'object' && !(options instanceof Event);
    const switchPreview = isOptionsObj && 'switchPreview' in options ? !!options.switchPreview : true;
    const showToastNotice = isOptionsObj && 'showToastNotice' in options ? !!options.showToastNotice : true;
    const autoSave = isOptionsObj && 'autoSave' in options ? !!options.autoSave : true;

    const sel = document.getElementById('endingType');
    if (!sel) return;
    const endingType = sel.value;
    
    // 自动适配各专属片尾文案与官方配色
    const titleEl = document.getElementById('endingTitle');
    const subEl = document.getElementById('endingSubtitle');
    const guideEl = document.getElementById('endingGuide');
    
    const colorMap = {
        policy: {
            title: '芋灵辉 · 懂政策更懂农业',
            subtitle: '—— 政策算清 · 投资不踩雷 ——',
            guide: '✦ 关注防坑 · 科学种粮 ✦',
            titleColor: '#ffffff',
            subtitleColor: '#e0c080',
            guideColor: '#d4a24c',
            ringColor: '#d4a24c',
            bgColor1: '#0d2b4e',
            bgColor2: '#061a30',
        },
        technique: {
            title: '芋灵辉 · 田间地头农技参谋',
            subtitle: '—— 科学种植管护 · 农事少走弯路 ——',
            guide: '✦ 关注学实操 · 稳产多增收 ✦',
            titleColor: '#ffffff',
            subtitleColor: '#dcfce7',
            guideColor: '#a3e635',
            ringColor: '#84cc16',
            bgColor1: '#092e1b',
            bgColor2: '#04170d',
        },
        market: {
            title: '芋灵辉 · 产销直联情报中枢',
            subtitle: '—— 紧盯产地走势 · 掌握一手货源 ——',
            guide: '✦ 每日行情播报 · 买卖不踩空 ✦',
            titleColor: '#ffffff',
            subtitleColor: '#fef3c7',
            guideColor: '#fbbf24',
            ringColor: '#f59e0b',
            bgColor1: '#0b0f19',
            bgColor2: '#05070d',
        },
        experience: {
            title: '芋灵辉 · 农业创业避坑指南',
            subtitle: '—— 算透真实成本 · 守住血汗老本 ——',
            guide: '✦ 听行家大实话 · 创业不交学费 ✦',
            titleColor: '#ffffff',
            subtitleColor: '#ffe4e6',
            guideColor: '#fef08a',
            ringColor: '#facc15',
            bgColor1: '#181214',
            bgColor2: '#0d0708',
        },
        remotion: {
            title: '芋灵辉 · 懂地更懂你',
            subtitle: '科学种植 · 科技兴农',
            guide: '✦ 点赞 · 收藏 · 关注 ✦',
            titleColor: '#c62828',
            subtitleColor: '#5c4020',
            guideColor: '#b8860b',
            ringColor: '#c62828',
            bgColor1: '#faecc4',
            bgColor2: '#f7dfae',
        },
        static: {
            title: '芋灵辉 · 懂地更懂你',
            subtitle: '科学种植 · 科技兴农',
            guide: '✦ 点赞 · 收藏 · 关注 ✦',
            titleColor: '#f5c850',
            subtitleColor: '#aaaaaa',
            guideColor: '#22c55e',
            ringColor: '#22c55e',
            bgColor1: '#0a2314',
            bgColor2: '#0f3c23',
        },
    };

    const preset = colorMap[endingType];
    if (preset) {
        if (titleEl) titleEl.value = preset.title;
        if (subEl) subEl.value = preset.subtitle;
        if (guideEl) guideEl.value = preset.guide;
        if (document.getElementById('endingTitleColor')) document.getElementById('endingTitleColor').value = preset.titleColor;
        if (document.getElementById('endingSubtitleColor')) document.getElementById('endingSubtitleColor').value = preset.subtitleColor;
        if (document.getElementById('endingGuideColor')) document.getElementById('endingGuideColor').value = preset.guideColor;
        if (document.getElementById('endingRingColor')) document.getElementById('endingRingColor').value = preset.ringColor;
        if (document.getElementById('endingBgColor1')) document.getElementById('endingBgColor1').value = preset.bgColor1;
        if (document.getElementById('endingBgColor2')) document.getElementById('endingBgColor2').value = preset.bgColor2;
    }

    // 触发底层 HTML Mockup 即时重绘
    if (typeof updateLiveMockup === 'function') updateLiveMockup();

    // 立即秒级切换右侧播放器到对应类型的预置片尾视频
    const videoE = document.getElementById('videoEndingRemotion');
    const imgE = document.getElementById('imgEndingPreview');
    const endingVideoSrcMap = {
        remotion: '/static/previews/ending_remotion.mp4',
        policy: '/static/previews/ending_policy.mp4',
        technique: '/static/previews/ending_technique.mp4',
        market: '/static/previews/ending_market.mp4',
        experience: '/static/previews/ending_experience.mp4',
    };

    if (endingType in endingVideoSrcMap) {
        if (videoE) {
            const targetSrc = endingVideoSrcMap[endingType];
            videoE.src = targetSrc + '?t=' + Date.now();
            try { videoE.load?.(); } catch (_) {}
            videoE.style.opacity = '1';
            videoE.muted = true;
            videoE.play?.().catch(() => {});
        }
        if (imgE) {
            imgE.style.opacity = '0';
            imgE.style.display = 'none';
        }
    } else if (endingType === 'static') {
        if (videoE) { videoE.pause?.(); videoE.removeAttribute('src'); videoE.style.opacity = '0'; }
        if (imgE) {
            imgE.style.display = 'block';
            imgE.style.opacity = '1';
            imgE.src = `/static/previews/ending_preview.jpg?t=${Date.now()}`;
        }
    } else {
        // none
        if (videoE) { videoE.pause?.(); videoE.removeAttribute('src'); videoE.style.opacity = '0'; }
        if (imgE) {
            imgE.style.opacity = '0';
            imgE.style.display = 'none';
        }
    }

    const nameMap = {
        remotion: '🎬 Remotion 招商海报片尾',
        policy: '📢 Remotion 政策解读片尾',
        technique: '🌱 Remotion 农技实操片尾',
        market: '📊 Remotion 市场行情片尾',
        experience: '⚠️ Remotion 避坑实录片尾',
        static: '🖼️ PIL 静态片尾',
        none: '🚫 不加片尾'
    };
    const label = nameMap[endingType] || endingType;

    const btnActionEnding = document.getElementById('btnActionPreviewEnding');
    if (btnActionEnding && document.getElementById('endingConfigPanel')?.style?.display !== 'none') {
        if (endingType === 'none' || endingType === 'static') {
            btnActionEnding.style.display = 'none';
        } else {
            btnActionEnding.style.display = '';
            // 把前面图标和 Remotion 前缀剥离，做个干净的标签，如“市场行情片尾”
            const pureName = label.replace(/.*?Remotion\s*/, '');
            btnActionEnding.textContent = `🎬 预览 ${pureName}`;
        }
    }

    if (autoSave) {
        await saveCoverOutroConfig(false);
    }
    if (showToastNotice && typeof showToast === 'function') {
        showToast('合成片尾类型已切换为：' + label, 'success');
    }
    if (switchPreview) {
        try {
            if (typeof togglePreview === 'function') togglePreview('ending');
        } catch (_) {}
    }
}
if (typeof window !== 'undefined') window.onEndingTypeChange = onEndingTypeChange;

// v10.11 —— 封面/政策封面背景来源三态切换
async function onCoverBgSourceChange() {
    await saveCoverOutroConfig(false);
    const val = document.getElementById('coverBgSource')?.value || 'first_frame';
    const nameMap = { first_frame: '🎞️ 采用素材第一帧', upload: '🖼️ 手工上传背景图', none: '🎨 纯主题色渐变' };
    const bgStatus = document.getElementById('coverBgStatus');
    if (bgStatus) {
        if (val === 'first_frame') safeSetHTML(bgStatus, `🎞️ 合成时自动抽本行素材第一帧`);
        else if (val === 'none') safeSetHTML(bgStatus, `🎨 无背景，纯主题色渐变`);
    }
    if (typeof showToast === 'function') showToast('招商封面背景来源已切换为：' + (nameMap[val] || val), 'success');
}
async function onPolicyBgSourceChange() {
    await saveCoverOutroConfig(false);
    const val = document.getElementById('policyBgSource')?.value || 'first_frame';
    const nameMap = { first_frame: '🎞️ 采用素材第一帧', upload: '🖼️ 手工上传背景图', none: '🎨 纯主题色渐变' };
    const bgStatus = document.getElementById('policyBgStatus');
    if (bgStatus) {
        if (val === 'first_frame') safeSetHTML(bgStatus, `🎞️ 合成时自动抽本行素材第一帧`);
        else if (val === 'none') safeSetHTML(bgStatus, `🎨 无背景，纯主题色渐变`);
    }
    if (typeof showToast === 'function') showToast('政策封面背景来源已切换为：' + (nameMap[val] || val), 'success');
}

async function uploadPolicyBg(evt) {
    const file = evt.target.files && evt.target.files[0];
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) { showToast('背景图不能超过 8MB', 'error'); return; }
    const reader = new FileReader();
    reader.onload = async (e) => {
        try {
            const res = await api('upload_policy_bg', { data_url: e.target.result });
            if (res && res.success) {
                showToast('政策封面背景图已上传', 'success');
                const sel = document.getElementById('policyBgSource');
                if (sel) sel.value = 'upload';
                await saveCoverOutroConfig(false);
                const bgStatus = document.getElementById('policyBgStatus');
                if (bgStatus) {
                    const fname = String(res.path || '').split('/').pop();
                    safeSetHTML(bgStatus, `✅ 已设置：<span style="color:#22c55e">${fname}</span>`);
                }
            } else {
                showToast('上传失败：' + (res && res.error || 'unknown'), 'error');
            }
        } catch (err) {
            showToast('上传异常：' + err.message, 'error');
        }
    };
    reader.readAsDataURL(file);
}

async function clearPolicyBg() {
    if (!await confirm('确定清除政策封面背景图？（背景来源将回落到"素材第一帧"）')) return;
    try {
        const cfgRes = await api('get_cover_outro_config');
        if (!cfgRes || !cfgRes.success) return;
        const cfg = cfgRes.config || {};
        cfg.policy_bg_enabled = false;
        cfg.policy_bg_path = '';
        cfg.policy_bg_source = 'first_frame';
        await api('save_cover_outro_config', { config: cfg });
        const sel = document.getElementById('policyBgSource');
        if (sel) sel.value = 'first_frame';
        const bgStatus = document.getElementById('policyBgStatus');
        safeSetHTML(bgStatus, `🎞️ 合成时自动抽本行素材第一帧`);
        showToast('政策封面背景图已清除', 'success');
    } catch (e) {
        showToast('清除异常：' + e.message, 'error');
    }
}

if (typeof window !== 'undefined') {
    window.onCoverBgSourceChange = onCoverBgSourceChange;
    window.onPolicyBgSourceChange = onPolicyBgSourceChange;
    window.uploadPolicyBg = uploadPolicyBg;
    window.clearPolicyBg = clearPolicyBg;
}
