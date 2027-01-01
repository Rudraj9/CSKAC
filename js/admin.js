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
// On a phone the tabs are wider than the screen, so slide to the current one.
var tab = document.querySelector('.atabs [aria-current]');
if (tab) tab.parentNode.scrollLeft = tab.offsetLeft - tab.parentNode.offsetLeft - (tab.parentNode.clientWidth - tab.offsetWidth) / 2;
// Sign-in pages: show the password, and warn when Caps Lock is on.
document.querySelectorAll('[data-show]').forEach(function (button) {
  var input = button.parentNode.querySelector('input');
  var note = button.parentNode.parentNode.querySelector('[data-caps]');
  var show = function (on) {
    input.type = on ? 'text' : 'password';
    button.textContent = on ? 'Hide' : 'Show';
    button.setAttribute('aria-pressed', String(on));
  };
  button.hidden = false;
  button.setAttribute('aria-label', 'Show password');
  button.addEventListener('click', function () { show(input.type === 'password'); input.focus(); });
  input.form.addEventListener('submit', function () { show(false); });   // so browsers offer to save it as a password
  input.addEventListener('keyup', function (e) {
    note.textContent = e.getModifierState && e.getModifierState('CapsLock') ? 'Caps Lock is on.' : '';
  });
  input.addEventListener('blur', function () { note.textContent = ''; });
});
