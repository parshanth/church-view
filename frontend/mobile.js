const $ = id => document.getElementById(id);
const mediaKeyboard = createMediaKeyboard($('live-text'), $('tamil-keyboard'), $('keyboard-suggestions'), $('keyboard-hint'));
const cache = (key, value) => { try { localStorage.setItem('cv-mobile-' + key, JSON.stringify(value)); } catch {} };
const cached = key => { try { return JSON.parse(localStorage.getItem('cv-mobile-' + key)); } catch { return null; } };
let online = true, state = {}, books = [], songs = [], media = {items:[],saved:[],history:[]};
let songOffset = 0, songTotal = 0, currentSong = null, currentMedia = null, editorSong = null, editorDraft = null, importQueue = [], searchTimer;
let songDatabase, songSyncing = false;
function offlineStore() {
  if (!songDatabase) songDatabase = new Promise((resolve, reject) => {
    const opening = indexedDB.open('church-view-mobile', 1);
    opening.onupgradeneeded = () => opening.result.createObjectStore('songs', {keyPath:'id'});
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
    if (offset >= total) {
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
async function call(path, data) { if (!online) throw Error('Connect to Church View to make changes.'); const result = await request(path, data); await refreshState(); return result; }
function setConnection(value) { online = value; $('connection').textContent = value ? 'Connected to computer' : 'Offline browsing'; }

for (const tab of document.querySelectorAll('nav button')) tab.onclick = () => {
  for (const button of document.querySelectorAll('nav button')) button.classList.toggle('active', button === tab);
  for (const section of document.querySelectorAll('.tab')) section.hidden = section.id !== tab.dataset.tab;
  if (tab.dataset.tab === 'media') loadMedia();
  if (tab.dataset.tab === 'songs') loadSongs(true);
};

function renderState(next) {
  const changed = next.revision !== state.revision;
  state = next;
  $('live').textContent = next.live ? 'Live · ' + next.live : next.screen_black ? 'Screen black' : 'Display clear';
  if (changed) {
    if (document.activeElement !== $('book') && next.book) $('book').value = next.book;
    fillChapters(false);
    if (document.activeElement !== $('chapter') && next.chapter) $('chapter').value = String(next.chapter);
    fillVerses(false);
    if (document.activeElement !== $('verse') && next.verse) $('verse').value = String(next.verse);
    if (document.activeElement !== $('language')) $('language').value = next.translation || 'ta';
    if (next.song_live && currentSong?.id === next.song_live.song_id) renderSongDetail();
  }
}
async function refreshState() { try { const next = await request('state'); setConnection(true); renderState(next); cache('state', next); } catch { setConnection(false); } }
async function poll() { await refreshState(); setTimeout(poll, 600); }

function fillBooks() {
  $('book').replaceChildren(...books.map(book => { const option = node('option', book.name + ' · ' + book.tamil); option.value = book.name; return option; }));
  if (state.book) $('book').value = state.book;
  fillChapters(false);
}
function fillChapters(reset = true) {
  const book = books.find(item => item.name === $('book').value);
  const old = reset ? '' : $('chapter').value || String(state.chapter || '');
  $('chapter').replaceChildren(node('option', 'Chapter'));
  for (let i = 1; i <= (book?.chapters.length || 0); i++) { const option = node('option', i); option.value = String(i); $('chapter').append(option); }
  $('chapter').value = old;
  fillVerses(reset);
}
function fillVerses(reset = true) {
  const book = books.find(item => item.name === $('book').value);
  const chapter = Number($('chapter').value);
  const count = book?.chapters[chapter - 1] || 0;
  const old = reset ? '' : $('verse').value || String(state.verse || '');
  $('verse').replaceChildren(node('option', 'Verse'));
  for (let i = 1; i <= count; i++) { const option = node('option', i); option.value = String(i); $('verse').append(option); }
  $('verse').value = old;
  loadVerses();
}
async function loadVerses() {
  const book = $('book').value, chapter = Number($('chapter').value), language = $('language').value;
  if (!book || !chapter) { $('verse-list').replaceChildren(); return; }
  const key = 'verses-' + book + '-' + chapter + '-' + language;
  let verses = cached(key) || [];
  try { verses = await request('chapter-verses?' + new URLSearchParams({book,chapter,language})); cache(key, verses); } catch {}
  if (book !== $('book').value || chapter !== Number($('chapter').value)) return;
  $('verse-list').replaceChildren(...verses.map(item => {
    const text = Object.values(item.texts).join(' / ');
    const row = button(item.verse + '  ' + text, async () => { $('verse').value = String(item.verse); await selectVerse(true); }, 'verse-row');
    return row;
  }));
}
async function selectVerse(live) {
  const book = $('book').value, chapter = Number($('chapter').value), verse = Number($('verse').value);
  if (!book || !chapter || !verse) throw Error('Choose a book, chapter and verse.');
  if ($('language').value !== state.translation) await call('mode', {language:$('language').value});
  await call('select', {book,chapter,verse});
  if (live) await call('go-live', {});
  notice(live ? 'Verse is live.' : 'Verse selected.');
}
$('book').onchange = () => fillChapters();
$('chapter').onchange = () => fillVerses();
$('language').onchange = loadVerses;
$('verse-select').onclick = () => selectVerse(false).catch(error => notice(error.message));
$('verse-live').onclick = () => selectVerse(true).catch(error => notice(error.message));
$('verse-blank').onclick = () => call('blank', {}).catch(error => notice(error.message));

async function loadSongs(reset = false) {
  if (reset) { songOffset = 0; songs = []; }
  const params = new URLSearchParams({q:$('song-search').value,offset:songOffset,language:$('song-language').value,filter:$('song-filter').value});
  try {
    const result = await request('songs?' + params);
    songs = reset ? result.songs : [...songs, ...result.songs]; songOffset = songs.length; songTotal = result.total;
    if (!$('song-search').value && $('song-filter').value === 'all' && !$('song-language').value) cache('songs', songs);
  } catch {
    const all = await storedSongs().catch(() => cached('songs') || []);
    const query = $('song-search').value.toLowerCase(), language = $('song-language').value, filter = $('song-filter').value;
    const matches = all.filter(song => (!language || song.language === language) &&
      (filter !== 'favourites' || song.favourite) && (filter !== 'recent' || song.last_projected) &&
      (!query || (song.title + ' ' + (song.alternate_title || '') + ' ' + song.stanzas?.map(s => s.lyrics + ' ' + s.transliteration).join(' ')).toLowerCase().includes(query)));
    songTotal = matches.length; const page = matches.slice(songOffset, songOffset + 80); songs = reset ? page : [...songs, ...page]; songOffset += page.length;
  }
  renderSongs();
}
function renderSongs() {
  $('song-list').replaceChildren(...songs.map(song => {
    const row = node('div', null, 'item'); row.append(node('div', song.title, 'item-title'), node('div', song.language, 'item-sub'));
    row.append(button('Open', () => openSong(song.id))); return row;
  }));
  $('song-more').hidden = songOffset >= songTotal;
}
async function openSong(id) {
  try { currentSong = await request('mobile/song/' + id); await storeSongPage([currentSong]); }
  catch { currentSong = (await storedSongs()).find(song => song.id === id); if (!currentSong) throw Error('This song has not downloaded yet.'); }
  renderSongDetail(); $('song-detail').scrollIntoView({behavior:'smooth'});
}
function renderSongDetail() {
  const song = currentSong; if (!song) return;
  const box = $('song-detail'); box.hidden = false; box.replaceChildren(node('h2', song.title));
  const actions = node('div', null, 'actions');
  actions.append(button(song.favourite ? '★ Favourite' : '☆ Favourite', async () => { await call('songs/favourite',{id:song.id,favourite:!song.favourite}); await openSong(song.id); }));
  actions.append(button('Edit', () => openEditor(song)));
  actions.append(button('Delete', async () => { if (!confirm('Delete this song from Church View?')) return; await call('mobile/song-delete',{id:song.id,base_version:song._version}); currentSong = null; box.hidden = true; await loadSongs(true); }));
  actions.append(button('Previous stanza', () => call('songs/stanza-step',{step:-1})));
  actions.append(button('Next stanza', () => call('songs/stanza-step',{step:1})));
  actions.append(button('Clear', () => call('songs/clear',{})));
  actions.append(button('Black', () => call('songs/black',{})));
  box.append(actions);
  for (const stanza of song.stanzas) {
    const row = node('div', null, 'item');
    row.append(node('div', 'Stanza ' + stanza.stanza_number + ' · ' + stanza.stanza_type, 'item-sub'), node('div', stanza.lyrics));
    row.append(button('Project stanza', () => call('songs/project',{id:song.id,stanza:stanza.stanza_number,slide:0}), 'primary'));
    box.append(row);
  }
  if (state.song_live?.song_id === song.id) box.prepend(node('p','Live stanza ' + state.song_live.stanza_number + ' of ' + state.song_live.stanza_count));
}
function openEditor(song = null) { editorSong = song?.id ? song : null; editorDraft = song; $('song-editor-title').textContent = editorSong ? 'Edit song' : song ? 'Review imported song' : 'Add song'; $('edit-title').value = song?.title || ''; $('edit-language').value = song?.language || 'Tamil'; $('edit-lyrics').value = song?.stanzas.map(s => s.lyrics).join('\n\n') || ''; $('song-editor').showModal(); }
$('song-add').onclick = () => openEditor();
$('song-cancel').onclick = () => { $('song-editor').close(); if (importQueue.length) openEditor(importQueue.shift()); };
$('song-import-file').onchange = async event => {
  if (!online) { notice('Connect to Church View to import songs.'); return; }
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
    const saved = await call('mobile/song-save',{id:editorSong?.id,base_version:editorSong?._version,
      title:$('edit-title').value,language:$('edit-language').value,stanzas,
      source_url:editorDraft?.source_url,attribution:editorDraft?.attribution,import_format:editorDraft?.import_format});
    $('song-editor').close(); await loadSongs(true); currentSong = saved; renderSongDetail(); notice('Song saved to the computer.');
    if (importQueue.length) openEditor(importQueue.shift());
  } catch (error) { notice(error.message); }
};
$('song-search').oninput = () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => loadSongs(true), 250); };
$('song-language').onchange = () => loadSongs(true);
$('song-filter').onchange = () => loadSongs(true);
$('song-more').onclick = () => loadSongs();

async function loadMedia() { try { media = await request('mobile/media-library'); cache('media', media); } catch { media = cached('media') || media; } renderMedia(); }
function renderMedia() {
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
}
function openMedia(item) {
  currentMedia = item; const box = $('media-detail'); box.hidden = false; box.replaceChildren(node('h2',item.display_name));
  const preview = node(item.mime.startsWith('video/') ? 'video' : 'img'); preview.src = item.url; if (preview.tagName === 'VIDEO') preview.controls = true; box.append(preview);
  const actions = node('div',null,'actions');
  actions.append(button('Rename',async () => { const value = prompt('Display name',item.display_name); if (value) { await call('mobile/media-action',{name:'rename',id:item.id,value,base_version:item._version}); await loadMedia(); box.hidden=true; } }));
  actions.append(button('Category',async () => { const value = prompt('Category',item.category); if (value !== null) { await call('mobile/media-action',{name:'category',id:item.id,value,base_version:item._version}); await loadMedia(); box.hidden=true; } }));
  actions.append(button(item.favourite?'Remove favourite':'Favourite',async () => { await call('mobile/media-action',{name:'favourite',id:item.id,value:!item.favourite,base_version:item._version}); await loadMedia(); box.hidden=true; }));
  actions.append(button('Use as background',() => call('media/background',{id:item.id})));
  actions.append(button('Delete',async () => { if (confirm('Delete this media entry?')) { await call('mobile/media-action',{name:'delete',id:item.id,base_version:item._version}); await loadMedia(); box.hidden=true; } }));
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
$('media-upload').onchange = async event => { for (const file of event.target.files) { try { if (!online) throw Error('Connect to upload media.'); const response = await fetch('/api/media/import',{method:'POST',headers:{'X-Filename':encodeURIComponent(file.name),'Content-Type':'application/octet-stream'},body:file}); const result=await response.json(); if (!response.ok) throw Error(result.error); notice(file.name + ' added.'); } catch (error) { notice(error.message); } } event.target.value=''; await loadMedia(); };
$('text-display').onclick = () => call('media/text',{text:mediaKeyboard.projectionText(),record:true}).catch(error => notice(error.message));
$('text-save').onclick = async () => { mediaKeyboard.commit(); const name=prompt('Name for saved text'); if (name) { try { await call('media/save-text',{name,text:$('live-text').value}); await loadMedia(); } catch(error){notice(error.message);} } };
$('text-load').onclick = () => { const item=media.saved.find(row=>row.id===$('saved-text').value); if(item) $('live-text').value=item.text; };
$('text-rename').onclick = async () => { const item=media.saved.find(row=>row.id===$('saved-text').value); if(!item)return; const name=prompt('Rename saved text',item.name); if(name)try{await call('media/rename-text',{id:item.id,name});await loadMedia();}catch(error){notice(error.message);} };
$('text-delete').onclick = async () => { const item=media.saved.find(row=>row.id===$('saved-text').value); if(!item||!confirm('Delete this saved text?'))return; try{await call('media/delete-text',{id:item.id});await loadMedia();}catch(error){notice(error.message);} };
$('media-clear').onclick = () => call('media/clear',{}).catch(error => notice(error.message));
$('media-restore').onclick = () => call('media/restore',{}).catch(error => notice(error.message));

async function init() {
  state = cached('state') || {}; books = cached('books') || []; songs = cached('songs') || []; media = cached('media') || media;
  if (books.length) fillBooks(); renderState(state); renderSongs(); renderMedia();
  try { books = await request('books'); cache('books',books); fillBooks(); } catch {}
  await refreshState(); await loadSongs(true); poll(); syncSongLibrary();
  setInterval(() => {
    if (!online) return;
    if (!$('songs').hidden) loadSongs(true);
    if (!$('media').hidden) loadMedia();
    if (!songSyncing && Date.now() - (cached('songs-synced-at') || 0) > 5 * 60 * 1000) syncSongLibrary();
  }, 6000);
}
init();
