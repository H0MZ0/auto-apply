// Run before the page is painted, including while the application bundle is loading.
let dark = matchMedia('(prefers-color-scheme: dark)').matches
try {
  const saved = localStorage.getItem('internship-theme')
  if (saved) dark = saved === 'dark'
} catch { /* Storage may be disabled. */ }
document.documentElement.classList.toggle('dark', dark)
