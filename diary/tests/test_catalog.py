from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client
from django.urls import reverse

from diary.models import CatalogMedication

from .base import OwnedTestCase


class CatalogTests(OwnedTestCase):
    info = {
        'name': 'Тестовая позиция',
        'release_form': 'Таблетки',
        'strength': '25 мг',
        'source_url': 'https://example.test/example-leaflet',
    }

    def test_catalog_entries_copy_reference_fields_and_stay_independent(self):
        item = CatalogMedication.objects.create(
            **self.info, status=CatalogMedication.Status.PUBLISHED
        )
        pending = CatalogMedication.objects.create(**{**self.info, 'name': 'Тестовая закрытая'})
        list_url = reverse('catalog_list')
        response = self.client.get(list_url, {'q': 'ТЕСТОВАЯ'}, HTTP_ACCEPT='application/json')
        self.assertEqual(
            response.json()['results'],
            [{'name': item.name, 'release_form': item.release_form, 'strength': item.strength}],
        )
        create = reverse('medication_create')
        form = self.client.get(create, {'catalog': item.pk}).context['form']
        self.assertEqual(form['name'].value(), item.name)
        self.assertEqual(form['release_form'].value(), item.release_form)
        self.assertEqual(form['strength'].value(), item.strength)
        self.assertIsNone(form['dosage'].value())
        hidden = self.client.get(create, {'catalog': pending.pk}).context['form']
        self.assertIsNone(hidden['name'].value())
        fallback = self.client.get(list_url, {'q': 'Личный вариант'})
        self.assertEqual(
            fallback.context['personal_url'],
            reverse('medication_create', query={'name': 'Личный вариант'}),
        )
        self.assertRedirects(
            self.client.post(
                create,
                {
                    'name': item.name,
                    'release_form': item.release_form,
                    'strength': item.strength,
                    'intake_mode': 'occasional',
                    'dosage': 'Личная доза',
                },
            ),
            reverse('medication_list'),
        )
        item.delete()
        self.assertEqual(self.user.medications.get().strength, '25 мг')

    def test_suggestions_are_private_until_approved_by_authorized_staff(self):
        suggestion = reverse('catalog_suggest')
        self.assertRedirects(
            self.client.post(suggestion, {**self.info, 'status': 'published'}), suggestion
        )
        item = self.user.catalog_suggestions.get()
        self.assertEqual(item.status, CatalogMedication.Status.PENDING)
        self.assertNotContains(self.client.get(reverse('catalog_list')), item.name)
        edit = reverse('management:edit', args=['catalog', item.pk])
        self.assertEqual(
            self.client.post(edit, {**self.info, 'status': 'published'}).status_code, 403
        )

        reviewer = get_user_model().objects.create_user(username='catalog_reviewer', is_staff=True)
        reviewer.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label='diary',
                codename__in=['view_catalogmedication', 'change_catalogmedication'],
            )
        )
        client = Client()
        client.force_login(reviewer)
        self.assertNotContains(client.get(suggestion), item.name)
        for section in ['entries', 'intakes', 'medications']:
            self.assertEqual(
                client.get(reverse('management:list', args=[section])).status_code, 403
            )
        self.assertRedirects(
            client.post(edit, {**self.info, 'status': 'published'}),
            reverse('management:list', args=['catalog']),
        )
        self.assertContains(self.client.get(reverse('catalog_list')), item.name)
