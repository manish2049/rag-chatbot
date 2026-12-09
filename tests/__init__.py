import atexit
import os
import shutil
import tempfile

# Tests never touch real data.
if "NOTEWISE_DATA_DIR" not in os.environ:
    os.environ["NOTEWISE_DATA_DIR"] = tempfile.mkdtemp(prefix="notewise-test-")
    atexit.register(shutil.rmtree, os.environ["NOTEWISE_DATA_DIR"], True)
