/**
 * universal_history_ledger.js
 * 8899 工作台通用 5 列全息执行台账与在页直接预览引擎 (Zero-Download Engine)
 * 对标外贸作战台与老程造价管理高保真标准
 */

(function() {
    const HISTORY_PAGE_SIZE = 40;
    const IMAGE_EXT_RE = /\.(png|jpe?g|webp|gif|bmp|svg)(?:$|[?#])/i;

    function ensureHistoryStyles() {
        if (document.getElementById('uhl-history-styles')) return;
        const style = document.createElement('style');
        style.id = 'uhl-history-styles';
        style.textContent = [
            '.uhl-head,.uhl-row{display:grid;grid-template-columns:125px 120px 145px minmax(0,1fr) minmax(168px,220px);gap:10px;}',
            '.uhl-head{padding:9px 12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;font-size:12px;font-weight:600;color:#475569;margin-bottom:8px;}',
            '.uhl-row{align-items:flex-start;padding:10px 12px;background:#fff;border:1px solid #e2e8f0;border-radius:8px;font-size:12px;box-shadow:0 1px 2px rgba(0,0,0,0.02);}',
            '.uhl-row:hover{background:#fcfdfc;}',
            '.uhl-evidence{min-width:0;display:flex;flex-direction:column;align-items:flex-end;gap:6px;}',
            '.uhl-empty{color:#3e5148;font-size:11px;}',
            '.uhl-file-btn{display:block;max-width:100%;padding:3px 8px;font-size:11px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:4px;color:#9a3412;cursor:pointer;font-weight:600;white-space:normal;overflow-wrap:anywhere;word-break:break-word;text-align:right;text-decoration:none;line-height:1.35;}',
            '.uhl-file-btn[data-uhl-tone="sheet"]{color:#166534;}',
            '.uhl-file-btn[data-uhl-tone="markdown"]{color:#075985;border-color:#bae6fd;background:#f0f9ff;}',
            '.uhl-thumb-btn{display:flex;flex-direction:column;align-items:flex-end;gap:4px;width:100%;padding:4px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;cursor:pointer;}',
            '.uhl-thumb-btn img{width:100%;height:92px;object-fit:cover;object-position:top left;border-radius:4px;background:#0b1329;}',
            '.uhl-thumb-name{font-size:11px;font-weight:600;color:#075985;white-space:normal;overflow-wrap:anywhere;text-align:right;line-height:1.35;}',
            '.uhl-missing{font-size:11px;font-weight:600;color:#b91c1c;background:#fef2f2;border:1px solid #fecaca;border-radius:4px;padding:6px 8px;white-space:normal;overflow-wrap:anywhere;text-align:right;line-height:1.4;}',
            '.uhl-pager{display:flex;justify-content:flex-end;align-items:center;gap:8px;padding:8px 4px 2px;font-size:12px;color:#475569;}',
            '.uhl-pager button{padding:4px 10px;border-radius:6px;border:1px solid #cbd5e1;background:#fff;cursor:pointer;}',
            '.uhl-pager button:disabled{opacity:0.45;cursor:default;}',
            '.uhl-preview-frame{width:100%;height:100%;display:flex;justify-content:center;align-items:center;background:#0b1329;padding:20px;overflow:auto;box-sizing:border-box;}',
            '.uhl-preview-frame img{max-width:100%;max-height:100%;object-fit:contain;border-radius:6px;box-shadow:0 8px 32px rgba(0,0,0,0.6);}',
            '.uhl-preview-frame .uhl-missing{max-width:520px;font-size:16px;text-align:center;}',
            '@media (max-width:760px){.uhl-head{display:none;}.uhl-row{grid-template-columns:1fr;}.uhl-evidence,.uhl-thumb-btn{align-items:stretch;}.uhl-thumb-name,.uhl-file-btn,.uhl-missing{text-align:left;}.uhl-pager{justify-content:space-between;flex-wrap:wrap;}}'
        ].join('');
        document.head.appendChild(style);
    }

    ensureHistoryStyles();

    function evidenceFileName(url, title) {
        const raw = String(title || url || '');
        let text = raw;
        try {
            text = decodeURIComponent(raw.split('?')[0].split('#')[0]);
        } catch (e) { /* 保留原字符串 */ }
        const slash = text.lastIndexOf('/');
        const name = slash >= 0 ? text.slice(slash + 1) : text;
        return name || '文件';
    }

    function isImageUrl(url) {
        return IMAGE_EXT_RE.test(String(url || '').split('?')[0].split('#')[0]);
    }

    function normalizeEvidencePart(part, first) {
        const text = String(part || '').trim();
        if (!text) return '';
        const embedded = text.match(/^(?:\/ft-evidence\/)?(https?:\/\/\S+)$/i);
        if (embedded) return embedded[1];
        if (/^https?:\/\//i.test(text) || text.startsWith('/')) return text;
        const base = String(first || '');
        if (base.startsWith('/ft-evidence/')) return '/ft-evidence/' + text.replace(/^\/+/, '');
        const ops = base.match(/^(\/ops-evidence\/[^/]+\/)/);
        if (ops) return ops[1] + text.replace(/^\/+/, '');
        return '/ft-evidence/' + text.replace(/^\/+/, '');
    }

    function splitEvidenceLinks(links) {
        const out = [];
        (links || []).forEach(function(link) {
            const url = String((link && link.url) || '');
            if (!url.includes(';')) {
                out.push(link);
                return;
            }
            const parts = url.split(/\s*;\s*/).map(function(item) { return item.trim(); }).filter(Boolean);
            if (parts.length < 2) {
                out.push(link);
                return;
            }
            parts.forEach(function(part) {
                const nextUrl = normalizeEvidencePart(part, parts[0]);
                const name = evidenceFileName(nextUrl, '');
                out.push(Object.assign({}, link, {
                    url: nextUrl,
                    label: name,
                    title: name
                }));
            });
        });
        return out;
    }

    function unwrapEvidenceUrl(url) {
        const text = String(url || '').trim();
        const embedded = text.match(/^\/ft-evidence\/(https?:\/\/\S+)$/i);
        return embedded ? embedded[1] : text;
    }

    function evidenceItemHtml(link, openName) {
        const url = unwrapEvidenceUrl((link && link.url) || '');
        const title = String((link && (link.title || link.label)) || '');
        const name = evidenceFileName(url, title);
        const missing = !!(link && (link.missing === true || link.status === 'missing'));
        if (missing || !url) {
            return '<div class="uhl-missing">文件不在 ' + escapeHtml(name) + '</div>';
        }
        if (/^https?:\/\//i.test(url) && !isImageUrl(url)) {
            return '<a class="uhl-file-btn" data-uhl-tone="file" href="' + escapeHtml(url) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(name) + '</a>';
        }
        const kind = String((link && link.kind) || '');
        const image = isImageUrl(url);
        const sheet = /\.(xlsx|xlsm|csv)(?:$|[?#])/i.test(url.split('?')[0].split('#')[0]);
        const isMd = /\.(md|markdown)(?:$|[?#])/i.test(url.split('?')[0].split('#')[0]);
        const tone = image ? 'image' : (sheet ? 'sheet' : (isMd ? 'markdown' : 'file'));
        const openerName = isMd ? 'openUniversalMdInTypora' : (openName || 'openUniversalFilePreview');
        const resolvedKind = image ? 'image' : (isMd ? 'markdown' : kind);
        const attrs = ' data-uhl-open="' + escapeHtml(openerName) + '"'
            + ' data-uhl-url="' + escapeHtml(url) + '"'
            + ' data-uhl-title="' + escapeHtml(title || name) + '"'
            + ' data-uhl-kind="' + escapeHtml(resolvedKind) + '"'
            + ' data-uhl-tone="' + tone + '"';
        if (image) {
            return '<button type="button" class="uhl-open uhl-thumb-btn"' + attrs + ' title="打开 ' + escapeHtml(name) + '">'
                + '<img src="' + escapeHtml(url) + '" alt="' + escapeHtml(name) + '" data-uhl-name="' + escapeHtml(name) + '" onerror="window.uhlShowImageMissing(this)">'
                + '<span class="uhl-thumb-name">' + escapeHtml(name) + '</span></button>';
        }
        if (isMd) {
            const previewAttrs = ' data-uhl-open="openUniversalFilePreview"'
                + ' data-uhl-url="' + escapeHtml(url) + '"'
                + ' data-uhl-title="' + escapeHtml(title || name) + '"'
                + ' data-uhl-kind="markdown"'
                + ' data-uhl-tone="markdown"';
            const typoraAttrs = ' data-uhl-open="openUniversalMdInTypora"'
                + ' data-uhl-url="' + escapeHtml(url) + '"'
                + ' data-uhl-title="' + escapeHtml(title || name) + '"'
                + ' data-uhl-kind="markdown"'
                + ' data-uhl-tone="markdown"';
            return '<span style="display:inline-flex; gap:4px; align-items:center; max-width:100%; justify-content:flex-end;">'
                + '<button type="button" class="uhl-open uhl-file-btn"' + previewAttrs + ' style="min-width:0; flex:1;" title="在工作台直接全息预览 ' + escapeHtml(name) + '"><span style="margin-right:4px;">👁️</span>' + escapeHtml(name) + '</button>'
                + '<button type="button" class="uhl-open uhl-file-btn"' + typoraAttrs + ' style="padding:2px 7px; font-size:11px; opacity:0.9; white-space:nowrap; word-break:keep-all; overflow-wrap:normal; flex-shrink:0;" title="使用电脑上的 Typora 打开此文档">💻 Typora</button>'
                + '</span>';
        }
        const btnTitle = '打开 ' + escapeHtml(name);
        const iconPrefix = '';
        return '<button type="button" class="uhl-open uhl-file-btn"' + attrs + ' title="' + btnTitle + '">' + iconPrefix + escapeHtml(name) + '</button>';
    }

    window.uhlEvidenceHtml = function(links, openName) {
        const items = splitEvidenceLinks(links);
        if (!items.length) return '<span class="uhl-empty">无附件</span>';
        return items.map(function(link) {
            return evidenceItemHtml(link, openName || 'openUniversalFilePreview');
        }).join('');
    };

    window.uhlShowImageMissing = function(img) {
        if (!img) return;
        const name = img.getAttribute('data-uhl-name') || img.getAttribute('alt') || '';
        const note = document.createElement('div');
        note.className = 'uhl-missing';
        note.textContent = name ? ('文件不在 ' + name) : '文件不在';
        const frame = img.closest ? img.closest('.uhl-thumb-btn') : null;
        if (frame) frame.replaceWith(note);
        else if (img.parentElement) img.parentElement.replaceChildren(note);
    };

    window.uhlPreviewImageHtml = function(url, title) {
        const name = evidenceFileName(url, title);
        return '<div class="uhl-preview-frame"><img src="' + escapeHtml(url) + '" alt="' + escapeHtml(name) + '" data-uhl-name="' + escapeHtml(name) + '" onerror="window.uhlShowImageMissing(this)"></div>';
    };

    if (!window._uhlOpenBound) {
        window._uhlOpenBound = true;
        document.addEventListener('click', function(event) {
            const btn = event.target && event.target.closest ? event.target.closest('.uhl-open') : null;
            if (!btn) return;
            const opener = window[btn.getAttribute('data-uhl-open') || 'openUniversalFilePreview'];
            if (typeof opener !== 'function') return;
            opener(btn.getAttribute('data-uhl-url') || '', btn.getAttribute('data-uhl-title') || '', btn.getAttribute('data-uhl-kind') || '');
        });
    }

    function ensurePreviewOverlay() {
        if (document.getElementById('universal-file-preview-overlay')) return;

        const overlayHtml = `
        <div id="universal-file-preview-overlay" style="display:none; position:fixed; top:0; left:0; width:100vw; height:100vh; background:rgba(15,23,42,0.85); z-index:9999; justify-content:center; align-items:center; backdrop-filter:blur(5px);">
            <div id="universal-file-preview-window" style="background:#fff; border-radius:12px; width:94vw; max-width:1320px; height:88vh; max-height:900px; box-shadow:0 25px 50px -12px rgba(0,0,0,0.5); display:flex; flex-direction:column; overflow:hidden; border:1px solid #cbd5e1;">
                <div style="padding:10px 18px; background:#0f172a; color:#f8fafc; display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #334155; flex-shrink:0;">
                    <div style="display:flex; align-items:center; gap:10px; min-width:0;">
                        <span id="universal-preview-icon" style="font-size:20px;">📄</span>
                        <span id="universal-preview-title" style="font-size:14px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:680px; color:#f1f5f9;">文件预览</span>
                        <span id="universal-preview-tag" style="font-size:11px; background:rgba(15,118,110,0.4); border:1px solid #0f766e; color:#5eead4; padding:2px 8px; border-radius:4px; font-weight:600;">直接打开</span>
                    </div>
                    <div style="display:flex; align-items:center; gap:10px;">
                        <button id="universal-preview-typora-btn" type="button" style="display:none; background:#0284c7; color:#fff; border:none; padding:4px 12px; border-radius:6px; font-size:12px; font-weight:600; cursor:pointer; align-items:center; gap:4px; transition:background 0.2s;" onmouseover="this.style.background='#0369a1'" onmouseout="this.style.background='#0284c7'" title="使用电脑上的 Typora.app 直接打开此文件">💻 用 Typora 打开</button>
                        <span id="universal-preview-meta" style="font-size:12px; color:#94a3b8;"></span>
                        <button onclick="window.closeUniversalFilePreview()" style="background:rgba(255,255,255,0.15); border:none; color:white; width:30px; height:30px; border-radius:6px; font-size:16px; font-weight:bold; cursor:pointer; display:flex; align-items:center; justify-content:center; transition:background 0.2s;" onmouseover="this.style.background='rgba(239,68,68,0.8)'" onmouseout="this.style.background='rgba(255,255,255,0.15)'" title="关闭预览 (Esc)">✕</button>
                    </div>
                </div>
                <div id="universal-preview-sheet-tabs" style="display:none; background:#f1f5f9; padding:6px 14px; border-bottom:1px solid #cbd5e1; gap:6px; align-items:center; overflow-x:auto; flex-shrink:0;"></div>
                <div id="universal-preview-body" style="flex:1; overflow:auto; position:relative; background:#f8fafc;"></div>
            </div>
        </div>`;

        const div = document.createElement('div');
        div.innerHTML = overlayHtml;
        document.body.appendChild(div.firstElementChild);

        window.addEventListener('keydown', function(e) {
            if (e.key === 'Escape') {
                window.closeUniversalFilePreview();
            }
        });
    }

    window.closeUniversalFilePreview = function() {
        const overlay = document.getElementById('universal-file-preview-overlay');
        if (overlay) overlay.style.display = 'none';
        const body = document.getElementById('universal-preview-body');
        if (body) body.innerHTML = '';
        const tabs = document.getElementById('universal-preview-sheet-tabs');
        if (tabs) {
            tabs.innerHTML = '';
            tabs.style.display = 'none';
        }
        const typoraBtn = document.getElementById('universal-preview-typora-btn');
        if (typoraBtn) {
            typoraBtn.style.display = 'none';
            typoraBtn.onclick = null;
        }
        window.CURRENT_UNIVERSAL_WORKBOOK = null;
    };

    function renderMarkdownToHtml(md) {
        if (!md) return '';
        const lines = String(md).replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n');
        const out = [];
        let inCode = false;
        let codeBuf = [];
        let inTable = false;
        let tableRows = [];
        let inList = false;
        let listType = 'ul';

        function flushTable() {
            if (!inTable || !tableRows.length) { inTable = false; tableRows = []; return; }
            let html = '<div style="overflow-x:auto; margin:14px 0;"><table style="border-collapse:collapse; width:100%; font-size:13px; border:1px solid #cbd5e1; background:#fff; border-radius:6px; overflow:hidden;">';
            tableRows.forEach(function(row, idx) {
                if (idx === 1 && row.every(function(cell) { return /^:?-+:?$/.test(cell.trim()); })) return;
                const tag = idx === 0 ? 'th' : 'td';
                const bg = idx === 0 ? 'background:#f1f5f9; font-weight:700; color:#1e293b;' : (idx % 2 === 0 ? 'background:#f8fafc;' : 'background:#fff;');
                html += '<tr style="' + bg + '">';
                row.forEach(function(cell) {
                    html += '<' + tag + ' style="border:1px solid #cbd5e1; padding:8px 12px; text-align:left;">' + inlineFormat(cell.trim()) + '</' + tag + '>';
                });
                html += '</tr>';
            });
            html += '</table></div>';
            out.push(html);
            inTable = false;
            tableRows = [];
        }

        function flushList() {
            if (!inList) return;
            out.push('</' + listType + '>');
            inList = false;
        }

        function inlineFormat(text) {
            let s = escapeHtml(text);
            s = s.replace(/`([^`]+)`/g, '<code style="background:#f1f5f9; color:#0f766e; padding:2px 6px; border-radius:4px; font-size:12px; font-family:monospace; border:1px solid #e2e8f0;">$1</code>');
            s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
            s = s.replace(/__([^_]+)__/g, '<strong>$1</strong>');
            s = s.replace(/\*([^*]+)\*/g, '<em>$1</em>');
            s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer" style="color:#0284c7; text-decoration:underline;">$1</a>');
            return s;
        }

        for (let i = 0; i < lines.length; i++) {
            const line = lines[i];
            const trimmed = line.trim();

            if (trimmed.startsWith('```')) {
                if (inCode) {
                    out.push('<pre style="background:#0f172a; color:#f8fafc; padding:14px 18px; border-radius:8px; overflow-x:auto; font-size:12px; line-height:1.5; font-family:monospace; margin:12px 0;"><code>' + escapeHtml(codeBuf.join('\n')) + '</code></pre>');
                    codeBuf = [];
                    inCode = false;
                } else {
                    flushTable();
                    flushList();
                    inCode = true;
                }
                continue;
            }
            if (inCode) {
                codeBuf.push(line);
                continue;
            }

            if (trimmed.startsWith('|') && trimmed.endsWith('|')) {
                flushList();
                inTable = true;
                const cells = trimmed.slice(1, -1).split('|');
                tableRows.push(cells);
                continue;
            } else if (inTable) {
                flushTable();
            }

            if (!trimmed) {
                flushList();
                continue;
            }

            if (/^(\-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
                flushList();
                out.push('<hr style="border:none; border-top:1px solid #e2e8f0; margin:18px 0;">');
                continue;
            }

            const hMatch = trimmed.match(/^(#{1,6})\s+(.+)$/);
            if (hMatch) {
                flushList();
                const level = hMatch[1].length;
                const content = inlineFormat(hMatch[2]);
                const sizes = { 1: '22px', 2: '18px', 3: '16px', 4: '14px', 5: '13px', 6: '12px' };
                const margins = { 1: '18px 0 10px 0', 2: '16px 0 8px 0', 3: '14px 0 6px 0', 4: '12px 0 6px 0' };
                const borders = level <= 2 ? 'border-bottom:1px solid #e2e8f0; padding-bottom:6px;' : '';
                out.push('<h' + level + ' style="font-size:' + (sizes[level] || '14px') + '; font-weight:700; color:#0f172a; margin:' + (margins[level] || '10px 0') + '; ' + borders + '">' + content + '</h' + level + '>');
                continue;
            }

            if (trimmed.startsWith('>')) {
                flushList();
                const quoteContent = inlineFormat(trimmed.replace(/^>\s*/, ''));
                out.push('<blockquote style="margin:8px 0; padding:8px 14px; border-left:4px solid #0284c7; background:#f0f9ff; color:#334155; border-radius:0 6px 6px 0; font-size:13px; line-height:1.6;">' + quoteContent + '</blockquote>');
                continue;
            }

            if (/^[-*+]\s+/.test(trimmed)) {
                if (!inList || listType !== 'ul') {
                    flushList();
                    inList = true;
                    listType = 'ul';
                    out.push('<ul style="margin:8px 0; padding-left:22px; color:#334155; font-size:13px; line-height:1.6;">');
                }
                out.push('<li style="margin:3px 0;">' + inlineFormat(trimmed.replace(/^[-*+]\s+/, '')) + '</li>');
                continue;
            }

            const olMatch = trimmed.match(/^\d+\.\s+(.+)$/);
            if (olMatch) {
                if (!inList || listType !== 'ol') {
                    flushList();
                    inList = true;
                    listType = 'ol';
                    out.push('<ol style="margin:8px 0; padding-left:22px; color:#334155; font-size:13px; line-height:1.6;">');
                }
                out.push('<li style="margin:3px 0;">' + inlineFormat(olMatch[1]) + '</li>');
                continue;
            }

            flushList();
            out.push('<p style="margin:8px 0; font-size:13px; line-height:1.65; color:#334155;">' + inlineFormat(trimmed) + '</p>');
        }

        if (inCode) {
            out.push('<pre style="background:#0f172a; color:#f8fafc; padding:14px 18px; border-radius:8px; overflow-x:auto; font-size:12px; line-height:1.5; font-family:monospace; margin:12px 0;"><code>' + escapeHtml(codeBuf.join('\n')) + '</code></pre>');
        }
        flushTable();
        flushList();

        return out.join('\n');
    }

    window.openUniversalMdInTypora = async function(url, title) {
        const cleanTitle = title || evidenceFileName(url, 'Markdown 文档');
        if (typeof showToast === 'function') {
            showToast('正在调起电脑上的 Typora 打开 ' + cleanTitle + '...', 'info');
        }
        try {
            let res = null;
            if (typeof api === 'function') {
                res = await api('open_in_typora', { url: url, title: cleanTitle });
            } else {
                const resp = await fetch('/api/open_in_typora', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ url: url, title: cleanTitle })
                });
                res = await resp.json();
            }
            if (res && res.success) {
                if (typeof showToast === 'function') {
                    showToast('✅ 已直接采用电脑上的 Typora 打开：' + cleanTitle, 'success');
                }
                return;
            }
            throw new Error((res && (res.error || res.message)) || 'Typora 调起失败');
        } catch (err) {
            console.warn('Typora 调起失败，降级为工作台内在线预览:', err);
            if (typeof showToast === 'function') {
                showToast('Typora 调起提示: ' + (err.message || '无法直接调起') + '，已降级在工作台内阅读', 'warning');
            }
            window.openUniversalFilePreview(url, cleanTitle, 'markdown');
        }
    };

    window.openUniversalFilePreview = async function(url, title, kind) {
        ensurePreviewOverlay();
        const overlay = document.getElementById('universal-file-preview-overlay');
        const titleEl = document.getElementById('universal-preview-title');
        const iconEl = document.getElementById('universal-preview-icon');
        const tagEl = document.getElementById('universal-preview-tag');
        const metaEl = document.getElementById('universal-preview-meta');
        const sheetTabsEl = document.getElementById('universal-preview-sheet-tabs');
        const bodyEl = document.getElementById('universal-preview-body');

        if (!overlay || !bodyEl) return;

        overlay.style.display = 'flex';
        bodyEl.innerHTML = '<div style="display:flex;justify-content:center;align-items:center;height:100%;color:#64748b;font-size:14px;gap:8px;"><span style="font-size:22px;">⏳</span> 正在打开并解析文件内容，彻底杜绝下载...</div>';
        if (titleEl) titleEl.textContent = title || '文件预览';
        if (sheetTabsEl) {
            sheetTabsEl.innerHTML = '';
            sheetTabsEl.style.display = 'none';
        }
        if (metaEl) metaEl.textContent = '';

        const pathOnly = String(url || '').split('?')[0].split('#')[0];
        const isImage = isImageUrl(pathOnly);
        const isExcel = kind === 'excel' || /\.(xlsx|xlsm|csv)$/i.test(pathOnly);
        const isPdf = kind === 'pdf' || /\.pdf$/i.test(pathOnly);
        const isMd = kind === 'markdown' || /\.(md|markdown)$/i.test(pathOnly);

        const typoraBtnEl = document.getElementById('universal-preview-typora-btn');
        if (typoraBtnEl) {
            typoraBtnEl.style.display = isMd ? 'inline-flex' : 'none';
            if (isMd) {
                typoraBtnEl.onclick = function() {
                    window.openUniversalMdInTypora(url, title);
                };
            }
        }

        if (isImage) {
            if (iconEl) iconEl.textContent = '📸';
            if (tagEl) tagEl.textContent = '底稿/运行截图';
            bodyEl.innerHTML = window.uhlPreviewImageHtml(url, title);
        } else if (isExcel) {
            if (iconEl) iconEl.textContent = '📊';
            if (tagEl) tagEl.textContent = '交互式电子表格 (SheetJS)';
            try {
                if (typeof window.ensureXlsx === 'function') {
                    await window.ensureXlsx();
                }
                if (typeof window.XLSX === 'undefined') {
                    throw new Error('本地电子表格解析库 (xlsx.full.min.js) 未就绪');
                }
                const res = await fetch(url);
                if (!res.ok) throw new Error(`加载表格文件失败 (HTTP ${res.status})`);
                const arrayBuffer = await res.arrayBuffer();
                const workbook = XLSX.read(new Uint8Array(arrayBuffer), { type: 'array' });
                window.CURRENT_UNIVERSAL_WORKBOOK = workbook;

                if (!workbook.SheetNames || workbook.SheetNames.length === 0) {
                    throw new Error('表格中未找到有效工作表');
                }

                if (sheetTabsEl) {
                    sheetTabsEl.style.display = 'flex';
                    sheetTabsEl.innerHTML = workbook.SheetNames.map((name, i) => {
                        const activeStyle = i === 0
                            ? 'background:#0f766e; color:#fff; font-weight:700; border:none;'
                            : 'background:#fff; color:#475569; border:1px solid #cbd5e1;';
                        const safeSheetName = name.replace(/'/g, "\\'");
                        return `<button type="button" class="universal-sheet-tab-btn" onclick="window.switchUniversalPreviewSheet('${safeSheetName}', this)" style="padding:5px 14px; border-radius:6px; font-size:12px; cursor:pointer; transition:all 0.15s; ${activeStyle}">${escapeHtml(name)}</button>`;
                    }).join('');
                }

                window.renderUniversalPreviewSheet(workbook.SheetNames[0]);
            } catch (err) {
                bodyEl.innerHTML = `<div style="display:flex;flex-direction:column;justify-content:center;align-items:center;height:100%;color:#ef4444;gap:10px;"><span style="font-size:24px;">⚠️</span><span>电子表格解析失败: ${escapeHtml(err.message || '未知错误')}</span></div>`;
            }
        } else if (isPdf) {
            if (iconEl) iconEl.textContent = '📑';
            if (tagEl) tagEl.textContent = 'PDF 文档在线阅读';
            bodyEl.innerHTML = `<iframe src="${escapeHtml(url)}" style="width:100%; height:100%; border:none;" title="${escapeHtml(title)}"></iframe>`;
        } else if (isMd) {
            if (iconEl) iconEl.textContent = '📝';
            if (tagEl) tagEl.textContent = 'Markdown (Typora 直开)';
            try {
                const res = await fetch(url);
                if (!res.ok) throw new Error(`HTTP ${res.status}`);
                const text = await res.text();
                const renderedHtml = renderMarkdownToHtml(text);
                const safeUrl = escapeHtml(url);
                const safeTitle = escapeHtml(title || '文档');
                bodyEl.innerHTML = `
                    <div style="background:#eff6ff; border-bottom:1px solid #bfdbfe; padding:8px 18px; display:flex; justify-content:space-between; align-items:center; flex-shrink:0;">
                        <span style="font-size:12px; color:#1e40af;">💡 本地 Markdown 文档已就绪，推荐直接在电脑的 <b>Typora.app</b> 中编辑与查阅</span>
                        <button type="button" class="uhl-open-typora-action-btn" style="background:#0284c7; color:#fff; border:none; padding:5px 14px; border-radius:6px; font-size:12px; font-weight:600; cursor:pointer;">💻 立即在 Typora 中打开</button>
                    </div>
                    <div class="uhl-markdown-body" style="padding:28px 36px; max-width:980px; margin:0 auto; background:#fff; min-height:100%; box-shadow:0 1px 3px rgba(0,0,0,0.05); font-family:-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; line-height:1.7; color:#1e293b; box-sizing:border-box;">
                        ${renderedHtml}
                    </div>
                `;
                const actionBtn = bodyEl.querySelector('.uhl-open-typora-action-btn');
                if (actionBtn) {
                    actionBtn.onclick = function() {
                        window.openUniversalMdInTypora(url, title);
                    };
                }
            } catch(e) {
                bodyEl.innerHTML = `<div style="padding:20px;color:#ef4444;">无法读取文件: ${escapeHtml(e.message)}</div>`;
            }
        } else {
            // 文本/代码/报告
            if (iconEl) iconEl.textContent = '📝';
            if (tagEl) tagEl.textContent = '文本/代码直接阅读';
            try {
                const res = await fetch(url);
                if (!res.ok) throw new Error(`HTTP ${res.status}`);
                const text = await res.text();
                bodyEl.innerHTML = `<pre style="margin:0; padding:20px; font-family:monospace; font-size:13px; line-height:1.6; color:#1e293b; background:#fff; white-space:pre-wrap; word-break:break-all;">${escapeHtml(text)}</pre>`;
            } catch(e) {
                bodyEl.innerHTML = `<div style="padding:20px;color:#ef4444;">无法直接阅读文件: ${escapeHtml(e.message)}</div>`;
            }
        }
    };

    window.switchUniversalPreviewSheet = function(sheetName, btnEl) {
        document.querySelectorAll('.universal-sheet-tab-btn').forEach(btn => {
            btn.style.background = '#fff';
            btn.style.color = '#475569';
            btn.style.fontWeight = 'normal';
            btn.style.border = '1px solid #cbd5e1';
        });
        if (btnEl) {
            btnEl.style.background = '#0f766e';
            btnEl.style.color = '#fff';
            btnEl.style.fontWeight = '700';
            btnEl.style.border = 'none';
        }
        window.renderUniversalPreviewSheet(sheetName);
    };

    window.renderUniversalPreviewSheet = function(sheetName) {
        const bodyEl = document.getElementById('universal-preview-body');
        const metaEl = document.getElementById('universal-preview-meta');
        const workbook = window.CURRENT_UNIVERSAL_WORKBOOK;
        if (!bodyEl || !workbook) return;

        const worksheet = workbook.Sheets[sheetName];
        if (!worksheet) {
            bodyEl.innerHTML = '<div style="padding:20px;color:#94a3b8;">工作表为空</div>';
            return;
        }

        const rows = XLSX.utils.sheet_to_json(worksheet, { header: 1, defval: '' });
        if (!rows || rows.length === 0) {
            bodyEl.innerHTML = '<div style="padding:20px;color:#94a3b8;">该工作表内暂无数据行</div>';
            return;
        }

        if (metaEl) {
            metaEl.textContent = `共 ${rows.length} 行 · ${rows[0]?.length || 0} 列`;
        }

        let maxCols = 0;
        rows.forEach(r => { if (r.length > maxCols) maxCols = r.length; });

        let tableHtml = '<div style="padding:14px; overflow:auto; height:100%; box-sizing:border-box;"><table style="border-collapse:collapse; width:100%; font-size:12px; color:#1e293b; background:#fff; box-shadow:0 1px 3px rgba(0,0,0,0.05);">';
        tableHtml += '<thead><tr style="background:#f1f5f9; border-bottom:2px solid #cbd5e1; position:sticky; top:0; z-index:10;">';
        tableHtml += '<th style="border:1px solid #cbd5e1; padding:6px 10px; width:45px; text-align:center; color:#64748b; font-weight:700; background:#e2e8f0;">#</th>';
        for (let col = 0; col < maxCols; col++) {
            let colName = '';
            let c = col;
            while (c >= 0) {
                colName = String.fromCharCode((c % 26) + 65) + colName;
                c = Math.floor(c / 26) - 1;
            }
            tableHtml += `<th style="border:1px solid #cbd5e1; padding:6px 10px; text-align:left; color:#475569; font-weight:700; white-space:nowrap; background:#f1f5f9;">${colName}</th>`;
        }
        tableHtml += '</tr></thead><tbody>';

        rows.forEach((row, rowIdx) => {
            const isFirstHeader = rowIdx === 0;
            const rowBg = isFirstHeader ? '#f8fafc' : (rowIdx % 2 === 0 ? '#fff' : '#fcfdfd');
            tableHtml += `<tr style="background:${rowBg};" onmouseover="this.style.background='#eff6ff'" onmouseout="this.style.background='${rowBg}'">`;
            tableHtml += `<td style="border:1px solid #e2e8f0; padding:6px 8px; text-align:center; color:#94a3b8; font-size:11px; background:#f8fafc; font-family:monospace; user-select:none;">${rowIdx + 1}</td>`;

            for (let col = 0; col < maxCols; col++) {
                const val = row[col] !== undefined && row[col] !== null ? String(row[col]) : '';
                const isNumeric = val !== '' && !isNaN(val) && !/^\s*$/.test(val);
                const align = isNumeric ? 'right' : 'left';
                const fontBold = isFirstHeader ? 'font-weight:600; color:#0f172a;' : '';
                tableHtml += `<td style="border:1px solid #e2e8f0; padding:6px 10px; text-align:${align}; white-space:pre-wrap; max-width:420px; line-height:1.45; ${fontBold}">${escapeHtml(val)}</td>`;
            }
            tableHtml += '</tr>';
        });

        tableHtml += '</tbody></table></div>';
        bodyEl.innerHTML = tableHtml;
    };

    // 兼容老程已有的全局函数调用
    window.openLbFilePreview = window.openUniversalFilePreview;
    window.closeLbFilePreview = window.closeUniversalFilePreview;

    const STAGE_NAME_MAP = {
        // 短剧模块
        'voiceprint_extracted': '声纹基准提取',
        'prop_sandbox_audited': '道具沙箱审计',
        'tts_pipeline_configured': '音色推理配置',
        'master_video_assembled': '粗剪音画合流',
        'ep01_delivered': '剧集母带交付',
        'storyboard_shot': '镜头分镜设计',
        'script_drafting': '剧本故事梗概',
        'character_assets': '角色资产建立',
        'qa_mastering': '母带质量审查',

        // 业务统筹 (小芋)
        'cli_verified': 'CLI链路核验',
        'cron_scheduler_registered': '定时调度注册',
        'universal_history_subtab_online': '台账子页签就绪',

        // 造价管理 (老程)
        'b3_node_cross_section_correction': 'B3节点断面修正',
        'benchmarking_ft_running_history_system': '外贸台账标准对标',
        'ceiling_node_dimension_dissection': '吊顶节点尺寸剖析',
        'details_list_numbering_regex_bug_fixed': '列表标号渲染修复',
        'dialogue_level_ledger_sop_enforced': '对话级台账SOP落地',
        'drawing_sop_established': '图纸建模SOP确立',
        'fastmcp_sc25_db3_direct_engine_connected': '定额库引擎直连',
        'full_traceability_rule_enforced': '全链追溯铁律贯彻',
        'hongye_guanglianda_standard_table_enforced': '广联达标准表贯通',
        'quota_full_database_export_to_excel': '定额全库导出Excel',
        'quota_price_breakdown_enforced': '工料机单价拆解',
        'spec_guidelines_and_directory_restructure': '规范指引目录重构',
        'universal_in_page_previewer_implemented': '通用在页预览上线',
        'workbench_history_tab_implemented_and_verified': '工作台历史页签核验',
        'workbench_labor_tab_full_implementation': '造价管理工作台就绪',

        // 外贸与商务 (Jack)
        'account_audit': '账号资质审计',
        'account_setup': '海外账号建立',
        'asset_audit_correction': '素材合规修正',
        'asset_ready': '营销素材就绪',
        'audience_building': '目标客群沉淀',
        'auto_patrol_readonly': '自动化巡航',
        'awaiting_reply': '等待客户回复',
        'buyer_qualification': '买家资质背调',
        'client_nurturing': '重点客户培育',
        'client_designin': '技术方案导入',
        'comment': '社媒互动留言',
        'community_prospecting': '社群拓客挖掘',
        'connection': '领英二度连接',
        'connection_sent': '好友邀请已发',
        'content_creation': '外贸内容创作',
        'content_plan': '内容排期企划',
        'content_planned': '排期企划敲定',
        'content_publish': '海外社媒发布',
        'content_published': '内容发布上线',
        'conversation': '即时私信对话',
        'deep_technical_engagement': '技术参数深研',
        'distribution': '多端分发获客',
        'docs_delivered': '单证交付结汇',
        'docs_received_pending_review': '技术单证审验',
        'engagement': '社媒互动沉淀',
        'inbound_engagement': '入境询盘承接',
        'inquiry_generation': '有效询盘获取',
        'inquiry_response_prep': '询盘回复准备',
        'interaction_followup': '私信深度跟进',
        'lead_discovered': '潜在商机发现',
        'lead_engagement': '意向线索互动',
        'lead_generation': '商机线索提取',
        'lead_nurturing': '长效商机孵化',
        'lead_outreach': '决策人主动触达',
        'lead_qualification': '线索分级核准',
        'leads': '商机线索入库',
        'milestone': '阶段里程碑达成',
        'monitoring': '全网动态监控',
        'nurturing': '客户日常培育',
        'organic_growth': '自然流量增长',
        'partnership': '渠道生态合作',
        'plan': '方案规划制定',
        'prospect_engagement': '精准客户互动',
        'prospect_identified': '目标买家确认',
        'prospecting': '行业潜客检索',
        'publish_blocked': '发布风控拦截',
        'published': '内容成功分发',
        'quote': '外贸成本报价',
        'quote_received_comparison_built': '多源比价测算',
        'review': '周期经营复盘',
        'rfq': '客户询价单承接',
        'sample': '样品打样寄送',
        'sample_and_assets': '样品与技术资料',
        'sample_logistics': '样品物流追踪',
        'selection': '选品建档测算',
        'social_patrol_system_live': '社媒巡检上线',
        'social_warming': '社媒矩阵养号',
        'supplier_compliance': '供应商合规核验',
        'supplier_management': '供应链建档管理',
        'supplier_negotiation': '供应商商务谈判',
        'supplier_rfq_sent': '询价单下发核价',
        'supplier_vetting': '优质源头验厂',
        'system_improvement': '运营策略自进化',
        'technical_data_request': '技术图纸索取',
        'technical_dialogue': '技术参数确认',

        // 矩阵与短视频 (矩阵官 / 运营助手)
        'video_published_and_deduped': '成片排期分发',
        'matrix_health_audit_passed': '账号体检巡检',
        'social_patrol_system_go_live': '社媒巡航就绪',

        // 微信客户维护 (客户成交官)
        'lead_跟进中': '线索跟进中',
        'lead_日常培育': '线索日常培育',
        'lead_已流转外贸': '线索流转外贸',

        // 资源商品与交易 (资源商品官)
        'asset_ingest': '资产汇聚建档',
        'asset_sync': '资产跨端同步',
        'miniprogram_sync_push': '小程序货架推送',
        'auto_audit_and_upload_pipeline_deployed': '自动审核上架',
        'generate_due_diligence_report': '尽调报告生成',
        'generate_custom_brokerage_agreement': '居间合同出具',
        'start_video_production_order': '出片工单派发',
        'start_active_mining_service': '商机主动挖掘',
        'system_docs_organization': '规范文档归集',
        'upgrade_prompt_to_agri_industry_standard': '农业提示词升级',
        'restore_id_and_enforce_no_pestering': '商机风控与免打扰',
        'enable_pdf_upload_and_ai_parsing': 'PDF上传AI解析',
        'fix_agreement_contact_phone': '居间协议电话核实',
        'dispatch_video_promo_package': '宣传视频物料派发',
        'clean_brokerage_agreement_headings': '居间合同版式规整',
        'fix_media_gallery_path_alignment': '媒体图库路径对齐',
        'upgrade_7sheet_master_ledger': '7Sheet资产总台账升级',
        'establish_master_resource_ledger_system': '产业资源主台账建立',
        'align_authentic_monetization_ledger': '真实变现台账对齐',
        'ui_aesthetics_and_noise_reduction_overhaul': 'UI降噪与视觉重塑',
        'enable_direct_chat_screenshot_demand_ingestion': '群聊截图需求采集',
        'ingest_wechat_article_url_resource': '公众号资源沉淀',
        'asset_supplement_merge': '补充资产合流',
        'execute_audit_optimizations': '审计优化项执行',
        'enable_persistent_profile_selection': '画像持久化选择',
        'dynamic_question_script_fix': '动态问答脚本修复',
        'enforce_4step_workflow_and_ai_bot_closure': '4步工作流闭环落实',
        'enforce_anti_bypass_and_desensitization': '防跳单与脱敏机制',
        'persist_generated_plans_cache': '企划方案缓存持久化',
        'resource_collection_supplement': '资源采集补充',
        'enable_video_url_callback_to_ledger': '成片回传回调入账',
        'receive_finished_video_and_archive': '成片接收与归档',
        'correct_agreement_status_and_create_checklist': '协议核验清单生成',
        'deduplicate_and_archive_project_media': '项目素材去重归档',
        'execute_8900_code_integration': '8900代码集成落地',
        'solidify_skill_and_memory': '技能记忆固化',
        'receive_matrix_production_ack': '矩阵出片确认',
        'standardize_self_contained_assets': '自包含资产标准化',
        'rollback_deleted_profile_refresh': '画像回滚与重刷',
        'client_confirmation_100pct_complete': '客户确认100%达成',
        'align_contract_ground_truth': '合同真实性核对',
        'override_llm_hallucination_with_shock_therapy': '大模型幻觉压制',
        'update_brokerage_agreement_with_company_info': '居间合同主体更新',
        'remove_8900_persona_from_prompt': '人设提示词清理',
        'supplement_23_optional_fields': '23项选填字段补充',
        'absorb_and_harvest_8900_assets': '8900资产吸收归集',
        'sync_demand_profile_to_xq_ledger': '需求画像同步台账',
        'upgrade_fast_mix_full_dispatch_pipeline': '混剪极速分发升级',
        'enforce_polite_customer_salutation': '商务礼貌用语规范',
        'integrate_xinjin_equity_transfer_project': '新津股权转让集成',
        'upgrade_prompt_to_viral_formula': '爆款文案配方升级',
        'fix_ylhid_passthrough_to_matrix': 'YLH_ID透传链路修复',
        'lock_monetization_integrity_policy': '变现合规策略锁定',

        // 外贸拓展与深度作战细分阶段 (Jack)
        'auth_vault_established_fb_queue_cleaned_8of8_junk_zero_valid_leads': '权限保险库与无效线索清理',
        'await_316l_written_ack_then_pay_438': '316L材质书面确认',
        'bank_account_setup': '银行外汇账户建立',
        'both_supplier_lock_messages_sent_wait_reply': '双供应商锁定沟通',
        'brand_unification_order': '品牌标识统一指令',
        'brand_unification_scope_narrowed': '品牌统一范围收敛',
        'browse_video': '对标视频调研',
        'buyer_intel_hogan_old_post_archived': '买家情报历史归档',
        'buyer_outreach_prep': '买家触达前置准备',
        'client_received_stamped_quote_reviewing_ball_in_client_court': '客户盖章报价审阅中',
        'company_legal_name_confirmed_with_sheng_quote_header_defect_found': '企业法定主体核验与修偏',
        'compliance_and_ip_protection': '知识产权与风控合规',
        'content_plan_approved': '内容排期企划定案',
        'css_fix_verified': '界面样式修复核验',
        'css_overlap_fixed': '样式重叠冲突修复',
        'cta_pinned': '置顶转化引导配置',
        'cta_pinned_confirmed': '置顶转化引导核验',
        'customer_quote_header_legal_name_corrected_v2_ready_for_stamp': '客户报价单抬头纠偏定案',
        'daily_plan_locked': '每日作战排期锁定',
        'docs_audit_round3_not_passed_sample_frozen': '三轮单证初审与样品管控',
        'dual_quote_document_ready_await_owner_price_call_then_send_today': '双轨报价方案出具',
        'duplicate_pi_confirmed_model_code_still_PCL': '重复PI核对与型号锁定',
        'eight_items_sent_early_supplier_requests_client_profile': '技术八项核实与客商背调',
        'eod_lanke_closed_procooling_pending': '日结供应商跟进状态复盘',
        'equipment_list_received_16bar_no_design_doc_test_based_approval_proposed': '设备清单核验与耐压方案',
        'event_invite_declined_by_boss_closed': '商务展会邀约研判流转',
        'exchange_not_repurchase_single_neutral_sample_set_confirmed': '中性样品补发换样锁定',
        'false_alarm_retracted_pcl_was_correct_machine_verification_rule_added': '型号规则校验纠偏',
        'first_engagement_signals_2_prospects_pending_profile_diligence': '意向买家初次互动背调',
        'first_thread_published_verified': '海外首发帖文核验',
        'five_stage_gate_sop_established_full_self_audit_completed': '五阶段关卡SOP与自检完成',
        'handover_docs_consolidated': '交接文档归集汇总',
        'hard_questions_sent_awaiting_pm_quote': '关键技术质询与核价',
        'hogan_old_post_liked_no_comment': '核心决策人互动静默点赞',
        'holiday_followup_scripts_completed_pending_huige_send': '节日客户跟进话术编排',
        'identity_master_file_created_conflict_must_confirm_rule': '主身份档案建立与冲突排查',
        'intelligence_gathering': '行业商业情报搜集',
        'invoice_payment_profile_archived_rmb_account_completed': '发票付款档案与人民币账户',
        'jack_error_docs_check_sop_established_no_repeat': '单证核验SOP与防呆建立',
        'lanke_bmd_marking_disclosed_branded_packaging_coc_still_pending': '标识铭牌披露与包装COC跟进',
        'lanke_docs_request_accepted_postponed_after_national_day_reminder_1009': '供应商单证索取与跟进排期',
        'lanke_neutral_sample_request_1009_procooling_marking_unconfirmed_gate_0928': '中性样品打样与标识质检',
        'lanke_retro_docs_probe_sent_await_capability_signal': '单证溯源探询与资质核验',
        'lanke_uqd04_sample_shipped_without_any_quality_docs_retro_probe_planned': 'UQD04样品发货与品质追溯',
        'lanke_written_warning_16bar_is_trap_selection_split_rule_locked': '选品技术风控与规则锁定',
        'laow_folder_reorganized_20260923': '外贸资料目录体系重构',
        'license_verified_bundled_sample_test_plan_pending_hui_decision': '资质执照核验与测试方案',
        'like': '海外社媒互动点赞',
        'maintenance': '系统巡航日常维护',
        'midautumn_holiday_reminders_realigned_to_0928': '中秋客户关怀与日程对齐',
        'missed_promise_acknowledged_remedy_explanation_and_dual_quote_today': '承诺补齐与双轨报价重发',
        'model_number_confirmed_pcl_u08_plc_was_template_typo': '产品型号笔误核实修正',
        'mtc_received_16bar_variant_question_pending_reply': '材质证明书MTC核验',
        'new_account_built_verified': '新社媒账号建立与认证',
        'new_account_campaign_day1_complete': '首发矩阵推广战役达成',
        'new_account_security_ready': '新账号安全风控加固',
        'new_account_setup_kit_delivered': '新账号建档工具包交付',
        'new_account_warmup_follows': '新账号精准关注养号',
        'new_account_warmup_replies': '新账号定向互动回复',
        'one_shot_written_checklist_sent_await_tech_reply': '单证质询清单下发待复',
        'ops': '日常外贸业务运营',
        'owner_decision_sample_no_rush_docs_first': '决策落地：单证优先再样件',
        'patrol_zero_inquiries_one_warm_pending_one_event_invite': '社媒全网巡航与线索盘点',
        'payment_done_scheduling_pushed_after_midautumn_written_dates_pending': '付款达成与交期排程核准',
        'pcl_u08_docs_received_verified_archived': 'PCL-U08单证归档核验',
        'pcl_u08_sample_438_paid_bank_receipt_verified_countdown_started': '打样样品款支付与回单核验',
        'plan_a_lanke_parked_terms_locked_wait_terminal_and_deposit': '主方案条款锁定待定金',
        'planb_price_lead_confirmed_1month_plana_type_test_disqualified': '备选方案比价与型式检验比对',
        'procooling_438_confirm_sent_await_written_ack_and_payment_info': '供应商打样确认待付款信息',
        'procooling_lot_no_flex_actual_batch_demand_locked_reply_drafted': '批次起订量锁定与沟通复函',
        'procooling_price_anomaly_verdict_penetration_price_not_fraud_four_risks_controlled': '渗透定价异常研判与四维风控',
        'procooling_sample_docs_gate_audit_not_passed_876_frozen_ab_options': '样品单证初审管控与备选方案',
        'procooling_scam_penetration_dd_verdict_not_fraud_old_factory_new_project': '供应商深度尽调研判',
        'procooling_stamped_pi_received_three_doc_fixes_required_before_438_payment': '形式发票PI收到与修正质询',
        'procoolsing_sample_delivery_address_confirmed_lanke_address_reused': '样品收发地址确认',
        'quote_cleaned_certain_only_a4_single_page_print_ready_lanke_type_test_admitted_never_issued': 'A4精益报价单定稿打印',
        'rename_and_bio_done': '海外社媒主页简介与重命名',
        'revised_pi_ok_except_material_316_vs_316l_await_text_ack_then_pay': '修订版PI材质核对锁定',
        'rfq_pending_quote': 'RFQ询价待出价',
        'risk_control_and_ip_protection': '知识产权与出海风控',
        'round2_b_line_post1_feedlive_evidence': '第二轮社媒实发证据固化',
        'round2_b_line_post1_permalink': '社媒发布长效链接沉淀',
        'round2_b_line_post1_published': '第二轮社媒定向发布上线',
        'round2_day1_kickoff': '第二阶段出海战役启动',
        'round2_six_questions_sent': '技术六问定向下发',
        'round2_tt_cleanup_done': '海外社媒环境清理完成',
        'round6_reply_test_free_16bar_sample_agreed_design_pressure_evaded': '样品试用确认与设计压力跟进',
        'round6_technical_questions_sent_await_design_pressure': '技术参数多轮深度沟通',
        'sample_gated_by_docs_owner_decision': '单证关卡判定与决策落地',
        'sample_order_verified_sealed_pending_payment_auth': '样品工单核验封样待授权',
        'sample_qty_reduced_to_one_pair_438cny': '样品规格精简确认',
        'schedule_correction': '运营排期调优修正',
        'session_check': '社媒登录会话有效性检查',
        'stamped_dual_quote_sent_to_lu_promise_recovered_await_terminal_confirmation': '正式盖章双轨报价发送客户',
        'supplier_negotiation_prep': '供应商谈判预案准备',
        'supplier_negotiation_sent': '供应商谈判要约发出',
        'supplier_requests_written_checklist_pace_corrected_one_shot_lock': '书面清单协同纠偏与节奏把控',
        'third_party_testing_plan_established_bix_price_verified': '第三方检测方案与比价核实',
        'touch': '潜在客商触达触点',
        'two_tier_strategy_supplier_cma_report_first': '双层采购策略与CMA检测报告',
        'v2_spec_16bar_48bar_conflicts_wechat_3bar_marking_bmd_accepted_quote_finalized': '技术规格冲突排查与终版报价',
        'visitor_vetting': '访客线索背景核验',
        'white_label_reply_gaps_clarification_drafted': '白标代工答疑清单起草',
        'white_label_round2_reply_order_pressed_304_vs_316_blocker': '材质标准304与316阻断项核实',
        'whitelabel_reply_overdue_owner_defer_to_pm': '白标回复流转跟进',

        // 产业短剧平台 (短剧制片官) 阶段映射
        'task_delivered': '督办交接达成',
        'knowledge_ingested': '技能自研沉淀',
        'storyboard_dispatched': '分镜物料下发',
        'sample_master_delivered': '样片母带交付',
        'sample_mp4_delivered': '实测样片落盘',
        'PROMPT_PACKAGE_DELIVERY': '提示词包交付',
        'S04_PROMPT_FUSION_CALIBRATED': '提示词融合精校',
        'v16_2_upgraded': 'v16.2大纲定稿升级',
        'SOT_PERSISTENCE': '资产单源持久化',
        'voice_anchor_parity_fixed': '声纹母盘对齐修复',
        'char_avatar_auto_crop': '角色头像智能裁切',
        'props_sandbox_prompts_fixed': '道具沙箱提示词精修',
        'S04_QA_MASTERING': '成片质检与母带合流',
        'S03_STORYBOARDS': '分镜脚本拆解',
        'S02_CHARACTERS': '角色三视图锁模',
        'S2_ASSETS_LOCK': '核心资产锁定',
        'qa_mastering': '质检与母带合成',
        'root_cause_self_healing': '根因阻断自愈',
        'plan_locked': '排产方案锁定',
        'pipeline_spec': '流水线规范制定',
        'S02_FIRST_PRINCIPLES_AUDITED': '第一性原理审计',
        'drama_assets_and_delivery_audit': '资产与交付全量审计',
        'PLAN_APPLIED': '企划方案应用',
        'SKILL_STUDY': '专业技能研习'
    };

    const MODULE_NAME_MAP = {
        'script_drafting': '剧本梗概/反转情节',
        'character_assets': '角色定义/音色面容',
        'storyboard_shot': '镜头分镜/提示词图',
        'qa_mastering': '质量审查/母带交付',
        'handoff_completion': '跨岗交接/督办回执',
        'skill_research': '制片技能/行业自研',
        'short_drama': '短剧统筹/全案推进',
        'daily_plan': '每日排产/企划调度',
        'self_audit': '质量复盘/自检纠偏',
        'production': '视听渲染/合流排产',
        'general': '综合执行'
    };

    function formatModuleName(rawMod, moduleMeta) {
        const key = String(rawMod || 'general').trim() || 'general';
        if (moduleMeta && moduleMeta[key] && moduleMeta[key].name) return moduleMeta[key].name;
        if (MODULE_NAME_MAP[key]) return MODULE_NAME_MAP[key];
        if (/[\u4e00-\u9fa5]/.test(key)) return key;
        return '综合业务模块';
    }

    function formatStageName(rawStage) {
        if (!rawStage) return '综合执行';
        const trimmed = String(rawStage).trim();
        if (STAGE_NAME_MAP[trimmed]) return STAGE_NAME_MAP[trimmed];
        // 如果已经包含中文，直接返回
        if (/[\u4e00-\u9fa5]/.test(trimmed)) return trimmed;
        const s = trimmed.toLowerCase();
        if (s.includes('quote') || s.includes('pricing') || s.includes('price')) return '商务报价';
        if (s.includes('sample')) return '样品打样';
        if (s.includes('supplier') || s.includes('factory')) return '供应链对接';
        if (s.includes('lead') || s.includes('inquiry') || s.includes('prospect')) return '商机拓展';
        if (s.includes('audit') || s.includes('qa') || s.includes('check') || s.includes('gate') || s.includes('verify')) return '审查质检';
        if (s.includes('publish') || s.includes('distribution') || s.includes('feed') || s.includes('post')) return '矩阵分发';
        if (s.includes('content') || s.includes('video') || s.includes('script') || s.includes('shot')) return '内容生产';
        if (s.includes('agreement') || s.includes('contract') || s.includes('deal') || s.includes('pi') || s.includes('order')) return '合同履约';
        if (s.includes('plan')) return '策略企划';
        if (s.includes('review') || s.includes('remedy')) return '复盘调优';
        if (s.includes('asset') || s.includes('media') || s.includes('gallery')) return '资产管理';
        if (s.includes('sync') || s.includes('push') || s.includes('pull')) return '数据同步';
        if (s.includes('voice') || s.includes('tts') || s.includes('audio') || s.includes('dub')) return '音频制作';
        if (s.includes('node') || s.includes('quota') || s.includes('dimension') || s.includes('drawing')) return '工程计量';
        if (s.includes('workbench') || s.includes('subtab') || s.includes('cli') || s.includes('cron') || s.includes('system') || s.includes('dev')) return '系统运维';
        if (s.includes('dialogue') || s.includes('negotiation') || s.includes('chat') || s.includes('touch') || s.includes('follow')) return '客户沟通';
        if (s.includes('account') || s.includes('patrol') || s.includes('warming') || s.includes('matrix')) return '社媒运营';
        if (s.includes('payment') || s.includes('bank') || s.includes('invoice') || s.includes('settle')) return '财务结算';
        return '业务执行阶段';
    }
    window.formatUniversalStageName = formatStageName;

    function getRecordSortTime(r) {
        if (!r) return '';
        const raw = r.happened_at || r.created_at || r.timestamp || r.date || r.time || '';
        return String(raw).trim().replace('T', ' ');
    }

    // ==================== 通用 5 列高密度台账组件 ====================
    window.createUniversalHistoryLedger = function(config) {
        const {
            mountId,
            botId,
            botName,
            themeColor = '#0f766e',
            lightBg = '#f0fdfa'
        } = config;

        const container = document.getElementById(mountId);
        if (!container) return;

        // 渲染基础 UI 骨架
        container.innerHTML = `
        <div class="card" style="background: #fff; padding: 16px; border-radius: 12px; box-shadow: 0 1px 6px rgba(0,0,0,0.04); border: 1px solid #e2e8f0; margin-bottom: 12px;">
            <div style="display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid ${themeColor}; padding-bottom: 8px; margin-bottom: 12px; flex-wrap: wrap; gap: 8px;">
                <div style="display:flex; align-items:center; gap:8px;">
                    <h3 style="margin: 0; color: #1e293b; font-size: 15px; font-weight: 600; display:flex; align-items:center; gap:6px;">📜 ${escapeHtml(botName)} · 完整运行历史与全息执行台账</h3>
                    <span id="${mountId}-stats" style="font-size: 11px; color: ${themeColor}; background: ${lightBg}; border: 1px solid ${themeColor}40; padding: 3px 8px; border-radius: 4px; font-weight: 600;">载入中...</span>
                </div>
                <div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">
                    <select id="${mountId}-module-filter" style="padding: 5px 10px; font-size: 12px; border-radius: 6px; border: 1px solid #cbd5e1; background: #fff; color: #334155; font-weight: 500;">
                        <option value="">全部专业模块</option>
                    </select>
                    <select id="${mountId}-stage-filter" style="padding: 5px 10px; font-size: 12px; border-radius: 6px; border: 1px solid #cbd5e1; background: #fff; color: #334155; font-weight: 500;">
                        <option value="">全部运行阶段</option>
                    </select>
                    <button class="btn btn-secondary" id="${mountId}-refresh-btn" style="padding: 5px 12px; font-size: 12px; border-radius: 6px; background: #f8fafc; border: 1px solid #cbd5e1; color: #475569; cursor: pointer; font-weight: 500;">🔄 刷新台账</button>
                </div>
            </div>

            <div class="uhl-head">
                <div>时间 / 操作者</div>
                <div>专业分类</div>
                <div>运行阶段</div>
                <div>核心主题原话 · 证据链拆解 (①②③④) · 下一步动作</div>
                <div style="text-align: right;">物理凭证 / 底稿</div>
            </div>

            <!-- 5列高密度流水列表 -->
            <div id="${mountId}-records-container" style="max-height: 600px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; padding-right: 4px;">
                <div style="text-align: center; color: #94a3b8; padding: 24px; font-size: 13px;">正在载入台账记录...</div>
            </div>
        </div>`;

        let currentData = null;
        let pageIndex = 0;
        ensureHistoryStyles();

        async function loadRecords() {
            const statsEl = document.getElementById(`${mountId}-stats`);
            const recordsEl = document.getElementById(`${mountId}-records-container`);
            if (statsEl) statsEl.textContent = '载入中...';

            try {
                const res = await fetch(`/api/history/${botId}`);
                if (!res.ok) throw new Error(`HTTP ${res.status}`);
                const json = await res.json();
                currentData = json.data || { records: [], modules: {} };
                if (Array.isArray(currentData.records)) {
                    currentData.records.sort((a, b) => getRecordSortTime(b).localeCompare(getRecordSortTime(a)));
                }

                const total = (currentData.records || []).length;
                const updated = currentData.updated_at ? currentData.updated_at.replace('T', ' ').slice(0, 16) : '今日';
                if (statsEl) statsEl.textContent = `已沉淀 ${total} 条全息台账 · 最新同步 ${updated}`;

                // 更新下拉菜单（合并预定义模块与台账实际出现的所有模块，确保 100% 可筛选）
                const modFilter = document.getElementById(`${mountId}-module-filter`);
                if (modFilter) {
                    const prevMod = modFilter.value;
                    modFilter.innerHTML = '<option value="">全部专业模块</option>';
                    const modMap = new Map();
                    Object.entries(currentData.modules || {}).forEach(([k, v]) => {
                        modMap.set(k, (v && v.name) || formatModuleName(k, currentData.modules));
                    });
                    (currentData.records || []).forEach(r => {
                        const mk = r.module || 'general';
                        if (!modMap.has(mk)) {
                            modMap.set(mk, formatModuleName(mk, currentData.modules));
                        }
                    });
                    Array.from(modMap.entries()).forEach(([k, label]) => {
                        const opt = document.createElement('option');
                        opt.value = k;
                        opt.textContent = label;
                        modFilter.appendChild(opt);
                    });
                    if (prevMod && modMap.has(prevMod)) modFilter.value = prevMod;
                }

                const stageFilter = document.getElementById(`${mountId}-stage-filter`);
                if (stageFilter && stageFilter.options.length <= 1) {
                    const stageLabelMap = new Map();
                    (currentData.records || []).forEach(r => {
                        if (r.stage) {
                            const label = formatStageName(r.stage);
                            if (label && !stageLabelMap.has(label)) {
                                stageLabelMap.set(label, label);
                            }
                        }
                    });
                    Array.from(stageLabelMap.keys()).sort((a, b) => a.localeCompare(b, 'zh-CN')).forEach(label => {
                        const opt = document.createElement('option');
                        opt.value = label;
                        opt.textContent = label;
                        stageFilter.appendChild(opt);
                    });
                }

                renderRecords();
            } catch (err) {
                console.error(`[History Ledger] 加载失败: ${botId}`, err);
                if (statsEl) statsEl.textContent = '台账载入异常';
                if (recordsEl) recordsEl.innerHTML = `<div style="text-align:center;color:#ef4444;padding:24px;">台账载入失败: ${escapeHtml(err.message)}</div>`;
            }
        }

        function renderRecords() {
            const recordsEl = document.getElementById(`${mountId}-records-container`);
            if (!recordsEl || !currentData) return;

            const modVal = document.getElementById(`${mountId}-module-filter`)?.value || '';
            const stageVal = document.getElementById(`${mountId}-stage-filter`)?.value || '';

            let records = (currentData.records || []).slice();
            if (modVal) records = records.filter(r => r.module === modVal);
            if (stageVal) records = records.filter(r => (r.stage && (formatStageName(r.stage) === stageVal || r.stage === stageVal)));

            // 严格按由近到远的时间排列（最近时间显示在最顶部）
            records.sort((a, b) => getRecordSortTime(b).localeCompare(getRecordSortTime(a)));

            const statsEl = document.getElementById(`${mountId}-stats`);
            const totalAll = (currentData.records || []).length;
            const updatedStr = currentData.updated_at ? currentData.updated_at.replace('T', ' ').slice(0, 16) : '今日';
            if (statsEl) {
                statsEl.textContent = (modVal || stageVal)
                    ? `当前筛选匹配 ${records.length} / ${totalAll} 条台账 · 最新同步 ${updatedStr}`
                    : `已沉淀 ${totalAll} 条全息台账 · 最新同步 ${updatedStr}`;
            }

            if (records.length === 0) {
                recordsEl.innerHTML = '<div style="text-align:center;color:#94a3b8;padding:32px;font-size:13px;">当前筛选条件下暂无台账记录。</div>';
                return;
            }

            const pageCount = Math.max(1, Math.ceil(records.length / HISTORY_PAGE_SIZE));
            if (pageIndex >= pageCount) pageIndex = pageCount - 1;
            if (pageIndex < 0) pageIndex = 0;
            const pageRecords = records.slice(pageIndex * HISTORY_PAGE_SIZE, (pageIndex + 1) * HISTORY_PAGE_SIZE);
            const moduleMeta = currentData.modules || {};

            const html = pageRecords.map(rec => {
                const timeStr = String(rec.happened_at || rec.created_at || '').replace('T', ' ').slice(0, 16);
                const modKey = rec.module || 'general';
                const modName = formatModuleName(modKey, moduleMeta);

                // 拆解详情 ①②③④
                let detailsHtml = escapeHtml(rec.details || rec.result || '无详情记录');
                detailsHtml = detailsHtml.replace(/(?:^|([；;\n。]))\s*([①②③④⑤⑥⑦⑧⑨⑩])/g, function(match, punct, num) {
                    const prefix = punct ? punct + '<br>' : '';
                    return prefix + `<span style="color:${themeColor};font-weight:700;margin-right:4px;">` + num + '</span> ';
                });
                if (detailsHtml.startsWith('<br>')) detailsHtml = detailsHtml.slice(4);

                // 指标胶囊
                let metricsHtml = '';
                if (rec.metrics && typeof rec.metrics === 'object' && !Array.isArray(rec.metrics) && Object.keys(rec.metrics).length > 0) {
                    const pills = Object.entries(rec.metrics).map(([k, v]) => `<span>${escapeHtml(k)}: <b>${escapeHtml(String(v))}</b></span>`).join(' · ');
                    metricsHtml = `<div style="font-size:11px;color:#64748b;margin:3px 0;background:#f8fafc;padding:2px 8px;border-radius:4px;display:inline-block;border:1px solid #e2e8f0;">${pills}</div>`;
                }

                const evidenceHtml = window.uhlEvidenceHtml(rec.evidence_links || [], 'openUniversalFilePreview');

                const nextActionHtml = rec.next_action
                    ? `<div style="font-size:11px;color:${themeColor};margin-top:4px;font-weight:500;display:flex;align-items:center;gap:4px;"><span>📌 <b>下一步</b>:</span> <span>${escapeHtml(rec.next_action)}</span></div>`
                    : '';

                return `
                <div class="uhl-row">
                    <div>
                        <div style="font-weight: 700; color: #1e293b; font-family: monospace; white-space: nowrap;">${escapeHtml(timeStr)}</div>
                        <div style="font-size: 11px; color: #64748b; margin-top: 3px;">${escapeHtml(rec.operator || botName)}</div>
                    </div>
                    <div>
                        <span style="display:inline-block; padding: 3px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; background: ${lightBg}; color: ${themeColor}; border: 1px solid ${themeColor}40; white-space: nowrap;">${escapeHtml(modName)}</span>
                    </div>
                    <div>
                        <div style="font-size: 11px; font-weight: 600; color: #334155; word-break: break-all; overflow-wrap: anywhere; line-height: 1.4; background: #f8fafc; padding: 3px 6px; border-radius: 4px; border: 1px solid #e2e8f0;">${escapeHtml(formatStageName(rec.stage || ''))}</div>
                    </div>
                    <div style="min-width: 0; line-height: 1.55;">
                        <div style="font-weight: 700; font-size: 13px; color: #0f172a; margin-bottom: 2px;">${escapeHtml(rec.subject || '')}</div>
                        ${metricsHtml}
                        <div style="font-size: 12px; color: #334155; margin-top: 2px;">${detailsHtml}</div>
                        ${nextActionHtml}
                    </div>
                    <div class="uhl-evidence">
                        ${evidenceHtml}
                    </div>
                </div>`;
            }).join('');

            const pager = records.length > HISTORY_PAGE_SIZE
                ? `<div class="uhl-pager"><button type="button" data-uhl-page="prev" ${pageIndex === 0 ? 'disabled' : ''}>上一页</button><span>第 ${pageIndex + 1} / ${pageCount} 页 · 本页 ${pageRecords.length} 条 · 共 ${records.length} 条</span><button type="button" data-uhl-page="next" ${pageIndex >= pageCount - 1 ? 'disabled' : ''}>下一页</button></div>`
                : '';
            recordsEl.innerHTML = html + pager;
        }

        function onRecordsClick(event) {
            const pageBtn = event.target && event.target.closest ? event.target.closest('[data-uhl-page]') : null;
            if (!pageBtn || pageBtn.disabled) return;
            pageIndex += pageBtn.getAttribute('data-uhl-page') === 'next' ? 1 : -1;
            renderRecords();
            const box = document.getElementById(`${mountId}-records-container`);
            if (box) box.scrollTop = 0;
        }
        document.getElementById(`${mountId}-records-container`)?.addEventListener('click', onRecordsClick);

        function resetAndRender() {
            pageIndex = 0;
            renderRecords();
        }

        document.getElementById(`${mountId}-module-filter`)?.addEventListener('change', resetAndRender);
        document.getElementById(`${mountId}-stage-filter`)?.addEventListener('change', resetAndRender);
        document.getElementById(`${mountId}-refresh-btn`)?.addEventListener('click', loadRecords);

        // 初始加载
        loadRecords();

        return {
            reload: loadRecords
        };
    };

    // ==========================================
    // 全局子页签一键挂载控制器 (防 innerHTML 脚本不执行陷阱)
    // ==========================================
    window.initDailyOpsHistoryTab = function() {
        console.log('[Universal History] initDailyOpsHistoryTab triggered');
        const mount = document.getElementById('xiaoyu-history-ledger-mount');
        if (mount) {
            window.XIAOYU_HISTORY_LEDGER = window.createUniversalHistoryLedger({
                mountId: 'xiaoyu-history-ledger-mount',
                botId: 'xiaoyu',
                botName: '业务统筹·小芋',
                themeColor: '#2563eb',
                lightBg: '#eff6ff'
            });
        }
    };

    window.initResourceHistoryTab = function() {
        console.log('[Universal History] initResourceHistoryTab triggered');
        const mount = document.getElementById('resource-history-ledger-mount');
        if (mount) {
            window.RESOURCE_HISTORY_LEDGER = window.createUniversalHistoryLedger({
                mountId: 'resource-history-ledger-mount',
                botId: 'resource-officer',
                botName: '农业产业资源管理 (资源商品官)',
                themeColor: '#16a34a',
                lightBg: '#f0fdf4'
            });
        }
    };

    window.initMatrixHistoryTab = function() {
        console.log('[Universal History] initMatrixHistoryTab triggered');
        const mount = document.getElementById('matrix-history-ledger-mount');
        if (mount) {
            window.MATRIX_HISTORY_LEDGER = window.createUniversalHistoryLedger({
                mountId: 'matrix-history-ledger-mount',
                botId: 'matrix-officer',
                botName: '短视频矩阵 (矩阵官)',
                themeColor: '#7c3aed',
                lightBg: '#f5f3ff'
            });
        }
    };

    window.initConversionHistoryTab = function() {
        console.log('[Universal History] initConversionHistoryTab triggered');
        const mount = document.getElementById('conversion-history-ledger-mount');
        if (mount) {
            window.CONVERSION_HISTORY_LEDGER = window.createUniversalHistoryLedger({
                mountId: 'conversion-history-ledger-mount',
                botId: 'conversion-officer',
                botName: '微信客户维护 (客户成交官)',
                themeColor: '#0d9488',
                lightBg: '#f0fdfa'
            });
        }
    };

    window.initVideoOpsHistoryTab = function() {
        console.log('[Universal History] initVideoOpsHistoryTab triggered');
        const mount = document.getElementById('video-ops-history-ledger-mount');
        if (mount) {
            window.VIDEO_OPS_HISTORY_LEDGER = window.createUniversalHistoryLedger({
                mountId: 'video-ops-history-ledger-mount',
                botId: 'video-operator',
                botName: '短视频运营助手 (运营助手)',
                themeColor: '#ea580c',
                lightBg: '#fff7ed'
            });
        }
    };

    window.initShortDramaHistoryTab = function() {
        console.log('[Universal History] initShortDramaHistoryTab triggered');
        const mount = document.getElementById('sd-history-ledger-mount');
        if (mount) {
            window.SHORT_DRAMA_HISTORY_LEDGER = window.createUniversalHistoryLedger({
                mountId: 'sd-history-ledger-mount',
                botId: 'short-drama',
                botName: '产业短剧平台 (短剧制片官)',
                themeColor: '#e11d48',
                lightBg: '#fff1f2'
            });
        }
    };

    window.initForeignTradeHistoryTab = function() {
        console.log('[Universal History] initForeignTradeHistoryTab triggered');
        const mount = document.getElementById('ft-history-ledger-mount');
        if (mount) {
            window.FT_HISTORY_LEDGER = window.createUniversalHistoryLedger({
                mountId: 'ft-history-ledger-mount',
                botId: 'foreign-trade',
                botName: '外贸经营管理 (Jack)',
                themeColor: '#0284c7',
                lightBg: '#f0f9ff'
            });
        }
    };
})();
