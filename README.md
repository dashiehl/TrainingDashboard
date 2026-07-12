# Training Dashboard

A local, offline-first desktop app that shows your training plan for the day, compares it against your actual Garmin activity (and optionally Hevy strength workouts), and tracks stats/PRs over your full history.

## Setup

1. Create and activate a virtualenv, then install dependencies:
   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your real values:
   ```
   copy .env.example .env
   ```
   ```
   GARMIN_EMAIL=you@example.com
   GARMIN_PASSWORD=your-garmin-password
   HEVY_API_KEY=your-hevy-pro-api-key   # optional -- omit if you don't use Hevy
   ```
   **Never commit `.env`.** It's already in `.gitignore`. `.env` is only a first-run convenience: on first launch, if these values are present and nothing is saved yet, they're copied once into your OS keyring (Windows Credential Manager / macOS Keychain / Secret Service on Linux), which is where the app actually reads credentials from afterward. You can also skip `.env` entirely and enter credentials directly in the app's Settings screen.
3. Set your training plan file path in Settings (defaults to `~/training-plan.json`; see `samples/training-plan.sample.json` for the expected format).

## Running (development)

```
flet run main.py
```

This launches the app in Flet's desktop dev mode -- no Flutter SDK required.

## Building a standalone executable

Producing an installable `.exe` via `flet build windows` requires additional local tooling that isn't needed just to run the app:
- Visual Studio 2022+ with the "Desktop development with C++" workload
- The Flutter SDK (auto-downloaded on first build if not already on your PATH)
- Windows Developer Mode enabled (`start ms-settings:developers`) for symlink support

Once that's installed:
```
flet build windows
```

## Security notes

- Garmin's account credentials and the Hevy API key are never hardcoded and never written to `config.json`. They live in the OS keyring once entered (via `.env` seeding or the Settings screen).
- The local SQLite activity database and the Garmin session-token cache live under `~/.training-dashboard/` and are gitignored.
- Before pushing this repo anywhere public, double-check `.env` isn't tracked (`git status`) and consider running a secrets scanner such as [`gitleaks`](https://github.com/gitleaks/gitleaks) or [`git-secrets`](https://github.com/awslabs/git-secrets) over the working tree and history.
- Garmin access here goes through the unofficial [`python-garminconnect`](https://github.com/cyberjunky/python-garminconnect) library (Garmin has no public consumer API), which can break if Garmin changes its backend; sync failures are handled defensively and surfaced in the UI rather than crashing the app. Hevy's API requires a Hevy Pro subscription.
