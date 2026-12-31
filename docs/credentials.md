# ChannelVault integration credentials

## Before upgrade

Back up the library configuration, cache including SQLite, Redis and Elasticsearch. Verify the restore on an isolated copy. Older images cannot read newly encrypted values. Rolling back may require restoring the matching data as well as the image. Even temporary cookies can cause a first write.

For each secret, choose a value or a mounted UTF-8 file with the same name plus `_FILE`. Remove the other variable entirely. An unreadable file, empty credential or conflicting pair stops that lookup. Keep the file outside the repository and image and mount it read-only for the app and workers.

| Setting | Purpose |
| --- | --- |
| `CHANNELVAULT_CREDENTIAL_KEY_FILE` | Independent Fernet key for stored integration secrets. Keep the same key across restarts and workers. |
| `CV_PLEX_TOKEN_FILE` | Plex viewer token. See [Plex setup](plex.md). |
| `CV_YOUTUBE_COOKIES_FILE` | Netscape cookie file. Locks editing and prevents refreshed cookies from being written back. |
| `CV_MEMBERSHIP_TOKEN_FILE` | Locks the membership credential in Settings. |
| `CV_PASSWORD_FILE`, `ELASTIC_PASSWORD_FILE`, `CV_LDAP_BIND_PASSWORD_FILE`, `REDIS_CON_FILE` | App-side service settings. [Original names](install.md#existing-settings-and-custom-stacks) also work. Configure each backing service separately. Changing a source does not rotate an account password. |

An override leaves any existing stored entry in place. Removing the override can reactivate it. Settings reports membership status and uses opaque notification destination IDs for deletion. Clients that previously retrieved the token or full destination URLs need to use those responses instead. Personal REST API token management is separate.

## Encryption key

Prefer an independent key in your secret store. For a new installation, generate it once with `cryptography.fernet.Fernet.generate_key()` and store it without printing it. Mount it before the first write. If a local key already exists, move that same key into the secret store. A different key cannot decrypt existing records.

Without an external key, ChannelVault initializes a private key on first write under `/cache/.channelvault-credentials/key` (relative to the configured cache root). Persist this directory and back up the key separately with restricted access. A cache backup containing the key can decrypt the credentials. Do not reuse the Django signing key.

## Existing installations

From the installation directory, use your app service name in place of `tubearchivist` if different. After installing the new image, count legacy entries without writing them. The second command validates the external key format or initializes the private local key. It does not test existing ciphertext.

```bash
docker compose exec -T tubearchivist python manage.py protect_credentials
docker compose exec -T tubearchivist python manage.py protect_credentials --init-key
```

Once the key and data are backed up, run during a quiet window.

```bash
docker compose exec -T tubearchivist python manage.py protect_credentials --apply
docker compose exec -T tubearchivist python manage.py protect_credentials
```

Expect zero legacy entries on the second preview. New Redis cookies, membership tokens and notification URLs use encrypted storage. Legacy values remain readable until converted. The command preserves Redis expiry and checks for concurrent writes. Redis and Elasticsearch update separately. If interrupted, verify the key, preview again and retry. Keep older plaintext backups protected. Never paste tokens or key contents into reports.
