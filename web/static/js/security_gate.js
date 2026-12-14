// security_gate.js — 8899 安全水闸待审批中心前端逻辑
(function() {
  let pendingCount = 0;
  let pollInterval = null;

  async function fetchGateData(status = 'pending') {
    try {
      const tk = typeof getStudioWriteToken === 'function' ? getStudioWriteToken() : '';
      const res = await fetch(`/api/gate/list?status=${status}&_token=${encodeURIComponent(tk)}`);
      if (!res.ok) return { requests: [], pending_count: 0 };
      return await res.json();
    } catch (e) {
      console.warn('[SecurityGate] 获取水闸数据异常:', e);
      return { requests: [], pending_count: 0 };
    }
  }

  async function updateBadge() {
    const data = await fetchGateData('pending');
    pendingCount = data.pending_count || 0;
    const badge = document.getElementById('gatePendingBadge');
    const btn = document.getElementById('securityGateBadgeBtn');
    if (badge) {
      badge.textContent = pendingCount;
      if (pendingCount > 0) {
        badge.style.display = 'inline-block';
        if (btn) {
          btn.style.background = '#fef2f2';
          btn.style.borderColor = '#ef4444';
          btn.style.color = '#b91c1c';
          btn.style.boxShadow = '0 0 8px rgba(239, 68, 68, 0.4)';
        }
      } else {
        badge.style.display = 'inline-block';
        if (btn) {
          btn.style.background = '#f8fafc';
          btn.style.borderColor = '#cbd5e1';
          btn.style.color = '#64748b';
          btn.style.boxShadow = 'none';
        }
      }
    }
  }

  window.toggleSecurityGateModal = async function() {
    let modal = document.getElementById('securityGateModal');
    if (!modal) {
      createModalDOM();
      modal = document.getElementById('securityGateModal');
    }
    if (modal.style.display === 'none' || !modal.style.display) {
      await renderGateContent('pending');
      modal.style.display = 'flex';
    } else {
      modal.style.display = 'none';
    }
  };

  window.closeSecurityGateModal = function() {
    const modal = document.getElementById('securityGateModal');
    if (modal) modal.style.display = 'none';
  };

  async function renderGateContent(status = 'pending') {
    const container = document.getElementById('securityGateList');
    if (!container) return;
    container.innerHTML = '<div style="text-align:center; padding:30px; color:#64748b;">正在加载水闸请求...</div>';
    
    const data = await fetchGateData(status);
    const requests = data.requests || [];
    
    if (requests.length === 0) {
      container.innerHTML = `
        <div style="text-align:center; padding:40px 20px; color:#64748b; background:#f8fafc; border-radius:8px; border:1px dashed #cbd5e1;">
          <div style="font-size:32px; margin-bottom:8px;">🛡️</div>
          <div style="font-weight:600; font-size:14px; color:#334155;">当前没有处于【${status === 'pending' ? '待审批' : '历史'}】状态的安全水闸事项</div>
          <div style="font-size:12px; margin-top:4px;">军团各机器人在发起对外发布、正式报价、批量私信或破坏性操作前将自动在此呈报。</div>
        </div>
      `;
      return;
    }

    let html = '';
    for (const req of requests) {
      const isPending = req.status === 'pending';
      const statusBadge = isPending 
        ? '<span style="background:#fef3c7; color:#b45309; padding:2px 8px; border-radius:4px; font-size:11px; font-weight:bold;">⏳ 待辉哥审批</span>'
        : (req.status === 'approved' 
          ? '<span style="background:#dcfce7; color:#15803d; padding:2px 8px; border-radius:4px; font-size:11px; font-weight:bold;">✅ 已批准放行</span>' 
          : '<span style="background:#fee2e2; color:#b91c1c; padding:2px 8px; border-radius:4px; font-size:11px; font-weight:bold;">❌ 已驳回拦截</span>');

      let evidenceHtml = '';
      if (req.evidence_files && req.evidence_files.length > 0) {
        evidenceHtml = `<div style="margin-top:8px; font-size:12px; color:#475569;"><strong>底稿/凭证：</strong>` + 
          req.evidence_files.map(f => `<a href="${f}" target="_blank" style="color:#2563eb; margin-right:8px; text-decoration:underline;">${f.split('/').pop()}</a>`).join('') + `</div>`;
      }

      html += `
        <div class="gate-card" style="background:#fff; border:1px solid ${isPending ? '#fca5a5' : '#e2e8f0'}; border-radius:8px; padding:16px; margin-bottom:12px; box-shadow:0 1px 3px rgba(0,0,0,0.05);">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
            <div style="display:flex; align-items:center; gap:8px;">
              <span style="background:#eff6ff; color:#1d4ed8; font-weight:bold; font-size:11px; padding:2px 6px; border-radius:4px;">${req.operator || req.bot_id}</span>
              <span style="font-size:12px; color:#64748b;">${req.created_at}</span>
              <span style="font-size:11px; color:#94a3b8; font-family:monospace;">${req.id}</span>
            </div>
            <div>${statusBadge}</div>
          </div>
          <div style="font-weight:600; font-size:14px; color:#1e293b; margin-bottom:6px;">${req.title}</div>
          <div style="font-size:13px; color:#334155; line-height:1.5; background:#f8fafc; padding:10px; border-radius:6px; border-left:3px solid #3b82f6; white-space:pre-wrap;">${req.details}</div>
          ${evidenceHtml}
          ${!isPending ? `<div style="margin-top:8px; font-size:12px; color:#64748b;">审批人: <strong>${req.decision_by || '辉哥'}</strong> (${req.decided_at}) ${req.reason ? ` · 理由: ${req.reason}` : ''}</div>` : ''}
          ${isPending ? `
            <div style="display:flex; justify-content:flex-end; gap:10px; margin-top:12px;">
              <button onclick="handleGateDecision('${req.id}', 'reject')" style="background:#fff; border:1px solid #ef4444; color:#ef4444; padding:6px 14px; border-radius:6px; font-size:12px; font-weight:600; cursor:pointer;">❌ 驳回拦截</button>
              <button onclick="handleGateDecision('${req.id}', 'approve')" style="background:#16a34a; border:1px solid #16a34a; color:#fff; padding:6px 16px; border-radius:6px; font-size:12px; font-weight:600; cursor:pointer; box-shadow:0 1px 2px rgba(22,163,74,0.3);">✅ 批准放行</button>
            </div>
          ` : ''}
        </div>
      `;
    }
    container.innerHTML = html;
  }

  window.handleGateDecision = async function(reqId, decision) {
    let reason = "";
    if (decision === 'reject') {
      reason = (await prompt("请输入驳回理由（可选）：", "暂不符合发布/报价标准，需要进一步修正")) || "人工驳回";
    }
    try {
      const tk = typeof getStudioWriteToken === 'function' ? getStudioWriteToken() : '';
      const res = await fetch('/api/gate/decide', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Agri-Studio-Token': tk },
        // 审批人身份由服务端固定，前端不再传 decision_by，避免可伪造
        body: JSON.stringify({ id: reqId, decision: decision, reason: reason, _token: tk })
      });
      const result = await res.json();
      if (result.success) {
        await updateBadge();
        await renderGateContent('pending');
      } else {
        alert("操作失败: " + (result.error || "未知异常"));
      }
    } catch (e) {
      alert("网络异常: " + e.message);
    }
  };

  function createModalDOM() {
    const modal = document.createElement('div');
    modal.id = 'securityGateModal';
    modal.style.cssText = 'position:fixed; top:0; left:0; width:100vw; height:100vh; background:rgba(0,0,0,0.5); z-index:99999; display:none; justify-content:center; align-items:center; backdrop-filter:blur(3px);';
    modal.innerHTML = `
      <div style="background:#fff; width:92%; max-width:800px; max-height:85vh; border-radius:12px; display:flex; flex-direction:column; box-shadow:0 20px 25px -5px rgba(0,0,0,0.1), 0 10px 10px -5px rgba(0,0,0,0.04); overflow:hidden;">
        <div style="padding:16px 20px; border-bottom:1px solid #e2e8f0; display:flex; justify-content:space-between; align-items:center; background:#f8fafc;">
          <div style="display:flex; align-items:center; gap:8px;">
            <span style="font-size:18px;">🚨</span>
            <span style="font-size:16px; font-weight:700; color:#1e293b;">辉哥专属 · 安全水闸待审批中心</span>
            <span style="font-size:12px; color:#64748b; background:#e2e8f0; padding:2px 6px; border-radius:10px;">越权拦截与自主授权</span>
          </div>
          <button onclick="closeSecurityGateModal()" style="background:transparent; border:none; font-size:20px; cursor:pointer; color:#64748b; line-height:1;">&times;</button>
        </div>
        <div style="padding:8px 20px; background:#f1f5f9; display:flex; gap:12px; border-bottom:1px solid #e2e8f0;">
          <button id="gateTabPending" onclick="switchGateTab('pending')" style="background:#fff; border:1px solid #cbd5e1; padding:4px 12px; border-radius:5px; font-size:12px; font-weight:600; color:#0f172a; cursor:pointer;">待审批事项</button>
          <button id="gateTabAll" onclick="switchGateTab('all')" style="background:transparent; border:none; padding:4px 12px; font-size:12px; font-weight:600; color:#64748b; cursor:pointer;">历史已裁决</button>
        </div>
        <div id="securityGateList" style="padding:20px; overflow-y:auto; flex:1; background:#f8fafc;"></div>
      </div>
    `;
    document.body.appendChild(modal);

    window.switchGateTab = function(tab) {
      const btnP = document.getElementById('gateTabPending');
      const btnA = document.getElementById('gateTabAll');
      if (tab === 'pending') {
        btnP.style.background = '#fff';
        btnP.style.border = '1px solid #cbd5e1';
        btnP.style.color = '#0f172a';
        btnA.style.background = 'transparent';
        btnA.style.border = 'none';
        btnA.style.color = '#64748b';
      } else {
        btnA.style.background = '#fff';
        btnA.style.border = '1px solid #cbd5e1';
        btnA.style.color = '#0f172a';
        btnP.style.background = 'transparent';
        btnP.style.border = 'none';
        btnP.style.color = '#64748b';
      }
      renderGateContent(tab);
    };
  }

  // 初始化轮询
  document.addEventListener('DOMContentLoaded', () => {
    updateBadge();
    pollInterval = setInterval(updateBadge, 20000);
  });
})();
