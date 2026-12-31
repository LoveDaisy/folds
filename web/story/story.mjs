const motion = matchMedia('(prefers-reduced-motion: no-preference)');
const slider = document.querySelector('.split input');
slider.hidden = false;
function compare() {
  slider.parentElement.style.setProperty('--seam', slider.value + '%');
  slider.setAttribute('aria-valuetext', `核桃仁 ${slider.value}%，大脑皮层 ${100 - slider.value}%`);
}
slider.addEventListener('input', compare);
window.addEventListener('pageshow', compare);
compare();

// No source URL is assigned until an exhibit approaches the viewport. Keep the
// same element (and responsive candidate) for prefetch, decoding and display.
const loads = new WeakMap();
function loadImage(image) {
  if (!loads.has(image)) {
    const pending = (async () => {
      if (image.dataset.src) {
        if (image.dataset.sizes) image.sizes = image.dataset.sizes;
        if (image.dataset.srcset) image.srcset = image.dataset.srcset;
        image.src = image.dataset.src;
      }
      await image.decode();
    })();
    loads.set(image, pending);
    pending.catch(() => loads.delete(image)); // A later explicit choice may retry.
  }
  return loads.get(image);
}
const nearby = new IntersectionObserver(entries => {
  for (const {target, isIntersecting} of entries) {
    if (!isIntersecting) continue;
    nearby.unobserve(target);
    if (target.matches('.views')) {
      target.dataset.near = 'true';
      loadImage(target.querySelector('img')).catch(() => {});
    } else loadImage(target).catch(() => {});
  }
}, {rootMargin: '240px 0px'});

// All linked views remain readable, in source order, without JavaScript.
for (const plate of document.querySelectorAll('.views')) {
  const images = [...plate.querySelectorAll(':scope > img')];
  const caption = plate.querySelector('figcaption');
  const original = document.createElement('a');
  original.className = 'original';
  original.textContent = '高清原图 ↗';
  const controls = document.createElement('div');
  controls.className = 'choices';
  controls.setAttribute('role', 'group');
  controls.setAttribute('aria-label', caption.textContent);
  let request = 0;
  function show(index) {
    images.forEach((image, i) => {
      image.classList.toggle('selected', i === index);
      image.setAttribute('aria-hidden', i !== index);
      controls.children[i].setAttribute('aria-pressed', i === index);
    });
    original.href = images[index].dataset.original || images[index].dataset.src;
    original.setAttribute('aria-label', `查看${caption.firstChild.textContent} · ${images[index].dataset.view}高清原图`);
  }
  async function select(index) {
    const ticket = ++request;
    plate.setAttribute('aria-busy', 'true');
    try {
      await loadImage(images[index]);
      if (ticket === request) show(index);
    } catch {
      controls.children[index].title = '图片暂未载入，请重试';
    } finally {
      if (ticket === request) plate.removeAttribute('aria-busy');
    }
  }
  images.forEach((image, i) => {
    const button = document.createElement('button');
    button.textContent = image.dataset.view;
    button.addEventListener('click', () => select(i));
    // Intent prefetch is restricted to an exhibit already near the viewport.
    for (const event of ['pointerenter', 'focus']) button.addEventListener(event, () => {
      if (plate.dataset.near) loadImage(image).catch(() => {});
    });
    controls.append(button);
  });
  caption.append(controls, original);
  show(0);
  plate.classList.add('ready');
  nearby.observe(plate);
}
document.querySelectorAll('img[data-src]:not([data-view])').forEach(image => nearby.observe(image));

// A responsive Image selects the poster candidate without downloading its
// original first. Reuse that exact URL for the video (the HTTP cache is shared).
async function setPoster(video) {
  const image = new Image();
  image.sizes = `${Math.ceil(video.getBoundingClientRect().width)}px`;
  if (video.dataset.posterSrcset) image.srcset = video.dataset.posterSrcset;
  image.src = video.dataset.poster;
  try {
    await image.decode();
    video.poster = image.currentSrc;
  } catch { /* Native controls and the clip remain available. */ }
}

// The standard-library server ignores Range. Give native controls a seekable
// local file as each short clip approaches the viewport. Keep the MP4 fallback.
const prepare = new IntersectionObserver(async entries => {
  for (const {isIntersecting, target: video} of entries) {
    if (!isIntersecting) continue;
    prepare.unobserve(video);
    setPoster(video);
    try {
      const response = await fetch(video.src);
      if (response.ok) {
        const clip = await response.blob();
        if (video.paused && !video.currentTime) video.src = URL.createObjectURL(clip);
      }
    } catch {
      // The original src can still play natively.
    }
    watch(video);
  }
}, {rootMargin: '240px 0px'});
document.querySelectorAll('video').forEach(video => prepare.observe(video));

function watch(video) {
  let visible = false;
  let auto = true;
  function update() {
    if (!visible || document.hidden) {
      video.pause();
    } else if (auto && motion.matches) {
      video.play().catch(() => {}); // Some browsers require a tap.
    }
  }
  // Honor a reader's pause across scrolling away and returning.
  video.addEventListener('pause', () => {
    if (visible && !document.hidden && video.paused) auto = false;
  });
  video.addEventListener('play', () => { auto = true; });
  document.addEventListener('visibilitychange', update);
  motion.addEventListener('change', () => {
    if (!motion.matches) video.pause();
  });
  new IntersectionObserver(([entry]) => {
    visible = entry.intersectionRatio >= .35;
    update();
  }, {threshold: .35}).observe(video);
}

const active = new IntersectionObserver(entries => {
  for (const entry of entries) {
    const link = document.querySelector(`nav a[href="#${entry.target.id}"]`);
    if (entry.isIntersecting) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  }
}, {rootMargin: '-15% 0px -65% 0px'});
document.querySelectorAll('section').forEach(section => active.observe(section));

if (motion.matches) {
  const reveal = new IntersectionObserver(entries => {
    for (const {target, isIntersecting} of entries) {
      if (!isIntersecting) continue;
      target.classList.add('arrive');
      reveal.unobserve(target);
    }
  });
  document.querySelectorAll('section :is(h2, h3, p, figure)').forEach(node => reveal.observe(node));
}
