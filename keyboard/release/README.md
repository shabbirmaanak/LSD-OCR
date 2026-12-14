# Releasing the Lisanly Keyboard

1. GitHub Actions builds `lisanly-keyboard-unsigned.apk` (pre-release `keyboard-preview`).
2. Sign it with the private key (kept outside this repo, with its password):
   `keyboard/release/sign.sh lisanly-keyboard-unsigned.apk lisanly-keyboard.apk /path/to/lisanly-release.jks`
3. Upload the signed `lisanly-keyboard.apk` to the release; the next CI run installs and opens it
   on an emulator as a check.

Every update must be signed with the same key and have a higher `versionCode`
(`keyboard/android/app/build.gradle`), or phones will refuse to update.
