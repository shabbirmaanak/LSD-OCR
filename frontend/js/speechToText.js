/**
 * Speech-to-Text Dictation Module
 *
 * Uses only the browser's built-in SpeechRecognition API (Web Speech API).
 * No server call, no API key, no AI model integrated by this app --
 * recognition is handled entirely by the browser itself.
 */

class SpeechToText {
    constructor(buttonId, iconId, options) {
        this.button = document.getElementById(buttonId);
        this.icon = document.getElementById(iconId);
        this.onFinalResult = (options && options.onFinalResult) || function () {};
        this.onStatus = (options && options.onStatus) || function () {};
        this.lang = (options && options.lang) || 'en-US';

        this.recognition = null;
        this.isListening = false;

        this.init();
    }

    init() {
        if (!this.button) return;

        const SpeechRecognitionImpl = window.SpeechRecognition || window.webkitSpeechRecognition;

        if (!SpeechRecognitionImpl) {
            this.button.disabled = true;
            this.button.classList.add('unsupported');
            this.button.title = 'Dictation is not supported in this browser. Try Chrome or Edge.';
            return;
        }

        this.recognition = new SpeechRecognitionImpl();
        this.recognition.continuous = true;
        this.recognition.interimResults = false;
        this.recognition.lang = this.lang;

        this.recognition.onresult = (event) => {
            let finalChunk = '';
            for (let i = event.resultIndex; i < event.results.length; i++) {
                if (event.results[i].isFinal) {
                    finalChunk += event.results[i][0].transcript;
                }
            }
            if (finalChunk.trim()) {
                this.onFinalResult(finalChunk.trim());
            }
        };

        this.recognition.onerror = (event) => {
            const messages = {
                'not-allowed': 'Microphone access denied. Allow mic permission to dictate.',
                'no-speech': 'No speech detected. Tap the mic and try again.',
                'audio-capture': 'No microphone found.',
                'network': 'Speech recognition network error.'
            };
            this.onStatus(messages[event.error] || `Dictation error: ${event.error}`, true);
            this.stop();
        };

        this.recognition.onend = () => {
            this._setListening(false);
        };

        this.button.addEventListener('click', () => this.toggle());
    }

    toggle() {
        if (!this.recognition) return;
        if (this.isListening) {
            this.stop();
        } else {
            this.start();
        }
    }

    start() {
        if (!this.recognition || this.isListening) return;
        try {
            this.recognition.start();
            this._setListening(true);
            this.onStatus('Listening... speak now.', true);
        } catch (err) {
            console.error('Dictation start error:', err);
        }
    }

    stop() {
        if (!this.recognition || !this.isListening) {
            this._setListening(false);
            return;
        }
        this.recognition.stop();
        this._setListening(false);
    }

    _setListening(state) {
        this.isListening = state;
        if (!this.button) return;
        this.button.classList.toggle('recording', state);
        if (this.icon) {
            this.icon.className = state ? 'fa-solid fa-stop' : 'fa-solid fa-microphone';
        }
        if (!state) {
            this.onStatus('Ready for instant conversion', false);
        }
    }
}

window.SpeechToText = SpeechToText;
