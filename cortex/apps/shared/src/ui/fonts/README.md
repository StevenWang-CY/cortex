`voice.woff2` is Ysabeau Office by Christian Thalmann (Catharsis Fonts), cut down
to Latin letters, figures, punctuation and arrows, weights 400 to 650. License:
`OFL.txt`. The desktop app ships the complete font from `cortex/assets/fonts`.

Cortex says everything with these letters. What a person writes needs others, and for
them there are three more pieces of the same font in one weight: `voice-latin.woff`
(Vietnamese, Romanian and others), `voice-greek.woff` and `voice-cyrillic.woff`. A page
loads one of them only when such a letter is on it. `../letters.css` says which letters
are in which file, and `python -m cortex.scripts.cut_voice` cuts them.
