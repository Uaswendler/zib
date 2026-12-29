from pathlib import Path

from zib import paths


def test_tests_never_use_the_real_install():
    assert paths.HOME.name.startswith("zib-tests-")
    assert Path(r"C:\AI\zib") not in paths.STOP_FLAG.parents
