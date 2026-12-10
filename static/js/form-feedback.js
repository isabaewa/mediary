/** После серверной ошибки открыть нужный блок и перейти к полю. */
(() => {
    const summary = document.querySelector('[data-form-errors]');
    const form = summary?.closest('form');
    if (!form) return;

    for (const field of form.querySelectorAll('[aria-invalid="true"]')) {
        for (let parent = field.parentElement; parent && parent !== form; parent = parent.parentElement) {
            if (parent.tagName === 'DETAILS') parent.open = true;
        }
        const target = field.getClientRects().length ? field : field.closest('.mb-3')?.querySelector(
            '.choice-buttons button, .pain-options button',
        );
        if (target && !target.disabled && target.getClientRects().length) {
            target.focus();
            return;
        }
    }
    summary.focus();
})();
