# Privacy boundaries

The agent uses ~/.tokencost or TOKENCOST_HOME. Keep this directory outside
the repository, browser roots, backups shared with others and synced storage.
SQLite is plaintext. Use disk encryption and user-only permissions. Windows
relies on inherited profile ACLs. The agent never requests provider API keys.

Default records include timestamps, pseudonymous session IDs, labels,
token and cost metrics, method, status, latency and SHA-256 fingerprints.
A Git index additionally caches relative paths, symbol names and line ranges.
Prompt prefix analysis saves ordered hashes only. Hashes are linkable.
Session readers parse local logs in memory. Explicit recovery opt-in stores
originals unencrypted until expiry. TokenCost excludes common credential
patterns, sensitive file paths, ignored files and symlinks. This is best
effort. Never send secrets to the optimizer or label fields. Third-party
adapters run under the local account and are not isolation sandboxes.

The optional listener binds only 127.0.0.1:8878. A long random bearer key
is required and browser access additionally requires an exact allowed origin.
Sync is off by default. Only trust origins whose scripts you control. The
dashboard reads metadata including project and session labels into memory.
History downloads exclude recovery keys, paths, original payloads and
fingerprints. Live Optimization uses no browser storage. Legacy calculator
features may have different storage policies. Existing port 8877 uses its
own origin and header checks, not this agent's pairing key.

Set retention_days from 1 to 3650. Default 30. Expiry runs on store open and
reporting. Stop collection before running tokencost clear --yes to clear
events, indexes, fingerprints, recoveries and the benchmark summary. This
does not clear exported reports, source logs or external tool caches.
To rotate access stop the agent, securely remove only its key file and run
init again. Pair again after restarting. Never paste a key into chat.
