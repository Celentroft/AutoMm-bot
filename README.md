<p align="center"><img src="assets/hero.png" alt="AutoMm-bot: trade with strangers, the bot holds the money" width="100%"></p>

<p align="center">
  <a href="https://github.com/Celentroft/AutoMm-bot/actions/workflows/ci.yml"><img src="https://github.com/Celentroft/AutoMm-bot/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3DDC97" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/discord.py-2.7-5865F2" alt="discord.py 2.7">
  <img src="https://img.shields.io/badge/coins-11-3DDC97" alt="11 coins">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-gray" alt="MIT license"></a>
</p>

# Discord Auto-MiddleMan Bot !

<table>
  <tr>
    <td width="38%"><img src="assets/preview/film.gif" alt="Short film: the payment goes in the vault, the item is delivered, then the receiver is paid"></td>
    <td width="62%">

**Two strangers want to trade on Discord. Who goes first ? With this bot, nobody.**

The sender pays the bot, the bot locks the crypto, the receiver delivers, the sender confirms, the receiver gets paid.

- **11 coins on 9 networks**: BTC, LTC, ETH, SOL, USDT, USDC, BNB, TRX, GRAM (ex TON), DOGE, BCH
- **Nothing to sign up for**: the payments go through [Apirone](https://apirone.com), and the bot opens its own account
- **Nobody can pay themselves**: only the sender releases the money, only the receiver sends it back
- **It survives a crash**: a payout that was cut in the middle goes on after the restart, and leaves only once
- **One bot, many servers**: each one has its own staff, coins and channels, set on Discord or on the [website](#-the-website)

</td>
</tr>
</table>

### Try it in two minutes, alone and without any coin

```
git clone https://github.com/Celentroft/AutoMm-bot.git
cd AutoMm-bot
pip install -r requirements.txt
python main.py demo
```

It asks for the token of a Discord bot ([how to get one](#-installation)). Then start a deal with the bot itself: it plays the other person, and its
payment arrives after 30 seconds. No token yet ? `python tools/site.py` opens the website on http://localhost:8080, with a deal to play.

## Table Of Content

👑 [How it works](#-how-it-works) <br/>
✨ [Installation](#-installation) <br/>
🌐 [The website](#-the-website) <br/>
📜 [Commands](#-commands) <br/>
🪙 [Coins and fees](#-coins-and-fees) <br/>
🧪 [Configuration](#-configuration) <br/>
🔒 [Security](#-security) <br/>
🧾 [The computer burned](#-the-computer-burned) <br/>
🔁 [Coming from v1](#-coming-from-v1) <br/>
📁 [Structure](#-structure) <br/>

## 👑 How it works

<table>
  <tr>
    <td width="50%"><img src="assets/preview/roles.png" alt="Card of a new deal: roles, reputation of both people, coin and network"></td>
    <td width="50%"><img src="assets/preview/pay.png" alt="Payment card: exact amount, address and QR code"></td>
  </tr>
  <tr>
    <td><img src="assets/preview/funded.png" alt="Card of a locked payment: the receiver can deliver"></td>
    <td><img src="assets/preview/done.png" alt="Card of a finished deal: amount paid and link to the transaction"></td>
  </tr>
</table>

*The real cards of the bot with a made-up deal, drawn by [`tools/preview.py`](tools/preview.py).*

1. **Open a ticket** from the panel, with `/deal new`, or with a right click on a member. The price can be `25€`, `$30` or `0.5 LTC`
2. **Pick the coin and confirm the roles.** Everybody sees the reputation of the other person first
3. **The sender pays** the address of the deal. The bot checks the amount and waits for the confirmations
4. **The receiver delivers**, now that the money is locked
5. **The sender clicks `I got my item`**, the receiver types their own address and gets paid
6. **Both rate each other**, for the next people

A problem ? `Dispute` locks the money until the staff decides. The staff picks who gets it, and can never take it.

## ✨ Installation

**1. Create the bot** on the [Discord developer portal](https://discord.com/developers/applications): *New Application*, then *Bot*,
then *Reset Token* and copy it. No intent to enable.

**2. Start it** (Python 3.11 or newer) with `python main.py`. The first start asks for the token and opens your Apirone account, or takes the one
you already have. Then it prints the link to invite the bot.

> [!IMPORTANT]
> **Write the account and its key on paper.** They are the only way to the money.

**3. Configure it on your server** with `/setup`: pick a category for the tickets, a staff role, the coins, and send the panel.

| To test | Command | What happens |
|---|---|---|
| Alone, nothing real | `python main.py demo` | The bot plays the other person. Open a dispute too, it decides after 20 seconds |
| With a real blockchain | `"mode": "test"` in `config.json` | Bitcoin testnet, with free coins from a faucet |

Each mode has its own database, and says at the bottom of every card that nothing is real.

**On a VPS**, one script installs the bot, the website and its `https://` certificate: [`DEPLOY.md`](DEPLOY.md) explains it from zero.

## 🌐 The website

<img src="assets/preview/site.jpg" alt="First page of the website: trade with strangers, the bot holds the money">

It is in the bot, with nothing more to run. People play a deal with the real card, see what it costs, click `Add to Discord`, log in, and pick the settings
of their own server. It has no payout, no address and no key: **nothing on the site can move money.**

- **It starts when it has an address:** `python main.py setup` asks for it. Without an address there is no website, and `/setup` does the same job.
  Docker takes care of `https://`. Without Docker, the site waits on `127.0.0.1:8080`, behind the web server of your choice
- **Only the people with `Manage Server`** can change a server. The bot asks Discord again, it doesn't trust the login of last week
- **No tracking.** Nothing comes from another site except the pictures of the servers, and the only cookies are the ones of the login

## 📜 Commands

| Command | Who | What |
|---|---|---|
| `/deal new` | everybody | Open a ticket with a member. Also in the right click menu of a member, *Apps*, *Start a deal* |
| `/coins` | everybody | Accepted coins and their fees |
| `/profile` | everybody | Finished deals, different partners, volume and ratings of a member |
| `/help` `/ping` | everybody | The commands, the latency |
| `/deal list` | staff | Open deals of the server |
| `/deal info` | staff | Everything about one deal |
| `/setup` | whitelist | All the settings on one screen |
| `/whitelist add` `remove` `list` | admins | Who can use `/setup` without being an admin |
| `/wallet` | owner | What the bot holds on every server, and how much of it belongs to open deals |

*Staff* is the role picked in `/setup`. *Admins* are the people with `Manage Server`. *Owner* is the owner of the application on Discord, plus the ids in
`buyer`. Each one can also do what the ones above can do.

## 🪙 Coins and fees

| Network | Coins | Confirmed in |
|---|---|---|
| Bitcoin | BTC | about 10 minutes |
| Litecoin | LTC | about 3 minutes |
| Bitcoin Cash | BCH | about 10 minutes |
| Dogecoin | DOGE | about 15 minutes |
| Ethereum | ETH, USDT, USDC | about 13 minutes |
| BNB Chain | BNB, USDT, USDC | a few seconds |
| Tron | TRX, USDT | about 1 minute |
| Solana | SOL, USDT, USDC | a few seconds |
| TON | GRAM, USDT | a few seconds |

The sender pays the exact price, the fees come out of the payout. **The bot takes nothing.** There are two of them:

- **Apirone takes 1%** of a payout, and nothing of the small ones (under 20 USDT, 0.1 LTC, 0.0003 BTC...). A payment that arrives is free
- **The network takes its fee**: some cents most of the time, about $1.50 for USDT on Tron, up to $3 for USDT on Ethereum. For small deals,
  prefer USDT on BNB Chain or LTC. The smallest deal is 3 times this fee

The person who gets paid sees the exact amount before anything leaves.

*A new Apirone account is on a fixed price, 50 USDT per payout, made for very big payments. The bot changes it to 1% when it starts, and refuses to start
if it can't.*

## 🧪 Configuration

Everything about a server is in `/setup`. `config.json` is for the bot itself, and works without any change:

| Key | Default | What |
|---|---|---|
| `buyer` | `[]` | Discord ids of other owners |
| `color` | `"3DDC97"` | Color of the cards (hex) |
| `footer` | `"MiddleMan bot by scarlxrd"` | Text at the bottom of the cards |
| `mode` | `"main"` | `"demo"` for payments that arrive alone, `"test"` for the Bitcoin testnet |
| `max_deal` | `1000` | Biggest deal, in USD. `0` for no limit |
| `payment_timeout` | `60` | Minutes to pay before the deal is cancelled |
| `close_after` | `24` | Hours without a click or a message before a finished ticket is deleted, and before a deal that nobody confirmed is cancelled. `0` for never |
| `transcripts` | `false` | Save the messages and the files of a ticket in the logs when it closes. Needs the *Message Content Intent* in the developer portal |
| `support` | the issues of this repository | Link where people can ask for help, on the website |

The token, the account and its key are in `.env`, never in `config.json`. With Docker, this file is `data/.env`.

**A big server ?** Discord allows 50 channels in a category: when yours is full, the bot opens a second one, then a third one. It also
allows 500 channels on a server, and there the bot can't do anything: use a small `close_after`, like `1`.

## 🔒 Security

What the bot does for you:

- **One address per deal.** A payout takes the money of its own address, so a deal can't be paid twice or take the money of another one
- **Saved before it is sent.** After a crash, or if the answer of Apirone gets lost, the bot looks for the payout before it sends anything again
- **You get paid where you say.** The person who gets the money types their own address, checks it, and nobody else can do it
- **The staff can't steal.** In a dispute they choose between the two people. A staff member who is part of the deal can't decide
- **Nothing is lost after a cancellation.** Somebody pays too late ? The bot sees it during 7 days and opens a refund ticket
- **Texts of members are only texts.** No ping, no hidden link and no fake card in a deal

What it can't do:

- **Apirone holds the keys of the addresses.** It is a company in Estonia, and you have to trust it like you trust an exchange. Keep `max_deal` low,
  and don't leave money there after the deals
- **Who reads your `.env` can take the money.** Keep it on a computer that only you use
- **People have to trust you.** You have the key, so you can take the money. Say who you are on your server
- **It doesn't know who lies.** In a dispute, a human reads the proofs
- **It doesn't choose the staff.** On a public bot, each server has its own, and a dishonest one can help a friend. The first card of each deal says it
- **USDT and USDC can be frozen** by the companies that make them
- **No professional audited this code.** It has a lot of tests, and you can read it

> [!WARNING]
> **Before you open it to the public:** keeping crypto for other people is a regulated activity in many countries. In the European Union it needs
> an authorisation (MiCA regulation), and the transition period of France ended on July 1, 2026. Check what the law asks you, and use the `demo` mode
> until then. You are responsible for what you do with this bot.

## 🧾 The computer burned

You only need the account and the key that you wrote on paper:

- **To move the money by hand**, open the [Apirone dashboard](https://apirone.com/dashboard/) with them. `/wallet` shows what is there, also when
  somebody paid too much or with the wrong coin
- **To start again**, install the bot on another computer and type them in the setup

The deals are in `data/`, with a copy per day in `data/backup`. Take it somewhere else sometimes: without it the money is still there, but nobody
knows which deal it belongs to.

## 🔁 Coming from v1

**Finish your open deals before you update:** v2 doesn't know the wallets of v1. Old `config.json` files still work, only `buyer`, `color`
and `footer` are used.

<details>
<summary>What changed</summary>

| v1 | v2 |
|---|---|
| Litecoin only, with a BlockCypher key | 11 coins on 9 networks, and no key to ask for |
| The sender typed the address of the receiver, and could refund themselves after the delivery | Each person can only pay the other one |
| The keys of the wallets were kept in memory: a restart lost the money | Every step is saved, a restart loses nothing |
| Any amount was a good payment, and a paid deal could be cancelled | The amount and the confirmations are checked, a paid deal can't be cancelled |
| One command per setting, a token in `config.json` | One `/setup` screen, a token in `.env` |
| Embeds, and a bot that froze during each request | One card per deal with Components V2, everything is async |

</details>

## 📁 Structure

```
AutoMm-bot/
├── 📄 main.py                    # Starts the bot
├── 📄 config.json                # Color, limits, mode
├── 📁 core/
│   ├── deals.py                  # The rules: who can do what, and when
│   ├── apirone.py                # The only file that talks to Apirone
│   ├── demo.py                   # The same, with nothing real
│   ├── coins.py                  # List of the coins: one line for each
│   ├── prices.py                 # What a coin is worth
│   ├── database.py               # SQLite
│   └── cardBuilder.py            # Components V2 card
├── 📁 commands/                  # Slash commands
├── 📁 events/                    # Payments watcher, mentions, servers
├── 📁 views/                     # Cards, buttons, menus and forms
├── 📁 functions/                 # Tickets, texts, rights, settings of a server
├── 📁 web/                       # The website: pages, login with Discord, the deal to play
├── 📁 deploy/                    # Installation on a VPS
├── 📁 loaders/                   # Loads commands and events
├── 📁 assets/                    # Banners and icons, kit.svg has every shape
├── 📁 tools/                     # Shows the cards and the website without Discord
└── 📁 tests/                     # Nothing goes on the internet, no real money
```

**Run the tests:** `pip install -r requirements-dev.txt`, then `pytest`.

**Add a coin:** when [Apirone has a new one](https://apirone.com/docs/currencies), it is one line in [`core/coins.py`](core/coins.py) and one icon
of 128x128 in `assets/coins/`.

## Please star this repository !

Made by [Celentroft](https://github.com/Celentroft) ・ [Telegram](https://t.me/scarlxrd_1337) ・ [MIT license](LICENSE)
