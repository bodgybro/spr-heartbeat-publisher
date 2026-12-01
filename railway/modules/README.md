# Railway updater modules (migration v1)

The production updater's private source is assembled once from its existing deployed bundle and pinned legacy migration inputs. The new startup loader executes verified named source modules in the original statement order, using the existing shared namespace. This preserves the legacy globals, callbacks, thread startup order and captured function aliases while avoiding repeated patch replay on normal restarts.

Private release location: /data/railway-modules-v1. The module manifest stores SHA-256 digests and ordered source segments. It is not a credential store. Source and user data must not be exported to this public repository. The prior deployment and original bundle are kept for rollback.

Maintained source: spr_indexing.py (direct original-PDF index builder orchestration); roc_browser_lifecycle.txt (fresh per-date ROC browser lifecycle). Canonical JavaScript builder: private spr-search-deploy repository, deploy/rc186-build-real-spr-index.mjs. Exact builder bytes are installed via separate Railway variables, leaving old builder variables available for rollback. A fully independent package with explicit imports is a later refactor; v1 is a source-module migration, not a rewrite of interdependent scheduler globals.

Verification: module compile, lossless order/digest, ROC lock scope and index-wrapper regression, actual live PDF source SHA checks and browser cache round-trip, both-site publication. A running service alone is not proof of a successful index.

## Production restart after migration
The maintained restart entrypoint is `start.sh`. It unpacks the existing private runtime bundle for its original supporting files, verifies the previously migrated module release, installs its module loader and assets, and starts the updater. No legacy patch downloads or executions occur. If the verified module release is absent, startup fails visibly instead of silently reverting to a patched updater. The original startup configuration remains available in the prior deployment for explicit recovery. Do not erase the persistent volume.
