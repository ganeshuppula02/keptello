# Chrome Web Store listing

Ready to copy into the [developer dashboard](https://chrome.google.com/webstore/devconsole). When the extension changes what
it reads or saves, change this, [PRIVACY.md](../PRIVACY.md) and `extension/welcome.html` together.

## Store listing tab

**Title** and **summary** come from the extension's manifest.

Google counts the same word more than five times as keyword spam: keep the AI names few.

**Category:** Productivity (Tools). **Language:** English.

**Description:**

```text
Start your work in one AI chat and finish it in another, without explaining everything again.

Keptello keeps your ChatGPT, Claude and Gemini chats on your own computer. When you want another AI to go on, one click puts the chat in its message box. You read it, add what to do next, and press Send yourself.

HOW IT WORKS
• Continue this chat in another AI: the whole chat on the page, or only the last answer. Very long chats lose their oldest messages, and it says how many.
• Back to the chat you came from: one click brings the new answer to the same chat, and you can go to and fro.
• Memory button by the message box: finds what you said before, with its source and date. Tick what you want and it goes into your message.
• Saves the messages you send in your AI chats, and the replies if you want them.
• Projects: put the chats of one piece of work together, from any of your AIs. Go on in another AI with what you decided and the latest version.
• What went missing: when a new version of an answer drops a number, a date, a link or a section, it tells you, and you can ask for it back.
• Old info: you moved or a date changed? It shows which old chats still have the old detail, and writes the correction for you to send.
• Other AI sites: add them yourself, and your browser asks you for each one. Keptello learns the page from your first message.
• Brings in your old chats: drop in the export file from any of the three.
• Keeps history: when something changes, the new fact replaces the old one, and you can see both. Correct or delete any of it.

YOURS, ON YOUR COMPUTER
• Off until you agree. The first page shows exactly what is saved and where.
• Nothing is put in a message without your click, and nothing is ever sent for you.
• The extension sends nothing over the internet. No account, no Keptello server, no tracking, no ads.
• Pause it, switch off a site, or tell it not to remember a chat.

WANT IT IN MORE APPS?
Nothing else is needed for AI chats in the browser. The free, open-source Keptello program for macOS, Windows and Linux adds Claude Code, Cursor and other apps, search by meaning, encryption and sync. If you install it later, your memory moves into it.

GOOD TO KNOW
Files, pictures and reports in a frame of their own don't go along when you continue a chat. Your memory is kept in this browser. Removing the extension deletes it, so download a backup now and then. Search is by words, and facts are found in plain English sentences.

Keptello is an independent project, not made or endorsed by OpenAI, Anthropic or Google.

Source code, guide and help: https://github.com/ganeshuppula02/keptello
```

**Images**, all in [images](images): `store-icon-128.png` (store icon), `store-1-continue.png` to `store-5-agree.png` (screenshots, 1280×800, in this order),
`store-promo-440x280.png` (small promo tile), `store-marquee-1400x560.png` (marquee, optional). Make them again with
`node scripts/store_images.js`.

**Homepage URL:** `https://github.com/ganeshuppula02/keptello`

**Support URL:** `https://github.com/ganeshuppula02/keptello/issues`

## Privacy tab

**Single purpose:**

```text
Keep the user's own AI chats on their computer, so the user can bring what was said in one AI chat into the message box of another.
```

| Permission | Reason to paste |
|---|---|
| `nativeMessaging` | Optional companion: if the user has installed the free Keptello program on this computer, the extension keeps the memory there instead of in the browser. It works without it, and makes no network requests. |
| `storage` | Keeps the user's settings and consent, and messages waiting to be saved. Holds a chat in memory for up to ten minutes while the user moves it to another tab. |
| `unlimitedStorage` | The user's saved chats are kept in the browser (IndexedDB). Without this, the browser may delete them when disk space is low. |
| `alarms` | Tries again once a minute to save waiting messages. |
| `scripting` | Runs the extension's own packaged content script on the AI chat sites the user adds, after the browser has asked for that site. |
| `activeTab` | When the user clicks the toolbar icon on an AI chat page, shows "Turn on for this site" with the site's name. |
| Optional host access (`https://*/*`, localhost) | Never asked for as a whole. The user can add another AI chat site, and the browser asks for that one origin. There are too many AI chat sites, and self-hosted ones, to list. Turning the site off gives the permission back. |
| Host access (content scripts on chatgpt.com, chat.openai.com, claude.ai, gemini.google.com) | Reads the message box and the replies on these chat sites only, after the user agrees, to save the chat, suggest related memories, and insert the memories or the chat the user picks. Never sends a message. |

**Remote code:** No, I am not using remote code.

**Data usage:** tick **Website content** and **Personal communications**. Keptello keeps this on the user's computer and its authors never
receive it, but it does handle it, so declare it. Users may also type other personal data into a chat; if the
form asks about "other user data", say so. Tick all three certifications: they are true for Keptello (not sold, not used
for anything else, not used for credit).

**Privacy policy URL:** `https://github.com/ganeshuppula02/keptello/blob/main/PRIVACY.md`

## Test instructions tab

```text
No account with us and nothing else to install.

1. Add the extension. A page opens; click "Agree and turn on". Until then the extension reads and saves nothing.
2. Sign in to ChatGPT, Claude or Gemini and send: My favourite tea is ginger tea
3. In a new chat, type: which tea do I like best?  The Memory button above the message box shows a number. Click it, then "Insert 1 into message".
4. In a chat that has an answer, click Memory, then choose another AI under "Continue this chat in". Agree once. It opens that AI with the chat in the message box; nothing is sent. Send it: when the answer is there, "Back to ..." next to the Memory button brings it to the first chat.
5. Click the toolbar icon to search or pause, and "Open your memory" to correct, delete or back up.

The nativeMessaging permission is for an optional companion program (free, open source). Without it, everything above works.
```

## Distribution tab

Free, all regions. For the first review, **Unlisted** is a good choice: anyone with the link can install it, so you can
try the real store version with a few people before you switch it to **Public**.
