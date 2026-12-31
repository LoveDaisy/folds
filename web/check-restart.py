"""Check browser-emitted restart commands through the real CLI selection path.

uv run --locked python web/check-restart.py --report <browser/report.json> --out <new-dir>
Only the expensive solve is replaced; argparse, matrix and failed-source filtering run unchanged.
"""
import argparse
import json
from pathlib import Path
import shlex
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments.attachment import run


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    commands = json.loads(args.report.read_text())['restartCommands']
    results = {}

    def select(command, name):
        tokens = shlex.split(command)
        argv = tokens[tokens.index('experiments.attachment.run') + 1:]
        output = args.out / name
        argv[argv.index('--out') + 1] = str(output)
        selected = []

        def record(config, path, resume):
            selected.append({'case': path.name, 'resume': str(resume), 'seed': config.seed})
            return {'case': path.name}

        with patch.object(sys, 'argv', ['attachment.run', *argv]), patch.object(run, 'run_case', record):
            run.main()
        assert [r['case'] for r in selected] == [r['case'] for r in json.loads((output / 'index.json').read_text())['cases']]
        return selected

    for control, case, matrix in [('primary', 'F10-G05', 'v1'), ('mirror', 'F10-G05-mirror', 'controls-v1')]:
        selected = select(commands[control], control)
        assert len(selected) == 1, selected
        assert selected[0]['case'] == case, selected
        assert Path(selected[0]['resume']) == Path('experiments/attachment/data') / matrix / case
        results[control] = selected

    # Establish that the old mirror command really exercises the empty-selection defect.
    tokens = shlex.split(commands['mirror'])
    for flag in ['--matrix', '--case']:
        i = tokens.index(flag)
        del tokens[i:i + 2]
    assert select(shlex.join(tokens), 'old-mirror-negative-control') == []
    result = {'result': 'passed', 'commands': commands, 'selected': results, 'oldMirrorSelected': []}
    (args.out / 'report.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
