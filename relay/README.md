# A relay for linked Macs

Macs that are linked need one small place that is always there. It keeps their
letters until every Mac has read them, says which Mac may speak, and hands out
shares of the limits. It cannot read any of it. What it decides, and why, is in
[Linked Macs](../docs/linked-macs.md).

This project runs no relay for you. You run one yourself, in one of two ways:

|  | A program on a machine of yours | A Worker on Cloudflare |
| --- | --- | --- |
| It is in | `cortex/link/server.py` | `relay/cloudflare` |
| It needs | a machine that stays awake, and TLS in front of it | a Cloudflare account |
| It costs | the machine | nothing, for one person |
| You look after | updates and backups | updates |
| Who sees [what a relay sees](#what-it-sees-and-what-it-does-not) | you | you and Cloudflare |

A Mac cannot tell them apart. **But a link lives at exactly one relay.** Two of
them would each let a Mac speak, and each give away the whole limit. So never put
two behind one address, and never start a copy while the original is running.

## The door key

Any address on the internet gets visitors. So every relay has a door key, and only
those who know it can open a link or invite a Mac. Others could read nothing either,
but they could fill the disk.

`openssl rand -hex 32` makes a good one. Cortex asks for the relay's address, such
as `wss://relay.example.com`, and for this key when you link the first Mac. Every
Mac that joins later is given both under seal.

**If a Mac was lost or sold,** unlink it on another one. It gets nothing new from
then on. But it still knows the door key and could use the relay for a link of its
own, so give the relay a new key: write it into the file and start the program again,
or on Cloudflare run `npx wrangler secret put DOOR_KEY`. Each of your Macs then says
that the relay wants another door key, and asks you for it. What it writes meanwhile
waits.

## On a machine of yours

A Mac mini, a small server or a home server will do, as long as it does not sleep.
A laptop is a poor place: nobody hears anybody while its lid is closed.

Its clock has to be right. While it is more than five minutes from a Mac's, that
Mac says so, and little more than a pause gets through. If the clock is set while
the relay runs, the relay notices within a minute, and everything goes on.

It needs Python 3.11 or newer and two packages. The Python that macOS brings is
older. After `brew install python@3.12`, write `python3.12` instead of `python3`.

```sh
git clone --depth 1 --filter=blob:none --sparse https://github.com/StevenWang-CY/cortex cortex-relay
cd cortex-relay
git sparse-checkout set cortex/link relay
python3 -m venv .venv
.venv/bin/pip install -r relay/requirements.txt
(umask 077; openssl rand -hex 32 > door-key)
.venv/bin/python -m cortex.link.server --data data --door-key-file door-key
```

`curl http://127.0.0.1:9474/` answers with one sentence. Stop it with Control-C.

| Option | Variable | What it says |
| --- | --- | --- |
| `--data` | `CORTEX_RELAY_DATA` | the folder for the records; it is created if it is not there |
| `--door-key-file` | `CORTEX_RELAY_DOOR_KEY_FILE` | the file with the door key, one line of at least 16 characters |
| `--name` | `CORTEX_RELAY_NAME` | the address your Macs dial, such as `relay.example.com`, with the port if it is not 443; whoever dialled another one is turned away |
| `--host` | `CORTEX_RELAY_HOST` | the address to listen on, `127.0.0.1` unless you say otherwise |
| `--port` | `CORTEX_RELAY_PORT` | the port to listen on, `9474` unless you say otherwise |

Set `--name` as soon as you know it. A Mac proves who it is by signing the address
it dialled together with a challenge. A false relay could try to pass your Mac's
answer on to yours; a relay that knows its own name does not play along.

### Something in front that speaks TLS

The relay speaks plain HTTP and listens only to its own machine. The letters are
sealed, but the door key is not, so nothing should reach it from outside without
TLS. Whatever you put in front has to do three things:

- pass on `Host` exactly as the Mac sent it, because that is the address it signed,
- add the visitor's address at the end of `X-Forwarded-For`, because visits are
  counted by address (the relay believes this only from its own machine),
- leave a connection open on which nobody has said anything for a minute.

Switch its log off as well. The names in the path are random, but they stay the
same, so a log shows which link was used when, and from where.

[Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) does all
of it by itself, certificate included:

```
relay.example.com {
    reverse_proxy 127.0.0.1:9474
}
```

nginx has to be told:

```nginx
location / {
    proxy_pass http://127.0.0.1:9474;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_read_timeout 5m;
    access_log off;
}
```

A **Cloudflare Tunnel** suits a machine at home: it needs no open port. TLS then
ends at Cloudflare, who can see what the relay sees, and the door key.

```sh
cloudflared tunnel login
cloudflared tunnel create cortex-relay     # prints an id and the path of a file
cloudflared tunnel route dns cortex-relay relay.example.com
cloudflared tunnel run cortex-relay
```

Before the last command, `~/.cloudflared/config.yml` needs that id and that path:

```yaml
url: http://127.0.0.1:9474
tunnel: 00000000-0000-0000-0000-000000000000
credentials-file: /path/to/00000000-0000-0000-0000-000000000000.json
```

When all of it runs, [see whether it works](#does-it-work).

### Starting by itself on a Mac mini

Follow the steps above in your home folder, so that the relay is in
`~/cortex-relay`. Then:

```sh
mkdir -p ~/Library/LaunchAgents
cp ~/cortex-relay/relay/cortex-relay.plist ~/Library/LaunchAgents/
nano ~/Library/LaunchAgents/cortex-relay.plist     # your address after --name
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/cortex-relay.plist
```

It runs **while you are logged in**. So that it is back after a power cut, the Mac
has to start and log in by itself. In System Settings, under Energy, let it start up
after a power failure and never sleep by itself. Under Users & Groups, choose who is
logged in automatically; macOS offers that only while FileVault is off. With
FileVault, the relay is back once you have logged in.

It writes to `~/cortex-relay/relay.log`, up to some 70 MB a year, and
`: > ~/cortex-relay/relay.log` empties that at any time.
`launchctl bootout gui/$(id -u)/cortex-relay` stops the relay.

### Starting by itself on a Linux server

Follow the steps above as root in `/opt`, so that the relay is in
`/opt/cortex-relay`. Then:

```sh
install -D -m 0400 /opt/cortex-relay/door-key /etc/cortex-relay/door-key
cp /opt/cortex-relay/relay/cortex-relay.service /etc/systemd/system/
systemctl edit --full cortex-relay     # your address after --name
systemctl enable --now cortex-relay
```

The records are in `/var/lib/cortex-relay`, and `journalctl -u cortex-relay` shows
the log.

### In a container

```sh
docker build -f relay/Containerfile -t cortex-relay .
sudo chown 9474 door-key     # the program in it runs as user 9474
docker run -d --name cortex-relay --restart unless-stopped --network host \
    -v cortex-relay:/data -v "$PWD/door-key:/door-key:ro" \
    -e CORTEX_RELAY_DOOR_KEY_FILE=/door-key -e CORTEX_RELAY_NAME=relay.example.com \
    cortex-relay
```

The records are in the volume `cortex-relay`. With `--network host` the relay listens
to the machine itself, and hears from the proxy who its visitors are. In a network of
its own, all of them would count as one.

### Its log

One line of JSON when it starts and stops, and one a minute if anything happened. If
something goes wrong it says so at once, and how often in the line of that minute. It
contains counts, reasons and places in the program, and no address, link or Mac.

```json
{"at": "2026-12-22T13:16:40Z", "event": "minute", "open": 2, "links": 1, "opened": 1, "letters": 41, "refused: door key needed": 3}
{"at": "2026-12-22T13:16:52Z", "event": "trouble", "what": "OperationalError SQLITE_FULL", "where": "server.py:206 keep"}
```

In the second line the disk is full. The Macs are told that something is wrong, go on
by themselves, and are served again as soon as there is room.

### Copies, and going back to one

The records are one SQLite file. This takes a copy while the relay is running, in
place of the last one:

```sh
sqlite3 data/relay.sqlite3 ".backup backup.sqlite3"
```

macOS brings `sqlite3` along; on Linux it is a package of that name. This goes back
to it, with the relay stopped:

```sh
rm data/relay.sqlite3*
cp backup.sqlite3 data/relay.sqlite3
```

On a Linux server the folder is `/var/lib/cortex-relay`, and the relay runs as a user
of its own, who has to own what root has put there:

```sh
chown --reference=/var/lib/cortex-relay /var/lib/cortex-relay/relay.sqlite3
```

The Macs notice that the relay knows less than they do, and hand in again what it
has lost. It learns from the first of them how often the floor has changed hands,
and grants it to nobody until any turn it has forgotten is over. Of the shares it
gave out since the copy it hears only as each Mac asks again. Until then, and at
most for a day, your Macs together may use more than the limit. If there is no
copy, or the Macs say afterwards that the relay tells a different story, link them
again, through the same relay: each of them has the whole history.

A copy tells a stranger nothing but what the relay itself can see. But it still
holds, sealed, what you have had erased since. So do not keep old ones.

### Updates, and moving

Stop it, `git pull`, install `relay/requirements.txt` again, start it. Your Macs
wait meanwhile and come back by themselves. A container is built anew instead, and
also only after `git pull`: the system in it is named by its fingerprint, so without
that you get the old one again. To move it to another machine, stop
it, take the folder with the records along, and let the same address lead to the
new machine. The address must not change: it is part of what the Macs sign.

## On Cloudflare

You need Node 22.19 or newer.

```sh
git clone --depth 1 --filter=blob:none --sparse https://github.com/StevenWang-CY/cortex cortex-relay
cd cortex-relay
git sparse-checkout set relay
cd relay/cloudflare
npm ci
npx wrangler login
npx wrangler deploy
npx wrangler secret put DOOR_KEY
```

`wrangler deploy` prints the relay's address. The last command asks for the door key,
and until it has one the relay lets nobody in. To use a domain of your own, see
`wrangler.jsonc`. For an update, `git pull`, then `npm ci` and `npx wrangler deploy`
again. `npx wrangler delete` removes the relay and all it keeps.

Each link gets a Durable Object of its own, which sleeps while nobody says
anything. Cloudflare looks after its records. There is no way to go back to an
older state from outside; if they were ever lost, you would link the Macs again.

**Costs.** A simulated day, three Macs and one person at work for ten hours, came to
1,700 letters and 3,100 written rows. The
[free plan](https://developers.cloudflare.com/durable-objects/platform/pricing/)
allows 100,000 rows and 100,000 requests a day (December 2026), and counts twenty
letters as one request. That is 3 % of it. But the allowance is for your whole
account, and a stranger who is turned away counts as well: seventy visits a minute
use up the day. Then the relay may not answer until midnight UTC, and the Macs go on
by themselves until then.

## Does it work?

Ask from any other machine, with your address in place of this one:

```sh
curl -i https://relay.example.com/v1/link/$(openssl rand -hex 16)
```

It has to say `401`: nobody gets in without the door key. Then show it the key:

```sh
curl -i https://relay.example.com/v1/link/$(openssl rand -hex 16) -H "Authorization: Bearer THE DOOR KEY"
```

`426` means that a Mac would get in. `401` means that this is not the key. `421`
means that the relay is called something else after `--name`, or that what stands in
front of it does not pass on `Host`. `503` on Cloudflare means that no door key is
set, or one of fewer than 16 characters.

## What it sees, and what it does not

| It sees | It does not see |
| --- | --- |
| from which addresses your Macs connect, and when | names of people or Macs |
| how many Macs there are, under random names, who let which in or shut it out, and their public keys | goals, pages, files, reasons |
| the size of each entry, rounded up, its time, and which Mac has read how far | what is in any entry |
| which Mac was used last, to the second, and when the right to speak changes hands | what was said |
| when one of them offers where you left off, and about how much that is | where that was |
| of each limit its height, its window, what is reserved of it and when something was used | what a limit is called |

An hour with a small limit is easily told from a day with a large one. So the relay
can work out when Cortex made a suggestion and when it spent money, though not about
what.

What the program drops is gone from its disk within a minute. At Cloudflare a Durable
Object can be [restored to any moment of the last thirty days][restore], so what was
dropped there is gone only after that. It is as sealed as before.

[restore]: https://developers.cloudflare.com/durable-objects/api/sqlite-storage-api/

The program knows an address only while it is connected and for two minutes more,
to count its visits, and writes it down nowhere. The Worker keeps none, and logging
is off in `wrangler.jsonc`; what Cloudflare records for itself is up to them.

A relay can hold letters back, or lose them. It cannot change one, make one up or
show two Macs two different histories without being noticed.

## Limits

These are there for strangers and for mistakes. A Mac that reaches one is sent
away, comes back, and goes on where it stopped. The reasons are beside the numbers,
in `cortex/link/server.py`.

| What | The program | The Worker |
| --- | --- | --- |
| Visits by one address in a minute | 60 | 60 |
| Open connections | 32 for one address, 200 in all | 32 for one link |
| To say who you are | 10 seconds and 4,096 characters | the same |
| One letter | 1,048,576 characters in at most 1,000 parts | the same |
| What is said in a minute | 3,000 letters or 32 MiB by one address | the same on one connection |
| Letters waiting for a Mac that does not read | 8 MiB, or two minutes | 8 MiB |
| One meeting of two Macs | 10 minutes, 6 letters of 262,144 characters | the same |

One address is one IPv4 address, or the 2^64 addresses that a home gets with IPv6.
Only a visit that would get in counts. And 100 letters and 1 MiB a minute are each
connection's own, so a Mac that says little is not sent away because another one at its
address says too much. There is no limit to what a link keeps.

## What was tried, and what was not

Tried, on one Mac with Apple silicon:

- The program with Python 3.11, 3.12 and 3.14. Two Macs, played by the code that
  runs in Cortex, link up, talk, take turns and lose the network, and the relay is
  killed in mid-stream again and again. No entry that it had confirmed was lost.
- The same behind nginx with TLS.
- The same with the Worker, in Cloudflare's own runtime but on this machine
  (`wrangler dev --local`).
- A disk that was full for a minute and a half, with the log on it. Every Mac was told
  that something is wrong, and served again as soon as there was room.
- Thirty connections from one address that send pings, letters or nothing at all, as
  fast as they can. A Mac at another address waited for a fraction of a second.
- 240,000 recorded steps, in which the Worker's translation of the relay gave the
  same answers as the original, to the character. It played each of them twice: as
  one relay, and built again before every step.
- The commands above for installing, for copies, for going back to one, and for seeing
  whether it works. The command in the property list, but not under `launchd`.

Not tried:

- Nothing was ever deployed. How fast Cloudflare answers, how often it drops a
  connection and what it counts is known only from its documentation. So is how soon
  it notices that a Mac has gone without a word. The program asks every half a minute;
  a Worker cannot.
- The container was never built. The systemd unit, Caddy and the Cloudflare Tunnel
  were never run. They are written after their documentation.
- Linux, a power cut, a real lid that closes, and a relay that has run for weeks.

To repeat what can be repeated, in a full checkout of this repository:

```sh
(cd relay/cloudflare && npm ci && npm run check && npm test)
alias pytest="uv run --project cortex --locked --extra dev pytest"
pytest cortex/tests/link/test_relay_server.py cortex/tests/link/test_relay_vectors.py
CORTEX_RELAY_WRANGLER=1 pytest cortex/tests/link/test_relay_server.py -k Worker
```
