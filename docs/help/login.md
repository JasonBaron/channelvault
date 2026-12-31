# Signing in

On the Docker host, open [localhost on port 8000](http://localhost:8000). For a server in another room, follow [remote access](../install.md#using-another-computer). The default address listens only on the host.

- **Username and password** use the account your administrator created. For a new quick start the initial username is `admin` and the password is the value of `CV_PASSWORD` in the private `.env` file.
- **Remember me** keeps a longer session. Leave it off on a shared computer. Sign out before leaving.
- **Repeated attempts** can trigger a temporary limit. Wait for the retry interval. After several failed logins, verify the account and keyboard layout before trying again.

## If sign-in fails

An HTTP 429 means the server has limited attempts. It counts up to ten attempts per username and address and sixty per address per minute, including successful attempts. Users behind a proxy can share that address. A 503 during password login can mean Redis is unavailable. An administrator should check readiness first.

Keep the app private. For proxy login, only the trusted proxy should reach the app port. The proxy must replace incoming identity headers. [Proxy access and limits](../install.md#login-and-proxy-access)

[Next, open Overview](overview.md)

[All help pages](README.md)
