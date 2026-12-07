const root = document.documentElement;
const darkMedia = window.matchMedia('(prefers-color-scheme: dark)');
const mobileNavMedia = window.matchMedia('(max-width: 59.99rem)');
const mobileRecipeMedia = window.matchMedia('(max-width: 63.99rem)');
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
let liveRegion;

const svgIcon = (size, d, strokeWidth = '2') => {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', String(size));
    svg.setAttribute('height', String(size));
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', strokeWidth);
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS(ns, 'path');
    path.setAttribute('d', d);
    svg.append(path);
    return svg;
};

const announce = (message) => {
    if (!liveRegion) {
        liveRegion = document.createElement('div');
        liveRegion.className = 'sr-only';
        liveRegion.setAttribute('aria-live', 'polite');
        liveRegion.setAttribute('aria-atomic', 'true');
        document.body.append(liveRegion);
    }
    liveRegion.textContent = '';
    requestAnimationFrame(() => {
        liveRegion.textContent = message;
    });
};

const copyText = async (text) => {
    if (navigator.clipboard && navigator.clipboard.writeText) {
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch {}
    }
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.className = 'sr-only';
    document.body.append(area);
    area.select();
    let ok = false;
    try {
        ok = document.execCommand('copy');
    } catch {}
    area.remove();
    return ok;
};

const storedTheme = () => {
    try {
        return localStorage.getItem('theme');
    } catch {
        return null;
    }
};

const initTheme = () => {
    const button = document.querySelector('.theme-toggle');
    let timer = 0;

    const apply = (theme, animate) => {
        const dark = theme === 'dark' || (theme !== 'light' && darkMedia.matches);
        if (animate && !reducedMotion.matches) {
            root.classList.add('theme-transition');
            clearTimeout(timer);
            timer = setTimeout(() => {
                root.classList.remove('theme-transition');
            }, 220);
        }
        root.dataset.theme = dark ? 'dark' : 'light';
        if (button) {
            const label = dark ? 'Switch to light theme' : 'Switch to dark theme';
            button.setAttribute('aria-pressed', String(dark));
            button.setAttribute('aria-label', label);
            button.title = label;
        }
    };

    apply(storedTheme(), false);
    if (button) {
        button.hidden = false;
        button.addEventListener('click', () => {
            const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
            apply(next, true);
            try {
                localStorage.setItem('theme', next);
            } catch {}
        });
    }
    darkMedia.addEventListener('change', () => {
        apply(storedTheme(), false);
    });
    window.addEventListener('storage', (event) => {
        if (event.key === 'theme') {
            apply(event.newValue, false);
        }
    });
};

const initRecipeRedirect = () => {
    const requestedRecipe = new URLSearchParams(location.search).get('recipe');
    if (requestedRecipe && location.hash === '#recipes') {
        const published = [...document.querySelectorAll('#recipes .recipe-link')].find((link) => link.textContent.trim() === requestedRecipe);
        if (published) {
            location.replace(published.href);
            return true;
        }
    }
    return false;
};

const initMobileNav = () => {
    const header = document.querySelector('.masthead');
    const toggle = document.querySelector('.nav-toggle');
    const panel = document.getElementById('site-nav-links');
    if (!header || !toggle || !panel) {
        return;
    }

    const setOpen = (open) => {
        const isMobile = mobileNavMedia.matches;
        const expanded = isMobile && open;
        header.dataset.mobileNav = expanded ? 'open' : 'closed';
        toggle.setAttribute('aria-expanded', String(expanded));
        toggle.setAttribute('aria-label', expanded ? 'Close site links' : 'Open site links');
        panel.inert = isMobile && !expanded;
    };

    toggle.hidden = false;
    setOpen(false);

    toggle.addEventListener('click', () => {
        setOpen(toggle.getAttribute('aria-expanded') !== 'true');
    });
    panel.addEventListener('click', (event) => {
        if (event.target.closest('a')) {
            setOpen(false);
        }
    });
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && toggle.getAttribute('aria-expanded') === 'true') {
            setOpen(false);
            toggle.focus();
        }
    });
    document.addEventListener('click', (event) => {
        if (toggle.getAttribute('aria-expanded') === 'true' && !header.contains(event.target)) {
            setOpen(false);
        }
    });
    mobileNavMedia.addEventListener('change', () => {
        setOpen(false);
    });
    root.dataset.navReady = '1';
};

const initTabsAndPreviews = () => {
    for (const group of document.querySelectorAll('[data-tabs]')) {
        const list = group.querySelector(':scope > .tab-list');
        if (!list) {
            continue;
        }
        const buttons = [...list.querySelectorAll('button')];
        const panels = buttons.map((button) => document.getElementById(button.getAttribute('aria-controls')));
        const select = (index) => {
            for (const [i, button] of buttons.entries()) {
                const active = i === index;
                button.setAttribute('aria-selected', String(active));
                button.tabIndex = active ? 0 : -1;
                if (panels[i]) {
                    panels[i].hidden = !active;
                }
            }
        };
        for (const [index, button] of buttons.entries()) {
            button.setAttribute('role', 'tab');
            if (panels[index]) {
                panels[index].setAttribute('role', 'tabpanel');
                panels[index].setAttribute('aria-labelledby', button.id);
                panels[index].tabIndex = 0;
            }
            button.addEventListener('click', () => {
                select(index);
            });
            button.addEventListener('keydown', (event) => {
                const next = {
                    ArrowLeft: (index + buttons.length - 1) % buttons.length,
                    ArrowRight: (index + 1) % buttons.length,
                    Home: 0,
                    End: buttons.length - 1,
                }[event.key];
                if (next === undefined) {
                    return;
                }
                event.preventDefault();
                select(next);
                buttons[next].focus();
            });
        }
        list.setAttribute('role', 'tablist');
        list.setAttribute('aria-label', buttons.map((button) => button.textContent.trim()).join(' or '));
        select(0);
        group.dataset.enhanced = '';
        list.hidden = false;
    }

    for (const frame of document.querySelectorAll('.preview-pair iframe')) {
        const resize = () => {
            try {
                const content = frame.contentDocument;
                if (content && content.body && content.body.childElementCount) {
                    const height = Math.min(content.documentElement.scrollHeight, 1200);
                    if (height > frame.clientHeight) {
                        frame.style.height = height + 'px';
                    }
                }
            } catch {}
        };
        frame.addEventListener('load', resize);
        resize();
    }
};

const initCopyButtons = () => {
    for (const pre of document.querySelectorAll('pre')) {
        const code = pre.querySelector('code');
        if (!code || pre.parentElement?.classList.contains('code-block')) {
            continue;
        }
        const wrap = document.createElement('div');
        const text = code.textContent.trimEnd();
        wrap.className = text.includes('\n') ? 'code-block' : 'code-block is-single';
        pre.replaceWith(wrap);
        wrap.append(pre);

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'copy-btn';
        btn.textContent = 'Copy';
        btn.setAttribute('aria-label', 'Copy code');
        let resetTimer = 0;

        btn.addEventListener('click', async () => {
            const ok = await copyText(code.textContent.trimEnd());
            if (!ok) {
                return;
            }
            btn.textContent = 'Copied';
            btn.dataset.copied = 'true';
            announce('Copied to clipboard');
            clearTimeout(resetTimer);
            resetTimer = setTimeout(() => {
                btn.textContent = 'Copy';
                delete btn.dataset.copied;
            }, 1800);
        });
        wrap.append(btn);
    }
};

const initDocEnhancements = () => {
    const disclosure = document.querySelector('.toc-disclosure');
    if (disclosure) {
        disclosure.addEventListener('click', (event) => {
            if (event.target.closest('a')) {
                disclosure.open = false;
            }
        });
    }

    const doc = document.querySelector('.recipe-doc');
    if (doc) {
        for (const heading of doc.querySelectorAll('h2[id], h3[id]')) {
            const label = heading.textContent.trim();
            const link = document.createElement('a');
            link.className = 'heading-anchor';
            link.href = '#' + heading.id;
            link.textContent = '#';
            link.setAttribute('aria-label', 'Copy link to ' + label);
            link.addEventListener('click', async (event) => {
                event.preventDefault();
                const url = new URL(location.href);
                url.hash = heading.id;
                history.replaceState(null, '', url.hash);
                heading.scrollIntoView({ behavior: reducedMotion.matches ? 'auto' : 'smooth' });
                if (await copyText(url.href)) {
                    announce('Link to ' + label + ' copied');
                }
            });
            heading.append(link);
        }
    }

    const tocLinks = [...document.querySelectorAll('.toc-sidebar a[href^="#"]')];
    if (tocLinks.length < 2) {
        return;
    }

    const entries = tocLinks
        .map((link) => {
            const target = document.getElementById(link.getAttribute('href').slice(1));
            return target ? { link, target } : null;
        })
        .filter(Boolean);
    if (entries.length < 2) {
        return;
    }

    let current = '';
    const setActive = (id) => {
        if (!id || id === current) {
            return;
        }
        current = id;
        for (const item of entries) {
            if (item.target.id === id) {
                item.link.setAttribute('aria-current', 'location');
            } else {
                item.link.removeAttribute('aria-current');
            }
        }
    };

    for (const item of entries) {
        item.link.addEventListener('click', () => {
            setActive(item.target.id);
        });
    }

    const visible = new Set();
    const observer = new IntersectionObserver((records) => {
        for (const record of records) {
            if (record.isIntersecting) {
                visible.add(record.target.id);
            } else {
                visible.delete(record.target.id);
            }
        }
        if (visible.size > 0) {
            const first = entries.find((item) => visible.has(item.target.id));
            if (first) {
                setActive(first.target.id);
            }
        } else {
            let fallback = entries[0].target.id;
            for (const item of entries) {
                if (item.target.getBoundingClientRect().top <= 140) {
                    fallback = item.target.id;
                }
            }
            setActive(fallback);
        }
    }, { rootMargin: '-12% 0px -70% 0px', threshold: 0 });

    for (const item of entries) {
        observer.observe(item.target);
    }
    setActive(entries[0].target.id);
};

const initRecipeCatalogFilter = () => {
    const section = document.getElementById('recipes');
    const heading = document.getElementById('recipes-heading');
    const list = section?.querySelector('[data-testid="recipe-list"]');
    if (!section || !heading || !list) {
        return;
    }

    const groups = [...list.querySelectorAll(':scope > section')];
    const items = [...list.querySelectorAll('.card')];
    if (items.length < 4) {
        return;
    }

    const header = document.createElement('div');
    header.className = 'section-header';
    heading.replaceWith(header);
    header.append(heading);

    const form = document.createElement('div');
    form.className = 'filter-control';
    form.setAttribute('role', 'search');

    const box = document.createElement('div');
    box.className = 'filter-box';
    const input = document.createElement('input');
    input.type = 'search';
    input.id = 'recipe-filter-input';
    input.placeholder = 'Search ' + items.length + ' recipes…';
    input.setAttribute('aria-label', 'Search recipes');
    box.append(svgIcon(16, 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14Zm9 16-3.5-3.5'), input);

    const count = document.createElement('span');
    count.className = 'filter-count';
    count.setAttribute('aria-live', 'polite');
    count.textContent = items.length + ' recipes';

    form.append(box, count);
    header.append(form);

    const empty = document.createElement('div');
    empty.className = 'filter-empty';
    empty.hidden = true;
    const emptyText = document.createElement('span');
    emptyText.textContent = 'No recipes match that search.';
    const clearBtn = document.createElement('button');
    clearBtn.type = 'button';
    clearBtn.className = 'filter-clear';
    clearBtn.textContent = 'Clear search';
    empty.append(emptyText, clearBtn);
    list.after(empty);

    const categoryLinks = section.querySelector('.category-links');
    const update = () => {
        const query = input.value.trim().toLowerCase();
        let shown = 0;
        for (const group of groups) {
            const groupTitle = group.querySelector('h3')?.textContent.toLowerCase() || '';
            let groupShown = 0;
            for (const item of group.querySelectorAll('.card')) {
                const match = !query || item.textContent.toLowerCase().includes(query) || groupTitle.includes(query);
                item.hidden = !match;
                if (match) {
                    groupShown += 1;
                    shown += 1;
                }
            }
            group.hidden = groupShown === 0;
        }
        if (categoryLinks) {
            categoryLinks.hidden = Boolean(query);
        }
        count.textContent = query ? shown + ' of ' + items.length : items.length + ' recipes';
        empty.hidden = shown > 0;
    };

    input.addEventListener('input', update);
    input.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && input.value) {
            input.value = '';
            update();
        }
    });
    clearBtn.addEventListener('click', () => {
        input.value = '';
        update();
        input.focus();
    });
    document.addEventListener('keydown', (event) => {
        if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) {
            return;
        }
        const active = document.activeElement;
        if (active && (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA' || active.isContentEditable)) {
            return;
        }
        event.preventDefault();
        input.focus();
        input.scrollIntoView({ block: 'center', behavior: reducedMotion.matches ? 'auto' : 'smooth' });
    });
};

const initRecipeSidebar = () => {
    const nav = document.querySelector('.recipe-nav');
    const toggle = nav?.querySelector('.recipe-nav-toggle');
    const panel = document.getElementById('recipe-nav-panel');
    const inner = panel?.querySelector(':scope > div');
    if (!nav || !toggle || !panel || !inner) {
        return;
    }

    const allLinks = [...inner.querySelectorAll('a')];
    const label = toggle.querySelector('span');
    if (label) {
        label.textContent = 'Browse recipes (' + allLinks.length + ')';
    }

    const filter = document.createElement('input');
    filter.type = 'search';
    filter.className = 'recipe-nav-filter';
    filter.placeholder = 'Filter recipes…';
    filter.setAttribute('aria-label', 'Filter recipes in sidebar');
    inner.prepend(filter);

    const sections = [...inner.querySelectorAll('.group-title')].map((title) => ({
        title,
        list: title.nextElementSibling,
    }));

    filter.addEventListener('input', () => {
        const query = filter.value.trim().toLowerCase();
        for (const group of sections) {
            if (!group.list) {
                continue;
            }
            let shown = 0;
            const titleMatch = group.title.textContent.toLowerCase().includes(query);
            for (const item of group.list.querySelectorAll('li')) {
                const match = !query || titleMatch || item.textContent.toLowerCase().includes(query);
                item.hidden = !match;
                if (match) {
                    shown += 1;
                }
            }
            group.title.hidden = shown === 0;
            group.list.hidden = shown === 0;
        }
    });

    const setDrawer = (open) => {
        const isMobile = mobileRecipeMedia.matches;
        const expanded = isMobile && open;
        nav.dataset.drawer = expanded ? 'open' : 'closed';
        toggle.setAttribute('aria-expanded', String(expanded));
        panel.inert = isMobile && !expanded;
    };

    setDrawer(false);
    toggle.addEventListener('click', () => {
        setDrawer(toggle.getAttribute('aria-expanded') !== 'true');
    });
    mobileRecipeMedia.addEventListener('change', () => {
        setDrawer(false);
    });
    root.dataset.recipeNavReady = '1';

    if (!mobileRecipeMedia.matches) {
        const current = inner.querySelector('[aria-current="page"]');
        if (current && current.offsetTop > inner.clientHeight * 0.65) {
            inner.scrollTop = Math.max(0, current.offsetTop - inner.clientHeight / 2);
        }
    }
};

const initScrollChrome = () => {
    const header = document.querySelector('.masthead');
    const isReadingPage = Boolean(document.querySelector('.guide-layout, .recipe-layout'));
    let progress = null;
    if (header && isReadingPage) {
        progress = document.createElement('div');
        progress.className = 'read-progress';
        progress.setAttribute('aria-hidden', 'true');
        header.append(progress);
    }

    const topBtn = document.createElement('button');
    topBtn.type = 'button';
    topBtn.className = 'back-to-top';
    topBtn.setAttribute('aria-label', 'Back to top');
    topBtn.dataset.visible = 'false';
    topBtn.inert = true;
    topBtn.append(svgIcon(18, 'M12 19V5m-6 6 6-6 6 6', '2.2'));
    topBtn.addEventListener('click', () => {
        window.scrollTo({ top: 0, behavior: reducedMotion.matches ? 'auto' : 'smooth' });
        document.getElementById('main')?.focus({ preventScroll: true });
    });
    document.body.append(topBtn);

    let ticking = false;
    const sync = () => {
        ticking = false;
        const y = window.scrollY;
        const showTop = y > 420;
        root.dataset.scrolled = y > 12 ? 'true' : 'false';
        topBtn.dataset.visible = showTop ? 'true' : 'false';
        topBtn.inert = !showTop;
        if (progress) {
            const max = Math.max(1, root.scrollHeight - window.innerHeight);
            const ratio = Math.min(1, Math.max(0, y / max));
            progress.style.transform = 'scaleX(' + ratio.toFixed(4) + ')';
        }
    };

    const onScroll = () => {
        if (!ticking) {
            ticking = true;
            requestAnimationFrame(sync);
        }
    };

    sync();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll, { passive: true });
};

const initPrefetch = () => {
    if (navigator.connection && navigator.connection.saveData) {
        return;
    }
    if (typeof HTMLScriptElement !== 'undefined' && HTMLScriptElement.supports && HTMLScriptElement.supports('speculationrules')) {
        const script = document.createElement('script');
        script.type = 'speculationrules';
        script.textContent = JSON.stringify({
            prefetch: [{
                where: {
                    and: [
                        { href_matches: '/*' },
                        { not: { href_matches: '/*.md' } },
                        { not: { href_matches: '/*.txt' } },
                        { not: { href_matches: '/*.json' } },
                        { not: { href_matches: '/*.xml' } },
                        { not: { href_matches: '/*/preview/*' } }
                    ]
                },
                eagerness: 'moderate'
            }]
        });
        document.head.append(script);
        return;
    }

    const seen = new Set();
    const pending = new Map();
    const skipExt = ['.md', '.txt', '.json', '.xml'];
    const HOVER_DELAY_MS = 80;
    const MAX_HINTS = 12;

    const resolveLink = (target) => {
        const link = target && target.closest ? target.closest('a[href]') : null;
        if (!link || link.origin !== location.origin) {
            return null;
        }
        const url = link.origin + link.pathname;
        if (url === location.origin + location.pathname || seen.has(url)) {
            return null;
        }
        if (link.pathname.includes('/preview/') || skipExt.some((ext) => link.pathname.endsWith(ext))) {
            return null;
        }
        return { link, url };
    };

    const enqueuePrefetch = (url) => {
        if (seen.size >= MAX_HINTS || seen.has(url)) {
            return;
        }
        seen.add(url);
        const hint = document.createElement('link');
        hint.rel = 'prefetch';
        hint.href = url;
        document.head.append(hint);
    };

    const cancelHover = (target) => {
        const link = target && target.closest ? target.closest('a[href]') : null;
        if (!link) {
            return;
        }
        const timer = pending.get(link);
        if (timer !== undefined) {
            clearTimeout(timer);
            pending.delete(link);
        }
    };

    document.addEventListener('pointerenter', (event) => {
        if (seen.size >= MAX_HINTS) {
            return;
        }
        const resolved = resolveLink(event.target);
        if (!resolved || pending.has(resolved.link)) {
            return;
        }
        const timer = setTimeout(() => {
            pending.delete(resolved.link);
            enqueuePrefetch(resolved.url);
        }, HOVER_DELAY_MS);
        pending.set(resolved.link, timer);
    }, true);
    document.addEventListener('pointerleave', (event) => {
        cancelHover(event.target);
    }, true);
    document.addEventListener('focusin', (event) => {
        const resolved = resolveLink(event.target);
        if (resolved) {
            enqueuePrefetch(resolved.url);
        }
    });
};

const init = () => {
    window.addEventListener('pagereveal', (event) => {
        event.viewTransition?.ready.catch(() => {});
    });
    window.addEventListener('pageswap', (event) => {
        event.viewTransition?.finished.catch(() => {});
    });
    if (initRecipeRedirect()) {
        return;
    }
    initTheme();
    initMobileNav();
    initTabsAndPreviews();
    initCopyButtons();
    initDocEnhancements();
    initRecipeCatalogFilter();
    initRecipeSidebar();
    initScrollChrome();
    initPrefetch();
};

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
} else {
    init();
}
