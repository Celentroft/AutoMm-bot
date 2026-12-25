# Put the bot on a server

One small Linux VPS runs the bot, its website and the `https://` certificate. You need about 15 minutes, and:

- **A VPS** with Ubuntu or Debian and 1 GB of memory
- **A domain**, like `example.com`, only if you want the website. Without it, people configure the bot with `/setup`

## 1. Point the domain to the server

Where you bought the domain, add a DNS record: type `A`, name `@` (or `bot` for `bot.example.com`), value: the IP of the VPS.
Do it first, the certificate needs it.

## 2. Prepare the bot on Discord

On the [developer portal](https://discord.com/developers/applications), open your application (or *New Application*):

| Page | What to do |
|---|---|
| *Bot* | *Reset Token*, and keep it for the next step. Enable *Public Bot*, or nobody else can add it |
| *OAuth2* | *Reset Secret*, and keep it too. In *Redirects*, add `https://example.com/callback` with your domain |
| *General Information* | Terms of Service: `https://example.com/terms`. Privacy Policy: `https://example.com/privacy` |

The redirect must be exactly the same as your address, without anything after `/callback`.

## 3. Install it

Connect to the VPS (`ssh root@THE_IP`), then:

```
apt update && apt install -y git
git clone https://github.com/Celentroft/AutoMm-bot.git /opt/automm
cd /opt/automm
```

**Choose the mode now**, with `nano config.json`. `"demo"` for a first try without any real coin, `"main"` for real money. Then:

```
sudo bash deploy/install.sh
```

It installs Docker if it is missing, then asks for the token, the wallet, the address of the website and the client secret.
In `"main"` mode it shows your Apirone account and its key **one time: write them on paper.** They are the only way to the money if the VPS dies.

Open `https://example.com`. The first visit can take a minute, the time to get the certificate.

**Firewall:** if your VPS has one, open the ports 22, 80 and 443. Nothing else: the bot itself is not reachable from the internet.

## 4. Every day

Run these in `/opt/automm`:

| What | Command |
|---|---|
| See what it says | `docker compose logs -f` |
| Is it running ? | `docker compose ps` |
| Restart, after a change in `config.json` | `docker compose restart bot` |
| Stop | `docker compose down` |
| Change the token or the website | `sudo bash deploy/install.sh`, press Enter to keep a value |
| Update | `git pull && docker compose up -d --build` |

It starts again alone after a crash or a reboot. If `git pull` complains about `config.json`: `git stash`, `git pull`, then `git stash pop`.

To be warned when the bot is down, give `https://example.com/health` to any uptime service. It answers `ok` when Discord is connected.

The owner of the bot gets a private message when a payout is stuck, or when a server removes the bot in the middle of a deal.
Leave your private messages open to the bot.

## 5. Backups

The bot saves a full copy of the deals every day in `data/backup`, and keeps the last 7. They are on the same VPS, so **take them somewhere else**,
from your own computer:

```
scp -r root@THE_IP:/opt/automm/data/backup .
```

**To go back to a copy:**

```
docker compose down
cp data/backup/main-2026-01-31.db data/main.db
rm -f data/main.db-wal data/main.db-shm
chown 1000:1000 data/main.db
docker compose up -d
```

**To move to another VPS:** stop the bot on the old one, install it on the new one with the account and the key of your paper, then stop it, bring back
`data/main.db` like above, and start it. Never run the same bot in two places.

## 6. Before you give the link to everybody

- **Try a whole deal in `"demo"` mode** on your own server, alone, with the bot as the other person, then a very small one in `"main"` mode
- **Check the law first.** Keeping crypto for other people is a regulated activity. In the European Union it needs an authorisation (MiCA regulation),
  and the transition period of France ended on July 1, 2026. This is about you, the person who has the key, also if the bot is free
- **You hold the money of every server.** Keep `max_deal` low. `/wallet` shows what is there
- **Each server has its own staff**, and the staff decides the disputes. A dishonest one can help a friend. The bot says it on the first card of each deal
- **Discord limits a bot to 100 servers** until you verify it on the developer portal. Its page tells you when you can ask
- **Change `support` in `config.json`** to the place where people can reach you, like the invite of your server
- **Protect the VPS.** Who enters can read `data/.env` and take the money. Use an SSH key and no password, and install the updates of the system

## 7. It doesn't work

| What you see | Why |
|---|---|
| The browser says that the site is not safe, or nothing opens | The domain doesn't point to the VPS yet, or 80 and 443 are closed. `docker compose logs caddy` |
| *Invalid OAuth2 redirect_uri* on Discord | The redirect of step 2 is not exactly `https://your-address/callback` |
| *The login did not work* | Wrong client secret. Run the installation again |
| Friends can't add the bot | *Public Bot* is off |
| `Discord refused the token` | It was reset. Run the installation again with the new one |
| `Apirone: no answer` | Their service is down. The bot tries again alone, and nothing is lost |
