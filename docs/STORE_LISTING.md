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
• Finds related memories while you type.
• Keeps history: when something changes, the new fact replaces the old one, and you can see both.
• Shows why it believes a fact, with one click to correct, undo or delete it.

YOURS, ON YOUR COMPUTER
• Off until you agree. The first page shows exactly what is saved and where.
• The extension sends nothing over the internet. No account, no Keptello server, no tracking, no ads.
• Pause it, switch off a site, or tell it not to remember a chat.

YOU ALSO NEED THE FREE KEPTELLO PROGRAM
This extension works with Keptello, an open-source program for macOS, Windows and Linux that keeps your memory on your computer. After you add the extension, a page shows the one command that installs it. Without it, the extension can't store or find memories.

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
| `nativeMessaging` | Talks to the Keptello program the user installed on this computer. It stores and searches the memory; the extension makes no network requests. |
| `storage` | Keeps the user's settings and consent, and messages waiting to be saved while the Keptello program can't be reached. |
| `alarms` | Tries again once a minute to save waiting messages. |
| Host access (content scripts on chatgpt.com, chat.openai.com, claude.ai, gemini.google.com) | Reads the message box and the replies on these chat sites only, after the user agrees, to save the chat, suggest related memories, and insert the ones the user picks. |

**Remote code:** No, I am not using remote code.

**Data usage:** tick **Website content** and **Personal communications**. Users may also type other personal data into a chat; if the
form asks about "other user data", say so. Tick all three certifications: they are true for Keptello (not sold, not used
for anything else, not used for credit).

**Privacy policy URL:** `https://github.com/ganeshuppula02/keptello/blob/main/PRIVACY.md`

## Test instructions tab

Short, in case the box has a limit:

```text
1. Add the extension; click "Agree and turn on". 2. Install its free companion program (no account). macOS/Linux Terminal: curl -LsSf https://raw.githubusercontent.com/ganeshuppula02/keptello/main/install.sh | sh -s -- --yes  Windows: use the command on that page. 3. In ChatGPT, Claude or Gemini send: My favourite tea is ginger tea. 4. In a new chat type: which tea do I like best? Click the Memory button above the box, tick a memory, Insert.
```

In full:

```text
No account with us is needed. The extension works with a free, open-source program on the same computer (native messaging).

1. Add the extension. A page opens; click "Agree and turn on". Until then the extension reads and saves nothing.
2. Install the program (no admin rights). macOS/Linux, in Terminal:
   curl -LsSf https://raw.githubusercontent.com/ganeshuppula02/keptello/main/install.sh | sh -s -- --yes
   Windows, in PowerShell:
   $env:KEPTELLO_SETUP_ARGS='--yes'; (irm https://raw.githubusercontent.com/ganeshuppula02/keptello/main/install.ps1) -join [char]10 | iex
3. The page from step 1 changes to "connected" within a few seconds.
4. Sign in to ChatGPT, Claude or Gemini and send: My favourite tea is ginger tea
5. In a new chat, type: which tea do I like best?  The Memory button above the message box shows a number. Click it, tick a memory, and click "Insert into message".
6. Click the toolbar icon to search, pause, or open the memory inbox.
```

## Distribution tab

Free, all regions. For the first review, **Unlisted** is a good choice: anyone with the link can install it, so you can
try the real store version with a few people before you switch it to **Public**.
