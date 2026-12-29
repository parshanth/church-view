const DEFAULT_THEME_COLOR = '#1e6b4d';

function applyThemeColor(color) {
  if (!/^#[0-9a-f]{6}$/i.test(color || '')) return;
  const red = parseInt(color.slice(1, 3), 16) / 255;
  const green = parseInt(color.slice(3, 5), 16) / 255;
  const blue = parseInt(color.slice(5, 7), 16) / 255;
  const maximum = Math.max(red, green, blue), minimum = Math.min(red, green, blue);
  const lightness = (maximum + minimum) / 2;
  const delta = maximum - minimum;
  let hue = 0;
  if (delta) {
    if (maximum === red) hue = ((green - blue) / delta) % 6;
    else if (maximum === green) hue = (blue - red) / delta + 2;
    else hue = (red - green) / delta + 4;
    hue = Math.round(hue * 60);
    if (hue < 0) hue += 360;
  }
  const saturation = delta ? delta / (1 - Math.abs(2 * lightness - 1)) : 0;
  const s = Math.round(Math.max(18, Math.min(76, saturation * 100)));
  const shade = value => `hsl(${hue} ${s}% ${value}%)`;
  const root = document.documentElement;
  root.style.setProperty('--theme-color', color.toLowerCase());
  root.style.setProperty('--ink', shade(5));
  root.style.setProperty('--deck', shade(9));
  root.style.setProperty('--raised', shade(15));
  root.style.setProperty('--line', shade(25));
  root.style.setProperty('--line-strong', shade(38));
  root.style.setProperty('--stage-start', shade(28));
  root.style.setProperty('--stage-mid', shade(12));
  root.style.setProperty('--stage-end', shade(6));
}
