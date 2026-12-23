"""The database, on a system that allows few open files, as Windows does."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_open_file_limit_is_raised():
    """In a fresh process, started with a low limit where the system allows it."""
    code = (
        "import sys\n"
        "if sys.platform != 'win32':\n"
        "    import resource\n"
        "    hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]\n"
        "    resource.setrlimit(resource.RLIMIT_NOFILE, (512, hard))\n"
        "from app.store import open_database\n"
        "from chromadb.api.rust import RustBindingsAPI\n"
        "from chromadb.config import Settings, System\n"
        "print(System(Settings()).instance(RustBindingsAPI).hnsw_cache_size)\n"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert int(done.stdout.split()[-1]) >= 400
