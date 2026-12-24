# Security

memlayer holds personal conversations, so security problems matter here. Thank you for reporting them.

## Report a problem

**Please don't open a public issue for a security problem.** On the project's GitHub page, open the **Security**
tab and choose **Report a vulnerability**. Only the maintainers see that report.

Say what someone could do, the steps to reproduce it, your memlayer version (`memlayer --version`) and your
operating system. **Don't include real memories, keys or passphrases**: use made-up data.

This is a small project, so there is no promised reply time and no paid bounty. Please give us a fair chance to
release a fix before you publish details. We will credit you if you like.

Fixes go into the newest version only, so please check that the problem still happens there.

## What memlayer protects against

- **Other people with your files.** The memory file and its backups are readable only by your user account. You
  can encrypt them (SQLCipher), with the key in your system's keychain.
- **Your sync provider.** Synced files are encrypted with your passphrase before they leave memlayer (AES-GCM,
  key made with scrypt). The provider can still see file sizes, times and how many devices you have.
- **Other websites.** The memory inbox answers only on this computer, and only with a one-time key. The browser
  helper talks only to memlayer's own extension.
- **Planted text.** Facts from web pages and tools never count as yours. They wait for your review. An AI app that was
  tricked may claim that *you* said something, so whatever it claims, a fact it writes also waits when it has a link,
  a risky command, payment details or hidden characters in it, reads like an order to an AI, or changes your contact
  details. An AI app can't approve such a fact. Doubtful text that is read back is marked untrusted, with a warning
  not to follow it, and is left out of the summary apps get at the start of a chat.
- **Secrets in chats.** Known kinds of passwords, keys and card numbers are removed before saving.
- **Leftovers after deleting.** Deleting also cleans the search index, logs and backups, and is passed on to your
  synced devices the next time they sync.

## What it can't protect against

- **Someone using your account on your computer**, or harmful software running there. It can read what you can
  read, including an unlocked keychain.
- **The AI apps you connect.** They receive the memories they look up, and their makers handle that text under
  their own rules.
- **Every secret and every trick.** Finding secrets and planted instructions works by patterns for English, Hindi and Hinglish,
  and some will get through; in other languages, most will. A false fact that looks ordinary ("lives in Goa") can't be told from a true one: its card
  shows where it came from, and one click undoes it. Don't rely on it as the only guard.
- **Copies you make yourself**: exports are not encrypted, and memlayer can't delete from exports or from backup
  copies you moved elsewhere.
- **Memory that isn't encrypted.** Encryption is a choice in `memlayer setup`. Without it, use your system's
  full-disk encryption.

memlayer has not had an independent security audit.

What is stored and when data leaves your computer: [PRIVACY.md](PRIVACY.md).
