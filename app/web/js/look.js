// Dark, or what was chosen instead. It runs before the first picture, so that nothing flashes.
(() => {
  const outside = matchMedia('(prefers-color-scheme: light)');
  const set = () => {
    let chosen = null;
    try { chosen = localStorage.getItem('proofcrow-look'); } catch { /* it stays dark */ }
    const light = chosen === 'light' || (chosen === 'system' && outside.matches);
    document.documentElement.classList.toggle('light', light);
    document.querySelector('meta[name=theme-color]')?.setAttribute('content', light ? '#f4f0f5' : '#170d1c');
    document.querySelector('meta[name=color-scheme]')?.setAttribute('content', light ? 'light' : 'dark');
  };
  set();
  outside.addEventListener('change', set);
  addEventListener('proofcrow-look', set);
  addEventListener('storage', set);
})();
