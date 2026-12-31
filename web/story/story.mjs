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

// All views remain readable, in source order, without JavaScript.
for (const plate of document.querySelectorAll('.views')) {
  const images = [...plate.querySelectorAll('img')];
  const caption = plate.querySelector('figcaption');
  const controls = document.createElement('div');
  controls.className = 'choices';
  controls.setAttribute('role', 'group');
  controls.setAttribute('aria-label', caption.textContent);
  function select(index) {
    images.forEach((image, i) => {
      image.classList.toggle('selected', i === index);
      image.setAttribute('aria-hidden', i !== index);
      controls.children[i].setAttribute('aria-pressed', i === index);
    });
  }
  images.forEach((image, i) => {
    const button = document.createElement('button');
    button.textContent = image.dataset.view;
    button.addEventListener('click', () => select(i));
    controls.append(button);
  });
  caption.append(controls);
  select(0);
  plate.classList.add('ready');
}

// The standard-library server ignores Range. Give native controls a seekable
// local file as each short clip approaches the viewport. Keep the MP4 fallback.
const prepare = new IntersectionObserver(async entries => {
  for (const {isIntersecting, target: video} of entries) {
    if (!isIntersecting) continue;
    prepare.unobserve(video);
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
}, {rootMargin: '500px 0px'});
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
