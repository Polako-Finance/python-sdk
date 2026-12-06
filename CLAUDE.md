# CLAUDE.md — python-sdk

This is the **python-sdk** — the public Python SDK (`polako-finance` on PyPI) for merchant payment integrations with the Polako Finance platform.

## Platform Context

This module is part of the **Polako Finance** platform.

- **Current state**: [../../documentation/current-state/architecture/overview.md](../documentation/current-state/architecture/overview.md)
- **Target state**: [../../documentation/target-state/architecture/overview.md](../documentation/target-state/architecture/overview.md)
- **Platform CLAUDE.md**: [../../CLAUDE.md](../CLAUDE.md)
- **Module docs**: [documentation/ARCHITECTURE.md](documentation/ARCHITECTURE.md) | [documentation/DECISIONS.md](documentation/DECISIONS.md) | [documentation/STATUS.md](documentation/STATUS.md)

## Common Commands

```bash
make install          # poetry install (SDK) + poetry -C tests install (tests)
make test             # poetry -C tests run pytest (tests are a separate Poetry project in tests/)
make lint             # black, isort, flake8, mypy
make build            # poetry build
```

## Code Conventions

- **Python**: 3.10+ (broad compatibility for consumers)
- **Line length**: 128 characters
- **Formatting**: Black + isort (profile=black)
- **Type checking**: mypy (Python 3.11 target)
- **Async-first**: httpx with context manager pattern
- **Tests**: data comes from `tests/generators.py` and `tests/factories.py` (`make_*(**overrides)` returns fresh randomized data, a test overrides only what it checks), no literals, except values that are pinned on purpose: the real hosts of the environments, the empty or zero value that is the case under test, and protocol codes (the reason codes of TLS errors) that a retry test names in a table of its own; dates from `now()`.

## Key Context

- HMAC-SHA256 signature authentication (not Bearer tokens)
- Targets payment-gateway endpoints (minimal migration impact)
- Currencies: RSD (default), RUB, EUR, USD | Languages: sr, en, ru
- PyPI package: `polako-finance` v0.3.0 in the repository (PyPI has v0.2.2 until the JavaScript SDK's
  `submitRegistrationForm` is on the production `sdk.js`)
