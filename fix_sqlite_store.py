#!/usr/bin/env python3
"""
Fix for SqliteStore in-memory database initialization on Windows.

The issue: `file:jarvis-mem-{uuid}?mode=memory&cache=shared` URI doesn't work reliably on Windows.
The fix: Use a temporary file for tests instead of in-memory, or fix the shared memory connection.

Run this script to apply the fix automatically.
"""

import re
from pathlib import Path

STORAGE_PY = Path("backend/jarvis/storage.py")
API_PY = Path("backend/jarvis/api.py")

def fix_storage_py():
    """Fix SqliteStore to use temp file for tests instead of in-memory."""
    content = STORAGE_PY.read_text(encoding="utf-8")
    
    # Fix 1: Replace the in-memory URI logic with temp file for tests
    old_init = '''    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        # A shared in-memory database lives while at least one connection does: hold one.
        self._keep: sqlite3.Connection | None = None
        if str(path) == ":memory:":
            self.path = Path(f"file:jarvis-mem-{uuid4().hex}?mode=memory&cache=shared")
            self._keep = _connect(self.path)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)'''
    
    new_init = '''    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        # A shared in-memory database lives while at least one connection does: hold one.
        self._keep: sqlite3.Connection | None = None
        if str(path) == ":memory:":
            # Use a temporary file instead of in-memory URI for Windows compatibility.
            # The temp file is deleted on close().
            import tempfile
            self._temp_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
            self._temp_file.close()
            self.path = Path(self._temp_file.name)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)'''
    
    content = content.replace(old_init, new_init)
    
    # Fix 2: Add cleanup in close() for temp file
    old_close = '''    def close(self) -> None:
        """Drop a :memory: store (its shared URI lives only as long as a connection)."""
        if self._keep is not None:
            self._keep.close()
            self._keep = None'''
    
    new_close = '''    def close(self) -> None:
        """Drop the store and clean up temp file if used."""
        if self._keep is not None:
            self._keep.close()
            self._keep = None
        # Clean up temporary file if we created one
        if hasattr(self, '_temp_file') and self._temp_file:
            try:
                import os
                os.unlink(self._temp_file.name)
            except OSError:
                pass
            self._temp_file = None'''
    
    content = content.replace(old_close, new_close)
    
    STORAGE_PY.write_text(content, encoding="utf-8")
    print("Fixed storage.py")

def fix_api_py():
    """Ensure api.py passes :memory: for tests and uses temp file path correctly."""
    content = API_PY.read_text(encoding="utf-8")
    
    # The api.py already passes :memory: for tests (line 215)
    # No change needed there - the fix is in storage.py
    
    # But verify the import is correct
    if "from .storage import SqliteStore" not in content:
        # Add import if missing
        import_section = "from .storage import SqliteStore\n"
        content = content.replace(
            "from .runs import TERMINAL_STATES, RunError, RunStore",
            "from .runs import TERMINAL_STATES, RunError, RunStore\nfrom .storage import SqliteStore"
        )
        print("Added SqliteStore import to api.py")
    else:
        print("SqliteStore import already present in api.py")
    
    API_PY.write_text(content, encoding="utf-8")

def run_tests():
    """Run the test suite to verify the fix."""
    import subprocess
    import os
    
    env = os.environ.copy()
    env["JARVIS_DEV"] = "1"
    
    result = subprocess.run(
        [r".\.venv\Scripts\python.exe", "-m", "pytest", "-q", "--tb=short"],
        cwd=r"C:\Users\sbdhk\Downloads\JARVIS",
        env=env,
        capture_output=True,
        text=True,
        timeout=120
    )
    
    print("STDOUT:", result.stdout[-2000:])
    print("STDERR:", result.stderr[-2000:])
    print(f"Return code: {result.returncode}")
    return result.returncode == 0

if __name__ == "__main__":
    print("Applying SqliteStore fix for Windows...")
    fix_storage_py()
    fix_api_py()
    print("\nRunning tests to verify fix...")
    success = run_tests()
    if success:
        print("\nALL TESTS PASS - Fix successful!")
    else:
        print("\nTests still failing - manual intervention needed")
        exit(1)