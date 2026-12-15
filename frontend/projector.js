const passage = document.getElementById('passage');
const title = document.getElementById('reference-title');
const text = document.getElementById('verse-text');
let previous = '';

function fit() {
  if (passage.hidden) return;
  let low = 1, high = Math.min(innerWidth * .09, innerHeight * .15);
  while (high - low > 1) {
    const size = (low + high) / 2;
    passage.style.fontSize = size + 'px';
    if (passage.offsetHeight > innerHeight * .9 || passage.scrollWidth > passage.clientWidth) high = size;
    else low = size;
  }
  passage.style.fontSize = Math.floor(low) + 'px';
}

function draw(slide) {
  const key = JSON.stringify(slide);
  if (key === previous) return;
  previous = key;
  passage.hidden = !slide;
  text.replaceChildren();
  title.textContent = slide?.title || '';
  if (!slide) return;
  title.lang = slide.language;
  for (const [language, verse] of Object.entries(slide.texts)) {
    const paragraph = document.createElement('p');
    paragraph.lang = language;
    paragraph.textContent = verse;
    text.append(paragraph);
  }
  fit();
}

async function sync() {
  try {
    const response = await fetch('/api/projection', {cache: 'no-store', signal: AbortSignal.timeout(3000)});
    if (!response.ok) throw new Error();
    draw(await response.json());
  } catch {
    draw(null);
  }
  setTimeout(sync, 250);
}

async function fullscreen() {
  if (window.pywebview?.api) return window.pywebview.api.fullscreen();
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch {
    // The browser's own full-screen command is still available.
  }
}
window.addEventListener('resize', fit);
document.fonts.ready.then(fit);
document.addEventListener('dblclick', fullscreen);
document.addEventListener('keydown', event => {
  if (event.key.toLowerCase() === 'f' && !event.repeat) fullscreen();
});
sync();
