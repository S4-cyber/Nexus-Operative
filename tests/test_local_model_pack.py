from dataclasses import asdict
from hashlib import sha256
import json
import os
from types import SimpleNamespace

import pytest

from nexus import local_model_pack as subject
from nexus.local_model_pack import SCHEMA, inspect


def pin(raw):
    return sha256(raw).hexdigest()


def manifest(name='fixture.gguf', contents=b'not-a-real-model'):
    return {'schema': SCHEMA, 'revision': 'a' * 64,
            'files': [{'name': name, 'bytes': len(contents), 'sha256': pin(contents)}]}


def run(root, data, **options):
    raw = data if type(data) is bytes else json.dumps(data).encode()
    settings = dict(approved=True, halt_check=lambda: False, byte_budget=1024)
    settings.update(options)
    expected = settings.pop('expected_sha256', pin(raw))
    return inspect(root, raw, expected, **settings)


def test_pinned_fixture_returns_no_authority(tmp_path):
    raw = b'not-a-real-model'
    (tmp_path / 'fixture.gguf').write_bytes(raw)
    result = asdict(run(tmp_path, manifest()))
    assert result['file_count'] == 1 and result['total_bytes'] == len(raw)
    assert result['revision'] == 'a' * 64
    assert all(result[key] is False for key in ('model_validated', 'execution_authority',
                                                'paper_orders_enabled', 'live_orders_enabled'))
    assert (tmp_path / 'fixture.gguf').read_bytes() == raw


@pytest.mark.parametrize('change,accepted', [
    ('none', True), ('optional_descriptor_birth', True),
    ('birth_mismatch', False), ('descriptor_ctime_drift', False),
    ('path_ctime_drift', False), ('inode_mismatch', False),
    ('descriptor_birth_drift', False), ('path_birth_drift', False),
    ('mode_mismatch', False), ('mtime_mismatch', False),
    ('non_windows_ctime_mismatch', False),
])
def test_weight_inspection_windows_stat_views(tmp_path, monkeypatch, change, accepted):
    """Different stat views may have stable but different Windows ctime values."""
    weight = tmp_path / 'fixture.gguf'
    weight.write_bytes(b'not-a-real-model')
    identity = weight.lstat()
    real_lstat = type(weight).lstat
    real_fstat = os.fstat
    path_reads = descriptor_reads = 0
    fields = ('st_dev', 'st_ino', 'st_mode', 'st_nlink', 'st_size',
              'st_mtime_ns', 'st_ctime_ns')

    def view(sample, descriptor, reads):
        data = {field: getattr(sample, field) for field in fields}
        data['st_birthtime_ns'] = 100
        data['st_ctime_ns'] = 200 if descriptor else 100
        if descriptor and change == 'optional_descriptor_birth':
            del data['st_birthtime_ns']
        if descriptor and change == 'birth_mismatch':
            data['st_birthtime_ns'] += 1
        if descriptor and change == 'inode_mismatch':
            data['st_ino'] += 1
        if descriptor and change == 'mode_mismatch':
            data['st_mode'] ^= 0o100
        if descriptor and change == 'mtime_mismatch':
            data['st_mtime_ns'] += 1
        if reads > 1 and change == ('descriptor_birth_drift' if descriptor else 'path_birth_drift'):
            data['st_birthtime_ns'] += 1
        if reads > 1 and change == ('descriptor_ctime_drift' if descriptor else 'path_ctime_drift'):
            data['st_ctime_ns'] += 1
        return SimpleNamespace(**data)

    def lstat(path, *args, **kwargs):
        nonlocal path_reads
        sample = real_lstat(path, *args, **kwargs)
        if path == weight:
            path_reads += 1
            return view(sample, False, path_reads)
        return sample

    def fstat(fd):
        nonlocal descriptor_reads
        sample = real_fstat(fd)
        if (sample.st_dev, sample.st_ino) == (identity.st_dev, identity.st_ino):
            descriptor_reads += 1
            return view(sample, True, descriptor_reads)
        return sample

    monkeypatch.setattr(subject, '_WINDOWS_STAT_COMPAT',
                        change != 'non_windows_ctime_mismatch', raising=False)
    monkeypatch.setattr(type(weight), 'lstat', lstat)
    monkeypatch.setattr(os, 'fstat', fstat)
    if accepted:
        receipt = run(tmp_path, manifest())
        assert receipt.file_count == 1 and not receipt.execution_authority
        assert not receipt.paper_orders_enabled and not receipt.live_orders_enabled
        assert path_reads >= 3 and descriptor_reads >= 2
    else:
        with pytest.raises(ValueError, match='weight identity|weight changed'):
            run(tmp_path, manifest())


@pytest.mark.parametrize('options', [dict(approved=False), dict(approved=1),
    dict(halt_check=lambda: True), dict(halt_check=lambda: None),
    dict(halt_check=lambda: 0)])
def test_consent_and_halt_fail_closed(tmp_path, options):
    with pytest.raises(PermissionError):
        run(tmp_path, manifest(), **options)


@pytest.mark.parametrize('name', ['../x.gguf', 'x/y.gguf', 'x\\y.gguf', 'CON.gguf',
    'file.safetensors', '.gguf', 'x.gguf:stream'])
def test_reject_unsafe_names(tmp_path, name):
    with pytest.raises(ValueError):
        run(tmp_path, manifest(name))


def test_duplicate_keys_casefold_names_and_bad_budget(tmp_path):
    with pytest.raises(ValueError):
        run(tmp_path, b'{"schema":"a","schema":"b"}')
    data = manifest()
    data['files'].append({**data['files'][0], 'name': 'FIXTURE.gguf'})
    with pytest.raises(ValueError):
        run(tmp_path, data)
    with pytest.raises(ValueError):
        run(tmp_path, manifest(), byte_budget=1)
    with pytest.raises(ValueError):
        run(tmp_path, manifest(), byte_budget=True)
    data = manifest()
    data['files'][0]['bytes'] = True
    with pytest.raises(ValueError):
        run(tmp_path, data)


def test_manifest_and_weight_digests_bound(tmp_path):
    (tmp_path / 'fixture.gguf').write_bytes(b'not-a-real-model')
    with pytest.raises(ValueError):
        run(tmp_path, manifest(), expected_sha256='b' * 64)
    (tmp_path / 'fixture.gguf').write_bytes(b'Xot-a-real-model')
    with pytest.raises(ValueError):
        run(tmp_path, manifest())
    (tmp_path / 'fixture.gguf').write_bytes(b'short')
    with pytest.raises(ValueError):
        run(tmp_path, manifest())


@pytest.mark.parametrize('kind', ['hard', 'sym'])
def test_linked_weight_rejected(tmp_path, kind):
    source = tmp_path / 'other.gguf'
    source.write_bytes(b'not-a-real-model')
    try:
        if kind == 'hard':
            os.link(source, tmp_path / 'fixture.gguf')
        else:
            (tmp_path / 'fixture.gguf').symlink_to(source)
    except (OSError, NotImplementedError):
        pytest.skip('link creation unavailable')
    with pytest.raises(ValueError):
        run(tmp_path, manifest())


def test_halt_mid_inspection_and_deadline(tmp_path, monkeypatch):
    (tmp_path / 'fixture.gguf').write_bytes(b'not-a-real-model')
    states = iter([False, False, True])
    with pytest.raises(PermissionError):
        run(tmp_path, manifest(), halt_check=lambda: next(states))
    ticks = iter([0, 2])
    monkeypatch.setattr('nexus.local_model_pack.time.monotonic', lambda: next(ticks))
    with pytest.raises(TimeoutError):
        run(tmp_path, manifest(), timeout_seconds=1)
