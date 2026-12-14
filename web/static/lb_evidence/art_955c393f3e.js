/* 外贸成长中心：阶段门禁、任务证据、行动反馈。 */
(function () {
  let FT_STATE = null;
  let FT_SELECTED_STAGE = '';
  const FT_FLOW_META = {
    selection: ['01 · 选品建档', '确定四品类买家、市场、卖点、供应商、MOQ、认证与成本底线。', '验收：品类资料完整可生产内容'],
    content: ['02 · 内容制作（已停）', 'FB / TikTok 视频线已停，外贸只按钱考核；需要时只给领英做技术图文。', '验收：不再考核内容产量'],
    distribution: ['03 · 领英获客', '社媒只留领英：找液冷 CDU / 集成商 / 采购决策人；WhatsApp 只承接授权询盘。', '验收：能推进到报价的对象才算数'],
    leads: ['04 · 商机提取', '从群帖、评论、私信和表单提取客户、规格、数量、地区与来源证据。', '验收：线索完成去重、分级并进入CRM'],
    followup: ['05 · 私信跟进', '统一管理领英、WhatsApp 和邮件，生成安全回复草稿与SLA。', '验收：每条消息有负责人和下一动作'],
    deal: ['06 · 报价成交', '确认需求、成本、MOQ、贸易术语、报价、样品、谈判和付款条件。', '验收：报价及客户反馈可追踪'],
    delivery: ['07 · 订单交付', '核验收款，跟踪生产、质检、单证、物流、签收与复购。', '验收：交付证据齐全且毛利可复盘'],
    review: ['08 · 经营复盘', '按品类、平台、内容和国家复盘曝光、询盘、报价、成交与毛利。', '验收：形成下一周期保留与淘汰决策'],
    history: ['外贸经营 · 完整运行历史', '全量获客、建档与社媒推进 5 列全息执行台账。', '验收：真实凭证原位查阅，对标 5 列高保真规范']
  };

  function ftEl(id) {
    return document.getElementById(id);
  }
  function ftSet(id, text) {
    const el = ftEl(id);
    if (el) el.textContent = text;
    return el;
  }
  function ftHtml(id, html) {
    const el = ftEl(id);
    safeSetHTML(el, html);
    return el;
  }

  function ftSwitchFlow(flow) {
    if (!FT_FLOW_META[flow]) flow = 'selection';
    // 仅操作本页签容器内节点，避免页签未挂载时空指针
    const root = document.querySelector('[data-foreign-trade-root]') || document;
    root.querySelectorAll('[data-ft-flow]').forEach(btn => btn.classList.toggle('active', btn.dataset.ftFlow === flow));
    root.querySelectorAll('[data-ft-view]').forEach(view => {
      const match = view.dataset.ftView === flow;
      view.classList.toggle('active', match);
      view.style.display = match ? 'block' : 'none';
    });
    const meta = FT_FLOW_META[flow];
    ftSet('ftPhaseTitle', meta[0]);
    ftSet('ftPhaseDesc', meta[1]);
    ftSet('ftPhaseGate', meta[2]);
    if (flow === 'history' && typeof window.initForeignTradeHistoryTab === 'function') {
      window.initForeignTradeHistoryTab();
    }
    if (flow === 'distribution') {
      ftLoadSocialPatrolNative();
    }
    if (flow === 'deal') {
      ftDealCalcRun();
    }
    if (flow === 'selection') {
      ftLoadProfitNative();
    }
    try { localStorage.setItem('ft-flow-stage', flow); } catch (_) {}
  }
  window.ftSwitchFlow = ftSwitchFlow;

  function ftFlowFromActiveSubtab() {
    const btn = document.querySelector('#foreign-trade-growth .workflow-sub-tab-btn.active');
    const id = btn?.getAttribute('data-subtab') || '';
    const map = {
      'ft-selection': 'selection', 'ft-content': 'content', 'ft-distribution': 'distribution',
      'ft-leads': 'leads', 'ft-followup': 'followup', 'ft-deal': 'deal',
      'ft-delivery': 'delivery', 'ft-review': 'review',
    };
    return map[id] || '';
  }

  window.FT_GLOBAL_PRODUCT = 'uqd';

  function ftSetGlobalProduct(productKey) {
    if (!productKey) return;
    window.FT_GLOBAL_PRODUCT = productKey;
    try { localStorage.setItem('ft-global-product', productKey); } catch (_) {}
    try { localStorage.setItem('ft-profit-product', productKey); } catch (_) {}

    document.querySelectorAll('[data-profit-product]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.profitProduct === productKey);
    });
    const link = document.getElementById('ftProfitOpen');
    if (link) link.href = `/foreign-trade/profit/${productKey}/`;

    ftLoadProfitNative(productKey);

    const contentProd = document.getElementById('ftContentProduct');
    if (contentProd && [...contentProd.options].some(o => o.value === productKey)) {
      contentProd.value = productKey;
    }
    const socialProd = document.getElementById('ftSocialProduct');
    if (socialProd && [...socialProd.options].some(o => o.value === productKey)) {
      socialProd.value = productKey;
    }
    const histProd = document.getElementById('ftSocialHistoryProduct');
    if (histProd && [...histProd.options].some(o => o.value === productKey)) {
      histProd.value = productKey;
      if (typeof ftOnSocialFilterChange === 'function') ftOnSocialFilterChange();
    }
    const crmProd = document.getElementById('ftCrmNewProduct');
    if (crmProd && [...crmProd.options].some(o => o.value === productKey)) {
      crmProd.value = productKey;
    }
    const dealProd = document.getElementById('ftDealProduct');
    if (dealProd && [...dealProd.options].some(o => o.value === productKey)) {
      dealProd.value = productKey;
      if (productKey === 'uqd') {
        if (ftEl('ftDealTargetUsd')) ftEl('ftDealTargetUsd').value = '23.00';
        if (ftEl('ftDealFactoryRmb')) ftEl('ftDealFactoryRmb').value = '70.00';
        if (ftEl('ftDealMiscRmb')) ftEl('ftDealMiscRmb').value = '12.00';
      } else if (productKey === 'cutting_disc') {
        if (ftEl('ftDealTargetUsd')) ftEl('ftDealTargetUsd').value = '0.35';
        if (ftEl('ftDealFactoryRmb')) ftEl('ftDealFactoryRmb').value = '1.05';
        if (ftEl('ftDealMiscRmb')) ftEl('ftDealMiscRmb').value = '0.15';
      }
      ftDealCalcRun();
    }
  }

  function ftInitFlowTabs() {
    document.querySelectorAll('[data-ft-flow]').forEach(btn => btn.addEventListener('click', () => ftSwitchFlow(btn.dataset.ftFlow)));
    const fromSub = ftFlowFromActiveSubtab();
    let saved = fromSub || 'selection';
    if (!fromSub) {
      try { saved = localStorage.getItem('ft-flow-stage') || 'selection'; } catch (_) {}
    }
    ftSwitchFlow(saved);
    document.querySelectorAll('[data-profit-product]').forEach(btn => btn.addEventListener('click', () => {
      const key = btn.dataset.profitProduct;
      ftSetGlobalProduct(key);
    }));
    let product = 'uqd';
    try { product = localStorage.getItem('ft-global-product') || localStorage.getItem('ft-profit-product') || 'uqd'; } catch (_) {}
    ftSetGlobalProduct(product);
  }

  const FT_PROFIT_KIND = {
    factory_markup: { id: 'factory', title: '厂价 × 系数（可核算）', hint: '采购来自厂家书面档；FOB=含税价×1.50–1.55，含报关港杂，不是客户成交价' },
    target: { id: 'target', title: '目标 FOB（推算，未成交）', hint: '采购多为1688标价；FOB是希望卖价，有人下单前不能当拍板毛利' },
    reference: { id: 'ref', title: '仅参考（不对客报价）', hint: '零售天花板或对比行，不进入对外报价' }
  };

  function ftRowKind(x) {
    if (x.fob_kind) return x.fob_kind;
    if (/蓝科|含税套价|推荐FOB/.test(x.evidence || '')) return 'factory_markup';
    if (/零售|非B2B|天花板/.test(x.evidence || '') || x.verified === false) return 'reference';
    return 'target';
  }

  function ftMetrics(x) {
    const purchase = Number(x.purchase_yuan || 0), sale = Number(x.sale_price_usd || 0), fx = Number(x.fx_rate || 0);
    const can = purchase > 0 && sale > 0 && fx > 0;
    const rev = sale * fx;
    const cost = ['purchase_yuan', 'packaging_yuan', 'logistics_yuan', 'tax_yuan', 'channel_fee_yuan', 'other_cost_yuan'].reduce((s, k) => s + Number(x[k] || 0), 0);
    return { can, rev, profit: can ? rev - cost : NaN, margin: can && rev ? (rev - cost) / rev * 100 : NaN };
  }

  function ftFormatMoney(v) {
    return Number.isFinite(v) ? v.toFixed(2) : '—';
  }

  async function ftLoadProfitNative(productKey) {
    const container = document.getElementById('ftProfitNative');
    if (!container) return;
    const key = productKey || window.FT_GLOBAL_PRODUCT || 'uqd';
    try {
      const res = await fetch(`/api/foreign-trade/profit/${encodeURIComponent(key)}`, { cache: 'no-store' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const d = await res.json();

      const v = d.verdict;
      let verdictHtml = '';
      if (v && v.call) {
        const cls = v.call === '做' ? 'do' : (v.call === '缓' ? 'wait' : 'down');
        const pts = (v.points || []).map(x => '<li>' + escapeHtml(x) + '</li>').join('');
        verdictHtml = `<div class="ft-pn-verdict ${cls}">
          <span class="call">${escapeHtml(v.call)}</span>
          <h4 style="display:inline;margin:0 0 0 4px;font-size:15px;color:#f8fafc">${escapeHtml(v.rank || '')}</h4>
          <p style="margin:6px 0 0;font-size:12px;color:#cbd5e1;line-height:1.5">${escapeHtml(v.one_liner || d.decision_status || '')}</p>
          ${pts ? '<ul style="margin:6px 0 0;padding-left:18px;font-size:11px;color:#94a3b8;line-height:1.5">' + pts + '</ul>' : ''}
          ${v.next ? '<div style="margin-top:8px;font-size:11px;font-weight:700;color:#38bdf8">下一步：' + escapeHtml(v.next) + '</div>' : ''}
        </div>`;
      } else if (d.decision_status) {
        verdictHtml = `<div class="ft-pn-verdict wait">
          <span class="call">结论</span>
          <p style="margin:4px 0 0;font-size:12px;color:#cbd5e1">${escapeHtml(d.decision_status)}</p>
        </div>`;
      }

      const groups = { factory_markup: [], target: [], reference: [] };
      (d.rows || []).forEach(x => (groups[ftRowKind(x)] || groups.target).push(x));

      const sum = (kind) => {
        let rev = 0, profit = 0, n = 0;
        groups[kind].forEach(x => { const m = ftMetrics(x); if (m.can) { rev += m.rev; profit += m.profit; n++; } });
        return { n, rev, profit, margin: rev ? profit / rev * 100 : NaN };
      };
      const a = sum('factory_markup'), b = sum('target');

      const kpisHtml = `
        <div class="ft-pn-kpis">
          <div class="ft-pn-kpi"><b style="color:${a.margin >= 18 ? '#4ade80' : '#f87171'}">${a.n ? '厂价×系数 ' + ftFormatMoney(a.margin) + '%' : '厂价×系数 —'}</b><span>可核算毛利率 (含税×1.50–1.55)</span></div>
          <div class="ft-pn-kpi"><b style="color:#38bdf8">${a.n ? '¥' + ftFormatMoney(a.profit) : '—'}</b><span>厂价口径单套毛利额</span></div>
          <div class="ft-pn-kpi"><b style="color:${b.margin >= 18 ? '#fbbf24' : '#f87171'}">${b.n ? '目标FOB ' + ftFormatMoney(b.margin) + '%' : '目标FOB —'}</b><span>未成交推算毛利率 (1688标价)</span></div>
          <div class="ft-pn-kpi"><b style="color:#94a3b8">${b.n ? '¥' + ftFormatMoney(b.profit) : '—'}</b><span>目标口径单套毛利额</span></div>
        </div>`;

      const renderTable = (list) => {
        if (!list.length) return '<div style="color:#718096;font-size:11px;padding:12px">本类别下暂无条目</div>';
        return `<table class="ft-pn-table"><thead><tr><th>SKU / 品名</th><th>采购¥</th><th>包装¥</th><th>物流¥</th><th>FOB$</th><th>汇率</th><th>收入¥</th><th>毛利¥</th><th>毛利率</th><th>凭证依据</th></tr></thead><tbody>${list.map(x => {
          const m = ftMetrics(x);
          return `<tr><td><b>${escapeHtml(x.sku || '')}</b><br><small style="color:#94a3b8">${escapeHtml(x.name || '')}</small></td><td>${ftFormatMoney(+x.purchase_yuan || 0)}</td><td>${ftFormatMoney(+(x.packaging_yuan || 0))}</td><td>${ftFormatMoney(+(x.logistics_yuan || 0))}</td><td>${ftFormatMoney(+x.sale_price_usd || 0)}</td><td>${ftFormatMoney(+x.fx_rate || 0)}</td><td>${m.can ? ftFormatMoney(m.rev) : '—'}</td><td>${m.can ? ftFormatMoney(m.profit) : '—'}</td><td style="font-weight:700;color:${m.can ? (m.margin >= 18 ? '#4ade80' : '#f87171') : '#94a3b8'}">${m.can ? ftFormatMoney(m.margin) + '%' : '—'}</td><td style="font-size:10px;color:#94a3b8;max-width:260px;word-break:break-all">${escapeHtml(x.evidence || '')}</td></tr>`;
        }).join('')}</tbody></table>`;
      };

      const blocksHtml = ['factory_markup', 'target', 'reference'].map(kind => {
        const meta = FT_PROFIT_KIND[kind];
        if (!groups[kind].length) return '';
        return `<div class="ft-pn-group" style="margin-top:10px;background:rgba(15,23,42,.6);border:1px solid rgba(148,163,184,.15);border-radius:10px;overflow:hidden">
          <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 12px;background:rgba(30,41,59,.7);border-bottom:1px solid rgba(148,163,184,.15)">
            <strong style="font-size:12px;color:#f8fafc">${escapeHtml(meta.title)}</strong>
            <span style="font-size:10px;color:#94a3b8">${escapeHtml(meta.hint)}</span>
          </div>
          ${renderTable(groups[kind])}
        </div>`;
      }).join('');

      const bands = d.price_bands || [];
      let bandsHtml = '';
      if (bands.length) {
        bandsHtml = `<div style="margin-top:12px;background:rgba(15,23,42,.6);border:1px solid rgba(148,163,184,.15);border-radius:10px;overflow:hidden">
          <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 12px;background:rgba(30,41,59,.7);border-bottom:1px solid rgba(148,163,184,.15)">
            <strong style="font-size:12px;color:#f8fafc">价格带 · 最低 / 最高 / 均价</strong>
            <span style="font-size:10px;color:#94a3b8">厂家 · 1688 · 阿里国际站 · 速卖通 · MIC · DHgate · Amazon (未核验标明，无同规格标黄)</span>
          </div>
          <table class="ft-pn-table"><thead><tr><th>渠道</th><th>单位</th><th>最低</th><th>最高</th><th>均价</th><th>核验状态</th><th>日期 / 来源</th></tr></thead><tbody>${bands.map(b => {
            const priced = b.verified === true && b.low != null && b.high != null;
            const emptyOk = b.verified === true || b.band_status === 'no_comparable';
            const blocked = b.band_status === 'blocked';
            const mid = b.avg == null ? '—' : ftFormatMoney(+b.avg);
            const label = priced ? '已核验' : (emptyOk ? '已核验·无同规格' : (blocked ? '待登录' : '未核验'));
            const color = priced ? '#4ade80' : (emptyOk || blocked ? '#fbbf24' : '#f87171');
            return `<tr><td><b>${escapeHtml(b.channel || '')}</b><br><small style="color:#94a3b8">${escapeHtml(b.note || '')}</small></td><td>${escapeHtml(b.unit || '')}</td><td>${b.low == null ? '—' : ftFormatMoney(+b.low)}</td><td>${b.high == null ? '—' : ftFormatMoney(+b.high)}</td><td>${mid}</td><td style="font-weight:700;color:${color}">${label}</td><td style="font-size:10px;color:#94a3b8">${escapeHtml([b.as_of, b.source].filter(Boolean).join(' · '))}</td></tr>`;
          }).join('')}</tbody></table>
        </div>`;
      }

      const notesHtml = (d.notes || []).length ? `<div style="margin-top:10px;font-size:11px;color:#94a3b8;line-height:1.5">📌 ${(d.notes || []).map(x => escapeHtml(x)).join(' · ')}</div>` : '';

      safeSetHTML(container, `
        <div class="ft-pn-hero">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
            <h4 style="margin:0;font-size:15px;color:#f8fafc">📊 ${escapeHtml(d.product_name || key.toUpperCase())} 真实利润核算台账</h4>
            <span style="font-size:10px;padding:3px 8px;border-radius:999px;background:rgba(56,189,248,.15);color:#38bdf8;border:1px solid rgba(56,189,248,.3)">更新：${escapeHtml(d.updated_at || '未更新')} · ${escapeHtml(d.source_label || '')}</span>
          </div>
          <p style="margin:6px 0 0;font-size:11px;color:#94a3b8;line-height:1.45">收入¥ = FOB$ × 汇率(7.23)。成本¥ = 采购 + 包装 + 物流 + 杂费。毛利 = 收入 − 成本。厂价×系数与目标FOB严格分开统计，零虚构。</p>
        </div>
        ${verdictHtml}
        ${kpisHtml}
        ${blocksHtml}
        ${bandsHtml}
        ${notesHtml}
        <div style="margin-top:12px;padding:8px 12px;border-radius:8px;background:rgba(251,191,36,.08);border:1px solid rgba(251,191,36,.3);color:#fde68a;font-size:11px">
          🛡️ <b>报价红线铁律</b>：绿灯「厂价×系数」采购有厂家档可直接核算；黄灯「目标FOB」多为1688标价或推算，必须核算实单毛利率 ≥ 18% 并经过工厂书面核价后，方可对外出具 PI / 形式发票。
        </div>
      `);
    } catch (e) {
      safeSetHTML(container, `<div style="color:#f87171;padding:18px;font-size:12px;text-align:center">利润数据读取失败：${escapeHtml(e.message || String(e))}</div>`);
    }
  }

  function ftReloadProfitCurrent() {
    ftLoadProfitNative(window.FT_GLOBAL_PRODUCT || 'uqd');
  }

  const FT_PLAT_META = {
    facebook: ['📘', 'Facebook 主页与社群'],
    linkedin: ['💼', 'LinkedIn 企业号与决策人'],
    x: ['🐦', 'X (@YulinghuiUQD)'],
    tiktok: ['🎵', 'TikTok 企业矩阵']
  };
  const FT_GRADE_LABEL = { hot: '高意向', industry: '行业线索', junk: '垃圾/营销', neutral: '一般互动', noise: '噪音' };

  async function ftLoadSocialPatrolNative() {
    const container = document.getElementById('ftSocialPatrolNative');
    if (!container) return;
    try {
      const res = await fetch('/api/foreign-trade/social-patrol/report', { cache: 'no-store' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const d = await res.json();

      let histCountText = '';
      try {
        const hr = await (await fetch('/api/foreign-trade/social-patrol/history', { cache: 'no-store' })).json();
        if (hr.files && hr.files.length) {
          histCountText = `历史报告 ${hr.files.length} 份，最早 ${hr.files[hr.files.length - 1].stamp}`;
        }
      } catch (_) {}

      const t = d.totals || {};
      const newHot = t.new_hot ?? 0;
      const newInd = t.new_industry ?? 0;
      const sessBad = t.platforms_session_bad ?? 0;

      let totalItems = 0;
      const platCardsHtml = Object.keys(FT_PLAT_META).map(name => {
        const pl = (d.platforms || {})[name];
        const [icon, label] = FT_PLAT_META[name];
        if (!pl) {
          return `<div class="ft-pr-plat">
            <div class="ft-pr-plat-h"><span class="ft-pr-dot dead"></span><span class="nm">${icon} ${escapeHtml(label)}</span></div>
            <div class="empty" style="padding:14px;color:#64748b;font-size:11px">本轮无数据（脚本未分配该平台）</div>
          </div>`;
        }
        if (!pl.session_valid) {
          return `<div class="ft-pr-plat dead">
            <div class="ft-pr-plat-h">
              <span class="ft-pr-dot dead"></span><span class="nm">${icon} ${escapeHtml(label)}</span>
              <span style="margin-left:auto;font-size:10px;font-weight:700;color:#f87171;padding:2px 6px;border-radius:4px;border:1px solid rgba(248,113,113,.4)">🔴 会话失效</span>
            </div>
            <div class="ft-pr-plat-b">
              <div style="background:rgba(239,68,68,.1);border:1px solid rgba(239,68,68,.3);color:#fca5a5;padding:8px;border-radius:8px;font-size:11px">
                原因：${escapeHtml(pl.error || '未授权或Cookie过期')}。只读动作已自动熔断保护——请在安全浏览器中重新提取 storageState。
              </div>
            </div>
          </div>`;
        }
        totalItems += (pl.items || []).length;
        const checks = Object.entries(pl.checks || {}).map(([k, v]) => `<span class="ft-pr-chip">${escapeHtml(k)}: <b>${escapeHtml(String(v))}</b></span>`).join('');
        const groups = { hot: [], industry: [], junk: [], neutral: [], noise: [] };
        (pl.items || []).forEach(it => (groups[it.grade] || groups.neutral).push(it));

        const renderItems = (list) => list.map(it => {
          const isHotOrInd = it.grade === 'hot' || it.grade === 'industry';
          const itJson = JSON.stringify(it).replace(/"/g, '&quot;');
          return `<div class="ft-pr-item ${it.is_new ? 'new' : ''}">
            <span class="ft-pr-tag ${it.grade}">${escapeHtml(FT_GRADE_LABEL[it.grade] || it.grade)}</span>
            <div class="body">
              ${it.who ? `<span class="who">${escapeHtml(it.who)}</span>` : ''}
              <div class="tx">${escapeHtml(it.text || '')}</div>
              ${isHotOrInd ? `<div style="margin-top:4px"><button class="ft-btn" style="font-size:10px;padding:2px 8px;background:#0284c7" onclick='ftHandoffLeadToCrm("${name}", ${itJson})'>➕ 一键转入CRM</button></div>` : ''}
            </div>
          </div>`;
        }).join('');

        const shots = (pl.screenshots || []).map(s => {
          const bn = s.split('/').pop();
          return `<a href="/ft-patrol-shot/${encodeURIComponent(bn)}" target="_blank" style="font-size:10px;color:#38bdf8;text-decoration:none;border:1px solid rgba(56,189,248,.3);padding:2px 6px;border-radius:4px">📷 ${escapeHtml(bn.split('_').slice(2).join('_').replace('.png', ''))}</a>`;
        }).join('');

        return `<div class="ft-pr-plat">
          <div class="ft-pr-plat-h">
            <span class="ft-pr-dot ok"></span>
            <span class="nm">${icon} ${escapeHtml(label)}</span>
            <span class="id" style="margin-left:auto;font-size:11px;color:#94a3b8">${escapeHtml(pl.identity || '')}</span>
          </div>
          <div class="ft-pr-plat-b">
            <div class="ft-pr-checks">${checks}</div>
            ${groups.hot.length ? `<div style="margin-bottom:8px">${renderItems(groups.hot)}</div>` : ''}
            ${groups.industry.length ? `<details style="margin-bottom:6px" ${groups.hot.length ? '' : 'open'}><summary style="cursor:pointer;font-size:11px;color:#38bdf8">🏭 行业线索 ${groups.industry.length} 条（NEW ${groups.industry.filter(x => x.is_new).length}）</summary><div style="margin-top:6px">${renderItems(groups.industry)}</div></details>` : ''}
            ${groups.junk.length ? `<details style="margin-bottom:6px"><summary style="cursor:pointer;font-size:11px;color:#64748b">🚫 垃圾/营销 ${groups.junk.length} 条（只标不删）</summary><div style="margin-top:6px">${renderItems(groups.junk)}</div></details>` : ''}
            ${groups.neutral.length ? `<details><summary style="cursor:pointer;font-size:11px;color:#64748b">一般互动 ${groups.neutral.length} 条</summary><div style="margin-top:6px">${renderItems(groups.neutral)}</div></details>` : ''}
            ${!pl.items || !pl.items.length ? '<div style="color:#64748b;font-size:11px;padding:8px 0;text-align:center">零互动 / 零待处理 ✅</div>' : ''}
          </div>
          ${shots ? `<div style="display:flex;gap:6px;flex-wrap:wrap;padding:0 12px 10px">${shots}</div>` : ''}
        </div>`;
      }).join('');

      safeSetHTML(container, `
        <div class="ft-pr-topbar">
          <div>
            <span class="ft-pr-badge">🕐 末次巡检：${escapeHtml((d.generated_at || '?').replace('T', ' ').slice(0, 16))} (UTC+8)</span>
            <span class="ft-pr-badge">⏰ 每日 08:30 自动巡检 · launchd</span>
          </div>
          <span style="font-size:10px;color:#94a3b8">${escapeHtml(histCountText)}</span>
        </div>
        <div class="ft-pr-kpis">
          <div class="ft-pr-kpi hot"><b>${newHot}</b><span>新增高意向（询价/私信）</span></div>
          <div class="ft-pr-kpi ind"><b>${newInd}</b><span>新增行业线索（液冷/数据中心圈）</span></div>
          <div class="ft-pr-kpi"><b>${totalItems}</b><span>本轮抓取互动总条数</span></div>
          <div class="ft-pr-kpi bad"><b>${sessBad}</b><span>登录态失效平台（需重登）</span></div>
        </div>
        <div class="ft-pr-grid">${platCardsHtml}</div>
        <div style="margin-top:10px;font-size:10.5px;color:#64748b;display:flex;justify-content:space-between">
          <span>证据：每条线索附平台原文与截图存档。高意向/会话失效自动写台账 + 桌面通知。</span>
        </div>
      `);
    } catch (e) {
      safeSetHTML(container, `<div style="color:#f87171;padding:16px;font-size:12px;text-align:center">报告读取失败：${escapeHtml(e.message || String(e))}</div>`);
    }
  }

  function ftHandoffLeadToCrm(platform, item) {
    if (!item) return;
    ftSwitchFlow('leads');
    const drawer = document.getElementById('ftCrmNewDetails');
    if (drawer) drawer.open = true;

    const companyEl = document.getElementById('ftCrmNewCompany');
    const contactEl = document.getElementById('ftCrmNewContact');
    const channelEl = document.getElementById('ftCrmNewChannel');
    const productEl = document.getElementById('ftCrmNewProduct');
    const stageEl = document.getElementById('ftCrmNewStage');
    const typeEl = document.getElementById('ftCrmNewType');
    const matchEl = document.getElementById('ftCrmNewMatch');
    const nextEl = document.getElementById('ftCrmNewNext');

    const who = item.who || '';
    const text = item.text || '';
    if (companyEl) companyEl.value = who || (text ? text.slice(0, 32) : '社媒线索客户');
    if (contactEl) contactEl.value = who;
    if (channelEl) {
      const p = (platform || '').toLowerCase();
      if ([...channelEl.options].some(o => o.value === p)) channelEl.value = p;
    }
    if (productEl && window.FT_GLOBAL_PRODUCT) {
      productEl.value = window.FT_GLOBAL_PRODUCT;
    }
    if (stageEl) stageEl.value = item.grade === 'hot' ? '需求确认' : '潜在客户';
    if (typeEl) typeEl.value = '买家';
    if (matchEl) matchEl.value = 'A-精准同类';
    if (nextEl) nextEl.value = `[${(platform || '').toUpperCase()}巡检线索] ${text}`;

    companyEl?.focus();
    showToast(`已提取 ${who || '客户'} 线索并带入 CRM 新建客户表单`, 'success');
  }

  function ftDealCalcRun() {
    const targetUsdEl = document.getElementById('ftDealTargetUsd');
    const qtyEl = document.getElementById('ftDealQuantity');
    const factoryRmbEl = document.getElementById('ftDealFactoryRmb');
    const miscRmbEl = document.getElementById('ftDealMiscRmb');

    const resultBox = document.getElementById('ftDealCalcResult');
    const marginEl = document.getElementById('ftDealCalcMargin');
    const statusEl = document.getElementById('ftDealCalcStatus');
    const summaryEl = document.getElementById('ftDealCalcSummary');

    if (!targetUsdEl || !qtyEl || !factoryRmbEl || !resultBox) return;

    const targetUsd = Number(targetUsdEl.value) || 0;
    const qty = Number(qtyEl.value) || 0;
    const factoryRmb = Number(factoryRmbEl.value) || 0;
    const miscRmb = Number(miscRmbEl?.value) || 0;
    const fx = 6.79; // 与 UQD 报价模板、服务端复核一致
    if (factoryRmb <= 0) {
      resultBox.className = 'ft-deal-calc-result fail';
      if (marginEl) { marginEl.textContent = '—'; marginEl.style.color = '#fbbf24'; }
      if (statusEl) { statusEl.style.color = '#fcd34d'; statusEl.textContent = '⏳ 先填已核验的工厂采购价，才能算毛利'; }
      if (summaryEl) summaryEl.textContent = '没有真实采购价，不出报价。';
      return;
    }

    const totalRevUsd = targetUsd * qty;
    const totalRevRmb = totalRevUsd * fx;
    const totalCostRmb = (factoryRmb + miscRmb) * qty;
    const grossProfitRmb = totalRevRmb - totalCostRmb;
    const marginPct = totalRevRmb > 0 ? (grossProfitRmb / totalRevRmb) * 100 : 0;

    if (marginEl) marginEl.textContent = `${marginPct.toFixed(1)}%`;

    if (marginPct >= 18.0) {
      resultBox.className = 'ft-deal-calc-result pass';
      if (marginEl) marginEl.style.color = '#4ade80';
      if (statusEl) {
        statusEl.style.color = '#86efac';
        statusEl.textContent = '✅ 报价合规（高于18%红线，允许出单）';
      }
    } else if (marginPct > 0) {
      resultBox.className = 'ft-deal-calc-result fail';
      if (marginEl) marginEl.style.color = '#f87171';
      if (statusEl) {
        statusEl.style.color = '#fca5a5';
        statusEl.textContent = '❌ 报价违规！毛利率低于18%红线，严禁对客报价！';
      }
    } else {
      resultBox.className = 'ft-deal-calc-result fail';
      if (marginEl) marginEl.style.color = '#ef4444';
      if (statusEl) {
        statusEl.style.color = '#f87171';
        statusEl.textContent = '🚨 严重亏损！综合毛利为负，严禁出单！';
      }
    }

    if (summaryEl) {
      summaryEl.innerHTML = `订单总额: $${totalRevUsd.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} (¥${totalRevRmb.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })})<br>总成本: ¥${totalCostRmb.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} · 毛利: ¥${grossProfitRmb.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
  }

  // ---------- 报价闭环（草稿 → 辉哥自己发 → 登记已发） ----------
  const FT_UQD_LADDER = { UQD02: [76, 65, 59, 53], UQD04: [89, 75, 68, 62], UQD06: [163, 138, 124, 113], UQD08: [213, 180, 162, 131] };
  const FT_UQD_TIERS = [1000, 5000, 10000, 50000];
  const ftEscQ = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  function ftQuoteFillLadder() {
    const model = ftEl('ftQuoteModel')?.value || 'UQD08';
    const qty = Number(ftEl('ftDealQuantity')?.value) || 0;
    let idx = -1;
    FT_UQD_TIERS.forEach((t, i) => { if (qty >= t) idx = i; });
    if (idx < 0) { idx = 0; if (ftEl('ftDealQuantity')) ftEl('ftDealQuantity').value = FT_UQD_TIERS[0]; }
    if (ftEl('ftDealTargetUsd')) ftEl('ftDealTargetUsd').value = FT_UQD_LADDER[model][idx];
    ftDealCalcRun();
  }

  function ftQuoteMsg(html, ok) {
    const el = ftEl('ftQuoteMsg');
    if (el) { el.style.color = ok ? '#86efac' : '#fca5a5'; el.innerHTML = html; }
  }

  async function ftQuoteDraft() {
    const body = {
      product: ftEl('ftDealProduct')?.value || 'uqd',
      incoterms: ftEl('ftDealIncoterms')?.value || 'FOB',
      model: ftEl('ftQuoteModel')?.value || '',
      buyer: (ftEl('ftQuoteBuyer')?.value || '').trim(),
      quantity: Number(ftEl('ftDealQuantity')?.value) || 0,
      unit_usd: Number(ftEl('ftDealTargetUsd')?.value) || 0,
      factory_rmb: Number(ftEl('ftDealFactoryRmb')?.value) || 0,
      misc_rmb: Number(ftEl('ftDealMiscRmb')?.value) || 0,
    };
    ftQuoteMsg('正在生成草稿…', true);
    try {
      const res = await api('foreign_trade_quote_draft', body);
      if (!res?.success) { ftQuoteMsg('❌ ' + ftEscQ(res?.error || '生成失败'), false); return; }
      if (ftEl('ftQuoteFile')) ftEl('ftQuoteFile').value = res.file;
      const warn = (res.warnings || []).map(w => `<br>⚠️ ${ftEscQ(w)}`).join('');
      ftQuoteMsg(`✅ 草稿已生成：<b>${ftEscQ(res.quote_no)}</b> · ${ftEscQ(res.model)} × ${res.quantity} 套 · USD ${Number(res.total_usd).toLocaleString('en-US')} · 毛利 ${res.margin_pct}%（汇率 ${res.fx}）<br><span style="color:#94a3b8">${ftEscQ(res.file)}</span>${warn}<br>${ftEscQ(res.note)}`, true);
    } catch (e) { ftQuoteMsg('❌ ' + ftEscQ(e.message || e), false); }
  }

  async function ftQuoteMarkSent() {
    const file = (ftEl('ftQuoteFile')?.value || '').trim();
    const channel = ftEl('ftQuoteChannel')?.value || '';
    const buyer = (ftEl('ftQuoteBuyer')?.value || '').trim();
    if (!file) { ftQuoteMsg('❌ 先生成报价单，或填入报价单文件路径', false); return; }
    if (!window.confirm(`确认这份报价单已经由你亲自经「${channel}」发给「${buyer || '文件名里的买家'}」？\n登记后计入“报价发出”1 个，不能重复登记。`)) return;
    try {
      const res = await api('foreign_trade_quote_mark_sent', { quote_file: file, channel, buyer, unit_usd: Number(ftEl('ftDealTargetUsd')?.value) || 0 });
      if (!res?.success) { ftQuoteMsg('❌ ' + ftEscQ(res?.error || '登记失败'), false); return; }
      ftQuoteMsg(`✅ 已写入 Jack 台账：${ftEscQ(res.record?.subject || '')}<br>${ftEscQ(res.next || '')}`, true);
      if (typeof ftLoadMoneyBoard === 'function') ftLoadMoneyBoard();
    } catch (e) { ftQuoteMsg('❌ ' + ftEscQ(e.message || e), false); }
  }

  // ---------- 四个数字 + 止损线 ----------
  async function ftLoadMoneyBoard() {
    const grid = ftEl('ftMoneyNumbers');
    const stop = ftEl('ftStopLine');
    if (!grid) return;
    try {
      const res = await api('foreign_trade_money_board');
      if (!res?.success) throw new Error(res?.error || '读取失败');
      const fmt = (v, unit) => unit === '元' ? '¥' + Number(v || 0).toLocaleString('zh-CN') : String(Number(v || 0));
      grid.innerHTML = (res.metrics || []).map(m =>
        `<div class="ft-live" title="累计口径：${ftEscQ(m.key)}"><b>${fmt(m.week, m.unit)}</b><span>${ftEscQ(m.name)} · 本周</span><span style="font-size:11px;opacity:.75">累计 ${fmt(m.total, m.unit)}</span></div>`
      ).join('');
      const s = res.stop_line || {};
      if (stop) {
        const ok = s.met;
        stop.style.borderColor = ok ? 'rgba(74,222,128,.5)' : (s.days_left <= 14 ? 'rgba(248,113,113,.6)' : 'rgba(251,191,36,.45)');
        stop.style.background = ok ? 'rgba(74,222,128,.08)' : (s.days_left <= 14 ? 'rgba(248,113,113,.08)' : 'rgba(251,191,36,.08)');
        stop.innerHTML = `⏳ <b>止损线还剩 ${s.days_left} 天</b>（${ftEscQ(s.deadline)}）　`
          + `${ftEscQ(s.key_buyer)} PO：<b>${s.key_buyer_po ? '已下' : '未下'}</b>（买家库阶段：${ftEscQ(s.key_buyer_stage || '未找到')}）　`
          + `${ftEscQ(s.new_quotes_since)} 起新增报价：<b>${Number(s.new_quotes || 0)} / ${s.new_quotes_target}</b>　`
          + (ok ? '<b style="color:#16a34a">✅ 已过线</b>' : '<b style="color:#dc2626">未过线</b>')
          + `<br><span style="opacity:.7">${ftEscQ(s.rule)}</span>`;
      }
    } catch (e) {
      grid.innerHTML = `<div style="color:#dc2626;font-size:12px">四个数字读取失败：${ftEscQ(e.message || e)}</div>`;
    }
  }

  async function ftLoadOperationsDashboard() {
    try {
      const res = await api('foreign_trade_operations_dashboard');
      if (!res?.success) throw new Error(res?.error || '读取外贸经营台账失败');
      if (!ftEl('ftSafetyState') && !ftEl('ftUqdValidation')) {
        console.warn('外贸管理 DOM 尚未挂载，跳过 dashboard 渲染');
        return;
      }
      const safety = res.safety || {};
      const card = ftEl('ftSafetyCard');
      if (card) card.classList.toggle('safe', !safety.paused);
      ftSet('ftSafetyState', safety.paused ? '🔒 开发信已停发（正确）' : '⚠ 邮件通道仍开放');
      const safetyReason = `${safety.reason || '未记录原因'} · 更新 ${safety.updated_at || '未知'}`;
      const safetyReasonEl = ftSet('ftSafetyReason', safetyReason);
      if (safetyReasonEl) safetyReasonEl.title = safetyReason;
      const critical = res.critical_action || (safety.paused
        ? '保持停发开发信；领英找决策人，WhatsApp承接授权询盘。'
        : '领英人工触达；WhatsApp只跟进已授权联系人。');
      const criticalEl = ftSet('ftCriticalAction', critical);
      if (criticalEl) criticalEl.title = critical;
      ftRenderNetworkGate(res.social_network || {});
      const k = res.kpi || {};
      const mailLabel = k.mail_paused === false ? '可发信' : '已停发';
      const values = [
        k.buyers_total ?? k.prospects ?? 0,
        k.a_match ?? k.qualified ?? 0,
        k.contacted ?? 0,
        `${k.capability_progress ?? k.journey_progress ?? 0}%`,
        `${k.commercial_progress ?? 0}%`,
        `${k.deal_progress ?? 0}%`,
      ];
      document.querySelectorAll('#ftLiveKpis .ft-live b').forEach((el, i) => { el.textContent = values[i] ?? 0; });
      const firstLabel = document.querySelector('#ftLiveKpis .ft-live span');
      if (firstLabel) firstLabel.textContent = (k.buyers_held ? `活跃买家 · 搁置${k.buyers_held}` : '活跃买家');
      // 优先展示 CRM 阶段漏斗；无则回落历史邮件机会漏斗
      const crmFunnel = res.crm_funnel || {};
      const crmLabels = ['潜在客户', '已联系', '已回复', '需求确认', '已报价'];
      if (Object.keys(crmFunnel).length) {
        ftHtml('ftFunnel', crmLabels.map(label => `<div class="ft-funnel-step"><b>${Number(crmFunnel[label] || 0)}</b><span>${label}</span></div>`).join(''));
      } else {
        const labels = { researched:'已研究', qualified:'已合格', approved:'已审批', contacted:'已触达', replied:'已回复', inquiry:'有效询盘', quoted:'已报价', sample:'样品', negotiation:'谈判', won:'成交' };
        ftHtml('ftFunnel', Object.entries(labels).map(([key, label]) => `<div class="ft-funnel-step"><b>${Number(res.funnel?.[key] || 0)}</b><span>${label}</span></div>`).join(''));
      }
      const cron = res.cron?.evening_inbox?.text && res.cron.evening_inbox.text !== '未产出' ? res.cron.evening_inbox : res.cron?.morning_inbox;
      ftSet('ftCronBrief', cron?.text || '未产出');
      ftSet('ftCronUpdated', `最新证据：${cron?.updated_at || '未产出'}`);
      ftHtml('ftSourceList', (res.sources || []).map(s => `<div class="ft-source"><code title="${escapeHtml(s.path || '')}">${escapeHtml(s.name || '')} · ${escapeHtml(s.path || '')}</code><b>${Number(s.records || 0)} 条</b></div>`).join(''));
      const uqd = res.uqd_validation || {};
      const actual = uqd.actual || {};
      const targets = uqd.targets || {};
      const metric = (key, label) => `<div class="ft-uqd-kpi"><b>${Number(actual[key] || 0)}/${Number(targets[key] || 0)}</b><span>${escapeHtml(label)}</span></div>`;
      ftHtml('ftUqdValidation', `<div class="ft-uqd-score">
        <div class="ft-eyebrow">UQD · 30 DAY VALIDATION</div>
        <div style="font-size:22px;font-weight:900;color:#f8fafc;margin:7px 0">${escapeHtml(uqd.mode || 'P0验证项目')}</div>
        <div style="font-size:12px;color:#a5f3fc;line-height:1.6">${escapeHtml(uqd.inventory_policy || '')}</div>
        <div class="ft-uqd-kpis">${metric('buyer_pool','精准买家')}${metric('conversations','有效沟通')}${metric('qualified_rfqs','合格RFQ')}${metric('sample_requests','样品申请')}</div>
        <div style="margin-top:12px;padding:9px;border-radius:9px;background:rgba(251,191,36,.1);color:#fde68a;font-size:11px">当前判断：${escapeHtml(uqd.decision || '继续验证')} · 未过全部门槛不得宣传“已市场验证”</div>
      </div><div class="ft-uqd-score">
        <div class="ft-eyebrow">HARD GATES · 硬门槛</div>
        ${(uqd.gates || []).map(g => `<div class="ft-uqd-gate ${g.done ? 'done' : ''}"><b>${g.done ? '✓' : '△'} ${escapeHtml(g.label || '')}</b>${escapeHtml(g.evidence || '')}</div>`).join('')}
        <div style="margin-top:10px;font-size:11px;color:#91a8bc;line-height:1.7">${(uqd.next_actions || []).map((x,i) => `${i + 1}. ${escapeHtml(x)}`).join('<br>')}</div>
      </div>`);
      const allMods = res.capability_modules || [];
      const flowLabel = {
        selection: '01 选品', content: '02 内容', distribution: '03 发布',
        leads: '04 商机', followup: '05 私信', deal: '06 成交', delivery: '07 交付', review: '08 复盘',
      };
      const flowToSub = {
        selection: 'ft-selection', content: 'ft-content', distribution: 'ft-distribution',
        leads: 'ft-leads', followup: 'ft-followup', deal: 'ft-deal',
        delivery: 'ft-delivery', review: 'ft-review',
      };
      function renderCapCard(mod, opts) {
        opts = opts || {};
        let btn = '';
        const goFlow = mod.flow || '';
        if (opts.preferTool && mod.target_tab) {
          btn = `<button class="ft-btn secondary" data-ft-cap="${escapeHtml(mod.id || '')}" onclick="switchTab('${escapeHtml(mod.target_tab)}')">${escapeHtml(mod.name)} · 打开工具</button>`;
        } else if (goFlow) {
          const label = flowLabel[goFlow] || goFlow;
          const subId = flowToSub[goFlow] || 'ft-selection';
          btn = `<button class="ft-btn secondary" data-ft-cap="${escapeHtml(mod.id || '')}" onclick="switchSubTab('foreign-trade-growth','${escapeHtml(subId)}')">进入 ${escapeHtml(label)}</button>`;
        } else if (mod.target_tab) {
          btn = `<button class="ft-btn secondary" data-ft-cap="${escapeHtml(mod.id || '')}" onclick="switchTab('${escapeHtml(mod.target_tab)}')">${escapeHtml(mod.name)} · 打开能力</button>`;
        } else {
          btn = `<button class="ft-btn secondary" data-ft-cap="${escapeHtml(mod.id || '')}" disabled style="opacity:.45;cursor:not-allowed">等待接入</button>`;
        }
        const area = mod.area || mod.flow || '';
        const areaTag = area ? `<span style="font-size:9px;color:#64748b;letter-spacing:.06em">${escapeHtml(flowLabel[area] || area)}</span>` : '';
        return `<article class="ft-cap" data-ft-cap-card="${escapeHtml(mod.id || '')}" data-ft-area="${escapeHtml(area)}">
          <div class="ft-cap-top"><span class="ft-cap-icon">${escapeHtml(mod.icon || '')}</span><span class="ft-cap-status ${escapeHtml(mod.status || '')}">${escapeHtml(mod.status_text || '')}</span></div>
          <h4>${escapeHtml(mod.name || '')}</h4>${areaTag}
          <p>${escapeHtml(mod.description || '')}</p>${btn}</article>`;
      }
      // 全局能力地图
      ftSet('ftCapabilityMapTitle', `执行能力总览（${allMods.length} 项）`);
      ftHtml('ftCapabilities', allMods.map(m => renderCapCard(m)).join('') || '<div style="color:#718096;font-size:12px">暂无能力模块</div>');
      // 02 内容制作：仅 area/flow = content
      const contentMods = allMods.filter(m => (m.area || m.flow) === 'content');
      ftSet('ftContentModTitle', `内容能力（${contentMods.length} 项）`);
      ftHtml('ftContentModules', contentMods.map(m => renderCapCard(m, { preferTool: true })).join('')
        || '<div style="color:#718096;font-size:12px">暂无内容能力模块</div>');
      // 03 发布：仅 distribution
      const distMods = allMods.filter(m => (m.area || m.flow) === 'distribution');
      ftHtml('ftDistModules', distMods.map(m => renderCapCard(m)).join('')
        || '<div style="color:#718096;font-size:12px">暂无发布能力模块</div>');
      const socialStatusRes = await fetch('/api/foreign-trade/social-accounts/status', {cache: 'no-store'}).then(r => r.json()).catch(() => null);
      const socialMap = (socialStatusRes && socialStatusRes.accounts) || {};

      // 实时显隐社媒失效全局警示条
      const expiredSocialList = Object.values(socialMap).filter(s => !s.ready && s.id !== 'whatsapp');
      const alertBar = document.getElementById('ftSocialSessionAlertBar');
      const alertText = document.getElementById('ftSocialSessionAlertText');
      const alertBtn = document.getElementById('ftSocialSessionAlertBtn');
      if (alertBar && alertText) {
        if (expiredSocialList.length > 0) {
          alertBar.style.display = 'flex';
          alertText.textContent = `检测到出海社媒会话失效：${expiredSocialList.map(s => s.name).join('、')} 需重新登录`;
          if (alertBtn) {
            const firstExpired = expiredSocialList[0].id;
            const firstName = expiredSocialList[0].name;
            alertBtn.textContent = `🚀 桌面唤起 ${firstName} 登录`;
            alertBtn.onclick = () => {
              if (window.launchSocialAccountLogin) {
                window.launchSocialAccountLogin(firstExpired);
              } else if (typeof showToast === 'function') {
                showToast('请在顶部状态弹窗唤起登录', 'info');
              }
            };
          }
        } else {
          alertBar.style.display = 'none';
        }
      }

      ftHtml('ftPlatforms', (res.platforms || []).filter(p => p.active !== false).map(platform => {
        const icons = { facebook: 'ⓕ', tiktok: '♪', linkedin: 'in', whatsapp: '◉', x: '𝕏' };
        const icon = icons[platform.id] || '●';
        const tone = platform.tone || 'hold';
        const sInfo = socialMap[platform.id];
        const isSessionOk = sInfo ? sInfo.ready : true;
        const badge = !isSessionOk ? '🔴 需登录' : (platform.badge || (platform.asset_ready ? '就绪' : '待补'));
        const loginBtn = !isSessionOk ? `<div style="margin-top:8px"><button type="button" class="ft-btn primary" style="font-size:11px;padding:4px 10px;background:#dc2626;border:none;border-radius:4px;color:#fff;cursor:pointer;font-weight:600;" onclick="if(window.launchSocialAccountLogin){window.launchSocialAccountLogin('${platform.id}')}else{alert('请在顶部状态弹窗唤起登录')}">🚀 桌面唤起登录</button></div>` : '';
        return `<article class="ft-plat ft-plat-${escapeHtml(tone)}" style="${!isSessionOk ? 'border:1px solid #ef4444;background:rgba(239,68,68,0.04);' : ''}">
          <div class="ft-plat-top"><span class="ft-plat-name">${icon} ${escapeHtml(platform.name)}</span><span class="ft-plat-badge" style="${!isSessionOk ? 'background:#fee2e2;color:#991b1b;font-weight:600;' : ''}">${escapeHtml(badge)}</span></div>
          <p class="ft-plat-role">${escapeHtml(platform.role || '')}</p>
          <div class="ft-plat-row"><span>节奏</span><b>${escapeHtml(platform.cadence || '—')}</b></div>
          <div class="ft-plat-row"><span>红线</span><b>${escapeHtml(platform.rule || '—')}</b></div>
          <div class="ft-plat-next">下一刀：${escapeHtml(platform.next_action || '待定')}</div>
          ${loginBtn}
        </article>`;
      }).join(''));
    } catch (error) {
      console.error('外贸管理工作台初始化失败', error);
      ftSet('ftSafetyState', '⚠ 经营台账读取失败');
    }
  }

  function ftRenderNetworkGate(net) {
    const allowed = net?.publish_allowed === true;
    const panel = ftEl('ftNetworkGate');
    if (panel) {
      panel.classList.toggle('pass', allowed);
      panel.classList.toggle('block', !allowed);
      panel.style.borderColor = '';
    }
    ftSet('ftNetworkGateTitle', allowed ? '✅ 社媒网络门禁通过' : '🔒 社媒发布已拦截');
    const location = [net.country_code, net.region, net.city].filter(Boolean).join(' · ') || '位置未知';
    const gateMeta = `${net.ip || 'IP未知'} · ${location} · ${net.asn || net.org || 'ASN未知'} · 检测 ${net.checked_at || '未产出'}`;
    const gateMetaEl = ftSet('ftNetworkGateMeta', gateMeta);
    if (gateMetaEl) gateMetaEl.title = gateMeta;
    const blockers = (net.blockers || []).join('；');
    const gateReason = `${blockers || '未发现机房ASN或地域漂移'}。${net.recommendation || ''}`;
    const gateReasonEl = ftSet('ftNetworkGateReason', gateReason);
    if (gateReasonEl) gateReasonEl.title = gateReason;
  }

  async function ftRefreshNetworkGate() {
    ftSet('ftNetworkGateTitle', '社媒网络安全门禁 · 重新检测中');
    try {
      const res = await api('foreign_trade_social_network_preflight', {});
      ftRenderNetworkGate(res || {});
    } catch (error) {
      ftRenderNetworkGate({publish_allowed:false, blockers:['网络检测失败'], recommendation:String(error)});
    }
  }

  function stateText(stage) {
    if (stage.status === 'completed') return '已完成';
    if (stage.status === 'locked') return '未解锁';
    return '进行中';
  }

  function renderMetrics() {
    if (!FT_STATE) return;
    ftSet('ftOverallProgress', `${FT_STATE.overall_progress || 0}%`);
    ftSet('ftTaskCount', `${FT_STATE.completed_tasks || 0}/${FT_STATE.total_tasks || 30}`);
    const unlocked = (FT_STATE.stages || []).filter(s => s.unlocked).length;
    ftSet('ftStageCount', `${unlocked}/${FT_STATE.total_stages || 6}`);
    ftSet('ftFeedbackCount', String((FT_STATE.feedback || []).length));
    ftSet('ftCurrentStage', FT_STATE.current_stage_title || '起点校准');
    ftSet('ftNextAction', FT_STATE.next_action?.title ? `下一刀 · ${FT_STATE.next_action.title}` : '');
  }

  function renderRoadmap() {
    const root = ftEl('ftRoadmap');
    if (!root || !FT_STATE) return;
    safeSetHTML(root, FT_STATE.stages.map((stage, index) => `
      <div class="ft-stage ${escapeHtml(stage.status)} ${FT_SELECTED_STAGE === stage.id ? 'active' : ''}"
           onclick="ftSelectStage('${escapeHtml(stage.id)}')" title="${stage.unlocked ? '查看本阶段任务' : '请先完成上一阶段'}">
        <div class="ft-stage-top"><span class="ft-stage-icon">${escapeHtml(stage.icon)}</span><span class="ft-stage-state">${escapeHtml(stateText(stage))}</span></div>
        <div class="ft-stage-title">${index + 1}. ${escapeHtml(stage.title)}</div>
        <div class="ft-stage-goal">${escapeHtml(stage.goal)}</div>
        <div class="ft-progress"><i style="width:${Number(stage.progress) || 0}%"></i></div>
        <div style="font-size:10px;color:#728197;margin-top:5px">${stage.completed}/${stage.total} 项</div>
      </div>
    `).join(''));
  }

  function renderTasks() {
    if (!FT_STATE) return;
    let stage = FT_STATE.stages.find(s => s.id === FT_SELECTED_STAGE && s.unlocked);
    if (!stage) stage = FT_STATE.stages.find(s => s.id === FT_STATE.current_stage_id) || FT_STATE.stages[0];
    FT_SELECTED_STAGE = stage.id;
    ftSet('ftTaskPanelTitle', `${stage.icon} ${stage.title} · ${stage.completed}/${stage.total}`);
    ftSet('ftTaskPanelSub', stage.goal);
    const root = ftEl('ftTaskGrid');
    if (!root) return;
    safeSetHTML(root, stage.tasks.map((task, index) => `
      <div class="ft-task ${task.done ? 'done' : ''}">
        <div class="ft-task-title"><span class="ft-check">${task.done ? '✓' : index + 1}</span><span>${escapeHtml(task.title)}</span></div>
        <div class="ft-task-desc">${escapeHtml(task.description)}</div>
        ${task.truth_gate_reason ? `<div style="margin:8px 0;padding:8px;border-radius:8px;background:rgba(251,191,36,.1);color:#fde68a;font-size:10px">真实性门禁：${escapeHtml(task.truth_gate_reason)}</div>` : ''}
        <textarea class="ft-evidence" id="ftEvidence-${escapeHtml(task.id)}" placeholder="填写真实结果、数据、链接或文件位置…">${escapeHtml(task.evidence || '')}</textarea>
        <div class="ft-task-actions">
          <span class="ft-time">${task.updated_at ? `更新：${escapeHtml(task.updated_at)}` : '尚未提交证据'}</span>
          <button class="ft-btn ${task.done ? 'secondary' : ''}" onclick="ftSaveTask('${escapeHtml(task.id)}', ${task.done ? 'false' : 'true'})">${task.done ? '撤回完成' : '提交并完成'}</button>
        </div>
      </div>
    `).join(''));
  }

  function renderFeedback() {
    const root = document.getElementById('ftFeedbackList');
    if (!root || !FT_STATE) return;
    const rows = FT_STATE.feedback || [];
    safeSetHTML(root, rows.length ? rows.map(item => `
      <div class="ft-feedback-item">
        <div class="ft-feedback-meta"><span>${'★'.repeat(Number(item.score) || 0)}${'☆'.repeat(5 - (Number(item.score) || 0))}</span><span>${escapeHtml(item.created_at || '')}</span></div>
        <div class="ft-feedback-result">${escapeHtml(item.result || '')}</div>
        ${item.problem ? `<div class="ft-feedback-extra">卡点：${escapeHtml(item.problem)}</div>` : ''}
        ${item.adjustment ? `<div class="ft-feedback-extra">调整：${escapeHtml(item.adjustment)}</div>` : ''}
      </div>
    `).join('') : '<div style="color:#718096;font-size:12px">暂无反馈记录。完成一次行动后，把真实结果记在这里。</div>');
  }

  function renderAll() {
    renderMetrics();
    renderRoadmap();
    renderTasks();
    renderFeedback();
  }

  let FT_SOCIAL_OPS = null;
  async function ftLoadSocialOps() {
    try {
      const res = await api('foreign_trade_social_ops');
      if (!res?.success) throw new Error(res?.error || '社媒台账读取失败');
      FT_SOCIAL_OPS = res;
      const summary = res.summary || {};
      ftSet('ftGrowthStrategy', `经营组合：${res.strategy_statement || 'LinkedIn主动开发为主、行业社区建立专业信任、官网承接转化、短视频提供证据'}`);
      ftHtml('ftGrowthRoadmap', (res.growth_roadmap || []).map(item => `<article class="ft-growth-stage"><strong>${escapeHtml(item.label || '')} · ${escapeHtml(item.goal || '')}</strong><em>${escapeHtml(item.id || '')}</em><ul>${(item.actions || []).map(action => `<li>${escapeHtml(action)}</li>`).join('')}</ul><div class="ft-growth-accept">验收：${escapeHtml(item.acceptance || '')}</div></article>`).join(''));
      const todayWeekday = Number(res.today_execution?.weekday);
      ftSet('ftTodayTheme', `今日：${res.today_execution?.day || ''} · ${res.today_execution?.theme || ''}`);
      ftHtml('ftWeeklyExecution', (res.weekly_execution || []).map(day => `<article class="ft-day-card ${Number(day.weekday) === todayWeekday ? 'today' : ''}"><b>${escapeHtml(day.day || '')}</b><span>${escapeHtml(day.theme || '')}</span><ul>${(day.tasks || []).map(task => `<li>${escapeHtml(task)}</li>`).join('')}</ul></article>`).join(''));
      const stages = summary.stage_counts || {};
      const metrics = summary.metrics || {};
      const kpis = [
        [summary.today_records || 0, '今日记录'], [`${summary.plan_done || 0}/${summary.plan_total || 0}`, '产出计划'],
        [stages.browse_video || 0, '刷视频'], [stages.published || 0, '累计发布'], [metrics.views || 0, '累计曝光'],
        [stages.conversation || 0, '有效沟通'], [stages.buyer_rfq_received || 0, '买家RFQ'],
        [stages.supplier_rfq_sent || 0, '供应商询价'], [`${summary.evidence?.coverage_pct || 0}%`, '证据覆盖'],
        [summary.overdue_followups || 0, '逾期跟进'],
      ];
      ftHtml('ftSocialKpis', kpis.map(x => `<div class="ft-social-kpi"><b>${escapeHtml(String(x[0]))}</b><span>${escapeHtml(x[1])}</span></div>`).join(''));
      const rhythm = summary.operating_rhythm || {};
      const weeklyTargets = rhythm.weekly_targets || {};
      const weeklyActual = rhythm.weekly_actual || {};
      const rhythmMetric = (key, label, suffix='') => `<div class="ft-social-kpi"><b>${Number(weeklyActual[key] || 0)}/${Number(weeklyTargets[key] || 0)}${suffix}</b><span>${escapeHtml(label)}</span></div>`;
      ftHtml('ftOperatingRhythm', `<div style="display:flex;justify-content:space-between;gap:10px;align-items:center"><div><b style="color:#e7f3fb">${escapeHtml(rhythm.mode || '买家验证型经营')}</b><div style="font-size:10px;color:#91a8bc;margin-top:4px">${(rhythm.product_allocation || []).map(x => `${escapeHtml(x.product)} ${Number(x.share || 0)}%`).join(' · ')}</div></div><span class="ft-phase-gate" style="color:${rhythm.daily_gate?.effective ? '#86efac' : '#fda4af'}">${rhythm.daily_gate?.effective ? '今日是有效经营日' : '今日尚非有效经营日'}</span></div>
        <div class="ft-social-kpis" style="margin-top:10px">${rhythmMetric('new_buyers','周新增精准买家')}${rhythmMetric('buyer_touches','周真实触达')}${rhythmMetric('conversations','周双向沟通')}${rhythmMetric('real_content','周真实内容')}<div class="ft-social-kpi"><b>${Number(weeklyActual.supplier_actions || 0)}/≤${Number(weeklyTargets.supplier_actions_max || 2)}</b><span>周供应商动作</span></div></div>
        <div style="margin-top:9px;color:#fde68a;font-size:10px">有效日门禁：${escapeHtml(rhythm.daily_gate?.rule || '')}；${escapeHtml(rhythm.stop_rule || '')}</div>`);
      const plan = res.daily_plan || {};
      const focus = ftEl('ftSocialFocus'); if (focus) focus.value = plan.focus || '';
      const planItems = summary.plan_items || plan.items || [];
      ftHtml('ftSocialPlan', planItems.map(item => `<label class="ft-plan-item"><input type="checkbox" data-ft-plan-id="${escapeHtml(item.id || '')}" data-ft-plan-platform="${escapeHtml(item.platform || '')}" data-ft-plan-stages="${escapeHtml((item.stages || []).join(','))}" data-ft-plan-kind="${escapeHtml(item.kind || 'output')}" data-ft-plan-target="${Number(item.target || 1)}" ${item.done ? 'checked' : ''}><span>${item.kind === 'guardrail' ? '🛡️约束 · ' : '🎯产出 · '}${escapeHtml(item.text || '')}</span><span class="ft-plan-progress">${Number(item.actual || 0)}/${Number(item.target || 1)}</span></label>`).join(''));
      const stageSelect = ftEl('ftSocialStage');
      safeSetHTML(stageSelect, Object.entries(res.stage_meta || {}).map(([key, label]) => `<option value="${escapeHtml(key)}">${escapeHtml(label)}</option>`).join(''));
      const historyStage = ftEl('ftSocialHistoryStage');
      safeSetHTML(historyStage, '<option value="">全部动作</option>' + Object.entries(res.stage_meta || {}).map(([key,label]) => `<option value="${escapeHtml(key)}">${escapeHtml(label)}</option>`).join(''));
      const platformMeta = res.platform_meta || {};
      const fillPlatformSelect = (el, includeAll) => {
        if (!el) return;
        const current = el.value;
        const names = Object.keys(platformMeta).length ? platformMeta : Object.fromEntries(Object.entries(res.platforms || {}).map(([k,v]) => [k, v.name || k]));
        safeSetHTML(el, (includeAll ? '<option value="">全部平台</option>' : '') + Object.entries(names).map(([key,label]) => `<option value="${escapeHtml(key)}">${escapeHtml(label)}</option>`).join(''));
        if ([...el.options].some(opt => opt.value === current)) el.value = current;
      };
      fillPlatformSelect(ftEl('ftSocialHistoryPlatform'), true);
      fillPlatformSelect(ftEl('ftSocialPlatform'), false);
      ftRenderSocialHistory();
      ftSet('ftSocialEngagementRate', `可归因互动率 ${Number(summary.engagement_rate || 0).toFixed(2)}%`);
      ftHtml('ftSocialOptimization', (summary.optimization || []).map(row => `<article class="ft-opt"><b>${escapeHtml(row.priority || '')} · ${escapeHtml(row.issue || '')}</b><p>证据：${escapeHtml(row.evidence || '')}</p><p style="color:#d8e8f5">调整：${escapeHtml(row.action || '')}</p></article>`).join(''));
      const names = Object.fromEntries(Object.entries(res.platforms || {}).map(([k,v]) => [k, v.name || k]));
      ftHtml('ftSocialPlatformPerformance', (summary.platform_performance || []).map(row => `<div class="ft-platform-row"><span>${escapeHtml(names[row.platform] || row.platform)} · 记录${Number(row.records || 0)}</span><b>发布 ${Number(row.published || 0)} · 沟通 ${Number(row.conversations || 0)} · 买家RFQ ${Number(row.buyer_rfqs || 0)} · 供应商询价 ${Number(row.supplier_rfqs || 0)}</b></div>`).join(''));
      ftSet('ftSocialUpdated', `更新 ${res.updated_at || '未产出'} · ${summary.records_total || 0}条`);
      const timeInput = ftEl('ftSocialTime');
      if (timeInput && !timeInput.value) { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); timeInput.value = d.toISOString().slice(0,16); }
    } catch (error) { console.error(error); ftSet('ftSocialUpdated', '台账读取失败'); }
  }

  function ftEvidenceHref(src) {
    const raw = String(src || '').trim();
    if (!raw) return '';
    if (/^https?:\/\//i.test(raw)) return raw;
    if (raw.startsWith('/foreign-trade/')) return raw;
    if (raw.startsWith('/ft-evidence/')) return raw;
    if (raw.startsWith('/static/ft_evidence/')) return `/ft-evidence/${raw.slice('/static/ft_evidence/'.length)}`;
    const posix = raw.replace(/\\/g, '/');
    const marked = posix.match(/\/foreign_trade\/evidence\/(.+)$/);
    if (marked) return `/ft-evidence/${marked[1]}`;
    const managed = posix.match(/\/外贸经营管理（Lao W）\/(.+)$/);
    if (managed) return `/ft-evidence/${managed[1]}`;
    const archive = posix.match(/\/外贸资料（Lao W）\/07_全量截图与操作证据\/(.+)$/);
    if (archive) return `/ft-evidence/${archive[1]}`;
    const uqdMarked = posix.match(/(?:07_全量截图与操作证据\/)?社媒与客拓操作证据\/(.+)$/);
    if (uqdMarked) return `/ft-evidence/${uqdMarked[1]}`;
    const evMarked = posix.match(/(?:^|\/)evidence\/(\d{4}-\d{2}-\d{2}\/.+)$/);
    if (evMarked) return `/ft-evidence/${evMarked[1]}`;
    return '';
  }

  function ftEvidenceLabel(href, index) {
    if (/^https?:\/\//i.test(href)) return index ? `链接${index + 1}↗` : '链接↗';
    if (/\.(png|jpe?g|gif|webp|bmp)$/i.test(href)) return index ? `图${index + 1}↗` : '截图↗';
    return index ? `证据${index + 1}↗` : '证据↗';
  }

  function ftEvidenceRank(href) {
    if (/\.(png|jpe?g|gif|webp|bmp)$/i.test(href)) return 0;
    if (href.startsWith('/ft-evidence/') || href.startsWith('/static/ft_evidence/')) return 1;
    if (/^https?:\/\//i.test(href)) return 2;
    return 3;
  }

  function ftRecordEvidenceHtml(record) {
    const parts = [];
    const push = (value) => String(value || '').split(/[;\n]/).forEach((item) => {
      const text = item.trim();
      if (text) parts.push(text);
    });
    push(record.evidence);
    (record.screenshots || []).forEach(push);
    const hrefs = [];
    const seen = new Set();
    parts.forEach((src) => {
      const href = ftEvidenceHref(src);
      if (!href || seen.has(href)) return;
      seen.add(href);
      hrefs.push(href);
    });
    hrefs.sort((a, b) => ftEvidenceRank(a) - ftEvidenceRank(b));
    return hrefs.length
      ? hrefs.map((href, i) => `<a href="${escapeHtml(href)}" target="_blank" rel="noopener" style="color:#67e8f9">${ftEvidenceLabel(href, i)}</a>`).join(' ')
      : '<span>无截图</span>';
  }

  let FT_SOCIAL_PAGE = 1;
  const FT_SOCIAL_PAGE_SIZE = 15;

  function ftOnSocialFilterChange() {
    FT_SOCIAL_PAGE = 1;
    ftRenderSocialHistory();
  }
  window.ftOnSocialFilterChange = ftOnSocialFilterChange;

  function ftSocialGoPage(p) {
    FT_SOCIAL_PAGE = p;
    ftRenderSocialHistory();
  }
  window.ftSocialGoPage = ftSocialGoPage;

  function ftRenderSocialHistory() {
    if (!FT_SOCIAL_OPS) return;
    const keyword = (document.getElementById('ftSocialSearchKeyword')?.value || '').trim().toLowerCase();
    const platform = ftEl('ftSocialHistoryPlatform')?.value || '';
    const product = document.getElementById('ftSocialHistoryProduct')?.value || '';
    const stage = ftEl('ftSocialHistoryStage')?.value || '';
    const platformNames = Object.fromEntries(Object.entries(FT_SOCIAL_OPS.platforms || {}).map(([k,v]) => [k, v.name || k]));
    const stageNames = FT_SOCIAL_OPS.stage_meta || {};

    const allRecords = (FT_SOCIAL_OPS.records || []).filter(row => {
      if (platform && row.platform !== platform) return false;
      const displayStage = row.display_stage || row.stage || '';
      if (stage && displayStage !== stage) return false;
      if (product) {
        const prod = (row.product || '').toLowerCase();
        const sub = (row.subject || '').toLowerCase();
        const det = (row.details || row.result || '').toLowerCase();
        const matchProd = prod === product.toLowerCase() || sub.includes(product.toLowerCase()) || det.includes(product.toLowerCase());
        if (!matchProd) return false;
      }
      if (keyword) {
        const searchPool = [
          row.subject, row.title, row.company, row.action,
          row.result, row.details, row.evidence, row.next_action,
          platformNames[row.platform], stageNames[displayStage]
        ].filter(Boolean).join(' ').toLowerCase();
        if (!searchPool.includes(keyword)) return false;
      }
      return true;
    }).slice().sort((a, b) => String(b.happened_at || b.created_at || b.timestamp || '').localeCompare(String(a.happened_at || a.created_at || a.timestamp || '')));

    const total = allRecords.length;
    const totalPages = Math.max(1, Math.ceil(total / FT_SOCIAL_PAGE_SIZE));
    if (FT_SOCIAL_PAGE > totalPages) FT_SOCIAL_PAGE = totalPages;
    if (FT_SOCIAL_PAGE < 1) FT_SOCIAL_PAGE = 1;

    const startIdx = (FT_SOCIAL_PAGE - 1) * FT_SOCIAL_PAGE_SIZE;
    const pagedRecords = allRecords.slice(startIdx, startIdx + FT_SOCIAL_PAGE_SIZE);

    ftHtml('ftSocialRecords', pagedRecords.map(record => {
      const m = record.metrics || {};
      const metricText = `量${Number(record.quantity || 1)} · 曝光${Number(m.views || 0)} · 赞${Number(m.likes || 0)} · 评${Number(m.comments || 0)} · 分享${Number(m.shares || 0)} · 收藏${Number(m.saves || 0)}`;
      const displayStage = record.display_stage || record.stage || '';
      const timeStr = String(record.happened_at || record.created_at || record.timestamp || '').replace('T',' ').slice(0,16);
      return `<div class="ft-record"><span>${escapeHtml(timeStr)}</span><b>${escapeHtml(platformNames[record.platform] || record.platform || '')}</b><span>${escapeHtml(stageNames[displayStage] || displayStage)}</span><span><b>${escapeHtml(record.subject || record.title || record.company || record.action || '未填写主题')}</b><br>${escapeHtml(metricText)}<br>${escapeHtml(record.result || record.details || record.next_action || '未填写结果')}</span>${ftRecordEvidenceHtml(record)}</div>`;
    }).join('') || '<div style="color:#718096;font-size:12px;padding:12px">该筛选条件下暂无真实记录。</div>');

    const paginationEl = document.getElementById('ftSocialPagination');
    if (paginationEl) {
      if (total <= FT_SOCIAL_PAGE_SIZE && totalPages <= 1) {
        paginationEl.innerHTML = `<span class="ft-pg-info">共 ${total} 条真实记录</span>`;
      } else {
        paginationEl.innerHTML = `
          <span class="ft-pg-info">共 ${total} 条 · 第 ${FT_SOCIAL_PAGE} / ${totalPages} 页</span>
          <div class="ft-pg-btns">
            <button class="ft-pg-btn" ${FT_SOCIAL_PAGE <= 1 ? 'disabled' : ''} onclick="ftSocialGoPage(1)">首页</button>
            <button class="ft-pg-btn" ${FT_SOCIAL_PAGE <= 1 ? 'disabled' : ''} onclick="ftSocialGoPage(${FT_SOCIAL_PAGE - 1})">上一页</button>
            <button class="ft-pg-btn" ${FT_SOCIAL_PAGE >= totalPages ? 'disabled' : ''} onclick="ftSocialGoPage(${FT_SOCIAL_PAGE + 1})">下一页</button>
            <button class="ft-pg-btn" ${FT_SOCIAL_PAGE >= totalPages ? 'disabled' : ''} onclick="ftSocialGoPage(${totalPages})">末页</button>
          </div>
        `;
      }
    }
  }

  async function ftSaveSocialPlan() {
    const items = Array.from(document.querySelectorAll('[data-ft-plan-id]')).map(el => ({
      id: el.dataset.ftPlanId, text: el.parentElement?.querySelector('span:not(.ft-plan-progress)')?.innerText?.trim() || '',
      platform: el.dataset.ftPlanPlatform || '', stages: (el.dataset.ftPlanStages || '').split(',').filter(Boolean),
      kind: el.dataset.ftPlanKind || 'output', target: Number(el.dataset.ftPlanTarget || 1), done: el.checked,
    }));
    try {
      const res = await api('foreign_trade_social_save_plan', { focus: ftEl('ftSocialFocus')?.value || '', items });
      if (!res?.success) throw new Error(res?.error || '保存失败');
      showToast('今日社媒计划已保存', 'success'); await ftLoadSocialOps();
    } catch (error) { showToast(error.message || '保存失败', 'error'); }
  }

  async function ftReadShotFile() {
    const input = ftEl('ftSocialShot');
    const file = input?.files?.[0];
    if (!file) return null;
    if (!String(file.type || '').startsWith('image/')) throw new Error('截图只收图片');
    if (file.size > 8 * 1024 * 1024) throw new Error('截图超过 8MB');
    const buffer = await file.arrayBuffer();
    const bytes = new Uint8Array(buffer);
    let binary = '';
    for (let i = 0; i < bytes.length; i += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    }
    return { filename: file.name, data: btoa(binary) };
  }

  async function ftAddSocialRecord() {
    const subject = ftEl('ftSocialSubject')?.value?.trim() || '';
    if (!subject) { showToast('请填写内容/动作主题', 'warning'); return; }
    let screenshotFile = null;
    try { screenshotFile = await ftReadShotFile(); } catch (error) { showToast(error.message || '截图读取失败', 'error'); return; }
    const body = {
      platform: ftEl('ftSocialPlatform')?.value, stage: ftEl('ftSocialStage')?.value,
      product: ftEl('ftSocialProduct')?.value, happened_at: ftEl('ftSocialTime')?.value,
      quantity: ftEl('ftSocialQuantity')?.value, content_id: ftEl('ftSocialContentId')?.value,
      subject, company: ftEl('ftSocialCompany')?.value, evidence: ftEl('ftSocialEvidence')?.value,
      result: ftEl('ftSocialResult')?.value, metrics: {
        views: ftEl('ftSocialViews')?.value, likes: ftEl('ftSocialLikes')?.value,
        comments: ftEl('ftSocialComments')?.value, shares: ftEl('ftSocialShares')?.value,
        saves: ftEl('ftSocialSaves')?.value, profile_visits: ftEl('ftSocialProfileVisits')?.value,
      },
      next_action: ftEl('ftSocialNext')?.value, next_followup: ftEl('ftSocialFollowup')?.value,
    };
    if (screenshotFile) body.screenshot_file = screenshotFile;
    try {
      const res = await api('foreign_trade_social_add_record', body);
      if (!res?.success) throw new Error(res?.error || '登记失败');
      ['ftSocialSubject','ftSocialCompany','ftSocialEvidence','ftSocialResult','ftSocialNext'].forEach(id => { if (ftEl(id)) ftEl(id).value = ''; });
      ['ftSocialViews','ftSocialLikes','ftSocialComments','ftSocialShares','ftSocialSaves','ftSocialProfileVisits'].forEach(id => { if (ftEl(id)) ftEl(id).value = '0'; });
      if (ftEl('ftSocialQuantity')) ftEl('ftSocialQuantity').value = '1';
      if (ftEl('ftSocialShot')) ftEl('ftSocialShot').value = '';
      showToast('真实过程记录已登记', 'success'); await ftLoadSocialOps();
    } catch (error) { showToast(error.message || '登记失败', 'error'); }
  }

  async function initForeignTradeGrowthTab() {
    ftInitFlowTabs();
    ftLoadMoneyBoard();
    ftLoadOperationsDashboard();
    try {
      const res = await api('foreign_trade_status');
      if (!res?.success) throw new Error(res?.error || '读取外贸成长状态失败');
      FT_STATE = res;
      if (!FT_SELECTED_STAGE) FT_SELECTED_STAGE = res.current_stage_id;
      renderAll();
    } catch (error) {
      console.error('外贸成长中心初始化失败', error);
    }
    ftLoadMemory();
    ftLoadCrm();
    ftLoadSocialOps();
    ftLoadXiaoyuAudit();

    // 绑定多维搜索输入监听
    const kwInput = document.getElementById('ftSocialSearchKeyword');
    if (kwInput && !kwInput._hasListener) {
      kwInput._hasListener = true;
      kwInput.addEventListener('input', () => {
        if (typeof ftOnSocialFilterChange === 'function') ftOnSocialFilterChange();
      });
    }

    // 绑定成交报价核验计算器监听
    ['ftDealTargetUsd', 'ftDealQuantity', 'ftDealFactoryRmb', 'ftDealMiscRmb'].forEach(id => {
      const el = document.getElementById(id);
      if (el && !el._hasCalcListener) {
        el._hasCalcListener = true;
        el.addEventListener('input', ftDealCalcRun);
      }
    });
    const dealProd = document.getElementById('ftDealProduct');
    if (dealProd && !dealProd._hasCalcListener) {
      dealProd._hasCalcListener = true;
      dealProd.addEventListener('change', (e) => {
        ftSetGlobalProduct(e.target.value);
      });
    }
    ftDealCalcRun();

    // 跨阶段品类联动监听
    ['ftContentProduct', 'ftSocialProduct', 'ftCrmNewProduct'].forEach(id => {
      const el = document.getElementById(id);
      if (el && !el._hasProdListener) {
        el._hasProdListener = true;
        el.addEventListener('change', (e) => {
          ftSetGlobalProduct(e.target.value);
        });
      }
    });

    // 恢复最近内容任务
    try {
      const jid = localStorage.getItem('ft-content-job-id');
      if (jid) {
        FT_CONTENT_JOB = { job_id: jid };
        const startBtn = document.getElementById('ftContentStartBtn');
        if (startBtn) startBtn.disabled = false;
        ftContentRefresh(true);
      }
    } catch (_) {}
  }

  const FT_MEM_COLORS = {
    '📥信息': '#38bdf8', '⚙️自动化': '#a78bfa', '⚠️问题': '#fb7185',
    '📈进展': '#4ade80', '🎓学习': '#fbbf24',
  };

  function renderMemStats(counts) {
    const root = document.getElementById('ftMemStats');
    if (!root) return;
    const types = ['📥信息', '⚙️自动化', '⚠️问题', '📈进展', '🎓学习'];
    safeSetHTML(root, types.map(t => {
      const c = FT_MEM_COLORS[t] || '#94a3b8'
      const n = (counts && counts[t]) || 0
      return `<div style="padding:10px;border-radius:11px;border:1px solid ${c}33;background:${c}12;text-align:center">
        <div style="font-size:19px;font-weight:850;color:${c}">${n}</div>
        <div style="font-size:11px;color:#8291a6;margin-top:2px">${t}</div></div>`
    }).join(''));
  }

  function renderMemList(records) {
    const root = document.getElementById('ftMemList');
    if (!root) return;
    if (!records || !records.length) {
      safeSetHTML(root, '<div style="color:#718096;font-size:12px">暂无过程记忆。执行一次、记录一次，全程可复盘。</div>');
      return;
    }
    safeSetHTML(root, records.map(r => {
      const c = FT_MEM_COLORS[r.mtype] || '#94a3b8'
      const sync = r.feishu_synced ? '<span style="color:#4ade80">✓已同步飞书</span>' : '<span style="color:#fbbf24">仅本地</span>'
      return `<div class="ft-feedback-item" style="border-left:3px solid ${c}">
        <div class="ft-feedback-meta"><span style="color:${c};font-weight:700">${escapeHtml(r.mtype)}${r.stage_title ? ' · ' + escapeHtml(r.stage_title) : ''}${r.score_label ? ' · ' + escapeHtml(r.score_label) : ''}</span><span>${escapeHtml(r.created_at || '')}</span></div>
        ${r.title ? `<div class="ft-feedback-result" style="font-weight:700">${escapeHtml(r.title)}</div>` : ''}
        ${r.content ? `<div class="ft-feedback-result">${escapeHtml(r.content)}</div>` : ''}
        ${r.evidence ? `<div class="ft-feedback-extra">证据：${escapeHtml(r.evidence)}</div>` : ''}
        <div class="ft-feedback-extra" style="font-size:10px">${sync}</div>
      </div>`
    }).join(''));
  }

  async function ftLoadMemory() {
    try {
      const res = await api('foreign_trade_list_memory');
      if (!res?.success) return;
      renderMemStats(res.counts);
      renderMemList(res.records);
      const link = document.getElementById('ftMemFeishuLink');
      if (link && res.feishu_url) { link.href = res.feishu_url; link.style.display = 'inline-block'; }
      const sub = document.getElementById('ftMemSub');
      if (sub) sub.textContent = res.feishu_ready
        ? `信息/自动化/问题/进展/学习 —— 共 ${res.total} 条，每条自动同步飞书多维表格`
        : '飞书多维表格未配置，记忆仅存本地';
    } catch (e) { console.error('加载过程记忆失败', e); }
  }

  async function ftAddMemory() {
    const content = document.getElementById('ftMemContent')?.value?.trim() || '';
    const title = document.getElementById('ftMemTitle')?.value?.trim() || '';
    if (!content && !title) { showToast('请至少填写标题或内容', 'warning'); return; }
    try {
      const res = await api('foreign_trade_add_memory', {
        mtype: document.getElementById('ftMemType')?.value || '📈进展',
        stage_title: document.getElementById('ftMemStage')?.value || '',
        title, content,
        evidence: document.getElementById('ftMemEvidence')?.value?.trim() || '',
        score_label: document.getElementById('ftMemScore')?.value || '',
      });
      if (!res?.success) throw new Error(res?.error || '保存失败');
      ['ftMemTitle', 'ftMemContent', 'ftMemEvidence'].forEach(id => {
        const el = document.getElementById(id); if (el) el.value = '';
      });
      await ftLoadMemory();
      showToast(res.feishu_synced ? '已记入并同步飞书表' : ('已记入本地（飞书：' + (res.feishu_note || '未同步') + '）'),
        res.feishu_synced ? 'success' : 'warning');
    } catch (error) {
      showToast(error.message || '保存失败', 'error');
    }
  }

  function ftSelectStage(stageId) {
    const stage = FT_STATE?.stages?.find(s => s.id === stageId);
    if (!stage?.unlocked) {
      showToast('请先完成上一阶段全部任务并提交证据', 'warning');
      return;
    }
    FT_SELECTED_STAGE = stageId;
    renderRoadmap();
    renderTasks();
  }

  async function ftSaveTask(taskId, done) {
    const evidence = document.getElementById(`ftEvidence-${taskId}`)?.value?.trim() || '';
    if (done && evidence.length < 4) {
      showToast('完成任务必须填写可核验的证据或结果', 'warning');
      return;
    }
    try {
      const res = await api('foreign_trade_update_task', { task_id: taskId, done, evidence });
      if (!res?.success) throw new Error(res?.error || '保存失败');
      FT_STATE = res;
      FT_SELECTED_STAGE = res.current_stage_id;
      renderAll();
      showToast(done ? '任务已验收，进度已更新' : '已撤回完成状态', done ? 'success' : 'warning');
    } catch (error) {
      showToast(error.message || '保存失败', 'error');
    }
  }

  async function ftAddFeedback() {
    const result = document.getElementById('ftFeedbackResult')?.value?.trim() || '';
    if (!result) {
      showToast('请填写本轮真实结果', 'warning');
      return;
    }
    try {
      const res = await api('foreign_trade_add_feedback', {
        stage_id: FT_STATE?.current_stage_id || '',
        score: document.getElementById('ftFeedbackScore')?.value || 3,
        result,
        problem: document.getElementById('ftFeedbackProblem')?.value?.trim() || '',
        adjustment: document.getElementById('ftFeedbackAdjustment')?.value?.trim() || '',
      });
      if (!res?.success) throw new Error(res?.error || '保存复盘失败');
      FT_STATE = res;
      ['ftFeedbackResult', 'ftFeedbackProblem', 'ftFeedbackAdjustment'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = '';
      });
      renderAll();
      showToast('本轮复盘已保存', 'success');
    } catch (error) {
      showToast(error.message || '保存复盘失败', 'error');
    }
  }

  // ─── 海外买家 CRM 作战台 ─────
  const FT_CRM_MATCH_COLORS = {
    'A-高匹配': '#4ade80', 'B-匹配待时机': '#38bdf8', 'C-待培育': '#fbbf24', 'D-风险/放弃': '#fb7185',
  };
  let FT_CRM_META = { stages: [], matches: [], types: [] };
  let FT_CRM_FILTER = 'active';
  let FT_CRM_RECORDS = [];

  function ftFillSelect(id, options, includeBlank) {
    const el = document.getElementById(id);
    if (!el) return;
    const blank = includeBlank ? '<option value="">（不指定）</option>' : '';
    safeSetHTML(el, blank + (options || []).map(o => `<option>${escapeHtml(o)}</option>`).join(''));
  }

  function renderCrmChips(counts) {
    const root = document.getElementById('ftCrmStageChips');
    if (!root) return;
    const held = (counts || {})['搁置'] || 0;
    const chips = [
      ['active', '活跃池', FT_CRM_FILTER === 'active'],
      ['all', '全部', FT_CRM_FILTER === 'all'],
      ['搁置', `搁置 ${held}`, FT_CRM_FILTER === '搁置'],
    ];
    const entries = Object.entries(counts || {}).filter(([stage]) => stage !== '搁置');
    safeSetHTML(root, chips.map(([key, label, on]) =>
      `<button type="button" data-ft-crm-filter="${escapeHtml(key)}" style="font-size:11px;padding:4px 9px;border-radius:999px;cursor:pointer;border:1px solid ${on ? 'rgba(34,211,238,.55)' : 'rgba(56,189,248,.22)'};background:${on ? 'rgba(34,211,238,.18)' : 'rgba(56,189,248,.1)'};color:#bae6fd">${escapeHtml(label)}</button>`
    ).join('') + entries.map(([stage, n]) =>
      `<span style="font-size:11px;padding:4px 9px;border-radius:999px;background:rgba(56,189,248,.08);border:1px solid rgba(56,189,248,.16);color:#94a3b8">${escapeHtml(stage)} · <b>${n}</b></span>`
    ).join(''));
    root.querySelectorAll('[data-ft-crm-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        FT_CRM_FILTER = btn.getAttribute('data-ft-crm-filter') || 'active';
        renderCrmChips(counts);
        renderCrmList(FT_CRM_RECORDS);
      });
    });
  }

  function renderCrmList(records) {
    const root = document.getElementById('ftCrmList');
    if (!root) return;
    const all = records || [];
    const visible = all.filter(r => {
      if (FT_CRM_FILTER === 'all') return true;
      if (FT_CRM_FILTER === '搁置') return r.pool_status === 'hold' || r.stage === '搁置';
      return r.pool_status !== 'hold' && r.stage !== '搁置';
    });
    if (!visible.length) {
      safeSetHTML(root, FT_CRM_FILTER === 'active')
        ? '<div style="color:#718096;font-size:12px">活跃池为空。滴灌/批头买家已搁置，点「搁置」可查看。</div>'
        : '<div style="color:#718096;font-size:12px">暂无买家。点击上方“➕ 新增买家”添加。</div>';
      return;
    }
    safeSetHTML(root, visible.map(r => {
      const mc = FT_CRM_MATCH_COLORS[r.match] || '#94a3b8'
      const web = r.website ? `<a href="${escapeHtml(r.website)}" target="_blank" rel="noopener" style="color:#7dd3fc;text-decoration:none">🌐官网</a>` : ''
      const mail = r.email ? `<span style="color:#a8b5c7">✉ ${escapeHtml(r.email)}</span>` : ''
      const wa = r.whatsapp ? `<span style="color:#a8b5c7">📱 ${escapeHtml(r.whatsapp)}</span>` : ''
      const sel = FT_CRM_META.stages.map(s =>
        `<option ${s === r.stage ? 'selected' : ''}>${escapeHtml(s)}</option>`).join('')
      const matchSel = FT_CRM_META.matches.map(s =>
        `<option ${s === r.match ? 'selected' : ''}>${escapeHtml(s)}</option>`).join('')
      const typeSel = FT_CRM_META.types.map(s =>
        `<option ${s === r.ctype ? 'selected' : ''}>${escapeHtml(s)}</option>`).join('')
      return `<div class="ft-feedback-item" style="border-left:3px solid ${mc}">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <div><b style="color:#e8f1fa;font-size:14px">${escapeHtml(r.company || '(未命名)')}</b>
            <span style="color:${mc};font-size:11px;margin-left:6px">${escapeHtml(r.match || '')}</span>
            <span style="color:#7f8fa4;font-size:11px;margin-left:4px">${escapeHtml(r.region || '')}${r.ctype ? ' · ' + escapeHtml(r.ctype) : ''}${(r.product_lanes || []).length ? ' · ' + escapeHtml((r.product_lanes || []).join('/')) : ''}</span>
            ${r.pool_status === 'hold' || r.stage === '搁置' ? '<span style="margin-left:6px;color:#fde68a;font-size:10px">搁置</span>' : ''}</div>
          <div style="display:flex;gap:9px;font-size:11px;align-items:center">${web}${mail}${wa}</div>
        </div>
        <details style="margin-top:9px"><summary style="cursor:pointer;color:#7dd3fc;font-size:11px">编辑完整档案与跟进</summary>
        <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px;margin-top:8px">
          <input id="ftCrmCompany-${escapeHtml(r.record_id)}" value="${escapeHtml(r.company || '')}" placeholder="公司名">
          <input id="ftCrmRegion-${escapeHtml(r.record_id)}" value="${escapeHtml(r.region || '')}" placeholder="国家/城市">
          <input id="ftCrmWebsite-${escapeHtml(r.record_id)}" value="${escapeHtml(r.website || '')}" placeholder="官网 https://...">
          <input id="ftCrmEmail-${escapeHtml(r.record_id)}" value="${escapeHtml(r.email || '')}" placeholder="邮箱">
          <input id="ftCrmWhatsapp-${escapeHtml(r.record_id)}" value="${escapeHtml(r.whatsapp || '')}" placeholder="WhatsApp">
          <input id="ftCrmContact-${escapeHtml(r.record_id)}" value="${escapeHtml(r.contact || '')}" placeholder="联系人">
          <select id="ftCrmType-${escapeHtml(r.record_id)}">${typeSel}</select>
          <select id="ftCrmMatch-${escapeHtml(r.record_id)}">${matchSel}</select>
          <select id="ftCrmStage-${escapeHtml(r.record_id)}">${sel}</select>
          <input id="ftCrmFollowup-${escapeHtml(r.record_id)}" type="date" value="${escapeHtml(r.next_followup || '')}" title="下次跟进">
          <input id="ftCrmNext-${escapeHtml(r.record_id)}" value="${escapeHtml(r.next_action || '')}" placeholder="下一步动作" style="grid-column:span 2">
          <input id="ftCrmNote-${escapeHtml(r.record_id)}" value="${escapeHtml(r.note || '')}" placeholder="跟进备注" style="grid-column:span 2">
          <button class="ft-btn" onclick="ftCrmUpdate('${escapeHtml(r.record_id)}')">保存完整档案</button>
        </div>
        </details>
        <div style="color:#5f6f83;font-size:10px;margin-top:6px">最近联系：${escapeHtml(r.last_contact || '—')} · 下次跟进：${escapeHtml(r.next_followup || '—')}${r.note ? ' · ' + escapeHtml(r.note) : ''}</div>
      </div>`
    }).join(''));
  }

  async function ftLoadCrm() {
    try {
      const res = await api('foreign_trade_list_crm');
      const sub = document.getElementById('ftCrmSub');
      if (!res?.success) {
        if (sub) sub.textContent = res?.error || '飞书买家CRM未就绪';
        renderCrmList([]);
        return;
      }
      FT_CRM_META = { stages: res.stages || [], matches: res.matches || [], types: res.types || [] };
      FT_CRM_RECORDS = res.records || [];
      ftFillSelect('ftCrmNewType', FT_CRM_META.types, true);
      ftFillSelect('ftCrmNewMatch', FT_CRM_META.matches, true);
      ftFillSelect('ftCrmNewStage', FT_CRM_META.stages, false);
      renderCrmChips(res.stage_counts);
      renderCrmList(FT_CRM_RECORDS);
      if (sub) {
        const src = res.source === 'buyers_master' ? '统一买家主表' : (res.source || '本地');
        const held = res.held != null ? res.held : (FT_CRM_RECORDS.filter(r => r.pool_status === 'hold' || r.stage === '搁置').length);
        const active = res.total != null ? res.total : (FT_CRM_RECORDS.length - held);
        sub.textContent = `活跃 ${active} · 搁置 ${held} · ${src}${res.note ? ' · ' + res.note : ''}`;
      }
      const link = document.getElementById('ftCrmFeishuLink');
      if (link && res.feishu_url) { link.href = res.feishu_url; link.style.display = 'inline-block'; }
    } catch (e) { console.error('加载买家CRM失败', e); }
  }

  async function ftCrmAdd() {
    const company = document.getElementById('ftCrmNewCompany')?.value?.trim() || '';
    if (!company) { showToast('请填写公司名', 'warning'); return; }
    try {
      const res = await api('foreign_trade_sync_crm', {
        company,
        region: document.getElementById('ftCrmNewRegion')?.value?.trim() || '',
        website: document.getElementById('ftCrmNewWebsite')?.value?.trim() || '',
        email: document.getElementById('ftCrmNewEmail')?.value?.trim() || '',
        whatsapp: document.getElementById('ftCrmNewWhatsapp')?.value?.trim() || '',
        contact: document.getElementById('ftCrmNewContact')?.value?.trim() || '',
        ctype: document.getElementById('ftCrmNewType')?.value || '',
        match: document.getElementById('ftCrmNewMatch')?.value || '',
        stage: document.getElementById('ftCrmNewStage')?.value || '',
        next_action: document.getElementById('ftCrmNewNext')?.value?.trim() || '',
        product_lanes: [document.getElementById('ftCrmNewProduct')?.value || 'uqd'],
        preferred_channel: document.getElementById('ftCrmNewChannel')?.value || 'linkedin',
      });
      if (!res?.success) throw new Error(res?.error || '同步失败');
      ['ftCrmNewCompany', 'ftCrmNewRegion', 'ftCrmNewWebsite', 'ftCrmNewEmail', 'ftCrmNewWhatsapp', 'ftCrmNewContact', 'ftCrmNewNext'].forEach(id => {
        const el = document.getElementById(id); if (el) el.value = '';
      });
      await ftLoadCrm();
      showToast(res.note || (res.source === 'feishu' ? '已写入主表并同步飞书' : '已写入统一买家主表'), 'success');
    } catch (error) {
      showToast(error.message || '同步失败', 'error');
    }
  }

  async function ftCrmUpdate(recordId) {
    const value = (name) => document.getElementById(`ftCrm${name}-${recordId}`)?.value?.trim() ?? '';
    try {
      const res = await api('foreign_trade_update_crm', {
        record_id: recordId,
        company: value('Company'), region: value('Region'), website: value('Website'),
        email: value('Email'), whatsapp: value('Whatsapp'), contact: value('Contact'),
        ctype: value('Type'), match: value('Match'), stage: value('Stage'),
        next_followup: value('Followup'), next_action: value('Next'), note: value('Note'),
      });
      if (!res?.success) throw new Error(res?.error || '更新失败');
      await ftLoadCrm();
      showToast(res.note || '跟进状态已更新', 'success');
    } catch (error) {
      showToast(error.message || '更新失败', 'error');
    }
  }

  // ─── 内容制作：Grok 网页版流水线（对齐 ASR 智能视频流） ─────
  let FT_CONTENT_JOB = null;
  let FT_CONTENT_POLL = null;

  function ftContentPipelineMode() {
    const els = document.getElementsByName('ftPipelineMode');
    for (const el of els) if (el.checked) return el.value;
    return 'grok_only';
  }

  function ftContentLog(line, reset) {
    const el = document.getElementById('ftContentLog');
    if (!el) return;
    const ts = new Date().toLocaleTimeString();
    if (reset) el.textContent = `[${ts}] ${line}\n`;
    else el.textContent += `[${ts}] ${line}\n`;
    el.scrollTop = el.scrollHeight;
  }

  function ftContentRenderScript(job) {
    const video = (job.videos || [])[0] || {};
    const labels = video.shot_labels || [];
    const prompts = video.image_prompts || [];
    const lines = [
      `【品类】${job.product_name || job.product || ''}`,
      `【平台】${job.platform || ''}`,
      `【路径】${job.pipeline_mode || ''}`,
      `【标题】${video.title || ''}`,
      `【话题】${video.hashtags || ''}`,
      '',
      '【英文口播】',
      video.voiceover_text || '',
      '',
      '【分镜提示词 · ASR 同款 Image|Grok_Pos】',
    ];
    prompts.forEach((p, i) => {
      lines.push(`\n—— 分镜 ${i + 1}${labels[i] ? ' · ' + labels[i] : ''} ——`);
      lines.push(p);
    });
    ftSet('ftContentScriptPreview', lines.join('\n'));
  }

  function ftContentRenderMedia(status) {
    const root = document.getElementById('ftContentMediaPreview');
    if (!root) return;
    const imgs = status.images || [];
    const vids = status.videos || [];
    if (!imgs.length && !vids.length) {
      safeSetHTML(root, '<div style="color:#718096;font-size:12px;grid-column:1/-1">暂无素材文件</div>');
      return;
    }
    const parts = [];
    imgs.forEach((item, i) => {
      if (item.url) {
        parts.push(`<div style="border-radius:10px;overflow:hidden;border:1px solid rgba(148,163,184,.15);background:#07111f">
          <img src="${escapeHtml(item.url)}" alt="shot" style="width:100%;display:block;aspect-ratio:9/16;object-fit:cover">
          <div style="padding:6px 8px;font-size:10px;color:#8291a6">图 ${i + 1} · ${escapeHtml(item.name || '')}</div>
        </div>`);
      }
    });
    vids.forEach((item, i) => {
      if (item.url) {
        parts.push(`<div style="border-radius:10px;overflow:hidden;border:1px solid rgba(148,163,184,.15);background:#07111f">
          <video src="${escapeHtml(item.url)}" controls playsinline style="width:100%;display:block;aspect-ratio:9/16;object-fit:cover;background:#000"></video>
          <div style="padding:6px 8px;font-size:10px;color:#8291a6">视频 ${i + 1} · ${escapeHtml(item.name || '')}</div>
        </div>`);
      }
    });
    safeSetHTML(root, parts.join('') || '<div style="color:#718096;font-size:12px;grid-column:1/-1">素材文件已生成但预览 URL 未就绪，可打开素材目录</div>');
  }

  async function ftContentPrepare() {
    const product = document.getElementById('ftContentProduct')?.value || 'uqd';
    const platform = document.getElementById('ftContentPlatform')?.value || 'tiktok';
    const pipeline_mode = ftContentPipelineMode();
    ftContentLog(`生成脚本分镜：${product} / ${platform} / ${pipeline_mode}`, true);
    try {
      const res = await api('foreign_trade_content_prepare', { product, platform, pipeline_mode });
      if (!res?.success) throw new Error(res?.error || '生成失败');
      FT_CONTENT_JOB = res.job;
      try { localStorage.setItem('ft-content-job-id', res.job.job_id); } catch (_) {}
      ftContentRenderScript(res.job);
      ftSet('ftContentJobMeta', `Job：${res.job.job_id} · ${res.job.output_dir || ''}`);
      const startBtn = document.getElementById('ftContentStartBtn');
      if (startBtn) startBtn.disabled = false;
      const mixBtn = document.getElementById('ftContentMixBtn');
      if (mixBtn) mixBtn.disabled = true;
      ftContentLog(`✅ 脚本已落盘 · ${res.job.job_id}`);
      ftContentLog(`分镜 ${(res.job.videos?.[0]?.image_prompts || []).length} 条 · 可启动 Grok`);
      showToast('脚本分镜已生成', 'success');
    } catch (e) {
      ftContentLog(`❌ ${e.message || e}`);
      showToast(e.message || '生成失败', 'error');
    }
  }

  async function ftContentStart() {
    if (!FT_CONTENT_JOB?.job_id) {
      showToast('请先生成脚本分镜', 'warning');
      return;
    }
    const pipeline_mode = ftContentPipelineMode();
    const prompts = FT_CONTENT_JOB.videos?.[0]?.image_prompts || [];
    const btn = document.getElementById('ftContentStartBtn');
    if (btn) btn.disabled = true;
    ftContentLog(`🚀 提交 Grok 任务（${pipeline_mode === 'comfy_grok' ? '路径B 文生视频' : '路径A 文生图→图生视频'}）…`);
    try {
      const res = await api('foreign_trade_content_start', {
        job_id: FT_CONTENT_JOB.job_id,
        pipeline_mode,
        prompts,
      });
      if (!res?.success) throw new Error(res?.error || '启动失败');
      FT_CONTENT_JOB.pipeline_mode = pipeline_mode;
      FT_CONTENT_JOB.status = 'running';
      ftContentLog(`✅ 后台已启动 · 与 ASR 智能视频流共用 Grok 浏览器锁`);
      ftContentLog(`输出：${res.output_dir || ''}`);
      ftContentLog('请保持 Chrome/Grok 登录；可点「刷新状态」查看进度（每段约 1–3 分钟）');
      showToast('Grok 任务已启动', 'success');
      ftContentStartPolling();
    } catch (e) {
      ftContentLog(`❌ ${e.message || e}`);
      showToast(e.message || '启动失败', 'error');
      if (btn) btn.disabled = false;
    }
  }

  function ftContentStartPolling() {
    if (FT_CONTENT_POLL) clearInterval(FT_CONTENT_POLL);
    FT_CONTENT_POLL = setInterval(() => { ftContentRefresh(true); }, 12000);
    ftContentRefresh(true);
  }

  async function ftContentRefresh(silent) {
    let jobId = FT_CONTENT_JOB?.job_id;
    if (!jobId) {
      try { jobId = localStorage.getItem('ft-content-job-id') || ''; } catch (_) {}
    }
    if (!jobId) {
      if (!silent) showToast('暂无任务', 'warning');
      return;
    }
    try {
      const res = await api('foreign_trade_content_status', { job_id: jobId });
      if (!res?.success) throw new Error(res?.error || '状态读取失败');
      if (res.job) FT_CONTENT_JOB = { ...FT_CONTENT_JOB, ...res.job, job_id: jobId };
      ftSet('ftContentJobMeta', `Job：${jobId} · 素材目录 ${res.material_dir || ''}`);
      if (res.status_text) ftContentLog(res.status_text.replace(/\n/g, ' | '));
      ftContentRenderMedia(res);
      const mixBtn = document.getElementById('ftContentMixBtn');
      if (mixBtn) mixBtn.disabled = !res.ready_for_mix;
      const startBtn = document.getElementById('ftContentStartBtn');
      if (startBtn && res.done === 'success') startBtn.disabled = false;
      if (res.done) {
        if (FT_CONTENT_POLL) { clearInterval(FT_CONTENT_POLL); FT_CONTENT_POLL = null; }
        if (res.done === 'success') {
          ftContentLog('✅ 素材就绪，可点「前往混剪合成」');
          if (!silent) showToast('Grok 素材已完成', 'success');
        } else if (!silent) {
          showToast(`任务结束：${res.done}`, 'warning');
        }
      }
    } catch (e) {
      if (!silent) {
        ftContentLog(`❌ 刷新失败：${e.message || e}`);
        showToast(e.message || '刷新失败', 'error');
      }
    }
  }

  async function ftContentGoMix() {
    // 混剪合成终点 = AI矩阵混剪（与智能视频流一致）
    ftContentLog('跳转 AI矩阵混剪：选素材目录 → 配 BGM/字幕 → 一键出 mp4');
    const materialDir = FT_CONTENT_JOB?.output_dir || '';
    if (materialDir) {
      try { localStorage.setItem('ft-content-material-dir', materialDir); } catch (_) {}
      // 兼容混剪页可能读取的素材路径提示
      try { localStorage.setItem('fast_mix_pref_material_dir', `${materialDir}/video_1`); } catch (_) {}
    }
    try {
      if (typeof switchTab === 'function') await switchTab('ai-fast-mix');
      else if (typeof switchSubTab === 'function') await switchSubTab('content-acquisition', 'ai-fast-mix');
      if (typeof window.loadSingleTabHtml === 'function') {
        try { await window.loadSingleTabHtml('ai-fast-mix'); } catch (_) {}
      }
      showToast(materialDir ? `请在混剪中选择：${materialDir}/video_1` : '已打开混剪页', 'success');
    } catch (e) {
      showToast('请手动打开「AI矩阵混剪」页签，素材目录见日志', 'warning');
      ftContentLog(`混剪跳转失败：${e.message || e}；请手动打开 ai-fast-mix`);
    }
  }

  // ── 小芋独立审计面板（F-audit 2026-09-24）──────────────────
  const XY_CAT_STYLE = {
    'E1_失约': { color: '#fca5a5', label: '🦂 E1 失约无招呼' },
    'E2_假雷误报': { color: '#f0abfc', label: '🎭 E2 假雷/误报' },
    'E3_权威源倒置': { color: '#fcd34d', label: '👑 E3 权威源倒置' },
    'E4_凭印象销项': { color: '#fdba74', label: '📝 E4 凭印象销项' },
    'E5_流程缺环': { color: '#93c5fd', label: '🔧 E5 流程缺环' },
  };

  async function ftLoadXiaoyuAudit() {
    const box = document.getElementById('xyAuditBody');
    const sel = document.getElementById('xyAuditDate');
    if (!box) return;
    try {
      if (!sel.options.length) {
        const hr = await fetch('/api/foreign-trade/xiaoyu-audit/history').then(r => r.json());
        (hr.files || []).forEach(f => {
          const o = document.createElement('option');
          o.value = f.date;
          o.textContent = `${f.date}（失误${f.incidents}/动作${f.external}）`;
          sel.appendChild(o);
        });
      }
      const date = sel.value || '';
      const res = await fetch(`/api/foreign-trade/xiaoyu-audit/latest${date ? `?date=${date}` : ''}`).then(r => r.json());
      if (res?.error) {
        safeSetHTML(box, `<span style="color:#fda4af">${res?.error || '审计报告不可用'}</span>`);
        return;
      }

      const inc = res.incidents || [];
      const acts = res.external_actions || [];
      const promises = res.promises_for_followup || [];
      const overdue = res.overdue_promises || [];
      const nHuige = acts.filter(a => a.actor === '辉哥亲手').length;
      let html = `<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px">
        <span style="background:#1e293b;border-radius:6px;padding:3px 9px">📋 记录 <b>${res.total_records}</b></span>
        <span style="background:${inc.length ? '#451a1a' : '#0f2a1d'};color:${inc.length ? '#fca5a5' : '#86efac'};border-radius:6px;padding:3px 9px">⚠️ 归并失误 <b>${inc.length}</b> 起</span>
        <span style="background:${overdue.length ? '#451a1a' : '#1e293b'};color:${overdue.length ? '#fca5a5' : '#cbd5e1'};border-radius:6px;padding:3px 9px">🚨 到期未核销 <b>${overdue.length}</b></span>
        <span style="background:#1e293b;border-radius:6px;padding:3px 9px">📤 对外动作 <b>${acts.length}</b>（🟢辉哥亲手 ${nHuige} / 🟡待核 ${acts.length - nHuige}）</span>
        <span style="background:#1e293b;border-radius:6px;padding:3px 9px">⏰ 新承诺 <b>${promises.length}</b></span>
      </div>`;

      if (overdue.length) {
        html += '<div style="margin-bottom:10px;border:1px solid rgba(248,113,113,.4);border-radius:8px;padding:8px 10px;background:rgba(69,26,26,.35)">';
        html += '<b style="color:#fca5a5">🚨 承诺到期未核销（E1 失约事前拦截，机器只汇编证据，小芋人工关单）</b>';
        overdue.forEach(o => {
          const who = o.ours ? '我方承诺' : '对方承诺';
          const ev = o.evidence_today || [];
          html += `<div style="margin-top:6px;color:#fecaca">${ev.length ? '🟡' : '🔴'} [${who}·逾期${o.days_overdue}天·应兑现 ${o.due}] ${o.subject}</div>`;
          ev.forEach(e => { html += `<div style="color:#94a3b8;margin-left:16px">· 证据候选：${e}</div>`; });
        });
        html += '</div>';
      }

      if (inc.length) {
        html += '<div style="margin-bottom:10px">';
        inc.forEach(g => {
          const st = XY_CAT_STYLE[g.category] || { color: '#e2e8f0', label: g.category };
          html += `<div style="border-left:3px solid ${st.color};padding:6px 10px;margin-bottom:6px;background:rgba(255,255,255,.03);border-radius:0 6px 6px 0">
            <b style="color:${st.color}">${st.label} · ${g.name}</b>`;
          (g.records || []).forEach(r => {
            html += `<div style="color:#94a3b8;margin-top:3px"><span style="color:#64748b">${(r.at || '').slice(11, 16)}</span> ${r.subject}</div>`;
          });
          html += '</div>';
        });
        html += '</div>';
      } else {
        html += '<div style="color:#86efac;margin-bottom:10px">✅ 该日无归并失误事件</div>';
      }

      if (acts.length) {
        html += '<details style="margin-bottom:8px"><summary style="cursor:pointer;color:#7dd3fc">📤 对外动作授权归属明细（' + acts.length + '）</summary>';
        acts.forEach(a => {
          const ok = a.actor === '辉哥亲手';
          html += `<div style="margin-top:5px;color:#cbd5e1">${ok ? '🟢' : '🟡'} <span style="color:#64748b">${(a.at || '').slice(11, 16)}</span> <b>${a.actor}</b>：${a.subject}</div>`;
        });
        html += '</details>';
      }
      if (promises.length) {
        html += '<details><summary style="cursor:pointer;color:#fbbf24">⏰ 承诺追踪（' + promises.length + '，到期前小芋核销）</summary>';
        promises.forEach(p => {
          html += `<div style="margin-top:5px;color:#cbd5e1"><span style="color:#64748b">${(p.at || '').slice(11, 16)}</span> ${p.subject}</div>`;
        });
        html += '</details>';
      }
      html += `<div style="color:#475569;margin-top:8px;font-size:10px">审计人：小芋 · 生成于 ${res.audited_at || ''} ｜ 判定规则：起草≠发送，无明文发送主语一律标🟡待核</div>`;
      safeSetHTML(box, html);
    } catch (e) {
      safeSetHTML(box, `<span style="color:#fda4af">审计面板加载失败：${e.message}</span>`);
    }
  }
  document.addEventListener('change', (e) => {
    if (e.target && e.target.id === 'xyAuditDate') ftLoadXiaoyuAudit();
  });
  window.ftLoadXiaoyuAudit = ftLoadXiaoyuAudit;

  window.initForeignTradeGrowthTab = initForeignTradeGrowthTab;
  window.ftSelectStage = ftSelectStage;
  window.ftSaveTask = ftSaveTask;
  window.ftAddFeedback = ftAddFeedback;
  window.ftAddMemory = ftAddMemory;
  window.ftLoadMemory = ftLoadMemory;
  window.ftLoadCrm = ftLoadCrm;
  window.ftCrmAdd = ftCrmAdd;
  window.ftCrmUpdate = ftCrmUpdate;
  window.ftLoadOperationsDashboard = ftLoadOperationsDashboard;
  window.ftRefreshNetworkGate = ftRefreshNetworkGate;
  window.ftSwitchFlow = ftSwitchFlow;
  window.ftContentPrepare = ftContentPrepare;
  window.ftContentStart = ftContentStart;
  window.ftContentRefresh = ftContentRefresh;
  window.ftContentGoMix = ftContentGoMix;
  window.ftLoadSocialOps = ftLoadSocialOps;
  window.ftRenderSocialHistory = ftRenderSocialHistory;
  window.ftSaveSocialPlan = ftSaveSocialPlan;
  window.ftAddSocialRecord = ftAddSocialRecord;
  window.ftLoadProfitNative = ftLoadProfitNative;
  window.ftReloadProfitCurrent = ftReloadProfitCurrent;
  window.ftLoadSocialPatrolNative = ftLoadSocialPatrolNative;
  window.ftHandoffLeadToCrm = ftHandoffLeadToCrm;
  window.ftDealCalcRun = ftDealCalcRun;
  window.ftQuoteFillLadder = ftQuoteFillLadder;
  window.ftQuoteDraft = ftQuoteDraft;
  window.ftQuoteMarkSent = ftQuoteMarkSent;
  window.ftLoadMoneyBoard = ftLoadMoneyBoard;
  window.ftSetGlobalProduct = ftSetGlobalProduct;
  window.ftOnSocialFilterChange = ftOnSocialFilterChange;
  window.ftSocialGoPage = ftSocialGoPage;
  window.ftOpenProfit = function (key) {
    const map = { drip: 'drip', cutting_disc: 'cutting_disc', driver_bit: 'driver_bit', uqd: 'uqd' };
    const k = map[key] || key || 'uqd';
    ftSwitchFlow('selection');
    ftSetGlobalProduct(k);
  };

window.destroyForeignTradeGrowthTab = function() {
    try { if (typeof FT_CONTENT_POLL !== 'undefined' && FT_CONTENT_POLL) { clearInterval(FT_CONTENT_POLL); clearTimeout(FT_CONTENT_POLL); FT_CONTENT_POLL = null; } } catch(e) {}
    try { if (typeof window.FT_CONTENT_POLL !== 'undefined' && window.FT_CONTENT_POLL) { clearInterval(window.FT_CONTENT_POLL); clearTimeout(window.FT_CONTENT_POLL); window.FT_CONTENT_POLL = null; } } catch(e) {}
};
})();
