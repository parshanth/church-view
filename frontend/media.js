/* Media workspace. All projection actions use the existing application state. */
(() => {
  const panel = document.createElement('section');
  panel.id = 'media-panel';
  panel.hidden = true;
  panel.innerHTML = `
    <div class="media-upper">
      <section class="media-section">
        <h2>Live Text</h2>
        <label class="media-keyboard-toggle"><input id="media-tamil-keyboard" type="checkbox"> Tamil transliteration</label>
        <span id="media-keyboard-hint" role="status"></span>
        <textarea id="media-editor" aria-label="Live text editor" placeholder="Type or paste an announcement…" rows="8"></textarea>
        <div id="media-keyboard-suggestions" class="media-actions" aria-label="Tamil word suggestions" hidden></div>
        <div class="media-actions">
          <button id="media-display">Display</button><button id="media-live">Start Live</button>
          <button id="media-freeze" disabled>Freeze</button><button id="media-editor-clear">Clear Editor</button>
          <button id="media-save">Save Text</button>
        </div>
        <div class="media-actions"><select id="media-text-list" aria-label="Saved text and history"><option value="">Saved text &amp; history</option></select>
          <button id="media-load-text">Load</button><button id="media-project-text">Display</button>
          <button id="media-rename-text">Rename</button><button id="media-delete-text">Delete</button></div>
      </section>
      <section class="media-section">
        <h2>Live Preview</h2>
        <iframe id="media-preview" title="Live projector preview" loading="lazy"></iframe>
        <div class="media-actions"><button id="media-black">Black Screen</button><button id="media-clear">Clear Projector</button>
          <button id="media-restore">Restore Previous Output</button><button id="media-background-restore">Previous Background</button>
          <button id="media-close">Close Projector</button></div>
        <div id="media-playback" hidden class="media-actions">
          <button id="media-play">Play</button><button id="media-pause">Pause</button><button id="media-stop">Stop</button><button id="media-restart">Restart</button>
          <label>Seek <input id="media-seek" type="range" min="0" max="1" step=".1"></label><span id="media-time"></span>
          <label>Volume <input id="media-volume" type="range" min="0" max="1" step=".05" value="1"></label>
          <label><input id="media-mute" type="checkbox"> Mute</label><label><input id="media-loop" type="checkbox"> Loop</label>
        </div>
        <label id="media-fit-wrap" hidden>Image fitting <select id="media-fit"><option value="fit">Fit</option><option value="fill">Fill</option><option value="stretch">Stretch</option></select></label>
      </section>
    </div>
    <section class="media-section" id="media-library">
      <div class="media-actions"><h2>Media Library</h2><button id="media-add">Add Media</button>
        <input id="media-file" type="file" accept=".png,.jpg,.jpeg,.webp,.bmp,.gif,.mp4,.mov,.webm" multiple hidden>
        <button id="media-paste">Paste Image</button><input id="media-search" type="search" placeholder="Search media" aria-label="Search media">
        <select id="media-filter" aria-label="Media type"><option value="">All media</option><option value="image">Images</option><option value="video">Videos</option><option value="favourite">Favourites</option></select>
        <select id="media-category" aria-label="Category"><option value="">All categories</option></select>
        <select id="media-sort" aria-label="Sort"><option value="date">Date added</option><option value="name">Name</option></select>
        <label><input id="media-autoplay" type="checkbox" checked> Autoplay video</label>
      </div>
      <p id="media-drop" tabindex="0">Drop images and videos here, or use Add Media.</p>
      <progress id="media-progress" hidden max="100" value="0"></progress>
      <p id="media-status" role="status"></p><div id="media-cards"></div>
    </section>
    <dialog id="media-menu"><h3 id="media-menu-title"></h3><div class="media-actions" id="media-menu-actions"></div><button id="media-menu-close">Close</button></dialog>`;
  $('songs-panel').after(panel);
  const editor = $('media-editor');
  const keyboard = createMediaKeyboard(editor, $('media-tamil-keyboard'), $('media-keyboard-suggestions'), $('media-keyboard-hint'));
  let library = {items: [], saved: [], history: []};
  let liveToken = null, live = false, frozen = false, composing = false, timer, historyTimer;
  let pending = Promise.resolve(), projection = {}, opened = false;
  const status = message => { $('media-status').textContent = message; };
  const call = (name, data) => api('media/' + name, data);
  async function run(name, data = {}) {
    try { const result = await call(name, data); return result; }
    catch (error) { status(error.message); return null; }
  }
  function controls() {
    $('media-live').textContent = live ? 'Stop Live' : 'Start Live';
    $('media-freeze').disabled = !live;
    $('media-freeze').textContent = frozen ? 'Resume' : 'Freeze';
  }
  function suspend() {
    clearTimeout(timer); clearTimeout(historyTimer);
    live = false; frozen = false; liveToken = null; controls();
  }
  async function sendText(token, record = true) {
    const result = await run('text', {text: keyboard.projectionText(), token, record});
    if (!result) { suspend(); return null; }
    if (!projectorOpen) await openProjector();
    return result.token;
  }
  function queueText(record) {
    pending = pending.then(async () => {
      if (!live || frozen || composing || !liveToken) return;
      const token = await sendText(liveToken, true);
      if (token && live) liveToken = token;
      if (record) refresh();
    });
    return pending;
  }
  function textChanged() {
    if (!live || frozen || composing) return;
    clearTimeout(timer); clearTimeout(historyTimer);
    timer = setTimeout(() => queueText(false), 100);
    historyTimer = setTimeout(() => queueText(true), 800);
  }
  editor.addEventListener('compositionstart', () => { composing = true; clearTimeout(timer); clearTimeout(historyTimer); });
  editor.addEventListener('compositionend', () => { composing = false; textChanged(); });
  editor.addEventListener('input', textChanged);
  $('media-display').onclick = async () => {
    keyboard.commit(); suspend(); await pending; await sendText(null); refresh();
  };
  $('media-live').onclick = async () => {
    if (live) { await queueText(true); suspend(); return; }
    keyboard.commit(); await pending;
    const token = await sendText(null);
    if (token) { liveToken = token; live = true; frozen = false; controls(); refresh(); }
  };
  $('media-freeze').onclick = async () => {
    if (frozen) { frozen = false; controls(); textChanged(); }
    else { await queueText(true); clearTimeout(timer); clearTimeout(historyTimer); frozen = true; controls(); }
  };
  $('media-editor-clear').onclick = () => { suspend(); editor.value = ''; keyboard.update(); };
  $('media-save').onclick = async () => {
    keyboard.commit();
    const name = prompt('Name for saved text');
    if (name && await run('save-text', {name, text: editor.value})) refresh();
  };
  function selectedText() {
    const [kind, id] = $('media-text-list').value.split(':');
    return (kind === 'saved' ? library.saved : library.history).find(row => row.id === id);
  }
  $('media-load-text').onclick = () => { const row = selectedText(); if (row) { suspend(); editor.value = row.text; keyboard.update(); } };
  $('media-project-text').onclick = () => { $('media-load-text').click(); if (selectedText()) $('media-display').click(); };
  $('media-rename-text').onclick = async () => {
    const row = selectedText(); if (!row?.name) return;
    const name = prompt('Rename saved text', row.name);
    if (name && await run('rename-text', {id: row.id, name})) refresh();
  };
  $('media-delete-text').onclick = async () => {
    const row = selectedText(); if (row?.name && confirm('Delete this saved text?') && await run('delete-text', {id: row.id})) refresh();
  };
  for (const name of ['clear', 'restore', 'black']) {
    $('media-' + name).onclick = async () => { suspend(); await pending; await run(name); };
  }
  $('media-background-restore').onclick = () => run('background-restore');
  $('media-close').onclick = () => { suspend(); $('close-screen').click(); };
  async function project(item) {
    suspend(); await pending;
    if (await run('project', {id: item.id, autoplay: $('media-autoplay').checked})) {
      if (!projectorOpen) await openProjector();
      status(''); sync();
    }
  }
  async function inspectFile(file) {
    const url = URL.createObjectURL(file);
    const video = /\.(mp4|mov|webm)$/i.test(file.name);
    const element = document.createElement(video ? 'video' : 'img');
    try {
      if (video) { element.muted = true; element.preload = 'auto'; }
      await new Promise((resolve, reject) => {
        const timeout = setTimeout(() => reject(new Error('Media decoding timed out.')), 20000);
        const done = callback => { clearTimeout(timeout); callback(); };
        element.addEventListener(video ? 'loadeddata' : 'load', () => done(resolve), {once:true});
        element.addEventListener('error', () => done(() => reject(new Error('Unsupported or corrupt media in this runtime.'))), {once:true});
        element.src = url;
      });
      const width = video ? element.videoWidth : element.naturalWidth;
      const height = video ? element.videoHeight : element.naturalHeight;
      if (!width || !height) throw new Error('No decodable image or video frame.');
      const canvas = document.createElement('canvas');
      const scale = Math.min(1, 320 / Math.max(width, height));
      canvas.width = Math.max(1, Math.round(width * scale)); canvas.height = Math.max(1, Math.round(height * scale));
      canvas.getContext('2d').drawImage(element, 0, 0, canvas.width, canvas.height);
      return {width, height, duration: video && Number.isFinite(element.duration) ? element.duration : null,
        thumbnail: canvas.toDataURL('image/jpeg', .8).split(',')[1]};
    } finally { element.removeAttribute('src'); if (video) element.load(); URL.revokeObjectURL(url); }
  }
  function upload(file) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/media/import');
      xhr.setRequestHeader('X-Filename', encodeURIComponent(file.name));
      xhr.upload.onprogress = event => { if (event.lengthComputable) $('media-progress').value = event.loaded / event.total * 100; };
      xhr.onload = () => {
        try { const result = JSON.parse(xhr.responseText); if (xhr.status >= 400) reject(new Error(result.error)); else resolve(result); }
        catch (error) { reject(error); }
      };
      xhr.onerror = () => reject(new Error('Import interrupted.'));
      xhr.send(file);
    });
  }
  let importing = false;
  async function importFiles(files) {
    if (importing || !files.length) return;
    importing = true; $('media-progress').hidden = false;
    const errors = [];
    try {
      for (const file of files) {
        status('Importing ' + file.name); $('media-progress').value = 0;
        try {
          const metadata = await inspectFile(file);
          const item = await upload(file);
          await call('metadata', {id: item.id, ...metadata});
        } catch (error) { errors.push(file.name + ': ' + error.message); }
      }
      await refresh();
      status(errors.length ? errors.join(' • ') : 'Import complete.');
    } finally { importing = false; $('media-progress').hidden = true; }
  }
  $('media-add').onclick = () => $('media-file').click();
  $('media-file').onchange = event => { importFiles([...event.target.files]); event.target.value = ''; };
  const drop = $('media-library');
  drop.addEventListener('dragover', event => { event.preventDefault(); });
  drop.addEventListener('drop', event => { event.preventDefault(); importFiles([...event.dataTransfer.files]); });
  $('media-paste').onclick = async () => {
    $('media-drop').focus();
    try {
      const items = await navigator.clipboard.read();
      for (const item of items) for (const type of item.types) if (type.startsWith('image/')) {
        const blob = await item.getType(type);
        await importFiles([new File([blob], 'Clipboard.' + type.split('/')[1], {type})]); return;
      }
      status('Clipboard does not contain an image.');
    } catch { status('Press Ctrl/Cmd + V in the Media Library to paste an image.'); }
  };
  drop.addEventListener('paste', event => {
    const files = [...event.clipboardData.items].filter(item => item.kind === 'file' && item.type.startsWith('image/')).map(item => item.getAsFile()).filter(Boolean);
    if (!files.length) files.push(...[...event.clipboardData.files].filter(file => file.type.startsWith('image/')));
    if (files.length) { event.preventDefault(); importFiles(files); }
  });
  function menu(item) {
    $('media-menu-title').textContent = item.display_name;
    const actions = $('media-menu-actions'); actions.replaceChildren();
    const add = (label, handler) => {
      const button = document.createElement('button'); button.textContent = label;
      button.onclick = async () => { $('media-menu').close(); await handler(); }; actions.append(button);
    };
    add('Display Now', () => project(item));
    add('Use as Background', () => run('background', {id: item.id}));
    add('Rename', async () => { const value = prompt('Display name', item.display_name); if (value && await run('rename', {id:item.id,value})) refresh(); });
    add('Category', async () => { const value = prompt('Category', item.category); if (value !== null && await run('category', {id:item.id,value})) refresh(); });
    add(item.favourite ? 'Remove Favourite' : 'Add to Favourites', async () => { await run('favourite', {id:item.id,value:!item.favourite}); refresh(); });
    add('Show File Information', () => alert([item.original_filename, item.mime, item.width + ' × ' + item.height, (item.size/1024/1024).toFixed(2) + ' MB', item.checksum].join('\n')));
    add('Delete', async () => { if (confirm('Delete this Media library entry?')) { await run('delete', {id:item.id}); refresh(); } });
    $('media-menu').showModal();
  }
  $('media-menu-close').onclick = () => $('media-menu').close();
  function drawCards() {
    const query = $('media-search').value.toLowerCase(), filter = $('media-filter').value, category = $('media-category').value;
    const items = library.items.filter(item => (item.display_name + ' ' + item.original_filename).toLowerCase().includes(query)
      && (!category || item.category === category) && (!filter || (filter === 'favourite' ? item.favourite : item.mime.startsWith(filter))));
    if ($('media-sort').value === 'name') items.sort((a,b) => a.display_name.localeCompare(b.display_name));
    const cards = $('media-cards'); cards.replaceChildren();
    for (const item of items) {
      const card = document.createElement('article'); card.className = 'media-card'; card.dataset.id = item.id;
      const button = document.createElement('button'); button.className = 'media-card-main';
      const preview = document.createElement('img'); preview.loading = 'lazy'; preview.alt = '';
      if (item.thumbnail_url) preview.src = item.thumbnail_url;
      const name = document.createElement('strong'); name.textContent = item.display_name;
      const detail = document.createElement('span'); detail.textContent = item.missing ? 'Missing file' : item.mime.split('/')[0] + (item.duration ? ' · ' + Math.round(item.duration) + 's' : '') + (item.favourite ? ' · ★' : '');
      button.append(preview, name, detail); button.disabled = item.missing; button.onclick = () => project(item);
      const more = document.createElement('button'); more.className = 'media-more'; more.textContent = '⋯'; more.setAttribute('aria-label', 'Options for ' + item.display_name); more.onclick = () => menu(item);
      card.oncontextmenu = event => { event.preventDefault(); menu(item); };
      card.append(button, more); cards.append(card);
    }
    markActive();
  }
  function markActive() {
    for (const card of $('media-cards').children) card.classList.toggle('media-active', !projection.black && card.dataset.id === projection.media_id);
  }
  async function refresh() {
    try {
      library = await call('library');
      const list = $('media-text-list'), value = list.value;
      list.replaceChildren(new Option('Saved text & history', ''));
      for (const row of library.saved) list.add(new Option('Saved · ' + row.name, 'saved:' + row.id));
      for (const row of library.history) list.add(new Option('Recent · ' + row.text.slice(0,60), 'history:' + row.id));
      list.value = value;
      const categories = $('media-category'), category = categories.value;
      categories.replaceChildren(new Option('All categories',''));
      for (const name of [...new Set(library.items.map(item => item.category).filter(Boolean))].sort()) categories.add(new Option(name, name));
      categories.value = category; drawCards();
    } catch (error) { status(error.message); }
  }
  for (const id of ['media-search','media-filter','media-category','media-sort']) $(id).addEventListener('input', drawCards);
  const playback = data => run('playback', data);
  $('media-play').onclick = () => playback({playing:true});
  $('media-pause').onclick = () => playback({playing:false});
  $('media-stop').onclick = () => playback({playing:false, position:0});
  $('media-restart').onclick = () => playback({playing:true, position:0});
  $('media-seek').onchange = event => playback({position:+event.target.value});
  $('media-volume').onchange = event => playback({volume:+event.target.value});
  $('media-mute').onchange = event => playback({muted:event.target.checked});
  $('media-loop').onchange = event => playback({loop:event.target.checked});
  $('media-fit').onchange = event => playback({fit:event.target.value});
  function seconds(value) { return Math.floor(value / 60) + ':' + String(Math.floor(value % 60)).padStart(2, '0'); }
  async function sync() {
    try {
      const response = await fetch('/api/projection', {cache:'no-store'}); projection = await response.json();
      if (live && projection.media_token !== liveToken) suspend();
      if (panel.hidden) return;
      markActive();
      $('media-black').textContent = projection.black ? 'Restore Screen' : 'Black Screen';
      $('media-fit-wrap').hidden = !['media_image','media_video'].includes(projection.kind);
      $('media-fit').value = projection.fit || 'fit';
      const video = projection.kind === 'media_video';
      $('media-playback').hidden = !video;
      if (video) {
        const play = projection.playback, duration = play.duration || 0;
        let position = play.position + (play.playing && !projection.black ? Date.now()/1000-play.started : 0);
        if (duration) position = play.loop ? position % duration : Math.min(position, duration);
        $('media-seek').max = duration || 1; if (document.activeElement !== $('media-seek')) $('media-seek').value = position;
        $('media-time').textContent = seconds(position) + ' / ' + seconds(duration);
        if (document.activeElement !== $('media-volume')) $('media-volume').value = play.volume;
        $('media-mute').checked = play.muted; $('media-loop').checked = play.loop;
      }
    } catch {}
  }
  window.loadMedia = () => {
    if (!opened) { $('media-preview').src = '/projector.html?preview=1'; opened = true; }
    refresh(); sync();
  };
  setInterval(() => { if (opened) sync(); }, 300);
})();
