"""Keep every test away from the real Zib: this runs before any zib module works out where its files live."""
import os
import tempfile

os.environ["ZIB_HOME"] = tempfile.mkdtemp(prefix="zib-tests-")
