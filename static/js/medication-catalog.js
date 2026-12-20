(() => {
    const search = document.querySelector('[data-catalog-search]');
    if (!search || !window.fetch) return;

    const form = search.closest('form');
    const name = form.elements.name;
    const results = search.querySelector('#catalog-suggestions');
    let timer;
    let request;

    function clearSuggestions() {
        clearTimeout(timer);
        request?.abort();
        results.replaceChildren();
        results.hidden = true;
    }

    name.addEventListener('input', () => {
        clearSuggestions();
        const term = name.value.trim();
        if (term.length < 2) return;

        timer = setTimeout(async () => {
            const controller = new AbortController();
            request = controller;
            const url = new URL(search.dataset.catalogSearch, window.location.href);
            url.searchParams.set('q', term);
            try {
                const response = await fetch(url, {
                    headers: {'Accept': 'application/json'},
                    signal: controller.signal,
                });
                if (!response.ok) return;
                const payload = await response.json();
                if (controller.signal.aborted || name.value.trim() !== term) return;

                for (const item of payload.results) {
                    const choice = document.createElement('li');
                    const button = document.createElement('button');
                    button.type = 'button';
                    button.className = 'btn btn-light btn-sm';
                    button.textContent = [item.name, item.release_form, item.strength].filter(Boolean).join(' · ');
                    button.addEventListener('click', () => {
                        name.value = item.name;
                        form.elements.release_form.value = item.release_form;
                        form.elements.strength.value = item.strength;
                        name.dispatchEvent(new Event('change', {bubbles: true}));
                        clearSuggestions();
                        name.focus();
                    });
                    choice.append(button);
                    results.append(choice);
                }
                results.hidden = !results.childElementCount;
            } catch {
                // Ссылка на полный каталог доступна при ошибке загрузки подсказок.
            }
        }, 180);
    });

    search.addEventListener('keydown', event => {
        if (event.key === 'Escape' && !results.hidden) {
            event.preventDefault();
            clearSuggestions();
            name.focus();
        }
    });
})();
