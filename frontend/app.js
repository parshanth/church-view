const $ = id => document.getElementById(id);
let books = [], state = {}, revision = -1, busy = false;
let correctionSample = null;
let nextListenAttempt = 0, listenRetryMs = 5000;
let listening = true;
let projector;
let entry = null;
let selecting = false;
async function api(path, data) {
  const response = await fetch('/api/' + path, data === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Request failed.');
  return result;
}
function options(element, count, selected) {
  if (element.options.length !== count + 1) {
    element.replaceChildren(new Option('—', ''));
    for (let i = 1; i <= count; i++) element.add(new Option(i, i));
  }
  const value = String(selected || '');
  if (element.value !== value) element.value = value;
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
  options($('chapter'), book?.chapters.length || 0, next.chapter);
  options($('verse'), verseCount(book, next.chapter), next.verse);
}
function render(next) {
  if (next.revision < revision) return;
  const changed = next.book !== state.book || next.chapter !== state.chapter || next.verse !== state.verse;
  if ($('controls').hidden && changed) {
    window.scrollTo(0, 0);
  }
  state = next;
  $('translation').value = next.translation;
  $('auto-live').disabled = activeCorrection();
  $('auto-live').setAttribute('aria-checked', String(next.auto_live));
  $('live').textContent = next.live ? 'Live · ' + next.live : 'Screen blank';
  $('live').classList.toggle('on', Boolean(next.live));
  $('blank').disabled = !next.live && !next.auto_live;
  $('microphone').textContent = listening ? 'Stop listening' : 'Start listening';
  $('microphone').disabled = activeCorrection() || next.status === 'stopping';
  $('microphone').setAttribute('aria-pressed', String(listening));
  $('heard').textContent = next.transcript ? `Heard: ${next.transcript}` : '';
  const detected = books.find(book => book.name === next.detected_book);
  $('detected-book').textContent = detected
    ? `${detected.tamil} / ${detected.name}`
    : '';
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
  $('previous').disabled = activeCorrection() || !neighbour(-1);
  $('next').disabled = activeCorrection() || !neighbour(1);
  if (changed && next.book && !$('controls').hidden) {
    if (!next.chapter) $('chapter').focus();
    else if (!next.verse || (!next.auto_live && next.message.startsWith('Recognized reference'))) $('verse').focus();
  }
  $('listening-status').textContent = activeCorrection() ? 'Paused for correction'
    : !listening ? ''
    : {loading: 'Preparing microphone…', listening: 'Listening continuously',
       stopping: 'Finishing microphone pause…', error: 'Microphone unavailable · retrying automatically'}[next.status]
      || 'Starting listening…';
  if (next.status === 'listening') listenRetryMs = 5000;
  const routine = /^(Ready when|Selected manually|Listening paused|Say a book|Keyword:|Stopping microphone|Recognized reference)/;
  $('message').textContent = routine.test(next.message) ? '' : next.message;
  renderVerse();
}
function renderVerse() {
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
    $('verse-text').append(paragraph);
  }
}
function setVerseOnly(enabled) {
  document.querySelector('.reader').classList.toggle('verse-only', enabled);
  $('controls').hidden = enabled;
  $('return').hidden = !enabled;
  window.scrollTo(0, 0);
  if (!enabled) ($('only-verse').disabled ? $('book') : $('only-verse')).focus();
}
$('only-verse').onclick = () => setVerseOnly(true);
$('return').onclick = () => setVerseOnly(false);
document.querySelector('.reader').addEventListener('click', event => {
  if ($('controls').hidden && !$('controls').contains(event.target)) setVerseOnly(false);
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && $('controls').hidden) setVerseOnly(false);
  if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
  const target = event.key === '[' ? $('chapter') : event.key === ']' ? $('verse') : null;
  if (!target || target.disabled || selecting) return;
  event.preventDefault();
  cancelEntry();
  if ($('controls').hidden) setVerseOnly(false);
  target.focus();
});
async function act(path, data = {}) {
  busy = true;
  try { render(await api(path, data)); }
  catch (error) {
    $('message').textContent = error.message;
    $('translation').value = state.translation;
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
for (const field of [$('chapter'), $('verse')]) {
  field.onchange = () => commit(field);
  field.onblur = cancelEntry;
  field.onpointerdown = cancelEntry;
  field.onkeydown = event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === 'Escape' || event.key === 'Backspace') {
      event.preventDefault();
      cancelEntry();
      return;
    }
    if (event.key === 'Enter' || (entry && event.key === 'Tab')) {
      event.preventDefault();
      if (field.value) commit(field);
      return;
    }
    if (!/^[0-9]$/.test(event.key)) return;
    event.preventDefault();
    if (selecting || event.repeat) return;
    const digits = (entry?.digits || '') + event.key;
    const number = Number(digits);
    const max = field.options.length - 1;
    if (number < 1 || number > max) {
      cancelEntry();
      $('message').textContent = 'Choose a number from 1 to ' + max + '.';
      return;
    }
    clearTimeout(entry?.timer);
    field.value = digits;
    field.classList.add('typing');
    entry = {field, digits};
    // Wait only for ambiguous prefixes, e.g. 1, 11 and 119 in Psalms.
    if (number * 10 > max) commit(field);
    else entry.timer = setTimeout(() => commit(field), 750);
  };
}
$('previous').onclick = () => selectReference(neighbour(-1));
$('next').onclick = () => selectReference(neighbour(1));
function setMode(automatic) {
  return act('mode', {automatic, language: $('translation').value});
}
$('translation').onchange = () => setMode(state.auto_live);
$('auto-live').onclick = () => setMode(!state.auto_live);
$('blank').onclick = () => act('blank');
$('microphone').onclick = () => {
  listening = !listening;
  nextListenAttempt = Date.now() + 5000;
  act(listening ? 'start' : 'stop');
};
$('display').onclick = async () => {
  const help = $('display-help');
  help.hidden = false;
  if (window.pywebview?.api) {
    try {
      const secondScreen = await window.pywebview.api.open_projector();
      help.textContent = secondScreen ? '' : 'Move the projector window to your extended display. Double-click for full screen.';
    } catch { help.textContent = 'Could not open the projector window. Try again.'; }
    return;
  }
  if (projector && !projector.closed) {
    projector.focus();
    return;
  }
  projector = window.open('/projector.html', 'churchViewProjector', 'popup,width=960,height=600');
  if (!projector) {
    help.textContent = 'Allow pop-ups for Church View and try again.';
    return;
  }
  help.textContent = 'Move the black window to the projector and double-click it for full screen.';
  if (!window.getScreenDetails) return;
  try {
    const {currentScreen, screens} = await window.getScreenDetails();
    const target = screens.find(screen => screen !== currentScreen);
    if (!target || projector.closed) return;
    projector.moveTo(target.availLeft, target.availTop);
    projector.resizeTo(target.availWidth, target.availHeight);
  } catch {
    // The window can still be moved manually if screen access was declined.
  }
};
function activeCorrection() { return correctionSample !== null; }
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
    for (const book of books) $('book').add(new Option(`${book.name} / ${book.tamil}`, book.name));
    const initial = await api('state');
    render(initial);
  } catch (error) { $('message').textContent = 'Cannot connect to Church View. Start the local server and refresh.'; return; }
  async function poll() {
    try {
      if (!busy) {
        const next = await api('state');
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
