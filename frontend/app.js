const $ = id => document.getElementById(id);
let books = [], state = {}, revision = -1, busy = false;
let correctionSample = null;
let nextListenAttempt = 0, listenRetryMs = 5000;
let listening = true;
let projector;
let projectorOpen = false;
let entry = null;
let selecting = false;
let highlightedBook = -1;
let activeView = 'bible';
let previewFitScheduled = false;
let verseHighlight = null;
function fitPreview() {
  const stage = $('stage');
  const passage = $('passage');
  if (stage.hidden || passage.hidden) return;
  const maximum = document.querySelector('.reader').classList.contains('verse-only') ? 80 : 48;
  fitVerseText($('verse-text'), Math.min(maximum, passage.clientWidth * .1, stage.clientHeight * .16));
}
function schedulePreviewFit() {
  if (previewFitScheduled) return;
  previewFitScheduled = true;
  requestAnimationFrame(() => { previewFitScheduled = false; fitPreview(); });
}
async function api(path, data) {
  const response = await fetch('/api/' + path, data === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Request failed.');
  return result;
}
function options(element, count, selected) {
  const list = $(element.id + '-options');
  if (list.children.length !== count) {
    list.replaceChildren();
    for (let i = 1; i <= count; i++) {
      const option = document.createElement('div');
      option.id = element.id + '-option-' + i;
      option.setAttribute('role', 'option');
      option.dataset.value = String(i);
      option.textContent = String(i);
      list.append(option);
    }
  }
  element.value = String(selected || '');
  element.textContent = element.value || '—';
  element.disabled = !count;
}
function verseCount(book, chapter) {
  if (!book || !chapter) return 0;
  const en = book.chapters[chapter - 1], ta = book.tamil_chapters[chapter - 1];
  return state.translation === 'both' ? Math.min(en, ta) : state.translation === 'ta' ? ta : en;
}
function neighbour(step) {
  if (!state.verse) return null;
  let index = books.findIndex(b => b.name === state.book);
  let chapter = state.chapter, verse = state.verse + step;
  if (verse < 1) {
    if (--chapter < 1) {
      if (--index < 0) return null;
      chapter = books[index].chapters.length;
    }
    verse = verseCount(books[index], chapter);
  } else if (verse > verseCount(books[index], chapter)) {
    if (++chapter > books[index].chapters.length) {
      if (++index === books.length) return null;
      chapter = 1;
    }
    verse = 1;
  }
  return {book: books[index].name, chapter, verse};
}
function showSelection(next) {
  const book = books.find(b => b.name === next.book);
  $('book').value = next.book || '';
  if (document.activeElement !== $('book-search')) $('book-search').value = book ? `${book.name} / ${book.tamil}` : '';
  options($('chapter'), book?.chapters.length || 0, next.chapter);
  options($('verse'), verseCount(book, next.chapter), next.verse);
  $('list-verses').disabled = $('verse-list').hidden && (!book || !next.chapter);
}
function closeBookResults() {
  $('book-results').hidden = true;
  $('book-search').setAttribute('aria-expanded', 'false');
  $('book-search').removeAttribute('aria-activedescendant');
  highlightedBook = -1;
}
function findBooks(query) {
  const normalize = value => value.toLocaleLowerCase().replace(/\s+/g, '');
  const term = normalize(query);
  if (!term) return books.slice(0, 12);
  return books.filter(book => normalize(book.name).startsWith(term) ||
    normalize(book.tamil).startsWith(term));
}
function renderBookResults() {
  const results = findBooks($('book-search').value);
  const list = $('book-results');
  list.replaceChildren();
  highlightedBook = results.length ? 0 : -1;
  results.slice(0, 12).forEach((book, index) => {
    const option = document.createElement('button');
    option.type = 'button'; option.role = 'option'; option.id = `book-option-${index}`;
    option.setAttribute('aria-selected', String(index === highlightedBook));
    option.dataset.book = book.name;
    const name = document.createElement('strong'); name.textContent = book.name;
    const tamil = document.createElement('span'); tamil.textContent = book.tamil;
    option.append(name, tamil);
    option.onpointerdown = event => event.preventDefault();
    option.onclick = () => chooseBook(book.name);
    list.append(option);
  });
  list.hidden = results.length === 0;
  $('book-search').setAttribute('aria-expanded', String(!list.hidden));
  if (results.length) $('book-search').setAttribute('aria-activedescendant', 'book-option-0');
  else $('book-search').removeAttribute('aria-activedescendant');
}
function chooseBook(name) {
  const found = books.find(book => book.name === name);
  if (!found) return;
  $('book-search').value = `${found.name} / ${found.tamil}`;
  closeBookResults();
  selectReference({book: name}).then(() => $('chapter').focus());
}
function render(next) {
  if (next.revision < revision) return;
  const changed = next.book !== state.book || next.chapter !== state.chapter || next.verse !== state.verse;
  if ($('controls').hidden && changed) {
    window.scrollTo(0, 0);
  }
  if (next.songs_changed !== state.songs_changed ) window.refreshPhoneSongs?.();
  if (next.media_changed !== state.media_changed && activeView === 'media') window.loadMedia?.();
  if (next.close_changed !== state.close_changed && !next.live && projectorOpen) $('close-screen').onclick();
  state = next;
  applyThemeColor(next.theme_color || DEFAULT_THEME_COLOR);
  $('theme-color').value = next.theme_color || DEFAULT_THEME_COLOR;
  if (window.renderSongState) window.renderSongState(next);
  applyBackground(next.background, next.backgrounds || []);
  renderBackgroundGallery(next.backgrounds || []);
  $('translation').value = next.translation;
  if (next.models?.includes(next.model)) $('model').value = next.model;
  for (const option of $('model').options) option.disabled = !next.models?.includes(option.value);
  $('model').disabled = activeCorrection() || !(next.models?.length > 1) ||
    next.status === 'loading' || next.status === 'stopping';
  $('close-screen').disabled = !(next.projector_open || (projectorOpen && projector && !projector.closed));
  renderRecentVerses(next.recent_verses || []);
  if (next.live && !projectorOpen && !activeCorrection()) openProjector();
  $('live').textContent = next.live ? 'Live · ' + next.live : 'Screen black';
  $('live').classList.toggle('on', Boolean(next.live));
  $('microphone').textContent = listening ? 'Stop listening' : 'Start listening';
  $('microphone').disabled = activeCorrection() || next.status === 'stopping';
  $('microphone').setAttribute('aria-pressed', String(listening));
  $('heard').textContent = next.transcript ? `Heard: ${next.transcript}` : '';
  const score = next.book_score;
  $('book-score').textContent = score && score.book === next.book
    ? `${score.book} · ${score.kind}: ${score.score}/100${score.gap == null ? '' : ' · Audio gap: ' + score.gap + ' (lower is better)'}. Match strength, not probability of correctness.`
    : next.book ? 'Book confidence score unavailable for this reading.' : '';
  $('detected-book').textContent = '';
  $('memory-status').textContent = next.memory_status || '';
  $('recognition-speed').textContent = next.processing ? 'Recognizing chapter and verse…'
    : next.recognition_ms != null ? `Last recognition: ${(next.recognition_ms / 1000).toFixed(1)}s` : '';
  const examples = next.saved_examples || [];
  $('saved-count').textContent = `Saved corrections (${examples.length} transcript/reference pairs)`;
  $('saved-examples').replaceChildren();
  for (const example of examples) {
    const row = document.createElement('li');
    row.textContent = `${example.transcript} → ${example.reference} (${example.recordings} recording${example.recordings === 1 ? '' : 's'})`;
    $('saved-examples').append(row);
  }
  $('correct').disabled = !next.sample_id || !next.transcript || activeCorrection();
  revision = next.revision;
  showSelection(next);
  syncVerseList();
  $('previous').disabled = activeCorrection() || !neighbour(-1);
  $('next').disabled = activeCorrection() || !neighbour(1);
  $('list-verses').disabled = $('verse-list').hidden && (activeCorrection() || !next.book || !next.chapter);
  if (changed && next.book && !$('controls').hidden && activeView !== 'media') {
    if (!next.chapter) $('chapter').focus();
    else if (!next.verse || next.message.startsWith('Recognized reference')) $('verse').focus();
  }
  $('listening-status').textContent = activeCorrection() ? 'Paused for correction'
    : !listening ? ''
    : next.status === 'listening' ? ''
    : {loading: 'Preparing microphone…',
       stopping: 'Finishing microphone pause…', error: 'Microphone unavailable · retrying automatically'}[next.status]
      || 'Starting listening…';
  if (next.status === 'listening') listenRetryMs = 5000;
  const routine = /^(Ready when|Selected manually|Listening paused|Say a book|Keyword:|Stopping microphone|Recognized reference)/;
  $('message').textContent = routine.test(next.message) ? '' : next.message;
  renderVerse();
}
function recentLabel(item) { return `${item.book} ${item.chapter}:${item.verse}`; }
function renderRecentVerses(items) {
  const bubbles = $('recent-bubbles');
  bubbles.replaceChildren();
  items.slice(0, 4).forEach(item => {
    const button = document.createElement('button'); button.type = 'button'; button.className = 'recent-bubble';
    button.textContent = recentLabel(item); button.onclick = () => selectReference(item); bubbles.append(button);
  });
  $('recent-more').hidden = items.length <= 4;
  $('recent-more').onclick = () => {
    const dialog = $('recent-dialog'), list = $('recent-dialog-items'); list.replaceChildren();
    items.forEach(item => { const button = document.createElement('button'); button.type='button'; button.textContent=recentLabel(item); button.onclick=()=>{ dialog.close(); selectReference(item); }; list.append(button); });
    dialog.showModal();
  };
}
function renderVerse() {
  const highlightKey = `${state.book}:${state.chapter}:${state.verse}`;
  if (verseHighlight?.key !== highlightKey) verseHighlight = null;
  const show = Boolean(state.texts?.en || state.texts?.ta);
  $('only-verse').disabled = !show;
  $('passage').hidden = !show;
  $('verse-text').replaceChildren();
  if (!show) {
    $('reference-title').textContent = '';
    return;
  }
  const language = $('translation').value;
  const book = books.find(b => b.name === state.book);
  $('reference-title').textContent = `${language === 'en' ? state.book : book.tamil} ${state.chapter}:${state.verse}`;
  $('reference-title').lang = language === 'en' ? 'en' : 'ta';
  for (const lang of language === 'both' ? ['ta', 'en'] : [language]) {
    const paragraph = document.createElement('p');
    paragraph.lang = lang;
    paragraph.textContent = state.texts[lang];
    if (verseHighlight?.language === lang) {
      const {start, end} = verseHighlight;
      const verse = paragraph.textContent;
      const mark = document.createElement('mark'); mark.textContent = verse.slice(start, end);
      paragraph.replaceChildren(document.createTextNode(verse.slice(0, start)), mark,
        document.createTextNode(verse.slice(end)));
    }
    $('verse-text').append(paragraph);
  }
  schedulePreviewFit();
}
function applyBackground(url, backgrounds) {
  const stage = $('stage');
  const video = $('stage-background-video');
  const isVideo = backgrounds.some(item => item.selected && item.type.startsWith('video/'));
  stage.style.backgroundImage = url && !isVideo ? `linear-gradient(#0009, #0009), url("${url}")` : '';
  if (isVideo && video.getAttribute('src') !== url) { video.src = url; video.play().catch(() => {}); }
  video.hidden = !isVideo;
  if (!isVideo) { video.pause(); video.removeAttribute('src'); }
  stage.classList.toggle('custom-background', Boolean(url));
  stage.classList.toggle('video-background', isVideo);
  $('background-clear').disabled = !url;
  $('background-status').textContent = url ? `Selected ${isVideo ? 'video' : 'image'} is showing.` : 'Default background is showing.';
}
function renderBackgroundGallery(images) {
  const gallery = $('background-gallery');
  gallery.replaceChildren();
  for (const image of images) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'background-choice';
    button.setAttribute('aria-label', `${image.selected ? 'Selected' : 'Select'} background ${image.type.startsWith('video/') ? 'video' : 'image'}`);
    button.setAttribute('aria-pressed', String(image.selected));
    const preview = document.createElement(image.type.startsWith('video/') ? 'video' : 'img');
    preview.src = image.url;
    preview.alt = '';
    if (preview.tagName === 'VIDEO') { preview.muted = true; preview.preload = 'metadata'; }
    button.append(preview);
    button.onclick = () => act('background/select', {id: image.id});
    gallery.append(button);
  }
  if (!images.length) gallery.textContent = 'No backgrounds saved yet.';
}
function setSettings(open) {
  $('settings').hidden = !open;
  $('settings-toggle').setAttribute('aria-expanded', String(open));
  if (open) $('settings-close').focus();
  else $('settings-toggle').focus();
}
$('settings-toggle').onclick = () => {
  setSettings($('settings').hidden);
};
$('settings-close').onclick = () => setSettings(false);
$('settings').onclick = event => { if (event.target === $('settings')) setSettings(false); };
$('background-file').onchange = async event => {
  const files = [...event.target.files];
  try {
    for (const file of files) {
      const response = await fetch('/api/background', {method: 'POST', headers: {'Content-Type': file.type}, body: file});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      render(result);
    }
  } catch (error) { $('background-status').textContent = error.message; }
  event.target.value = '';
};
$('background-clear').onclick = () => act('background/clear');
$('theme-color').oninput = event => applyThemeColor(event.target.value);
$('theme-color').onchange = async event => {
  try {
    render(await api('theme', {color: event.target.value}));
    $('theme-color-status').textContent = 'Design color saved.';
  } catch (error) {
    $('theme-color-status').textContent = error.message;
  }
};
$('theme-color-reset').onclick = () => {
  $('theme-color').value = DEFAULT_THEME_COLOR;
  $('theme-color').dispatchEvent(new Event('change', {bubbles: true}));
};
function setView(view) {
  if (view === activeView) return;
  activeView = view;
  document.querySelector('.reader').classList.toggle('songs-mode', view === 'songs');
  $('bible-view').setAttribute('aria-pressed', String(view === 'bible'));
  $('songs-view').setAttribute('aria-pressed', String(view === 'songs'));
  $('controls').classList.toggle('songs-active', view === 'songs');
  $('song-header-controls').hidden = view !== 'songs';
  $('stage').hidden = view !== 'bible';
  $('media-view').setAttribute('aria-pressed', String(view === 'media'));
  $('controls').classList.toggle('media-active', view === 'media');
  $('media-panel').hidden = view !== 'media';
  $('songs-panel').hidden = view !== 'songs';
  if (view === 'songs') window.loadSongs?.();
  else if (view === 'media') window.loadMedia?.();
  else schedulePreviewFit();
}
$('bible-view').onclick = () => setView('bible');
$('songs-view').onclick = () => setView('songs');
$('media-view').onclick = () => setView('media');
document.addEventListener('keydown', event => {
  if (event.key !== 'Shift' || event.repeat || event.ctrlKey || event.metaKey || event.altKey) return;
  const active = document.activeElement;
  if (active?.matches('input, textarea, select, [contenteditable="true"]') ||
      (!$('settings').hidden)) return;
  event.preventDefault();
  setView(activeView === 'bible' ? 'songs' : 'bible');
});
function setVerseOnly(enabled) {
  document.querySelector('.reader').classList.toggle('verse-only', enabled);
  $('controls').hidden = enabled;
  $('return').hidden = !enabled;
  window.scrollTo(0, 0);
  if (!enabled) ($('only-verse').disabled ? $('book') : $('only-verse')).focus();
  schedulePreviewFit();
}
function setVerseListMode(enabled) {
  const list = $('verse-list');
  const button = $('list-verses');
  list.hidden = !enabled;
  button.textContent = enabled ? 'Hide verses' : 'List verses';
  button.setAttribute('aria-pressed', String(enabled));
  button.setAttribute('aria-expanded', String(enabled));
  if (!enabled) list.dataset.requestId = String(Number(list.dataset.requestId || 0) + 1);
  button.disabled = !enabled && (activeCorrection() || !state.book || !state.chapter);
  document.querySelector('.reader').classList.toggle('verse-list-mode', enabled);
  if (!enabled) schedulePreviewFit();
}
$('only-verse').onclick = () => setVerseOnly(true);
window.addEventListener('resize', schedulePreviewFit);
document.fonts.ready.then(schedulePreviewFit);
new ResizeObserver(schedulePreviewFit).observe($('stage'));
$('model').onchange = () => act('model', {model: $('model').value});
$('return').onclick = () => setVerseOnly(false);
document.querySelector('.reader').addEventListener('click', event => {
  if ($('controls').hidden && !$('controls').contains(event.target)) setVerseOnly(false);
});
document.addEventListener('keydown', async event => {
  if (activeView !== 'bible') return;
  if (event.key === 'Escape' && !$('settings').hidden) {
    setSettings(false);
    return;
  }
  if (event.key === 'Home' && !event.ctrlKey && !event.metaKey && !event.altKey &&
      !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) {
    event.preventDefault();
    window.scrollTo(0, 0);
    return;
  }
  if (event.key === 'Escape' && $('controls').hidden) setVerseOnly(false);
  if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
  if ((event.key === 'ArrowLeft' || event.key === 'ArrowRight') &&
      !document.activeElement.closest('input, select, textarea, .number-picker') &&
      !document.activeElement.isContentEditable) {
    const button = event.key === 'ArrowLeft' ? $('previous') : $('next');
    if (!button.disabled && !selecting) {
      event.preventDefault();
      button.click();
    }
    return;
  }
  const target = event.key === '[' ? $('chapter') : event.key === ']' ? $('verse') : null;
  if (!target || selecting) return;
  event.preventDefault();
  if (entry?.field === $('chapter') && target === $('verse')) {
    const chapter = Number(entry.digits);
    $('chapter').value = String(chapter);
    await commit($('chapter'));
  } else {
    cancelEntry();
  }
  if ($('controls').hidden) setVerseOnly(false);
  if (!target.disabled) target.focus();
});
function focusBookSearch() {
  if ($('controls').hidden) setVerseOnly(false);
  $('book-search').focus(); $('book-search').select(); renderBookResults();
}
document.addEventListener('keydown', event => {
  if (activeView !== 'bible') return;
  if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing || $('controls').hidden) return;
  if (event.key.toLowerCase() === 'm' && !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) {
    event.preventDefault(); focusBookSearch();
  }
});
async function act(path, data = {}) {
  busy = true;
  try { render(await api(path, data)); }
  catch (error) {
    $('message').textContent = error.message;
    $('translation').value = state.translation;
    $('model').value = state.model;
  }
  finally { busy = false; }
}
function cancelEntry() {
  if (!entry) return;
  clearTimeout(entry.timer);
  entry.field.classList.remove('typing');
  entry = null;
  showSelection(state);
}
async function selectReference(reference) {
  cancelEntry();
  if (!reference || selecting) return;
  selecting = true;
  try {
    if (reference?.verse && !activeCorrection()) {
      if (!await openProjector()) return;
    }
    await act('select', {...reference, preview_only: activeCorrection()});
    showSelection(state);
  } finally {
    selecting = false;
  }
}
function commit(field) {
  const reference = {book: $('book').value};
  if (field !== $('book')) reference.chapter = Number($('chapter').value) || null;
  if (field === $('verse')) reference.verse = Number(field.value) || null;
  return selectReference(reference);
}
$('book').onchange = () => commit($('book'));
const bookSearch = $('book-search');
bookSearch.onfocus = () => { bookSearch.select(); renderBookResults(); };
bookSearch.oninput = renderBookResults;
bookSearch.onkeydown = event => {
  const results = [...$('book-results').querySelectorAll('[role="option"]')];
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    if (!results.length) return;
    event.preventDefault();
    highlightedBook = (highlightedBook + (event.key === 'ArrowDown' ? 1 : results.length - 1)) % results.length;
    results.forEach((item, index) => item.setAttribute('aria-selected', String(index === highlightedBook)));
    bookSearch.setAttribute('aria-activedescendant', results[highlightedBook].id);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (results.length) chooseBook(results[Math.max(0, highlightedBook)].dataset.book);
  } else if (event.key === 'Escape') closeBookResults();
};
bookSearch.onblur = () => setTimeout(closeBookResults, 100);
for (const field of [$('chapter'), $('verse')]) {
  const list = $(field.id + '-options');
  let highlighted = 0;
  function highlight(value) {
    const old = list.querySelector('[aria-selected="true"]');
    if (old) old.setAttribute('aria-selected', 'false');
    const option = list.children[value - 1];
    if (!option) return;
    highlighted = value;
    option.setAttribute('aria-selected', 'true');
    field.setAttribute('aria-activedescendant', option.id);
    option.scrollIntoView({block: 'nearest'});
  }
  function close() {
    list.hidden = true;
    field.setAttribute('aria-expanded', 'false');
    field.removeAttribute('aria-activedescendant');
    highlighted = 0;
  }
  function open() {
    list.hidden = false;
    field.setAttribute('aria-expanded', 'true');
    highlight(Number(field.value) || 1);
  }
  function choose(value) {
    if (!value || selecting) return;
    close();
    field.value = String(value);
    commit(field);
  }
  field.onclick = () => {
    field.focus();
    if (list.hidden) open();
    else close();
  };
  list.onmousedown = event => event.preventDefault();
  list.onclick = event => {
    const option = event.target.closest('[role="option"]');
    if (option) choose(option.dataset.value);
  };
  field.onblur = () => { close(); cancelEntry(); };
  function typeDigit(event) {
    event.preventDefault();
    if (selecting || event.repeat) return;
    const digits = (entry?.digits || '') + event.key;
    const number = Number(digits);
    const max = list.children.length;
    if (number < 1 || number > max) {
      close();
      cancelEntry();
      $('message').textContent = 'Choose a number from 1 to ' + max + '.';
      return;
    }
    clearTimeout(entry?.timer);
    entry = {field, digits};
    field.textContent = digits;
    field.classList.add('typing');
    if (!list.hidden) highlight(number);
    if (number * 10 > max) {
      choose(number);
    } else {
      // Briefly group successive digits so typing 10 does not first project verse 1.
      entry.timer = setTimeout(() => choose(number), 1200);
    }
  }
  if (field.id === 'verse') {
    document.addEventListener('keydown', event => {
      if (activeView !== 'bible') return;
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.isComposing ||
          !/^[0-9]$/.test(event.key) || field.disabled || $('verse-list').hidden || $('controls').hidden) return;
      const focused = document.activeElement;
      if (focused.isContentEditable || focused.closest('input, select, textarea, .number-picker')) return;
      field.focus({preventScroll: true});
      typeDigit(event);
    });
  }
  field.onkeydown = event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
    const key = event.key;
    if (key === 'Escape' || key === 'Backspace') {
      event.preventDefault();
      close();
      cancelEntry();
    } else if (key === 'ArrowDown' || key === 'ArrowUp') {
      event.preventDefault();
      cancelEntry();
      if (list.hidden) open();
      else highlight(Math.max(1, Math.min(list.children.length, highlighted + (key === 'ArrowDown' ? 1 : -1))));
    } else if (key === 'ArrowLeft' || key === 'ArrowRight') {
      event.preventDefault();
      close();
      cancelEntry();
      if (selecting) return;
      const step = key === 'ArrowLeft' ? -1 : 1;
      let reference;
      if (field.id === 'chapter') {
        const chapter = (state.chapter || 0) + step;
        if (chapter >= 1 && chapter <= list.children.length) reference = {book: state.book, chapter};
      } else if (state.verse) {
        reference = neighbour(step);
      } else if (step === 1 && list.children.length) {
        reference = {book: state.book, chapter: state.chapter, verse: 1};
      }
      if (reference) selectReference(reference).then(() => {
        if (!$('controls').hidden && !field.disabled) field.focus();
      });
    } else if (key === 'Enter' || (key === 'Tab' && entry)) {
      if (key === 'Enter') event.preventDefault();
      choose(entry?.digits || highlighted || field.value);
    } else if (/^[0-9]$/.test(key)) {
      typeDigit(event);
    }
  };
}
$('previous').onclick = () => selectReference(neighbour(-1));
$('next').onclick = () => selectReference(neighbour(1));
$('list-verses').onclick = () => {
  $('list-verses').focus();
  const opening = $('verse-list').hidden;
  setVerseListMode(opening);
  if (opening) syncVerseList(true);
};
function highlightVerseList(scroll = false, animate = false) {
  const selected = String(state.verse || '');
  const changed = $('verse-list').dataset.selectedVerse !== selected;
  $('verse-list').dataset.selectedVerse = selected;
  let activeRow;
  $('verse-items').querySelectorAll('.verse-row').forEach(row => {
    const active = row.dataset.verse === selected;
    row.classList.toggle('current', active);
    row.setAttribute('aria-current', active ? 'true' : 'false');
    if (active) activeRow = row;
  });
  if (activeRow && (changed || animate)) {
    activeRow.classList.remove('just-selected');
    void activeRow.offsetWidth;
    activeRow.classList.add('just-selected');
  }
  if (activeRow && (changed || scroll)) activeRow.scrollIntoView({block: 'nearest'});
}
function syncVerseList(retry = false) {
  const list = $('verse-list');
  if (list.hidden) return;
  const book = books.find(item => item.name === state.book);
  const chapter = state.chapter;
  const language = state.translation;
  const changed = list.dataset.book !== (book?.name || '') ||
    list.dataset.chapter !== String(chapter || '') || list.dataset.language !== language;
  if (!changed && !(retry && list.dataset.loaded !== 'true')) {
    highlightVerseList(retry, retry);
    return;
  }
  list.dataset.book = book?.name || '';
  list.dataset.chapter = String(chapter || '');
  list.dataset.language = language;
  list.dataset.loaded = 'false';
  if (!book || !chapter) {
    list.dataset.requestId = String(Number(list.dataset.requestId || 0) + 1);
    $('verse-list-title').textContent = book ? `${book.name} · Choose a chapter` : 'Choose a book and chapter';
    $('verse-items').replaceChildren();
    return;
  }
  $('verse-list-title').textContent = `${book.name} ${chapter} · ${verseCount(book, chapter)} verses`;
  loadVerseList(book, chapter, language);
}
async function loadVerseList(book, chapter, language) {
  const panel = $('verse-items');
  const requestId = String(Number($('verse-list').dataset.requestId || 0) + 1);
  $('verse-list').dataset.requestId = requestId;
  $('verse-list').dataset.loaded = 'false';
  panel.replaceChildren();
  const loading = document.createElement('p'); loading.className = 'verse-list-message'; loading.textContent = 'Loading chapter…'; panel.append(loading);
  try {
    const params = new URLSearchParams({book: book.name, chapter, language});
    const response = await fetch(`/api/chapter-verses?${params}`);
    const verses = await response.json();
    if (!response.ok) throw new Error(verses.error || 'Could not load the chapter.');
    if ($('verse-list').dataset.requestId !== requestId || $('verse-list').dataset.book !== book.name || $('verse-list').dataset.chapter !== String(chapter) || $('verse-list').dataset.language !== language) return;
    panel.replaceChildren();
    for (const item of verses) {
      const button = document.createElement('button'); button.type = 'button'; button.className = 'verse-row';
      button.dataset.verse = item.verse;
      const number = document.createElement('span'); number.className = 'verse-number'; number.textContent = item.verse;
      const content = document.createElement('span'); content.className = 'verse-content';
      for (const [lang, text] of Object.entries(item.texts)) {
        const paragraph = document.createElement('span'); paragraph.className = `verse-line ${lang}`;
        paragraph.lang = lang; paragraph.textContent = text; content.append(paragraph);
      }
      button.append(number, content);
      button.onclick = () => selectReference({book: book.name, chapter, verse: item.verse});
      panel.append(button);
    }
    $('verse-list').dataset.loaded = 'true';
    highlightVerseList(true, true);
  } catch (error) {
    if ($('verse-list').dataset.requestId !== requestId) return;
    panel.replaceChildren();
    const message = document.createElement('p'); message.className = 'verse-list-message'; message.textContent = error.message; panel.append(message);
  }
}
function setMode() {
  return act('mode', {language: $('translation').value});
}
$('translation').onchange = setMode;
$('microphone').onclick = () => {
  listening = !listening;
  nextListenAttempt = Date.now() + 5000;
  act(listening ? 'start' : 'stop');
};
async function openProjector() {
  const help = $('display-help');
  help.hidden = false;
  if (window.pywebview?.api) {
    try {
      const secondScreen = await window.pywebview.api.open_projector();
      help.textContent = secondScreen ? '' : 'No extended display was found. Connect the projector or choose Extend in Windows, then try again.';
      projectorOpen = true;
      return true;
    } catch { help.textContent = 'Could not open the projector window. Try again.'; return false; }
  }
  if (projector && !projector.closed) {
    return true;
  }
  projector = window.open('/projector.html', 'churchViewProjector', 'popup,width=960,height=600');
  if (!projector) {
    help.textContent = 'Allow pop-ups for Church View and try again.';
    return false;
  }
  projectorOpen = true;
  help.textContent = 'Move the projector window to the second display and double-click it for full screen.';
  if (!window.getScreenDetails) return true;
  try {
    const {currentScreen, screens} = await window.getScreenDetails();
    const target = screens.find(screen => screen !== currentScreen);
    if (!target || projector.closed) return true;
    projector.moveTo(target.availLeft, target.availTop);
    projector.resizeTo(target.availWidth, target.availHeight);
  } catch {
    // The window can still be moved manually if screen access was declined.
  }
  return true;
}
$('close-screen').onclick = async () => {
  if (window.pywebview?.api) {
    try { await window.pywebview.api.close_projector(); }
    catch { $('display-help').textContent = 'Could not close the projector window.'; return; }
    await act('blank');
  } else {
    await act('blank');
    if (projector && !projector.closed) projector.close();
    projector = null;
  }
  projectorOpen = false;
  render(await api('state'));
};
$('recent-dialog-close').onclick = () => $('recent-dialog').close();
document.addEventListener('keydown', event => {
  if (event.key !== 'Escape' || $('settings') && !$('settings').hidden) return;
  if (projectorOpen || (projector && !projector.closed) || state.live) {
    event.preventDefault();
    $('close-screen').click();
  }
}, true);
function activeCorrection() { return correctionSample !== null; }
$('verse-text').addEventListener('mouseup', event => {
  if (event.detail === 2 && event.target.closest('mark')) {
    verseHighlight = null;
    window.getSelection()?.removeAllRanges();
    renderVerse();
    api('highlight', {title:state.live, clear:true}).catch(() => {});
    return;
  }
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || !selection.rangeCount) return;
  const range = selection.getRangeAt(0);
  const paragraph = (range.startContainer.nodeType === 1 ? range.startContainer : range.startContainer.parentElement).closest('p');
  if (!paragraph || !$( 'verse-text').contains(paragraph) || !paragraph.contains(range.endContainer)) return;
  const prefix = range.cloneRange(); prefix.selectNodeContents(paragraph); prefix.setEnd(range.startContainer, range.startOffset);
  const start = prefix.toString().length, end = start + range.toString().length;
  if (event.detail === 2 && verseHighlight?.language === paragraph.lang &&
      verseHighlight.start === start && verseHighlight.end === end) {
    verseHighlight = null;
    selection.removeAllRanges();
    renderVerse();
    api('highlight', {title:state.live, clear:true}).catch(() => {});
    return;
  }
  verseHighlight = {key:`${state.book}:${state.chapter}:${state.verse}`, language:paragraph.lang, start, end};
  const verse = paragraph.textContent;
  const mark = document.createElement('mark'); mark.textContent = verse.slice(start, end);
  paragraph.replaceChildren(document.createTextNode(verse.slice(0,start)), mark, document.createTextNode(verse.slice(end)));
  selection.removeAllRanges();
  api('highlight', {title:state.live, language:paragraph.lang, start, end}).catch(() => {});
});
function endCorrection() {
  correctionSample = null;
  $('save-correction').hidden = $('cancel-correction').hidden = $('correction-help').hidden = true;
  nextListenAttempt = 0;
  $('correct').disabled = !state.sample_id || !state.transcript;
  render(state);
}
$('correct').onclick = async () => {
  busy = true;
  try {
    const next = await api('stop', {});
    correctionSample = next.sample_id;
    render(next);
    $('save-correction').hidden = $('cancel-correction').hidden = $('correction-help').hidden = false;
  } catch (error) { $('message').textContent = error.message; }
  finally { busy = false; }
};
$('save-correction').onclick = async () => {
  busy = true;
  try {
    const next = await api('correct', {sample_id: correctionSample, book: $('book').value,
      chapter: Number($('chapter').value), verse: Number($('verse').value)});
    endCorrection(); render(next);
  } catch (error) { $('message').textContent = error.message; }
  finally { busy = false; }
};
$('cancel-correction').onclick = endCorrection;
$('fullscreen').onclick = async () => {
  if (window.pywebview?.api) return window.pywebview.api.fullscreen();
  try { if (document.fullscreenElement) await document.exitFullscreen(); else await document.documentElement.requestFullscreen(); }
  catch { $('message').textContent = 'Full screen is unavailable in this browser.'; }
};
async function init() {
  try {
    books = await api('books');
    const initial = await api('state');
    render(initial);
  } catch (error) { $('message').textContent = 'Cannot connect to Church View. Start the local server and refresh.'; return; }
  async function poll() {
    try {
      if (!busy) {
        const next = await api('state');
        // The input level updates independently of recognition results.
        $('mic-level').value = Math.max(0, Math.min(1, 1 + Math.log10(next.level || 1e-6) / 3));
        if (!busy && !activeCorrection() && !entry) {
          if (next.revision !== revision) render(next);
          if (listening && ['idle', 'error'].includes(next.status) && Date.now() >= nextListenAttempt) {
            nextListenAttempt = Date.now() + listenRetryMs;
            listenRetryMs = Math.min(listenRetryMs * 2, 30000);
            await act('start');
          }
        }
      }
    }
    catch { $('message').textContent = 'Connection lost'; revision = -1; }
    setTimeout(poll, 150);
  }
  poll();
}
init();
