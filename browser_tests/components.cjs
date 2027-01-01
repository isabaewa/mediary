/** Реальные пользовательские действия. Адрес и сессия поступают только от тестового сервера. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');

const config = process.env;
const root = config.MEDIARY_TEST_URL;
const medicationPath = `/medications/${config.MEDIARY_TEST_MEDICATION}/edit/`;
const entryPath = `/diary/${config.MEDIARY_TEST_ENTRY}/edit/`;

async function waitForProgress(page, value) {
    await page.waitForFunction(expected => {
        return document.getElementById('day-progress-bar').value === expected;
    }, value);
}

const scenarios = {
    async bowelControls(page) {
        await page.goto(root + '/');
        const calendar = page.locator('.dashboard-calendar-card .calendar-grid');
        const diary = page.locator('.dashboard-diary');
        const calendarBounds = await calendar.boundingBox();
        const diaryBounds = await diary.boundingBox();
        assert.ok(diaryBounds.y - (calendarBounds.y + calendarBounds.height) >= 16);
        for (const width of [320, 390, 768, 960, 1024, 1280]) {
            await page.setViewportSize({width, height: 900});
            const nav = page.locator('.primary-nav');
            const links = await nav.getByRole('link').evaluateAll(items => items.map(link => link.getBoundingClientRect().top));
            assert.equal(new Set(links).size, 1, `Navigation wrapped at ${width}px`);
            assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `Overflow at ${width}px`);
        }

        await page.setViewportSize({width: 390, height: 844});
        const editUrl = root + '/diary/' + config.MEDIARY_TEST_ENTRY + '/edit/';
        await page.goto(editUrl);
        const section = page.locator('[data-bowel-events]');
        const cards = section.locator('[data-bowel-card]:visible');
        const add = section.getByRole('button', {name: 'Добавить событие', exact: true});
        const absent = section.getByRole('switch', {name: 'Стула не было'});
        const toggle = section.getByText('Стула не было', {exact: true});
        const save = () => Promise.all([
            page.waitForURL(root + '/'),
            page.getByRole('button', {name: 'Сохранить запись', exact: true}).click(),
        ]);

        assert.equal(await cards.count(), 0);
        await toggle.click();
        assert.equal(await absent.isChecked(), true);
        assert.equal(await add.isVisible(), false);
        await toggle.click();
        await add.click();
        await cards.first().getByText('Гладкая мягкая колбаска', {exact: true}).click();
        await add.click();
        await cards.last().getByText('Бугристая колбаска', {exact: true}).click();
        assert.equal(await cards.count(), 2);
        assert.equal(await cards.first().getByRole('radio', {name: 'Гладкая мягкая колбаска'}).isChecked(), true);
        await save();

        await page.goto(editUrl);
        assert.equal(await cards.count(), 2);
        assert.equal(await cards.last().getByRole('radio', {name: 'Бугристая колбаска'}).isChecked(), true);
        await cards.first().getByRole('button', {name: 'Удалить событие'}).click();
        await section.getByRole('button', {name: 'Вернуть событие'}).click();
        assert.equal(await cards.count(), 2);
        await toggle.click();
        assert.equal(await absent.isChecked(), false);
        assert.equal(await section.locator('[data-bowel-conflict]').isVisible(), true);
        while (await cards.count()) {
            await cards.first().getByRole('button', {name: 'Удалить событие'}).click();
        }
        await toggle.click();
        assert.equal(await absent.isChecked(), true);
        assert.equal(await add.isVisible(), false);
        await save();
    },

    async savedFilters(page) {
        await page.goto(root + '/medications/');
        const form = page.locator('form[role="search"]');
        await form.locator('summary').click();
        await form.locator('[name="scope"]').selectOption('active');
        await form.locator('[name="sort"]').selectOption('name_desc');
        await Promise.all([page.waitForEvent('load'), form.getByRole('button', {name:'Применить', exact:true}).click()]);
        await page.locator('.primary-nav').getByRole('link', {name:'Дневник', exact:true}).click();
        await page.locator('.primary-nav').getByRole('link', {name:'Препараты', exact:true}).click();
        assert.equal(await form.locator('[name="scope"]').inputValue(), 'active');
        assert.equal(await form.locator('[name="sort"]').inputValue(), 'name_desc');
        await form.locator('summary').click();
        await Promise.all([page.waitForEvent('load'), form.getByRole('link', {name:'Сбросить', exact:true}).click()]);
        await page.goto(root + '/diary/');
        await page.goto(root + '/medications/');
        assert.equal(await form.locator('[name="scope"]').inputValue(), 'all');
        assert.equal(await form.locator('[name="sort"]').inputValue(), 'status_first');
    },

    async historyList(page) {
        await page.goto(root + '/history/');
        await page.evaluate(() => { window.historyDocument = true; });
        const form = page.locator('form[role="search"]');
        async function update(action) {
            const [response] = await Promise.all([
                page.waitForResponse(r => r.request().headers()['x-history-fragment'] === '1'), action(),
            ]);
            assert.equal(response.request().resourceType(), 'fetch');
            await page.locator('#history-list[aria-busy]').waitFor({state:'detached'});
            assert.equal(await page.evaluate(() => window.historyDocument), true);
        }
        await form.locator('[name="q"]').fill('ПРОВЕРКА');
        await form.locator('[name="date_from"]').fill(config.MEDIARY_TEST_DATE_FROM);
        await form.locator('[name="date_to"]').fill(config.MEDIARY_TEST_DATE_TO);
        await update(() => form.getByRole('button', {name:'Применить', exact:true}).click());
        assert.equal(await page.locator('.history-record').count(), 20);
        if (config.MEDIARY_TEST_SCREENSHOTS) {
            fs.mkdirSync(config.MEDIARY_TEST_SCREENSHOTS, {recursive:true});
            await page.screenshot({path:path.join(config.MEDIARY_TEST_SCREENSHOTS, `history-filtered-${config.MEDIARY_TEST_WIDTH}.png`),fullPage:true});
        }
        await update(() => page.locator('a[rel="next"]').click());
        assert.equal(await page.locator('.history-record').count(), 5);
        assert.equal(new URL(page.url()).searchParams.get('date_from'), config.MEDIARY_TEST_DATE_FROM);
        await update(() => page.goBack());
        assert.equal(await page.locator('.history-record').count(), 20);
        await update(() => page.locator('.history-tabs').getByRole('link', {name:'Дневник самочувствия',exact:true}).click());
        assert.equal(await page.locator('.history-record').count(), 20);
        assert.equal(new URL(page.url()).searchParams.get('kind'), 'entries');
        assert.equal(new URL(page.url()).searchParams.has('page'), false);
        await form.locator('[name="date_to"]').fill('2000-01-01');
        await update(() => form.getByRole('button', {name:'Применить',exact:true}).click());
        assert.equal(await page.getByRole('alert').count(), 1);
        assert.equal(await page.locator('.history-record').count(), 0);
        await update(() => form.getByRole('link', {name:'Сбросить',exact:true}).click());
        const before = await page.locator('.history-record').first().innerText();
        await page.route('**/history/?**', route => route.abort());
        await form.locator('[name="q"]').fill('Проверка');
        await form.getByRole('button', {name:'Применить',exact:true}).click();
        await page.getByText('Не удалось загрузить записи. Повторите действие.', {exact:true}).waitFor();
        assert.equal(await page.locator('.history-record').first().innerText(), before);
        await page.unroute('**/history/?**');
        await update(() => form.getByRole('button', {name:'Применить',exact:true}).click());
        assert.equal(await page.locator('#history-list-status').isVisible(), false);
        await page.setViewportSize({width: 320, height: 844});
        await page.locator('.history-download summary').click();
        assert.equal(await page.getByRole('button', {name: 'Скачать PDF', exact: true}).isVisible(), true);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    },

    async historyNative(page) {
        await page.goto(root + '/history/');
        const form = page.locator('form[role="search"]');
        await form.locator('[name="q"]').fill('Проверка');
        await form.locator('[name="date_to"]').fill(config.MEDIARY_TEST_DATE_TO);
        await Promise.all([page.waitForEvent('load'), form.getByRole('button', {name:'Применить',exact:true}).click()]);
        assert.equal(await page.locator('.history-record').count(), 20);
        await Promise.all([page.waitForEvent('load'), page.locator('a[rel="next"]').click()]);
        assert.equal(await page.locator('.history-record').count(), 5);
        await Promise.all([page.waitForEvent('load'), page.locator('.history-tabs').getByRole('link', {name:'Дневник самочувствия',exact:true}).click()]);
        assert.equal(new URL(page.url()).searchParams.get('kind'), 'entries');
        assert.equal(await page.locator('.history-record').count(), 20);
        const downloadMenu = page.locator('.history-download');
        const pdf = downloadMenu.getByRole('button', {name: 'Скачать PDF', exact: true});
        assert.equal(await pdf.isVisible(), false);
        await downloadMenu.locator('summary').click();
        assert.equal(await pdf.isVisible(), true);
        const reportForm = downloadMenu.locator('form');
        assert.equal(await reportForm.locator('[name="kind"]').inputValue(), 'entries');
        assert.equal(await reportForm.locator('[name="date_to"]').inputValue(), config.MEDIARY_TEST_DATE_TO);
        assert.equal(await reportForm.locator('[name="q"]').inputValue(), 'Проверка');
        assert.equal(await reportForm.getByRole('switch', {name: 'Вес', exact: true}).isChecked(), false);
    },

    async profile(page) {
        await page.goto(root + '/');
        const themeButton = page.locator('.theme-toggle');
        await themeButton.click();
        assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
        await page.reload();
        assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
        assert.equal(await themeButton.getAttribute('aria-pressed'), 'true');
        assert.equal(await page.locator('.navbar .account-profile-link').count(), 1);
        assert.equal(await page.locator('.main-content .account-profile-link').count(), 0);
        const profileMenu = page.locator('.account-menu > summary');
        await profileMenu.click();
        assert.equal(await page.getByRole('button', {name: 'Выйти', exact: true}).isVisible(), true);
        await Promise.all([
            page.waitForURL(root + '/accounts/profile/'),
            page.locator('.account-profile-link').click(),
        ]);
        assert.equal(await page.locator('#profile-medication-count').innerText(), '1');
        assert.equal(await page.locator('#profile-active-count').innerText(), '1');
        assert.equal(await page.locator('#profile-entry-count').innerText(), '1');
        assert.equal(await page.locator('#profile-taken-count').innerText(), '1');
        const form = page.locator('#profile-form');
        await form.locator('[name="first_name"]').fill('Анна');
        await form.locator('[name="last_name"]').fill('Тестовая');
        await form.locator('[name="email"]').fill('not-an-email');
        await Promise.all([page.waitForEvent('load'), form.locator('[type="submit"]').click()]);
        assert.equal(await page.locator('[role="alert"]').count(), 1);
        assert.equal(await page.locator('#profile-name').innerText(), 'Настройки аккаунта');
        await form.locator('[name="email"]').fill('profile@example.test');
        await form.locator('[name="username"]').fill('updated_browser_user');
        await Promise.all([page.waitForEvent('load'), form.locator('[type="submit"]').click()]);
        assert.equal(await page.locator('#profile-name').innerText(), 'Анна Тестовая');
        assert.equal(await form.locator('[name="username"]').inputValue(), 'updated_browser_user');
        await page.locator('.toast-msg').filter({hasText: 'Данные профиля сохранены'}).waitFor();
        await page.getByText('Ожидает подтверждения', {exact: false}).waitFor();
        assert.equal(await page.getByRole('button', {name: 'Отправить письмо'}).isVisible(), true);
        await Promise.all([
            page.waitForURL(root + '/accounts/password/change/'),
            page.getByRole('link', {name: 'Сменить пароль', exact: true}).click(),
        ]);
        await Promise.all([
            page.waitForURL(root + '/accounts/profile/'),
            page.getByRole('link', {name: '← Вернуться в личный кабинет'}).click(),
        ]);
        assert.equal(await form.locator('[name="email"]').inputValue(), 'profile@example.test');
        assert.equal(await page.locator('.navbar .account-profile-link').getAttribute('aria-current'), 'page');
        const originalViewport = page.viewportSize();
        for (const width of [1280, 960, 768, 390, 320]) {
            await page.setViewportSize({width, height: 900});
            assert.equal(await profileMenu.isVisible(), true);
            await profileMenu.click();
            const panel = await page.locator('.account-panel').boundingBox();
            assert.ok(panel && panel.x >= 0 && panel.x + panel.width <= width, JSON.stringify({width, panel}));
            await profileMenu.press('Escape');
            assert.equal(await page.locator('.account-panel').isVisible(), false);
            assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
        }
        await page.setViewportSize(originalViewport);
    },
    async emailConfirmation(page) {
        await page.goto(config.MEDIARY_TEST_CONFIRMATION_URL);
        assert.equal(new URL(page.url()).pathname, '/accounts/email/confirm/');
        await Promise.all([
            page.waitForURL(root + '/accounts/profile/'),
            page.getByRole('button', {name: 'Подтвердить адрес', exact: true}).click(),
        ]);
        const status = page.getByText('Адрес для восстановления · profile@example.test', {exact: true});
        await status.waitFor();
        assert.equal(await page.getByRole('button', {name: 'Отправить письмо'}).count(), 0);
    },
    async catalogSuggestion(page) {
        await page.goto(root + '/medications/add/');
        await page.locator('#id_name').fill('Проверочная');
        await page.getByRole('button', {name: 'Проверочная позиция · Таблетки · 25 мг'}).click();
        assert.equal(await page.locator('#id_name').inputValue(), 'Проверочная позиция');
        assert.equal(await page.locator('#id_release_form').inputValue(), 'Таблетки');
        assert.equal(await page.locator('#id_strength').inputValue(), '25 мг');
        assert.equal(await page.locator('#id_dosage').inputValue(), '');
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    },
    async medicationList(page) {
        await page.goto(root + '/medications/');
        const form = page.locator('form[role="search"]');
        await form.locator('[name="q"]').fill('запас');
        await form.locator('summary').click();
        await form.locator('[name="sort"]').selectOption('name_desc');
        await Promise.all([page.waitForEvent('load'), form.getByRole('button', {name: 'Применить', exact: true}).click()]);
        assert.equal(await page.locator('.medication-card').count(), 20);
        assert.equal(await page.locator('.medication-card h4').first().innerText(), 'Запас 24');
        assert.equal(new URL(page.url()).searchParams.get('q'), 'запас');
        await Promise.all([page.waitForEvent('load'), page.locator('a[rel="next"]').click()]);
        assert.equal(await page.locator('.medication-card').count(), 5);
        const params = new URL(page.url()).searchParams;
        assert.equal(params.get('page'), '2');
        assert.equal(params.get('q'), 'запас');
        assert.equal(params.get('sort'), 'name_desc');
        await form.locator('summary').click();
        await form.locator('[name="scope"]').selectOption('occasional');
        await Promise.all([page.waitForEvent('load'), form.getByRole('button', {name: 'Применить', exact: true}).click()]);
        assert.equal(new URL(page.url()).searchParams.get('scope'), 'occasional');
        assert.equal(new URL(page.url()).searchParams.has('page'), false);
        assert.equal(await page.locator('.medication-card').count(), 20);
        await form.locator('summary').click();
        await form.locator('[name="scope"]').selectOption('active');
        await Promise.all([page.waitForEvent('load'), form.getByRole('button', {name: 'Применить', exact: true}).click()]);
        assert.equal(await page.locator('.medication-card').count(), 0);
        assert.match(await page.locator('.list-empty').innerText(), /По заданным условиям/);
        await form.locator('summary').click();
        await Promise.all([page.waitForEvent('load'), form.getByText('Сбросить', {exact: true}).click()]);
        assert.equal(await form.locator('[name="q"]').inputValue(), '');
        assert.equal(await page.locator('.medication-card').count(), 20);
        assert.equal(await page.locator('.list-result-count').innerText(), 'Найдено: 26 из 26');
    },

    async stopCourses(page) {
        let nativeDialog = false;
        page.on('dialog', async dialog => {
            nativeDialog = true;
            await dialog.dismiss();
        });
        async function snapshot(stage) {
            if (!config.MEDIARY_TEST_SCREENSHOTS) return;
            fs.mkdirSync(config.MEDIARY_TEST_SCREENSHOTS, {recursive: true});
            await page.screenshot({
                path: path.join(config.MEDIARY_TEST_SCREENSHOTS, `courses-${stage}-${config.MEDIARY_TEST_WIDTH}.png`),
                fullPage: true,
            });
        }

        await page.goto(root + '/medications/');
        const opener = page.getByRole('button', {name: 'Завершить курс', exact: true});
        assert.deepEqual(await page.locator('.medication-group-title').allTextContents(), [
            'Активные курсы', 'Будущие курсы', 'Без курса', 'Завершённые курсы',
        ]);
        assert.equal(await page.locator('.medication-group').first().locator('.medication-card').count(), 2);
        const finished = page.locator('.medication-group').last();
        await finished.locator('summary').click();
        await finished.locator('.medication-card').first().waitFor({state: 'hidden'});
        await page.waitForFunction(() => Object.values(localStorage).includes('closed'));
        await page.reload();
        assert.equal(await finished.locator('.medication-card').first().isVisible(), false);
        await finished.locator('summary').click();
        await finished.locator('.medication-card').first().waitFor({state: 'visible'});
        const boxes = page.locator('[name="medications"]');
        assert.equal(await boxes.count(), 2);
        assert.equal(await boxes.first().isVisible(), false);
        assert.equal(await boxes.first().isDisabled(), true);
        assert.equal(await page.locator('#course-bulk-actions').isVisible(), false);
        await snapshot('idle');

        const activeGroup = page.locator('.medication-group').first();
        const position = () => activeGroup.evaluate(group => ({
            header: group.querySelector('summary').getBoundingClientRect().top,
            card: group.querySelector('.medication-card').getBoundingClientRect().top,
            nextGroup: group.nextElementSibling.getBoundingClientRect().top,
            scroll: window.scrollY,
        }));
        const viewport = page.viewportSize();
        await page.setViewportSize({width: 320, height: viewport.height});
        await opener.scrollIntoViewIfNeeded();
        const compactPosition = await position();
        await opener.click();
        assert.deepEqual(await position(), compactPosition);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        await page.getByRole('button', {name: 'Отмена', exact: true}).click();
        assert.deepEqual(await position(), compactPosition);
        await page.setViewportSize(viewport);
        await opener.scrollIntoViewIfNeeded();
        const desktopPosition = await position();
        await opener.click();
        assert.deepEqual(await position(), desktopPosition);
        const selectAll = page.getByRole('checkbox', {name: 'Выбрать все активные курсы на странице'});
        assert.equal(await selectAll.isChecked(), false);
        assert.equal(await selectAll.evaluate(input => input.indeterminate), false);
        assert.equal(await selectAll.locator('xpath=ancestor::section').locator('.medication-group-title').innerText(), 'Активные курсы');
        assert.equal(await page.locator('#course-selection-count').innerText(), 'Выбрано: 0');
        assert.equal(await page.locator('#review-courses').isDisabled(), true);
        assert.equal(await page.locator('.medication-card.is-unavailable').count(), 3);
        assert.equal(await page.locator('.medication-card.is-unavailable').first().evaluate(card => card.inert), true);
        await boxes.first().check();
        assert.equal(await page.getByRole('button', {name: 'Завершить (1)', exact: true}).isEnabled(), true);
        assert.equal(await selectAll.isChecked(), false);
        assert.equal(await selectAll.evaluate(input => input.indeterminate), true);
        await selectAll.check();
        assert.equal(await selectAll.evaluate(input => input.indeterminate), false);
        await selectAll.uncheck();
        assert.equal(await page.locator('[name="medications"]:checked').count(), 0);
        assert.equal(await page.locator('#review-courses').isDisabled(), true);
        await selectAll.check();
        assert.equal(await page.locator('[name="medications"]:checked').count(), 2);
        await snapshot('selection');

        await page.getByRole('button', {name: 'Отмена', exact: true}).click();
        assert.equal(await boxes.first().isVisible(), false);
        assert.equal(await page.locator('[name="medications"]:checked').count(), 0);
        assert.equal(await page.locator('.medication-card.is-unavailable').count(), 0);
        await opener.click();
        await selectAll.check();
        const reviewCourses = page.getByRole('button', {name: 'Завершить (2)', exact: true});
        await reviewCourses.scrollIntoViewIfNeeded();
        const beforeConfirmation = await position();
        await reviewCourses.click();
        assert.equal(await page.locator('#course-confirmation').isVisible(), true);
        assert.match(await page.locator('#course-confirmation').innerText(), /История приёмов сохранится/);
        assert.deepEqual(await position(), beforeConfirmation);
        await snapshot('confirmation');
        await page.keyboard.press('Escape');
        assert.equal(await page.locator('#course-confirmation').isVisible(), false);
        assert.equal(await page.locator('[name="medications"]:checked').count(), 2);
        await page.getByRole('button', {name: 'Завершить (2)', exact: true}).click();
        await page.getByRole('button', {name: 'Назад', exact: true}).click();
        await page.getByRole('button', {name: 'Завершить (2)', exact: true}).click();
        await Promise.all([
            page.waitForEvent('load'),
            page.locator('#stop-courses-submit').click(),
        ]);
        assert.equal(nativeDialog, false);
        await page.goto(root + '/medications/?scope=active');
        assert.equal(await page.locator('.medication-card').count(), 0);
        await page.goto(root + '/medications/?scope=finished');
        assert.equal(await page.locator('.medication-card').count(), 3);
        assert.equal(await page.locator('[name="medications"]').count(), 0);
        assert.match(await page.locator('.medication-grid').innerText(), /Курс завершён досрочно/);
        await page.goto(root + '/');
        assert.equal(await page.locator('.intake-toggle').count(), 0);
    },

    async singleCourseSelection(page) {
        await page.goto(root + '/medications/');
        await page.getByRole('button', {name: 'Завершить курс', exact: true}).click();
        assert.equal(await page.locator('[name="medications"]').count(), 1);
        assert.equal(await page.locator('#select-courses').isVisible(), false);
        await page.locator('[name="medications"]').check();
        assert.equal(await page.locator('#course-selection-count').innerText(), 'Выбрано: 1');
        await page.getByRole('button', {name: 'Отмена', exact: true}).click();
        assert.equal(await page.locator('#select-courses').isVisible(), false);

        // Алфавитный список использует тот же чекбокс без заголовков групп.
        await page.goto(root + '/medications/?sort=name_asc');
        await page.getByRole('button', {name: 'Завершить курс', exact: true}).click();
        assert.equal(await page.locator('#select-courses').isVisible(), false);
        await page.keyboard.press('Escape');
        assert.equal(await page.locator('.is-selecting').count(), 0);
    },

    async diaryList(page) {
        await page.goto(root + '/diary/');
        const form = page.locator('form[role="search"]');
        await page.evaluate(() => { window.diaryDocument = true; });

        async function updateList(action) {
            const [response] = await Promise.all([
                page.waitForResponse(response => response.ok()
                    && response.request().headers()['x-diary-fragment'] === '1'),
                action(),
            ]);
            assert.equal(response.request().resourceType(), 'fetch');
            await page.locator('#diary-list[aria-busy]').waitFor({state: 'detached'});
            assert.equal(await page.evaluate(() => window.diaryDocument), true);
        }
        await form.locator('[name="q"]').fill('ГОЛОВНАЯ');
        await form.locator('summary').click();
        await form.locator('[name="sort"]').selectOption('date_asc');
        await updateList(() => form.getByRole('button', {name: 'Применить', exact: true}).click());
        await updateList(() => page.locator('a[rel="next"]').click());
        assert.equal(new URL(page.url()).searchParams.get('q'), 'ГОЛОВНАЯ');
        assert.equal(await page.locator('tbody tr').count(), 5);
        await form.locator('summary').click();
        await form.locator('[name="date_from"]').fill(config.MEDIARY_TEST_DATE_FROM);
        await form.locator('[name="date_to"]').fill(config.MEDIARY_TEST_DATE_TO);
        await form.locator('[name="condition"]').selectOption('Нормальное');
        await form.locator('[name="mood"]').selectOption('Хорошее');
        await form.locator('[name="pain_min"]').fill('3');
        await form.locator('[name="pain_max"]').fill('7');
        await form.locator('[name="sort"]').selectOption('pain_desc');
        await updateList(() => form.getByRole('button', {name: 'Применить', exact: true}).click());
        assert.equal(new URL(page.url()).searchParams.has('page'), false);
        assert.equal(await page.locator('tbody tr').count(), 11);
        assert.match(await page.locator('tbody tr').first().innerText(), /7 \/ 10/);
        assert.equal(await form.locator('[name="pain_min"]').inputValue(), '3');
        await form.locator('summary').click();
        await form.locator('[name="pain_min"]').fill('8');
        await form.locator('[name="pain_max"]').fill('3');
        await updateList(() => form.getByRole('button', {name: 'Применить', exact: true}).click());
        assert.equal(await page.locator('[role="alert"]').count(), 1);
        assert.match(await form.locator('.errorlist').innerText(), /Верхняя граница/);
        await updateList(() => form.getByText('Сбросить', {exact: true}).click());
        assert.equal(await form.locator('[name="q"]').inputValue(), '');
        assert.equal(await form.locator('[name="sort"]').inputValue(), 'date_desc');
        assert.equal(await page.locator('tbody tr').count(), 20);
        assert.equal(await page.locator('.list-result-count').innerText(), 'Найдено: 26 из 26');
        await updateList(() => page.goBack());
        assert.match(await form.locator('.errorlist').innerText(), /Верхняя граница/);
        await updateList(() => page.goForward());
        assert.equal(await page.locator('.list-result-count').innerText(), 'Найдено: 26 из 26');
    },
    async medication(page) {
        await page.goto(root + '/medications/add/');
        assert.equal(await page.locator('#id_end_date').inputValue(), '');
await page.locator('#id_name').fill('Незаполненная форма');
        await Promise.all([page.waitForEvent('load'), page.locator('#mainForm [type="submit"]').click()]);
        assert.equal(await page.locator('#mainForm [type="submit"]').isDisabled(), false);
        await page.locator('#mainForm .form-cancel').click();
        assert.equal(await page.locator('#unsaved-dialog').isVisible(), true);
        await Promise.all([page.waitForURL(root + '/medications/'), page.locator('#unsaved-leave').click()]);
        await page.goto(root + '/medications/add/');
        const initialStart = await page.locator('#id_start_date').inputValue();
        await page.locator('#id_start_date').fill('2026-11-01');
        await page.locator('#id_end_date').fill('2026-11-07');
        assert.equal(await page.locator('#course-duration').innerText(), 'Курс: 7 дней');
        await page.locator('#mainForm .form-cancel').click();
        assert.equal(await page.locator('#unsaved-dialog').isVisible(), true);
        await page.locator('#unsaved-stay').click();
        assert.equal(await page.locator('#id_end_date').inputValue(), '2026-11-07');
        const unloadDialog = page.waitForEvent('dialog');
        await page.evaluate(() => { setTimeout(() => location.reload(), 0); });
        const warning = await unloadDialog;
        assert.equal(warning.type(), 'beforeunload');
        await warning.dismiss();
        await page.locator('[name="intake_mode"][value="occasional"]').check();
        assert.equal(await page.locator('#course-duration').isVisible(), false);
        await page.locator('[name="intake_mode"][value="regular"]').check();
        await page.locator('#id_start_date').fill(initialStart);
        await page.locator('#id_end_date').fill('');
        assert.equal(await page.locator('#course-duration').isVisible(), false);
        // Возврат исходных значений снимает предупреждение.
        await Promise.all([page.waitForURL(root + '/medications/'), page.locator('#mainForm .form-cancel').click()]);
        await page.goto(root + '/medications/add/');
        await page.locator('#id_name').fill('Несохранённый препарат');
        await page.locator('.primary-nav').getByRole('link', {name:'Дневник',exact:true}).click();
        assert.equal(await page.locator('#unsaved-dialog').isVisible(), true);
        await Promise.all([page.waitForURL(root + '/diary/'), page.locator('#unsaved-leave').click()]);
        await page.goto(root + '/medications/add/');
        await page.locator('#schedule-details summary').click();
        assert.equal(await page.locator('#id_dose_time_1').inputValue(), '');
        await page.goto(root + medicationPath);
        assert.equal(await page.locator('.dose-slot:visible').count(), 2);
        await page.locator('.dose-step[data-step="1"]').click();
        assert.equal(await page.locator('.dose-slot:visible').count(), 3);
        const notes = page.locator('details').filter({has:page.locator('#id_frequency')});
        await notes.locator('summary').click();
        await page.locator('#id_frequency').fill('После еды');
        const start = await page.locator('#id_start_date').inputValue();
        const end = await page.locator('#id_end_date').inputValue();
        await page.locator('[name="intake_mode"][value="occasional"]').check();
        assert.equal(await page.locator('#id_start_date').isVisible(), false);
        assert.equal(await page.locator('#id_end_date').isDisabled(), true);
        await page.locator('[name="intake_mode"][value="regular"]').check();
        assert.equal(await page.locator('#id_start_date').inputValue(), start);
        assert.equal(await page.locator('#id_end_date').inputValue(), end);
        await page.locator('[name="intake_mode"][value="occasional"]').check();
        assert.equal(await page.locator('#schedule-details').isVisible(), false);
        assert.equal(await page.locator('#id_daily_doses').isDisabled(), true);
        assert.equal(await page.locator('#id_frequency').isVisible(), true);
        assert.equal(await page.locator('#id_frequency').inputValue(), 'После еды');
        let saveState;
        let posts = 0;
        await page.exposeFunction('captureSavingState', state => { saveState = state; });
        page.on('request', request => {
            if (request.method() === 'POST' && new URL(request.url()).pathname === medicationPath) posts++;
        });
        await page.locator('#mainForm').evaluate(form => {
            form.addEventListener('submit', event => {
                if (event.defaultPrevented) return;
                const button = form.querySelector('[type="submit"]');
                window.captureSavingState({disabled:button.disabled, label:button.textContent});
                // Повторная попытка отправки до окончания первого POST отклоняется.
                form.requestSubmit();
            });
        });
        await Promise.all([
            page.waitForURL(root + '/medications/'),
            page.locator('#mainForm [type="submit"]').click(),
        ]);
        assert.deepEqual(saveState, {disabled:true, label:'Сохраняем…'});
        assert.equal(posts, 1);
    },

    async health(page) {
        await page.goto(root + entryPath);
        assert.equal(await page.locator('#pain_num').innerText(), '3');
        assert.equal(await page.locator('.pain-block[data-val="3"]').getAttribute('aria-pressed'), 'true');
        await page.locator('.mood-btn[data-val="Отличное"]').click();
        await page.locator('#id_condition').evaluate(element => {
            element.value = 'Отличное';
            element.dispatchEvent(new Event('change', {bubbles: true}));
        });
        assert.equal(await page.locator('.cond-btn[aria-pressed="true"]').count(), 1);
        assert.equal(await page.locator('.cond-btn[data-val="Отличное"]').getAttribute('aria-pressed'), 'true');
        await page.locator('[name="has_pain"][value="no"]').check();
        assert.equal(await page.locator('#pain_num').innerText(), '0');
        assert.equal(await page.locator('.pain-block[aria-pressed="true"]').count(), 0);
        await Promise.all([
            page.waitForURL(root + '/'),
            page.locator('#mainForm [type="submit"]').click(),
        ]);
    },

    async toggle(page) {
        await page.goto(root + '/');
        const url = page.url();
        const button = page.locator('.pill-button').last();
        await button.click();
        await waitForProgress(page, 2);
        assert.equal(page.url(), url);
        assert.equal(await page.locator('#day-progress-text').innerText(), 'Принято 2 из 2');
        await button.click();
        await waitForProgress(page, 1);
        assert.equal(page.url(), url);
        assert.equal(await button.getAttribute('aria-pressed'), 'false');
    },

    async retry(page) {
        await page.goto(root + '/');
        const pattern = '**/intake/*/toggle/';
        await page.route(pattern, route => route.abort());
        const button = page.locator('.pill-button').last();
        await button.click();
        await page.locator('.intake-error').waitFor();
        assert.equal(await button.isDisabled(), false);
        assert.equal(await button.getAttribute('aria-pressed'), 'false');
        assert.equal(await page.locator('progress').getAttribute('value'), '1');
        await page.unroute(pattern);
        await button.click();
        await waitForProgress(page, 2);
    },

    async quick(page) {
        await page.goto(root + '/');
        await page.locator('.quick-open').click();
        await page.locator('[name="reason"]').fill('Несохранённая причина');
        await page.keyboard.press('Escape');
        assert.equal(await page.locator('#unsaved-dialog').isVisible(), true);
        await page.locator('#unsaved-stay').click();
        assert.equal(await page.locator('[name="reason"]').inputValue(), 'Несохранённая причина');
        await page.locator('.quick-close').click();
        await page.locator('#unsaved-leave').click();
        assert.equal(await page.locator('#quick-dialog').isVisible(), false);
        await page.locator('.quick-open').click();
        assert.equal(await page.locator('[name="reason"]').inputValue(), '');
        const value = await page.locator('[name="taken_at"]').inputValue();
        // Границы рассчитаны сервером Django; браузер намеренно использует другой пояс.
        assert.ok(value >= config.MEDIARY_TEST_TIME_MIN && value <= config.MEDIARY_TEST_TIME_MAX);
        await page.locator('#quick-new').click();
        await page.locator('[name="name"]').fill('New browser test medication');
        await page.locator('[name="dosage"]').fill('Test dosage');
        await page.locator('[name="reason"]').fill('Synthetic reason');
        await Promise.all([
            page.waitForEvent('load'),
            page.locator('#quick-form [type="submit"]').click(),
        ]);
        assert.equal(await page.locator('#day-progress-text').innerText(), 'Принято 1 из 2');
        assert.equal(await page.locator('.extra-intakes').getByText('New browser test medication', {exact: true}).count(), 1);
    },

    async management(page) {
        await page.goto(root + '/');
        await page.locator('.account-menu summary').click();
        await page.locator('.account-panel').getByRole('link', {name: 'Управление сайтом'}).click();
        await page.waitForURL(root + '/manage/');
        assert.equal(await page.locator('.management-card').count(), 5);
        assert.equal(await page.locator('a[href^="/admin/"]').count(), 0);
        async function shot(name) {
            if (!config.MEDIARY_TEST_SCREENSHOTS) return;
            fs.mkdirSync(config.MEDIARY_TEST_SCREENSHOTS, {recursive:true});
            await page.screenshot({
                path:path.join(config.MEDIARY_TEST_SCREENSHOTS, name + '-' + config.MEDIARY_TEST_WIDTH + '.png'),
                fullPage:true,
            });
        }
        await shot('management-overview');
        await page.locator('.management-nav').getByRole('link', {name:'Пользователи',exact:true}).click();
        await page.getByRole('link', {name:'Добавить пользователя',exact:true}).click();
        await page.locator('[name="username"]').fill('managed_browser_user');
        await page.locator('[name="password1"]').fill('New-Strong-Pass-728!');
        await page.locator('[name="password2"]').fill('New-Strong-Pass-728!');
        await page.locator('[name="first_name"]').fill('Тестовый пользователь');
        await page.locator('[name="is_active"]').check();
        await page.locator('#mainForm [type="submit"]').click();
        await page.waitForURL(root + '/manage/users/');
        await page.locator('#management-search').fill('managed_browser_user');
        await Promise.all([
            page.waitForURL(url => url.searchParams.get('q') === 'managed_browser_user'),
            page.getByRole('button', {name:'Найти',exact:true}).click(),
        ]);
        await page.locator('.management-table tbody tr').first().waitFor();
        assert.equal(await page.locator('.management-table tbody tr').count(), 1);
        await shot('management-users');
        await page.getByRole('link', {name:'Изменить managed_browser_user',exact:true}).click();
        await page.locator('[name="first_name"]').fill('Изменённый пользователь');
        await page.locator('#mainForm [type="submit"]').click();
        await page.waitForURL(root + '/manage/users/');
        await page.locator('#management-search').fill('managed_browser_user');
        await Promise.all([
            page.waitForURL(url => url.searchParams.get('q') === 'managed_browser_user'),
            page.getByRole('button', {name:'Найти',exact:true}).click(),
        ]);
        assert.ok((await page.locator('tbody').innerText()).includes('Изменённый пользователь'));
        await page.getByRole('link', {name:'Удалить managed_browser_user',exact:true}).click();
        assert.ok((await page.locator('.management-form').innerText()).includes('связанные данные'));
        await page.getByRole('button', {name:'Удалить',exact:true}).click();
        await page.waitForURL(root + '/manage/users/');

        await page.goto(root + '/manage/medications/' + config.MEDIARY_TEST_MEDICATION + '/edit/');
        assert.equal(await page.locator('[name="owner"]').isDisabled(), true);
        await page.locator('[name="name"]').fill('Курс после редактирования');
        await shot('management-medication-form');
        await page.locator('#mainForm [type="submit"]').click();
        await page.waitForURL(root + '/manage/medications/');
        assert.ok((await page.locator('tbody').innerText()).includes('Курс после редактирования'));

        await page.goto(root + '/manage/entries/' + config.MEDIARY_TEST_ENTRY + '/edit/');
        await page.locator('details').filter({has:page.locator('[name="note"]')}).evaluateAll(nodes => nodes.forEach(node => node.open = true));
        await page.locator('[name="note"]').fill('Исправлено администратором');
        await page.locator('#mainForm [type="submit"]').click();
        await page.waitForURL(root + '/manage/entries/');

        await page.goto(root + '/manage/intakes/');
        await page.locator('.management-row-actions a').first().click();
        await page.locator('[name="reason"]').fill('Административная проверка');
        await page.locator('#mainForm [type="submit"]').click();
        await page.waitForURL(root + '/manage/intakes/');
        assert.ok((await page.locator('tbody').innerText()).includes('Курс после редактирования'));
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
        await shot('management-intakes');

        await page.goto(root + '/manage/');
        await page.locator('.theme-toggle').click();
        await shot('management-dark');
    },

    async languages(page) {
        await page.goto(root + '/');
        assert.equal(await page.locator('html').getAttribute('lang'), 'ru');
        await page.locator('.language-switch select').selectOption('en');
        await page.waitForFunction(() => document.documentElement.lang === 'en');
        assert.equal(await page.locator('.primary-nav').getByRole('link', {name:'Home',exact:true}).count(), 1);
        assert.ok((await page.locator('#day-progress-text').innerText()).includes('Taken'));
        await page.reload();
        assert.equal(await page.locator('.language-switch select').inputValue(), 'en');
        if (config.MEDIARY_TEST_SCREENSHOTS) {
            fs.mkdirSync(config.MEDIARY_TEST_SCREENSHOTS, {recursive:true});
            await page.screenshot({path:path.join(config.MEDIARY_TEST_SCREENSHOTS, 'english-home-' + config.MEDIARY_TEST_WIDTH + '.png'),fullPage:true});
        }
        await page.goto(root + medicationPath);
        assert.ok((await page.locator('#course-duration').innerText()).includes('day'));
        await page.locator('[name="name"]').fill('English test medication');
        await page.locator('.language-switch select').selectOption('ru');
        await page.locator('#unsaved-dialog').waitFor({state:'visible'});
        assert.ok((await page.locator('#unsaved-dialog').innerText()).includes('unsaved changes'));
        await page.locator('#unsaved-stay').click();
        assert.equal(await page.locator('[name="name"]').inputValue(), 'English test medication');
        assert.equal(await page.locator('.language-switch select').inputValue(), 'en');
        await page.locator('#mainForm [type="submit"]').click();
        await page.waitForURL(root + '/medications/');
        assert.ok((await page.locator('body').innerText()).includes('Medication updated.'));
        await page.goto(root + entryPath);
        await page.locator('.mood-btn[data-val="Хорошее"]').click();
        await page.locator('[name="note"]').fill('English note');
        await page.locator('#mainForm [type="submit"]').click();
        await page.waitForURL(root + '/');
        await page.goto(root + '/history/');
        await page.locator('.history-filters [name="q"]').fill('English test');
        await Promise.all([
            page.waitForResponse(r => r.request().headers()['x-history-fragment'] === '1'),
            page.getByRole('button',{name:'Apply',exact:true}).click(),
        ]);
        await page.locator('#history-list[aria-busy]').waitFor({state:'detached'});
        const downloadMenu = page.locator('.history-download');
        const downloadButton = downloadMenu.getByText('Download report', {exact: true});
        const pdfOption = downloadMenu.getByRole('button', {name: 'Download PDF', exact: true});
        const excelOption = downloadMenu.getByRole('button', {name: 'Download Excel', exact: true});
        assert.equal(await page.getByText('Report options', {exact: true}).count(), 0);
        assert.equal(await pdfOption.isVisible(), false);
        await downloadButton.click();
        await excelOption.press('Escape');
        assert.equal(await pdfOption.isVisible(), false);
        assert.equal(await downloadButton.evaluate(button => button === document.activeElement), true);
        await downloadButton.click();
        const [download] = await Promise.all([
            page.waitForEvent('download'),
            pdfOption.click(),
        ]);
        assert.ok(download.suggestedFilename().endsWith(' - dose records.pdf'));
        await downloadMenu.getByLabel('Included data', {exact: true}).selectOption('both');
        await downloadMenu.getByRole('switch', {name: 'Weight', exact: true}).check();
        const [excel] = await Promise.all([
            page.waitForEvent('download'),
            excelOption.click(),
        ]);
        assert.ok(excel.suggestedFilename().endsWith(' - dose records and wellbeing.xlsx'));
        const excelFilters = new URL(excel.url()).searchParams;
        assert.equal(excelFilters.get('kind'), 'both');
        assert.deepEqual(excelFilters.getAll('include_weight'), ['false', 'true']);
        assert.deepEqual(excelFilters.getAll('include_height'), ['false']);
        for (const file of [download, excel]) {
            assert.equal(new URL(file.url()).searchParams.get('q'), 'English test');
            assert.equal(await file.failure(), null);
        }
        await page.getByRole('link', {name: 'Report history', exact: true}).click();
        const excelReport = page.locator('.history-record').filter({
            has: page.getByText('Excel', {exact: true}),
        });
        const [repeat] = await Promise.all([
            page.waitForEvent('download'),
            excelReport.getByRole('link', {name: 'Download again', exact: true}).click(),
        ]);
        assert.deepEqual(fs.readFileSync(await repeat.path()), fs.readFileSync(await excel.path()));
        await page.goto(root + '/manage/');
        assert.equal(await page.getByRole('heading', {name:'Site management',exact:true}).count(), 1);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
        if (config.MEDIARY_TEST_SCREENSHOTS) {
            await page.screenshot({path:path.join(config.MEDIARY_TEST_SCREENSHOTS, 'english-management-' + config.MEDIARY_TEST_WIDTH + '.png'),fullPage:true});
        }
        await page.locator('.language-switch select').selectOption('ru');
        await page.waitForFunction(() => document.documentElement.lang === 'ru');
        assert.equal(await page.getByRole('heading',{name:'Управление сайтом',exact:true}).count(), 1);
    },

    async languageNative(page) {
        await page.goto(root + '/');
        await page.locator('.language-switch select').selectOption('en');
        assert.equal(await page.locator('html').getAttribute('lang'), 'ru');
        await page.locator('.language-switch button').click();
        await page.waitForFunction(() => document.documentElement.lang === 'en');
        assert.equal(await page.locator('.primary-nav').getByRole('link',{name:'Home',exact:true}).count(), 1);
    },

    async native(page) {
        await page.goto(root + entryPath);
        assert.equal(await page.locator('#id_mood').isVisible(), true);
        await page.locator('#id_mood').selectOption('Плохое');
        await page.locator('[name="has_pain"][value="yes"]').check();
        await page.locator('#id_pain_intensity').fill('6');
        await Promise.all([
            page.waitForURL(root + '/'),
            page.locator('#mainForm [type="submit"]').click(),
        ]);
    },
};

async function main() {
    const scenario = process.argv[2];
    assert.ok(root && scenarios[scenario], 'Запускайте сценарии через manage.py test browser_tests.');
    const channel = config.MEDIARY_BROWSER_CHANNEL;
    const browser = await chromium.launch({
        headless: true,
        channel: channel && channel !== 'chromium' ? channel : undefined,
    });
    try {
        const context = await browser.newContext({
            viewport: {width: Number(config.MEDIARY_TEST_WIDTH), height: Number(config.MEDIARY_TEST_HEIGHT)},
            reducedMotion: 'reduce', timezoneId: 'America/New_York',
            javaScriptEnabled: !['native', 'historyNative', 'languageNative'].includes(scenario),
        });
        await context.addCookies([{
            name: config.MEDIARY_TEST_COOKIE_NAME,
            value: config.MEDIARY_TEST_SESSION,
            url: root,
        }]);
        const page = await context.newPage();
        const errors = [];
        page.on('pageerror', error => errors.push(String(error)));
        await scenarios[scenario](page);
        assert.deepEqual(errors, []);
        // Необязательные снимки содержат только данные временной тестовой базы.
        if (config.MEDIARY_TEST_SCREENSHOTS) {
            fs.mkdirSync(config.MEDIARY_TEST_SCREENSHOTS, {recursive: true});
            await page.screenshot({
                path: path.join(config.MEDIARY_TEST_SCREENSHOTS, `${scenario}-${config.MEDIARY_TEST_WIDTH}.png`),
                fullPage: true,
            });
        }
        await context.close();
    } finally {
        await browser.close();
    }
}

main().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
