"""Build the independent Blender extension from its own source tree."""
import argparse
from pathlib import Path
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'modest_bevel'


def build(output=None):
    manifest = tomllib.loads((PACKAGE / 'blender_manifest.toml').read_text(encoding='utf8'))
    version = manifest['version']
    destination = Path(output) if output else ROOT / 'releases' / f'modest_bevel-{version}.zip'
    destination.parent.mkdir(parents=True, exist_ok=True)
    sources = sorted(PACKAGE.glob('*.py')) + [PACKAGE / 'blender_manifest.toml']
    for source in sources:
        if source.suffix == '.py':
            compile(source.read_text(encoding='utf8'), str(source), 'exec')
    temporary = destination.with_suffix('.tmp')
    with ZipFile(temporary, 'w', ZIP_DEFLATED) as archive:
        for source in sources:
            archive.write(source, source.name)
        archive.write(ROOT / 'README.md', 'README.md')
    with ZipFile(temporary) as archive:
        assert archive.testzip() is None
    temporary.replace(destination)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output')
    args = parser.parse_args()
    print(build(args.output))
