# Security and sensitive data

Never post API keys, tokens, private source images, account details, or raw provider receipts in an issue or pull request.

If a credential was exposed, revoke or rotate it with the issuing service. Deleting the visible text is not sufficient to invalidate a copied credential.

For a security problem, use GitHub's private vulnerability reporting option if it is available for this repository. If no private channel is available, ask the maintainer for one without posting exploit details, secrets, or sensitive attachments.

Ordinary offline checks should not require a real FAL or Manus credential. Paid integration work must be deliberate and use a separately authorized budget.

## Manus and local assets

Keep Manus API keys in Windows user storage or supply them through the process environment from a secret manager. Each named profile selects one credential. Use distinct operating system accounts if different people use the machine. Keep DPAPI files, signed download links, task identifiers, credit history, private meshes and raw renders outside the repository. Share only synthetic or explicitly redistributable examples. A video submission sends the prepared images and prompt to Manus. Offline MP4 import requires no upload.
