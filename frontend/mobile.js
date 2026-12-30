const $ = id => document.getElementById(id);
const mediaKeyboard = createMediaKeyboard($('live-text'), $('tamil-keyboard'), $('keyboard-suggestions'), $('keyboard-hint'));
const cache = (key, value) => { try { localStorage.setItem('cv-mobile-' + key, JSON.stringify(value)); } catch {} };
const cached = key => { try { return JSON.parse(localStorage.getItem('cv-mobile-' + key)); } catch { return null; } };
let online = true, state = {}, books = [], songs = [], media = {items:[],saved:[],history:[]};
let songOffset = 0, songTotal = 0, currentSong = null, currentMedia = null, editorSong = null, editorDraft = null, importQueue = [], searchTimer;
let songVisible = 6;
let songDatabase, songSyncing = false;
function offlineStore() {
  if (!songDatabase) songDatabase = new Promise((resolve, reject) => {
    const opening = indexedDB.open('church-view-mobile', 2);
    opening.onupgradeneeded = () => {
      const db = opening.result;
      if (!db.objectStoreNames.contains('songs')) db.createObjectStore('songs', {keyPath:'id'});
      db.createObjectStore('content');
      db.createObjectStore('pending', {keyPath:'key', autoIncrement:true});
    };
    opening.onsuccess = () => resolve(opening.result);
    opening.onerror = () => reject(opening.error);
  });
  return songDatabase;
}
async function storedSongs() {
  const db = await offlineStore();
  return new Promise((resolve, reject) => { const request = db.transaction('songs').objectStore('songs').getAll(); request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error); });
}
async function storeSongPage(items) {
  const db = await offlineStore();
  await new Promise((resolve, reject) => { const transaction = db.transaction('songs','readwrite'); const store = transaction.objectStore('songs'); items.forEach(song => store.put(song)); transaction.oncomplete = resolve; transaction.onerror = () => reject(transaction.error); });
}
async function syncSongLibrary() {
  if (songSyncing || !online) return;
  songSyncing = true;
  try {
    let offset = 0, total = 0, received = new Set();
    do {
      const page = await request('mobile/song-page?offset=' + offset);
      await storeSongPage(page.songs);
      page.songs.forEach(song => received.add(song.id));
      offset += page.songs.length; total = page.total;
      $('connection').textContent = 'Downloading songs ' + offset + '/' + total;
      if (page.songs.length === 0) break;
      await new Promise(resolve => setTimeout(resolve, 40));
    } while (online && offset < total);
    if (offset === total && received.size === total) {
      const db = await offlineStore();
      const existing = await storedSongs();
      await new Promise((resolve, reject) => { const transaction = db.transaction('songs','readwrite'); const store = transaction.objectStore('songs'); existing.forEach(song => { if (!received.has(song.id)) store.delete(song.id); }); transaction.oncomplete = resolve; transaction.onerror = () => reject(transaction.error); });
      cache('songs-synced-at', Date.now());
    }
  } catch {} finally { songSyncing = false; setConnection(online); }
}
function notice(message) { $('notice').textContent = message; clearTimeout(notice.timer); notice.timer = setTimeout(() => $('notice').textContent = '', 6000); }
function node(tag, text, className) { const item = document.createElement(tag); if (text != null) item.textContent = text; if (className) item.className = className; return item; }
function button(text, action, className) { const item = node('button', text, className); item.type = 'button'; item.onclick = async () => { try { await action(); } catch (error) { notice(error.message); } }; return item; }
function request(path, data) { return fetch('/api/' + path, data === undefined ? {cache:'no-store'} : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}).then(async response => { const value = await response.json(); if (!response.ok) throw Error(value.error || 'Connection failed.'); return value; }); }
async function call(path, data) { if (!online) throw Error('Connect to Bethel View to make changes.'); const result = await request(path, data); await refreshState(); return result; }
function setConnection(value) { if(value && !online) flush().catch(error=>notice(error.message)); online = value; $('connection').textContent = value ? 'Connected to computer' : 'Offline browsing'; }

for (const tab of document.querySelectorAll('nav button')) tab.onclick = () => {
  for (const button of document.querySelectorAll('nav button')) button.classList.toggle('active', button === tab);
  for (const section of document.querySelectorAll('.tab')) section.hidden = section.id !== tab.dataset.tab;
  if (tab.dataset.tab === 'media') loadMedia();
  if (tab.dataset.tab === 'songs') loadSongs(true);
};

function renderState(next) {
  const changed = next.revision !== state.revision;
  const previous = state;
  state = next;
  $('live').textContent = next.screen_black ? 'Screen black' : next.live ? 'Live · ' + next.live : 'Display clear';
  if (changed && (next.book !== previous.book || next.chapter !== previous.chapter ||
      next.verse !== previous.verse || next.translation !== previous.translation || previous.revision == null)) {
    if (!bibleEdit && next.book) {
      $('book').value = next.book;
      bookSearch.value = next.book;
      $('chapter').value = next.chapter || '';
      fillChapters();
      $('verse').value = next.verse || '';
    }
    if (!$('mobile-verse-list').hidden && (next.book !== previous.book || next.chapter !== previous.chapter)) loadMobileVerseList();
  }
  if (currentSong && JSON.stringify(previous.song_live)!==JSON.stringify(next.song_live)) renderSongDetail();
}
async function refreshState() { try { const next = await request('state'); setConnection(true); renderState(next); cache('state', next); } catch { setConnection(false); } }
async function poll() { await refreshState(); setTimeout(poll, 600); }

const bookSearch = $('book-search');
let bibleTimer, bibleRequest = 0, bibleEdit = false;
function matchingBooks(value) {
  const query = value.trim().toLocaleLowerCase();
  if (!query) return [];
  return books.filter(book => book.name.toLocaleLowerCase().startsWith(query) ||
    book.tamil.toLocaleLowerCase().startsWith(query));
}
function showBookMatches() {
  const matches = matchingBooks(bookSearch.value);
  const panel = $('book-suggestions');
  panel.replaceChildren(...matches.map(book => button(book.name + ' · ' + book.tamil, () => chooseBook(book))));
  panel.hidden = !matches.length;
  const exact = books.find(book => book.name.toLocaleLowerCase() === bookSearch.value.trim().toLocaleLowerCase() ||
    book.tamil === bookSearch.value.trim());
  if (exact) {
    $('book').value = exact.name;
    fillChapters();
  } else if ($('book').value) {
    $('book').value = '';
    $('chapter').value = '';
    $('verse').value = '';
    fillChapters();
  }
  scheduleBibleDisplay();
}
function chooseBook(book) {
  bookSearch.value = book.name;
  $('book').value = book.name;
  $('book-suggestions').hidden = true;
  $('chapter').value = '';
  $('verse').value = '';
  fillChapters();
  $('chapter').focus();
}
function fillBooks() {
  const book = books.find(item => item.name === state.book);
  if (book && !bibleEdit) {
    $('book').value = book.name;
    bookSearch.value = book.name;
  }
  fillChapters();
}
function fillChapters() {
  const book = books.find(item => item.name === $('book').value);
  $('chapter').max = String(book?.chapters.length || 1);
  fillVerses();
}
function fillVerses() {
  const book = books.find(item => item.name === $('book').value);
  const chapter = Number($('chapter').value);
  const en = book?.chapters[chapter - 1] || 0;
  const ta = book?.tamil_chapters[chapter - 1] || 0;
  const count = Math.min(en, ta);
  $('verse-options').replaceChildren();
  for (let i = 1; i <= count; i++) {
    const option = node('option'); option.value = String(i); $('verse-options').append(option);
  }
  $('verse').max = String(count || 1);
  if (!$('mobile-verse-list').hidden) loadMobileVerseList();
}
function validBibleReference() {
  const book = books.find(item => item.name === $('book').value);
  const chapter = Number($('chapter').value), verse = Number($('verse').value);
  return book && Number.isInteger(chapter) && chapter >= 1 && chapter <= book.chapters.length &&
    Number.isInteger(verse) && verse >= 1 && verse <= Math.min(book.chapters[chapter - 1], book.tamil_chapters[chapter - 1]) ?
    {book:book.name, chapter, verse} : null;
}
function scheduleBibleDisplay() {
  clearTimeout(bibleTimer);
  const reference = validBibleReference();
  $('bible-status').textContent = reference ? 'Displaying verse…' : 'Choose a valid book, chapter and verse.';
  if (!reference) return;
  const request = ++bibleRequest;
  bibleTimer = setTimeout(async () => {
    if (!online || request !== bibleRequest || JSON.stringify(reference) !== JSON.stringify(validBibleReference())) {
      $('bible-status').textContent = 'Connect to Bethel View to display a verse.';
      return;
    }
    try {
      await call('select', reference);
      $('bible-status').textContent = reference.book + ' ' + reference.chapter + ':' + reference.verse + ' is displayed.';
      bibleEdit = false;
    } catch (error) { $('bible-status').textContent = error.message; }
  }, 350);
}
bookSearch.addEventListener('input', () => { bibleEdit = true; showBookMatches(); });
bookSearch.addEventListener('focus', showBookMatches);
bookSearch.addEventListener('blur', () => setTimeout(() => $('book-suggestions').hidden = true, 150));
$('chapter').addEventListener('input', () => { bibleEdit = true; $('verse').value = ''; fillVerses(); scheduleBibleDisplay(); });
$('verse').addEventListener('input', () => { bibleEdit = true; scheduleBibleDisplay(); });
$('verse').addEventListener('change', scheduleBibleDisplay);
let verseListRequest = 0;
async function loadMobileVerseList() {
  const book = books.find(item => item.name === $('book').value);
  const chapter = Number($('chapter').value);
  const panel = $('mobile-verse-items');
  const requestId = ++verseListRequest;
  if (!book || !Number.isInteger(chapter) || chapter < 1 || chapter > book.chapters.length) {
    $('mobile-verse-title').textContent = 'Choose a book and chapter';
    panel.replaceChildren();
    return;
  }
  $('mobile-verse-title').textContent = book.name + ' ' + chapter;
  panel.replaceChildren(node('p', 'Loading chapter…'));
  try {
    const language = state.translation || 'ta';
    const count = Math.min(book.chapters[chapter - 1], book.tamil_chapters[chapter - 1]);
    let verses;
    if (online) verses = await request('chapter-verses?' + new URLSearchParams({book:book.name,chapter,language}));
    else if (bibleCopy) {
      const languages = language === 'both' ? ['ta', 'en'] : [language];
      verses = Array.from({length:count}, (_, index) => ({verse:index + 1,
        texts:Object.fromEntries(languages.map(lang => [lang,bibleCopy[lang][book.name][chapter - 1][index]]))}));
    } else throw Error('Connect to load this chapter.');
    if (requestId !== verseListRequest || book.name !== $('book').value || chapter !== Number($('chapter').value)) return;
    panel.replaceChildren(...verses.map(item => {
      const row = button('', async () => {
        $('verse').value = String(item.verse);
        clearTimeout(bibleTimer);
        ++bibleRequest;
        await call('select', {book:book.name,chapter,verse:item.verse});
        $('bible-status').textContent = book.name + ' ' + chapter + ':' + item.verse + ' is displayed.';
        bibleEdit = false;
        markMobileVerse();
      }, 'mobile-verse-row');
      row.append(node('span', String(item.verse), 'mobile-verse-number'));
      const content = node('span', null, 'mobile-verse-content');
      for (const [lang, verseText] of Object.entries(item.texts)) {
        const line = node('span', verseText, 'mobile-verse-line'); line.lang = lang; content.append(line);
      }
      row.append(content);
      row.dataset.verse = String(item.verse);
      return row;
    }));
    markMobileVerse();
  } catch (error) {
    if (requestId === verseListRequest) panel.replaceChildren(node('p', error.message));
  }
}
function markMobileVerse() {
  for (const row of $('mobile-verse-items').querySelectorAll('.mobile-verse-row')) {
    row.classList.toggle('current', row.dataset.verse === $('verse').value);
  }
}
function closeMobileVerseList() {
  ++verseListRequest;
  $('mobile-verse-list').hidden = true;
  $('bible-list').setAttribute('aria-expanded', 'false');
}
$('bible-list').onclick = () => {
  if (!$('mobile-verse-list').hidden) return closeMobileVerseList();
  $('mobile-verse-list').hidden = false;
  $('bible-list').setAttribute('aria-expanded', 'true');
  loadMobileVerseList();
};
$('bible-list-close').onclick = closeMobileVerseList;
async function stepMobileVerse(direction) {
  const selected = validBibleReference() || (state.book && state.chapter && state.verse &&
    {book:state.book,chapter:state.chapter,verse:state.verse});
  if (!selected) throw Error('Choose a verse first.');
  let index = books.findIndex(item => item.name === selected.book);
  if (index < 0) throw Error('Choose a book first.');
  let {chapter,verse} = selected;
  verse += direction;
  if (verse < 1) {
    if (--chapter < 1) {
      if (--index < 0) throw Error('Beginning of the Bible.');
      chapter = books[index].chapters.length;
    }
    verse = Math.min(books[index].chapters[chapter - 1], books[index].tamil_chapters[chapter - 1]);
  } else if (verse > Math.min(books[index].chapters[chapter - 1], books[index].tamil_chapters[chapter - 1])) {
    verse = 1;
    if (++chapter > books[index].chapters.length) {
      if (++index >= books.length) throw Error('End of the Bible.');
      chapter = 1;
    }
  }
  const book = books[index].name;
  clearTimeout(bibleTimer);
  ++bibleRequest;
  await call('select', {book,chapter,verse});
  bibleEdit = false;
  $('book').value = book;
  bookSearch.value = book;
  $('chapter').value = String(chapter);
  fillChapters();
  $('verse').value = String(verse);
  $('bible-status').textContent = book + ' ' + chapter + ':' + verse + ' is displayed.';
  markMobileVerse();
}
$('bible-previous').onclick = () => stepMobileVerse(-1).catch(error => notice(error.message));
$('bible-next').onclick = () => stepMobileVerse(1).catch(error => notice(error.message));
$('bible-exit').onclick = async () => {
  try { await call('mobile/close', {}); closeMobileVerseList(); $('bible-status').textContent = 'Projector closed.'; }
  catch (error) { notice(error.message); }
};

async function loadSongs(reset = false, preserveVisible = false) {
  const query = $('song-search').value.trim();
  const filter = $('song-filter').value;
  const language = $('song-language').value;
  if (!query && filter === 'all') {
    songOffset = 0;
    songTotal = 0;
    songs = [];
    songVisible = 6;
    renderSongs();
    return;
  }
  if (reset) { songOffset = 0; songs = []; if (!preserveVisible) songVisible = filter === 'all' ? 6 : Infinity; }
  const allRecent = filter === 'recent' && !query;
  const requestedFilter = !query && filter === 'recent' ? 'all' : filter;
  const params = new URLSearchParams({q:query,offset:songOffset,language,filter:requestedFilter});
  try {
    const result = await request('songs?' + params);
    if (query !== $('song-search').value.trim() || filter !== $('song-filter').value || language !== $('song-language').value) return;
    let found = result.songs;
    if (allRecent) {
      while (found.length < result.total) {
        const page = await request('songs?' + new URLSearchParams({q:'',offset:found.length,language,filter:'all'}));
        if (filter !== $('song-filter').value || language !== $('song-language').value || !page.songs.length) break;
        found.push(...page.songs);
      }
      const seen = new Set();
      found = found.filter(song => {
        if (!song.last_projected || seen.has(song.id)) return false;
        seen.add(song.id);
        return true;
      }).sort((a,b) => String(b.last_projected).localeCompare(String(a.last_projected)));
      songTotal = found.length;
    } else if (requestedFilter !== 'all') {
      while (found.length < result.total) {
        const page = await request('songs?' + new URLSearchParams({q:query,offset:found.length,language,filter:requestedFilter}));
        if (query !== $('song-search').value.trim() || filter !== $('song-filter').value || language !== $('song-language').value || !page.songs.length) break;
        found.push(...page.songs);
      }
    }
    if (query !== $('song-search').value.trim() || filter !== $('song-filter').value || language !== $('song-language').value) return;
    songs = reset ? found : [...songs, ...found]; songOffset = songs.length;
    if (allRecent) songTotal = found.length;
    else songTotal = result.total;
  } catch {
    const all = await storedSongs().catch(() => cached('songs') || []);
    if (query !== $('song-search').value.trim() || filter !== $('song-filter').value || language !== $('song-language').value) return;
    const searchText = query.toLowerCase();
    const matches = all.filter(song => (!language || song.language === language) &&
      (filter !== 'favourites' || song.favourite) && (filter !== 'recent' || song.last_projected) &&
      (song.title + ' ' + (song.alternate_title || '') + ' ' + song.stanzas?.map(s => s.lyrics + ' ' + s.transliteration).join(' ')).toLowerCase().includes(searchText));
    songTotal = matches.length; const page = filter === 'all' ? matches.slice(songOffset, songOffset + 80) : matches;
    songs = reset ? page : [...songs, ...page]; songOffset += page.length;
  }
  renderSongs();
}
function renderSongs() {
  $('song-list').replaceChildren(...songs.slice(0, songVisible).map(song => {
    return button(song.title, async () => {
      await openSong(song.id);
    }, 'song-list-title');
  }));
  $('song-more').hidden = songVisible >= songTotal;
}
async function openSong(id) {
  try { currentSong = await request('mobile/song/' + id); await storeSongPage([currentSong]); }
  catch { currentSong = (await storedSongs()).find(song => song.id === id); if (!currentSong) throw Error('This song has not downloaded yet.'); }
  renderSongDetail(); $('song-detail').scrollIntoView({behavior:'smooth'});
}
async function projectSongStanza(song, stanzaNumber) {
  if (!song || !online) throw Error('Connect to Bethel View to display a song.');
  await call('songs/project', {id:song.id,stanza:stanzaNumber,slide:0});
  notice(song.title + ' is displayed.');
}
function renderSongDetail() {
  const song = currentSong; if (!song) return;
  const box = $('song-detail'); box.hidden = false; box.replaceChildren(node('h2', song.title));
  const actions = node('div', null, 'actions');
  actions.append(button(song.favourite ? '★ Favourite' : '☆ Favourite', async () => { await call('songs/favourite',{id:song.id,favourite:!song.favourite}); await openSong(song.id); }));
  actions.append(button('Edit', () => openEditor(song)));
  actions.append(button('Delete', async () => { if (!confirm('Delete this song from Bethel View?')) return; await writeChange('mobile/song-delete',{id:song.id,base_version:song._version}); currentSong = null; box.hidden = true; await loadSongs(true); }));
  actions.append(button('Previous stanza', () => call('songs/stanza-step',{step:-1})));
  actions.append(button('Next stanza', () => call('songs/stanza-step',{step:1})));
  actions.append(button('Clear', () => call('songs/clear',{})));
  actions.append(button('Black', () => call('songs/black',{})));
  actions.append(button('Previous slide',()=>call('songs/step',{step:-1})),button('Next slide',()=>call('songs/step',{step:1})));
  box.append(actions);
  for (const stanza of song.stanzas) {
    const row = button(stanza.lyrics, () => projectSongStanza(song, stanza.stanza_number), 'song-lyrics-tile');
    row.classList.toggle('projected', state.song_live?.song_id === song.id && state.song_live.stanza_number === stanza.stanza_number);
    box.append(row);
  }
  if (state.song_live?.song_id === song.id) box.prepend(node('p','Live stanza ' + state.song_live.stanza_number + ' of ' + state.song_live.stanza_count));
}
function openEditor(song = null) { editorSong = song?.id ? song : null; editorDraft = song; $('song-editor-title').textContent = editorSong ? 'Edit song' : song ? 'Review imported song' : 'Add song'; $('edit-title').value = song?.title || ''; $('edit-language').value = song?.language || 'Tamil'; $('edit-lyrics').value = song?.stanzas.map(s => s.lyrics).join('\n\n') || ''; $('song-editor').showModal(); }
$('song-add').onclick = () => openEditor();
$('song-cancel').onclick = () => { $('song-editor').close(); if (importQueue.length) openEditor(importQueue.shift()); };
$('song-import-file').onchange = async event => {
  if (!online) { notice('Connect to Bethel View to import songs.'); return; }
  for (const file of event.target.files) {
    try {
      const response = await fetch('/api/songs/import/file',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-Filename':encodeURIComponent(file.name)},body:file});
      const result = await response.json(); if (!response.ok) throw Error(result.error || 'Could not read file.');
      importQueue.push(...result.songs.map(song => ({...song,import_format:result.format})));
      if (result.invalid.length) notice(result.invalid.length + ' invalid song records skipped.');
    } catch (error) { notice(file.name + ': ' + error.message); }
  }
  event.target.value = '';
  if (importQueue.length && !$('song-editor').open) openEditor(importQueue.shift());
};
$('song-form').onsubmit = async event => {
  event.preventDefault();
  try {
    const stanzas = $('edit-lyrics').value.trim().split(/\n\s*\n/).filter(Boolean).map((lyrics, index) =>
      ({lyrics,stanza_type:editorDraft?.stanzas[index]?.stanza_type || 'Unlabelled stanza'}));
    const draft = {id:editorSong?.id,base_version:editorSong?._version,
      title:$('edit-title').value,language:$('edit-language').value,stanzas,
      source_url:editorDraft?.source_url,attribution:editorDraft?.attribution,import_format:editorDraft?.import_format};
    const saved = await writeChange('mobile/song-save',draft);
    if (!saved) { $('song-editor').close(); return; }
    await storeSongPage([saved]);
    $('song-editor').close(); await loadSongs(true); currentSong = saved; renderSongDetail(); notice('Song saved to the computer.');
    if (importQueue.length) openEditor(importQueue.shift());
  } catch (error) { notice(error.message); }
};
$('song-search').oninput = () => {
  clearTimeout(searchTimer);
  if (!$('song-search').value.trim()) loadSongs(true);
  else searchTimer = setTimeout(() => loadSongs(true), 250);
};
$('song-language').onchange = () => loadSongs(true);
$('song-filter').onchange = () => loadSongs(true);
$('song-more').onclick = () => { songVisible = Infinity; renderSongs(); };

async function loadMedia() { try { media = await request('mobile/media-library'); cache('media', media); } catch { media = cached('media') || media; } renderMedia(); }
function renderMedia() {
  const selectedText = $('saved-text').value;
  const category = $('media-category').value;
  $('media-category').replaceChildren(node('option','All categories'));
  $('media-category').firstChild.value = '';
  for (const name of [...new Set(media.items.map(item => item.category).filter(Boolean))].sort()) { const option = node('option',name); option.value = name; $('media-category').append(option); }
  $('media-category').value = category;
  const query = $('media-search').value.toLowerCase(), filter = $('media-filter').value;
  const items = media.items.filter(item => (item.display_name + ' ' + item.original_filename).toLowerCase().includes(query) && (!category || item.category === category) && (!filter || (filter === 'favourite' ? item.favourite : item.mime.startsWith(filter))));
  $('media-list').replaceChildren(...items.map(item => {
    const row = node('div', null, 'item'); const top = node('div', null, 'media-item');
    if (item.thumbnail_url || item.mime.startsWith('image/')) { const img = node('img',null,'thumb'); img.src = item.thumbnail_url || item.url; img.alt = ''; top.append(img); }
    const main = node('div',null,'item-main'); main.append(node('div',item.display_name,'item-title'),node('div',item.category || item.mime,'item-sub')); top.append(main); row.append(top);
    const actions = node('div',null,'actions'); actions.append(button('Project',() => call('media/project',{id:item.id,autoplay:true}),'primary'),button('Options',() => openMedia(item))); row.append(actions); return row;
  }));
  $('saved-text').replaceChildren(node('option','Saved text'));
  $('saved-text').firstChild.value = '';
  for (const item of media.saved) { const option = node('option',item.name); option.value = item.id; $('saved-text').append(option); }
  $('saved-text').value = selectedText || '';
}
function openMedia(item) {
  currentMedia = item; const box = $('media-detail'); box.hidden = false; box.replaceChildren(node('h2',item.display_name));
  const preview = node(item.mime.startsWith('video/') ? 'video' : 'img'); preview.src = item.url;
  stored('content','get',item.checksum).then(blob=>{
    if(blob && preview.isConnected) preview.src=URL.createObjectURL(blob);
  }).catch(()=>{}); if (preview.tagName === 'VIDEO') preview.controls = true; box.append(preview);
  const actions = node('div',null,'actions');
  actions.append(button('Download for offline use', async()=>{
    const response=await fetch(item.url);
    if(!response.ok) throw Error('Download failed');
    await stored('content','put',await response.blob(),item.checksum);
    notice('Downloaded to this phone.');
  }));
  actions.append(button('Rename',async () => { const value = prompt('Display name',item.display_name); if (value) { await writeChange('mobile/media-action',{name:'rename',id:item.id,value,base_version:item._version}); await loadMedia(); box.hidden=true; } }));
  actions.append(button('Category',async () => { const value = prompt('Category',item.category); if (value !== null) { await writeChange('mobile/media-action',{name:'category',id:item.id,value,base_version:item._version}); await loadMedia(); box.hidden=true; } }));
  actions.append(button(item.favourite?'Remove favourite':'Favourite',async () => { await writeChange('mobile/media-action',{name:'favourite',id:item.id,value:!item.favourite,base_version:item._version}); await loadMedia(); box.hidden=true; }));
  actions.append(button('Use as background',() => call('media/background',{id:item.id})));
  actions.append(button('Delete',async () => { if (confirm('Delete this media entry?')) { await writeChange('mobile/media-action',{name:'delete',id:item.id,base_version:item._version}); await loadMedia(); box.hidden=true; } }));
  if (item.mime.startsWith('video/')) actions.append(button('Play',() => call('media/playback',{playing:true})),button('Pause',() => call('media/playback',{playing:false})),button('Restart',() => call('media/playback',{position:0,playing:true})));
  if (item.mime.startsWith('video/')) {
    actions.append(button('Mute',() => call('media/playback',{muted:true})),button('Unmute',() => call('media/playback',{muted:false})),button('Loop',() => call('media/playback',{loop:true})));
    const seek = node('input'); seek.type='range'; seek.min='0'; seek.max=String(item.duration || 1); seek.step='1'; seek.setAttribute('aria-label','Seek video'); seek.onchange=()=>call('media/playback',{position:Number(seek.value)}).catch(error=>notice(error.message)); box.append(seek);
    const volume = node('input'); volume.type='range'; volume.min='0'; volume.max='1'; volume.step='.05'; volume.value='1'; volume.setAttribute('aria-label','Video volume'); volume.onchange=()=>call('media/playback',{volume:Number(volume.value)}).catch(error=>notice(error.message)); box.append(volume);
  }
  const fit = node('select'); fit.setAttribute('aria-label','Image fitting'); for (const value of ['fit','fill','stretch']) { const option=node('option',value); option.value=value; fit.append(option); } fit.onchange=()=>call('media/playback',{fit:fit.value}).catch(error=>notice(error.message)); box.append(fit);
  box.append(actions); box.scrollIntoView({behavior:'smooth'});
}
$('media-search').oninput = renderMedia; $('media-filter').onchange = renderMedia; $('media-category').onchange = renderMedia;
$('media-upload').onchange = async event => { for (const file of event.target.files) { try { if (!online) { await enqueue('media/import',file); continue; } const response = await fetch('/api/media/import',{method:'POST',headers:{'X-Filename':encodeURIComponent(file.name),'Content-Type':'application/octet-stream'},body:file}); const result=await response.json(); if (!response.ok) throw Error(result.error); notice(file.name + ' added.'); } catch (error) { notice(error.message); } } event.target.value=''; await loadMedia(); };
$('text-display').onclick = () => call('media/text',{text:mediaKeyboard.projectionText(),record:true}).catch(error => notice(error.message));
$('text-save').onclick = async () => { mediaKeyboard.commit(); const name=prompt('Name for saved text'); if (name) { try { await call('media/save-text',{name,text:$('live-text').value}); await loadMedia(); } catch(error){notice(error.message);} } };
$('text-load').onclick = () => { const item=media.saved.find(row=>row.id===$('saved-text').value); if(item) $('live-text').value=item.text; };
$('text-rename').onclick = async () => { const item=media.saved.find(row=>row.id===$('saved-text').value); if(!item)return; const name=prompt('Rename saved text',item.name); if(name)try{await call('media/rename-text',{id:item.id,name});await loadMedia();}catch(error){notice(error.message);} };
$('text-delete').onclick = async () => { const item=media.saved.find(row=>row.id===$('saved-text').value); if(!item||!confirm('Delete this saved text?'))return; try{await call('media/delete-text',{id:item.id});await loadMedia();}catch(error){notice(error.message);} };
$('media-clear').onclick = () => call('media/clear',{}).catch(error => notice(error.message));
$('media-restore').onclick = () => call('media/restore',{}).catch(error => notice(error.message));

async function init() {
  state = cached('state') || {}; books = cached('books') || []; songs = cached('songs') || []; media = cached('media') || media;
  const initial=state; state={}; if (books.length) fillBooks(); renderState(initial); renderSongs(); renderMedia();
  try { books = await request('books'); cache('books',books); fillBooks(); } catch {}
  await refreshState(); poll(); syncSongLibrary(); loadSongs(true);
  restoreOffline().catch(error=>notice(error.message));
  setInterval(() => {
    if (!online) return;
    if (!$('songs').hidden && currentSong && !$('song-editor').open) {
      const prior=currentSong;
      request('mobile/song/'+prior.id).then(fresh=>{
        if(currentSong===prior && prior._version!==fresh._version){
          currentSong=fresh; renderSongDetail(); storeSongPage([fresh]);
        }
      }).catch(error=>{
        if(currentSong===prior && error.message.includes('not found')){
          currentSong=null; $('song-detail').hidden=true;
        }
      });
    }
    if (!$('songs').hidden && songOffset <= 80) loadSongs(true, true);
    if (!$('media').hidden) loadMedia();
    if (!songSyncing && Date.now() - (cached('songs-synced-at') || 0) > 5 * 60 * 1000) syncSongLibrary();
  }, 6000);
}
let bibleCopy, flushing=false;
let liveToken=null, liveTimer, frozen=false;
const liveButton=button('Start Live',async()=>{
  if(liveToken){ stopLive(); return; }
  const result=await call('media/text',{text:mediaKeyboard.projectionText(),record:true});
  liveToken=result.token;
  liveButton.textContent='Stop Live';
  freezeButton.disabled=false;
});
function stopLive(){
  clearTimeout(liveTimer);
  liveToken=null;
  frozen=false;
  liveButton.textContent='Start Live';
  freezeButton.textContent='Freeze';
  freezeButton.disabled=true;
}
function sendLive(){
  clearTimeout(liveTimer);
  if(!liveToken || frozen) return;
  liveTimer=setTimeout(async()=>{
    try{await call('media/text',{text:mediaKeyboard.projectionText(),record:true,token:liveToken});}
    catch(error){stopLive();notice(error.message);}
  },180);
}
const freezeButton=button('Freeze',()=>{
  frozen=!frozen;
  freezeButton.textContent=frozen?'Resume':'Freeze';
  sendLive();
});
freezeButton.disabled=true;
$('text-display').after(liveButton,freezeButton);
$('live-text').addEventListener('input',event=>{if(!event.isComposing)sendLive();});
const pendingBox=node('section',null,'card');
pendingBox.hidden=true;
document.querySelector('main').prepend(pendingBox);

async function stored(table,method,...args) {
  const db=await offlineStore();
  return new Promise((resolve,reject)=>{
    const tx=db.transaction(table,method.startsWith('get')?'readonly':'readwrite');
    const op=tx.objectStore(table)[method](...args);
    tx.oncomplete=()=>resolve(op.result);
    tx.onabort=()=>reject(tx.error || Error('Storage unavailable'));
  });
}

async function showPending(){
  const rows=await stored('pending','getAll');
  pendingBox.hidden=!rows.length;
  pendingBox.replaceChildren(node('h2','Pending changes'));
  for(const row of rows){
    const line=node('div',null,'item');
    line.append(node('strong',row.data.title || row.data.name || row.path),
      node('p',row.error || 'Waiting for connection'));
    if(row.data.stanzas){
      const copy=node('textarea');
      copy.readOnly=true;
      copy.value=row.data.stanzas.map(s=>s.lyrics).join('\n\n');
      line.append(copy);
    } else if(row.data.value!=null) line.append(node('p',String(row.data.value)));
    if(row.error) line.append(button('Retry',async()=>{
      if(!online || flushing || !confirm('Check the library first. Retrying an interrupted upload may add a duplicate. Continue?')) return;
      row.error='';
      await stored('pending','put',row);
      await flush();
    }));
    line.append(button('Discard',async()=>{
      if(!flushing && confirm('Discard this pending change?')){
        await stored('pending','delete',row.key);
        await showPending();
      }
    }));
    pendingBox.append(line);
  }
}

async function enqueue(path,data){
  await stored('pending','add',{path,data});
  await showPending();
  notice('Saved on this phone until reconnect.');
}

async function writeChange(path,data){
  if(!online) return enqueue(path,data);
  return call(path,data);
}

async function flush(){
  if(flushing) return;
  flushing=true;
  try {
    for(const row of await stored('pending','getAll')){
      if(!online || row.error) continue;
      row.error='Delivery uncertain. Check the computer before retrying.';
      await stored('pending','put',row);
      try {
        if(row.path==='media/import'){
          const response=await fetch('/api/media/import',{method:'POST',headers:{'X-Filename':encodeURIComponent(row.data.name)},body:row.data});
          if(!response.ok) throw Error('Upload failed. Review before retrying.');
        } else {
          const result=await request(row.path,row.data);
          if(result._version) await storeSongPage([result]);
          if(row.path==='mobile/song-delete') await stored('songs','delete',row.data.id);
        }
        await stored('pending','delete',row.key);
      } catch(error){
        row.error=error.message;
        await stored('pending','put',row);
      }
    }
    await showPending();
  } finally { flushing=false; }
}

async function restoreOffline(){
  bibleCopy=await stored('content','get','bible');
  await flush();
  if(online){
    bibleCopy=await request('mobile/bible');
    await stored('content','put',bibleCopy,'bible');
  }
}

init();
