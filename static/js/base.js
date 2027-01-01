/** Общие элементы управления. Подключается один раз через базовый шаблон. */
(() => {
    const languageForm = document.querySelector('.language-switch');
    if (languageForm) {
        languageForm.querySelector('select').addEventListener('change', () => languageForm.requestSubmit());
        languageForm.querySelector('button').hidden = true;
    }
    const menuSelector = 'details[data-dismissable-menu][open]';

    document.addEventListener('keydown', event => {
        if (event.key !== 'Escape' || event.defaultPrevented) return;
        const menu = event.target.closest?.(menuSelector);
        if (!menu) return;
        menu.open = false;
        menu.querySelector('summary').focus();
    });
    document.addEventListener('click', event => {
        for (const menu of document.querySelectorAll(menuSelector)) {
            if (!menu.contains(event.target)) menu.open = false;
        }
    });
})();
