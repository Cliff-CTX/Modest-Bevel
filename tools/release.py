"""Build a ZIP and optionally publish a versioned GitHub release."""
import argparse
from pathlib import Path
import subprocess
import tomllib

from build import build


ROOT = Path(__file__).resolve().parents[1]


def run(*arguments):
    return subprocess.run(arguments, cwd=ROOT, check=True, text=True, capture_output=True).stdout.strip()


def release(publish=False):
    archive = build()
    if not publish:
        return archive
    version = tomllib.loads((ROOT/'modest_bevel/blender_manifest.toml').read_text())['version']
    tag = 'v' + version
    if run('git', 'status', '--porcelain'):
        raise RuntimeError('Commit the source changes before publishing a release')
    if not run('git', 'tag', '--list', tag):
        run('git', 'tag', '-a', tag, '-m', 'Modest Bevel ' + version)
    if run('git', 'rev-list', '-n', '1', tag) != run('git', 'rev-parse', 'HEAD'):
        raise RuntimeError('The version tag points at a different source revision')
    run('git', 'push', 'origin', 'main', tag)
    run('gh', 'release', 'create', tag, str(archive), '--repo', 'Cliff-CTX/Modest-Bevel',
        '--verify-tag', '--title', 'Modest Bevel ' + version,
        '--notes', 'Independent Blender extension. See README.md and docs for controls and update settings.')
    return archive


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    print(release(args.publish))
