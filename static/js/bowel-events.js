(() => {
    const section = document.querySelector('[data-bowel-events]');
    const list = section.querySelector('[data-bowel-list]');
    const template = section.querySelector('[data-bowel-template]');
    const add = section.querySelector('[data-bowel-add]');
    const total = section.querySelector('#id_bowel_events-TOTAL_FORMS');
    add.hidden = false;
    add.addEventListener('click', () => {
        const index = Number(total.value);
        const event = template.content.cloneNode(true);
        for (const element of event.querySelectorAll('[name], [id], [for], [aria-describedby]')) {
            for (const attribute of ['name', 'id', 'for', 'aria-describedby']) {
                if (element.hasAttribute(attribute)) {
                    element.setAttribute(attribute, element.getAttribute(attribute).replaceAll('__prefix__', index));
                }
            }
        }
        const recorded = event.querySelector('[name$="-recorded"]');
        list.append(event);
        total.value = index + 1;
        recorded.checked = true;
        recorded.focus();
    });
})();
