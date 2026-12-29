const passage = document.getElementById('passage');
const title = document.getElementById('reference-title');
const text = document.getElementById('verse-text');
const video = document.getElementById('projector-background-video');
let previous = '';
let displayed = null;
let previousContent = '';

function fit() {
  if (passage.hidden) return;
  const song = passage.dataset.kind === 'song';
  const liveText = passage.dataset.kind === 'live_text';
  fitVerseText(text, Math.min(passage.clientWidth * (song ? .1 : .11), innerHeight * (song ? .15 : .17)), liveText ? Math.max(8, Math.floor(innerHeight * .025)) : song ? 28 : 1);
  if (liveText) window.checkMediaOverflow?.(displayed, text);
}

function draw(slide) {
  const standalone = window.drawStandaloneMedia?.(slide);
  if (standalone) {
    displayed = slide; previous = ''; previousContent = ''; passage.hidden = true;
    document.body.classList.toggle('screen-black', Boolean(slide.black));
    document.body.style.backgroundImage = ''; video.hidden = true; video.pause(); video.removeAttribute('src');
    return;
  }
  const key = JSON.stringify(slide);
  if (key === previous) return;
  previous = key;
  const content = slide && !slide.black && !slide.clear ? JSON.stringify([slide.kind, slide.title, slide.texts]) : '';
  const animate = Boolean(content && previousContent && content !== previousContent);
  previousContent = content;
  displayed = slide;
  applyThemeColor(slide?.theme_color || DEFAULT_THEME_COLOR);
  passage.dataset.kind = slide?.kind || '';
  const black = !slide || Boolean(slide.black);
  passage.hidden = black || Boolean(slide.clear);
  document.body.classList.toggle('screen-black', black);
  const isVideo = !black && /\.(mp4|webm)(\?|$)/i.test(slide?.background || '');
  document.body.style.backgroundImage = !black && slide.background && !isVideo ? `linear-gradient(#0009, #0009), url("${slide.background}")` : '';
  if (isVideo && video.getAttribute('src') !== slide.background) { video.src = slide.background; video.play().catch(() => {}); }
  video.hidden = !isVideo;
  if (!isVideo) { video.pause(); video.removeAttribute('src'); }
  document.body.classList.toggle('custom-background', Boolean(slide?.background));
  document.body.classList.toggle('video-background', isVideo);
  text.replaceChildren();
  title.hidden = ['song', 'live_text'].includes(slide?.kind);
  title.textContent = title.hidden ? '' : slide?.title || '';
  if (black || slide.clear) return;
  title.lang = slide.language;
  for (const [language, verse] of Object.entries(slide.texts)) {
    const paragraph = document.createElement('p');
    paragraph.lang = language;
    paragraph.textContent = verse;
    const highlight = slide.highlight;
    if (highlight?.language === language) {
      const mark = document.createElement('mark');
      mark.textContent = verse.slice(highlight.start, highlight.end);
      paragraph.replaceChildren(document.createTextNode(verse.slice(0, highlight.start)), mark,
        document.createTextNode(verse.slice(highlight.end)));
    }
    text.append(paragraph);
  }
  fit();
  if (animate) {
    passage.classList.remove('slide-enter');
    void passage.offsetWidth;
    passage.classList.add('slide-enter');
  }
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
new ResizeObserver(fit).observe(passage);
document.addEventListener('dblclick', fullscreen);
document.addEventListener('keydown', event => {
  if (window.top === window.self && displayed?.kind === 'song' &&
      (event.key === 'ArrowLeft' || event.key === 'ArrowRight')) {
    event.preventDefault();
    fetch('/api/songs/stanza-step', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({step: event.key === 'ArrowLeft' ? -1 : 1})}).catch(() => {});
    return;
  }
  if (event.key.toLowerCase() === 'f' && !event.repeat) fullscreen();
});
if (window.top === window.self) window.addEventListener('pagehide', () => {
  fetch('/api/blank', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}', keepalive: true}).catch(() => {});
});
sync();
