/* Keep the reference fixed while fitting every line of verse text below it. */
function fitVerseText(text, maximum, minimum = 1) {
  if (!text || text.offsetParent === null || !text.clientWidth || !text.clientHeight) return;
  let low = minimum;
  let high = Math.max(low, Math.floor(maximum));
  const fits = size => {
    text.style.fontSize = `${size}px`;
    return text.scrollHeight <= text.clientHeight &&
      text.scrollWidth <= text.clientWidth;
  };
  if (fits(high)) return;
  while (high - low > 1) {
    const middle = Math.floor((low + high) / 2);
    if (fits(middle)) low = middle;
    else high = middle;
  }
  text.style.fontSize = `${low}px`;
}
