"""
Writes the licences of the installed packages to the files that must be passed on with the software:

    python scripts/third_party_notices.py backend [FOLDER]   THIRD_PARTY_NOTICES, after pip install
    python scripts/third_party_notices.py frontend           frontend/public/THIRD_PARTY_NOTICES.txt, after npm ci

FOLDER is where the Python packages are, if not in the Python that runs this. Run "backend" with Python 3.11 on Linux, as in the
Docker image: packages for other systems contain other libraries. With --check nothing is written, and an outdated file is an error.
"""
import importlib.metadata
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LICENCE_FILE = re.compile(r'(licen[cs]e|copying|notice|authors)', re.I)
LINE = '=' * 100

# Packages that come without a licence file
APACHE_NOTE = '''Copyright 2011-2017 Jeffrey Gelens <jeffrey@noppo.pro>

Licensed under the Apache License, Version 2.0. The full text is in the file LICENSE of ForensiScrape and at
http://www.apache.org/licenses/LICENSE-2.0'''
WITHOUT_FILE = {
    'gevent-websocket': ('Apache-2.0', APACHE_NOTE),
    '@radix-ui/react-compose-refs': ('MIT', Path('@radix-ui/react-slot/LICENSE')),  # same project and authors
}
# Development tools that leave code of their own in the build: base styles, and the loader of page parts
IN_BUILD = ('tailwindcss', 'vite')


def tidy(text):
    return '\n'.join(line.rstrip() for line in text.replace('\r\n', '\n').strip('\n').split('\n'))


def python_packages(folder):
    names = re.findall(r'^([\w.-]+)==', (ROOT / 'backend/requirements.txt').read_text('utf-8'), re.M)
    search = {'path': [folder]} if folder else {}
    installed = {normal(d.metadata['Name']): d for d in importlib.metadata.distributions(**search)}
    for name in names:
        package = installed.get(normal(name))
        if not package:
            sys.exit(f'{name} is not installed')
        meta = package.metadata
        kinds = [c.split(' :: ')[-1] for c in meta.get_all('Classifier', []) if c.startswith('License ::')]
        kind = meta.get('License-Expression') or ', '.join(kinds) or meta.get('License')
        texts = []
        for file in sorted(package.files or [], key=str):
            # Only the package's own statement; a module called license.py is code
            if '.dist-info' in file.parts[0] and LICENCE_FILE.search(file.name) and file.suffix != '.py':
                texts.append((file.name, tidy(file.locate().read_text('utf-8', 'replace'))))
        yield name, package.version, kind, texts


def normal(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def node_packages():
    modules = ROOT / 'frontend/node_modules'
    lock = json.loads((ROOT / 'frontend/package-lock.json').read_text('utf-8'))['packages']
    for path, entry in sorted(lock.items()):
        name = path.rpartition('node_modules/')[2]
        if not path or ((entry.get('dev') or entry.get('optional')) and path.removeprefix('node_modules/') not in IN_BUILD):
            continue
        folder = ROOT / 'frontend' / path
        if not folder.is_dir():
            sys.exit(f'{name} is not installed')
        texts = [(file.name, tidy(file.read_text('utf-8', 'replace')))
                 for file in sorted(folder.iterdir()) if file.is_file() and LICENCE_FILE.match(file.name)]
        if name == 'vite':  # the rest is about tools that vite contains, which are not in the build
            texts = [(file, text.split('# Licenses of bundled dependencies')[0].strip()) for file, text in texts]
        yield name, entry['version'], entry.get('license'), texts


def notices(packages, title):
    parts, seen = [], set()
    for name, version, kind, texts in packages:
        if (name, version) in seen:
            continue
        seen.add((name, version))
        if not texts and name in WITHOUT_FILE:
            kind, text = WITHOUT_FILE[name]
            if isinstance(text, Path):
                text = tidy((ROOT / 'frontend/node_modules' / text).read_text('utf-8'))
            texts = [('', text)]
        if not texts:
            sys.exit(f'{name} has no licence file: find its licence and add it to WITHOUT_FILE')
        body = '\n\n'.join(f'--- {file} ---\n\n{text}' if len(texts) > 1 else text for file, text in texts)
        parts.append(f'{LINE}\n{name} {version}\nLicence: {kind or "see the text"}\n{LINE}\n\n{body}\n')
    return title + '\n\n' + '\n'.join(parts)


def main():
    args = [a for a in sys.argv[1:] if a != '--check']
    if args[:1] == ['frontend'] and len(args) == 1:
        target = ROOT / 'frontend/public/THIRD_PARTY_NOTICES.txt'
        text = notices(node_packages(), 'The web pages of ForensiScrape contain or are built with the packages below. '
                                        'Made by scripts/third_party_notices.py.')
    elif args[:1] == ['backend'] and len(args) <= 2:
        target = ROOT / 'THIRD_PARTY_NOTICES'
        text = notices(python_packages(args[1] if len(args) == 2 else None),
                       'The backend of ForensiScrape uses the Python packages below. The Docker image contains them; this source code\n'
                       'does not. Those of the web pages are in frontend/public/THIRD_PARTY_NOTICES.txt.\n'
                       'Made by scripts/third_party_notices.py.')
    else:
        sys.exit(__doc__)
    if '--check' not in sys.argv:
        target.write_text(text, 'utf-8', newline='\n')
        print(f'Wrote {target}')
    elif not target.exists() or target.read_text('utf-8') != text:
        sys.exit(f'{target} is out of date. Run this script again without --check')


if __name__ == '__main__':
    main()
