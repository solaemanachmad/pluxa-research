# Pluxa QA

Run from a clean, isolated checkout with Python 3.10 or later:

```sh
python -m pip install -r hub/requirements.txt pytest pytest-asyncio
python -m qa.agent --report qa-report.json
```

The agent checks syntax and runs the repository regression suite. A failing check
returns exit code 1. It does not submit research jobs or call AI models itself.
Run only trusted tests in an ephemeral environment without production secrets,
mounted production data or provider credentials. Environment filtering is not
a sandbox; tests execute code and can access the host filesystem and network.

Before merge, review the report, run the suite on Linux and Windows, and verify
worker authorization and job ownership separately. Do not deploy from this
feature branch.
