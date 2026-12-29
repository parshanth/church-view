(() => {
const el = id => document.getElementById(id);
let list = [], total = 0, selected = null, activeStanza = 1, editingId = null, editor = [], searchTimer;
let query = '', offset = 0, request = 0, live = null, resultCursor = 0, selectedMatch = null, languageExplicit = false;
let lastLiveKey = '';
let importOriginal = '', importFormat = '', cleanUndo = null, bulkSongs = [], duplicateChoice = null, bulkEditingIndex = -1;
const types = ['Unlabelled stanza','Verse','Chorus','Bridge','Pallavi','Saranam'];
const call = async (path, data) => {
  const response = await fetch('/api/' + path, data === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
  const value = await response.json();
  if (!response.ok) throw Error(value.error || 'Request failed');
  return value;
};
const lang = value => /[\u0b80-\u0bff]/.test(value) ? (/[a-z]/i.test(value) ? 'Mixed' : 'Tamil') : /[a-z]/i.test(value) ? 'English' : 'Other';
const parse = value => {
  const result=[];let lines=[],kind='Unlabelled stanza';
  const finish=()=>{if(lines.length)result.push({lyrics:lines.join('\n'),stanza_type:kind});lines=[];kind='Unlabelled stanza'};
  for(const raw of value.replace(/\r\n?/g,'\n').split('\n')){
    const line=raw.trim();if(!line){finish();continue}
    const label=/^(?:verse|v)\s*\d+\s*[:.)-]?$/i.test(line)?'Verse':
      /^(?:chorus|refrain|pre[- ]?chorus)\s*\d*\s*[:.)-]?$/i.test(line)?'Chorus':
      /^bridge\s*\d*\s*[:.)-]?$/i.test(line)?'Bridge':
      /^(?:pallavi|பல்லவி)\s*[:.)-]?$/i.test(line)?'Pallavi':
      /^(?:saranam|சரணம்)\s*\d*\s*[:.)-]?$/i.test(line)?'Saranam':
      /^\d+[.)]\s*$/.test(line)?'Verse':null;
    if(label){finish();kind=label;continue}lines.push(line);
  }
  finish();return result;
};
async function load(reset=true) {
  const own = ++request;
  if (reset) { offset=0; list=[]; }
  try {
    const language = query && !languageExplicit ? '' : el('song-language').value;
    const result = await call('songs?' + new URLSearchParams({q:query,offset,language,filter:el('song-filter').value}));
    if (own !== request) return;
    list.push(...result.songs); total=result.total; offset=list.length;
    renderList();
    el('song-search-help').hidden=!(query && !total);
    const status = await call('songs/status');
    if (own !== request) return;
    const temps=await call('songs/temporary');
    if (own !== request) return;
    renderTemporary(temps.songs);
    if (status.importing) { el('song-count').textContent += ` · Indexing ${status.indexed_songs.toLocaleString()}/${status.count.toLocaleString()}…`; setTimeout(() => load(true),1500); }
    else if (status.import_result?.error) el('song-notice').textContent = 'Library import: ' + status.import_result.error;
    else if (!status.source_available && !total) el('song-notice').textContent = 'Bundled songs.db is missing. You can still add songs.';
  } catch (error) { el('song-notice').textContent=error.message; }
}
window.loadSongs = () => load(true);
window.refreshPhoneSongs = async () => {
  await load(true);
  if (!selected || selected.temporary) return;
  const prior = selected;
  try {
    const fresh = await call('songs/'+prior.id);
    if(selected===prior){selected=fresh; renderSelected();}
  } catch(error){
    if(selected===prior && error.message.includes('not found')){selected=null;renderSelected();}
  }
};
function renderTemporary(songs){
  el('song-temporary-section').hidden=!songs.length;
  const box=el('song-temporary-list');box.replaceChildren();
  for(const song of songs){
    const button=document.createElement('button');button.type='button';button.className='song-row';
    button.textContent=`${song.title} · temporary`;button.onclick=()=>choose(song.id);box.append(button);
  }
}
function renderList() {
  el('song-count').textContent = `${total.toLocaleString()} songs`;
  el('song-more').hidden = list.length >= total;
  const box=el('song-list'); box.replaceChildren();
  list.forEach((song,index) => {
    const button=document.createElement('button'); button.className='song-row'; button.type='button';
    button.classList.toggle('selected',song.id===selected?.id);
    button.classList.toggle('search-focus',!!query && index===resultCursor);
    const title=document.createElement('strong'); title.textContent=song.title;
    const sub=document.createElement('small'); sub.textContent=song.alternate_title ? `${song.language} · ${song.alternate_title}` : song.language;
    button.append(title,sub);
    if (query && song.matches?.length) {
      for(const match of song.matches.slice(0,4)) {
        const line=document.createElement('span');line.className='song-match';
        line.append(document.createTextNode(`Stanza ${match.stanza_number} · `));
        const words=new Set(match.highlights||[]);
        for(const part of match.snippet.split(/([\p{L}\p{M}\p{N}]+)/u)) {
          if(words.has(part)){const mark=document.createElement('mark');mark.textContent=part;line.append(mark)}
          else line.append(document.createTextNode(part));
        }
        line.onclick=event=>{event.stopPropagation();choose(song.id,match.stanza_number)};
        button.append(line);
      }
    }
    button.onclick=()=>{resultCursor=index;choose(song.id,song.match_stanza)}; box.append(button);
  });
}
async function choose(id,match) {
  try { selected=await call('songs/'+id); activeStanza=match || 1; selectedMatch=match || null; renderSelected(match); renderList(); }
  catch(error) { el('song-notice').textContent=error.message; }
}
function renderSelected(match) {
  el('song-title').textContent=selected?.title || 'Choose a song';
  el('song-edit').disabled=el('song-delete').disabled=!selected;
  el('song-favourite').disabled=!selected || !!selected?.temporary;
  el('song-save-temp').hidden=!selected?.temporary;
  el('song-favourite').textContent=selected?.favourite?'★ Favourite':'☆ Favourite';
  el('song-notice').textContent=match ? `Lyrics match in stanza ${match}` : '';
  const box=el('song-stanzas');box.replaceChildren();
  for (const stanza of selected?.stanzas || []) {
    const button=document.createElement('button'); button.type='button';button.className='stanza-card';
    button.classList.toggle('selected',stanza.stanza_number===activeStanza);
    button.classList.toggle('matched',stanza.stanza_number===selectedMatch);
    const projected=live?.song_id===selected.id && live.stanza_number===stanza.stanza_number;
    button.classList.toggle('projected',projected);
    button.setAttribute('aria-current', projected ? 'true' : 'false');
    const label=document.createElement('strong');
    label.textContent=stanza.stanza_type==='Unlabelled stanza' ? `${stanza.stanza_number}.` : `${stanza.stanza_number}. ${stanza.stanza_type}`;
    const lyrics=document.createElement('span'); lyrics.textContent=stanza.lyrics;
    button.append(label,lyrics); button.onclick=()=>project(stanza.stanza_number); box.append(button);
  }
  box.querySelector('.stanza-card.selected')?.scrollIntoView({block:'nearest'});
}
async function project(number) {
  if (!selected) return;
  activeStanza=number;selectedMatch=null;renderSelected();
  if (!await openProjector()) return;
  try { render(await call('songs/project',{id:selected.id,stanza:number})); }
  catch(error) {el('song-notice').textContent=error.message;}
}
window.renderSongState = next => {
  live=next.song_live || null;
  const liveKey = JSON.stringify(live);
  el('song-header-live').textContent=live ? `${live.title} · ${live.stanza_number}/${live.stanza_count}` :
    next.live ? `Bible · ${next.live}` : 'No song live';
  el('song-black').textContent=next.screen_black ? 'Restore' : 'Black';
  el('song-previous').disabled=!live || live.stanza_number <= 1;
  el('song-next').disabled=!live || live.stanza_number >= live.stanza_count;
  el('song-close').disabled=!(next.projector_open || (projector && !projector.closed));
  if (selected && liveKey !== lastLiveKey) renderSelected();
  lastLiveKey = liveKey;
};
function syncEditor() {
  const box=el('song-form-stanzas');box.replaceChildren();
  editor.forEach((stanza,i) => {
    const card=document.createElement('div');card.className='editor-stanza';
    const top=document.createElement('div');top.className='song-toolbar';
    const label=document.createElement('strong'); label.textContent=`Stanza ${i+1}`;
    const type=document.createElement('select');types.forEach(t=>{const o=document.createElement('option');o.value=t;o.textContent=t==='Unlabelled stanza'?'No label':t;type.append(o)});type.value=stanza.stanza_type;
    type.onchange=()=>stanza.stanza_type=type.value;
    top.append(label,type);
    const area=document.createElement('textarea');area.rows=4;area.value=stanza.lyrics;area.oninput=()=>{stanza.lyrics=area.value;duplicateChoice=null};
    const actions=document.createElement('div');actions.className='editor-actions';
    const action=(name,fn,disabled=false)=>{const b=document.createElement('button');b.type='button';b.textContent=name;b.disabled=disabled;b.onclick=fn;actions.append(b)};
    action('↑',()=>{[editor[i-1],editor[i]]=[editor[i],editor[i-1]];syncEditor()},i===0);
    action('↓',()=>{[editor[i+1],editor[i]]=[editor[i],editor[i+1]];syncEditor()},i===editor.length-1);
    action('Split',()=>{const at=area.selectionStart; const a=stanza.lyrics.slice(0,at).trim(),b=stanza.lyrics.slice(at).trim();if(a&&b){stanza.lyrics=a;editor.splice(i+1,0,{lyrics:b,stanza_type:stanza.stanza_type});syncEditor()} else el('song-form-error').textContent='Place the cursor between two parts of the stanza.'});
    action('Merge ↓',()=>{stanza.lyrics+='\n'+editor[i+1].lyrics;editor.splice(i+1,1);syncEditor()},i===editor.length-1);
    action('Remove',()=>{editor.splice(i,1);syncEditor()});
    card.append(top,area,actions);box.append(card);
  });
}
let editingBase = {};
function openEditor(song) {
  editingBase = song?.id && !song.temporary ? {base_title:song.title,base_language:song.language,
    base_stanzas:JSON.parse(JSON.stringify(song.stanzas))} : {};
  editingId=song && !song.temporary ? song.id : null;el('song-dialog-title').textContent=song?(song.temporary?'Save Temporary Song':'Edit Song'):'Add Song';
  el('song-form-title').value=song?.title || '';el('song-form-language').value=song?.language || 'Tamil';
  el('song-form-lyrics').value=song?.stanzas?.map(s=>s.lyrics).join('\n\n') || '';el('song-form-error').textContent='';
  el('song-source-url').value=song?.source_url || '';
  el('song-attribution').value=song?.attribution || '';
  importOriginal='';importFormat=song?.import_format || '';cleanUndo=null;
  duplicateChoice=null;bulkEditingIndex=-1;
  el('song-original-details').hidden=true;el('song-clean-undo').disabled=true;
  el('song-duplicate-review').hidden=true;
  el('song-bulk-apply').hidden=true;
  editor=song ? song.stanzas.map(s=>({lyrics:s.lyrics,stanza_type:s.stanza_type})) : [];
  syncEditor();el('song-dialog').showModal();el('song-form-title').focus();
}
function fillImport(song, format='') {
  openEditor(null);
  el('song-dialog-title').textContent='Review Imported Song';
  el('song-form-title').value=song.title||'';
  el('song-form-language').value=song.language||'Tamil';
  el('song-form-lyrics').value=song.cleaned||song.stanzas?.map(s=>s.lyrics).join('\n\n')||'';
  el('song-source-url').value=song.source_url||'';
  el('song-attribution').value=song.attribution||'';
  importOriginal=song.original||el('song-form-lyrics').value;
  importFormat=format;
  el('song-original').value=importOriginal;
  el('song-original-details').hidden=false;
  editor=song.stanzas||parse(el('song-form-lyrics').value);
  syncEditor();
  if(song.ocr_review)el('song-form-error').textContent=`${song.ocr_engine||'OCR'} text is uncertain. Check every line before saving or projecting.`;
  else if(song.removed?.length)el('song-form-error').textContent=`Review cleaning: ${song.removed.length} non-lyric line(s) removed.`;
  checkDuplicates();
}
async function previewText(text,extra={}) {
  try {
    const song=await call('songs/import/preview',{text,...extra});
    fillImport(song,extra.import_format||'clipboard');
  } catch(error){el('song-notice').textContent=error.message}
}
async function checkDuplicates(){
  if(!el('song-dialog').open||editingId)return;
  try {
    const matches=await call('songs/duplicates',{title:el('song-form-title').value,stanzas:editor});
    const box=el('song-duplicate-review');box.replaceChildren();
    box.hidden=!matches.songs.length;
    for(const song of matches.songs.slice(0,5)){
      const item=document.createElement('div');item.className='song-duplicate';
      const label=document.createElement('span');label.textContent=`Possible duplicate: ${song.title}`;
      const action=(name,fn)=>{const b=document.createElement('button');b.type='button';b.textContent=name;b.onclick=fn;item.append(b)};
      item.append(label);
      action('View Existing',()=>{el('song-dialog').close();choose(song.id)});
      action('Keep Both',()=>{duplicateChoice={action:'keep',id:song.id};el('song-form-error').textContent='Both songs will be kept. Press Save and Open or Save and Project.'});
      action('Update Existing',()=>{duplicateChoice={action:'update',id:song.id};el('song-form-error').textContent=`“${song.title}” will be updated when you save.`});
      action('Cancel Import',()=>el('song-dialog').close());
      box.append(item);
    }
  } catch(error){el('song-form-error').textContent=error.message}
}
const fileImport=async file=>{
  if(file.size>64*1024*1024)throw Error(`${file.name} exceeds 64 MiB.`);
  const response=await fetch('/api/songs/import/file',{method:'POST',headers:{'Content-Type':'application/octet-stream',
    'X-Filename':encodeURIComponent(file.name),'X-OCR-Language':'tam+eng'},body:file});
  const result=await response.json();if(!response.ok)throw Error(result.error||`Could not import ${file.name}`);
  return result;
};
async function importFiles(files){
  const found=[];let invalid=0;
  for(const file of files){
    el('song-notice').textContent=`Reading ${file.name}…`;
    try {const result=await fileImport(file);found.push(...result.songs.map(s=>({...s,import_format:result.format,import_file:file.name,checked:true})));invalid+=result.invalid.length;}
    catch(error){el('song-notice').textContent=`${file.name}: ${error.message}`;invalid++}
  }
  if(!found.length)return;
  if(found.length===1){fillImport(found[0],found[0].import_format);return}
  el('song-notice').textContent=`Checking ${found.length} imported songs for duplicates…`;
  try{
    const matches=await call('songs/import/duplicates',{songs:found.map(s=>({title:s.title,stanzas:s.stanzas}))});
    found.forEach((song,i)=>{song.duplicate_id=matches.ids[i]||null;if(song.duplicate_id)song.checked=false});
  }catch(error){el('song-notice').textContent=`Duplicate review: ${error.message}`}
  bulkSongs=found;bulkVisible=100;renderBulk();el('song-bulk-dialog').showModal();
  el('song-bulk-status').textContent=invalid?`${invalid} invalid or unreadable record(s) skipped.`:'';
}
let bulkVisible=100;
function renderBulk(){
  const selectedCount=bulkSongs.filter(s=>s.checked).length;
  const duplicateCount=bulkSongs.filter(s=>s.duplicate_id).length;
  el('song-bulk-count').textContent=`${bulkSongs.length} detected · ${selectedCount} selected · ${duplicateCount} potential duplicates`;
  const box=el('song-bulk-items');box.replaceChildren();
  bulkSongs.slice(0,bulkVisible).forEach((song,index)=>{
    const row=document.createElement('div');row.className='song-bulk-row';
    const check=document.createElement('input');check.type='checkbox';check.checked=!!song.checked;check.setAttribute('aria-label',`Import ${song.title}`);
    check.onchange=()=>{song.checked=check.checked;renderBulk()};
    const name=document.createElement('strong');name.textContent=song.title;
    const meta=document.createElement('small');meta.textContent=`${song.language} · ${song.stanzas.length} stanza(s)`+
      (song.update_id?' · Update existing':song.keepBoth?' · Keep both':song.duplicate_id?' · Possible duplicate':'')+
      (song.imported?' · Imported':song.error?` · ${song.error}`:'');
    const button=(title,fn)=>{const b=document.createElement('button');b.type='button';b.textContent=title;b.onclick=fn;row.append(b)};
    row.append(check,name,meta);
    button('Review',()=>{fillImport(song,song.import_format);bulkEditingIndex=index;el('song-bulk-apply').hidden=false});
    if(song.duplicate_id){
      button('View Existing',()=>{choose(song.duplicate_id);el('song-bulk-dialog').close()});
      button('Keep Both',()=>{song.checked=true;song.keepBoth=true;song.update_id=null;renderBulk()});
      button('Update Existing',()=>{song.checked=true;song.update_id=song.duplicate_id;song.keepBoth=false;renderBulk()});
    }
    button('Split',()=>{
      const at=Number(prompt(`Split “${song.title}” after stanza number (1–${song.stanzas.length-1})?`));
      if(!Number.isInteger(at)||at<1||at>=song.stanzas.length)return;
      const tail={...song,title:song.stanzas[at].lyrics.split('\n')[0].slice(0,300),stanzas:song.stanzas.slice(at),duplicate_id:null};
      song.stanzas=song.stanzas.slice(0,at);bulkSongs.splice(index+1,0,tail);renderBulk();
    });
    button('Merge ↓',()=>{if(index+1>=bulkSongs.length)return;song.stanzas.push(...bulkSongs[index+1].stanzas);bulkSongs.splice(index+1,1);renderBulk()});
    box.append(row);
  });
  el('song-bulk-more').hidden=bulkVisible>=bulkSongs.length;
}
el('song-add').onclick=()=>openEditor(null);
el('song-edit').onclick=()=>selected&&openEditor(selected);
el('song-save-temp').onclick=()=>selected?.temporary&&openEditor(selected);
el('song-delete').onclick=async()=>{if(!selected || !confirm(`Delete “${selected.title}”?`))return;try{await call(selected.temporary?'songs/temporary/delete':'songs/delete',{id:selected.id});selected=null;renderSelected();await load(true)}catch(e){el('song-notice').textContent=e.message}};
el('song-favourite').onclick=async()=>{if(!selected)return;try{const result=await call('songs/favourite',{id:selected.id,favourite:!selected.favourite});selected.favourite=result.favourite;renderSelected();await load(true)}catch(e){el('song-notice').textContent=e.message}};
el('song-search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{query=el('song-search').value.trim();resultCursor=0;load(true)},120)};
el('song-search').onkeydown=event=>{
  if(event.key==='ArrowDown'||event.key==='ArrowUp') {event.preventDefault();resultCursor=Math.max(0,Math.min(list.length-1,resultCursor+(event.key==='ArrowDown'?1:-1)));renderList();el('song-list').children[resultCursor]?.scrollIntoView({block:'nearest'});}
  else if(event.key==='Enter'&&query&&list.length){event.preventDefault();const song=list[resultCursor];if(selected?.id===song.id&&activeStanza===song.match_stanza)project(activeStanza);else choose(song.id,song.match_stanza)}
  else if(event.key==='Escape'){event.preventDefault();el('song-search').value='';query='';load(true)}
};
el('song-language').onchange=()=>{languageExplicit=true;load(true)};
el('song-filter').onchange=()=>load(true);
el('song-more').onclick=()=>load(false);
el('song-cancel').onclick=el('song-cancel-bottom').onclick=()=>el('song-dialog').close();
el('song-form-lyrics').oninput=()=>{
  const raw=el('song-form-lyrics').value;
  editor=parse(raw);syncEditor();
  if (!editingId && !el('song-form-title').value) el('song-form-title').value=raw.trim().split(/\r?\n/)[0].trim().slice(0,300);
  if (!editingId) el('song-form-language').value=lang(raw);
  duplicateChoice=null;
};
el('song-form-title').oninput=()=>duplicateChoice=null;
el('song-clean').onclick=async()=>{
  try{
    const raw=el('song-form-lyrics').value;
    cleanUndo={raw,title:el('song-form-title').value,language:el('song-form-language').value,editor:editor.map(s=>({...s}))};
    const result=await call('songs/import/preview',{text:raw,title:el('song-form-title').value,
      source_url:el('song-source-url').value,attribution:el('song-attribution').value});
    importOriginal=importOriginal||raw;el('song-original').value=importOriginal;el('song-original-details').hidden=false;
    el('song-form-lyrics').value=result.cleaned;el('song-form-title').value=result.title;
    el('song-form-language').value=result.language;editor=result.stanzas;syncEditor();
    el('song-clean-undo').disabled=false;
    el('song-form-error').textContent=result.removed.length?`Review cleaning: ${result.removed.length} non-lyric line(s) removed.`:'';
    checkDuplicates();
  }catch(error){el('song-form-error').textContent=error.message}
};
el('song-clean-undo').onclick=()=>{
  if(!cleanUndo)return;
  el('song-form-lyrics').value=cleanUndo.raw;el('song-form-title').value=cleanUndo.title;
  el('song-form-language').value=cleanUndo.language;editor=cleanUndo.editor;syncEditor();
  cleanUndo=null;el('song-clean-undo').disabled=true;el('song-form-error').textContent='Cleaning undone.';
};
el('song-add-stanza').onclick=()=>{editor.push({lyrics:'',stanza_type:'Unlabelled stanza'});syncEditor();el('song-form-stanzas').lastElementChild?.querySelector('textarea')?.focus()};
function editorData(){return {...editingBase,id:editingId,title:el('song-form-title').value,language:el('song-form-language').value,
  stanzas:editor,source_url:el('song-source-url').value,attribution:el('song-attribution').value,import_format:importFormat}}
async function saveEditor(intent='open'){
  try {
    const data=editorData();
    if(!data.title.trim()||!data.stanzas.length)throw Error('Enter a title and lyrics.');
    if(intent==='temporary'){
      const temp=await call('songs/temporary',data);
      el('song-dialog').close();await load(true);await choose(temp.id);return;
    }
    if(!editingId){
      const possible=await call('songs/duplicates',{title:data.title,stanzas:data.stanzas});
      if(possible.songs.length&&!duplicateChoice){
        await checkDuplicates();el('song-form-error').textContent='Choose how to handle the possible duplicate before saving.';return;
      }
      if(duplicateChoice?.action==='update')data.id=duplicateChoice.id;
      if(duplicateChoice?.action==='keep')data.allow_duplicate=true;
    }
    const oldTemporary=selected?.temporary?selected.id:null;
    const result=await call('songs/save',data);
    if(oldTemporary)await call('songs/temporary/delete',{id:oldTemporary});
    el('song-dialog').close();await load(true);await choose(result.id);
    if(intent==='project')await project(1);
  }catch(error){el('song-form-error').textContent=error.message}
}
el('song-form').onsubmit=event=>{event.preventDefault();saveEditor('open')};
el('song-save-project').onclick=()=>saveEditor('project');
el('song-use-temporary').onclick=()=>saveEditor('temporary');
el('song-bulk-apply').onclick=()=>{
  if(bulkEditingIndex<0)return;
  const data=editorData();
  bulkSongs[bulkEditingIndex]={...bulkSongs[bulkEditingIndex],...data,cleaned:el('song-form-lyrics').value,
    original:importOriginal,duplicate_id:null};
  el('song-dialog').close();renderBulk();
};
el('song-quick').onclick=()=>{openEditor(null);el('song-dialog-title').textContent='Quick Add Song';el('song-form-lyrics').focus()};
async function importClipboard(){
  const button=el('song-clipboard');
  if(button.disabled)return;
  button.disabled=true;
  try{
    let text;
    if (browserApi()?.read_clipboard) text=await browserApi().read_clipboard();
    else if (navigator.clipboard?.readText) text=await navigator.clipboard.readText();
    else throw Error('Clipboard access is unavailable here. Paste the lyrics into Add Song.');
    if(!text.trim())throw Error('Clipboard is empty. Copy the song lyrics first.');
    const song=await call('songs/import/preview',{text});
    const saved=await call('songs/save',{...song,import_format:'clipboard',reuse_exact:true});
    await load(true);
    await choose(saved.id);
  }catch(error){el('song-notice').textContent=`Clipboard import: ${error.message || error} You can paste directly into Add Song.`}
  finally{button.disabled=false}
}
el('song-clipboard').onclick=importClipboard;
el('song-file').onclick=()=>el('song-file-input').click();
el('song-file-input').onchange=async()=>{await importFiles([...el('song-file-input').files]);el('song-file-input').value=''};
const browserApi=()=>window.pywebview?.api;
async function openSongBrowser(target){
  try{
    const language=el('song-language')?.value || 'Tamil';
    const query=target || `${language} Christian songs`;
    const url=/^https?:\/\//i.test(query)?query:/^[\w.-]+\.[A-Za-z]{2,}(?:\/\S*)?$/.test(query)?'https://'+query:
      'https://www.google.com/search?q='+encodeURIComponent(query+' Christian song lyrics');
    if(browserApi()?.open_song_external){
      const opened=await browserApi().open_song_external(url);
      if(!opened)throw Error('Could not open your default browser.');
    }else{
      window.open(url,'_blank','noopener');
    }
    el('song-browser-address').value=url;el('song-browser-tools').hidden=true;
    el('song-notice').textContent='Opened in your default browser. Copy the lyrics, then use the clipboard icon to add the song.';
  }catch(error){el('song-notice').textContent=`Online search: ${error.message}`}
}
el('song-online').onclick=()=>openSongBrowser(el('song-search').value.trim());
el('song-browser-go').onclick=()=>openSongBrowser(el('song-browser-address').value.trim());
el('song-browser-address').onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();el('song-browser-go').click()}};
async function browserAction(action){
  try{
    if(!browserApi()?.song_browser_action){
      if(action==='close'){el('song-browser-tools').hidden=true;return}
      throw Error('Use the external browser controls, then copy lyrics and paste them into Add Song.');
    }
    const result=await browserApi().song_browser_action(action);
    if(action==='close')el('song-browser-tools').hidden=true;
    else if(result.url)el('song-browser-address').value=result.url;
  }catch(error){el('song-browser-status').textContent=error.message}
}
for(const [id,action] of [['song-browser-back','back'],['song-browser-forward','forward'],['song-browser-refresh','refresh'],['song-browser-close','close']])
  el(id).onclick=()=>browserAction(action);
el('song-browser-select').onclick=async()=>{
  try{
    if(!browserApi()?.song_browser_action)throw Error('Copy selected lyrics in the external browser, then paste them into Add Song.');
    const result=await browserApi().song_browser_action('selection');
    if(!result.text?.trim())throw Error('No website text is selected. Select only the lyrics, then try again.');
    await previewText(result.text,{source_url:result.url,import_format:'website'});
  }catch(error){el('song-browser-status').textContent=error.message}
};
el('song-browser-external').onclick=async()=>{
  try{
    const url=el('song-browser-address').value;
    if(!/^https?:\/\//i.test(url))throw Error('Enter a website URL first.');
    if(browserApi()?.open_song_external)await browserApi().open_song_external(url);
    else window.open(url,'_blank','noopener');
    el('song-browser-status').textContent='Copy lyrics in the external browser, then paste them into Add Song.';
  }catch(error){el('song-browser-status').textContent=error.message}
};
el('song-bulk-more').onclick=()=>{bulkVisible+=100;renderBulk()};
el('song-bulk-close').onclick=el('song-bulk-cancel').onclick=()=>el('song-bulk-dialog').close();
el('song-bulk-save').onclick=async()=>{
  const selectedSongs=bulkSongs.filter(s=>s.checked);let done=0,failed=0;
  el('song-bulk-save').disabled=true;
  for(const song of selectedSongs){
    try{
      const possible=await call('songs/duplicates',{title:song.title,stanzas:song.stanzas});
      if(possible.songs.length&&!song.keepBoth&&!song.update_id){
        song.duplicate_id=possible.songs[0].id;song.checked=false;
        throw Error('Potential duplicate. Review this song before importing.');
      }
      await call('songs/save',{id:song.update_id||null,title:song.title,language:song.language,stanzas:song.stanzas,
        source_url:song.source_url,attribution:song.attribution,import_format:song.import_format,
        allow_duplicate:!!song.keepBoth});done++;song.imported=true;song.checked=false;
    }catch(error){failed++;song.error=error.message}
    el('song-bulk-status').textContent=`Imported ${done}/${selectedSongs.length} · ${failed} failed`;
    await new Promise(resolve=>setTimeout(resolve,0));
  }
  el('song-bulk-save').disabled=false;
  if(!failed){el('song-bulk-dialog').close();await load(true)}
  else renderBulk();
};
el('song-previous').onclick=async()=>{try{render(await call('songs/stanza-step',{step:-1}))}catch(e){el('song-notice').textContent=e.message}};
el('song-next').onclick=async()=>{try{render(await call('songs/stanza-step',{step:1}))}catch(e){el('song-notice').textContent=e.message}};
el('song-clear').onclick=async()=>render(await call('songs/clear',{}));
el('song-black').onclick=async()=>render(await call('songs/black',{}));
el('song-close').onclick=()=>document.getElementById('close-screen').click();
document.addEventListener('keydown',event=>{
  if(activeView!=='songs'||el('song-dialog').open||el('song-bulk-dialog').open||
     event.target.closest('input,textarea,select')||event.target.isContentEditable)return;
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='n'){event.preventDefault();openEditor(null);return}
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='f'){event.preventDefault();el('song-search').focus();return}
  if(event.ctrlKey||event.metaKey||event.altKey)return;
  if(event.key.toLowerCase()==='m'&&!event.isComposing){event.preventDefault();el('song-search').focus();el('song-search').select();return}
  if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();if(selected){activeStanza=Math.max(1,Math.min(selected.stanzas.length,activeStanza+(event.key==='ArrowDown'?1:-1)));renderSelected()}}
  else if(event.key==='ArrowLeft'||event.key==='ArrowRight'){
    event.preventDefault();
    if(live) el(event.key==='ArrowLeft'?'song-previous':'song-next').click();
    else if(selected){activeStanza=Math.max(1,Math.min(selected.stanzas.length,activeStanza+(event.key==='ArrowLeft'?-1:1)));renderSelected()}
  }
  else if(event.key==='Enter'){event.preventDefault();project(activeStanza)}
  else if(event.key===' '){event.preventDefault();if(live) call('songs/step',{step:1}).then(render).catch(e=>el('song-notice').textContent=e.message)}
  else if(event.key==='Escape'){event.preventDefault();el('song-clear').click()}
  else if(event.key.toLowerCase()==='b'){event.preventDefault();el('song-black').click()}
});
})();
