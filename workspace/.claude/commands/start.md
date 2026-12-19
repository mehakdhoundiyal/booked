---
description: First-run setup.
---
First-run setup.
1. Check `python3 --version` and that `config.json` exists.
2. If `guest/profile.md` is missing, run the **booking-guide** skill.
3. Sending: ask which provider their sender email uses and fill `config.json:sender` (smtp_host/port, imap_host). Gmail = smtp.gmail.com:587 / imap.gmail.com with an app password; Outlook = smtp.office365.com:587 / outlook.office365.com; GoDaddy = smtpout.secureserver.net:587 / imap.secureserver.net; Zoho = smtp.zoho.com:587 / imap.zoho.com. Tell them to save the password in the app's Connections page (it goes to the macOS keychain). Never take it in chat.
4. Run `python3 engine.py on`. Leave `dry_run: true`.
5. Suggest `/find-shows`.
