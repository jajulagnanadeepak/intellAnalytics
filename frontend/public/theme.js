// Runs before the first paint so a light-theme user never sees a dark flash.
try {
  if (JSON.parse(localStorage.getItem('zippto-ui') || '{}').state?.theme === 'light') document.documentElement.classList.remove('dark')
} catch {
  /* storage blocked: keep the default */
}
