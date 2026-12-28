# Vendored updater

`portfolio_update.py` is an unmodified copy of the portfolio updater's canonical helper (standard version 1.0). The installer reuses its limits, name rules, duplicate-key check and error type. Tests run the same signed fixtures through this file's OpenSSL verifier and the installer's own verifier, so both must agree.

Do not edit this copy. Change the canonical source, then replace this file with the reviewed result. `test_packages.py` pins its SHA-256, so an accidental edit fails the tests.
