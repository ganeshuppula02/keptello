# memlayer privacy policy

memlayer is a memory for your AI apps that you run yourself. This policy covers the memlayer program
and the memlayer browser extension.

## What memlayer stores, and where

- **Your chat messages and the facts drawn from them**, saved by the AI apps you connect and by the browser
  extension on ChatGPT, Claude and Gemini. By default the extension saves the messages you send and the
  AI's replies; you can turn reply saving off, switch each site off, pause everything, or mark a chat
  "Don't remember this chat".
- **Where:** in one file on your own computer (`~/.memlayer/memory.db`), which you can encrypt. Nothing is
  sent to the memlayer authors. There is no memlayer server, account, analytics or tracking.
- **Secrets** such as passwords, API keys and card numbers are removed from text before it is saved.

## When data leaves your computer

Only through features you turn on:

- **Sync** writes your memory to a folder you choose (for example in Dropbox or iCloud Drive), encrypted
  with your passphrase before it leaves memlayer. Your sync provider sees only encrypted data.
- **Search by meaning with Gemini**, if you choose it, sends text to Google to compute search vectors.
  The default local option keeps text on your computer.
- **Fact extraction with Claude or Gemini**, if you choose it, sends your own messages to Anthropic or
  Google. It is off by default.
- **AI apps you connect** (Claude, Cursor and others) receive the memories they ask for, under those apps'
  own privacy policies.

memlayer also downloads its search model once, from Hugging Face. That sends none of your text.

## The browser extension

- It runs only on chatgpt.com, chat.openai.com, claude.ai and gemini.google.com.
- It passes what it saves to memlayer on your computer through the browser's native messaging. It makes no
  network requests of its own.
- Its permissions: `nativeMessaging` (to talk to memlayer on your computer), `storage` (your settings and
  messages waiting to be saved) and `alarms` (to retry saving).

## Your control

`memlayer` lets you search, correct and delete any memory. Deleting removes it from every table, the
search index, the audit log, memlayer's backups and your synced devices, and leaves a receipt that holds only a hash.
`memlayer uninstall` disconnects memlayer from your apps; deleting `~/.memlayer` removes everything.

## Contact

Open an issue on the project's GitHub repository. For a security problem, follow [SECURITY.md](SECURITY.md) instead.
