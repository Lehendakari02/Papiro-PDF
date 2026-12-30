// The page works without this file: it only marks the download of the visitor's
// system, shows the next steps after a click and offers to share on a phone.
(() => {
  const agent = navigator.userAgent;
  // An iPad says it is a Mac: the touch screen gives it away.
  const phone = /Android|iPhone|iPad|iPod/.test(agent) ||
    (/Macintosh/.test(agent) && navigator.maxTouchPoints > 1);
  const system = /Macintosh/.test(agent) ? 'mac' : /Linux|X11|CrOS/.test(agent) ? 'linux' : 'windows';
  const gets = document.getElementById('gets');

  if (phone) {
    document.getElementById('phone').hidden = false;
    for (const link of gets.children) link.classList.remove('on');
  } else {
    for (const link of gets.children) link.classList.toggle('on', link.dataset.os === system);
  }

  const button = document.getElementById('share');
  const label = button.textContent;
  button.addEventListener('click', async () => {
    const url = document.querySelector('link[rel=canonical]').href;
    try {
      if (navigator.share) {
        await navigator.share({ title: 'Papiro PDF', url });
      } else {
        await navigator.clipboard.writeText(url);
        button.textContent = button.dataset.copied;
        setTimeout(() => { button.textContent = label; }, 2500);
      }
    } catch (error) {
      // Closing the share panel lands here too: only a real failure needs help.
      if (error.name !== 'AbortError') window.prompt(label, url);
    }
  });

  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-steps]');
    if (!link || phone) return;
    const steps = document.getElementById(link.dataset.steps);
    // After the browser has started the download, not before.
    setTimeout(() => {
      for (const note of document.querySelectorAll('.started')) note.textContent = '';
      const note = steps.querySelector('.started');
      note.textContent = note.dataset.text;
      steps.scrollIntoView({ block: 'start' });
      steps.focus({ preventScroll: true });
    }, 500);
  });
})();
