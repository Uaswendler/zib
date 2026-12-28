from zib.hotkeys import WM_HOTKEY, Hotkeys


def _hotkeys(register=lambda *a: True, unregister=lambda *a: None):
    return Hotkeys(0, register=register, unregister=unregister)


def test_add_registers_and_binds_an_action():
    calls, fired = [], []
    hk = _hotkeys(register=lambda *a: (calls.append(a), True)[1])
    assert hk.add("ctrl+alt+z", lambda: fired.append("z"))
    assert len(calls) == 1
    hid = next(iter(hk._actions))
    assert hk._fire(WM_HOTKEY, hid)
    assert fired == ["z"]


def test_fire_ignores_wrong_message_and_unknown_id():
    fired = []
    hk = _hotkeys()
    hk.add("ctrl+alt+m", lambda: fired.append("m"))
    hid = next(iter(hk._actions))
    assert not hk._fire(0x0001, hid)      # not a hotkey message
    assert not hk._fire(WM_HOTKEY, 9999)  # no such hotkey
    assert fired == []


def test_add_fails_when_windows_refuses_the_hotkey():
    hk = _hotkeys(register=lambda *a: False)
    assert not hk.add("ctrl+alt+z", lambda: None)
    assert hk._actions == {}


def test_add_rejects_a_bad_combo_without_touching_windows():
    calls = []
    hk = _hotkeys(register=lambda *a: (calls.append(a), True)[1])
    assert not hk.add("ctrl+alt+##", lambda: None)
    assert calls == []


def test_close_unregisters_every_hotkey():
    removed = []
    hk = _hotkeys(unregister=lambda hwnd, hid: removed.append(hid))
    hk.add("ctrl+alt+z", lambda: None)
    hk.add("ctrl+alt+m", lambda: None)
    hk.close()
    assert len(removed) == 2 and hk._actions == {}


def test_add_first_uses_the_first_free_combo():
    taken = {"ctrl+alt+z"}
    hk = _hotkeys(register=lambda hwnd, hid, flags, vk: True)
    # simulate the first being taken by making add fail for it
    real_add = hk.add
    hk.add = lambda combo, action: False if combo in taken else real_add(combo, action)
    chosen = hk.add_first(["ctrl+alt+z", "ctrl+alt+k"], lambda: None)
    assert chosen == "ctrl+alt+k"


def test_add_first_returns_none_when_all_taken():
    hk = _hotkeys(register=lambda *a: False)
    assert hk.add_first(["ctrl+alt+z", "ctrl+alt+m"], lambda: None) is None
