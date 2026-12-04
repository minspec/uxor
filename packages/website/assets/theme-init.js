// Apply the Toolkit toggle's saved choice before the first stylesheet loads.
(() => {
    let choice;
    try {
        choice = localStorage.getItem('theme');
    } catch {
        // The system preference still works when storage is unavailable.
    }
    document.documentElement.classList.toggle(
        'dark',
        choice === 'dark' || (choice !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches)
    );
})();
