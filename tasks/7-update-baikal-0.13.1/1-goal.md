# Goal

## Command

- update baikal version to 13.1

## Goal

Update the bundled Baïkal application from `0.12.1` to `0.13.1`, including its Dockerfile version and verified release-asset SHA-256, and keep the project's documented and tested version references consistent.

## Suggestions

- User wrote `13.1`; upstream tag is `0.13.1`.
- Upstream `0.13.1` asset SHA-256 is `c24875733394dcf4f2f95bb18dac0e9eacc4392082e1960f08122c18304ccd56`.
- Likely touch points: `Dockerfile`, `README.md`, `tests/test_bash_release.py`, and a new project release note.
- Project `VERSION` is `0.4.0`; a Baïkal update with no breaking interface suggests project `0.5.0`.
- Upstream `0.13.0` notes warn users to back up before upgrading; mention this in release notes for operators.
- Build and smoke-test the new image locally before publishing. Do not change the existing Compose deployment pin.
