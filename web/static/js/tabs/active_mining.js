/* 主动获客 · 评论掘客 — 农业产业资源管理二级页签（含商机列表 / 配置 / 私信队列） */
(function () {
    'use strict';

    let _pollTimer = null;
    let _cfgSaveTimer = null;
    let _leadsCache = [];

    function _esc(s) {
        return String(s ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function _setText(id, text) {
        const el = document.getElementById(id);
        if (el) el.textContent = text;
    }

    function _setStatus(id, running, runningText, stoppedText) {
        const el = document.getElementById(id);
        if (!el) return;
        el.className = 'status ' + (running ? 'success' : 'warning');
        el.textContent = running ? runningText : stoppedText;
        el.style.padding = '4px 8px';
        el.style.fontSize = '12px';
        el.style.display = 'inline-block';
    }

    function _applyStats(s) {
        if (!s) return;
        const historical = s.counts_source === 'ledger';
        const suffix = historical ? '（历史）' : '';
        _setText('activeMiningComments', s.comments || 0);
        _setText('activeMiningDms', s.dms || 0);
        _setText('activeMiningLeads', s.leads || 0);
        _setText('activeMiningSkipped', s.skipped || 0);
        _setText('activeMiningCommentsLabel', '处理评论' + suffix);
        _setText('activeMiningDmsLabel', '已发私信' + suffix);
        _setText('activeMiningLeadsLabel', '新增商机' + suffix);
        _setText('activeMiningSkippedLabel', '同行跳过' + suffix);
        _setStatus('activeMiningDouyinStatus', !!s.douyin_running, '🟢 运行中', '⏹️ 已停止');
        _setStatus('activeMiningWechatStatus', !!s.wechat_running, '🟢 运行中', '⏹️ 已停止');
        _setStatus('activeMiningDemandStatus', !!s.demand_pool_running, '🟢 运行中', '⏹️ 已停止');
        _setStatus('activeMiningMultiStatus', !!s.multi_running, '🟢 运行中', '⏹️ 已停止');
        const accountText = (row, platformRunning) => {
            if (!row) return platformRunning ? '待心跳' : '等待';
            if (row.stale) return '⚠️ 心跳超时';

            if (row.running) return '运行中';
            return '已停止';
        };
        for (let i = 1; i <= 3; i++) {
            _setText(
                'activeDouyinStatus' + i,
                accountText((s.douyin_accounts || {})[String(i)], s.douyin_running)
            );
        }
        _setText(
            'activeWechatStatus1',
            accountText((s.wechat_accounts || {})['1'], s.wechat_running)
        );
        _setText(
            'activeDemandStatus1',
            accountText((s.demand_accounts || {})['1'], s.demand_pool_running)
        );
        // 多平台账号状态：bilibili/kuaishou/xhs
        const multiAccounts = s.multi_accounts || {};
        ['bilibili', 'kuaishou', 'xhs'].forEach(plat => {
            _setText(
                'activeMultiStatus_' + plat,
                accountText((multiAccounts || {})[plat], !!s.multi_running)
            );
        });
        const health = document.getElementById('activeMiningHealth');
        if (health) {
            const map = {
                running: ['success', '🟢 运行健康'],
                degraded: ['warning', '⚠️ 运行中但心跳异常'],
                stopped: ['info', '⏹️ 当前已停止'],
            };
            const pair = map[s.health] || ['warning', '状态未知'];
            health.className = 'status ' + pair[0];
            health.textContent = pair[1];
        }
    }

    window.refreshActiveMiningAll = async function refreshActiveMiningAll() {
        await Promise.all([
            refreshActiveMiningStats(),
            refreshActiveMiningLogs(),
            refreshActiveMiningLeads(),
            loadActiveMiningConfig(),
        ]);
    };

    window.startActiveMining = async function startActiveMining() {
        try {
            // 启动前先落盘当前 UI 配置
            await saveActiveMiningConfigFromUI(true);
            const res = await api('start_active_mining', {});
            if (res && (res.success || res.partial_success)) {
                const toastType = res.partial_success ? 'warning' : 'success';
                if (typeof showToast === 'function') showToast(res.message || '主动获客启动成功', toastType);
                if (res.partial_success && typeof showToast === 'function') {
                    showToast('仅部分平台启动成功：' + (res.error || '请查看日志'), toastType);
                }
                refreshActiveMiningStats();
                refreshActiveMiningLogs();
                refreshActiveMiningLeads();
                _startPolling();
            } else {
                if (typeof showToast === 'function') showToast('启动失败: ' + ((res && res.error) || '未知错误'), 'error');
            }
        } catch (e) {
            if (typeof showToast === 'function') showToast('启动失败: ' + (e.message || e), 'error');
        }
    };

    window.stopActiveMining = async function stopActiveMining() {
        try {
            const res = await api('stop_active_mining', {});
            if (res && res.success) {
                if (typeof showToast === 'function') showToast(res.message || '主动获客已停止', 'success');
                _stopPolling();
                if (res.stats) _applyStats(res.stats);
                setTimeout(() => {
                    refreshActiveMiningStats();
                    refreshActiveMiningLogs();
                    refreshActiveMiningLeads();
                }, 600);
            } else {
                if (typeof showToast === 'function') showToast('停止失败: ' + ((res && res.error) || '未知错误'), 'error');
            }
        } catch (e) {
            if (typeof showToast === 'function') showToast('停止失败: ' + (e.message || e), 'error');
        }
    };

    window.refreshActiveMiningStats = async function refreshActiveMiningStats() {
        try {
            const res = await api('get_active_mining_stats', {});
            if (!(res && res.success && res.stats)) return;
            const s = res.stats;
            _applyStats(s);
            if (s.douyin_running || s.wechat_running) _startPolling();
            else _stopPolling();
        } catch (e) {
            console.warn('[active_mining] stats failed', e);
        }
    };

    window.refreshActiveMiningLogs = async function refreshActiveMiningLogs() {
        try {
            const res = await api('get_active_mining_logs', {});
            if (!(res && res.success)) return;
            const consoleEl = document.getElementById('activeMiningConsole');
            if (!consoleEl) return;
            consoleEl.textContent = res.logs || '暂无日志';
            consoleEl.scrollTop = consoleEl.scrollHeight;
        } catch (e) {
            console.warn('[active_mining] logs failed', e);
        }
    };

    window.refreshActiveMiningLeads = async function refreshActiveMiningLeads() {
        try {
            const dmFilter = document.getElementById('amLeadDmFilter')?.value || '';
            const res = await api('list_active_mining_leads', {
                limit: 80,
                dm_status: dmFilter,
            });
            const tbody = document.getElementById('activeMiningLeadsBody');
            if (!tbody) return;
            if (!(res && res.success)) {
                safeSetHTML(tbody, `<tr><td colspan="8" style="padding:16px;color:#f87171;text-align:center">${_esc(res?.error || '加载失败')}</td></tr>`);
                return;
            }
            const leads = res.leads || [];
            _leadsCache = leads;
            if (!leads.length) {
                safeSetHTML(tbody, '<tr><td colspan="8" style="padding:20px;color:var(--dim);text-align:center">暂无商机</td></tr>');
                return;
            }
            safeSetHTML(tbody, leads.map((row) => {
                const id = row.id || ''
                const ts = (row.timestamp || '').replace('T', ' ').slice(0, 16)
                const labelColor = row.label === 'owner' ? '#86efac' : (row.label === 'demand' ? '#93c5fd' : '#fbbf24')
                const dmSt = row.dm_status || 'pending'
                const comment = (row.comment || '').slice(0, 60)
                const draft = (row.dm_draft || '').slice(0, 50)
                return `<tr style="border-bottom:1px solid rgba(255,255,255,0.05)">
                  <td style="padding:8px;white-space:nowrap;color:var(--dim)">${_esc(ts)}</td>
                  <td style="padding:8px">${_esc(row.platform || '')}</td>
                  <td style="padding:8px;max-width:100px;overflow:hidden;text-overflow:ellipsis" title="${_esc(row.nickname || '')}">${_esc(row.nickname || '-')}</td>
                  <td style="padding:8px;color:${labelColor};font-weight:600">${_esc(row.label || '')} · ${_esc(row.score ?? '')}</td>
                  <td style="padding:8px;max-width:220px;white-space:pre-wrap;word-break:break-word" title="${_esc(row.comment || '')}">${_esc(comment)}</td>
                  <td style="padding:8px;min-width:200px;max-width:320px;color:#cbd5e0;white-space:pre-wrap;word-break:break-word" title="${_esc(row.dm_draft || '')}">${_esc(draft)}</td>
                  <td style="padding:8px"><span class="status info" style="font-size:11px">${_esc(dmSt)}</span></td>
                  <td style="padding:8px;white-space:nowrap">
                    <button class="btn btn-secondary" style="padding:2px 8px;font-size:11px" onclick="copyActiveMiningDraft('${_esc(id)}')">复制草稿</button>
                    <button class="btn btn-secondary" style="padding:2px 8px;font-size:11px" onclick="markActiveMiningLead('${_esc(id)}','skipped')">跳过</button>
                    <button class="btn btn-secondary" style="padding:2px 8px;font-size:11px" onclick="markActiveMiningLead('${_esc(id)}','sent')">已联系</button>
                  </td>
                </tr>`
            }).join(''));
        } catch (e) {
            console.warn('[active_mining] leads failed', e);
        }
    };

    window.copyActiveMiningDraft = async function copyActiveMiningDraft(id) {
        const row = _leadsCache.find(x => String(x.id) === String(id));
        const text = row?.dm_draft || '';
        if (!text) {
            if (typeof showToast === 'function') showToast('无草稿', 'warning');
            return;
        }
        try {
            if (typeof copyText === 'function') {
                copyText(text);
            } else if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(text);
            } else {
                prompt('复制草稿：', text);
            }
            if (typeof showToast === 'function') showToast('草稿已复制', 'success');
        } catch (e) {
            prompt('复制草稿：', text);
        }
    };

    window.markActiveMiningLead = async function markActiveMiningLead(id, dmStatus) {
        try {
            const patch = { dm_status: dmStatus };
            if (dmStatus === 'sent') patch.status = 'contacted';
            if (dmStatus === 'skipped') patch.status = 'skipped';
            const res = await api('update_active_mining_lead', { id, patch });
            if (res && res.success) {
                if (typeof showToast === 'function') showToast('已更新', 'success');
                refreshActiveMiningLeads();
            } else {
                if (typeof showToast === 'function') showToast(res?.error || '更新失败', 'error');
            }
        } catch (e) {
            if (typeof showToast === 'function') showToast(e.message || String(e), 'error');
        }
    };

    window.loadActiveMiningConfig = async function loadActiveMiningConfig() {
        try {
            const res = await api('get_active_mining_config', {});
            if (!(res && res.success && res.config)) return;
            const c = res.config;
                const dry = document.getElementById('amCfgDryRun');
                const auto = document.getElementById('amCfgAutoDm');
                const browser = document.getElementById('amCfgBrowser');
                const ambush = document.getElementById('amCfgAmbush');
                const ambushAccounts = document.getElementById('amCfgAmbushAccounts');
                const demandEl = document.getElementById('amCfgDemandPool');
                const demandPlatforms = document.getElementById('amCfgDemandPlatforms');
                const multiOn = document.getElementById('amCfgMultiPlatformsOn');
                const multiPlatforms = document.getElementById('amCfgMultiPlatforms');
                const maxDm = document.getElementById('amCfgMaxDm');
                if (dry) {
                    dry.checked = !!c.dry_run;
                    dry.disabled = !c.live_outreach_accepted;
                }
                if (auto) {
                    auto.checked = !!c.auto_dm;
                    auto.disabled = !c.live_outreach_accepted;
                }
                const lockHint = document.getElementById('amLiveLockHint');
                if (lockHint) {
                    lockHint.style.display = c.live_outreach_accepted ? 'none' : 'inline';
                }
                if (browser) browser.checked = !!c.enable_browser;
                if (ambush) ambush.checked = !!c.ambush_enable;
                if (ambushAccounts) ambushAccounts.value = c.ambush_accounts || '';
                if (demandEl) demandEl.checked = !!c.demand_pool_enable;
                if (demandPlatforms) demandPlatforms.value = c.demand_pool_platforms || '';
                if (multiOn) multiOn.checked = !!c.multi_platforms_on;
                if (multiPlatforms) multiPlatforms.value = c.multi_platforms || 'bilibili,kuaishou,xhs';
                if (maxDm) maxDm.value = c.max_dm_per_cycle || 5;
                _updateConfigHint(c);
        } catch (e) {
            console.warn('[active_mining] config load failed', e);
            if (typeof showToast === 'function') showToast(e.message || String(e), 'error');
        }
    };

    function _updateConfigHint(c) {
        const hint = document.getElementById('amConfigHint');
        if (!hint) return;
        const parts = [];
        parts.push(c.dry_run ? 'Dry-run 开' : '⚠ Live 可实发');
        parts.push(c.auto_dm ? '自动私信队列开' : '自动私信关');
        parts.push(c.enable_browser ? '浏览器掘客开' : '仅本地语料');
        parts.push(c.ambush_enable ? '评论区蹲守开' : '评论区蹲守关');
        parts.push(c.demand_pool_enable ? '需求池开' : '需求池关');
        parts.push(c.multi_platforms_on ? '多平台掘客开' : '多平台掘客关');
        hint.textContent = '当前：' + parts.join(' · ') + '。保存后下次启动生效';
    }

    window.saveActiveMiningConfigFromUI = async function saveActiveMiningConfigFromUI(immediate) {
        const doSave = async () => {
            const config = {
                dry_run: !!document.getElementById('amCfgDryRun')?.checked,
                auto_dm: !!document.getElementById('amCfgAutoDm')?.checked,
                enable_browser: !!document.getElementById('amCfgBrowser')?.checked,
                ambush_enable: !!document.getElementById('amCfgAmbush')?.checked,
                ambush_accounts: document.getElementById('amCfgAmbushAccounts')?.value.trim() || '',
                demand_pool_enable: !!document.getElementById('amCfgDemandPool')?.checked,
                demand_pool_platforms: document.getElementById('amCfgDemandPlatforms')?.value.trim() || '',
                multi_platforms_on: !!document.getElementById('amCfgMultiPlatformsOn')?.checked,
                multi_platforms: document.getElementById('amCfgMultiPlatforms')?.value.trim() || 'bilibili,kuaishou,xhs',
                max_dm_per_cycle: parseInt(document.getElementById('amCfgMaxDm')?.value || '5', 10) || 5,
            };
            const res = await api('save_active_mining_config', { config });
            if (res && res.success) {
                const saved = res.config || config;
                const dry = document.getElementById('amCfgDryRun');
                const auto = document.getElementById('amCfgAutoDm');
                if (dry) {
                    dry.checked = !!saved.dry_run;
                    dry.disabled = !saved.live_outreach_accepted;
                }
                if (auto) {
                    auto.checked = !!saved.auto_dm;
                    auto.disabled = !saved.live_outreach_accepted;
                }
                _updateConfigHint(saved);
                if (typeof showToast === 'function' && immediate) {
                    showToast(res.warning || res.message || '配置已保存', res.warning ? 'warning' : 'success');
                } else if (res.warning && typeof showToast === 'function') {
                    showToast(res.warning, 'warning');
                }
            }
        };
        clearTimeout(_cfgSaveTimer);
        _cfgSaveTimer = setTimeout(() => { doSave().catch(() => {}); }, 350);
    };

    window.processActiveMiningDmQueue = async function processActiveMiningDmQueue() {
        try {
            await saveActiveMiningConfigFromUI(true);
            if (typeof showToast === 'function') showToast('正在处理私信队列…', 'info');
            const res = await api('process_active_mining_dm_queue', { account: '1' });
            if (res && res.success) {
                if (typeof showToast === 'function') showToast(res.message || '队列处理完成', 'success');
            } else {
                if (typeof showToast === 'function') showToast(res?.error || '队列处理失败', 'error');
            }
            refreshActiveMiningStats();
            refreshActiveMiningLogs();
            refreshActiveMiningLeads();
        } catch (e) {
            if (typeof showToast === 'function') showToast(e.message || String(e), 'error');
        }
    };

    function _startPolling() {
        if (_pollTimer) return;
        _pollTimer = setInterval(() => {
            const visible = (typeof isStudioSubTabVisible === 'function')
                ? (isStudioSubTabVisible('active-mining') || isStudioSubTabVisible('voa-exposure'))
                : ((document.getElementById('active-mining') || {}).classList?.contains('active') || (document.getElementById('exposure-automation') || {}).classList?.contains('active'));
            if (!visible) return;
            refreshActiveMiningStats();
            refreshActiveMiningLogs();
            refreshActiveMiningLeads();
        }, 5000);
    }

    function _stopPolling() {
        if (_pollTimer) {
            clearInterval(_pollTimer);
            _pollTimer = null;
        }
    }

    window.initActiveMiningTab = async function initActiveMiningTab() {
        await refreshActiveMiningAll();
        _startPolling();
    };
    window.destroyActiveMiningTab = function destroyActiveMiningTab() {
        _stopPolling();
    };
})();
