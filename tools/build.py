"""Build the independent Blender extension from its own source tree."""
import argparse
import hashlib
from pathlib import Path
import re
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'modest_bevel'


def manual_text(version):
    quickstart = (ROOT / 'Modest-Bevel-Quickstart.txt').read_text(encoding='utf8').rstrip()
    reference = (ROOT / 'Modest-Bevel-Manual.txt').read_text(encoding='utf8').strip()
    reference = re.sub(r'MODEST BEVEL \d+\.\d+\.\d+ BETA', f'MODEST BEVEL {version} BETA', reference)
    reference = re.sub(r'modest_bevel-\d+\.\d+\.\d+\.zip', f'modest_bevel-{version}.zip', reference)
    return quickstart + '\n\n\nFULL REFERENCE MANUAL\n=====================\n\n' + reference + '\n'


def build(output=None):
    manifest = tomllib.loads((PACKAGE / 'blender_manifest.toml').read_text(encoding='utf8'))
    version = manifest['version']
    destination = Path(output) if output else ROOT / 'releases' / f'modest_bevel-{version}.zip'
    destination.parent.mkdir(parents=True, exist_ok=True)
    guide = manual_text(version)
    sources = sorted(PACKAGE.glob('*.py')) + [PACKAGE / 'blender_manifest.toml']
    for source in sources:
        if source.suffix == '.py':
            compile(source.read_text(encoding='utf8'), str(source), 'exec')
    temporary = destination.with_suffix('.tmp')
    with ZipFile(temporary, 'w', ZIP_DEFLATED) as archive:
        for source in sources:
            archive.write(source, source.name)
        archive.write(ROOT / 'README.md', 'README.md')
        archive.write(ROOT / 'LICENSE', 'LICENSE.txt')
        archive.writestr('Modest-Bevel-Manual.txt', guide)
    with ZipFile(temporary) as archive:
        assert archive.testzip() is None
    temporary.replace(destination)
    (destination.parent / 'Modest-Bevel-Manual.txt').write_bytes(guide.encode('utf8'))
    (destination.parent / 'Modest-Bevel-Quickstart.txt').write_bytes((ROOT / 'Modest-Bevel-Quickstart.txt').read_bytes())
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix('.sha256').write_text(digest + '  ' + destination.name + '\n', encoding='ascii')
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output')
    args = parser.parse_args()
    print(build(args.output))
