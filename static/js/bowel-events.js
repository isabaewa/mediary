(() => {
    const section = document.querySelector('[data-bowel-events]');
    if (!section) return;
    const absent = section.querySelector('.bowel-switch input');
    const conflict = section.querySelector('[data-bowel-conflict]');
    const content = section.querySelector('[data-bowel-content]');
    const list = section.querySelector('[data-bowel-list]');
    const template = section.querySelector('[data-bowel-template]');
    const add = section.querySelector('[data-bowel-add]');
    const total = section.querySelector('[name="bowel_events-TOTAL_FORMS"]');

    const hasEvents = () => Boolean(list.querySelector('[data-bowel-row]:not([hidden]) [data-bowel-card]:not([hidden])'));

    function showRow(row) {
        const deleted = row.querySelector('[name$="-DELETE"]').checked;
        row.querySelector('[data-bowel-card]').hidden = deleted;
        row.querySelector('[data-bowel-removed]').hidden = !deleted;
        row.querySelector('[data-bowel-remove]').hidden = false;
    }

    section.classList.add('bowel-events-enhanced');
    for (const row of list.children) {
        row.hidden = row.hasAttribute('data-bowel-spare');
        showRow(row);
    }
    add.hidden = false;
    content.hidden = absent.checked && !hasEvents();

    absent.addEventListener('change', () => {
        const blocked = absent.checked && hasEvents();
        if (blocked) absent.checked = false;
        conflict.hidden = !blocked;
        content.hidden = absent.checked;
    });

    add.addEventListener('click', () => {
        let row = list.querySelector('[data-bowel-spare]');
        if (!row) {
            const index = Number(total.value);
            row = template.content.firstElementChild.cloneNode(true);
            for (const element of row.querySelectorAll('[name], [id], [for], [aria-describedby]')) {
                for (const attribute of ['name', 'id', 'for', 'aria-describedby']) {
                    if (element.hasAttribute(attribute)) {
                        element.setAttribute(attribute, element.getAttribute(attribute).replaceAll('__prefix__', index));
                    }
                }
            }
            list.append(row);
            total.value = index + 1;
        }
        row.removeAttribute('data-bowel-spare');
        row.hidden = false;
        const recorded = row.querySelector('[name$="-recorded"]');
        recorded.checked = true;
        recorded.dispatchEvent(new Event('change', {bubbles: true}));
        showRow(row);
        row.querySelector('input[type="time"]').focus();
    });

    list.addEventListener('click', event => {
        const button = event.target.closest('[data-bowel-remove], [data-bowel-undo]');
        if (!button) return;
        const row = button.closest('[data-bowel-row]');
        const remove = button.hasAttribute('data-bowel-remove');
        const deletion = row.querySelector('[name$="-DELETE"]');
        deletion.checked = remove;
        deletion.dispatchEvent(new Event('change', {bubbles: true}));
        conflict.hidden = true;
        showRow(row);
        if (!remove && absent.checked) absent.checked = false;
        row.querySelector(remove ? '[data-bowel-undo]' : '[data-bowel-remove]').focus();
    });
})();
