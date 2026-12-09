"""Run the complete native-cache transaction and conflict cases in an empty temporary workspace directory."""
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guarded_trial as guard
import build_isolated_assets as stage


def refused(work):
    try:
        work()
    except RuntimeError as exc:
        return str(exc)
    raise AssertionError('Expected refusal')


def main():
    with tempfile.TemporaryDirectory(dir=stage.PROJECT.parent, prefix='.mifa_106329_guard_') as tmp:
        root = Path(tmp).resolve()
        game = root / 'game'
        baseline_receipt = stage.install(stage.ASSETS / 'initialize_resources.ps1', game)
        trial = guard.Trial(game, root / 'evidence', lambda: None)
        before = trial.fingerprints()
        trial.perform('backup')
        assert trial.fingerprints() == before
        trial.perform('install')
        trial.perform('verify')
        after = trial.fingerprints()
        for index in guard.INDEXES:
            path = trial.cache / index
            original = path.read_bytes()
            path.write_bytes(original + b' ')
            changed = trial.fingerprints()
            assert refused(lambda: trial.perform('rollback')).startswith('Cache changed after installation')
            assert trial.fingerprints() == changed
            path.write_bytes(original)
        original = trial.texture.read_bytes()
        trial.texture.write_bytes(original + b'x')
        changed = trial.fingerprints()
        assert refused(lambda: trial.perform('rollback')).startswith('Cache changed after installation')
        assert trial.fingerprints() == changed
        trial.texture.write_bytes(original)
        trial.perform('rollback')
        assert trial.fingerprints() == before
        trial.perform('rollback')
        assert trial.fingerprints() == before
        result = dict(scratch_baseline=baseline_receipt, scratch_modified=trial.state()['initializer'],
                      initial_fingerprints=before, installed_fingerprints=after, restored_fingerprints=trial.fingerprints(),
                      concurrent_edits_preserved=list(guard.INDEXES) + ['texture'], second_rollback_idempotent=True,
                      real_installation_accessed=False)
        (stage.HERE / '受控回滚预演.json').write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', 'utf8')
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
