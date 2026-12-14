/**
 * 🌾 8899 工作台统一高端模态弹窗系统 (AgriModal)
 * 彻底替换浏览器原生 alert/confirm/prompt，实现全屏毛玻璃中央高大上交互
 * 风格：现代农业科技生态风、高质感翡翠绿/珊瑚红/琥珀金光晕、屏幕正中央绝对居中、丝滑微动效
 */

(function() {
  'use strict';

  const STYLE_ID = 'agri-modal-unified-styles';
  const CSS_CONTENT = `
    /* 背景全屏深翠磨砂毛玻璃遮罩 - 屏幕正中央居中 */
    .agri-modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 9999999;
      display: flex;
      align-items: center;
      justify-content: center;
      background: rgba(15, 23, 42, 0.62);
      backdrop-filter: blur(14px) saturate(160%);
      -webkit-backdrop-filter: blur(14px) saturate(160%);
      opacity: 0;
      transition: opacity 0.22s cubic-bezier(0.16, 1, 0.3, 1);
      padding: 24px;
      box-sizing: border-box;
    }
    .agri-modal-backdrop.agri-modal-visible {
      opacity: 1;
    }

    /* 弹窗卡片本体 - 现代高质感生态科技白玉磨砂与高精微光边框 */
    .agri-modal-dialog {
      position: relative;
      width: 500px;
      max-width: min(500px, calc(100vw - 32px));
      background: linear-gradient(175deg, #ffffff 0%, #fbfdfb 50%, #f5f9f6 100%);
      border-radius: 20px;
      box-shadow:
        0 25px 60px -12px rgba(12, 28, 18, 0.38),
        0 0 0 1px rgba(255, 255, 255, 0.9) inset,
        0 0 40px var(--modal-glow, rgba(20, 101, 52, 0.15));
      border: 1px solid var(--modal-border, rgba(20, 101, 52, 0.24));
      overflow: hidden;
      transform: scale(0.92) translateY(12px);
      opacity: 0;
      transition: transform 0.24s cubic-bezier(0.16, 1, 0.3, 1), opacity 0.22s ease;
      display: flex;
      flex-direction: column;
      color: #1e293b;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", "PingFang SC", "Noto Sans SC", sans-serif;
    }
    .agri-modal-backdrop.agri-modal-visible .agri-modal-dialog {
      transform: scale(1) translateY(0);
      opacity: 1;
    }

    /* 顶部状态呼吸光条 */
    .agri-modal-glow-bar {
      height: 4px;
      width: 100%;
      background: linear-gradient(90deg, transparent 0%, var(--modal-color, #16a34a) 50%, transparent 100%);
      flex-shrink: 0;
    }

    /* 弹窗头部 */
    .agri-modal-header {
      padding: 22px 26px 14px;
      display: flex;
      align-items: center;
      gap: 14px;
      flex-shrink: 0;
    }

    /* 状态图标悬浮徽章 */
    .agri-modal-icon-badge {
      width: 46px;
      height: 46px;
      border-radius: 14px;
      display: flex;
      align-items: center;
      justify-content: center;
      background: var(--modal-icon-bg, rgba(22, 163, 74, 0.12));
      border: 1px solid var(--modal-icon-border, rgba(22, 163, 74, 0.28));
      color: var(--modal-color, #15803d);
      box-shadow: 0 4px 14px var(--modal-glow, rgba(22, 163, 74, 0.18));
      flex-shrink: 0;
    }
    .agri-modal-icon-badge svg {
      width: 25px;
      height: 25px;
      fill: currentColor;
    }

    /* 标题区 */
    .agri-modal-title-wrap {
      flex: 1;
      min-width: 0;
    }
    .agri-modal-title {
      margin: 0;
      font-size: 17.5px;
      font-weight: 700;
      letter-spacing: 0.2px;
      color: #0f172a;
      line-height: 1.35;
    }
    .agri-modal-subtitle {
      margin: 4px 0 0;
      font-size: 11.5px;
      color: #64748b;
      letter-spacing: 0.2px;
      display: flex;
      align-items: center;
      gap: 6px;
      font-weight: 500;
    }

    /* 关闭按钮 (✕) */
    .agri-modal-close-btn {
      background: #f1f5f9;
      border: 1px solid #e2e8f0;
      color: #64748b;
      cursor: pointer;
      width: 32px;
      height: 32px;
      border-radius: 10px;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: all 0.18s ease;
      flex-shrink: 0;
      margin-left: 6px;
    }
    .agri-modal-close-btn:hover {
      color: #0f172a;
      background: #e2e8f0;
      border-color: #cbd5e1;
      transform: rotate(90deg);
    }
    .agri-modal-close-btn svg {
      width: 16px;
      height: 16px;
    }

    /* 弹窗内容区 */
    .agri-modal-body {
      padding: 6px 26px 22px;
      font-size: 14px;
      line-height: 1.7;
      color: #334155;
      max-height: 60vh;
      overflow-y: auto;
      word-break: break-word;
    }
    .agri-modal-body::-webkit-scrollbar {
      width: 6px;
    }
    .agri-modal-body::-webkit-scrollbar-track {
      background: rgba(0, 0, 0, 0.03);
      border-radius: 10px;
    }
    .agri-modal-body::-webkit-scrollbar-thumb {
      background: rgba(0, 0, 0, 0.15);
      border-radius: 10px;
    }

    /* 警示与高危高亮 callout 框 */
    .agri-modal-callout-warning {
      background: #fffbeb;
      border: 1px solid #fde68a;
      color: #92400e;
      border-radius: 10px;
      padding: 10px 14px;
      margin-top: 10px;
      font-size: 13px;
      line-height: 1.6;
    }
    .agri-modal-callout-danger {
      background: #fef2f2;
      border: 1px solid #fecaca;
      color: #991b1b;
      border-radius: 10px;
      padding: 10px 14px;
      margin-top: 10px;
      font-size: 13px;
      line-height: 1.6;
    }

    /* Prompt 输入框 */
    .agri-modal-input {
      width: 100%;
      margin-top: 12px;
      padding: 10px 14px;
      font-size: 14px;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      color: #0f172a;
      outline: none;
      box-sizing: border-box;
      transition: all 0.2s;
    }
    .agri-modal-input:focus {
      border-color: var(--modal-color, #15803d);
      box-shadow: 0 0 0 3px var(--modal-glow, rgba(22, 163, 74, 0.2));
    }

    /* 底部操作区 */
    .agri-modal-footer {
      padding: 15px 26px 20px;
      display: flex;
      justify-content: flex-end;
      align-items: center;
      gap: 12px;
      background: #f8fafc;
      border-top: 1px solid #e2e8f0;
      flex-shrink: 0;
    }

    /* 按钮样式体系 */
    .agri-modal-btn {
      padding: 9.5px 24px;
      font-size: 13.5px;
      font-weight: 600;
      border-radius: 9px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      transition: all 0.18s cubic-bezier(0.16, 1, 0.3, 1);
      border: none;
      outline: none;
      user-select: none;
    }
    .agri-modal-btn:active {
      transform: scale(0.97);
    }

    /* 取消按钮 */
    .agri-modal-btn-cancel {
      background: #ffffff;
      border: 1px solid #cbd5e1;
      color: #475569;
    }
    .agri-modal-btn-cancel:hover {
      background: #f1f5f9;
      color: #0f172a;
      border-color: #94a3b8;
    }

    /* 确认主按钮 - 默认生态翡翠绿 */
    .agri-modal-btn-primary {
      background: linear-gradient(135deg, #16a34a 0%, #15803d 100%);
      color: #ffffff;
      box-shadow: 0 4px 14px rgba(22, 163, 74, 0.35);
    }
    .agri-modal-btn-primary:hover {
      background: linear-gradient(135deg, #22c55e 0%, #15803d 100%);
      box-shadow: 0 6px 18px rgba(22, 163, 74, 0.45);
      transform: translateY(-1px);
    }

    /* 危险主按钮 - 炽红 */
    .agri-modal-btn-danger {
      background: linear-gradient(135deg, #ef4444 0%, #dc2626 100%);
      color: #ffffff;
      box-shadow: 0 4px 14px rgba(239, 68, 68, 0.35);
    }
    .agri-modal-btn-danger:hover {
      background: linear-gradient(135deg, #f87171 0%, #dc2626 100%);
      box-shadow: 0 6px 18px rgba(239, 68, 68, 0.45);
      transform: translateY(-1px);
    }

    /* 警告主按钮 - 琥珀金 */
    .agri-modal-btn-warning {
      background: linear-gradient(135deg, #f59e0b 0%, #d97706 100%);
      color: #ffffff;
      box-shadow: 0 4px 14px rgba(245, 158, 11, 0.35);
    }
    .agri-modal-btn-warning:hover {
      background: linear-gradient(135deg, #fbbf24 0%, #d97706 100%);
      box-shadow: 0 6px 18px rgba(245, 158, 11, 0.45);
      transform: translateY(-1px);
    }

    /* 科技蓝主按钮 */
    .agri-modal-btn-info {
      background: linear-gradient(135deg, #0ea5e9 0%, #0284c7 100%);
      color: #ffffff;
      box-shadow: 0 4px 14px rgba(14, 165, 233, 0.35);
    }
    .agri-modal-btn-info:hover {
      background: linear-gradient(135deg, #38bdf8 0%, #0284c7 100%);
      box-shadow: 0 6px 18px rgba(14, 165, 233, 0.45);
      transform: translateY(-1px);
    }

    /* 5 种主题变量配置 */
    .agri-theme-confirm, .agri-theme-success {
      --modal-color: #15803d;
      --modal-border: rgba(22, 163, 74, 0.35);
      --modal-glow: rgba(22, 163, 74, 0.18);
      --modal-icon-bg: rgba(22, 163, 74, 0.1);
      --modal-icon-border: rgba(22, 163, 74, 0.28);
    }
    .agri-theme-warning {
      --modal-color: #d97706;
      --modal-border: rgba(217, 119, 6, 0.35);
      --modal-glow: rgba(217, 119, 6, 0.2);
      --modal-icon-bg: rgba(217, 119, 6, 0.1);
      --modal-icon-border: rgba(217, 119, 6, 0.28);
    }
    .agri-theme-danger {
      --modal-color: #dc2626;
      --modal-border: rgba(220, 38, 38, 0.35);
      --modal-glow: rgba(220, 38, 38, 0.2);
      --modal-icon-bg: rgba(220, 38, 38, 0.1);
      --modal-icon-border: rgba(220, 38, 38, 0.28);
    }
    .agri-theme-info {
      --modal-color: #0284c7;
      --modal-border: rgba(2, 132, 199, 0.35);
      --modal-glow: rgba(2, 132, 199, 0.18);
      --modal-icon-bg: rgba(2, 132, 199, 0.1);
      --modal-icon-border: rgba(2, 132, 199, 0.28);
    }
  `;

  // 1. 动态注入专属样式表
  let styleEl = document.getElementById(STYLE_ID);
  if (!styleEl) {
    styleEl = document.createElement('style');
    styleEl.id = STYLE_ID;
    document.head.appendChild(styleEl);
  }
  styleEl.textContent = CSS_CONTENT;

  // 2. 高精 SVG 矢量图标
  const ICONS = {
    success: `<svg viewBox="0 0 24 24"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15l-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z"/></svg>`,
    warning: `<svg viewBox="0 0 24 24"><path d="M1 21h22L12 2 1 21zm12-3h-2v-2h2v2zm0-4h-2v-4h2v4z"/></svg>`,
    danger: `<svg viewBox="0 0 24 24"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>`,
    info: `<svg viewBox="0 0 24 24"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-6h2v6zm0-8h-2V7h2v2z"/></svg>`,
    confirm: `<svg viewBox="0 0 24 24"><path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41L9 16.17z"/></svg>`,
    close: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>`
  };

  // 3. 智能推断类型与标题
  function inferTypeAndTitle(message, opts) {
    const text = String(message || '');
    let type = opts?.type;
    let title = opts?.title;
    let subtitle = opts?.subtitle;

    if (!type) {
      if (/彻底删除|永久删除|销毁|一键终止|强制杀死|清除|恢复系统初始|强制中断|不可逆|不可撤销/.test(text)) {
        type = 'danger';
      } else if (/⚠️|警告|请注意|风险|拦截|熔断|重复发布|异常/.test(text)) {
        type = 'warning';
      } else if (/✅|🎉|成功|已保存|已更新|已完成|导出成功|已入队|已生成/.test(text)) {
        type = 'success';
      } else if (opts?.isPrompt) {
        type = 'info';
      } else if (opts?.showCancel || /确定|确认|是否|启动|执行|测试|发布|？|\?/.test(text)) {
        type = 'confirm';
      } else {
        type = 'info';
      }
    }

    if (!title) {
      if (opts?.isPrompt) {
        title = '录入确认';
      } else {
        switch (type) {
          case 'success': title = '操作完成'; break;
          case 'warning': title = '系统预警提示'; break;
          case 'danger': title = '关键操作确认'; break;
          case 'confirm': title = '调度指令确认'; break;
          default: title = '系统提示'; break;
        }
      }
    }

    if (!subtitle) {
      subtitle = opts?.isPrompt ? '🌾 芋灵辉 · Agri Tech快速录入' : '🌾 芋灵辉 · Agri Tech生产调度';
    }

    return { type, title, subtitle };
  }

  // 4. 内容排版美化与 Callout 自动包装
  function formatModalBody(text, type) {
    if (!text) return '';
    const lines = String(text).split('\n');
    let html = '';
    let calloutLines = [];
    let isDanger = type === 'danger';

    function flushCallout() {
      if (calloutLines.length > 0) {
        const cls = isDanger ? 'agri-modal-callout-danger' : 'agri-modal-callout-warning';
        html += `<div class="${cls}">${calloutLines.join('<br>')}</div>`;
        calloutLines = [];
      }
    }

    lines.forEach(line => {
      const trimmed = line.trim();
      if (!trimmed) {
        flushCallout();
        html += '<div style="height:6px"></div>';
        return;
      }
      if (/^⚠️|注意|危险|不可撤销|不可恢复|警告/.test(trimmed)) {
        calloutLines.push(trimmed);
      } else {
        flushCallout();
        html += `<div style="margin-bottom:3px">${line}</div>`;
      }
    });
    flushCallout();
    return html;
  }

  // 5. 模态窗核心调度类
  class AgriModalManager {
    constructor() {
      this.currentBackdrop = null;
      this.activeResolve = null;
    }

    show(options = {}) {
      return new Promise((resolve) => {
        if (this.currentBackdrop) {
          this.close(false);
        }

        const rawMsg = options.message || '';
        const { type, title, subtitle } = inferTypeAndTitle(rawMsg, options);
        const isConfirm = options.showCancel || type === 'confirm' || type === 'danger';
        const isPrompt = options.isPrompt === true;
        const formattedBody = formatModalBody(rawMsg, type);

        const backdrop = document.createElement('div');
        backdrop.className = `agri-modal-backdrop agri-theme-${type}`;
        this.currentBackdrop = backdrop;
        this.activeResolve = resolve;

        const dialog = document.createElement('div');
        dialog.className = 'agri-modal-dialog';
        dialog.setAttribute('role', 'dialog');
        dialog.setAttribute('aria-modal', 'true');

        let primaryBtnClass = 'agri-modal-btn-primary';
        if (type === 'danger' || options.danger) primaryBtnClass = 'agri-modal-btn-danger';
        else if (type === 'warning') primaryBtnClass = 'agri-modal-btn-warning';
        else if (type === 'info') primaryBtnClass = 'agri-modal-btn-info';
        else if (type === 'confirm') primaryBtnClass = options.danger ? 'agri-modal-btn-danger' : 'agri-modal-btn-primary';

        let defaultConfirmText = '知道了';
        if (type === 'danger' || options.danger) {
          defaultConfirmText = '确认删除';
        } else if (isPrompt) {
          defaultConfirmText = '确认提交';
        } else if (isConfirm) {
          defaultConfirmText = '确认执行';
        }
        const confirmText = options.confirmText || defaultConfirmText;
        const cancelText = options.cancelText || '取消';

        dialog.innerHTML = `
          <div class="agri-modal-glow-bar"></div>
          <div class="agri-modal-header">
            <div class="agri-modal-icon-badge">
              ${ICONS[type] || ICONS.confirm}
            </div>
            <div class="agri-modal-title-wrap">
              <h3 class="agri-modal-title">${title}</h3>
              <p class="agri-modal-subtitle">${subtitle}</p>
            </div>
            <button type="button" class="agri-modal-close-btn" title="关闭 (Esc)" aria-label="Close">
              ${ICONS.close}
            </button>
          </div>
          <div class="agri-modal-body">
            <div>${formattedBody}</div>
            ${isPrompt ? `<input type="text" class="agri-modal-input" id="agri-modal-prompt-input" value="${options.defaultValue || ''}" placeholder="${options.placeholder || '请输入...'}" />` : ''}
          </div>
          <div class="agri-modal-footer">
            ${isConfirm ? `<button type="button" class="agri-modal-btn agri-modal-btn-cancel">${cancelText}</button>` : ''}
            <button type="button" class="agri-modal-btn ${primaryBtnClass}">${confirmText}</button>
          </div>
        `;

        backdrop.appendChild(dialog);
        document.body.appendChild(backdrop);

        requestAnimationFrame(() => {
          backdrop.classList.add('agri-modal-visible');
        });

        const confirmBtn = dialog.querySelector(`.${primaryBtnClass}`);
        const cancelBtn = dialog.querySelector('.agri-modal-btn-cancel');
        const closeBtn = dialog.querySelector('.agri-modal-close-btn');
        const promptInput = dialog.querySelector('#agri-modal-prompt-input');

        if (promptInput) {
          setTimeout(() => promptInput.focus(), 50);
        } else if (type === 'danger' && cancelBtn) {
          cancelBtn.focus();
        } else if (confirmBtn) {
          confirmBtn.focus();
        }

        const handleConfirm = () => {
          if (isPrompt && promptInput) {
            this.close(promptInput.value);
          } else {
            this.close(true);
          }
        };

        const handleCancel = () => {
          if (isPrompt) {
            this.close(null);
          } else {
            this.close(false);
          }
        };

        if (confirmBtn) confirmBtn.onclick = handleConfirm;
        if (cancelBtn) cancelBtn.onclick = handleCancel;
        if (closeBtn) closeBtn.onclick = handleCancel;

        backdrop.onclick = (e) => {
          if (e.target === backdrop && !options.lockBackdrop) {
            handleCancel();
          }
        };

        const keyHandler = (e) => {
          if (!this.currentBackdrop) return;
          if (e.key === 'Escape') {
            e.preventDefault();
            handleCancel();
          } else if (e.key === 'Enter') {
            if (document.activeElement !== cancelBtn) {
              e.preventDefault();
              handleConfirm();
            }
          }
        };
        backdrop._keyHandler = keyHandler;
        window.addEventListener('keydown', keyHandler);
      });
    }

    close(result) {
      if (!this.currentBackdrop) return;
      const backdrop = this.currentBackdrop;
      const resolve = this.activeResolve;

      if (backdrop._keyHandler) {
        window.removeEventListener('keydown', backdrop._keyHandler);
      }

      backdrop.classList.remove('agri-modal-visible');
      setTimeout(() => {
        if (backdrop.parentNode) {
          backdrop.parentNode.removeChild(backdrop);
        }
      }, 230);

      this.currentBackdrop = null;
      this.activeResolve = null;

      if (resolve) {
        resolve(result);
      }
    }

    alert(message, options = {}) {
      return this.show({
        message,
        showCancel: false,
        ...options
      });
    }

    confirm(message, options = {}) {
      return this.show({
        message,
        showCancel: true,
        ...options
      });
    }

    prompt(message, defaultValue = '', options = {}) {
      return this.show({
        message,
        showCancel: true,
        isPrompt: true,
        defaultValue,
        ...options
      });
    }

    success(message, options = {}) {
      return this.show({
        message,
        type: 'success',
        showCancel: false,
        ...options
      });
    }

    warning(message, options = {}) {
      return this.show({
        message,
        type: 'warning',
        ...options
      });
    }

    danger(message, options = {}) {
      return this.show({
        message,
        type: 'danger',
        danger: true,
        ...options
      });
    }
  }

  const manager = new AgriModalManager();

  // 挂载全局对象
  window.AgriModal = manager;
  window.showModalAlert = (msg, opts) => manager.alert(msg, opts);
  window.showModalConfirm = (msg, opts) => manager.confirm(msg, opts);
  window.showAlert = (msg, opts) => manager.alert(msg, opts);
  window.showConfirm = (msg, opts) => manager.confirm(msg, opts);

  // 备份原生接口
  window._nativeAlert = window.alert;
  window._nativeConfirm = window.confirm;
  window._nativePrompt = window.prompt;

  // 接管全局 window.alert 与 window.confirm
  window.alert = function(message, options) {
    try {
      return manager.alert(message, options);
    } catch (e) {
      console.warn('[AgriModal] alert fallback:', e);
      return window._nativeAlert(message);
    }
  };

  window.confirm = function(message, options) {
    try {
      return manager.confirm(message, options);
    } catch (e) {
      console.warn('[AgriModal] confirm fallback:', e);
      return window._nativeConfirm(message);
    }
  };

  window.prompt = function(message, defaultValue, options) {
    try {
      return manager.prompt(message, defaultValue, options);
    } catch (e) {
      console.warn('[AgriModal] prompt fallback:', e);
      return window._nativePrompt(message, defaultValue);
    }
  };

  console.log('🌾 [AgriModal] 全局中央高端生态科技模态交互系统已初始化完毕，alert/confirm/prompt 已全面接管。');
})();
