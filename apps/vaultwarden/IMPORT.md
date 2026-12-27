# Bring your passwords from Bitwarden or LastPass

You export your passwords there and import them here, in the browser. Your old password manager is not changed.

> **The file you export is plain text.** Every password is in it, for anybody who opens it. Do all of this in one
> sitting, on your own computer, and remove the file at the end.

**Not tested yet.** The names of the buttons can differ a little between versions.

- **Save it in a folder that nothing copies:** not one that iCloud, OneDrive, Dropbox or a backup program watches.
- **Do not mail the file, and do not open it** in a spreadsheet or an online viewer. They keep copies.

## From Bitwarden, or another Vaultwarden

1. In the web vault, open **Tools > Export vault**.
2. Choose **.json (Encrypted)**, then **Password protected**, and give it a password. **This one is not plain
   text.** Choose plain **.json** only if you have to.
3. Here, open **Tools > Import data**, choose **Bitwarden (json)**, and give it the file.

## From LastPass

1. In LastPass, open **Advanced options > Export**. You get a `.csv` file, in plain text.
2. Here, open **Tools > Import data**, choose **LastPass (csv)**, and give it the file.

## What does not come over

**Attachments do not, from either one.** Save them one by one first. Sends, the trash and old passwords stay
behind too. Shared folders and organizations: export each one by itself, and check who can see them here.

## Check, then remove the file

1. **Compare the number of entries** in both, and open five you know.
2. **Delete the file, then empty the trash.** Look for a second copy in your downloads, such as `export (1).csv`,
   and in your cloud folder or backup program, if one watches that folder.
3. A deleted file can sometimes be brought back. If your disk is not encrypted (FileVault on a Mac, BitLocker on
   Windows), **change your most important passwords after the move**: mail, bank, and the sign-in here.
4. **Keep the old password manager until you have [tried a restore](README.md#try-a-restore).** Then delete your
   account there.
