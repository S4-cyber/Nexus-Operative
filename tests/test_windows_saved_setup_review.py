import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
REVIEWER = ROOT / 'tools/windows_saved_setup_review.py'


def _saved_setup(path):
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE configuration (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        db.executemany('INSERT INTO configuration VALUES (?,?)', (
            ('paper_budget', '2500'),
            ('terrestrial_allocation', '50'),
            ('solar_allocation', '35'),
            ('universal_allocation', '15'),
        ))
        db.execute(
            'CREATE TABLE tier_permissions '
            '(tier TEXT PRIMARY KEY, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))'
        )
        db.executemany('INSERT INTO tier_permissions VALUES (?,?)', (
            ('terrestrial', 0), ('solar', 0), ('universal', 0),
        ))
        db.execute(
            'CREATE TABLE audit_events '
            '(id INTEGER PRIMARY KEY AUTOINCREMENT, time INTEGER NOT NULL, event TEXT NOT NULL)'
        )
        db.executemany('INSERT INTO audit_events(time,event) VALUES (?,?)', (
            (100, 'new_install_paper_defaults'),
            (101, 'paper_settings_updated'),
            (102, 'emergency_halt'),
        ))


def _run(*args):
    return subprocess.run(
        [sys.executable, REVIEWER, *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )


def test_saved_setup_review_accepts_one_expected_halt_audit_without_hiding_setup_changes(tmp_path):
    database = tmp_path / 'portal_settings.sqlite3'
    baseline = tmp_path / 'saved-setup-baseline.json'
    review = tmp_path / 'saved-setup-review.json'
    _saved_setup(database)

    captured = _run('capture', '--database', database, '--output', baseline)
    assert captured.returncode == 0, captured.stderr

    with sqlite3.connect(database) as db:
        db.execute(
            'INSERT INTO audit_events(time,event) VALUES (?,?)',
            (103, 'emergency_halt'),
        )

    verified = _run(
        'verify', '--database', database, '--baseline', baseline, '--output', review,
    )
    assert verified.returncode == 0, verified.stderr
    result = json.loads(review.read_text(encoding='utf-8'))
    assert result == {
        'mode': 'NEXUS_WINDOWS_SAVED_SETUP_REVIEW',
        'configuration_unchanged': True,
        'tier_permissions_unchanged': True,
        'audit_prefix_unchanged': True,
        'expected_emergency_halt_appended': True,
        'live_orders_enabled': False,
        'money_movement_enabled': False,
        'release_approved': False,
    }
    assert '2500' not in baseline.read_text(encoding='utf-8')


def test_saved_setup_review_accepts_expected_halt_at_bounded_audit_limit(tmp_path):
    database = tmp_path / 'portal_settings.sqlite3'
    baseline = tmp_path / 'saved-setup-baseline.json'
    review = tmp_path / 'saved-setup-review.json'
    _saved_setup(database)
    with sqlite3.connect(database) as db:
        db.executemany(
            'INSERT INTO audit_events(time,event) VALUES (?,?)',
            ((timestamp, 'emergency_halt') for timestamp in range(103, 164)),
        )
    captured = _run('capture', '--database', database, '--output', baseline)
    assert captured.returncode == 0, captured.stderr
    with sqlite3.connect(database) as db:
        db.execute(
            'INSERT INTO audit_events(time,event) VALUES (?,?)',
            (164, 'emergency_halt'),
        )

    verified = _run(
        'verify', '--database', database, '--baseline', baseline, '--output', review,
    )
    assert verified.returncode == 0, verified.stderr
    assert json.loads(review.read_text(encoding='utf-8'))[
        'expected_emergency_halt_appended'
    ] is True


@pytest.mark.parametrize(('mutation', 'expected_code'), (
    (
        "UPDATE configuration SET value='2600' WHERE key='paper_budget';"
        "INSERT INTO audit_events(time,event) VALUES(103,'emergency_halt')",
        'CONFIGURATION_CHANGED',
    ),
    (
        "UPDATE tier_permissions SET enabled=1 WHERE tier='terrestrial';"
        "INSERT INTO audit_events(time,event) VALUES(103,'emergency_halt')",
        'TIER_PERMISSIONS_CHANGED',
    ),
    (
        "UPDATE audit_events SET event='portal_paused' WHERE id=1;"
        "INSERT INTO audit_events(time,event) VALUES(103,'emergency_halt')",
        'AUDIT_PREFIX_CHANGED',
    ),
    (
        "INSERT INTO audit_events(time,event) VALUES(103,'portal_paused')",
        'EXPECTED_EMERGENCY_HALT_MISSING',
    ),
    (
        "INSERT INTO audit_events(time,event) VALUES(103,'emergency_halt');"
        "INSERT INTO audit_events(time,event) VALUES(104,'emergency_halt')",
        'UNEXPECTED_AUDIT_COUNT',
    ),
))
def test_saved_setup_review_rejects_mutated_setup_or_unexpected_audit(
        tmp_path, mutation, expected_code):
    database = tmp_path / 'portal_settings.sqlite3'
    baseline = tmp_path / 'saved-setup-baseline.json'
    review = tmp_path / 'saved-setup-review.json'
    _saved_setup(database)
    captured = _run('capture', '--database', database, '--output', baseline)
    assert captured.returncode == 0, captured.stderr
    with sqlite3.connect(database) as db:
        db.executescript(mutation)

    verified = _run(
        'verify', '--database', database, '--baseline', baseline, '--output', review,
    )
    assert verified.returncode == 2
    assert verified.stderr == f'WINDOWS_SAVED_SETUP_REVIEW_FAILED:{expected_code}\n'
    assert not review.exists()
