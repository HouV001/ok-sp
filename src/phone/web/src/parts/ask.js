// Asks once more before something is done.
import { h, paint } from '../core/dom.js';

export function ask({ title, lines = [], yes, danger = false }, act) {
  const box = document.createElement('dialog');
  const button = (text, kind, then) => h('button', { class: `big ${kind}`, type: 'button', onclick: () => { box.close(); then?.(); } }, text);
  box.setAttribute('aria-label', title);
  paint(box, [h('h2', {}, title), lines.map(line => h('p', {}, line)), button(yes, danger ? 'danger' : '', act), button('取消', 'soft')]);
  box.addEventListener('close', () => box.remove());
  box.addEventListener('click', event => { if (event.target === box) box.close(); }); // Beside it.
  document.body.append(box);
  box.showModal();
}
