// Shared navigation only. Replay state and scientific data have their own owners.
const base = new URL('../', import.meta.url);
const fromWonderloom = new URLSearchParams(location.search).get('from') === 'wonderloom';
const article = (number, section) => `https://wonderloom.space/writing/articles/folds-${number}/#${section}`;
const pagePath = location.pathname.replace(/index\.html$/, '');
const contexts = document.querySelectorAll('[data-article-context]');
function updateArticle() {
  if (!contexts.length) return;
  const state = new URLSearchParams(location.hash.slice(1));
  let target;
  if (pagePath.endsWith('/grow/')) {
    target = {fork:[2,'4-花边有多宽'],frond:[2,'4-花边有多宽'],coil:[3,'2-隔着一条缝'],overfold:[3,'4-找一条折痕']}[state.get('scene')] || [3,'4-找一条折痕'];
  } else if (pagePath.endsWith('/web/')) {
    target = {about:[4,'2-橙子皮上的圆'],nature:[3,'5-下了一天雨'],ear:[3,'3-拍木耳'],attachment:[3,'3-拍木耳'],edge:[2,'4-花边有多宽']}[state.get('view')] || [2,'3-数波浪'];
  } else if (pagePath.endsWith('growth.html')) target = [3,'3-拍木耳'];
  else target = [2,'5-再开一条脑沟'];
  for (const context of contexts) context.href = article(...target);
}
updateArticle();
addEventListener('hashchange', updateArticle);
addEventListener('folds:statechange', updateArticle);
for (const link of document.querySelectorAll('[data-wonderloom-return]')) link.hidden = !fromWonderloom;
if (fromWonderloom) {
  function carry(element, attribute) {
    const raw = element.getAttribute(attribute);
    if (!raw || raw.startsWith('#')) return;
    const url = new URL(raw, location.href);
    if (url.origin === base.origin && url.pathname.startsWith(base.pathname) && /(?:\/|\.html)$/.test(url.pathname)) {
      url.searchParams.set('from', 'wonderloom');
      element.setAttribute(attribute, url.href);
    }
  }
  for (const link of document.querySelectorAll('a[href]')) carry(link, 'href');
  for (const frame of document.querySelectorAll('iframe[src]')) carry(frame, 'src');
  // Also cover evidence links created after asynchronous replay reads.
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href]');
    if (link) carry(link, 'href');
  }, true);
}
