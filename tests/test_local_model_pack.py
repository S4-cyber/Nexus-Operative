from dataclasses import asdict
from hashlib import sha256
import json
import os

import pytest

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
