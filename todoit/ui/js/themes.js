// [name, original?, bg, side, panel, card, alt, text, accent, accent2, badge, gold]
// The 14 originals keep the exact colors from the old app's THEMES table.
window.THEMES = [
  ['Ambiance', 1, '#00050F', '#00050F', '#00152C', '#001F3F', '#003366', '#E8F9FF', '#00BCD4', '#33D5E6', '#00E5FF', '#D9B77A'],
  ['Midnight Teal', 1, '#070B14', '#050815', '#0B1224', '#111C33', '#162447', '#F5F7FA', '#00C7B3', '#33D4C2', '#FF6B81', '#E2C27D'],
  ['Dark', 1, '#242933', '#242933', '#3B4252', '#2E3440', '#363D4B', '#E5E9F0', '#5E81AC', '#81A1C1', '#5E81AC', '#EBCB8B'],
  ['Forest', 1, '#050F0A', '#050F0A', '#071810', '#0F2A1D', '#123523', '#EAF7EF', '#69D2A3', '#86E4BC', '#69D2A3', '#D8C38A'],
  ['Galaxy', 1, '#04060C', '#04060C', '#0C1226', '#121A36', '#18245A', '#EBF0FF', '#60C8FF', '#8BD9FF', '#6254CD', '#E6CF94'],
  ['Rustic Ember', 1, '#160E0E', '#160E0E', '#5A1C22', '#782428', '#6A2026', '#F6EEE2', '#C84C41', '#E0675C', '#C84C41', '#E7C07A'],
  ['Aurora Gradient', 1, '#0F172A', '#0D1629', '#172554', '#1E3A8A', '#2563EB', '#F3F4F6', '#6366F1', '#818CF8', '#0EA5E9', '#F2D28C'],
  ['Neo Professional', 1, '#0B0B0C', '#09090A', '#111113', '#171719', '#1B1B1F', '#EDEDED', '#CFCFD6', '#E3E3EA', '#CFCFD6', '#C9B38A'],
  ['Aurora Borealis', 1, '#050F1E', '#050F1E', '#0F1F38', '#17264A', '#1E375A', '#F8FAFC', '#00C7B3', '#33D4C2', '#FF6B81', '#E2C27D'],
  ['Sunset Dune', 1, '#120D0B', '#0F0B09', '#1B1411', '#2A201B', '#2F241E', '#F4EFE8', '#E38B3A', '#F0A15B', '#D9772C', '#E9C98F'],
  ['Crimson Royal', 1, '#0F060B', '#0F060B', '#2A101F', '#3B162C', '#461A34', '#FFF8F0', '#D4AF37', '#DDC064', '#DC3545', '#D4AF37'],
  ['Soft Slate', 1, '#F6F8FB', '#F1F5F9', '#FFFFFF', '#FFFFFF', '#EEF2F7', '#1F2937', '#3B82F6', '#2563EB', '#EF4444', '#A8823A'],
  ['MidnightClay', 1, '#0F0F14', '#0F0F14', '#181820', '#262632', '#2E2E3A', '#F5F7FA', '#00BCA9', '#33C9B8', '#00BCA9', '#D9B77A'],
  ['Zenith Neutral', 1, '#14202C', '#14202C', '#2C3E50', '#34495E', '#3D566E', '#ECF0F1', '#1ABC9C', '#48E0C3', '#1ABC9C', '#E3C98E'],
  ['Obsidian Gold', 0, '#050505', '#030303', '#0E0E0E', '#151515', '#1E1E1E', '#F2EEE6', '#D9B77A', '#EBD1A0', '#D9B77A', '#D9B77A'],
  ['Carbon Mono', 0, '#000000', '#000000', '#0B0B0B', '#141414', '#202020', '#FFFFFF', '#FFFFFF', '#DADADA', '#9A9A9A', '#BFBFBF'],
  ['Sapphire Vault', 0, '#020617', '#01040F', '#0A1A3A', '#0F2350', '#16306B', '#EEF4FF', '#4F8CFF', '#7FAAFF', '#4F8CFF', '#E1C27F'],
  ['Emerald Lounge', 0, '#03110C', '#020C08', '#06231A', '#0A3024', '#0E3D2E', '#EAF8F1', '#2FD39A', '#5EE2B4', '#2FD39A', '#DCC07E'],
  ['Nebula Night', 0, '#07040F', '#05030B', '#140C28', '#1C1238', '#291A50', '#F1EDFF', '#7DD3FC', '#A5E3FF', '#C084FC', '#E8CF96'],
  ['Copper Noir', 0, '#0D0907', '#0A0705', '#1A120E', '#231812', '#2E2018', '#F6EBDD', '#D08C5A', '#E3A77A', '#D08C5A', '#E0BE8A'],
  ['Pearl', 0, '#F7F4EE', '#F1ECE3', '#FFFFFF', '#FFFDF9', '#EEE7DA', '#1E1B16', '#0E7C86', '#0A646C', '#B8863B', '#A47A35'],
  ['Nordic Frost', 0, '#EEF3F8', '#E6EDF5', '#FFFFFF', '#FFFFFF', '#DDE7F1', '#152132', '#2563EB', '#1D4ED8', '#0EA5E9', '#9A7B3E'],
];
window.LIGHT_THEMES = new Set(['Soft Slate', 'Pearl', 'Nordic Frost']);

window.applyTheme = function (name) {
  const t = THEMES.find(x => x[0] === name) || THEMES[0];
  const st = document.body.style;
  ['bg', 'side', 'panel', 'card', 'alt', 'tx', 'ac', 'ac2', 'badge', 'gold'].forEach((k, i) => st.setProperty('--' + k, t[i + 2]));
  const light = LIGHT_THEMES.has(t[0]);
  st.setProperty('--light', light ? 1 : 0);
  document.body.classList.toggle('light', light);
  return t;
};
