# Keptello privacy policy

Keptello is a memory for your AI apps that you run yourself. This policy covers the Keptello program
and the Keptello browser extension.

## What Keptello stores, and where

- **Your chat messages and the facts drawn from them**, saved by the AI apps you connect and by the browser
  extension on ChatGPT, Claude and Gemini, and on other AI sites you add yourself. By default the extension saves the messages you send and the
  AI's replies; you can turn reply saving off, switch each site off, pause everything, or mark a chat
  "Don't remember this chat". **The extension is off until you agree**: when you install it, a page says what it saves and
  where, and before you click *Agree and turn on* it doesn't read the chat pages at all.
- **Where:** on your own computer. With the Keptello program, in one file (`~/.keptello/memory.db`), which you can encrypt. With the
  browser extension alone, in that browser's own storage, which isn't encrypted by Keptello. Nothing is
  sent to the Keptello authors. There is no Keptello server, account, analytics or tracking.
- **Secrets** such as passwords, API keys and card numbers are removed from text before it is saved.

## When data leaves your computer

Only through features you turn on:

- **Sync** writes your memory to a folder you choose (for example in Dropbox or iCloud Drive), encrypted
  with your passphrase before it leaves Keptello. Your sync provider sees only encrypted data.
- **Search by meaning with Gemini**, if you choose it, sends text to Google to compute search vectors.
  The default local option keeps text on your computer.
- **Fact extraction with Claude or Gemini**, if you choose it, sends your own messages to Anthropic or
  Google. It is off by default.
- **AI apps you connect** (Claude, Cursor and others) receive the memories they ask for, under those apps'
  own privacy policies.

Keptello also downloads its search models once, from Hugging Face. That sends none of your text.

## The browser extension

- It runs only on chatgpt.com, chat.openai.com, claude.ai and gemini.google.com, and on sites you add. When you add one, your browser asks you
  first, for that site alone. Turn the site off, and Keptello stops running there and gives the permission back; refresh a tab of it that is still open. Add only AI chat sites: Keptello
  saves what you send from the message box there and the answers to it.
- On a site it doesn't know, it learns from your first message how the page is built. It keeps the names of page parts (such as `.message`) and
  the site's address, not your words.
- It handles **website content**: the messages you send there, the AI's replies, and each chat's title, ID and time. To
  suggest memories it also reads the message you are typing, which is looked up on your computer and not saved until you send it.
- If you click **Save this chat**, it saves the messages that are already on that page, yours and the AI's.
- If you click **Continue this chat in** another AI, it opens that AI and puts the chat on your page in its message box, without the secrets it
  recognises. Until then the text is held in the browser's memory, for ten minutes at most, and isn't written to disk. From then on the other AI's page can read it, as if you had
  pasted it, under that AI's own privacy policy. It asks you to agree the first time.
  Once you have sent it, Keptello notes in the browser's own storage which two chats belong together: their IDs and addresses (some sites put words of your question in them), tab numbers, the time and a short code that tells
  one answer from another, not their words. It keeps the newest 200, and *Delete everything* on the memory page removes them.
- If you click **Back to** the AI you came from, it puts the last answer in the message box of that chat, in the same way. It asks you to agree the first time.
- If you make a **project**, it keeps the project's name, what you decided, and which chats are in it (their IDs, titles and addresses) in the browser's own storage. When you
  click *Go on in* another AI or *Put project in message box*, it puts these in that message box with the newest long answer and the last thing you wrote in each chat, without the
  secrets it recognises. From then on that AI's page can read it. Only you send it. You can delete a project at any time, and *Delete everything* removes them all.
- It compares a new version of an answer with the one before it, to tell you which numbers, dates, links or parts are gone. This happens on the
  page, and nothing of it is saved. When you continue or go back, the last answer travels with the chat for this, in the browser's memory.
- When something about you changed, it looks in your saved chats for the ones that still have the old detail, and says so when you open one.
  What you enter under *Something changed?* is kept in the browser's own storage, up to 50 changes. When you correct a fact there, the earlier
  value is kept with it, and for a chat where you click *Ignore here* it keeps a code made from the chat's ID and the change, not the words. You can forget each one, and *Delete everything* on
  the extension's memory page removes them. A correction goes into the message box only when you click, and only you send it.
- If you choose an export file of your old chats, it reads the messages in it on your computer, shows you what it found, and saves them only
  when you say so. The file isn't uploaded.
- It keeps these in the browser's own storage on your computer. If the Keptello program is installed, it passes them to the program
  through the browser's native messaging instead, and moves over what it had kept. While the program can't be reached, messages
  wait in the browser. It makes no network requests of its own.
- It uses this only for its one purpose: remembering your AI chats and showing you related memories. Nothing is
  sold, used for ads or credit decisions, or read by the people who make Keptello.
- **Limited Use:** the use of information received from Google APIs will adhere to the
  [Chrome Web Store User Data Policy](https://developer.chrome.com/docs/webstore/program-policies/policies), including the
  Limited Use requirements.
- Its permissions: `storage` and `unlimitedStorage` (your settings and your memory, without the browser clearing it to save space),
  `nativeMessaging` (to talk to the Keptello program, if you install it), `alarms` (to retry saving), `scripting` (to run on the sites you add) and
  `activeTab` (when you click its icon, to see which site you are on, so you can add it). Access to other sites is optional, and the browser asks for each.

## Your control

**Extension only:** its memory page lets you search, correct and delete any memory, delete everything, and download a backup. The backup
is an ordinary file that anyone who opens it can read. Deleting a memory doesn't change backups you downloaded earlier.

**With the program:** `keptello` lets you search, correct and delete any memory. Deleting removes it from every table, the
search index, the audit log, Keptello's backups and your synced devices, and leaves a receipt that holds only a hash.
`keptello uninstall` disconnects Keptello from your apps; deleting `~/.keptello` removes everything.

Removing the extension from the browser deletes its settings, any memory kept in the browser, and any messages still waiting there.

## Changes

If what Keptello collects or where it goes changes, this page changes with it, and the extension asks you to agree again
before it does anything new. Last updated: 28 December 2026.

## Contact

Open an issue on the project's GitHub repository. For a security problem, follow [SECURITY.md](SECURITY.md) instead.
