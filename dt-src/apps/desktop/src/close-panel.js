(() => {
  const values = new URLSearchParams(location.search);
  document.documentElement.lang = values.get('language') || 'en';
  document.documentElement.dataset.theme = values.get('theme');
  document.title = values.get('question');
  const icon = values.get('icon');
  if (icon) document.getElementById('mark').src = icon;
  for (const element of document.querySelectorAll('[data-copy]')) element.textContent = values.get(element.dataset.copy);
  const buttons = ['background', 'quit', 'cancel'].map(id => document.getElementById(id));
  for (const button of buttons) button.addEventListener('click', () => { location.hash = button.id; });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault(); location.hash = 'cancel'; }
    if (event.key === 'Tab') {
      event.preventDefault();
      const current = buttons.indexOf(document.activeElement);
      buttons[(current + (event.shiftKey ? 2 : 1)) % 3].focus();
    }
  });
  buttons[0].focus({ preventScroll:true });
})();
