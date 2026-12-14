# Lisanly browser extension

Underlines Lisan al-Dawat spelling mistakes while you type, on any website: Gmail (message and subject line), WhatsApp Web, Facebook, forms, anywhere with a text box or a one-line text field. Click an underlined word to see the fix, then click the fix to replace it.

Works in Chrome and Microsoft Edge. Firefox should also work (version 121 or newer) but has not been tested yet.

## How it works

- It only checks text that has Lisan al-Dawat (Arabic-script) letters in it. Plain English emails are never sent anywhere.
- It only checks the box you are typing in, after you pause for about half a second.
- The text goes to the Lisanly checker (`https://tools.iqrapedia.in/api/lisanly/check`) and the mistakes come back. The text is not stored. The word list stays on the server and is not inside the extension.
- Red underline: spelling. Teal underline: house style, letter form, or an English word that should be written in Lisan letters.
- The round badge in the corner of the box shows how many words to review. Click it to jump to the first one.
- "Add to my words" is saved in your browser profile and synced between your computers if Chrome sync is on.
- The toolbar button turns Lisanly off everywhere, or only on the site you are on.
- Lisan text in the cards uses the Kanz al-Lulu font, which ships inside the extension.
- **Kanz al-Lulu in text boxes.** Lisan letters in the box you are typing in (Gmail, WhatsApp Web, any site) are shown in Kanz al-Lulu, so you can see what you are writing. English letters keep the site's own font. This only changes your screen: people who get your message see the letters in their own font. Turn it off in the toolbar popup.
- **Floating preview panel.** A small Lisanly window beside the box shows what you type, live and large, in Kanz al-Lulu, with mistakes underlined (click one for the fix). Drag it by its blue bar, shrink it with –, hide it for this box with ×. Turn it off in the toolbar popup.
- **Kanz keyboard codes.** If you type with the old Kanz key codes, Lisanly turns them into the real letters as you type, and when you paste from old Kanz documents: ثث پ, حح چ, كك گ, ضض ٹ, ظظ ه, سس ے, طط ں, دٌ ڈ, رٌ ڑ, ىْ ى. سسس becomes سے. The Kanz shortcut key ؛ (Shift+P on the Arabic layout) becomes چهے. Kanz honorifics typed after a name become standard Unicode signs that show in any font: ص ع and صلع → ﷺ, ع م → ؑ, رض → ؓ. ط ع, قس and د م have no Unicode sign, so they are written in brackets: (ط ع), (قس), (د م). { and } right after a letter become the small high noon ۨ and small high jeem ۚ.
- **Kanz title shapes (screen only).** When you type بهن, بهائي, بهن صاحبة or بهائيصاحب as whole words, your box and the preview panel show the Kanz title shapes (the glyphs behind < > × ÷). The text itself is not changed, so receivers get the words and can read them in any font. The extension's copy of Kanz al-Lulu is built by scripts/kanz-titles.py. سس and طط become ے and ں only at the end of a word, so real words like سستي are left alone. Ctrl+Z undoes a change. Turn it off in the toolbar popup.

## Install it on your computer (for testing)

1. Download this folder (`extension`) to your computer. If you got a zip file, unzip it first.
2. In Chrome, open `chrome://extensions`. In Edge, open `edge://extensions`.
3. Turn on **Developer mode** (top right in Chrome, left side in Edge).
4. Click **Load unpacked** and choose the `extension` folder (the one with `manifest.json` in it).
5. Click the puzzle icon in the toolbar and pin **Lisanly**.
6. Open Gmail or WhatsApp Web, type some Lisan al-Dawat, and wait a second.

The website must be open to the public for the extension to work. If tools.iqrapedia.in is ever down or behind a login, the badge shows "!" and the toolbar popup says it can't reach Lisanly.

## Publishing later

- Chrome Web Store: zip the contents of this folder and upload it (one-time $5 developer fee).
- Edge Add-ons: same zip, free.
- Firefox Add-ons: same zip, free.
