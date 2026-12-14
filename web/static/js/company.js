(() => {
  const body = document.body;
  const menuButton = document.querySelector('.menu-toggle');
  const nav = document.querySelector('.main-nav');
  const dialog = document.getElementById('miniprogram-dialog');
  const closeButton = dialog?.querySelector('.dialog-close');
  const copyButton = dialog?.querySelector('.copy-name');
  const copyStatus = dialog?.querySelector('.copy-status');

  function setMenu(open) {
    body.classList.toggle('menu-open', open);
    menuButton?.setAttribute('aria-expanded', String(open));
    menuButton?.setAttribute('aria-label', open ? '关闭导航菜单' : '打开导航菜单');
  }

  menuButton?.addEventListener('click', () => setMenu(!body.classList.contains('menu-open')));
  nav?.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => setMenu(false)));

  document.querySelectorAll('.js-open-miniprogram').forEach((button) => {
    button.addEventListener('click', () => {
      setMenu(false);
      if (typeof dialog?.showModal === 'function') dialog.showModal();
    });
  });

  closeButton?.addEventListener('click', () => dialog.close());
  dialog?.addEventListener('click', (event) => {
    const rect = dialog.getBoundingClientRect();
    const outside = event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom;
    if (outside) dialog.close();
  });

  copyButton?.addEventListener('click', async () => {
    const text = copyButton.dataset.copy || '';
    try {
      await navigator.clipboard.writeText(text);
      copyStatus.textContent = '已复制，打开微信搜索即可';
      copyButton.textContent = '✓ 已复制小程序名称';
    } catch (_) {
      copyStatus.textContent = `请手动复制：${text}`;
    }
  });

  const reveals = document.querySelectorAll('.reveal');
  if (!('IntersectionObserver' in window)) {
    reveals.forEach((item) => item.classList.add('is-visible'));
    return;
  }

  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        entry.target.classList.add('is-visible');
        observer.unobserve(entry.target);
      }
    });
  }, { threshold: 0.12 });

  reveals.forEach((item, index) => {
    item.style.transitionDelay = `${Math.min(index % 3, 2) * 90}ms`;
    observer.observe(item);
  });
})();
