// account_health.js — 8899 工作台矩阵账号登录态实时哨兵与一键扫码弹窗逻辑
(function() {
  let pollTimer = null;
  let fastPollTimer = null;
  let lastData = null;
  let lastSocialData = null;

  async function fetchSocialHealth() {
    try {
      const res = await fetch('/api/foreign-trade/social-accounts/status', { cache: 'no-store' });
      if (res.ok) {
        const data = await res.json();
        lastSocialData = data;
        return data;
      }
    } catch (e) {
      console.warn('[AccountHealth] 检查出海社媒状态异常:', e);
    }
    return null;
  }

  async function fetchHealth() {
    let res = null;
    let socialRes = null;
    try {
      socialRes = await fetchSocialHealth();
    } catch (e) {
      console.warn('[AccountHealth] 检查出海社媒异常:', e);
    }
    try {
      res = await api('matrix_check_account_login', {});
      if (res && res.success) {
        lastData = res;
      }
    } catch (e) {
      console.warn('[AccountHealth] 检查国内矩阵异常:', e);
    }
    updateBadge(res || lastData || { accounts: {}, ready_count: 6, total: 6 }, socialRes || lastSocialData);
    return res;
  }

  function updateBadge(data, socialData) {
    const btn = document.getElementById('accountHealthBadgeBtn');
    const icon = document.getElementById('accountHealthIcon');
    const text = document.getElementById('accountHealthText');
    if (!btn || !icon || !text) return;

    const domesticData = data || lastData || { accounts: {}, ready_count: 6, total: 6 };
    const accounts = Object.values(domesticData.accounts || {});
    const expiredDomestic = accounts.filter(a => !a.is_logged_in);
    
    const socialAccounts = Object.values((socialData && socialData.accounts) || (lastSocialData && lastSocialData.accounts) || {});
    const expiredSocial = socialAccounts.filter(a => !a.ready && a.id !== 'whatsapp'); // whatsapp未配不硬阻断

    const totalExpired = expiredDomestic.length + expiredSocial.length;

    if (totalExpired === 0) {
      icon.textContent = '🟢';
      text.textContent = `矩阵账号正常 (${domesticData.ready_count || 6}/${domesticData.total || 6}) · 出海社媒就绪`;
      btn.style.background = '#f0fdf4';
      btn.style.borderColor = '#bbf7d0';
      btn.style.color = '#166534';
      btn.style.boxShadow = 'none';
      btn.title = '全部矩阵账号及出海社媒登录凭证有效，点击查看明细';
    } else {
      let label = `需登录 (${totalExpired}个)`;
      if (expiredSocial.length > 0 && expiredDomestic.length === 0) {
        label = `社媒需登录 (${expiredSocial.map(s => s.name).join('/')})`;
      } else if (expiredDomestic.length > 0) {
        label = `需扫码 (${expiredDomestic.length}个)`;
      }
      
      icon.textContent = '🔴';
      text.textContent = `${label} 【一键调起】`;
      btn.style.background = '#fef2f2';
      btn.style.borderColor = '#ef4444';
      btn.style.color = '#b91c1c';
      btn.style.boxShadow = '0 0 10px rgba(239, 68, 68, 0.45)';
      btn.title = `发现 ${totalExpired} 个账号需要登录/扫码，点击立即拉起桌面窗口`;
    }
  }

  window.toggleAccountHealthModal = async function() {
    let modal = document.getElementById('accountHealthModal');
    if (!modal) {
      createModalDOM();
      modal = document.getElementById('accountHealthModal');
    }
    if (modal.style.display === 'none' || !modal.style.display) {
      modal.style.display = 'flex';
      await renderModalContent();
    } else {
      modal.style.display = 'none';
    }
  };

  window.closeAccountHealthModal = function() {
    const modal = document.getElementById('accountHealthModal');
    if (modal) modal.style.display = 'none';
    if (fastPollTimer) {
      clearInterval(fastPollTimer);
      fastPollTimer = null;
    }
  };

  function createModalDOM() {
    const div = document.createElement('div');
    div.id = 'accountHealthModal';
    div.style.cssText = `
      display: none;
      position: fixed;
      top: 0; left: 0; right: 0; bottom: 0;
      background: rgba(15, 23, 42, 0.7);
      z-index: 10000;
      justify-content: center;
      align-items: center;
      backdrop-filter: blur(4px);
    `;
    div.innerHTML = `
      <div style="background: #ffffff; width: 680px; max-width: 92vw; max-height: 85vh; border-radius: 12px; box-shadow: 0 20px 25px -5px rgba(0,0,0,0.3); display: flex; flex-direction: column; overflow: hidden; border: 1px solid #cbd5e1;">
        <div style="padding: 16px 20px; border-bottom: 1px solid #e2e8f0; display: flex; justify-content: space-between; align-items: center; background: #f8fafc;">
          <div style="display: flex; align-items: center; gap: 8px;">
            <span style="font-size: 18px;">🛡️</span>
            <span style="font-weight: 700; font-size: 15px; color: #1e293b;">矩阵账号登录态实时哨兵与扫码中心</span>
          </div>
          <button onclick="closeAccountHealthModal()" style="border: none; background: transparent; font-size: 20px; cursor: pointer; color: #64748b; line-height: 1;">&times;</button>
        </div>
        
        <div id="accountHealthModalBody" style="padding: 20px; overflow-y: auto; flex: 1;">
          <div style="text-align: center; padding: 30px; color: #64748b;">正在加载账号登录态...</div>
        </div>
        
        <div style="padding: 12px 20px; border-top: 1px solid #e2e8f0; background: #f8fafc; display: flex; justify-content: space-between; align-items: center;">
          <span style="font-size: 12px; color: #64748b;">💡 提示：点击【唤起扫码】将在 Mac 桌面自动弹开独立 Chrome 登录窗口，手机扫码后自动同步关闭。</span>
          <button onclick="renderModalContent(true)" class="btn btn-secondary btn-small" style="padding: 5px 12px; font-size: 12px; cursor: pointer;">🔄 刷新状态</button>
        </div>
      </div>
    `;
    document.body.appendChild(div);
  }

  async function renderModalContent(showToastMsg = false) {
    const bodyEl = document.getElementById('accountHealthModalBody');
    if (!bodyEl) return;
    
    bodyEl.innerHTML = '<div style="text-align: center; padding: 30px; color: #64748b;">⏳ 正在校验矩阵账号与出海社媒实时状态...</div>';
    
    // 并行获取出海社媒与国内矩阵状态，避免单方阻塞
    const [socialData, data] = await Promise.all([
      fetchSocialHealth(),
      fetchHealth().catch(e => { console.warn('fetchHealth err:', e); return null; })
    ]);

    const activeData = (data && data.accounts) ? data : (lastData || { accounts: {} });
    const accounts = Object.values(activeData.accounts || {});
    const wechatAccs = accounts.filter(a => (a.platform || '').includes('wechat') || (a.platform || '').includes('channel'));
    const douyinAccs = accounts.filter(a => !(a.platform || '').includes('wechat') && !(a.platform || '').includes('channel'));

    const activeSocialData = socialData || lastSocialData || { accounts: {} };
    const socialAccs = Object.values((activeSocialData && activeSocialData.accounts) || []);

    if (showToastMsg && typeof showToast === 'function') {
      const allReady = (activeData.all_ready !== false) && (activeSocialData.all_ready !== false);
      showToast(allReady ? '✅ 矩阵与社媒账号登录凭证全部有效' : '已刷新账号状态', allReady ? 'success' : 'info');
    }

    function renderGroup(title, icon, list) {
      return `
        <div style="margin-bottom: 20px;">
          <div style="font-size: 13px; font-weight: 700; color: #334155; margin-bottom: 10px; display: flex; align-items: center; gap: 6px;">
            <span>${icon}</span> <span>${title} (${list.filter(x => x.is_logged_in).length}/${list.length})</span>
          </div>
          <div style="display: flex; flex-direction: column; gap: 8px;">
            ${list.map(acc => {
              const isReady = acc.is_logged_in;
              const slot = acc.slot || 1;
              const plat = (acc.platform || '').includes('wechat') ? 'wechat' : 'douyin';
              return `
                <div style="display: flex; justify-content: space-between; align-items: center; padding: 10px 14px; background: ${isReady ? '#f8fafc' : '#fff5f5'}; border: 1px solid ${isReady ? '#e2e8f0' : '#fecaca'}; border-radius: 8px;">
                  <div style="display: flex; flex-direction: column; gap: 2px;">
                    <div style="display: flex; align-items: center; gap: 8px;">
                      <span style="font-size: 13px; font-weight: 600; color: #0f172a;">${acc.name || acc.id}</span>
                      <span style="font-size: 11px; padding: 1px 6px; border-radius: 4px; background: ${isReady ? '#dcfce7' : '#fee2e2'}; color: ${isReady ? '#166534' : '#991b1b'}; font-weight: 600;">
                        ${isReady ? '🟢 登录正常' : '🔴 需扫码'}
                      </span>
                    </div>
                    <span style="font-size: 11px; color: #64748b;">${acc.detail || (isReady ? '凭证有效' : '会话已过期')}</span>
                  </div>
                  <div>
                    ${isReady ? `
                      <button disabled style="padding: 4px 10px; font-size: 11px; border-radius: 5px; border: 1px solid #cbd5e1; background: #f1f5f9; color: #94a3b8; cursor: default;">
                        ✅ 状态正常
                      </button>
                    ` : `
                      <button onclick="launchAccountLogin('${plat}', '${slot}', '${acc.id}')" style="padding: 5px 12px; font-size: 12px; font-weight: 600; border-radius: 5px; border: 1px solid #3b82f6; background: #2563eb; color: #fff; cursor: pointer; display: flex; align-items: center; gap: 4px; box-shadow: 0 1px 2px rgba(37,99,235,0.2);">
                        🚀 唤起扫码
                      </button>
                    `}
                  </div>
                </div>
              `;
            }).join('')}
          </div>
        </div>
      `;
    }

    function renderSocialGroup(title, icon, list) {
      if (!list || !list.length) return '';
      const readyCount = list.filter(x => x.ready).length;
      return `
        <div style="margin-bottom: 20px;">
          <div style="font-size: 13px; font-weight: 700; color: #334155; margin-bottom: 10px; display: flex; align-items: center; justify-content: space-between;">
            <div style="display: flex; align-items: center; gap: 6px;">
              <span>${icon}</span> <span>${title} (${readyCount}/${list.length})</span>
            </div>
            <span style="font-size: 11px; color: #0284c7; background: #e0f2fe; padding: 2px 8px; border-radius: 4px; font-weight: 500;">
              出口锁：新加坡住宅专线 (101.193 / 159.148)
            </span>
          </div>
          <div style="display: flex; flex-direction: column; gap: 8px;">
            ${list.map(acc => {
              const isReady = acc.ready;
              return `
                <div style="display: flex; justify-content: space-between; align-items: center; padding: 10px 14px; background: ${isReady ? '#f8fafc' : '#fff5f5'}; border: 1px solid ${isReady ? '#e2e8f0' : '#fecaca'}; border-radius: 8px;">
                  <div style="display: flex; flex-direction: column; gap: 2px;">
                    <div style="display: flex; align-items: center; gap: 8px;">
                      <span style="font-size: 13px; font-weight: 600; color: #0f172a;">${acc.display_name || acc.name}</span>
                      <span style="font-size: 11px; padding: 1px 6px; border-radius: 4px; background: ${isReady ? '#dcfce7' : '#fee2e2'}; color: ${isReady ? '#166534' : '#991b1b'}; font-weight: 600;">
                        ${isReady ? '🟢 在线' : '🔴 ' + acc.status_text}
                      </span>
                    </div>
                    <span style="font-size: 11px; color: #64748b;">${acc.reason || (isReady ? '会话有效' : '需在桌面浏览器重新登录')}</span>
                  </div>
                  <div>
                    ${isReady ? `
                      <button disabled style="padding: 4px 10px; font-size: 11px; border-radius: 5px; border: 1px solid #cbd5e1; background: #f1f5f9; color: #94a3b8; cursor: default;">
                        ✅ 状态正常
                      </button>
                    ` : `
                      <button onclick="launchSocialAccountLogin('${acc.id}')" style="padding: 5px 12px; font-size: 12px; font-weight: 600; border-radius: 5px; border: 1px solid #0284c7; background: #0284c7; color: #fff; cursor: pointer; display: flex; align-items: center; gap: 4px; box-shadow: 0 1px 2px rgba(2,132,199,0.2);">
                        🚀 桌面唤起登录
                      </button>
                    `}
                  </div>
                </div>
              `;
            }).join('')}
          </div>
        </div>
      `;
    }

    bodyEl.innerHTML = `
      ${renderGroup('微信视频号矩阵', '📺', wechatAccs)}
      ${renderGroup('抖音短视频矩阵', '🎵', douyinAccs)}
      ${renderSocialGroup('出海社媒获客矩阵', '🌍', socialAccs)}
    `;
  }

  window.launchSocialAccountLogin = async function(platform) {
    if (typeof showToast === 'function') {
      showToast(`正在桌面调起【${platform.toUpperCase()}】登录窗口（通过新加坡住宅出口专线）...`, 'info');
    }
    try {
      const res = await fetch('/api/foreign-trade/social-accounts/launch-login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ platform: platform })
      }).then(r => r.json());

      if (res && res.success) {
        if (typeof showToast === 'function') {
          showToast(`🖥️ 桌面 Chrome 已调起，请在窗口中完成登录，凭证将自动同步！`, 'success');
        }
        startFastPolling();
      } else {
        if (typeof showToast === 'function') {
          showToast((res && res.error) || '调起失败', 'error');
        }
      }
    } catch (e) {
      if (typeof showToast === 'function') {
        showToast(`调起异常: ${e.message || e}`, 'error');
      }
    }
  };

  window.launchAccountLogin = async function(platform, slot, accountId) {
    if (typeof showToast === 'function') {
      showToast(`正在桌面唤起【${platform === 'wechat' ? '视频号' : '抖音'} ${slot}号】扫码窗口...`, 'info');
    }
    
    try {
      const res = await api('matrix_launch_browser_login', {
        platform: platform,
        slot: slot,
        account_id: accountId
      });

      if (res && res.success) {
        if (typeof showToast === 'function') {
          showToast(`🖥️ 桌面 Chrome 扫码窗口已弹出，请用微信扫码确认！`, 'success');
        }
        // 开启 2.5 秒极速轮询检测，直到扫码成功
        startFastPolling();
      } else {
        if (typeof showToast === 'function') {
          showToast((res && res.error) || '唤起扫码失败', 'error');
        }
      }
    } catch (e) {
      if (typeof showToast === 'function') {
        showToast(`唤起异常: ${e.message || e}`, 'error');
      }
    }
  };

  function startFastPolling() {
    if (fastPollTimer) clearInterval(fastPollTimer);
    let attempts = 0;
    fastPollTimer = setInterval(async () => {
      attempts++;
      const [data, socialData] = await Promise.all([fetchHealth(), fetchSocialHealth()]);
      const accounts = Object.values((data && data.accounts) || {});
      const expiredDomestic = accounts.filter(a => !a.is_logged_in);
      const socialAccounts = Object.values((socialData && socialData.accounts) || {});
      const expiredSocial = socialAccounts.filter(a => !a.ready && a.id !== 'whatsapp');
      
      if (expiredDomestic.length === 0 && expiredSocial.length === 0) {
        clearInterval(fastPollTimer);
        fastPollTimer = null;
        if (typeof showToast === 'function') {
          showToast('🎉 账号登录态核验通过！全部矩阵就绪，已自动触发全网数据抓取同步！', 'success');
        }
        renderModalContent();
        // 自动触发全量数据同步与抓取
        try {
          if (typeof api === 'function') {
            api('trigger_immediate_social_sync', { platform: 'all' });
          }
        } catch (e) {}
      } else if (attempts > 60) {
        // 2.5分钟超时退出极速轮询
        clearInterval(fastPollTimer);
        fastPollTimer = null;
      } else {
        // 刷新弹窗内部视图
        const modal = document.getElementById('accountHealthModal');
        if (modal && modal.style.display === 'flex') {
          renderModalContent();
        }
      }
    }, 2500);
  }

  // 页面就绪后启动巡检
  function init() {
    fetchHealth();
    // 30 秒常规轮询
    pollTimer = setInterval(fetchHealth, 30000);
  }

  window.refreshAccountHealth = fetchHealth;

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
