# Word lists

`hindi_words.txt.gz` (rank, key, word) and `english_words.txt.gz` (most frequent first) are made from the frequency
lists of [wordfreq](https://github.com/rspeer/wordfreq) 3 by Robyn Speer, and are shared under the
[Creative Commons Attribution-ShareAlike 4.0](https://creativecommons.org/licenses/by-sa/4.0/) licence, unlike the
rest of memlayer. Changes: only the Hindi words in Devanagari and the first 20,000 English words are kept, and each
Hindi word has a spelling key. The lists were counted by machine from public text and contain rude words.

wordfreq's sources include Wikipedia, the Leeds Internet Corpus, OpenSubtitles (http://www.opensubtitles.org/),
SUBTLEX and Google Books Ngrams (http://books.google.com/ngrams).

`language_centres.npy` holds the average vectors of English, Hindi and Hinglish text for the Indian-language search
model (see embed.py). They are averages over a few thousand public sentences; no text can be read from them.
