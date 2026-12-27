#!/usr/bin/env python3
"""Exercise launchd overrides and content-dependent APFS compression in a temporary pack."""
from pathlib import Path
import plistlib
import random
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import package as pack
from package_apfs import UF_COMPRESSED


def verify_job(root):
    name = 'com.apple.PosterBoard.plist'
    key = '/System/Library/LaunchDaemons/' + name
    original = {'Label': 'com.apple.PosterBoard', 'RunAtLoad': True}
    path = root / 'LaunchDaemons' / name
    path.parent.mkdir()
    path.write_bytes(plistlib.dumps(original))
    (root / 'xpc').mkdir()
    old = pack.WORKSPACE
    try:
        pack.WORKSPACE = root
        native = root / 'ios26/rootfs/System/Library/LaunchAngels'
        native.mkdir(parents=True)
        (native / name).touch()
        (native / 'other.plist').touch()
        assert pack.cache_key('other.plist') == '/System/Library/LaunchAngels/other.plist'
        pack.add_env(root, {'LaunchDaemons': {key: original}}, [(name, 'ANNIBALE_POSTER_SNAPSHOT_DIAG', '1')])
    finally:
        pack.WORKSPACE = old
    jobs = plistlib.loads((root / 'xpc/launchd.plist').read_bytes())['LaunchDaemons']
    assert list(jobs) == [key]
    assert jobs[key] == plistlib.loads(path.read_bytes())
    assert jobs[key]['EnvironmentVariables']['ANNIBALE_POSTER_SNAPSHOT_DIAG'] == '1'


def verify_compression(root):
    src = root / 'share'
    src.mkdir()
    image = root / 'test.apfs'
    records = []
    for body in (bytes(131072), random.Random(12377).randbytes(131072)):
        (src / 'bundle').write_bytes(body)
        subprocess.run([sys.executable, str(pack.TOOLS / 'mkapfs.py'), '-z', '-o', str(image), 'test=' + str(src)],
                       check=True, stdout=subprocess.DEVNULL)
        meta, bodies = pack.records(image)
        assert bodies['/bundle'] == body
        records.append(meta['/bundle'])
    assert records[0]['bsd_flags'] ^ records[1]['bsd_flags'] == UF_COMPRESSED
    for a, b in (records, records[::-1]):
        diff = {k: [a[k], b[k]] for k in a if a[k] != b[k]}
        pack.check_change('/bundle', diff, a, b)
        for bad in ({**b, 'bsd_flags': b['bsd_flags'] ^ 2}, {**b, 'xattrs': a['xattrs']}):
            try:
                pack.check_change('/bundle', {k: [a[k], bad[k]] for k in a if a[k] != bad[k]}, a, bad)
            except AssertionError:
                continue
            raise AssertionError('unexpected APFS metadata accepted')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='pack-variants-') as tmp:
        verify_job(Path(tmp))
        verify_compression(Path(tmp))
    print('PASS: staged LaunchDaemon identity and APFS compression transitions')
