#!/usr/bin/env python3
"""Check the weatherd URLSession launch event in the packaged launchd cache."""
import argparse
import importlib.util
import os
import plistlib
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
DAEMONS = Path('System/Library/LaunchDaemons')
WEATHER = 'com.apple.weatherd'
SESSION = 'com.apple.nsurlsessiond'
STORE = 'com.apple.appstored'
FAIRPLAY = 'com.apple.fairplayd.H2'
ACTIVITY = 'com.apple.xpc.activity'
URLSESSION = 'com.apple.nsurlsessiond-events'


def job_fixture(label):
    programs = {
        WEATHER: '/System/Library/PrivateFrameworks/WeatherDaemon.framework/weatherd',
        SESSION: '/usr/libexec/nsurlsessiond',
        STORE: '/System/Library/PrivateFrameworks/AppStoreDaemon.framework/Support/appstored',
        FAIRPLAY: '/usr/sbin/fairplayd.H2',
    }
    job = dict(Label=label, Program=programs[label], UserName='mobile', MachServices={label: True})
    if label in (WEATHER, STORE):
        job['LaunchEvents'] = {URLSESSION: {'LaunchOnDemand': {'ClientIdentifier': label}}}
    if label == WEATHER:
        job['MachServices'] = {WEATHER + '.weatherkit': True, WEATHER + '.database': True}
        job['LaunchEvents'][ACTIVITY] = {
            WEATHER + '.notifications': {'GracePeriod': 900, 'Priority': 'Utility', 'Repeating': False}
        }
    if label == SESSION:
        job['MachServices'][SESSION + '-launchondemand'] = True
    if label == FAIRPLAY:
        job['KeepAlive'] = True
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ios-rootfs', type=Path, help='use the specified original 23G90 plists')
    args = parser.parse_args()
    mkjobs = ROOT / 'hackios-xnu-userland/userland/mkjobs.py'
    if not mkjobs.is_file():
        mkjobs = ROOT / 'userland/mkjobs.py'

    with tempfile.TemporaryDirectory(prefix='package-weatherd-') as temp:
        checkout = Path(temp)
        src = checkout / 'tools/k90auto'
        src.mkdir(parents=True)
        for name in ('package.py', 'package_bluetooth.py', 'package_control.py', 'package_diagnostics.py', 'package_jetsam.py', 'package_touchid.py', 'package_video.py'):
            shutil.copyfile(ROOT / 'tools/k90auto' / name, src / name)
        kernel = checkout / 'hackios-xnu-kernel'
        for path in ('userland', 'ios26', 'tools/apfs', 'tools/mesa'):
            (kernel / path).mkdir(parents=True)
        driver = ROOT / 'hackios-xnu-kernel/tools/userland-driver'
        (kernel / 'tools/userland-driver').symlink_to(driver, target_is_directory=True)
        shutil.copyfile(mkjobs, kernel / 'userland/mkjobs.py')
        ios = kernel / 'ios26/rootfs'
        (ios / DAEMONS).mkdir(parents=True)
        original = {}
        for label in (WEATHER, SESSION, STORE, FAIRPLAY):
            path = DAEMONS / (label + '.plist')
            if args.ios_rootfs:
                data = (args.ios_rootfs / path).read_bytes()
            else:
                data = plistlib.dumps(job_fixture(label))
            (ios / path).write_bytes(data)
            job = original[label] = plistlib.loads(data)
            program = ios / Path(job.get('Program') or job['ProgramArguments'][0]).relative_to('/')
            program.parent.mkdir(parents=True, exist_ok=True)
            program.touch()

        dest = checkout / 'payload'
        (dest / 'LaunchDaemons').mkdir(parents=True)
        (dest / 'xpc').mkdir()
        spec = importlib.util.spec_from_file_location('k90_package', src / 'package.py')
        package = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(src))
        # add_rest_jobs doesn't read or build APFS images.
        with (patch.dict(sys.modules, {'apfs': Mock()}),
              patch.dict(os.environ, {'PYTHONDONTWRITEBYTECODE': '1'}, clear=True)):
            spec.loader.exec_module(package)
            cache, added = package.add_rest_jobs(dest, {'LaunchDaemons': {}})
        assert set(added) == {label + '.plist' for label in (WEATHER, SESSION, STORE)}, added
        assert plistlib.loads((dest / 'xpc/launchd.plist').read_bytes()) == cache
        jobs = cache['LaunchDaemons']
        for label in (WEATHER, SESSION, STORE):
            name = label + '.plist'
            job = jobs['/' + str(DAEMONS / name)]
            assert job == plistlib.loads((dest / 'LaunchDaemons' / name).read_bytes())
            assert job['MachServices'] == original[label]['MachServices']
            assert not {'RunAtLoad', 'KeepAlive', 'StartInterval'} & job.keys()
        assert original[WEATHER]['LaunchEvents'][URLSESSION] == {
            'LaunchOnDemand': {'ClientIdentifier': WEATHER},
        }
        weather = jobs['/' + str(DAEMONS / (WEATHER + '.plist'))]
        assert weather.get('LaunchEvents') == original[WEATHER]['LaunchEvents'], weather.get('LaunchEvents')
        store = jobs['/' + str(DAEMONS / (STORE + '.plist'))]
        assert URLSESSION in original[STORE]['LaunchEvents']
        assert URLSESSION not in store.get('LaunchEvents', {})
        print('PASS: packaged weatherd preserves its original URLSession launch event')

        orientd = package.ORIENTD_JOB
        source = ROOT / 'hackios-xnu-userland/userland' / orientd
        shutil.copyfile(source, kernel / 'userland' / orientd)
        job_path = dest / 'LaunchDaemons' / orientd
        relative = '/LaunchDaemons/' + orientd
        with patch.object(package, 'EXTRA_JOBS', [orientd]):
            for preinstalled in (False, True):
                if preinstalled:
                    shutil.copyfile(source, job_path)
                before = {relative} if job_path.exists() else set()
                cache = package.add_extra_jobs(dest)
                assert package.added_job_paths(before) == {relative} - before
                job = plistlib.loads(job_path.read_bytes())
                assert job['KeepAlive'] and job['RunAtLoad']
                assert cache['LaunchDaemons']['/System/Library' + relative] == job
        print('PASS: orientd is present in the cache and counted only when newly installed')


if __name__ == '__main__':
    main()
