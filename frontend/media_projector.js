/* Standalone media uses the same projector page, including its muted embedded preview. */
(() => {
  const preview = window.top !== window.self || new URLSearchParams(location.search).has('preview');
  const container = document.createElement('div');
  container.id = 'standalone-media'; container.hidden = true;
  document.body.append(container);
  const overflow = document.createElement('div');
  overflow.id = 'media-overflow'; overflow.hidden = true;
  overflow.textContent = 'Text exceeds the readable display area. Shorten the text.';
  document.body.append(overflow);
  let player = null, currentUrl = null;
  function release() {
    if (player?.tagName === 'VIDEO') { player.pause(); player.removeAttribute('src'); player.load(); }
    container.replaceChildren(); player = null; currentUrl = null;
  }
  window.drawStandaloneMedia = slide => {
    const standalone = ['media_image','media_video'].includes(slide?.kind);
    if (!standalone) {
      if (player) { release(); overflow.hidden = true; }
      if (slide?.kind !== 'live_text' || slide.black) overflow.hidden = true;
      container.hidden = true; return false;
    }
    container.hidden = !!slide.black;
    if (currentUrl !== slide.url) {
      release();
      player = document.createElement(slide.kind === 'media_video' ? 'video' : 'img');
      player.src = slide.url; currentUrl = slide.url;
      if (player.tagName === 'VIDEO') { player.playsInline = true; player.preload = 'auto'; player.muted = preview; }
      player.addEventListener('error', () => {
        overflow.textContent = 'Unable to decode this media with the current runtime.';
        overflow.hidden = false;
      });
      container.append(player);
    }
    player.style.objectFit = {fit:'contain',fill:'cover',stretch:'fill'}[slide.fit] || 'contain';
    if (player.tagName === 'VIDEO') {
      const state = slide.playback;
      let position = state.position + (state.playing && !slide.black ? Date.now() / 1000 - state.started : 0);
      if (state.duration) position = state.loop ? position % state.duration : Math.min(state.duration, position);
      player.muted = preview || state.muted || slide.black;
      player.volume = state.volume;
      player.loop = state.loop;
      if (player.readyState && Math.abs(player.currentTime - position) > .65) player.currentTime = Math.max(0, position);
      if (state.playing && !slide.black && (!state.duration || position < state.duration || state.loop)) {
        if (player.paused) player.play().catch(() => {
          overflow.textContent = 'Playback unavailable. Try Play again or choose a compatible video.';
          overflow.hidden = false;
        });
      } else player.pause();
    }
    return true;
  };
  window.checkMediaOverflow = (slide, text) => {
    if (slide?.kind !== 'live_text') return;
    // Use the same readable minimum relative to the preview and projector size.
    overflow.textContent = 'Text exceeds the readable display area. Shorten the text.';
    overflow.hidden = text.scrollHeight <= text.clientHeight && text.scrollWidth <= text.clientWidth;
  };
})();
