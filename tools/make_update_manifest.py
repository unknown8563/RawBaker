"""Write rawbaker-update-v1.json for a release, using the record-rule tag from version.py.

Usage: python tools/make_update_manifest.py <Windows-x64.zip> <40-char commit> [out_dir]
Upload the manifest and the ZIP to the release whose tag equals the printed tag.
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.app_update import MANIFEST, REPOSITORY, package_for  # noqa: E402
from version import VERSION_TUPLE, IS_BETA  # noqa: E402


def build(zip_path, commit):
    zip_path = Path(zip_path)
    tag = ('Beta-Ver.' if IS_BETA else 'Ver.') + '.'.join(map(str, VERSION_TUPLE[:3]))
    data = zip_path.read_bytes()
    manifest = {
        'schema': 1, 'app_id': 'com.vulcanhub.rawbaker', 'version': tag, 'tag': tag,
        'channel': 'preview' if IS_BETA else 'stable', 'commit': commit,
        'packages': [{'os': 'windows', 'arch': 'x64', 'kind': 'portable-zip', 'name': zip_path.name,
                      'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}],
    }
    # Validate with the same rules the app applies, against the release this manifest expects.
    url = lambda n: f'https://github.com/{REPOSITORY}/releases/download/{tag}/{n}'
    release = {'tag_name': tag, 'prerelease': IS_BETA,
               'assets': [{'name': zip_path.name, 'size': len(data), 'browser_download_url': url(zip_path.name)}]}
    package_for(release, manifest, ('windows', 'x64', 'portable-zip'))
    return manifest


if __name__ == '__main__':
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    m = build(sys.argv[1], sys.argv[2])
    out = Path(sys.argv[3] if len(sys.argv) == 4 else '.') / MANIFEST
    out.write_text(json.dumps(m, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f"{out}  tag={m['tag']}  prerelease={m['channel'] == 'preview'}")
