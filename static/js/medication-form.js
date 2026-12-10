/** Форма препарата: режим курса, количество приёмов и необязательное время. */
(() => {
    const form = document.getElementById('mainForm');
    const countInput = form?.querySelector('[name="daily_doses"]');
    if (!countInput) return;

    const modeInputs = form.querySelectorAll('[name="intake_mode"]');
    const rows = [...form.querySelectorAll('.dose-slot')];
    const steps = [...form.querySelectorAll('.dose-step')];
    const schedule = form.querySelector('#schedule-details');
    const startDate = form.querySelector('[name="start_date"]');
    const endDate = form.querySelector('[name="end_date"]');
    const duration = form.querySelector('#course-duration');
    const dayFormat = new Intl.NumberFormat(document.documentElement.lang, {style: 'unit', unit: 'day', unitDisplay: 'long'});
    const regularFields = [
        ...form.querySelectorAll('.regular-only'),
        form.querySelector('#daily-count-field'),
        schedule,
    ];
    const isOccasional = () => form.querySelector('[name="intake_mode"]:checked')?.value === 'occasional';

    /** Скрытые слоты не отправляются; введённое время сохраняется при переключении режима. */
    function updateCount() {
        const count = Number(countInput.value);
        steps.forEach(button => {
            button.disabled = Number(button.dataset.step) < 0 ? count <= 1 : count >= 12;
        });
        rows.forEach(row => {
            const active = Number(row.dataset.slot) <= count;
            row.hidden = !active;
            row.querySelector('input').disabled = !active || isOccasional();
        });
    }

    function updateDuration() {
        // ISO-даты считаются в UTC, чтобы переходы летнего времени не меняли число дней.
        const days = (Date.parse(endDate.value) - Date.parse(startDate.value)) / 86400000 + 1;
        const visible = !isOccasional() && Number.isFinite(days) && days >= 1;
        duration.hidden = !visible;
        duration.textContent = visible ? interpolate(gettext('Курс: %(duration)s'), {duration: dayFormat.format(days)}, true) : '';
    }
    startDate.addEventListener('input', updateDuration);
    endDate.addEventListener('input', updateDuration);

    function updateMode() {
        const occasional = isOccasional();
        regularFields.forEach(container => {
            container.hidden = occasional;
            container.querySelectorAll('input, select, textarea').forEach(input => {
                input.disabled = occasional;
            });
        });
        updateCount();
        updateDuration();
    }

    // И кнопки, и ручной ввод используют один обработчик пересчёта слотов.
    steps.forEach(button => {
        button.hidden = false;
        button.addEventListener('click', () => {
            const current = Number(countInput.value) || 1;
            countInput.value = Math.max(1, Math.min(12, Math.trunc(current) + Number(button.dataset.step)));
            countInput.dispatchEvent(new Event('input', {bubbles: true}));
        });
    });
    countInput.addEventListener('input', updateCount);
    countInput.addEventListener('change', updateCount);
    modeInputs.forEach(input => input.addEventListener('change', updateMode));

    rows.forEach(row => {
        const input = row.querySelector('input');
        const clearButton = row.querySelector('.time-remove');
        const updateClear = () => { clearButton.hidden = !input.value; };
        input.addEventListener('input', updateClear);
        clearButton.addEventListener('click', () => {
            input.value = '';
            input.dispatchEvent(new Event('input', {bubbles: true}));
            input.focus();
        });
        updateClear();
    });

    // При ошибке серверной проверки восстанавливаем состояние из полей Django.
    updateMode();
})();
