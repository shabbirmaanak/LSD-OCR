#!/usr/bin/env bash
# Takes screenshots of the keyboard on an Android emulator by tapping the real keys.
# Run from the repo root with an emulator running and a debug APK built.
set -u
OUT=keyboard-shots
mkdir -p "$OUT"
PKG=com.lisanly.keyboard
IME=$PKG/.LisanlyIME

node keyboard/ci/mock-api.cjs 8787 > "$OUT/mock-api.log" 2>&1 &
sleep 1

for i in 1 2 3; do adb install -r keyboard/android/app/build/outputs/apk/debug/app-debug.apk && break; sleep 10; done
adb shell pm list packages | grep lisanly
for i in 1 2 3 4 5; do
  adb shell ime enable $IME
  adb shell ime set $IME
  adb shell settings get secure default_input_method | grep -q lisanly && break
  sleep 5
done
echo "IMEs:"; adb shell ime list -s
echo "default: $(adb shell settings get secure default_input_method)"
adb shell settings put system screen_off_timeout 1800000
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard || true

# a slow emulator shows "isn't responding" boxes over everything: hide them
adb shell settings put global hide_error_dialogs 1 || true
calm() { adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS >/dev/null 2>&1 || true; }
sleep 20; calm

shot() { sleep "${2:-1.2}"; calm; sleep 0.3; adb exec-out screencap -p > "$OUT/$1.png"; echo "shot $1"; }

# where each key is on screen (the test build logs it)
pos() { adb logcat -d -s LisanlyKeys:D | grep -F "LKEY $1 $2 " | tail -1 | awk '{print $(NF-1), $NF}'; }
key() { local p; p=$(pos "$1" "$2"); if [ -z "$p" ]; then echo "no key $1 $2"; return; fi; adb shell input tap $p; sleep 0.25; }
keys() { local layer=$1; shift; for k in "$@"; do key "$layer" "$k"; done; }
hold() { local p; p=$(pos "$1" "$2"); adb shell input swipe $p $p "$3" & HOLD=$!; }

# 1. the app screen
adb shell am start -n $PKG/.SetupActivity --es api http://10.0.2.2:8787
shot 01-setup 3

# 2. the keyboard
adb shell am force-stop $PKG
adb shell ime enable $IME   # stopping the app can switch Android back to its own keyboard
adb shell ime set $IME
echo "default after restart: $(adb shell settings get secure default_input_method)"
adb logcat -c
adb shell am start -n $PKG/.SetupActivity --es api http://10.0.2.2:8787 --ez focus true
for i in 1 2 3 4 5 6; do
  sleep 3; calm
  [ -n "$(pos lisan h)" ] && break
  echo "keyboard not up yet, tapping the box"; adb shell ime set $IME; adb shell input tap 540 1150
done
shot 02-keyboard 2

# 3. typing اْپ with the laptop keys: H, Shift+X (sukun), then E twice = پ  -> suggestions
keys lisan h fn1 x e e
shot 03-suggestions 2.5

# 4. a sentence: اْپ كيم چهو
key lisan fn4
keys lisan ";" d l fn4 p p i ","
key lisan fn4
shot 04-sentence 2.5

# 5. a wrong word, then space: the fix shows in red
keys lisan l l k d k fn4
shot 05-fix 2.5   # red fix in the bar and a red underline in the text box
key lisan slot0
shot 06-fixed 2

# 6a. a wrong word further back: tap it in the preview line, pick the fix
keys lisan l l k d k fn4 k h fn4
sleep 3
key preview red
shot 06a-preview-tap 2
key lisan slot0
shot 06a-preview-fixed 2

# 6b. honorific and title word: محمد ص ع -> محمد ﷺ, بهن shown as its Kanz shape in the preview line
keys lisan l p l "]" fn4 w fn4 u fn4 f i k fn4
shot 06b-glyphs 2.5

# 7. Shift layer (harakat, like the laptop)
key lisan fn1
shot 07-shift 1.5
key lisan fn1

# 8. holding a key shows its Lisan letter
hold lisan e 3500
shot 08-hold 1.6
wait $HOLD
sleep 0.5
key lisan fn2   # remove the letter the hold typed
key lisan fn4

# 9. English layer: type airport, get the Lisan spelling
key lisan fn6
sleep 1
keys english a i r p o r t
shot 09-english 2.5
key english slot0
shot 10-english-picked 2

# 11. the signed public APK installs and opens
if [ -f signed-release.apk ]; then
  adb uninstall $PKG
  adb install signed-release.apk && echo "SIGNED APK INSTALLED"
  adb shell ime enable $IME; adb shell ime set $IME
  adb shell am start -n $PKG/.SetupActivity --ez focus true
  sleep 6; calm
  adb shell input tap 540 1150; sleep 3
  adb shell pidof $PKG && echo "SIGNED APK RUNNING"
  shot 11-signed-release 2
fi

adb logcat -d > "$OUT/logcat.txt" 2>/dev/null || true
kill %1 2>/dev/null || true
ls -la "$OUT"
