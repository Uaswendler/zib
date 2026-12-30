"""The installer's choices and steps, without installing anything."""
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from zib import ears, paths

REPO = Path(__file__).resolve().parent.parent
POWERSHELL = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
pytestmark = pytest.mark.skipif(not POWERSHELL.exists(), reason="needs Windows PowerShell")


def run(*options):
    done = subprocess.run([str(POWERSHELL), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(REPO / "setup.ps1"), *options],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.mark.parametrize("card, model", [
    ("RTX 4090,24564", "qwen3.6:35b-a3b"), ("RTX 5080,16303", "qwen3.5:9b"), ("RTX 3060,12288", "qwen3.5:9b"),
    ("RTX 3080,10240", "qwen3.5:9b"), ("RTX 4060,8188", "qwen3.5:9b"), ("RTX 2060,6144", "qwen3.5:4b"),
    ("GTX 1650,4096", "qwen3.5:4b"), ("none,0", "qwen3.5:4b")])
def test_picks_a_brain_that_fits_the_card(card, model):
    plan = json.loads(run("-PlanOnly", "-PretendCard", card))
    assert plan["model"] == model and plan["speech"] == "cpu" and plan["home"].endswith("Zib")


def test_a_chosen_model_wins():
    plan = json.loads(run("-PlanOnly", "-PretendCard", "RTX 4060,8188", "-Model", "gemma4:e2b"))
    assert plan["model"] == "gemma4:e2b"


def _old_install(home, model="gemma4:12b", speech="gpu"):
    (home / "zib").mkdir(parents=True)
    for name in ("watchdog.py", "paths.py"):
        (home / "zib" / name).write_text("")
    (home / "start-zib.cmd").write_text(f'if not defined ZIB_MODEL set "ZIB_MODEL={model}"\nif not defined ZIB_SPEECH set "ZIB_SPEECH={speech}"\n')


def test_an_update_keeps_what_was_chosen_unless_told_otherwise(tmp_path):
    _old_install(tmp_path)
    plan = json.loads(run("-PlanOnly", "-ZibHome", str(tmp_path), "-PretendCard", "RTX 4060,8188"))
    assert (plan["model"], plan["speech"]) == ("gemma4:12b", "gpu")
    plan = json.loads(run("-PlanOnly", "-ZibHome", str(tmp_path), "-Model", "qwen3.5:4b", "-Speech", "cpu"))
    assert (plan["model"], plan["speech"]) == ("qwen3.5:4b", "cpu")


def test_updates_his_own_folder(tmp_path):
    _old_install(tmp_path)
    assert "WRITE start-zib.cmd" in run("-DryRun", "-ZibHome", str(tmp_path))


@pytest.mark.parametrize("inside", [("thesis.docx",), ("watchdog.py", "paths.py", ".git")])
def test_never_writes_over_a_folder_that_is_not_his(tmp_path, inside):
    (tmp_path / "zib").mkdir()
    for name in inside:
        (tmp_path / "zib" / name).write_text("")
    _refuses(tmp_path)


@pytest.mark.parametrize("home", [REPO, REPO.parent])
def test_never_writes_over_the_folder_it_runs_from(home):
    if home == REPO.parent and REPO.name.lower() != "zib":
        pytest.skip("only matters when the clone is called zib")
    _refuses(home)


def _refuses(home):
    done = subprocess.run([str(POWERSHELL), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(REPO / "setup.ps1"), "-DryRun",
                           "-ZibHome", str(home)], capture_output=True, text=True, timeout=60)
    assert done.returncode != 0 and "RUN" not in done.stdout and "something else" in " ".join(done.stderr.split())


def test_reads_the_real_card():
    plan = json.loads(run("-PlanOnly"))
    assert plan["card"] and plan["card_mb"] >= 0


def test_a_dry_run_does_every_step_in_order_and_touches_nothing(tmp_path):
    home = tmp_path / "My Zib"
    out = run("-DryRun", "-ZibHome", str(home), "-PretendCard", "RTX 4060,8188")
    steps = ["uv installer", f"copy {REPO / 'zib'} to {home / 'zib'}", "--python 3.11", "requirements.txt", "C++ files", "playwright install chromium",
             "'base.en'", "torch==2.11.0+cpu", "requirements-tts.txt", "kokoro_worker.py --download", "Ollama installer", "ollama pull qwen3.5:9b", "say hi to qwen3.5:9b",
             "import zib.app", "WRITE start-zib.cmd"]
    places = [out.index(step) for step in steps]
    assert places == sorted(places) and not home.exists()
    launcher = out[places[-1]:]
    assert "ZIB_MODEL=qwen3.5:9b" in launcher and "ZIB_CAREFUL=1" in launcher and "ZIB_SPEECH=cpu" in launcher and str(home) not in launcher


def test_speech_on_the_card_gets_the_nvidia_build(tmp_path):
    out = run("-DryRun", "-ZibHome", str(tmp_path / "z"), "-Speech", "gpu", "-PretendCard", "RTX 4090,24564")
    assert "ZIB_CAREFUL=0" in out and "torch==2.11.0+cu128" in out and "'small.en'" in out and "ZIB_SPEECH=gpu" in out


@pytest.mark.parametrize("name", ["setup.ps1", "install.ps1"])
def test_scripts_are_plain_ascii(name):
    (REPO / name).read_text(encoding="ascii")  # Windows PowerShell misreads anything else


def test_the_readme_gives_the_real_install_line():
    line = re.search(r"irm https://\S+ \| iex", (REPO / "install.ps1").read_text(encoding="ascii"))[0]
    assert line in (REPO / "README.md").read_text(encoding="utf-8")


def test_hearing_on_the_processor_never_tries_the_card(monkeypatch):
    import faster_whisper
    made = []
    monkeypatch.setattr(ears, "SPEECH_ON_CPU", True)
    monkeypatch.setattr(faster_whisper, "WhisperModel", lambda name, **options: made.append((name, options["device"])))
    ears.load_model()
    assert made == [("base.en", "cpu")]


def test_ollama_is_found_somewhere():
    assert paths.OLLAMA_EXE.name.lower().startswith("ollama")
