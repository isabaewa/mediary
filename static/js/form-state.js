/** Общее сохранение и защита введённых данных, без записи черновиков в хранилище. */
(() => {
    const forms = [...document.querySelectorAll('form[data-edit-form]')];
    if (!forms.length) return;
    const dialog = document.getElementById('unsaved-dialog');
    const leave = document.getElementById('unsaved-leave');
    let pendingAction;
    let leaving = false;
    // Сравниваем отправляемые значения, исключая служебный CSRF-токен.
    function snapshot(form) {
        const values = [...new FormData(form)].filter(([name]) => name !== 'csrfmiddlewaretoken');
        return JSON.stringify(values);
    }
    const states = forms.map(form => ({
        form,
        baseline: snapshot(form),
        submitting: false,
        dirty: false,
        // После ошибки сервера введённые данные ещё не сохранены.
        rejected: Boolean(form.querySelector('[data-form-errors], [aria-invalid="true"]')),
    }));
    const dirty = state => !state.submitting && (state.rejected || snapshot(state.form) !== state.baseline);
    const hasChanges = () => states.some(dirty);

    function confirmLeave(action, closing = false) {
        if (dialog.open) return;
        pendingAction = action;
        leave.textContent = closing ? gettext('Закрыть без сохранения') : gettext('Уйти без сохранения');
        dialog.showModal();
    }
    document.getElementById('unsaved-stay').addEventListener('click', () => dialog.close());
    leave.addEventListener('click', () => {
        const action = pendingAction;
        dialog.close();
        action?.();
    });
    dialog.addEventListener('close', () => { pendingAction = null; });

    for (const state of states) {
        const {form} = state;
        const buttons = [...form.querySelectorAll('button[type="submit"]')];
        const labels = buttons.map(button => button.innerHTML);
        form.addEventListener('input', () => { state.dirty = dirty(state); });
        form.addEventListener('change', () => { state.dirty = dirty(state); });
        // Автоматическое обновление текущего времени не является правкой пользователя.
        form.addEventListener('form:baseline', () => {
            if (!state.dirty) state.baseline = snapshot(form);
        });
        form.addEventListener('reset', () => queueMicrotask(() => {
            state.baseline = snapshot(form);
            state.dirty = false;
            state.rejected = false;
        }));
        form.addEventListener('submit', event => {
            if (state.submitting) { event.preventDefault(); return; }
            if (event.defaultPrevented) return;
            state.submitting = true;
            form.setAttribute('aria-busy', 'true');
            buttons.forEach(button => { button.disabled = true; button.textContent = gettext('Сохраняем…'); });
        });
        // Возврат кнопок из состояния отправки при восстановлении страницы кнопкой «Назад».
        window.addEventListener('pageshow', () => {
            if (state.submitting) { state.baseline = snapshot(form); state.rejected = false; }
            state.submitting = false;
            form.removeAttribute('aria-busy');
            buttons.forEach((button, i) => { button.disabled = false; button.innerHTML = labels[i]; });
        });
    }

    // При закрытии вкладки браузер разрешает только своё стандартное предупреждение.
    window.addEventListener('beforeunload', event => {
        if (!leaving && hasChanges()) { event.preventDefault(); event.returnValue = ''; }
    });
    document.addEventListener('click', event => {
        if (leaving || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        const close = event.target.closest('.quick-close');
        const quick = states.find(state => state.form.id === 'quick-form');
        if (close && quick && dirty(quick)) {
            event.preventDefault(); event.stopImmediatePropagation();
            confirmLeave(() => { quick.form.reset(); document.getElementById('quick-dialog').close(); }, true);
            return;
        }
        const link = event.target.closest('a[href]');
        if (!link || link.target === '_blank' || link.hasAttribute('download') || !hasChanges()) return;
        const url = new URL(link.href);
        if (!['http:', 'https:'].includes(url.protocol)) return;
        if (url.pathname === location.pathname && url.search === location.search && url.hash) return;
        event.preventDefault(); event.stopImmediatePropagation();
        confirmLeave(() => { leaving = true; location.assign(url); });
    }, true);

    const quickDialog = document.getElementById('quick-dialog');
    quickDialog?.addEventListener('cancel', event => {
        const state = states.find(item => item.form.id === 'quick-form');
        if (!state || !dirty(state)) return;
        event.preventDefault();
        confirmLeave(() => { state.form.reset(); quickDialog.close(); }, true);
    });
    // Выход из аккаунта также не должен незаметно терять введённые данные.
    document.addEventListener('submit', event => {
        const form = event.target;
        if (leaving || forms.includes(form) || !(form.action.endsWith('/accounts/logout/') || form.matches('.language-switch')) || !hasChanges()) return;
        event.preventDefault();
        const language = form.matches('.language-switch') ? form.querySelector('select') : null;
        const selectedLanguage = language?.value;
        if (language) language.value = document.documentElement.lang;
        confirmLeave(() => {
            leaving = true;
            if (language) language.value = selectedLanguage;
            form.requestSubmit();
        });
    }, true);
})();
