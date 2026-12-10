"""Собрать gettext-каталоги после изменения файлов .po: python scripts/compile_translations.py."""

from pathlib import Path

from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po

ROOT = Path(__file__).resolve().parent.parent
for source in sorted((ROOT / 'locale').glob('*/LC_MESSAGES/*.po')):
    with source.open('rb') as stream:
        catalog = read_po(stream)
    errors = list(catalog.check())
    if errors:
        raise ValueError(f'{source}: {errors}')
    with source.with_suffix('.mo').open('wb') as stream:
        write_mo(stream, catalog)
    print(source.relative_to(ROOT))
