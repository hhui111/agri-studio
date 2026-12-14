/* 矩阵发布账号 CRUD（从成片页拆出，挂在账号运营页） */

function isWechatPlatform(platform) {
  if (!platform) return false;
  const p = String(platform).trim().toLowerCase();
  return ['wechat_channels', 'wechat', 'channels', 'weixin', 'wx', '视频号', '微信视频号', '微信', '微信1号', '视频号1号'].includes(p);
}

function platformName(platform) {
  return isWechatPlatform(platform) ? '视频号' : '抖音';
}

function platformIcon(platform) {
  return isWechatPlatform(platform) ? '🟧' : '🎵';
}

function matrixSetPlatformFilter(platform, btn) {
  MATRIX_PLATFORM_FILTER = platform === 'wechat_channels' ? 'wechat' : platform;
  document.querySelectorAll('.matrix-platform-tabs button').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  matrixRenderAccounts();
}

async function matrixAddAccount() {
  let platform = document.getElementById('matrixAccountPlatform')?.value || 'douyin';
  if (platform === 'wechat_channels') platform = 'wechat';
  const nickname = document.getElementById('matrixAccountName')?.value.trim();
  const accountNo = document.getElementById('matrixAccountNo')?.value.trim();
  const group = document.getElementById('matrixAccountGroup')?.value.trim() || '默认分组';
  if (!nickname) return showToast('请输入账号昵称', 'error');
  const res = await api('matrix_add_account', {platform, nickname, account_no: accountNo, group});
  if (res.success) {
    showToast('账号已添加', 'success');
    const nameEl = document.getElementById('matrixAccountName');
    const noEl = document.getElementById('matrixAccountNo');
    if (nameEl) nameEl.value = '';
    if (noEl) noEl.value = '';
    await matrixLoadState();
  } else {
    showToast(res.error || '添加失败', 'error');
  }
}

async function matrixDeleteAccount(accountId) {
  if (!await confirm('确定删除这个账号？')) return;
  const res = await api('matrix_delete_account', {account_id: accountId});
  if (res.success) {
    showToast('账号已删除', 'success');
    await matrixLoadState();
  }
}

function matrixRenderAccounts() {
  const tbody = document.getElementById('matrixAccountRows');
  if (!tbody) return;
  const accounts = (MATRIX_STATE.accounts || []).filter(a => {
    if (MATRIX_PLATFORM_FILTER === 'all') return true;
    if (MATRIX_PLATFORM_FILTER === 'wechat') return isWechatPlatform(a.platform);
    return a.platform === MATRIX_PLATFORM_FILTER;
  });
  const countEl = document.getElementById('matrixAccountCount');
  if (countEl) countEl.textContent = `${accounts.length} 个`;
  if (!accounts.length) {
    safeSetHTML(tbody, `<tr><td colspan="5" class="empty-hint">暂无账号，先添加抖音号或视频号。</td></tr>`);
    return;
  }
  safeSetHTML(tbody, accounts.map(a => `
    <tr>
      <td><b>${escapeHtml(a.nickname)}</b><div class="dim">${escapeHtml(a.account_no || a.group || '')}</div></td>
      <td class="col-center">${platformIcon(a.platform)} ${platformName(a.platform)}</td>
      <td class="col-center">${escapeHtml(String(a.slot || a.account_key || '-'))}</td>
      <td class="col-center"><span class="status success account-status-pill">本机浏览器登录态</span></td>
      <td class="col-right" style="white-space:nowrap">
        <button class="btn btn-primary btn-small" onclick="matrixLaunchBrowserLogin('${escapeHtml(a.platform)}', '${escapeHtml(a.slot || 1)}', '${escapeHtml(a.id || '')}')" style="margin-right:6px">🔑 唤起登录</button>
        <button class="btn btn-danger btn-small account-delete-btn" onclick="matrixDeleteAccount('${escapeHtml(a.id || a.account_id || '')}')">删除</button>
      </td>
    </tr>
  `).join(''));
}

async function matrixLaunchBrowserLogin(platform, slot, accountId) {
  try {
    if (typeof showToast === 'function') showToast('正在 Mac 桌面唤起登录窗口，请稍候...', 'info');
    const res = await api('matrix_launch_browser_login', {
      platform: platform,
      slot: slot || 1,
      account_id: accountId || ''
    });
    if (res && res.success) {
      if (typeof showToast === 'function') showToast(res.message || '已成功唤起登录窗口！', 'success');
      alert(res.message || '已成功唤起登录窗口！');
    } else {
      if (typeof showToast === 'function') showToast((res && res.error) || '唤起登录窗口失败', 'error');
      alert((res && res.error) || '唤起登录窗口失败');
    }
  } catch (err) {
    if (typeof showToast === 'function') showToast('唤起登录窗口异常: ' + (err.message || err), 'error');
  }
}

function matrixRenderConfigHint() {
  const el = document.getElementById('matrixAuthConfigHint');
  if (!el) return;
  safeSetHTML(el, `
    <div class="config-card ok">
      <b>浏览器发布模式</b>
      <span>账号使用各自本机浏览器 Profile 的登录态；只有人工点击“浏览器发布”才会执行上传。</span>
    </div>
  `);
}
