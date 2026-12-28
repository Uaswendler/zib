from zib.security import (Check, Intrusion, Watchguard, parse_bitlocker, parse_defender, parse_firewall,
                          parse_rdp, parse_updates, parse_uac, suspicious_process)


def test_parse_defender_all_good_is_ok():
    c = parse_defender({"AntivirusEnabled": True, "RealTimeProtectionEnabled": True, "AntivirusSignatureAge": 0})
    assert c.status == "ok"


def test_parse_defender_real_time_off_warns():
    c = parse_defender({"AntivirusEnabled": True, "RealTimeProtectionEnabled": False, "AntivirusSignatureAge": 0})
    assert c.status == "warn" and "real-time" in c.detail.lower()


def test_parse_defender_stale_signatures_warn():
    c = parse_defender({"AntivirusEnabled": True, "RealTimeProtectionEnabled": True, "AntivirusSignatureAge": 30})
    assert c.status == "warn" and "30" in c.detail


def test_parse_defender_missing_data_is_unknown():
    assert parse_defender({}).status == "unknown"


def test_parse_firewall_all_on_is_ok():
    c = parse_firewall([{"Name": "Domain", "Enabled": True}, {"Name": "Public", "Enabled": True}])
    assert c.status == "ok"


def test_parse_firewall_one_profile_off_warns_and_names_it():
    c = parse_firewall([{"Name": "Domain", "Enabled": True}, {"Name": "Public", "Enabled": False}])
    assert c.status == "warn" and "Public" in c.detail


def test_parse_uac_on_and_off():
    assert parse_uac("1").status == "ok"
    assert parse_uac("0").status == "warn"
    assert parse_uac("").status == "unknown"


def test_parse_rdp_denied_is_ok_open_is_warn():
    assert parse_rdp("1").status == "ok"            # fDenyTSConnections=1 means RDP denied
    assert parse_rdp("0").status == "warn"


def test_parse_updates_counts():
    assert parse_updates("0").status == "ok"
    assert parse_updates("3").status == "warn"
    assert parse_updates("").status == "unknown"
    assert parse_updates("nonsense").status == "unknown"


def test_parse_bitlocker_states():
    assert parse_bitlocker("1").status == "ok"
    assert parse_bitlocker("On").status == "ok"
    assert parse_bitlocker("0").status == "warn"
    assert parse_bitlocker("").status == "unknown"   # access denied for a non-admin


def test_suspicious_process_flags_temp_and_downloads():
    assert suspicious_process("x.exe", r"C:\Users\A\AppData\Local\Temp\x.exe") is True
    assert suspicious_process("y.exe", r"C:\Users\A\Downloads\y.exe") is True


def test_suspicious_process_leaves_normal_programs_alone():
    assert suspicious_process("chrome.exe", r"C:\Program Files\Google\Chrome\chrome.exe") is False
    assert suspicious_process("weird", "") is False   # no path known -> not flagged


def test_watchguard_first_scan_is_only_a_baseline():
    state = {"ports": {80}, "procs": {1: ("init", "/usr/bin/init")}}
    w = Watchguard(list_ports=lambda: set(state["ports"]), list_procs=lambda: dict(state["procs"]))
    assert w.scan() == []


def test_watchguard_flags_a_new_listening_port():
    state = {"ports": {80}, "procs": {}}
    w = Watchguard(list_ports=lambda: set(state["ports"]), list_procs=lambda: dict(state["procs"]))
    w.scan()
    state["ports"] = {80, 4444}
    alerts = w.scan()
    assert any("4444" in a for a in alerts)


def test_watchguard_flags_a_sketchy_new_process_but_not_a_normal_one():
    state = {"ports": set(), "procs": {1: ("init", "/usr/bin/init")}}
    w = Watchguard(list_ports=lambda: set(state["ports"]), list_procs=lambda: dict(state["procs"]))
    w.scan()
    state["procs"][2] = ("evil.exe", r"C:\Users\A\AppData\Local\Temp\evil.exe")
    state["procs"][3] = ("chrome.exe", r"C:\Program Files\chrome.exe")
    alerts = w.scan()
    assert any("evil.exe" in a for a in alerts)
    assert not any("chrome.exe" in a for a in alerts)


def test_intrusion_first_scan_is_only_a_baseline():
    state = {"usb": {"0:Kingston"}, "users": {"Albert"}}
    i = Intrusion(list_usb=lambda: set(state["usb"]), list_users=lambda: set(state["users"]))
    assert i.scan() == []


def test_intrusion_flags_a_new_drive_and_a_new_account():
    state = {"usb": set(), "users": {"Albert"}}
    i = Intrusion(list_usb=lambda: set(state["usb"]), list_users=lambda: set(state["users"]))
    i.scan()
    state["usb"] = {"1:SanDisk Cruzer"}
    state["users"] = {"Albert", "hacker"}
    alerts = i.scan()
    assert any("SanDisk Cruzer" in a for a in alerts)
    assert any("hacker" in a for a in alerts)
