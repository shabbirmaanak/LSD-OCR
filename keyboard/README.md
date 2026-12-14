# Lisanly Keyboard (Android)

A phone keyboard for Lisan al-Dawat that works like the laptop keyboard people already know.

## Layout

- **Same keys as the laptop.** Letters sit where the Windows "Arabic (101)" keyboard puts them
  (Q = ض, E = ث, H = ا, ; = ك ...). The small grey letter on each key is the laptop key.
- **Shift works like the laptop:** harakat (َ ً ُ ٌ ِ ٍ ْ ّ) and the same symbols.
- **Lisan letters, the Kanz way:** press the key twice, as with the Kanz fonts.
  ث ث = پ, ح ح = چ, ك ك = گ, ض ض = ٹ, ظ ظ = ه, and at the end of a word س س = ے, ط ط = ں.
  د + ٌ = ڈ, ر + ٌ = ڑ. Or hold a key: the blue letter in its corner pops up (ه gives ھ, ا gives اْ).
- The keyboard always writes real Unicode letters, never old Kanz codes, so text is right in every app.
- **EN** switches to an English QWERTY layer. Typing an English word there (airport) offers its
  Lisan spelling (ايئرپورٹ) in the bar above the keys.
- Hold the space bar to switch to another keyboard.

## Suggestions

The bar above the keys shows word completions while you type, and a red fix after a wrong word.
Only the one word being typed is sent to `https://tools.iqrapedia.in/api/lisanly/suggest`; the
word list stays on the server. Passwords, number fields and incognito typing are never sent.
If the server does not have `/api/lisanly/suggest` yet, the keyboard uses `/api/lisanly/check`
(fixes only).

## Build

GitHub Actions (`.github/workflows/android-keyboard.yml`) builds the APK, takes screenshots on an
emulator against a small test server (`keyboard/ci/mock-api.cjs`, sample words only), and puts both
on the `keyboard-preview` pre-release.

Locally: open `keyboard/android` in Android Studio, or run `./gradlew assembleRelease`.

`app/lisanly-preview.jks` is a test signing key so each preview installs over the last one.
A Play Store release must be signed with a private key that is not in this repo.
