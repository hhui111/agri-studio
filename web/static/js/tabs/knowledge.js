/* 🌾 8899 Agri Studio - Curated Business Knowledge Base Controller */

// 全局知识库状态管理
let currentKnowledgeSubView = 'atlas';
let currentKnowledgeDimension = 'all'; // 七大核心维度: all | monetization | standards | rules | sop | learning | domain | review
let currentExplorerDept = 'all';        // 业务部门过滤: all 或 具体部门名称
let currentExplorerSubCategory = 'all'; // 二级专业子分类过滤: all 或 具体子目录
let currentExplorerSearch = '';        // 快捷过滤搜索词
let currentActiveRelPath = '';         // 当前正在预览的文件相对路径
let currentViewerContentText = '';     // 当前预览正文文本
let currentWorkbookData = null;        // 存储 SheetJS 解析的工作簿
let activeSheetName = '';
let filterDebounceTimer = null;
window._deptSubCategories = {};        // 缓存各板块的二级子分类列表

// AI 深度研究轮询句柄
let researchPollInterval = null;

/**
 * 知识库主初始化入口
 */
async function initKnowledgeTab() {
    console.log("[Knowledge Tab] Initializing 8899 Curated Knowledge Center...");

    // 默认展示业务知识全景中心
    switchKbSubView('atlas');

    // 并行拉取业务概览与首屏精选知识列表
    loadKnowledgeAtlas();
    loadCuratedKnowledgeList();

    // 后台加载飞书 Wiki 与视频情报模块
    if (typeof loadVideoIntelligenceDashboard === "function") {
        loadVideoIntelligenceDashboard().catch(err => console.warn("Video intel skip:", err));
    }
    loadFeishuWikiNodes().catch(err => console.warn("Feishu nodes skip:", err));
    loadLocalWikiReports().catch(err => console.warn("Local reports skip:", err));
}

/**
 * 四分子视图平滑切换
 */
function switchKbSubView(viewKey) {
    currentKnowledgeSubView = viewKey;
    const views = {
        atlas: { el: 'kbSubViewAtlas', btn: 'kbNavBtnAtlas' },
        feishu: { el: 'kbSubViewFeishu', btn: 'kbNavBtnFeishu' },
        research: { el: 'kbSubViewResearch', btn: 'kbNavBtnResearch' },
        intel: { el: 'kbSubViewIntel', btn: 'kbNavBtnIntel' }
    };

    Object.keys(views).forEach(key => {
        const item = views[key];
        const el = document.getElementById(item.el);
        const btn = document.getElementById(item.btn);
        if (el) {
            el.style.display = (key === viewKey) ? 'block' : 'none';
        }
        if (btn) {
            if (key === viewKey) {
                btn.className = 'btn btn-primary kb-nav-btn';
                btn.style.fontWeight = '700';
            } else {
                btn.className = 'btn btn-secondary kb-nav-btn';
                btn.style.fontWeight = '600';
            }
        }
    });
}

// =========================================================================================
// 1. 六大知识维度与业务地图全景 (Dimensions & Department Atlas)
// =========================================================================================

/**
 * 六大知识维度顶部胶囊切换
 */
function filterByDimension(dimKey) {
    currentKnowledgeDimension = dimKey;

    // 切换胶囊高亮状态
    document.querySelectorAll(".kb-dim-pill").forEach(p => p.classList.remove("active"));
    const activePill = document.getElementById(`kbDimPill_${dimKey}`);
    if (activePill) activePill.classList.add("active");

    // 同步两处下拉选择器
    const expDimSelect = document.getElementById("kbExplorerDimSelect");
    if (expDimSelect) expDimSelect.value = dimKey;
    const searchDimSelect = document.getElementById("kbSearchDimensionSelect");
    if (searchDimSelect) searchDimSelect.value = dimKey;

    // 重新拉取精选知识清单
    loadCuratedKnowledgeList();
}

/**
 * 加载业务知识体系指标与板块地图
 */
async function loadKnowledgeAtlas() {
    const gridEl = document.getElementById("kbDepartmentCardsGrid");
    const statsEl = document.getElementById("kbAtlasTotalStats");
    if (!gridEl) return;

    try {
        const res = await api("knowledge_overview");
        if (res && res.success) {
            const totalDocs = res.total_curated_docs || 0;
            const dimensions = res.dimensions || [];
            const depts = res.departments || [];

            // 1. 更新顶部总指标
            if (statsEl) {
                safeSetHTML(statsEl, `精选业务知识资产: <b style="color:#10b981; font-size:13px">${totalDocs.toLocaleString()}</b> 篇 · 彻底过滤 2,963 个脚本与日志噪音`);
            }

            // 2. 更新六大维度各自分类数量胶囊
            const allCountEl = document.getElementById("kbDimCount_all");
            if (allCountEl) allCountEl.innerText = totalDocs;

            dimensions.forEach(dim => {
                const badge = document.getElementById(`kbDimCount_${dim.key}`);
                if (badge) badge.innerText = dim.count || 0;
            });

            // 3. 渲染业务板块知识分布卡片网格
            gridEl.innerHTML = "";
            window._deptSubCategories = {};
            depts.forEach(d => {
                const s = d.stats || {};
                const dims = d.dimensions || {};
                window._deptSubCategories[d.name] = d.sub_categories || [];
                const card = document.createElement("div");
                card.className = `kb-dept-card ${d.name === currentExplorerDept ? 'active' : ''}`;
                card.id = `kbDeptCard_${d.alias}`;
                card.onclick = () => selectDepartmentFromAtlas(d.name);

                // 生成维度迷你标签
                let dimBadgesHtml = "";
                if (dims.monetization) dimBadgesHtml += `<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(234,179,8,0.18); color:#b45309; font-weight:700">💰 搞钱 ${dims.monetization}</span> `;
                if (dims.standards) dimBadgesHtml += `<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(59,130,246,0.1); color:#3b82f6">标准 ${dims.standards}</span> `;
                if (dims.rules) dimBadgesHtml += `<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(239,68,68,0.1); color:#ef4444">红线 ${dims.rules}</span> `;
                if (dims.sop) dimBadgesHtml += `<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(16,185,129,0.1); color:#10b981">SOP ${dims.sop}</span> `;
                if (dims.learning) dimBadgesHtml += `<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(245,158,11,0.1); color:#f59e0b">认知 ${dims.learning}</span> `;
                if (dims.review) dimBadgesHtml += `<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(139,92,246,0.1); color:#8b5cf6">复盘 ${dims.review}</span> `;

                // 二级分类标签摘要 (前3个)
                let subCatsHtml = "";
                const scList = (d.sub_categories || []).slice(0, 3);
                if (scList.length > 0) {
                    subCatsHtml = `<div style="display:flex; gap:3px; flex-wrap:wrap; margin-bottom:6px">` +
                        scList.map(sc => `<span style="font-size:9.5px; padding:1px 4px; border-radius:3px; background:var(--card2); border:1px solid var(--border); color:var(--dim)">${escapeHtml(sc.name)}</span>`).join('') +
                        `</div>`;
                }

                safeSetHTML(card, `
                    <div>
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px">
                            <span style="font-size:22px">${d.icon}</span>
                            <span style="font-size:11px; padding:2px 7px; border-radius:4px; background:${d.color}15; color:${d.color}; font-weight:700">${escapeHtml(d.tag)}</span>
                        </div>
                        <div style="font-size:13.5px; font-weight:700; color:var(--text); margin-bottom:4px">${escapeHtml(d.name)}</div>
                        <div style="font-size:11px; color:var(--dim); line-height:1.4; margin-bottom:6px; min-height:28px">${escapeHtml(d.desc)}</div>
                        ${subCatsHtml}
                    </div>
                    <div>
                        <div style="display:flex; gap:4px; flex-wrap:wrap; margin-bottom:8px">
                            ${dimBadgesHtml || '<span style="font-size:10.5px; color:var(--dim)">专项专题资料</span>'}
                        </div>
                        <div style="display:flex; justify-content:space-between; align-items:center; border-top:1px solid var(--border); padding-top:6px; font-size:11px; color:var(--dim)">
                            <span><b>${s.total_files || 0}</b> 篇纯知识</span>
                            <span>📝 ${s.markdown || 0} | 📊 ${s.office_docs || 0}</span>
                        </div>
                    </div>
                `);
                gridEl.appendChild(card);
            });
        } else {
            safeSetHTML(gridEl, `<div style="grid-column:1/-1; padding:20px; text-align:center; color:var(--warn)">❌ 加载知识全景失败: ${res.error || "未知异常"}</div>`);
        }
    } catch (e) {
        safeSetHTML(gridEl, `<div style="grid-column:1/-1; padding:20px; text-align:center; color:var(--warn)">❌ 网络请求异常: ${e.message}</div>`);
    }
}

/**
 * 动态渲染二级专业子分类胶囊栏
 */
function renderSubCategoryPills(deptName) {
    const sec = document.getElementById("kbSubCategorySection");
    const bar = document.getElementById("kbSubCategoryPillsBar");
    const activeName = document.getElementById("kbSubCatActiveName");
    if (!sec || !bar) return;

    if (!deptName || deptName === 'all' || deptName === 'ALL') {
        sec.style.display = "none";
        return;
    }

    const list = (window._deptSubCategories && window._deptSubCategories[deptName]) || [];
    if (!list || list.length === 0) {
        sec.style.display = "none";
        return;
    }

    sec.style.display = "block";
    if (activeName) activeName.innerText = currentExplorerSubCategory === 'all' ? '全部' : currentExplorerSubCategory;

    let html = `<button class="btn btn-small ${currentExplorerSubCategory==='all'?'btn-primary':'btn-secondary'}" onclick="filterBySubCategory('all')" style="padding:2px 8px; font-size:11px; white-space:nowrap; font-weight:700">全部</button>`;
    list.forEach(sc => {
        const isActive = currentExplorerSubCategory === sc.name;
        html += `<button class="btn btn-small ${isActive?'btn-primary':'btn-secondary'}" onclick="filterBySubCategory('${escapeHtml(sc.name)}')" style="padding:2px 8px; font-size:11px; white-space:nowrap; ${isActive?'font-weight:700':''}">${escapeHtml(sc.name)} <span style="opacity:0.8; font-size:10px">(${sc.count})</span></button>`;
    });
    safeSetHTML(bar, html);
}

/**
 * 点击二级专业子分类进行过滤
 */
function filterBySubCategory(subCat) {
    currentExplorerSubCategory = subCat;
    const activeName = document.getElementById("kbSubCatActiveName");
    if (activeName) activeName.innerText = subCat === 'all' ? '全部' : subCat;
    renderSubCategoryPills(currentExplorerDept);
    loadCuratedKnowledgeList();
}

/**
 * 点击板块地图卡片定位
 */
function selectDepartmentFromAtlas(deptName) {
    currentExplorerDept = deptName;
    currentExplorerSubCategory = 'all';

    // 高亮对应卡片
    document.querySelectorAll(".kb-dept-card").forEach(c => c.classList.remove("active"));
    const depts = document.querySelectorAll(".kb-dept-card");
    depts.forEach(c => {
        if (c.innerHTML.includes(deptName)) {
            c.classList.add("active");
        }
    });

    // 同步下拉框
    const selectEl = document.getElementById("kbExplorerDeptSelect");
    if (selectEl) selectEl.value = deptName;

    // 渲染二级专业分类
    renderSubCategoryPills(deptName);

    // 重新加载精选知识清单
    loadCuratedKnowledgeList();

    // 滚动至列表区
    const explorerCol = document.getElementById("kbExplorerCol");
    if (explorerCol) explorerCol.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

// =========================================================================================
// 2. 精选业务知识列表加载器 (Curated Business Knowledge Engine)
// =========================================================================================

/**
 * 核心：按业务板块 + 六大知识维度 + 关键词加载知识卡片清单
 */
async function loadCuratedKnowledgeList() {
    const listEl = document.getElementById("kbExplorerFileList");
    const countBadge = document.getElementById("kbListCountBadge");
    const modeTitle = document.getElementById("kbListModeTitle");
    if (!listEl) return;

    safeSetHTML(listEl, `<div style="padding:28px; text-align:center; color:var(--dim); font-size:12.5px">⏳ 正在筛选并装载高价值业务知识资产...</div>`);

    try {
        const res = await api("knowledge_list_curated", {
            department: currentExplorerDept,
            dimension: currentKnowledgeDimension,
            sub_category: currentExplorerSubCategory,
            search: currentExplorerSearch,
            limit: 200,
            offset: 0
        });

        if (res && res.success) {
            const items = res.items || [];
            const total = res.total_count || 0;

            if (countBadge) countBadge.innerText = `${total} 篇`;
            if (modeTitle) {
                const dimNameMap = {
                    all: "全域知识清单",
                    monetization: "💰 搞钱底牌与赢单库",
                    standards: "📐 标准与规范",
                    rules: "⛔ 守则与红线",
                    sop: "🔄 业务流程与SOP",
                    learning: "💡 认知与学习",
                    domain: "📑 专题研报",
                    review: "📈 业务复盘"
                };
                let titleTxt = dimNameMap[currentKnowledgeDimension] || "业务知识清单";
                if (currentExplorerSubCategory !== 'all') {
                    titleTxt += ` · ${currentExplorerSubCategory}`;
                }
                modeTitle.innerText = titleTxt;
            }

            if (items.length === 0) {
                safeSetHTML(listEl, `
                    <div style="padding:32px 16px; text-align:center; color:var(--dim); font-size:12px">
                        <span style="font-size:24px; display:block; margin-bottom:8px">📭</span>
                        未找到符合条件的纯业务知识文档。<br>
                        <span style="font-size:11px; opacity:0.8">提示：当前已彻底过滤运行脚本与日志，请尝试切换上方维度或业务板块。</span>
                    </div>
                `);
                return;
            }

            listEl.innerHTML = "";
            items.forEach((item, idx) => {
                const card = document.createElement("div");
                card.className = `kb-curated-card ${item.rel_path === currentActiveRelPath ? 'active' : ''}`;

                let extIcon = "📝";
                if ([".xlsx", ".xls", ".csv"].includes(item.ext)) extIcon = "📊";
                else if (item.ext === ".pdf") extIcon = "📕";
                else if (item.ext === ".json") extIcon = "⚙️";
                else if ([".png", ".jpg", ".jpeg"].includes(item.ext)) extIcon = "🖼️";

                safeSetHTML(card, `
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:6px">
                        <div style="display:flex; align-items:center; gap:5px; flex-wrap:wrap">
                            <span style="font-size:10.5px; padding:1px 6px; border-radius:3px; background:${item.dimension_bg || 'rgba(59,130,246,0.1)'}; color:${item.dimension_color || '#3b82f6'}; font-weight:700">
                                ${item.dimension_icon || '🏷️'} ${escapeHtml(item.dimension_name || '知识')}
                            </span>
                            <span style="font-size:10.5px; padding:1px 5px; border-radius:3px; background:var(--card2); border:1px solid var(--border); color:var(--dim)">
                                ${item.dept_icon || '🏢'} ${escapeHtml(item.department)}
                            </span>
                            ${item.sub_category ? `<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(16,185,129,0.08); border:1px solid rgba(16,185,129,0.22); color:#047857; font-weight:600">📁 ${escapeHtml(item.sub_category)}</span>` : ''}
                        </div>
                        <span style="font-size:10px; color:var(--dim); font-family:monospace">${item.mtime ? item.mtime.split(' ')[0] : ''}</span>
                    </div>
                    <div style="font-weight:700; color:var(--text); font-size:12.5px; line-height:1.4; word-break:break-word" title="${escapeHtml(item.title)}">
                        ${extIcon} ${escapeHtml(item.title)}
                    </div>
                    <div style="display:flex; justify-content:space-between; align-items:center; font-size:10.5px; color:var(--dim); font-family:monospace; margin-top:2px">
                        <span style="white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:80%" title="${escapeHtml(item.rel_path)}">
                            ${escapeHtml(item.rel_path)}
                        </span>
                        <span style="flex-shrink:0">${item.size_human}</span>
                    </div>
                `);

                card.onclick = () => {
                    document.querySelectorAll(".kb-curated-card").forEach(c => c.classList.remove("active"));
                    card.classList.add("active");
                    previewKnowledgeFile(item.rel_path, item);
                };

                listEl.appendChild(card);
            });

            // 若当前未选定文件，默认自动调起首篇直展阅读
            if (!currentActiveRelPath && items.length > 0) {
                previewKnowledgeFile(items[0].rel_path, items[0]);
                const firstCard = listEl.querySelector(".kb-curated-card");
                if (firstCard) firstCard.classList.add("active");
            }

        } else {
            safeSetHTML(listEl, `<div style="padding:20px; text-align:center; color:var(--warn)">❌ 读取失败: ${res.error || "未知异常"}</div>`);
        }
    } catch (e) {
        safeSetHTML(listEl, `<div style="padding:20px; text-align:center; color:var(--warn)">❌ 读取异常: ${e.message}</div>`);
    }
}

/**
 * 业务板块级联选择变化
 */
function onExplorerDeptChange(deptVal) {
    currentExplorerDept = deptVal;
    currentExplorerSubCategory = 'all';
    renderSubCategoryPills(deptVal);
    loadCuratedKnowledgeList();
}

/**
 * 知识维度级联选择变化
 */
function onExplorerDimChange(dimVal) {
    filterByDimension(dimVal);
}

/**
 * 列表快捷防抖搜索输入
 */
function onExplorerFilterInput(val) {
    const clearBtn = document.getElementById("kbExplorerFilterClear");
    if (clearBtn) clearBtn.style.display = val ? "inline-block" : "none";

    if (filterDebounceTimer) clearTimeout(filterDebounceTimer);
    filterDebounceTimer = setTimeout(() => {
        currentExplorerSearch = val.trim();
        loadCuratedKnowledgeList();
    }, 250);
}

function clearExplorerFilterInput() {
    const inputEl = document.getElementById("kbExplorerFilterInput");
    const clearBtn = document.getElementById("kbExplorerFilterClear");
    if (inputEl) inputEl.value = "";
    if (clearBtn) clearBtn.style.display = "none";
    currentExplorerSearch = "";
    loadCuratedKnowledgeList();
}

// =========================================================================================
// 3. 高精度多维全文检索 (High-Precision Full-Text Search with Dimensions)
// =========================================================================================

async function executeKnowledgeSearch() {
    const inputEl = document.getElementById("kbSearchInput");
    const deptSelect = document.getElementById("kbSearchDeptSelect");
    const dimSelect = document.getElementById("kbSearchDimensionSelect");
    const wrapperEl = document.getElementById("kbSearchResultsWrapper");
    const listEl = document.getElementById("kbSearchResultsList");
    const summaryEl = document.getElementById("kbSearchResultsSummary");
    const clearBtn = document.getElementById("kbSearchClearBtn");

    if (!inputEl || !listEl) return;
    const query = inputEl.value.trim();
    if (!query) {
        showToast("请输入需要检索的知识关键词", "info");
        return;
    }

    if (clearBtn) clearBtn.style.display = "block";
    wrapperEl.style.display = "block";
    safeSetHTML(listEl, `<div style="padding:16px; text-align:center; color:var(--dim)">⚡ 正在全域毫秒级检索纯业务知识资产...</div>`);

    const dept = deptSelect ? deptSelect.value : "all";
    const dimension = dimSelect ? dimSelect.value : "all";

    try {
        const res = await api("knowledge_search", { query, dept, dimension, limit: 25 });
        if (res && res.success) {
            const hits = res.results || [];
            if (summaryEl) {
                summaryEl.innerText = `找到 ${hits.length} 条高置信度知识文档（用时 ${(res.elapsed_ms || 15).toFixed(1)}ms）`;
            }

            if (hits.length === 0) {
                safeSetHTML(listEl, `<div style="padding:16px; text-align:center; color:var(--dim)">⚠️ 未找到匹配业务知识文档。提示：运行脚本与日志已严格排除，请尝试缩短关键词。</div>`);
                return;
            }

            listEl.innerHTML = "";
            hits.forEach((h, idx) => {
                const item = document.createElement("div");
                item.className = "kb-search-hit-item";
                item.onclick = () => {
                    previewKnowledgeFile(h.rel_path, h);
                };

                // 高亮关键词
                let snippetHtml = escapeHtml(h.snippet || "");
                query.split(/\s+/).forEach(token => {
                    if (token) {
                        const regex = new RegExp(`(${token})`, "gi");
                        snippetHtml = snippetHtml.replace(regex, '<b style="color:#f59e0b; background:rgba(245,158,11,0.18); padding:1px 3px; border-radius:2px">$1</b>');
                    }
                });

                safeSetHTML(item, `
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px">
                        <div style="font-weight:700; color:var(--text); font-size:13px">
                            ${idx + 1}. 📄 ${escapeHtml(h.title || h.filename)}
                        </div>
                        <div style="display:flex; gap:5px; align-items:center">
                            <span style="font-size:10px; padding:1px 5px; border-radius:3px; background:${h.dimension_color ? h.dimension_color+'15' : 'rgba(59,130,246,0.1)'}; color:${h.dimension_color || '#3b82f6'}; font-weight:700">
                                ${h.dimension_icon || '🏷️'} ${escapeHtml(h.dimension_name || '知识')}
                            </span>
                            <span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(16,185,129,0.12); color:#10b981; font-weight:600">
                                ${escapeHtml(h.department)}
                            </span>
                        </div>
                    </div>
                    <div style="font-size:11px; color:var(--dim); font-family:monospace; margin-bottom:6px">
                        📍 ${escapeHtml(h.rel_path)}:${h.line_number} · ${h.mtime}
                    </div>
                    <div style="font-size:11.5px; color:#cbd5e1; background:#0f172a; padding:6px 10px; border-radius:4px; font-family:monospace; white-space:pre-wrap; line-height:1.4">
                        ${snippetHtml}
                    </div>
                `);
                listEl.appendChild(item);
            });
        } else {
            safeSetHTML(listEl, `<div style="padding:16px; text-align:center; color:var(--warn)">❌ 检索失败: ${res.error || "未知异常"}</div>`);
        }
    } catch (e) {
        safeSetHTML(listEl, `<div style="padding:16px; text-align:center; color:var(--warn)">❌ 检索网络异常: ${e.message}</div>`);
    }
}

function quickSearchKeyword(kw) {
    const inputEl = document.getElementById("kbSearchInput");
    if (!inputEl) return;
    inputEl.value = kw;
    executeKnowledgeSearch();
}

function clearKnowledgeSearch() {
    const inputEl = document.getElementById("kbSearchInput");
    const clearBtn = document.getElementById("kbSearchClearBtn");
    if (inputEl) inputEl.value = "";
    if (clearBtn) clearBtn.style.display = "none";
    closeSearchResults();
}

function closeSearchResults() {
    const wrapperEl = document.getElementById("kbSearchResultsWrapper");
    if (wrapperEl) wrapperEl.style.display = "none";
}

// =========================================================================================
// 4. 零下载沉浸式全屏预览器 (Zero-Download Inline Viewer Engine)
// =========================================================================================

async function previewKnowledgeFile(relPath, itemMeta = null) {
    if (!relPath) return;
    currentActiveRelPath = relPath;

    const viewerTitle = document.getElementById("kbViewerFileName");
    const viewerRelPath = document.getElementById("kbViewerRelPath");
    const viewerIcon = document.getElementById("kbViewerIcon");
    const viewerBody = document.getElementById("kbViewerBody");
    const sheetTabs = document.getElementById("kbViewerSheetTabs");
    const typoraBtn = document.getElementById("kbBtnOpenTypora");
    const rawLink = document.getElementById("kbBtnRawFile");

    const dimTag = document.getElementById("kbViewerDimTag");
    const deptTag = document.getElementById("kbViewerDeptTag");
    const extTag = document.getElementById("kbViewerExtTag");

    if (sheetTabs) sheetTabs.style.display = "none";
    if (typoraBtn) typoraBtn.style.display = relPath.endsWith(".md") ? "inline-block" : "none";

    const fileName = relPath.split("/").pop();
    if (viewerTitle) viewerTitle.innerText = (itemMeta && itemMeta.title) ? itemMeta.title : fileName;
    if (viewerRelPath) viewerRelPath.innerText = relPath;

    if (rawLink) {
        rawLink.href = `/knowledge-file/${encodeURI(relPath)}`;
        rawLink.style.display = "inline-block";
    }

    // 设置初始标签
    if (itemMeta) {
        if (dimTag) {
            dimTag.innerText = `${itemMeta.dimension_icon || '🏷️'} ${itemMeta.dimension_name || '业务知识'}`;
            dimTag.style.display = "inline-block";
            dimTag.style.background = itemMeta.dimension_bg || "rgba(59,130,246,0.12)";
            dimTag.style.color = itemMeta.dimension_color || "#3b82f6";
        }
        if (deptTag) {
            deptTag.innerText = `${itemMeta.dept_icon || '🏢'} ${itemMeta.department || ''}`;
            deptTag.style.display = "inline-block";
        }
        if (extTag) {
            extTag.innerText = (itemMeta.ext || '').replace('.', '').toUpperCase();
            extTag.style.display = "inline-block";
        }
    }

    safeSetHTML(viewerBody, `
        <div style="display:flex; justify-content:center; align-items:center; height:100%; color:var(--dim); padding:40px">
            ⏳ 正在调起零下载阅读引擎解析 ${escapeHtml(fileName)}...
        </div>
    `);

    try {
        const res = await api("knowledge_read_file", { rel_path: relPath });
        if (res && res.success) {
            currentViewerContentText = res.content || "";
            const fmt = res.format;

            // 补充更新元数据标签
            if (viewerTitle && res.title) viewerTitle.innerText = res.title;
            if (dimTag && res.dimension_name) {
                dimTag.innerText = `${res.dimension_icon || '🏷️'} ${res.dimension_name}`;
                dimTag.style.display = "inline-block";
                dimTag.style.color = res.dimension_color || "#3b82f6";
            }
            if (deptTag && res.department) {
                deptTag.innerText = `${res.dept_icon || '🏢'} ${res.department}`;
                deptTag.style.display = "inline-block";
            }
            if (extTag && res.ext) {
                extTag.innerText = res.ext.replace('.', '').toUpperCase();
                extTag.style.display = "inline-block";
            }

            // 1. Markdown 渲染
            if (fmt === "markdown") {
                if (viewerIcon) viewerIcon.innerText = "📝";
                const canvas = document.createElement("div");
                canvas.className = "kb-markdown-canvas";
                safeSetHTML(canvas, renderMarkdown(res.content));
                viewerBody.innerHTML = "";
                viewerBody.appendChild(canvas);
            }
            // 2. 电子表格 (SheetJS 交互式渲染)
            else if (fmt === "excel") {
                if (viewerIcon) viewerIcon.innerText = "📊";
                await renderSpreadsheetZeroDownload(res.file_url, fileName);
            }
            // 3. JSON 格式化高亮
            else if (fmt === "json") {
                if (viewerIcon) viewerIcon.innerText = "⚙️";
                try {
                    const parsed = JSON.parse(res.content);
                    const formatted = JSON.stringify(parsed, null, 2);
                    currentViewerContentText = formatted;
                    safeSetHTML(viewerBody, `
                        <div style="padding:16px; background:#0f172a; height:100%; overflow:auto">
                            <pre style="margin:0; font-family:monospace; font-size:12px; color:#38bdf8">${escapeHtml(formatted)}</pre>
                        </div>
                    `);
                } catch (e) {
                    safeSetHTML(viewerBody, `
                        <div style="padding:16px; background:#0f172a; height:100%; overflow:auto">
                            <pre style="margin:0; font-family:monospace; font-size:12px; color:#e2e8f0">${escapeHtml(res.content)}</pre>
                        </div>
                    `);
                }
            }
            // 4. 图片直展
            else if (fmt === "image") {
                if (viewerIcon) viewerIcon.innerText = "🖼️";
                safeSetHTML(viewerBody, `
                    <div style="display:flex; flex-direction:column; justify-content:center; align-items:center; height:100%; padding:20px; background:#0b0f19">
                        <img src="${res.file_url}" style="max-width:100%; max-height:85vh; border-radius:6px; box-shadow:0 8px 30px rgba(0,0,0,0.5); object-fit:contain" alt="${escapeHtml(fileName)}">
                        <div style="margin-top:10px; font-size:11px; color:#94a3b8">${escapeHtml(fileName)} · ${res.ext.toUpperCase()} 图像资产</div>
                    </div>
                `);
            }
            // 5. PDF 报告直展
            else if (fmt === "pdf") {
                if (viewerIcon) viewerIcon.innerText = "📕";
                safeSetHTML(viewerBody, `
                    <iframe src="${res.file_url}" style="width:100%; height:100%; min-height:560px; border:none"></iframe>
                `);
            }
            // 6. 音视频媒体直展
            else if (fmt === "media") {
                if (viewerIcon) viewerIcon.innerText = "🎬";
                const isVideo = [".mp4", ".mov"].includes(res.ext);
                safeSetHTML(viewerBody, `
                    <div style="display:flex; flex-direction:column; justify-content:center; align-items:center; height:100%; padding:30px; background:#0b0f19">
                        ${isVideo ?
                            `<video controls src="${res.file_url}" style="max-width:90%; max-height:75vh; border-radius:8px; outline:none; background:#000"></video>` :
                            `<audio controls src="${res.file_url}" style="width:80%; max-width:480px; margin:40px 0"></audio>`
                        }
                        <div style="margin-top:14px; font-size:12px; color:#94a3b8">🎧 ${escapeHtml(fileName)} 多媒体资产在线直放</div>
                    </div>
                `);
            }
            // 7. 纯文本与其他格式
            else {
                if (viewerIcon) viewerIcon.innerText = "📄";
                safeSetHTML(viewerBody, `
                    <div style="padding:16px; background:#0f172a; height:100%; overflow:auto">
                        <pre style="margin:0; font-family:monospace; font-size:12px; color:#e2e8f0; white-space:pre-wrap">${escapeHtml(res.content || "")}</pre>
                    </div>
                `);
            }
        } else {
            safeSetHTML(viewerBody, `<div style="padding:30px; text-align:center; color:var(--warn)">❌ 读取失败: ${res.error || "未知异常"}</div>`);
        }
    } catch (e) {
        safeSetHTML(viewerBody, `<div style="padding:30px; text-align:center; color:var(--warn)">❌ 预览网络异常: ${e.message}</div>`);
    }
}

/**
 * SheetJS 电子表格零下载实时渲染引擎
 */
async function renderSpreadsheetZeroDownload(fileUrl, fileName) {
    const viewerBody = document.getElementById("kbViewerBody");
    const sheetTabs = document.getElementById("kbViewerSheetTabs");
    if (!viewerBody) return;

    safeSetHTML(viewerBody, `<div style="padding:30px; text-align:center; color:var(--dim)">⏳ 正在调起 SheetJS 引擎解析多工作表数据...</div>`);

    try {
        if (typeof window.ensureXlsx === 'function') {
            await window.ensureXlsx();
        }

        if (!window.XLSX) {
            throw new Error("SheetJS (XLSX) 模块未正确装载");
        }

        const resp = await fetch(fileUrl);
        if (!resp.ok) throw new Error(`获取文件流失败 HTTP ${resp.status}`);
        const arrayBuffer = await resp.arrayBuffer();

        const wb = XLSX.read(arrayBuffer, { type: 'array' });
        currentWorkbookData = wb;

        const sheetNames = wb.SheetNames || [];
        if (sheetNames.length === 0) {
            safeSetHTML(viewerBody, `<div style="padding:20px; text-align:center; color:var(--dim)">⚠️ 该表格没有包含有效的工作表</div>`);
            return;
        }

        // 渲染 Sheet 切换选项卡
        if (sheetTabs) {
            sheetTabs.innerHTML = "";
            sheetTabs.style.display = "flex";

            sheetNames.forEach((sName, idx) => {
                const btn = document.createElement("button");
                btn.className = idx === 0 ? "btn btn-primary kb-sheet-tab-btn" : "btn btn-secondary kb-sheet-tab-btn";
                btn.innerText = `📄 ${sName}`;
                btn.onclick = () => switchActiveSheet(sName, btn);
                sheetTabs.appendChild(btn);
            });
        }

        // 默认渲染第一个 Sheet
        displaySheet(wb, sheetNames[0]);
    } catch (e) {
        safeSetHTML(viewerBody, `
            <div style="padding:30px; text-align:center; color:var(--warn)">
                ❌ 表格在线解析失败: ${e.message}<br><br>
                <a href="${fileUrl}" target="_blank" class="btn btn-secondary">直接下载原始表格文件</a>
            </div>
        `);
    }
}

function switchActiveSheet(sName, activeBtn) {
    if (!currentWorkbookData) return;
    document.querySelectorAll(".kb-sheet-tab-btn").forEach(b => {
        b.className = "btn btn-secondary kb-sheet-tab-btn";
    });
    if (activeBtn) activeBtn.className = "btn btn-primary kb-sheet-tab-btn";
    displaySheet(currentWorkbookData, sName);
}

function displaySheet(workbook, sheetName) {
    const viewerBody = document.getElementById("kbViewerBody");
    if (!viewerBody || !workbook) return;

    activeSheetName = sheetName;
    const ws = workbook.Sheets[sheetName];
    if (!ws) {
        safeSetHTML(viewerBody, `<div style="padding:20px; text-align:center; color:var(--dim)">工作表 ${escapeHtml(sheetName)} 为空</div>`);
        return;
    }

    // 利用 SheetJS 自带的 sheet_to_html 并注入高雅现代表格样式
    const rawTableHtml = XLSX.utils.sheet_to_html(ws, { header: '', footer: '' });

    const container = document.createElement("div");
    container.style.cssText = "padding:16px; overflow:auto; height:100%; font-family:-apple-system,BlinkMacSystemFont,monospace; font-size:12px; color:#1e293b";

    container.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; font-weight:700; color:#0f766e">
            <span>📊 当前工作表：${escapeHtml(sheetName)}</span>
            <span style="font-size:11px; color:var(--dim)">已就绪 · 支持滚动查阅与打印</span>
        </div>
        <div class="kb-spreadsheet-table-wrap" style="overflow-x:auto; border:1px solid #cbd5e1; border-radius:6px">
            ${rawTableHtml}
        </div>
    `;

    const tableEl = container.querySelector("table");
    if (tableEl) {
        tableEl.style.cssText = "width:100%; border-collapse:collapse; background:#ffffff; text-align:left";
        const ths = tableEl.querySelectorAll("tr:first-child td, tr:first-child th");
        ths.forEach(th => {
            th.style.cssText = "background:#f1f5f9; color:#0f172a; font-weight:700; border:1px solid #cbd5e1; padding:6px 10px; white-space:nowrap";
        });
        const tds = tableEl.querySelectorAll("td");
        tds.forEach(td => {
            td.style.border = "1px solid #e2e8f0";
            td.style.padding = "5px 8px";
        });
    }

    viewerBody.innerHTML = "";
    viewerBody.appendChild(container);
}

/**
 * 在 Typora 中打开当前文件
 */
async function openCurrentInTypora() {
    if (!currentActiveRelPath) {
        showToast("未选定文件", "error");
        return;
    }
    showToast("正在本地调起 Typora...", "info");
    try {
        const res = await api("open_in_typora", { path: currentActiveRelPath });
        if (res && res.success) {
            showToast("🎉 已在 Typora 中成功打开文档", "success");
        } else {
            showToast(`调起失败: ${res.error || "未知原因"}`, "warn");
        }
    } catch (e) {
        showToast(`请求异常: ${e.message}`, "error");
    }
}

/**
 * 复制当前预览文本
 */
function copyKnowledgeContent() {
    if (!currentViewerContentText) {
        if (currentActiveRelPath) {
            copyText(currentActiveRelPath);
            showToast("已复制文件路径", "success");
            return;
        }
        showToast("暂无可复制内容", "warn");
        return;
    }
    copyText(currentViewerContentText);
}

/**
 * 打印/PDF 导出支持
 */
function printKnowledgeContent() {
    const viewerBody = document.getElementById("kbViewerBody");
    const viewerTitle = document.getElementById("kbViewerFileName");
    if (!viewerBody) return;

    const title = viewerTitle ? viewerTitle.innerText : "8899 业务知识文档";

    const iframe = document.createElement('iframe');
    iframe.style.position = 'absolute';
    iframe.style.width = '0px';
    iframe.style.height = '0px';
    iframe.style.border = 'none';
    document.body.appendChild(iframe);

    const doc = iframe.contentWindow.document;
    doc.open();
    doc.write(`
        <html>
        <head>
            <title>${escapeHtml(title)}</title>
            <style>
                body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; padding: 30px; color: #1e293b; background: #fff; }
                h1 { color: #1e40af; border-bottom: 2px solid #bfdbfe; padding-bottom: 8px; font-size: 20px; }
                table { width: 100%; border-collapse: collapse; margin: 15px 0; font-size: 12px; }
                th, td { border: 1px solid #cbd5e1; padding: 6px 10px; }
                th { background-color: #f1f5f9; font-weight: bold; }
                pre { background: #f8fafc; border: 1px solid #e2e8f0; padding: 10px; font-size: 11px; }
            </style>
        </head>
        <body>
            <h1>${escapeHtml(title)}</h1>
            <div>${viewerBody.innerHTML}</div>
        </body>
        </html>
    `);
    doc.close();

    setTimeout(() => {
        iframe.contentWindow.focus();
        iframe.contentWindow.print();
        document.body.removeChild(iframe);
    }, 400);
}

/**
 * 调整工作台双栏排版比例 (std: 460px / wide: 560px / compact: 380px)
 */
function setKbLayoutRatio(ratio) {
    const grid = document.getElementById("kbWorkspaceGrid");
    if (!grid) return;

    grid.classList.remove("ratio-wide", "ratio-compact", "full-preview");

    const btnStd = document.getElementById("kbBtnRatioStd");
    const btnWide = document.getElementById("kbBtnRatioWide");
    const btnCompact = document.getElementById("kbBtnRatioCompact");
    const btnFull = document.getElementById("kbBtnToggleFullPreview");

    [btnStd, btnWide, btnCompact].forEach(b => { if (b) b.classList.remove("active"); });
    if (btnFull) btnFull.innerText = "⛶ 全屏直展";

    if (ratio === "wide") {
        grid.classList.add("ratio-wide");
        if (btnWide) btnWide.classList.add("active");
    } else if (ratio === "compact") {
        grid.classList.add("ratio-compact");
        if (btnCompact) btnCompact.classList.add("active");
    } else {
        if (btnStd) btnStd.classList.add("active");
    }
}

/**
 * 切换右栏沉浸式全屏直展与恢复双栏
 */
function toggleKbFullPreview() {
    const grid = document.getElementById("kbWorkspaceGrid");
    const btnFull = document.getElementById("kbBtnToggleFullPreview");
    if (!grid) return;

    const isFull = grid.classList.contains("full-preview");
    if (isFull) {
        grid.classList.remove("full-preview");
        if (btnFull) btnFull.innerText = "⛶ 全屏直展";
    } else {
        grid.classList.add("full-preview");
        if (btnFull) btnFull.innerText = "↩️ 恢复双栏";
    }
}

/**
 * 折叠/展开 业务知识分布地图
 */
function toggleAtlasSection() {
    const cardsGrid = document.getElementById("kbDepartmentCardsGrid");
    const btn = document.getElementById("kbAtlasCollapseBtn");
    if (!cardsGrid) return;

    const isHidden = cardsGrid.style.display === "none";
    if (isHidden) {
        cardsGrid.style.display = "grid";
        if (btn) btn.innerText = "🔼 折叠地图";
    } else {
        cardsGrid.style.display = "none";
        if (btn) btn.innerText = "🔽 展开地图";
    }
}

// Markdown 渲染增强函数
function renderMarkdown(md) {
    if (!md) return "";

    let escaped = md
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');

    let html = escaped
        .replace(/^#\s+(.*)$/gm, '<h1 style="color:#1e40af; font-size:18px; margin-top:16px; margin-bottom:10px; border-bottom:1px solid #cbd5e1; padding-bottom:6px">$1</h1>')
        .replace(/^##\s+(.*)$/gm, '<h2 style="color:#0f766e; font-size:15px; margin-top:14px; margin-bottom:8px; border-bottom:1px solid #e2e8f0; padding-bottom:4px">$1</h2>')
        .replace(/^###\s+(.*)$/gm, '<h3 style="color:#d97706; font-size:13.5px; margin-top:12px; margin-bottom:6px">$1</h3>')
        .replace(/^-\s+(.*)$/gm, '<li style="margin-left:18px; margin-bottom:4px">$1</li>')
        .replace(/^\d+\.\s+(.*)$/gm, '<li style="margin-left:18px; margin-bottom:4px; list-style-type:decimal">$1</li>')
        .replace(/\*\*(.*?)\*\*/g, '<strong style="color:#1d4ed8">$1</strong>')
        .replace(/`(.*?)`/g, '<code style="background:#f1f5f9; padding:2px 5px; border-radius:4px; font-family:monospace; color:#dc2626">$1</code>')
        .replace(/---/g, '<hr style="border:none; border-top:1px solid #e2e8f0; margin:15px 0">');

    const lines = html.split('\n');
    let inTable = false;
    let tableHtml = "";
    let processedLines = [];

    for (let i = 0; i < lines.length; i++) {
        let line = lines[i].trim();
        if (line.startsWith('|') && line.endsWith('|')) {
            if (!inTable) {
                inTable = true;
                tableHtml = '<table style="width:100%; border-collapse:collapse; margin:15px 0; font-size:12px; border:1px solid #cbd5e1">';
            }
            if (line.includes('---') || line.includes(':---') || line.includes('---:')) {
                continue;
            }
            let cells = line.split('|').slice(1, -1);
            let rowType = tableHtml.includes('<thead>') ? 'td' : 'th';
            let cellStyle = rowType === 'th' ?
                'background:#f8fafc; color:#1e293b; font-weight:700; padding:8px; border:1px solid #cbd5e1' :
                'padding:8px; border:1px solid #e2e8f0';

            let rowHtml = '<tr>' + cells.map(c => `<${rowType} style="${cellStyle}">${c.trim()}</${rowType}>`).join('') + '</tr>';
            if (rowType === 'th') {
                tableHtml += '<thead>' + rowHtml + '</thead><tbody>';
            } else {
                tableHtml += rowHtml;
            }
        } else {
            if (inTable) {
                inTable = false;
                tableHtml += '</tbody></table>';
                processedLines.push(tableHtml);
                tableHtml = "";
            }
            processedLines.push(line);
        }
    }
    if (inTable) {
        tableHtml += '</tbody></table>';
        processedLines.push(tableHtml);
    }

    const rawHtml = processedLines.join('<br>').replace(/(<br>){2,}/g, '<br><br>');
    return typeof safeHTML === "function" ? safeHTML(rawHtml) : rawHtml;
}

// =========================================================================================
// 5. 飞书 Wiki 空间连接与挂载逻辑 (完整保留原生生态)
// =========================================================================================

async function loadFeishuWikiNodes() {
    const spaceIdInput = document.getElementById("kbFeishuSpaceId");
    if (!spaceIdInput) return;

    const spaceId = spaceIdInput.value.trim();
    const container = document.getElementById("kbFeishuNodeList");
    if (!container || !spaceId) return;

    safeSetHTML(container, `<div style="padding:15px; text-align:center; color:var(--dim)">⏳ 正在拉取飞书 Wiki 节点...</div>`);

    try {
        const res = await api("feishu_wiki_list", { space_id: spaceId });
        if (res && res.success) {
            const nodes = res.nodes || [];
            if (nodes.length === 0) {
                safeSetHTML(container, `<div style="padding:15px; text-align:center; color:var(--dim)">⚠️ 当前空间下没有节点</div>`);
                return;
            }

            container.innerHTML = "";
            nodes.forEach(node => {
                const row = document.createElement("div");
                row.style.cssText = "display:flex; justify-content:space-between; align-items:center; padding:8px 10px; border-bottom:1px solid var(--border); cursor:pointer";
                row.className = "wiki-node-row";

                const icon = node.obj_type === "docx" ? "📄" : "📊";
                safeSetHTML(row, `
                    <div style="font-weight:600; color:var(--text); font-size:12.5px">
                        ${icon} ${escapeHtml(node.title)}
                        <span style="font-size:10px; color:var(--dim); margin-left:6px; background:rgba(255,255,255,0.05); padding:1px 4px; border-radius:3px">${escapeHtml(node.obj_type)}</span>
                    </div>
                `);

                const viewBtn = document.createElement("button");
                viewBtn.className = "btn btn-secondary btn-small";
                viewBtn.style.cssText = "font-size:11px; padding:3px 8px; border-radius:4px";
                viewBtn.textContent = "👁️ 查看";
                viewBtn.onclick = (e) => {
                    e.stopPropagation();
                    viewFeishuDoc(node.obj_token, node.title);
                };
                row.appendChild(viewBtn);
                container.appendChild(row);
            });
        } else {
            safeSetHTML(container, `<div style="padding:15px; text-align:center; color:var(--warn)">❌ 获取节点失败: ${res.error || "未知原因"}</div>`);
        }
    } catch (e) {
        safeSetHTML(container, `<div style="padding:15px; text-align:center; color:var(--warn)">❌ 网络请求异常: ${e.message}</div>`);
    }
}

async function loadLocalWikiReports() {
    const selectEl = document.getElementById("kbLocalReportSelect");
    if (!selectEl) return;

    try {
        const res = await api("feishu_wiki_local_reports");
        if (res && res.success) {
            const reports = res.reports || [];
            selectEl.innerHTML = `<option value="">-- 选择待同步的报告 (${reports.length} 篇) --</option>`;
            reports.forEach(rep => {
                const opt = document.createElement("option");
                opt.value = rep.path;
                opt.innerText = `📝 ${rep.name} (${(rep.size / 1024).toFixed(1)} KB)`;
                selectEl.appendChild(opt);
            });
        }
    } catch (e) {}
}

async function viewFeishuDoc(objToken, title) {
    switchKbSubView('atlas');
    const viewerTitle = document.getElementById("kbViewerFileName");
    const viewerRelPath = document.getElementById("kbViewerRelPath");
    const viewerBody = document.getElementById("kbViewerBody");

    if (viewerTitle) viewerTitle.innerText = `📄 飞书云端: ${title}`;
    if (viewerRelPath) viewerRelPath.innerText = `feishu://wiki/${objToken}`;
    safeSetHTML(viewerBody, `<div style="display:flex; justify-content:center; align-items:center; height:100%; color:var(--dim)">⏳ 正在从飞书开放平台下载正文数据...</div>`);

    try {
        const res = await api("feishu_wiki_get", { obj_token: objToken });
        if (res && res.success) {
            currentViewerContentText = res.content || "";
            if (currentViewerContentText.trim() === "") {
                safeSetHTML(viewerBody, `<div style="color:var(--dim); text-align:center; padding:30px">📭 该文档暂无正文内容。</div>`);
            } else {
                const canvas = document.createElement("div");
                canvas.className = "kb-markdown-canvas";
                safeSetHTML(canvas, renderMarkdown(currentViewerContentText));
                viewerBody.innerHTML = "";
                viewerBody.appendChild(canvas);
            }
        } else {
            safeSetHTML(viewerBody, `<div style="color:var(--warn); text-align:center; padding:30px">❌ 加载文档失败: ${res.error || "未知原因"}</div>`);
        }
    } catch (e) {
        safeSetHTML(viewerBody, `<div style="color:var(--warn); text-align:center; padding:30px">❌ 请求异常: ${e.message}</div>`);
    }
}

async function syncLocalReportToFeishu() {
    const spaceIdInput = document.getElementById("kbFeishuSpaceId");
    const reportSelect = document.getElementById("kbLocalReportSelect");
    const statusEl = document.getElementById("kbFeishuSyncStatus");

    if (!spaceIdInput || !reportSelect) return;
    const spaceId = spaceIdInput.value.trim();
    const filePath = reportSelect.value;

    if (!spaceId) {
        showToast("请填写飞书知识空间 Space ID", "error");
        return;
    }
    if (!filePath) {
        showToast("请选择待同步的本地报告", "warn");
        return;
    }

    if (statusEl) {
        statusEl.style.display = "block";
        statusEl.innerHTML = `<span style="color:#3b82f6">⏳ 正在同步并挂载至飞书知识空间...</span>`;
    }

    try {
        const res = await api("feishu_wiki_sync", {
            file_path: filePath,
            space_id: spaceId
        });
        if (res && res.success) {
            if (statusEl) {
                statusEl.innerHTML = `<span style="color:#10b981">🎉 同步成功！云端节点已挂载。</span>`;
            }
            showToast("🎉 已成功发布到飞书 Wiki 空间！", "success");
            loadFeishuWikiNodes();
        } else {
            if (statusEl) {
                statusEl.innerHTML = `<span style="color:#ef4444">❌ 同步失败: ${res.message || "未知原因"}</span>`;
            }
        }
    } catch (e) {
        if (statusEl) {
            statusEl.innerHTML = `<span style="color:#ef4444">❌ 网络异常: ${e.message}</span>`;
        }
    }
}

// 兼容老版函数名
window.loadExplorerFolder = (dept, sub) => {
    currentExplorerDept = dept;
    loadCuratedKnowledgeList();
};
window.reloadExplorerCurrentFolder = () => loadCuratedKnowledgeList();

// 挂载至 window 作用域
window.initKnowledgeTab = initKnowledgeTab;
window.switchKbSubView = switchKbSubView;
window.filterByDimension = filterByDimension;
window.loadKnowledgeAtlas = loadKnowledgeAtlas;
window.selectDepartmentFromAtlas = selectDepartmentFromAtlas;
window.loadCuratedKnowledgeList = loadCuratedKnowledgeList;
window.onExplorerDeptChange = onExplorerDeptChange;
window.onExplorerDimChange = onExplorerDimChange;
window.onExplorerFilterInput = onExplorerFilterInput;
window.clearExplorerFilterInput = clearExplorerFilterInput;
window.executeKnowledgeSearch = executeKnowledgeSearch;
window.quickSearchKeyword = quickSearchKeyword;
window.clearKnowledgeSearch = clearKnowledgeSearch;
window.closeSearchResults = closeSearchResults;
window.previewKnowledgeFile = previewKnowledgeFile;
window.renderSpreadsheetZeroDownload = renderSpreadsheetZeroDownload;
window.switchActiveSheet = switchActiveSheet;
window.displaySheet = displaySheet;
window.openCurrentInTypora = openCurrentInTypora;
window.copyKnowledgeContent = copyKnowledgeContent;
window.printKnowledgeContent = printKnowledgeContent;
window.setKbLayoutRatio = setKbLayoutRatio;
window.toggleKbFullPreview = toggleKbFullPreview;
window.toggleAtlasSection = toggleAtlasSection;
window.loadFeishuWikiNodes = loadFeishuWikiNodes;
window.syncLocalReportToFeishu = syncLocalReportToFeishu;

window.destroyKnowledgeTab = function() {
    try { if (researchPollInterval) { clearInterval(researchPollInterval); researchPollInterval = null; } } catch(e) {}
};
