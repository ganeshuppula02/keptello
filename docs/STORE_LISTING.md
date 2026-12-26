# Chrome Web Store listing

Ready to copy into the [developer dashboard](https://chrome.google.com/webstore/devconsole). When the extension changes what
it reads or saves, change this, [PRIVACY.md](../PRIVACY.md) and `extension/welcome.html` together.

## Store listing tab

**Title** and **summary** come from the extension's manifest.

**Category:** Productivity (Tools). **Language:** English.

**Description:**

```text
Keptello remembers your AI chats on your own computer, so you don't have to explain yourself again.

Tell one assistant that you're vegetarian, how your project is set up or when your trip is. Later, in another chat, a Memory button by the message box shows what you said before, with its source and date. Tick what you want and it goes into your message. Nothing is ever added without you seeing it.

HOW IT WORKS
• Saves the messages you send in ChatGPT, Claude and Gemini, and the replies if you want them.
• Brings in your old chats: drop in the export file from ChatGPT, Claude or Gemini.
• Finds related memories while you type.
• Keeps history: when something changes, the new fact replaces the old one, and you can see both.
• Shows why it believes a fact, and lets you correct or delete it.

YOURS, ON YOUR COMPUTER
• Off until you agree. The first page shows exactly what is saved and where.
• The extension sends nothing over the internet. No account, no Keptello server, no tracking, no ads.
• Pause it, switch off a site, or tell it not to remember a chat.

WANT IT IN MORE APPS?
Nothing else is needed for ChatGPT, Claude and Gemini. The free, open-source Keptello program for macOS, Windows and Linux adds Claude Code, Cursor and other apps, search by meaning, encryption and sync. If you install it later, your memory moves into it.

GOOD TO KNOW
Your memory is kept in this browser. Removing the extension deletes it, so download a backup now and then. Search is by words, and facts are found in plain English sentences.

Keptello is an independent project, not made or endorsed by OpenAI, Anthropic or Google.

Source code, guide and help: https://github.com/ganeshuppula02/keptello
```

**Images**, all in [images](images): `store-1-panel.png` to `store-5-agree.png` (screenshots, 1280×800, in this order),
`store-promo-440x280.png` (small promo tile), `store-marquee-1400x560.png` (marquee, optional). Make them again with
`node scripts/store_images.js`.

**Homepage URL:** `https://github.com/ganeshuppula02/keptello`

**Support URL:** `https://github.com/ganeshuppula02/keptello/issues`

## Privacy tab

**Single purpose:**

```text
Remember the user's own AI chats on their computer, and show related memories next to the message box so the user can add them to a message.
```

| Permission | Reason to paste |
|---|---|
| `nativeMessaging` | Optional companion: if the user has installed the free Keptello program on this computer, the extension keeps the memory there instead of in the browser. It works without it, and makes no network requests. |
| `storage` | Keeps the user's settings and consent, and messages waiting to be saved. |
| `unlimitedStorage` | The user's saved chats are kept in the browser (IndexedDB). Without this, the browser may delete them when disk space is low. |
| `alarms` | Tries again once a minute to save waiting messages. |
| Host access (content scripts on chatgpt.com, chat.openai.com, claude.ai, gemini.google.com) | Reads the message box and the replies on these chat sites only, after the user agrees, to save the chat, suggest related memories, and insert the ones the user picks. |

**Remote code:** No, I am not using remote code.

**Data usage:** tick **Website content** and **Personal communications**. Users may also type other personal data into a chat; if the
form asks about "other user data", say so. Tick all three certifications: they are true for Keptello (not sold, not used
for anything else, not used for credit).

**Privacy policy URL:** `https://github.com/ganeshuppula02/keptello/blob/main/PRIVACY.md`

## Test instructions tab

```text
No account with us and nothing else to install.

1. Add the extension. A page opens; click "Agree and turn on". Until then the extension reads and saves nothing.
2. Sign in to ChatGPT, Claude or Gemini and send: My favourite tea is ginger tea
3. In a new chat, type: which tea do I like best?  The Memory button above the message box shows a number. Click it, then "Insert 1 into message".
4. Click the toolbar icon to search or pause, and "Open your memory" to correct, delete or back up.

The nativeMessaging permission is for an optional companion program (free, open source). Without it, everything above works.
```

## Distribution tab

Free, all regions. For the first review, **Unlisted** is a good choice: anyone with the link can install it, so you can
try the real store version with a few people before you switch it to **Public**.
