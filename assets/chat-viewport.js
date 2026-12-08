/* Follow Safari's visible viewport, including its automatic keyboard pan. */
(() => {
  'use strict';
  const input = document.getElementById('chatInput');
  const messages = document.getElementById('chatMessages');
  const root = document.documentElement;
  const viewport = window.visualViewport;
  let orientation = (window.screen.orientation || {}).type
    ? window.screen.orientation.type.split('-')[0]
    : (window.screen.window.screen.width > window.screen.height ? 'landscape' : 'portrait');
  let restingHeight = window.innerHeight;
  let keyboardOpen = false;
  let frame = 0;
  let previousHeight = messages.clientHeight;

  function fit() {
    frame = 0;
    // Zoom is an accessibility feature, not a keyboard resize.
    if (viewport && Math.abs(viewport.scale - 1) > 0.05) return;
    const width = window.innerWidth;
    const height = viewport ? viewport.height : window.innerHeight;
    const focused = document.activeElement === input;
    const currentOrientation = (window.screen.orientation || {}).type;
    const nextOrientation = currentOrientation
      ? currentOrientation.split('-')[0]
      : (window.screen.width > window.screen.height ? 'landscape' : 'portrait');
    if (nextOrientation !== orientation) {
      orientation = nextOrientation;
      restingHeight = window.innerHeight;
    }
    if (!focused && !keyboardOpen) restingHeight = Math.max(height, window.innerHeight);
    else restingHeight = Math.max(restingHeight, window.innerHeight);
    const reduced = restingHeight - height > 120;
    // Keep the compact layout through blur until the keyboard actually closes.
    keyboardOpen = width <= 760 && reduced && (focused || keyboardOpen);
    const bottomGap = messages.scrollHeight - messages.scrollTop - previousHeight;
    root.style.setProperty('--app-height', height + 'px');
    root.style.setProperty('--app-top', Math.max(0, viewport ? viewport.offsetTop : 0) + 'px');
    document.body.classList.toggle('keyboard-open', keyboardOpen);
    previousHeight = messages.clientHeight;
    if (bottomGap < 64) messages.scrollTop = messages.scrollHeight;
  }
  function schedule() {
    if (!frame) frame = window.requestAnimationFrame(fit);
  }
  window.addEventListener('resize', schedule);
  window.addEventListener('orientationchange', () => {
    restingHeight = 0;
    keyboardOpen = false;
    schedule();
  });
  if (viewport) {
    viewport.addEventListener('resize', schedule);
    viewport.addEventListener('scroll', schedule);
  }
  input.addEventListener('focus', schedule);
  input.addEventListener('blur', schedule);
  fit();
})();
