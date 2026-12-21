"""Local application overrides; the audited YAML stays readable and versioned."""
from copy import deepcopy
import json
from pathlib import Path
import os
import tempfile

import yaml


def read_json(path, default=None):
    path = Path(path)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else deepcopy(default)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name + '.', suffix='.tmp')
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def load_config(path='config.yaml'):
    path = Path(path)
    config = yaml.safe_load(path.read_text(encoding='utf-8'))
    overrides = read_json(path.parent / 'data/app-settings.json', {})
    for section in ('verification', 'discovery'):
        config.setdefault(section, {}).update(overrides.get(section, {}))
    config.setdefault('application', {}).update(overrides.get('application', {}))
    if 'inputs' in overrides:
        config['discovery']['inputs'] = [item for item in overrides['inputs'] if item.get('enabled', True)]
    return config
