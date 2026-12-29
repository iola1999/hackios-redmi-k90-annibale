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
    key = '/System/Library/LaunchAngels/' + name
    daemon_key = '/System/Library/LaunchDaemons/' + name
    original = {'Label': 'com.apple.PosterBoard', 'RunAtLoad': True}
    path = root / 'LaunchDaemons' / name
    path.parent.mkdir()
    path.write_bytes(plistlib.dumps(original))
    (root / 'xpc').mkdir()
    old_ws = pack.WORKSPACE
    old_extra = pack.EXTRA_JOBS
    old_drop = pack.JOBS_DROP
    try:
        pack.WORKSPACE = root
        native = root / 'ios26/rootfs/System/Library/LaunchAngels'
        native.mkdir(parents=True)
        (native / name).touch()
        (native / 'other.plist').touch()
        daemons = root / 'ios26/rootfs/System/Library/LaunchDaemons'
        daemons.mkdir(parents=True)
        (daemons / 'com.apple.chronod.plist').touch()
        assert pack.cache_key(name) == key
        assert pack.cache_key('other.plist') == '/System/Library/LaunchAngels/other.plist'
        assert pack.cache_key('com.apple.chronod.plist') == '/System/Library/LaunchDaemons/com.apple.chronod.plist'
        pack.add_env(root, {'LaunchDaemons': {key: original}}, [(name, 'ANNIBALE_POSTER_SNAPSHOT_DIAG', '1')])
        jobs = plistlib.loads((root / 'xpc/launchd.plist').read_bytes())['LaunchDaemons']
        assert list(jobs) == [key]
        assert jobs[key] == plistlib.loads(path.read_bytes())
        assert jobs[key]['EnvironmentVariables']['ANNIBALE_POSTER_SNAPSHOT_DIAG'] == '1'

        # Verify add_extra_jobs registers PosterBoard under LaunchAngels with stock RunningBoard properties.
        (root / 'xpc/launchd.plist').write_bytes(plistlib.dumps({'LaunchDaemons': {}}, fmt=plistlib.FMT_BINARY))
        pack.EXTRA_JOBS = [name]
        pack.JOBS_DROP = set()
        cache = pack.add_extra_jobs(root)
        extra_jobs = cache['LaunchDaemons']
        assert key in extra_jobs and daemon_key not in extra_jobs
        pb = extra_jobs[key]
        assert pb['RunAtLoad'] is True and pb['KeepAlive'] is False
        assert pb['_AdditionalProperties']['RunningBoard'] == {'Managed': True, 'Reported': True}
        assert pb == plistlib.loads(path.read_bytes())
    finally:
        pack.WORKSPACE = old_ws
        pack.EXTRA_JOBS = old_extra
        pack.JOBS_DROP = old_drop


def verify_settings_upgrade(root):
    """Repack a staged Background job and check both launchd copies on disk."""
    name = pack.package_control.JOB
    assert name in pack.EXTRA_JOBS
    assert 'userland/src/apps/annibale_settingsd_wait.inc' in pack.package_control.SOURCES
    folder = root / 'upgrade'
    path = folder / 'LaunchDaemons' / name
    cache = folder / 'xpc/launchd.plist'
    path.parent.mkdir(parents=True)
    cache.parent.mkdir()
    key = '/System/Library/LaunchDaemons/' + name
    old = {'Label': 'com.annibale.settingsd', 'ProcessType': 'Background', 'KeepAlive': True}
    path.write_bytes(plistlib.dumps(old))
    cache.write_bytes(plistlib.dumps({'LaunchDaemons': {key: old}}))
    old_extra, old_drop = pack.EXTRA_JOBS, pack.JOBS_DROP
    try:
        pack.EXTRA_JOBS, pack.JOBS_DROP = [name], set()
        pack.add_extra_jobs(folder)
    finally:
        pack.EXTRA_JOBS, pack.JOBS_DROP = old_extra, old_drop
    image = root / 'upgrade.apfs'
    subprocess.run([sys.executable, str(pack.TOOLS / 'mkapfs.py'), '-z', '-o', str(image), 'test=' + str(folder)],
                   check=True, stdout=subprocess.DEVNULL)
    _, data = pack.records(image)
    job = plistlib.loads(data['/LaunchDaemons/' + name])
    assert plistlib.loads(data['/xpc/launchd.plist'])['LaunchDaemons'] == {key: job}
    assert job['ProcessType'] == 'Interactive' and job['KeepAlive'] and job['RunAtLoad']
    assert job['ProgramArguments'] == ['/annibale/bin/annibale-settingsd', '--daemon']


def verify_compression(root):
    src = root / 'share'
    src.mkdir()
    air = root / 'libannibaleair.dylib'
    air.write_bytes(b'private build')
    air.chmod(0o600)
    (src / 'lib').mkdir()
    pack.stage_air(air, src)
    assert air.stat().st_mode & 0o7777 == 0o600
    image = root / 'test.apfs'
    records = []
    for body in (bytes(131072), random.Random(12377).randbytes(131072)):
        (src / 'bundle').write_bytes(body)
        subprocess.run([sys.executable, str(pack.TOOLS / 'mkapfs.py'), '-z', '-o', str(image), 'test=' + str(src)],
                       check=True, stdout=subprocess.DEVNULL)
        meta, bodies = pack.records(image)
        assert bodies['/lib/libannibaleair.dylib'] == air.read_bytes()
        assert meta['/lib/libannibaleair.dylib']['mode'] == 0o100644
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
        verify_settings_upgrade(Path(tmp))
        verify_compression(Path(tmp))
    print('PASS: staged LaunchDaemon identity and APFS compression transitions')
