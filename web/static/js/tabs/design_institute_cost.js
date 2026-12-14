/* ==========================================================================
 * 8900 设计院造价师 —— 多业态全过程造价前端控制器 (Phase 8A)
 * 严格零回归：完全独立命名空间 window.di*，不触碰其余 4 个工作区状态
 * ========================================================================== */
(function () {
  'use strict';

  const DI_STATE = {
    initialized: false,
    meta: null,
    lastEstimate: null,
    lastLimit: null,
    lastCompareIds: [],
    schemes: [],
  };

  const HANDOVER_CHECKLIST_TEXT = `【工程造价自动化算量 CAD 交图要求清单】

一、文件格式与导出红线（必满足）
1. 原始矢量 DWG/DXF：不接受扫描件 PDF、照片或图片嵌入的“伪矢量图”。
2. 天正 / 探索者 / PKPM 必须转 T3：交付前统一“图形导出 → 转 T3 格式”（AutoCAD 2010-2013 DWG），确保柱、墙、门窗等自定义对象可读。
3. 绑定外部参照（Xref）：使用 ETRANSMIT 打包或将所有 Xref 绑定（Bind/Insert），严禁缺底图。
4. 保留原生文字与块体：严禁把标注文字、钢筋符号炸碎为曲线/线段；严禁整图合并成单块或全炸成散线。
5. 字体规范：优先国标常用字体（tssdeng.shx / hztxt.shx / 宋体），特殊字体随图打包，避免钢筋符号乱码。

二、图纸专业与目录清单（按单体/专业分文件夹）
[建施] 建筑设计总说明、室内外装修做法表、门窗表（编号与平面图100%一致）、各层平面/立面/剖面/楼梯大样
[结施] 结构设计总说明（含层高表、各层混凝土标号、抗震等级、未注板厚）、基础平面及大样、柱/剪力墙/梁/板平法施工图及柱表/连梁表、楼梯配筋图
[安装] 给排水、消防、电气、暖通系统图、平面图及主要设备材料表（如涉及全专业）

三、制图与图层规范（高自动化推荐项，自动化率可达 85%~95%）
1. 1:1 真实毫米（mm）比例绘制，平面图不随意局部缩放。
2. 按构件规范分图层（严禁全画在 0 层）：轴线、柱、剪力墙、梁、板、砌体墙、门窗、尺寸标注、平法文字独立分层。
3. 各楼层完整保留轴网与轴号且统一基点（如 1/A 轴交点），标明建筑标高与结构标高差值。
4. 多图合一 DWG 每张子图须有独立闭合图框及清晰图名（如“三层梁平法施工图”）。
5. 柱/剪力墙用闭合多段线，梁边线连续收口到柱/墙边，平法标注就近放置。

四、交付前 1 分钟自检表
[ ] 天正图纸已转 T3，无代理对象丢失？
[ ] 外部参照已绑定/打包，独立电脑打开不缺底图？
[ ] 钢筋符号与中文标注无问号乱码？
[ ] 结构总说明、门窗表、装修做法表齐全且为可复制文字？
[ ] 文件已按“单体 → 建筑/结构/安装”分好目录？`;

  function _esc(v) {
    return typeof window.escapeHtml === 'function'
      ? window.escapeHtml(v)
      : String(v ?? '').replace(/[&<>"']/g, s => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[s]));
  }

  function _setHtml(el, html) {
    if (!el) return;
    if (typeof window.safeSetHTML === 'function') {
      window.safeSetHTML(el, html);
    } else {
      el.innerHTML = html;
    }
  }

  function _toast(msg, type) {
    if (typeof window.showToast === 'function') {
      window.showToast(msg, type || 'success');
    }
  }

  function _fmtMoney(v) {
    const n = Number(v) || 0;
    return n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function _fmtWan(v) {
    const n = (Number(v) || 0) / 10000;
    return n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function _sourceBadgeHtml(tag) {
    const t = String(tag || '');
    if (t.includes('图纸实算')) {
      return '<span style="display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;background:#dcfce7;color:#15803d;border:1px solid #86efac;">' + _esc(t) + '</span>';
    }
    if (t.includes('官方指标')) {
      return '<span style="display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;background:#ccfbf1;color:#0f766e;border:1px solid #5eead4;">' + _esc(t) + '</span>';
    }
    if (t.includes('其他费')) {
      return '<span style="display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;background:#e0f2fe;color:#0369a1;border:1px solid #7dd3fc;">' + _esc(t) + '</span>';
    }
    if (t.includes('预备费')) {
      return '<span style="display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;background:#fef3c7;color:#b45309;border:1px solid #fcd34d;">' + _esc(t) + '</span>';
    }
    if (t.includes('人工录入')) {
      return '<span style="display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;background:#ede9fe;color:#6d28d9;border:1px solid #c4b5fd;">' + _esc(t) + '</span>';
    }
    return '<span style="display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;background:#f1f5f9;color:#475569;border:1px solid #cbd5e1;">' + _esc(t || '[业态指标兜底]') + '</span>';
  }

  function _populateSelect(selId, items, valueKey, labelFn) {
    const sel = document.getElementById(selId);
    if (!sel) return;
    const opts = (items || []).map(it =>
      `<option value="${_esc(it[valueKey])}">${_esc(labelFn(it))}</option>`
    ).join('');
    _setHtml(sel, opts);
  }

  function _renderHandoverChecklist() {
    const box = document.getElementById('di-handover-checklist-view');
    if (!box) return;
    const html = HANDOVER_CHECKLIST_TEXT.split('\n').map(line => {
      if (line.startsWith('【')) {
        return `<div style="font-weight:800;font-size:13.5px;color:#0f766e;margin-bottom:6px;">${_esc(line)}</div>`;
      }
      if (/^[一二三四]、/.test(line)) {
        return `<div style="font-weight:700;color:#0f172a;margin-top:8px;margin-bottom:2px;">${_esc(line)}</div>`;
      }
      if (!line.trim()) return '<div style="height:4px;"></div>';
      return `<div>${_esc(line)}</div>`;
    }).join('');
    _setHtml(box, html);
  }

  window.initDesignInstituteTab = async function () {
    _renderHandoverChecklist();
    window.diCalcEpc();
    if (DI_STATE.initialized && DI_STATE.meta) {
      return;
    }
    try {
      const r = await fetch('/api/design_institute/meta');
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '加载元数据失败');
      DI_STATE.meta = d;
      DI_STATE.initialized = true;

      const badge = document.getElementById('di-indicator-badge');
      if (badge) {
        badge.textContent = `${d.indicator_version || 'SC-CD'} · ${(d.business_types || []).length}大业态 · ${(d.real_projects || []).length}个实算项目可导入`;
      }

      _populateSelect('di-est-business', d.business_types, 'key', it => `${it.icon || ''} ${it.label} (${it.benchmark_range})`);
      _populateSelect('di-lim-business', d.business_types, 'key', it => `${it.icon || ''} ${it.label}`);
      _populateSelect('di-ind-business', d.business_types, 'key', it => `${it.icon || ''} ${it.label}`);
      _populateSelect('di-case-business', d.business_types, 'key', it => `${it.icon || ''} ${it.label}`);
      _populateSelect('di-tc-business', d.business_types, 'key', it => `${it.icon || ''} ${it.label}`);
      _populateSelect('di-est-structure', d.structures, 'key', it => `${it.label} (×${it.factor})`);
      _populateSelect('di-est-grade', d.grades, 'key', it => `${it.label} (×${it.factor})`);
      _populateSelect('di-est-region', d.regions, 'key', it => `${it.label} (×${it.factor})`);

      const jobItems = [{ job_id: '', label: '— 不绑定（纯参数/业态指标估算）—' }].concat(
        (d.real_projects || []).map(p => ({
          job_id: String(p.job_id),
          label: `#${p.job_id} ${p.job_name} (${p.building_area}m² · 砼${p.concrete_m3}m³${p.rebar_t > 0 ? ' · 钢' + p.rebar_t + 't' : ''})`,
        }))
      );
      _populateSelect('di-est-job', jobItems, 'job_id', it => it.label);
      _populateSelect('di-lim-job', jobItems, 'job_id', it => it.label);
      _populateSelect('di-tc-job', jobItems, 'job_id', it => it.label);
      if ((d.real_projects || []).length) {
        const tcJobSel = document.getElementById('di-tc-job');
        if (tcJobSel) {
          tcJobSel.value = String(d.real_projects[0].job_id);
          window.diOnTcJobChange();
        }
      }

      window.diOnBusinessChange();
      _renderOfficialStandards(d.official_standards, d.chengdu_live_prices);
      await window.diRunEstimate();
      await window.diLoadSchemes();
      await window.diLoadPortals();
    } catch (err) {
      _toast('设计院模块初始化失败: ' + (err.message || err), 'error');
    }
  };

  window.diToggleStandardsPanel = function () {
    const el = document.getElementById('di-standards-detail');
    if (!el) return;
    el.style.display = el.style.display === 'none' ? 'block' : 'none';
  };

  function _renderOfficialStandards(standards, livePrices) {
    const sumEl = document.getElementById('di-basis-summary');
    const detEl = document.getElementById('di-standards-detail');
    const ev = (livePrices && livePrices.evidence) || {};
    const mats = ev.materials || {};
    const c30 = mats.concrete_c30;
    const rb = mats.rebar_hrb400e;
    if (sumEl) {
      const priceTxt = ev.live_connected
        ? `${ev.period_no}（C30商砼 ¥${c30 ? c30.info_price_yuan : '-'} / HRB400E钢筋 ¥${rb ? rb.info_price_yuan : '-'}）`
        : (ev.period_no || '未接入本机信息价');
      sumEl.textContent = `${(standards || []).length} 部国家/四川官方文件 + ${priceTxt}`;
    }
    if (detEl && Array.isArray(standards)) {
      const listHtml = standards.map(s =>
        `<div style="margin-bottom:4px;"><strong>【${_esc(s.code)}】</strong>${_esc(s.title)} — <span style="color:#475569;">${_esc(s.scope)}</span> <span style="color:#64748b;">(${_esc(s.issuer)})</span></div>`
      ).join('');
      const matLines = [];
      if (c30) matLines.push(`• 砼综合单价 ¥${c30.composite_yuan}/m³（${c30.basis}）`);
      if (rb) matLines.push(`• 钢筋综合单价 ¥${rb.composite_yuan}/t（${rb.basis}）`);
      const matHtml = matLines.length
        ? `<div style="margin-top:6px;padding:6px 10px;background:#ffffff;border:1px solid #bbf7d0;border-radius:6px;color:#166534;"><strong>本机成都信息价实时派生（mode=ro 只读）：</strong><br/>${matLines.map(x => _esc(x)).join('<br/>')}</div>`
        : '';
      _setHtml(detEl, listHtml + matHtml);
    }
  }

  window.diOnBusinessChange = function () {
    const key = document.getElementById('di-est-business')?.value;
    const noteEl = document.getElementById('di-est-business-note');
    if (!noteEl || !DI_STATE.meta) return;
    const b = (DI_STATE.meta.business_types || []).find(x => x.key === key);
    if (b) {
      noteEl.textContent = `区间参考：${b.benchmark_range}｜基准砼 ${b.concrete_m3_per_m2} m³/m² · 钢 ${b.steel_kg_per_m2} kg/m²｜${b.note}`;
    }
  };

  window.diOnJobSelect = function () {
    const jid = document.getElementById('di-est-job')?.value;
    if (!jid || !DI_STATE.meta) return;
    const proj = (DI_STATE.meta.real_projects || []).find(p => String(p.job_id) === String(jid));
    if (proj && proj.building_area > 0) {
      const areaEl = document.getElementById('di-est-area');
      if (areaEl) areaEl.value = proj.building_area;
      const nameEl = document.getElementById('di-est-scheme-name');
      if (nameEl && !nameEl.value.trim()) {
        nameEl.value = `实算关联-#${proj.job_id} ${proj.job_name}`;
      }
    }
  };

  window.diOnLimitJobChange = function () {
    const jid = document.getElementById('di-lim-job')?.value;
    if (!jid || !DI_STATE.meta) return;
    const proj = (DI_STATE.meta.real_projects || []).find(p => String(p.job_id) === String(jid));
    if (proj && proj.building_area > 0) {
      const areaEl = document.getElementById('di-lim-area');
      if (areaEl) areaEl.value = proj.building_area;
    }
  };

  function _collectEstimatePayload() {
    const prepPct = parseFloat(document.getElementById('di-est-prep')?.value || '5');
    const escPct = parseFloat(document.getElementById('di-est-esc')?.value || '0');
    const equipWan = parseFloat(document.getElementById('di-est-equip-wan')?.value || '0');
    const loanRatioPct = parseFloat(document.getElementById('di-est-loan-ratio')?.value || '0');
    const loanRatePct = parseFloat(document.getElementById('di-est-loan-rate')?.value || '4.5');
    return {
      business_type: document.getElementById('di-est-business')?.value || 'residential',
      building_area: parseFloat(document.getElementById('di-est-area')?.value || '10000'),
      underground_area: parseFloat(document.getElementById('di-est-ug-area')?.value || '0') || 0,
      underground_type: document.getElementById('di-est-ug-type')?.value || 'normal_basement',
      structure_type: document.getElementById('di-est-structure')?.value || 'frame',
      grade: document.getElementById('di-est-grade')?.value || 'normal',
      region: document.getElementById('di-est-region')?.value || 'chengdu',
      job_id: document.getElementById('di-est-job')?.value || null,
      main_structure_mode: document.getElementById('di-est-main-mode')?.value || 'auto',
      other_fee_discount: parseFloat(document.getElementById('di-est-discount')?.value || '1'),
      preparatory_rate: (isNaN(prepPct) ? 5 : prepPct) / 100.0,
      price_escalation_rate: (isNaN(escPct) ? 0 : escPct) / 100.0,
      equipment_cost: (isNaN(equipWan) ? 0 : equipWan) * 10000.0,
      loan_ratio: (isNaN(loanRatioPct) ? 0 : loanRatioPct) / 100.0,
      loan_interest_rate: (isNaN(loanRatePct) ? 4.5 : loanRatePct) / 100.0,
      construction_years: parseInt(document.getElementById('di-est-years')?.value || '2', 10) || 2,
      scheme_name: (document.getElementById('di-est-scheme-name')?.value || '').trim(),
    };
  }

  window.diRunEstimate = async function () {
    const payload = _collectEstimatePayload();
    try {
      const r = await fetch('/api/design_institute/estimate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '估算失败');
      DI_STATE.lastEstimate = d;
      _renderEstimateResult(d);
    } catch (err) {
      _toast('测算失败: ' + (err.message || err), 'error');
    }
  };

  function _renderEstimateResult(d) {
    const kpi = d.kpi || {};
    const area = Number(d.input?.total_area || d.input?.building_area || 1) || 1;
    const setTxt = (id, t) => { const el = document.getElementById(id); if (el) el.textContent = t; };
    setTxt('di-kpi-total', `¥ ${_fmtWan(kpi.total_invest)} 万`);
    setTxt('di-kpi-total-unit', `综合单方 ¥ ${_fmtMoney(kpi.total_unit)} / m²（总建面 ${area.toLocaleString()} m²）`);
    setTxt('di-kpi-eng', `¥ ${_fmtWan(kpi.engineering_cost)} 万`);
    setTxt('di-kpi-eng-unit', `建安单方 ¥ ${_fmtMoney(kpi.engineering_unit)} / m²`);
    setTxt('di-kpi-other-prep', `¥ ${_fmtWan((kpi.other_fee || 0) + (kpi.preparatory_fee || 0) + (kpi.interest_fee || 0))} 万`);
    setTxt('di-kpi-other-prep-sub', `其他费 ¥${_fmtWan(kpi.other_fee)}万 · 预备 ¥${_fmtWan(kpi.preparatory_fee)}万${kpi.interest_fee > 0 ? ' · 息 ¥' + _fmtWan(kpi.interest_fee) + '万' : ''}`);
    setTxt('di-kpi-metrics', `砼 ${kpi.concrete_index} · 钢 ${kpi.steel_index}`);
    setTxt('di-kpi-range', `参考区间：${kpi.benchmark_range || '—'} · 模板 ${kpi.formwork_index}`);

    // 专业成本构成占比条
    const chartCard = document.getElementById('di-breakdown-chart-card');
    const barEl = document.getElementById('di-breakdown-bar');
    const legEl = document.getElementById('di-breakdown-legend');
    const chart = d.cost_breakdown_chart || [];
    if (chartCard && barEl && legEl && chart.length) {
      chartCard.style.display = 'block';
      _setHtml(barEl, chart.map(c => `<div title="${_esc(c.label)} ${c.pct}%" style="width:${c.pct}%;background:${_esc(c.color)};height:100%;"></div>`).join(''));
      _setHtml(legEl, chart.map(c => `<span style="display:inline-flex;align-items:center;gap:4px;"><span style="width:10px;height:10px;border-radius:2px;background:${_esc(c.color)};display:inline-block;"></span>${_esc(c.label)} <strong>${c.pct}%</strong> (¥${_fmtWan(c.amount)}万)</span>`).join(''));
    }

    const warnBox = document.getElementById('di-est-warnings');
    if (warnBox) {
      const ws = d.warnings || [];
      if (ws.length) {
        warnBox.style.display = 'block';
        _setHtml(
          warnBox,
          `<div style="background:#fffbeb;border:1px solid #fde68a;color:#92400e;border-radius:10px;padding:10px 14px;font-size:12px;line-height:1.6;">
            <strong>⚠️ 透明口径提示：</strong><br/>${ws.map(w => '• ' + _esc(w)).join('<br/>')}
          </div>`
        );
      } else {
        warnBox.style.display = 'none';
      }
    }

    const rows = [];
    (d.part1_engineering?.items || []).forEach(it => {
      rows.push(`<tr>
        <td style="font-weight:600;color:#0f766e;">一、工程费用</td>
        <td style="font-weight:600;">${_esc(it.label)}</td>
        <td style="text-align:right;font-family:monospace;">${_fmtMoney(it.unit_price)}</td>
        <td style="text-align:right;font-family:monospace;font-weight:700;">${_fmtMoney(it.amount)}</td>
        <td style="text-align:center;">${_sourceBadgeHtml(it.source_tag)}</td>
        <td style="font-size:12px;color:#64748b;">${_esc(it.note)}</td>
      </tr>`);
    });
    rows.push(`<tr style="background:#f0fdf4;font-weight:700;">
      <td colspan="2">小计：第一部分 工程费用（建安工程费）</td>
      <td style="text-align:right;font-family:monospace;">${_fmtMoney(d.part1_engineering?.unit_subtotal)}</td>
      <td style="text-align:right;font-family:monospace;">${_fmtMoney(d.part1_engineering?.subtotal)}</td>
      <td style="text-align:center;">—</td>
      <td style="font-size:12px;color:#15803d;">占比 ${kpi.total_invest ? ((kpi.engineering_cost / kpi.total_invest) * 100).toFixed(1) : '0.0'}%</td>
    </tr>`);

    (d.part2_other_fees?.items || []).forEach(it => {
      const refBadge = it.doc_ref
        ? `<span style="display:inline-block;margin-right:4px;padding:1px 6px;border-radius:4px;font-size:10.5px;font-weight:700;background:#e0f2fe;color:#0369a1;">${_esc(it.doc_ref)}</span>`
        : '';
      rows.push(`<tr>
        <td style="font-weight:600;color:#0369a1;">二、其他费用</td>
        <td>${_esc(it.label)}</td>
        <td style="text-align:right;font-family:monospace;">${_fmtMoney(it.amount / area)}</td>
        <td style="text-align:right;font-family:monospace;">${_fmtMoney(it.amount)}</td>
        <td style="text-align:center;">${_sourceBadgeHtml(it.source_tag)}</td>
        <td style="font-size:12px;color:#475569;">${refBadge}${_esc(it.note)}</td>
      </tr>`);
    });
    rows.push(`<tr style="background:#f0f9ff;font-weight:700;">
      <td colspan="2">小计：第二部分 工程建设其他费用</td>
      <td style="text-align:right;font-family:monospace;">${_fmtMoney((d.part2_other_fees?.subtotal || 0) / area)}</td>
      <td style="text-align:right;font-family:monospace;">${_fmtMoney(d.part2_other_fees?.subtotal)}</td>
      <td style="text-align:center;">${_sourceBadgeHtml('[工程建设其他费]')}</td>
      <td style="font-size:12px;color:#0369a1;">综合费率 ${((d.part2_other_fees?.effective_rate || 0) * 100).toFixed(2)}%</td>
    </tr>`);

    const p3 = d.part3_preparatory || {};
    rows.push(`<tr style="background:#fffbeb;font-weight:700;">
      <td style="color:#b45309;">三、预备费</td>
      <td>基本预备费（${((p3.rate || 0) * 100).toFixed(1)}%）</td>
      <td style="text-align:right;font-family:monospace;">${_fmtMoney((p3.amount || 0) / area)}</td>
      <td style="text-align:right;font-family:monospace;">${_fmtMoney(p3.amount)}</td>
      <td style="text-align:center;">${_sourceBadgeHtml(p3.source_tag)}</td>
      <td style="font-size:12px;color:#92400e;">${_esc(p3.note)}</td>
    </tr>`);

    const p4 = d.part4_interest || {};
    rows.push(`<tr style="background:#f8fafc;font-weight:700;">
      <td style="color:#334155;">四、建设期利息</td>
      <td>建设期贷款利息（贷款 ${((p4.loan_ratio || 0) * 100).toFixed(0)}% · ${p4.construction_years || 2}年）</td>
      <td style="text-align:right;font-family:monospace;">${_fmtMoney((p4.amount || 0) / area)}</td>
      <td style="text-align:right;font-family:monospace;">${_fmtMoney(p4.amount)}</td>
      <td style="text-align:center;">${_sourceBadgeHtml(p4.source_tag || '[建设期利息]')}</td>
      <td style="font-size:12px;color:#475569;">${_esc(p4.note || '')}</td>
    </tr>`);

    rows.push(`<tr style="background:#0f172a;color:#ffffff;font-weight:800;">
      <td colspan="2">合计：建设项目总投资（一 + 二 + 三 + 四）</td>
      <td style="text-align:right;font-family:monospace;">${_fmtMoney(kpi.total_unit)}</td>
      <td style="text-align:right;font-family:monospace;">${_fmtMoney(kpi.total_invest)}</td>
      <td style="text-align:center;">全口径</td>
      <td style="font-size:12px;color:#99f6e4;">约 ${_fmtWan(kpi.total_invest)} 万元</td>
    </tr>`);

    _setHtml(document.getElementById('di-est-tbody'), rows.join(''));
  }

  window.diSaveCurrentScheme = async function () {
    const payload = _collectEstimatePayload();
    try {
      const r = await fetch('/api/design_institute/schemes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '保存失败');
      _toast(`方案已保存：#${d.id} ${d.scheme?.scheme_name || ''}`, 'success');
      await window.diLoadSchemes();
    } catch (err) {
      _toast('保存方案失败: ' + (err.message || err), 'error');
    }
  };

  window.diExportExcel = async function (extraSchemeIds) {
    const payload = _collectEstimatePayload();
    if (Array.isArray(extraSchemeIds) && extraSchemeIds.length >= 2) {
      payload.scheme_ids = extraSchemeIds;
    }
    try {
      const r = await fetch('/api/design_institute/export_excel', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `设计院全费用估算概算与方案比选书_${Date.now()}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2500);
      _toast('3-Sheet 估算概算 Excel 已导出', 'success');
    } catch (err) {
      _toast('导出 Excel 失败: ' + (err.message || err), 'error');
    }
  };

  window.diExportCompareExcel = function () {
    return window.diExportExcel(DI_STATE.lastCompareIds);
  };

  window.diRunLimitCheck = async function () {
    const totalWan = parseFloat(document.getElementById('di-lim-t-total-wan')?.value || '');
    const payload = {
      business_type: document.getElementById('di-lim-business')?.value || 'residential',
      building_area: parseFloat(document.getElementById('di-lim-area')?.value || '10000'),
      structure_type: document.getElementById('di-est-structure')?.value || 'frame',
      grade: document.getElementById('di-est-grade')?.value || 'normal',
      region: document.getElementById('di-est-region')?.value || 'chengdu',
      job_id: document.getElementById('di-lim-job')?.value || null,
      targets: {
        total_unit: document.getElementById('di-lim-t-total-unit')?.value || null,
        engineering_unit: document.getElementById('di-lim-t-eng-unit')?.value || null,
        concrete_index: document.getElementById('di-lim-t-concrete')?.value || null,
        steel_index: document.getElementById('di-lim-t-steel')?.value || null,
        formwork_index: document.getElementById('di-lim-t-formwork')?.value || null,
        total_invest: isNaN(totalWan) ? null : totalWan * 10000,
      },
    };
    try {
      const r = await fetch('/api/design_institute/limit_check', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '限额校核失败');
      DI_STATE.lastLimit = d;

      const titleEl = document.getElementById('di-lim-overall-title');
      const subEl = document.getElementById('di-lim-overall-sub');
      const cnt = d.counts || {};
      if (titleEl) {
        const txtMap = { pass: '全项达标（满足限额设计红线）', warn: '存在黄灯预警项（超标 ≤5%，建议优化）', fail: '存在红灯超限项（超标 >5%，必须调整方案）', skip: '未设定有效目标' };
        titleEl.textContent = `${d.overall_light || '⚪'} ${txtMap[d.overall] || d.overall}`;
      }
      if (subEl) {
        subEl.textContent = `🔴 红灯 ${cnt.fail || 0} · 🟡 黄灯 ${cnt.warn || 0} · 🟢 达标 ${cnt.pass || 0} · ⚪ 跳过 ${cnt.skip || 0}｜当前总投资 ¥${_fmtWan(d.total?.current)}万`;
      }

      const rowsHtml = (d.rows || []).map(row => {
        const bg = row.level === 'fail' ? '#fef2f2' : (row.level === 'warn' ? '#fffbeb' : (row.level === 'pass' ? '#f0fdf4' : '#ffffff'));
        const devStr = row.deviation == null ? '—' : `${row.deviation > 0 ? '+' : ''}${row.deviation}`;
        const ratioStr = row.target == null ? '—' : `${row.deviation_ratio > 0 ? '+' : ''}${(row.deviation_ratio * 100).toFixed(1)}%`;
        return `<tr style="background:${bg};">
          <td style="font-weight:700;">${_esc(row.label)} <span style="color:#64748b;font-weight:400;">(${_esc(row.unit)})</span></td>
          <td style="text-align:right;font-family:monospace;font-weight:700;">${row.current}</td>
          <td style="text-align:right;font-family:monospace;">${row.target == null ? '未设' : row.target}</td>
          <td style="text-align:right;font-family:monospace;">${_esc(devStr)}</td>
          <td style="text-align:right;font-family:monospace;font-weight:700;">${_esc(ratioStr)}</td>
          <td style="text-align:center;font-size:14px;">${_esc(row.light)}</td>
          <td style="text-align:center;">${_sourceBadgeHtml(row.source_tag)}</td>
        </tr>`;
      }).join('');
      _setHtml(document.getElementById('di-lim-tbody'), rowsHtml);

      const sugEl = document.getElementById('di-lim-suggestions');
      if (sugEl) sugEl.textContent = d.suggestion_text || '暂无建议';
      _toast('限额设计红线体检完成', d.overall === 'fail' ? 'error' : 'success');
    } catch (err) {
      _toast('限额校核失败: ' + (err.message || err), 'error');
    }
  };

  window.diCopyLimitSuggestions = async function () {
    const txt = document.getElementById('di-lim-suggestions')?.textContent || '';
    if (!txt.trim()) return;
    try {
      await navigator.clipboard.writeText(txt);
      _toast('优化建议单已复制到剪贴板', 'success');
    } catch (e) {
      _toast('复制失败，请手动选中复制', 'error');
    }
  };

  window.diLoadSchemes = async function () {
    try {
      const r = await fetch('/api/design_institute/schemes');
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '获取方案失败');
      DI_STATE.schemes = d.schemes || [];
      const tbody = document.getElementById('di-schemes-tbody');
      if (!tbody) return;
      if (!DI_STATE.schemes.length) {
        _setHtml(tbody, '<tr><td colspan="9" style="text-align:center;color:#64748b;padding:24px;">暂无已保存方案，可在「投资估算与设计概算」中保存，或点击右上角「一键生成演示比选组」</td></tr>');
        return;
      }
      const html = DI_STATE.schemes.map((s, idx) => `<tr>
        <td style="text-align:center;"><input type="checkbox" class="di-scheme-chk" value="${s.id}" ${idx < 2 ? 'checked' : ''} /></td>
        <td style="font-weight:700;color:#0f172a;">#${s.id} ${_esc(s.scheme_name)}</td>
        <td>${_esc(s.business_icon || '')} ${_esc(s.business_label)}</td>
        <td>${_esc(s.structure_label)} / ${_esc(s.grade_label)}</td>
        <td style="text-align:right;font-family:monospace;">${_fmtMoney(s.building_area)}</td>
        <td style="text-align:right;font-family:monospace;font-weight:700;color:#0f766e;">${_fmtMoney(s.total_invest)}</td>
        <td style="text-align:right;font-family:monospace;">${_fmtMoney(s.unit_total)}</td>
        <td style="text-align:right;font-family:monospace;font-size:12px;">${s.concrete_index} / ${s.steel_index}</td>
        <td style="text-align:center;"><button type="button" class="cs-btn-soft-red" style="padding:3px 8px;font-size:11px;" onclick="window.diDeleteScheme(${s.id})">删除</button></td>
      </tr>`).join('');
      _setHtml(tbody, html);
    } catch (err) {
      _toast('加载方案库失败: ' + (err.message || err), 'error');
    }
  };

  window.diDeleteScheme = async function (id) {
    try {
      const r = await fetch(`/api/design_institute/schemes/${id}`, { method: 'DELETE' });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '删除失败');
      _toast(`已删除方案 #${id}`, 'info');
      await window.diLoadSchemes();
    } catch (err) {
      _toast('删除失败: ' + (err.message || err), 'error');
    }
  };

  window.diSeedDemoSchemes = async function () {
    const demos = [
      { scheme_name: '方案A-住宅框架普通', business_type: 'residential', building_area: 12000, structure_type: 'frame', grade: 'normal', region: 'chengdu' },
      { scheme_name: '方案B-住宅框剪精装', business_type: 'residential', building_area: 12000, structure_type: 'frame_shear', grade: 'fine', region: 'chengdu' },
    ];
    try {
      for (const item of demos) {
        await fetch('/api/design_institute/schemes', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(item),
        });
      }
      await window.diLoadSchemes();
      await window.diRunCompare();
      _toast('已生成框架 vs 框剪精装对比方案组', 'success');
    } catch (err) {
      _toast('生成演示方案失败: ' + (err.message || err), 'error');
    }
  };

  window.diRunCompare = async function () {
    const ids = Array.from(document.querySelectorAll('.di-scheme-chk:checked')).map(el => parseInt(el.value, 10)).filter(Boolean);
    if (ids.length < 2 || ids.length > 4) {
      _toast('请勾选 2~4 个方案进行横向比选', 'error');
      return;
    }
    try {
      const r = await fetch('/api/design_institute/schemes/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scheme_ids: ids }),
      });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '比选失败');
      DI_STATE.lastCompareIds = ids;

      const card = document.getElementById('di-compare-result-card');
      if (card) card.style.display = 'block';
      const conc = document.getElementById('di-compare-conclusion');
      if (conc) conc.textContent = '💡 ' + (d.conclusion || '');

      const headCols = ['<th>核心指标</th>', '<th style="width:80px;">单位</th>'].concat(
        (d.table || []).map(c =>
          `<th style="text-align:right;${c.is_base ? 'background:#e0f2fe;color:#0369a1;' : ''}">${_esc(c.scheme_name)}${c.is_base ? ' <span class="cs-tag-blue">基准</span>' : ''}</th>`
        )
      );
      _setHtml(document.getElementById('di-compare-thead'), `<tr>${headCols.join('')}</tr>`);

      const bodyRows = (d.metrics || []).map(m => {
        const cells = (d.table || []).map(c => {
          const val = c.values?.[m.key] ?? 0;
          const deltaObj = c.deltas?.[m.key] || {};
          let diffHtml = '';
          if (!c.is_base) {
            const color = deltaObj.trend === 'down' ? '#15803d' : (deltaObj.trend === 'up' ? '#dc2626' : '#64748b');
            const sign = deltaObj.delta > 0 ? '+' : '';
            diffHtml = `<div style="font-size:11px;font-weight:700;color:${color};">${sign}${_fmtMoney(deltaObj.delta)} (${sign}${(deltaObj.ratio * 100).toFixed(2)}%)</div>`;
          }
          return `<td style="text-align:right;font-family:monospace;${c.is_base ? 'background:#f8fafc;font-weight:700;' : ''}"><div>${_fmtMoney(val)}</div>${diffHtml}</td>`;
        });
        return `<tr><td style="font-weight:700;">${_esc(m.label)}</td><td style="color:#64748b;">${_esc(m.unit)}</td>${cells.join('')}</tr>`;
      });
      _setHtml(document.getElementById('di-compare-tbody'), bodyRows.join(''));
    } catch (err) {
      _toast('方案比选失败: ' + (err.message || err), 'error');
    }
  };

  window.diCopyHandoverChecklist = async function () {
    try {
      await navigator.clipboard.writeText(HANDOVER_CHECKLIST_TEXT);
      _toast('CAD 交图要求清单已复制，可直接粘贴发微信/飞书', 'success');
    } catch (e) {
      _toast('复制失败，请手动选中复制', 'error');
    }
  };

  window.diPushToEpcBid = function () {
    const kpi = DI_STATE.lastEstimate?.kpi;
    const area = DI_STATE.lastEstimate?.input?.building_area;
    if (!kpi) {
      _toast('请先在左侧执行一次估算', 'info');
      return;
    }
    const baseWan = Number((kpi.engineering_cost / 10000).toFixed(2));
    const ctrlWan = Number((kpi.total_invest / 10000 * 1.05).toFixed(2));
    const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
    setVal('di-epc-base-cost', baseWan);
    setVal('di-epc-ctrl', ctrlWan);
    if (area) setVal('di-epc-area', area);
    window.switchCostSubTab('design_institute', 'bid_handover');
    window.diCalcEpc();
    _toast('已将当前估算底牌带入 EPC 投标测算器', 'success');
  };

  window.diCalcEpc = function () {
    const ctrl = parseFloat(document.getElementById('di-epc-ctrl')?.value || '0') || 0;
    const flt = parseFloat(document.getElementById('di-epc-float')?.value || '0') || 0;
    const baseCost = parseFloat(document.getElementById('di-epc-base-cost')?.value || '0') || 0;
    const optPct = parseFloat(document.getElementById('di-epc-opt-pct')?.value || '0') || 0;
    const overhead = parseFloat(document.getElementById('di-epc-overhead')?.value || '0') || 0;
    const area = parseFloat(document.getElementById('di-epc-area')?.value || '1') || 1;

    const bid = ctrl * (1 - flt / 100);
    const optSave = baseCost * (optPct / 100);
    const targetCost = baseCost - optSave + overhead;
    const profit = bid - targetCost;
    const rate = bid > 0 ? (profit / bid) * 100 : 0;

    const setTxt = (id, t) => { const el = document.getElementById(id); if (el) el.textContent = t; };
    setTxt('di-epc-bid-val', `¥ ${_fmtMoney(bid)} 万`);
    setTxt('di-epc-bid-unit', `单方 ¥ ${_fmtMoney((bid * 10000) / area)} / m²`);
    setTxt('di-epc-target-cost', `¥ ${_fmtMoney(targetCost)} 万`);
    setTxt('di-epc-opt-save', `设计优化省 ¥ ${_fmtMoney(optSave)} 万`);
    setTxt('di-epc-profit-val', `¥ ${_fmtMoney(profit)} 万`);
    setTxt('di-epc-profit-rate', `毛利率 ${rate.toFixed(2)}%`);

    const riskBadge = document.getElementById('di-epc-risk-badge');
    const profitCard = document.getElementById('di-epc-profit-card');
    if (riskBadge && profitCard) {
      if (rate >= 8) {
        riskBadge.textContent = '🟢 利润安全，可放心投标';
        profitCard.className = 'cs-kpi-card cs-kpi-green';
      } else if (rate >= 5) {
        riskBadge.textContent = '🟡 利润偏薄，须靠设计优化';
        profitCard.className = 'cs-kpi-card cs-kpi-amber';
      } else {
        riskBadge.textContent = '🔴 亏损/高危，严禁盲目下浮';
        profitCard.className = 'cs-kpi-card cs-kpi-red';
      }
    }
  };

  // =========================================================================
  // Phase 8C：4 大政府官方免费渠道与官方指标入库
  // =========================================================================
  window.diLoadPortals = async function () {
    try {
      const r = await fetch('/api/design_institute/portals');
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '加载官站失败');
      DI_STATE.portalsData = d;
      _renderPortalsOverview(d);
    } catch (err) {
      _toast('加载官方渠道失败: ' + (err.message || err), 'error');
    }
  };

  window.diSyncPortals = async function (singleKey) {
    const btn = document.getElementById('di-sync-all-portals-btn');
    if (btn) btn.disabled = true;
    _toast(singleKey ? `正在同步官方渠道 ${singleKey}...` : '正在同步全部 4 大政府官网...', 'info');
    try {
      const r = await fetch('/api/design_institute/portals/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(singleKey ? { portal_keys: [singleKey] } : {}),
      });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '同步失败');
      DI_STATE.portalsData = d;
      _renderPortalsOverview(d);
      const okCnt = (d.sync_results || []).filter(x => x.status === 'online').length;
      _toast(`同步完成：${okCnt}/${(d.sync_results || []).length} 个官网在线直连成功`, 'success');
    } catch (err) {
      _toast('同步失败: ' + (err.message || err), 'error');
    } finally {
      if (btn) btn.disabled = false;
    }
  };

  function _renderPortalsOverview(d) {
    const grid = document.getElementById('di-portals-cards-grid');
    if (grid) {
      const cards = (d.portals || []).map(p => {
        const st = p.sync || {};
        const badge = st.status === 'online'
          ? '<span style="background:#dcfce7;color:#15803d;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;">🟢 在线已同步</span>'
          : (st.status === 'browser_only'
            ? '<span style="background:#fef3c7;color:#b45309;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;">🟡 需浏览器直达</span>'
            : (st.status === 'error'
              ? '<span style="background:#fee2e2;color:#b91c1c;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;">🔴 连接异常</span>'
              : '<span style="background:#f1f5f9;color:#475569;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;">⚪ 未同步</span>'));
        const links = (p.direct_urls || []).map(u =>
          `<a href="${_esc(u.url)}" target="_blank" rel="noopener noreferrer" class="cs-btn-ghost" style="text-decoration:none;font-size:11px;padding:3px 8px;">↗ ${_esc(u.label)}</a>`
        ).join('');
        return `<div style="border:1px solid #e2e8f0;border-radius:10px;padding:12px;background:#f8fafc;display:flex;flex-direction:column;justify-content:space-between;gap:8px;">
          <div>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px;">
              <strong style="font-size:13.5px;color:#0f172a;">${_esc(p.icon || '')} ${_esc(p.name)}</strong>
              ${badge}
            </div>
            <div style="font-size:11px;color:#0f766e;font-weight:700;margin-bottom:4px;">${_esc(p.level)} · 缓存 ${st.item_count || 0} 条</div>
            <div style="font-size:11.5px;color:#475569;line-height:1.5;">${_esc(p.coverage)}</div>
            <div style="font-size:11px;color:#64748b;margin-top:5px;">${_esc(st.message || '')}${st.synced_at ? ' (' + _esc(window.fmtCostTime ? window.fmtCostTime(st.synced_at) : String(st.synced_at).replace('T', ' ')) + ')' : ''}</div>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
            <button type="button" class="cs-btn-soft-blue" style="font-size:11px;padding:3px 9px;" onclick="window.diSyncPortals('${_esc(p.key)}')">🔄 同步</button>
            ${links}
          </div>
        </div>`;
      }).join('');
      _setHtml(grid, cards);
    }

    window.diRenderPortalItems();

    const indBody = document.getElementById('di-custom-ind-tbody');
    if (indBody) {
      const list = d.custom_indicators || [];
      if (!list.length) {
        _setHtml(indBody, '<tr><td colspan="3" style="text-align:center;color:#64748b;padding:16px;">暂无已入库官方指标（当前使用默认经验基准）</td></tr>');
      } else {
        const html = list.map(it => `<tr style="${it.is_active ? 'background:#f0fdf4;' : ''}">
          <td>
            <div style="font-weight:700;color:#0f172a;">${_esc(it.business_type)} · ${_esc(it.doc_title)} ${it.is_active ? '<span class="cs-tag-teal" style="padding:1px 5px;font-size:10px;">已激活</span>' : ''}</div>
            <div style="font-size:11px;color:#64748b;">来源: ${_esc(it.source_portal)} ${it.publish_period ? '· ' + _esc(it.publish_period) : ''} · 砼${it.concrete_m3_per_m2}/钢${it.steel_kg_per_m2}</div>
          </td>
          <td style="text-align:right;font-family:monospace;font-weight:700;color:#0f766e;">¥${_fmtMoney(it.unit_total)}/m²</td>
          <td style="text-align:center;"><button type="button" class="cs-btn-soft-red" style="padding:2px 7px;font-size:11px;" onclick="window.diDeleteCustomIndicator(${it.id})">删除</button></td>
        </tr>`).join('');
        _setHtml(indBody, html);
      }
    }
  }

  window.diRenderPortalItems = function () {
    const tbody = document.getElementById('di-portal-items-tbody');
    if (!tbody || !DI_STATE.portalsData) return;
    const fk = document.getElementById('di-portal-filter')?.value || '';
    const items = (DI_STATE.portalsData.items || []).filter(it => !fk || it.portal_key === fk);
    if (!items.length) {
      _setHtml(tbody, '<tr><td colspan="3" style="text-align:center;color:#64748b;padding:20px;">暂无缓存条目，点击上方「一键同步全部 4 大官网」拉取最新公开造价动态</td></tr>');
      return;
    }
    const html = items.map(it => `<tr>
      <td><span class="cs-tag-blue" style="font-size:11px;">${_esc(it.portal_name || it.portal_key)}</span></td>
      <td><a href="${_esc(it.url)}" target="_blank" rel="noopener noreferrer" style="color:#0f172a;font-weight:600;text-decoration:none;">${_esc(it.title)} ↗</a></td>
      <td style="font-family:monospace;font-size:11.5px;color:#64748b;">${_esc(it.pub_date || '—')}</td>
    </tr>`).join('');
    _setHtml(tbody, html);
  };

  window.diSaveCustomIndicator = async function () {
    const payload = {
      business_type: document.getElementById('di-ind-business')?.value || 'residential',
      source_portal: document.getElementById('di-ind-portal')?.value || 'sc_jst',
      doc_title: (document.getElementById('di-ind-title')?.value || '').trim(),
      publish_period: (document.getElementById('di-ind-period')?.value || '').trim(),
      total_engineering_unit: parseFloat(document.getElementById('di-ind-unit')?.value || '0'),
      concrete_m3_per_m2: parseFloat(document.getElementById('di-ind-conc')?.value || '0'),
      steel_kg_per_m2: parseFloat(document.getElementById('di-ind-steel')?.value || '0'),
      formwork_m2_per_m2: parseFloat(document.getElementById('di-ind-fw')?.value || '0'),
      is_active: true,
    };
    try {
      const r = await fetch('/api/design_institute/indicators', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '入库失败');
      _toast('官方指标已入库并激活，估算页签已实时生效', 'success');
      await window.diLoadPortals();
      await window.diRunEstimate();
    } catch (err) {
      _toast('入库失败: ' + (err.message || err), 'error');
    }
  };

  window.diDeleteCustomIndicator = async function (id) {
    try {
      const r = await fetch(`/api/design_institute/indicators/${id}`, { method: 'DELETE' });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '删除失败');
      _toast('已删除自定义官方指标，恢复默认基准', 'info');
      await window.diLoadPortals();
      await window.diRunEstimate();
    } catch (err) {
      _toast('删除失败: ' + (err.message || err), 'error');
    }
  };

  window.diDownloadIndicatorTemplate = function () {
    window.open('/api/design_institute/indicators/template', '_blank');
  };

  window.diImportIndicatorCsv = async function (inputEl) {
    const file = inputEl?.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const r = await fetch('/api/design_institute/indicators/import_csv', { method: 'POST', body: fd });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '导入失败');
      _toast(`成功批量导入并激活 ${d.imported_count} 条官方指标`, 'success');
      await window.diLoadPortals();
      await window.diRunEstimate();
    } catch (err) {
      _toast('CSV 导入失败: ' + (err.message || err), 'error');
    } finally {
      inputEl.value = '';
    }
  };

  // =========================================================================
  // Phase 9：历史造价案例资产库与相似案例智能对标
  // =========================================================================
  window.diLoadCases = async function () {
    try {
      const r = await fetch('/api/design_institute/cases');
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '加载案例库失败');
      const tbody = document.getElementById('di-cases-tbody');
      if (!tbody) return;
      const list = d.cases || [];
      if (!list.length) {
        _setHtml(tbody, '<tr><td colspan="5" style="text-align:center;color:#64748b;padding:20px;">案例库为空，点击右上角「一键沉淀 8900 实算项目」或手工录入历史审结案例</td></tr>');
        return;
      }
      const html = list.map(c => `<tr>
        <td>
          <div style="font-weight:700;color:#0f172a;">${_esc(c.project_name)}</div>
          <div style="font-size:11px;color:#64748b;">${_esc(c.source_type)}</div>
        </td>
        <td><span class="cs-tag-blue" style="font-size:11px;">${_esc(c.business_type)}</span> <span style="font-size:11px;color:#475569;">${c.year}年</span></td>
        <td style="text-align:right;font-family:monospace;">${_fmtMoney(c.total_area)}</td>
        <td style="text-align:right;font-family:monospace;font-weight:700;color:#0f766e;">¥${_fmtMoney(c.unit_cost)}</td>
        <td style="text-align:center;"><button type="button" class="cs-btn-soft-red" style="padding:2px 7px;font-size:11px;" onclick="window.diDeleteCase(${c.id})">删除</button></td>
      </tr>`).join('');
      _setHtml(tbody, html);
    } catch (err) {
      _toast('加载案例库失败: ' + (err.message || err), 'error');
    }
  };

  window.diSeedCasesFromJobs = async function () {
    try {
      const r = await fetch('/api/design_institute/cases/seed_from_jobs', { method: 'POST' });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '沉淀失败');
      _toast(`已沉淀 ${d.seeded_count} 个 8900 实算项目至案例库`, 'success');
      await window.diLoadCases();
    } catch (err) {
      _toast('沉淀失败: ' + (err.message || err), 'error');
    }
  };

  window.diSaveManualCase = async function () {
    const payload = {
      project_name: (document.getElementById('di-case-name')?.value || '').trim(),
      business_type: document.getElementById('di-case-business')?.value || 'residential',
      structure_type: document.getElementById('di-case-structure')?.value || 'frame',
      total_area: parseFloat(document.getElementById('di-case-area')?.value || '0'),
      unit_cost: parseFloat(document.getElementById('di-case-unit')?.value || '0'),
      year: parseInt(document.getElementById('di-case-year')?.value || '2025', 10) || 2025,
      region: document.getElementById('di-case-region')?.value || 'chengdu',
    };
    try {
      const r = await fetch('/api/design_institute/cases', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '入库失败');
      _toast(`历史案例已入库：${d.case?.project_name || ''}`, 'success');
      await window.diLoadCases();
    } catch (err) {
      _toast('入库失败: ' + (err.message || err), 'error');
    }
  };

  window.diDeleteCase = async function (id) {
    try {
      const r = await fetch(`/api/design_institute/cases/${id}`, { method: 'DELETE' });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '删除失败');
      _toast(`已删除案例 #${id}`, 'info');
      await window.diLoadCases();
    } catch (err) {
      _toast('删除失败: ' + (err.message || err), 'error');
    }
  };

  window.diRunCaseBenchmark = async function () {
    const est = DI_STATE.lastEstimate;
    const payload = {
      business_type: est?.input?.business_type || document.getElementById('di-est-business')?.value || 'residential',
      total_area: est?.input?.total_area || parseFloat(document.getElementById('di-est-area')?.value || '10000'),
      structure_type: est?.input?.structure_type || 'frame',
      region: est?.input?.region || 'chengdu',
      year: 2026,
      current_unit_cost: est?.kpi?.engineering_unit || 0,
    };
    try {
      const r = await fetch('/api/design_institute/cases/benchmark', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '对标失败');
      const sumEl = document.getElementById('di-benchmark-summary');
      if (sumEl) sumEl.textContent = '💡 ' + (d.summary || '');
      const tbody = document.getElementById('di-benchmark-tbody');
      if (tbody) {
        const list = d.matches || [];
        if (!list.length) {
          _setHtml(tbody, '<tr><td colspan="5" style="text-align:center;color:#64748b;padding:20px;">暂无可对标历史案例</td></tr>');
        } else {
          _setHtml(tbody, list.map(m => `<tr>
            <td><strong>${_esc(m.project_name)}</strong> <span style="font-size:11px;color:#64748b;">(${m.year}年 · ${_esc(m.region)})</span></td>
            <td style="text-align:right;font-weight:700;color:#0f766e;">${m.similarity}%</td>
            <td style="text-align:right;font-family:monospace;">¥${_fmtMoney(m.raw_unit_cost)}</td>
            <td style="text-align:right;font-family:monospace;">×${m.adj_factor}</td>
            <td style="text-align:right;font-family:monospace;font-weight:700;color:#0369a1;">¥${_fmtMoney(m.adjusted_unit_cost)}</td>
          </tr>`).join(''));
        }
      }
      _toast('历史相似案例对标调差完成', 'success');
    } catch (err) {
      _toast('对标失败: ' + (err.message || err), 'error');
    }
  };

  // =========================================================================
  // Phase 10：招标控制价全专业补齐与宏业 N10 导入包
  // =========================================================================
  window.diOnTcJobChange = function () {
    const jid = document.getElementById('di-tc-job')?.value;
    if (!jid || !DI_STATE.meta) return;
    const proj = (DI_STATE.meta.real_projects || []).find(p => String(p.job_id) === String(jid));
    if (proj && proj.building_area > 0) {
      const areaEl = document.getElementById('di-tc-area');
      if (areaEl) areaEl.value = proj.building_area;
    }
  };

  function _collectTcPayload() {
    const provPct = parseFloat(document.getElementById('di-tc-prov-rate')?.value || '5');
    return {
      job_id: document.getElementById('di-tc-job')?.value || null,
      business_type: document.getElementById('di-tc-business')?.value || 'residential',
      building_area: parseFloat(document.getElementById('di-tc-area')?.value || '10000'),
      grade: document.getElementById('di-tc-grade')?.value || 'normal',
      region: document.getElementById('di-est-region')?.value || 'chengdu',
      provisional_rate: (isNaN(provPct) ? 5 : provPct) / 100.0,
      include_secondary_stairs: !!document.getElementById('di-tc-inc-sec')?.checked,
      include_decoration: !!document.getElementById('di-tc-inc-deco')?.checked,
      include_mep: !!document.getElementById('di-tc-inc-mep')?.checked,
      include_measures: !!document.getElementById('di-tc-inc-meas')?.checked,
    };
  }

  window.diBuildTenderControl = async function () {
    const payload = _collectTcPayload();
    try {
      const r = await fetch('/api/tender_control/build', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '生成失败');
      DI_STATE.lastTc = d;
      const s = d.summary || {};
      const eb = d.ebid_audit || {};
      const setTxt = (id, t) => { const el = document.getElementById(id); if (el) el.textContent = t; };
      setTxt('di-tc-kpi-total', `¥ ${_fmtWan(s.control_price_total)} 万`);
      setTxt('di-tc-kpi-unit', `含税单方 ¥ ${_fmtMoney(s.control_price_unit)} / m²（9%税 ¥${_fmtWan(s.vat_amount)}万）`);
      setTxt('di-tc-kpi-boq', `¥ ${_fmtWan(s.boq_subtotal)} 万`);
      setTxt('di-tc-kpi-boq-cnt', `共 ${s.boq_count || 0} 项 12 位 GB50854 清单`);
      setTxt('di-tc-kpi-mo', `¥ ${_fmtWan((s.measures_subtotal || 0) + (s.other_subtotal || 0))} 万`);
      setTxt('di-tc-kpi-mo-sub', `措施 ¥${_fmtWan(s.measures_subtotal)}万 · 其他 ¥${_fmtWan(s.other_subtotal)}万`);

      const ebCard = document.getElementById('di-tc-ebid-card');
      setTxt('di-tc-ebid-val', eb.red_cards === 0 ? '🟢 0 红牌 · 可导出' : `🔴 发现 ${eb.red_cards} 个红牌`);
      setTxt('di-tc-ebid-sub', `🔴 红牌 ${eb.red_cards || 0} · 🟡 预警 ${eb.warnings || 0} · ✅ 通过 ${eb.passed || 0}`);
      if (ebCard) {
        ebCard.className = eb.red_cards === 0 ? 'cs-kpi-card cs-kpi-green' : 'cs-kpi-card cs-kpi-red';
      }

      const grid = document.getElementById('di-tc-ebid-grid');
      if (grid) {
        _setHtml(grid, (eb.checks || []).map(ck => {
          const ico = ck.status === 'pass' ? '✅' : (ck.status === 'warn' ? '🟡' : '🔴');
          const bg = ck.status === 'pass' ? '#f0fdf4' : (ck.status === 'warn' ? '#fffbeb' : '#fef2f2');
          const bd = ck.status === 'pass' ? '#bbf7d0' : (ck.status === 'warn' ? '#fde68a' : '#fecaca');
          return `<div style="padding:8px 10px;border-radius:8px;background:${bg};border:1px solid ${bd};">
            <div style="font-weight:700;color:#0f172a;">${ico} ${_esc(ck.gate)} · ${_esc(ck.title)}</div>
            <div style="color:#475569;margin-top:2px;">${_esc(ck.detail)}</div>
          </div>`;
        }).join(''));
      }

      const boqBody = document.getElementById('di-tc-boq-tbody');
      if (boqBody) {
        _setHtml(boqBody, (d.boq_items || []).map(it => `<tr>
          <td style="font-family:monospace;font-size:11.5px;color:#0369a1;">${_esc(it.boq_code)}</td>
          <td><div style="font-weight:600;">${_esc(it.item_name)}</div><div style="font-size:11px;color:#64748b;">${_esc(it.profession)}</div></td>
          <td>${_esc(it.unit)}</td>
          <td style="text-align:right;font-family:monospace;">${it.quantity}</td>
          <td style="text-align:right;font-family:monospace;">${_fmtMoney(it.unit_price)}</td>
          <td style="text-align:right;font-family:monospace;font-weight:700;">${_fmtMoney(it.amount)}</td>
          <td style="text-align:center;">${_sourceBadgeHtml(it.source_tag)}</td>
        </tr>`).join(''));
      }

      const othBody = document.getElementById('di-tc-other-tbody');
      if (othBody) {
        const olist = d.other_items || [];
        _setHtml(othBody, olist.length ? olist.map(o => `<tr>
          <td><span class="cs-tag-blue" style="font-size:11px;">${_esc(o.category)}</span></td>
          <td><strong>${_esc(o.item_name)}</strong><div style="font-size:11px;color:#64748b;">${_esc(o.note || '')}</div></td>
          <td style="text-align:right;font-family:monospace;">${o.quantity}${_esc(o.unit)} × ¥${_fmtMoney(o.unit_price)}</td>
          <td style="text-align:right;font-family:monospace;font-weight:700;color:#0f766e;">¥${_fmtMoney(o.amount)}</td>
          <td style="text-align:center;">${o.id ? `<button type="button" class="cs-btn-soft-red" style="padding:2px 7px;font-size:11px;" onclick="window.diDelTcProvision(${o.id})">删除</button>` : '<span style="font-size:11px;color:#64748b;">自动</span>'}</td>
        </tr>`).join('') : '<tr><td colspan="5" style="text-align:center;color:#64748b;padding:14px;">暂无其他项目</td></tr>');
      }
    } catch (err) {
      _toast('生成招标控制价失败: ' + (err.message || err), 'error');
    }
  };

  window.diAddTcProvision = async function () {
    const jid = document.getElementById('di-tc-job')?.value;
    const payload = {
      project_key: jid ? `job_${jid}` : 'default',
      category: document.getElementById('di-tc-prov-cat')?.value || '专业工程暂估价',
      item_name: (document.getElementById('di-tc-prov-name')?.value || '').trim(),
      unit: (document.getElementById('di-tc-prov-unit')?.value || '项').trim(),
      quantity: parseFloat(document.getElementById('di-tc-prov-qty')?.value || '1'),
      unit_price: parseFloat(document.getElementById('di-tc-prov-up')?.value || '0'),
      locked: true,
    };
    try {
      const r = await fetch('/api/tender_control/provisions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '写入失败');
      _toast('已锁定写入其他项目/暂估价台账', 'success');
      const nameEl = document.getElementById('di-tc-prov-name');
      if (nameEl) nameEl.value = '';
      await window.diBuildTenderControl();
    } catch (err) {
      _toast('写入失败: ' + (err.message || err), 'error');
    }
  };

  window.diDelTcProvision = async function (id) {
    try {
      const r = await fetch(`/api/tender_control/provisions/${id}`, { method: 'DELETE' });
      const d = await r.json();
      if (d.status !== 'success') throw new Error(d.message || '删除失败');
      _toast('已删除暂估/询价项', 'info');
      await window.diBuildTenderControl();
    } catch (err) {
      _toast('删除失败: ' + (err.message || err), 'error');
    }
  };

  window.diExportHongyeExcel = async function () {
    const payload = _collectTcPayload();
    try {
      const r = await fetch('/api/tender_control/export_hongye_excel', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `宏业N10标准导入与招标控制价成果书_${Date.now()}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2500);
      _toast('5-Sheet 宏业 N10 标准导入包已导出', 'success');
    } catch (err) {
      _toast('导出失败: ' + (err.message || err), 'error');
    }
  };
})();
