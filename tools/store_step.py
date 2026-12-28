"""Run one real store action for the browser tests and print the page's path."""

from dataclasses import replace
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import catalog
import host
from packages import Store

root, action, repo = sys.argv[1:]
package = catalog.find(repo).package
store = Store(Path(root), *host.detect_platform())
if action == "upgrade":  # The same reviewed files under a later version number.
    package = replace(package, version=package.version + " update test", revision=package.revision + 1)
print((store.rollback if action == "rollback" else store.install)(package).entry)
