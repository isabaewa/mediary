(() => {
    const form = document.getElementById('stop-courses');
    const opener = document.getElementById('manage-courses');
    if (!form || !opener) return;

    const toolbar = document.getElementById('course-bulk-actions');
    const confirmation = document.getElementById('course-confirmation');
    const selectAll = document.getElementById('select-courses');
    const selectAllLabel = selectAll.closest('label');
    const review = document.getElementById('review-courses');
    const submit = document.getElementById('stop-courses-submit');
    const cancel = document.getElementById('cancel-course-selection');
    const back = document.getElementById('back-to-courses');
    const choices = [...form.querySelectorAll('[name="medications"]')];
    const unavailableCards = [...form.querySelectorAll('.medication-card:not(.is-selectable)')];

    function setInactiveCards(selecting) {
        unavailableCards.forEach(card => {
            card.inert = selecting;
            card.classList.toggle('is-unavailable', selecting);
        });
    }

    function selectedCount() {
        return choices.filter(input => input.checked).length;
    }

    function updateSelection() {
        const count = selectedCount();
        document.getElementById('course-selection-count').textContent = interpolate(gettext('Выбрано: %(count)s'), {count}, true);
        review.disabled = count === 0;
        review.textContent = count ? interpolate(gettext('Завершить (%(count)s)'), {count}, true) : gettext('Завершить');
        selectAll.checked = count === choices.length;
        selectAll.indeterminate = count > 0 && count < choices.length;
        choices.forEach(input => {
            input.closest('.medication-card').classList.toggle('is-selected', input.checked);
        });
        confirmation.hidden = true;
    }

    function closeSelection() {
        choices.forEach(input => {
            input.checked = false;
            input.hidden = true;
            input.disabled = true;
        });
        form.classList.remove('is-selecting');
        setInactiveCards(false);
        updateSelection();
        toolbar.hidden = true;
        selectAllLabel.hidden = true;
        opener.hidden = false;
        opener.setAttribute('aria-expanded', 'false');
        opener.focus({preventScroll: true});
    }

    opener.hidden = false;
    opener.addEventListener('click', () => {
        opener.hidden = true;
        opener.setAttribute('aria-expanded', 'true');
        toolbar.hidden = false;
        selectAllLabel.hidden = choices.length < 2;
        form.classList.add('is-selecting');
        setInactiveCards(true);
        choices.forEach(input => { input.hidden = false; input.disabled = false; });
        updateSelection();
        choices[0]?.focus({preventScroll: true});
    });
    selectAll.addEventListener('change', () => {
        choices.forEach(input => { input.checked = selectAll.checked; });
    });
    form.addEventListener('change', () => {
        updateSelection();
        toolbar.hidden = false;
    });
    cancel.addEventListener('click', closeSelection);
    review.addEventListener('click', () => {
        if (!selectedCount()) return;
        document.getElementById('course-confirmation-title').textContent =
            interpolate(gettext('Завершить курсы (%(count)s)?'), {count: selectedCount()}, true);
        toolbar.hidden = true;
        confirmation.hidden = false;
        submit.focus({preventScroll: true});
    });
    back.addEventListener('click', () => {
        confirmation.hidden = true;
        toolbar.hidden = false;
        review.focus({preventScroll: true});
    });
    form.addEventListener('keydown', event => {
        if (event.key !== 'Escape') return;
        event.preventDefault();
        if (!confirmation.hidden) back.click();
        else closeSelection();
    });
    form.addEventListener('submit', event => {
        if (confirmation.hidden || !selectedCount()) {
            event.preventDefault();
            return;
        }
        submit.disabled = true;
        form.setAttribute('aria-busy', 'true');
    });
    window.addEventListener('pageshow', () => {
        submit.disabled = false;
        form.removeAttribute('aria-busy');
        choices.forEach(input => {
            input.checked = false;
            input.hidden = true;
            input.disabled = true;
        });
        form.classList.remove('is-selecting');
        setInactiveCards(false);
        updateSelection();
        toolbar.hidden = true;
        selectAllLabel.hidden = true;
        opener.hidden = false;
        opener.setAttribute('aria-expanded', 'false');
    });
})();
