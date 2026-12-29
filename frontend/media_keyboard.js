/* Local phonetic keyboard for the Media editor. */
(() => {
  const vowels = {a:['அ',''],aa:['ஆ','ா'],i:['இ','ி'],ee:['ஈ','ீ'],ii:['ஈ','ீ'],u:['உ','ு'],oo:['ஊ','ூ'],uu:['ஊ','ூ'],
    e:['எ','ெ'],ae:['ஏ','ே'],ai:['ஐ','ை'],o:['ஒ','ொ'],oa:['ஓ','ோ'],au:['ஔ','ௌ']};
  const consonants = {ng:'ங',nj:'ஞ',zh:'ழ',sh:'ஷ',th:'த',dh:'த',ch:'ச',ph:'ப',kh:'க',gh:'க',
    k:'க',g:'க',s:'ச',c:'ச',j:'ஜ',t:'ட',d:'ட',n:'ந',p:'ப',b:'ப',m:'ம',y:'ய',r:'ர',l:'ல',v:'வ',w:'வ',h:'ஹ',f:'ஃப'};
  function soundKey(word) {
    return word.toLowerCase()
      .replace(/^(iyae|iye|ye|je)/, 'e').replaceAll('ae','e').replaceAll('oa','o').replace(/ay$/,'ai')
      .replaceAll('dh','t').replaceAll('th','t').replaceAll('zh','l').replaceAll('sh','s')
      .replace(/([aeiou])\1+/g,'$1').replace(/([bcdfghjklmnpqrstvwxyz])\1+/g,'$1')
      .replaceAll('d','t').replaceAll('v','w').replaceAll('ntr','nr').replaceAll('ngk','ng').replaceAll('njc','nj');
  }
  function fallback(word) {
    word = word.toLowerCase();
    let result = '', position = 0;
    const match = table => Object.hasOwn(table, word.slice(position, position + 2)) ? word.slice(position, position + 2) :
      Object.hasOwn(table, word[position]) ? word[position] : '';
    while (position < word.length) {
      const vowel = match(vowels);
      if (vowel) { result += vowels[vowel][0]; position += vowel.length; continue; }
      const consonant = match(consonants);
      if (!consonant) { result += word[position++]; continue; }
      const start = position;
      position += consonant.length;
      const next = match(vowels);
      const base = consonant === 'n' && start > 0 && !next ? 'ன' : consonants[consonant];
      result += base + (next ? vowels[next][1] : '்');
      position += next.length;
    }
    return result;
  }
  window.createMediaKeyboard = (editor, toggle, suggestions, hint) => {
    let dictionary = null, loading = null, enabled = false, composing = false, replacing = false;
    let active = null, choices = [];
    const wordAtCaret = () => {
      if (editor.selectionStart !== editor.selectionEnd) return null;
      const caret = editor.selectionStart;
      const left = editor.value.slice(0, caret).match(/[a-zA-Z]+$/)?.[0];
      if (!left) return null;
      const right = editor.value.slice(caret).match(/^[a-zA-Z]+/)?.[0] || '';
      return {start: caret - left.length, end: caret + right.length, word: left + right};
    };
    function candidates(word) {
      if (!dictionary) return [];
      const lower = word.toLowerCase();
      const key = soundKey(lower);
      const exact = Object.hasOwn(dictionary.exact, lower) ? dictionary.exact[lower] : [];
      const phonetic = Object.hasOwn(dictionary.sounds, key) ? dictionary.sounds[key] : [];
      return [...new Set([...exact, ...phonetic, fallback(lower)])].slice(0, 6);
    }
    function update() {
      active = enabled && !composing ? wordAtCaret() : null;
      choices = active ? candidates(active.word) : [];
      suggestions.replaceChildren();
      suggestions.hidden = !choices.length;
      for (const [index, choice] of choices.entries()) {
        const button = document.createElement('button');
        button.type = 'button'; button.textContent = choice;
        button.title = index === 0 ? 'First suggestion · Space' : 'Use this spelling';
        button.onmousedown = event => event.preventDefault();
        button.onclick = () => {
          if (active) replace(active, choice + ' ');
          editor.focus();
        };
        suggestions.append(button);
      }
    }
    function replace(range, value) {
      if (editor.value.slice(range.start, range.end) !== range.word) return false;
      replacing = true;
      editor.focus();
      editor.setSelectionRange(range.start, range.end);
      // The native editing command preserves the textarea's undo history.
      if (!document.execCommand('insertText', false, value)) {
        editor.setRangeText(value, range.start, range.end, 'end');
        editor.dispatchEvent(new Event('input', {bubbles:true}));
      }
      replacing = false;
      update();
      return true;
    }
    function commit(separator = '') {
      if (!enabled || composing) return false;
      const range = wordAtCaret();
      const word = range && range.end === editor.selectionEnd && candidates(range.word)[0];
      return word ? replace(range, word + separator) : false;
    }
    toggle.addEventListener('change', async () => {
      if (!toggle.checked) { enabled = false; hint.textContent = ''; update(); return; }
      hint.textContent = 'Loading Tamil keyboard…';
      toggle.disabled = true;
      try {
        if (!dictionary) {
          loading ||= fetch('/api/media/transliteration').then(response => {
            if (!response.ok) throw new Error('Unable to load keyboard');
            return response.json();
          });
          dictionary = await loading;
        }
        enabled = toggle.checked;
        hint.textContent = 'Type Tamil in English letters. Space accepts the first suggestion.';
      } catch {
        loading = null; toggle.checked = false; enabled = false; hint.textContent = 'Tamil keyboard unavailable. Try again.';
      } finally { toggle.disabled = false; update(); }
    });
    editor.addEventListener('keydown', event => {
      if (!enabled || composing || event.isComposing || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === ' ' || event.key === 'Enter' || /^[.,!?;:]$/.test(event.key)) {
        if (commit(event.key === 'Enter' ? '\n' : event.key)) event.preventDefault();
      }
    });
    editor.addEventListener('input', () => { if (!replacing) update(); });
    editor.addEventListener('compositionstart', () => { composing = true; update(); });
    editor.addEventListener('compositionend', () => { composing = false; update(); });
    editor.addEventListener('click', update);
    editor.addEventListener('keyup', event => { if (['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(event.key)) update(); });
    editor.addEventListener('paste', event => {
      if (!enabled || composing) return;
      const plain = event.clipboardData?.getData('text/plain');
      if (!plain) return;
      const converted = plain.replace(/[a-zA-Z]+/g, word => candidates(word)[0] || word);
      event.preventDefault();
      const range = {start: editor.selectionStart, end: editor.selectionEnd, word: editor.value.slice(editor.selectionStart, editor.selectionEnd)};
      replace(range, converted);
    });
    return {
      commit,
      update,
      projectionText() {
        const range = enabled && !composing && wordAtCaret();
        const choice = range && candidates(range.word)[0];
        return choice ? editor.value.slice(0, range.start) + choice + editor.value.slice(range.end) : editor.value;
      }
    };
  };
})();
