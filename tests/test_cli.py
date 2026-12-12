import json
import subprocess
import sys

from balsa_vectorize import __version__


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "balsa_vectorize", *args],
        capture_output=True,
        check=False,
        text=True,
    )


def test_version_is_json_with_package_version():
    result = run_cli("--version")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"version": __version__}


def test_unknown_command_fails_with_json_error():
    result = run_cli("no-such-command")
    assert result.returncode != 0
    err = json.loads(result.stdout)
    assert err["error"]["code"] == "unknown_command"
