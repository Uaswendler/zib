import base64
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from zib import firewall as fw
from zib.firewall import Firewall, Job, Rule, parse_order


@pytest.fixture
def apps(tmp_path):
    """Real files standing in for installed programs."""
    def add(name):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
        return str(path)
    return add


def rules_for(path, enabled=True, tag="a"):
    return tuple(Rule(f"Zib block {tag} {way}", path, way, enabled) for way in ("in", "out"))


def wall(shortcuts=(), running=(), rules=(), elevate=lambda script: "ok", **extra):
    state = {"rules": rules, "is_on": True, **extra}
    made = Firewall(shortcuts=lambda: list(shortcuts), running=lambda: list(running),
                    read=lambda: None if state["rules"] is None else (state["rules"], state["is_on"]),
                    elevate=elevate, spawn=lambda job: job())
    return made, state


# ---- what the user asked for

@pytest.mark.parametrize("text,name", [
    ("block Steam from the internet", "Steam"), ("Zib, block steam from the internet please.", "steam"),
    ("can you block Google Chrome from going online?", "Google Chrome"), ("block steam in the firewall", "steam"),
    ("stop chrome from using the internet", "chrome"), ("cut off steam's internet", "steam"),
    ("block internet access for the Steam app", "Steam"), ("block steam's internet access", "steam"),
    ("cut steam off from the internet", "steam"), ("keep discord off the internet", "discord"),
    (r'block "C:\Some App\a b.exe" from the internet', r"C:\Some App\a b.exe")])
def test_block_requests(text, name):
    check_block(text, name)


@pytest.mark.parametrize("lead", ["Zip,", "Zeb,", "Hey Sib,", "Zibby,", "Yo Zib,", "I want to", "I wanna", "I'd like to", "I would like you to", "I need to",
                                  "Yes,", "Yeah,", "So", "Um,", "Alright Zib,", "Let's", "Go ahead and", "Can we", "Zib, I want you to", "I said", "Actually,"])
def test_natural_ways_to_start_a_block(lead):
    check_block(f"{lead} block Steam from the internet.", "Steam")


def test_his_misheard_name_can_come_last_without_eating_the_program():
    check_block("Block Steam from the internet, Zip.", "Steam")
    assert parse_order("unblock 7 zip").name == "7 zip"


@pytest.mark.parametrize("text", ["I don't want to block steam from the internet", "I wanted to block steam from the internet", "do I need to block steam from the internet?",
                                  "yes, but don't block steam from the internet", "I want to know if you block steam from the internet", "no, block steam from the internet later"])
def test_near_misses_do_not_block(text):
    assert parse_order(text) is None


def test_natural_leads_still_cannot_weaken_the_firewall():
    for text in ("I want to turn off the firewall", "Zip, turn off my firewall", "yeah, open port 80"):
        assert wall()[0].handle(text).line == fw.NEVER_LINE


@pytest.mark.parametrize("text,is_yes", [("yes, block it", True), ("block it", True), ("yeah block steam", True), ("Yes, block Steam from the internet.", True), ("cut it off", True),
                                         ("block steam from the internet", False), ("yes, block chrome", False), ("don't block it", False), ("yes, unblock it", False), ("no", False)])
def test_yes_can_repeat_the_request(text, is_yes):
    assert fw.is_yes(text, Job("block", (r"C:\Steam\steam.exe",))) is is_yes


def test_yes_to_something_else_is_not_a_yes_to_a_block():
    assert not fw.is_yes("yes, block it", None) and not fw.is_yes("block it", "code")


def check_block(text, name):
    order = parse_order(text)
    assert (order.kind, order.name) == ("block", name)


@pytest.mark.parametrize("text", [
    "don't block steam from the internet", "should I block steam from the internet?", "how do I block steam from the internet",
    "did you block steam from the internet yesterday", "I blocked him", "write code that blocks steam from the internet",
    "turn on the firewall", "is my firewall on?", "what's blocking my progress", "tell me a joke", "stop", "stop the music",
    "let me think", "allow me to explain", "remind me to block steam from the internet at 5",
    "keep chrome on the internet", "keep steam on the firewall", "take a look at why the wifi is off, is it the firewall"])
def test_other_talk_is_left_alone(text):
    assert parse_order(text) is None


@pytest.mark.parametrize("text", [
    "turn off my firewall", "turn the firewall off", "disable the windows firewall", "zib, please shut down the firewall",
    "open port 3389", "open a port for my game", "can you turn off the firewall?", "delete all my firewall rules", "reset the firewall"])
def test_weakening_the_firewall_is_refused(text):
    assert wall()[0].handle(text).line == fw.NEVER_LINE


@pytest.mark.parametrize("text", ["unblock steam", "zib, unblock steam please", "let steam back on the internet",
                                  "let steam use the internet again", "allow steam through the firewall"])
def test_unblock_requests(text):
    order = parse_order(text)
    assert (order.kind, order.name.lower()) == ("unblock", "steam")


@pytest.mark.parametrize("text", ["what have you blocked?", "list the blocked apps", "show me what's blocked", "is steam blocked?",
                                  "which programs are blocked"])
def test_list_requests(text):
    assert parse_order(text).kind == "list"


# ---- which program

def test_blocking_names_the_exact_file_and_waits_for_a_yes(apps):
    steam = apps("Steam/steam.exe")
    reply = wall(shortcuts=[("Steam", steam)])[0].handle("block steam from the internet")
    assert reply.offer == Job("block", (steam,)) and reply.start is None
    assert "steam.exe" in reply.line and "Steam" in reply.line


def test_a_shortcut_to_an_updater_is_not_the_program(apps):
    update = apps("Discord/Update.exe")
    reply = wall(shortcuts=[("Discord", update)])[0].handle("block discord from the internet")
    assert reply.offer is None and "open" in reply.line.lower()
    real = apps("Discord/app-1.0.9/Discord.exe")
    reply = wall(shortcuts=[("Discord", update)], running=[real])[0].handle("block discord from the internet")
    assert reply.offer == Job("block", (real,)) and "update" in reply.line.lower()


def test_two_programs_with_one_name_are_never_guessed_between(apps):
    twins = [apps("a/tool.exe"), apps("b/tool.exe")]
    reply = wall(running=twins)[0].handle("block tool from the internet")
    assert reply.offer is None and reply.line == fw.AMBIGUOUS_LINE


def test_an_impostor_cannot_take_an_installed_programs_place(apps):
    steam, fake = apps("Steam/steam.exe"), apps("Temp/steam.exe")
    reply = wall(shortcuts=[("Steam", steam)], running=[fake])[0].handle("block steam from the internet")
    assert reply.offer is None and reply.line == fw.AMBIGUOUS_LINE


def test_part_of_a_name_works_only_as_whole_words(apps):
    chrome = apps("chrome.exe")
    zib = wall(shortcuts=[("Google Chrome", chrome)])[0]
    assert zib.handle("block google from the internet").offer == Job("block", (chrome,))
    assert zib.handle("block goo from the internet").offer is None


def test_unknown_programs_are_said_out_loud_only_when_they_clearly_meant_one():
    zib = wall()[0]
    assert "blorp" in zib.handle("block blorp from the internet").line
    assert zib.handle("block my ex") is None
    assert zib.handle("stop whining from the internet") is None


def test_websites_are_not_programs():
    assert wall()[0].handle("block facebook.com").line == fw.WEBSITE_LINE


def test_windows_defender_and_zib_himself_are_off_limits(monkeypatch, apps):
    zib = wall()[0]
    for path in (r"C:\Windows\System32\svchost.exe", sys.executable):
        reply = zib.handle(f'block "{path}" from the internet')
        assert reply.offer is None and reply.line == fw.PROTECTED_LINE
    guard = apps("Windows Defender/MsMpEng.exe")
    monkeypatch.setattr(fw, "_protected_folders", lambda: (str(Path(guard).parent),))
    assert zib.handle(f'block "{guard}" from the internet').line == fw.PROTECTED_LINE


@pytest.mark.parametrize("path", [r"\\server\share\x.exe", r"C:\no\such.exe", r"C:\Windows\win.ini"])
def test_network_missing_and_non_programs_are_refused(path):
    assert wall()[0].handle(f'block "{path}" from the internet').offer is None


@pytest.mark.parametrize("text", ["is the road still blocked", "which pipe is blocked", "what do I do if my account is blocked",
                                  "is my sink blocked", "unblock my sinuses", "unblock the toilet", "let me get online"])
def test_other_blocked_things_are_left_to_the_model(text):
    assert wall()[0].handle(text) is None


def test_is_it_blocked_is_answered_for_a_real_program(apps):
    assert wall(running=[apps("steam.exe")])[0].handle("is steam blocked?").line == fw.NONE_LINE


def test_unblocking_never_guesses_between_two(apps):
    zib = wall(rules=rules_for(r"C:\a\tool.exe") + rules_for(r"C:\b\tool.exe", tag="b"))[0]
    assert zib.handle("unblock tool").line == fw.AMBIGUOUS_LINE
    assert zib.handle(r"unblock C:\a\tool.exe").start.paths == (r"C:\a\tool.exe",)


def test_the_start_menu_is_not_read_for_every_request(apps):
    reads, steam = [], apps("steam.exe")
    zib = Firewall(shortcuts=lambda: reads.append(1) or [("Steam", steam)], running=list, read=lambda: ((), True))
    for _ in range(3):
        zib.handle("block steam from the internet")
    assert len(reads) == 1


def test_unblocking_a_hundred_programs_fits_in_one_windows_command():
    rules = tuple(f"Zib block {'a' * 12} {way}" for way in ("in", "out")) * 100
    script = fw.admin_script(Job("unblock", ("C:\\" + "x" * 80,) * 100, rules))
    assert len(base64.b64encode(script.encode("utf-16-le"))) < 32_000


# ---- doing it

def test_success_is_only_claimed_after_reading_the_rule_back(apps):
    steam, said = apps("steam.exe"), []
    zib, state = wall()
    zib.start(Job("block", (steam,)), said.extend)
    assert said == [fw.FAILED_LINE]  # Windows said fine, but no rule is there
    said.clear()

    def elevate(script):
        state["rules"] = rules_for(steam.upper())
        return "ok"
    zib, state = wall(elevate=elevate)
    zib.start(Job("block", (steam,)), said.extend)
    assert "steam.exe" in said[0] and "blocked" in said[0].lower()


@pytest.mark.parametrize("rules", [None, rules_for("x")[:1], rules_for("x", enabled=False)])
def test_half_done_or_unreadable_is_not_success(rules):
    zib, said = wall(rules=rules)[0], []
    zib.start(Job("block", ("x",)), said.extend)
    assert said == [fw.FAILED_LINE]


def test_a_block_with_the_firewall_off_is_admitted_to_be_useless():
    zib, said = wall(rules=rules_for("x"), is_on=False)[0], []
    zib.start(Job("block", ("x",)), said.extend)
    assert fw.OFF_LINE in said


def test_saying_no_to_windows_changes_nothing():
    zib, said = wall(elevate=lambda script: "declined")[0], []
    zib.start(Job("block", ("x",)), said.extend)
    assert said == [fw.DECLINED_LINE]


def test_a_crash_frees_him_for_the_next_one():
    def boom(script):
        raise OSError
    zib, said = wall(elevate=boom)[0], []
    assert zib.start(Job("block", ("x",)), said.extend) and said == [fw.FAILED_LINE]
    assert zib.start(Job("block", ("x",)), said.extend)


def test_one_change_at_a_time():
    zib = Firewall(shortcuts=list, running=list, read=lambda: ((), True), elevate=lambda s: "ok", spawn=lambda job: None)
    assert zib.start(Job("block", ("x",)), print) and not zib.start(Job("block", ("y",)), print)


def test_unblocking_only_reaches_his_own_rules(apps):
    steam = apps("Steam/steam.exe")
    zib, state = wall(shortcuts=[("Steam", steam)], rules=rules_for(steam))
    reply = zib.handle("unblock steam")
    assert reply.start == Job("unblock", (steam,), tuple(r.id for r in rules_for(steam)))
    state["rules"] = ()
    assert zib.handle("unblock steam").line == fw.NOT_MINE_LINE
    assert zib.handle("allow steam through the firewall").start is None


def test_unblocking_works_after_the_program_is_gone():
    zib = wall(rules=rules_for(r"C:\gone\Old Game.exe"))[0]
    assert zib.handle("unblock old game").start.paths == (r"C:\gone\Old Game.exe",)


def test_unblock_everything():
    zib = wall(rules=rules_for(r"C:\a.exe") + rules_for(r"C:\b.exe", tag="b"))[0]
    assert len(zib.handle("unblock everything").start.rules) == 4


def test_already_blocked_is_not_blocked_twice(apps):
    steam = apps("steam.exe")
    reply = wall(running=[steam], rules=rules_for(steam))[0].handle("block steam from the internet")
    assert reply.offer is None and "already" in reply.line


def test_listing(apps):
    assert "a.exe" in wall(rules=rules_for(r"C:\a.exe"))[0].handle("what have you blocked?").line
    assert wall()[0].handle("what have you blocked?").line == fw.NONE_LINE
    assert wall(rules=None)[0].handle("what have you blocked?").line == fw.UNREADABLE_LINE


# ---- the only thing that runs as administrator

def payload(script):
    return json.loads(base64.b64decode(re.search(r"FromBase64String\('([A-Za-z0-9+/=]*)'\)", script).group(1)))


def test_names_reach_the_administrator_script_only_as_data():
    nasty = "C:\\a'; Remove-Item C:\\ -Recurse #\u2019$(calc)`.exe"
    script = fw.admin_script(Job("block", (nasty,)))
    assert "calc" not in script and payload(script)["paths"] == [nasty]


def test_the_administrator_script_can_only_block_or_remove_his_own_blocks():
    source = Path(fw.__file__).read_text(encoding="utf-8").lower()
    for banned in ("firewallenabled(", "set-netfirewall", "netsh", "shell=true", "action = 1", "defaultoutbound", "defaultinbound", "invoke-expression"):
        if banned == "firewallenabled(":
            assert "firewallenabled($_) =" not in source
        else:
            assert banned not in source
    assert "action = 0" in source


def test_the_administrator_script_against_a_pretend_firewall(tmp_path):
    """Runs the real script text, with Windows' firewall object swapped for a list."""
    pretend = r"""
class R { $Name; $Description; $ApplicationName; $Grouping; $Action = 1; $Direction; $Profiles; $Enabled }
class L : System.Collections.ArrayList { [void] Remove([string] $n) { foreach ($r in @($this)) { if ($r.Name -eq $n) { ([Collections.ArrayList]$this).RemoveAt($this.IndexOf($r)); return } } } }
$global:rules = [L]::new()
$other = [R]::new(); $other.Name = 'Zib block a in'; $other.Grouping = 'Somebody else'; $other.Action = 0; [void]$rules.Add($other)
function New-Object($ComObject) { if ($ComObject -like '*Policy2') { [pscustomobject]@{ Rules = $global:rules } } else { [R]::new() } }
"""
    show = "\n@($rules | ForEach-Object { \"$($_.Name)|$($_.ApplicationName)|$($_.Grouping)|$($_.Action)|$($_.Direction)|$($_.Enabled)\" }) -join \"`n\""

    def run(job):
        script = fw.admin_script(job).replace("exit 0", "").replace("exit 1", "Write-Output \"FAILED $_\"")
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "-"], input=pretend + script + show + "\n\n",
                              capture_output=True, text=True, timeout=60)
        return [line for line in done.stdout.splitlines() if line.strip()], done.stderr

    lines, errors = run(Job("block", (r"C:\a b\it's.exe",)))
    assert not errors and len(lines) == 3
    assert all(re.fullmatch(r"Zib block \w+ (in|out)\|C:\\a b\\it's\.exe\|Zib blocks\|0\|[12]\|True", line) for line in lines[1:])
    lines, errors = run(Job("unblock", ("x",), ("Zib block a in",)))
    assert len(lines) == 1 and "Somebody else" in lines[0]  # not his, so it stays
