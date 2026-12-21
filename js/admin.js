/* Small helpers for the admin area. */
document.addEventListener('submit', function (e) {
  var question = e.target.getAttribute('data-confirm');
  if (question && !window.confirm(question)) { e.preventDefault(); return; }
  var button = e.target.querySelector('[data-busy]');
  if (button) { button.disabled = true; button.textContent = button.getAttribute('data-busy'); }
});
document.addEventListener('change', function (e) {
  if (e.target.type !== 'file') return;
  var count = e.target.parentNode.querySelector('[data-count]');
  var n = e.target.files.length;
  if (count) count.textContent = n ? n + (n === 1 ? ' photo chosen' : ' photos chosen') : '';
});
