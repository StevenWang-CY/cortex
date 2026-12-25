# Security

## You have found a hole

Tell it [in private](https://github.com/StevenWang-CY/cortex/security/advisories/new), and not in an
issue, which everybody can read. Say which version it is, what you did, and what came of it. Leave out
keys and other people's data. If that page does not open for you, write an issue that says only that you
have found something, and nothing of what it is. You will be asked in private.

One person looks after this project, as well as they can. Nobody can promise when you will hear.
Only the latest release gets fixes.

## What is protected, and against whom

What Cortex has to protect is your days, what you are working on, the key for Claude, and that nothing
is opened or changed without your press.

| Who | What they could try | What stops them | What remains |
| --- | --- | --- | --- |
| **A web page** | To talk to Cortex, since every page can reach this Mac. To lie to the extension. | Pages are turned away by where they come from, and both ports want a key that no page can read. What a page says to the extension is checked like the words of any stranger. | It can find out that something listens on these ports. |
| **Another account on this Mac** | To read the files, to use the ports, or to take them while Cortex isn’t running, so that your browser and your editor talk to it instead. | The files and the key belong to your account alone. Both ends of a connection [prove that they know the key](docs/interfaces.md#the-greeting), and neither says it. Cortex goes first, and whoever cannot do it hears nothing more. To hand on every word to the real Cortex is of no use: the proof says where Cortex listens, and since when. | Without the key it learns which version runs and since when. In the place of Cortex it learns that a browser or an editor of yours calls, and which one. It can keep Cortex from starting, and Cortex says so. An administrator can read everything. |
| **Another program in your account** | To read the key and the database, and to press for you. | Nothing: it can do what you can. Only for what is in the Keychain macOS asks you, before it hands that to anybody else. | Everything else. |
| **Somebody in your network** | To listen, or to connect. | Both ports exist for this Mac alone. What leaves it goes through TLS. | Nothing that we know of. |
| **Whoever runs the relay**, or has broken into it | To read, change or withhold what your Macs tell each other. | Every letter is sealed with a key that only your Macs have, signed, and one of a chain. They notice if one was changed or made up, and if one is missing that another Mac has mentioned. | It sees [who connects, when, and how much is sent](docs/linked-macs.md#what-the-relay-sees). It can keep your Macs apart, let two speak at once, and lend out more of a limit than there is. |
| **A stranger who finds the relay** | To use it, or to come into your link. | A door key. To come in, also a code of sixteen letters that works once, for ten minutes, and your yes on the other Mac. | They can knock until it is slow for you. |
| **Whoever has a Mac that you lost** | To go on listening. | [Unlink it](docs/setup.md#another-mac) on another one, and the others get a new key. Then give the relay a new door key. | What it had, it has. Cortex does not encrypt its files: that is for FileVault. Take back its key at Anthropic, Amazon or Google. |
| **Words on a page or in a file** that want to steer Claude | To have it open something or say something in their favour. | Claude gets them as something that stands on your screen. What it answers is words and one step, a page or a search. A page opens only on [sites that Cortex knows](cortex/services/llm_engine/addresses.py), anything else is a search, and nothing happens before you press. | A bad suggestion, in words that sound right. Read what the button says. |
| **Whoever watches while you share your screen** | To read along. | While others can see it Cortex shows no words of yours. It looks every five seconds. | What stood there until then, and the names of your Macs. |

Even with the key nobody can have more done than you could agree to. An extension does five things and
no others, and can take back each of them: it opens a page or a search, brings a tab forward, and shows
a line of a file, here or in another project. It wants a permission for exactly that, no older than five
minutes.

What reaches Claude is a matter of its own. What looks like a key or a password is taken out, and not every
secret looks like one. [Privacy](docs/privacy.md#to-claude) says what goes, and who keeps it.

A release is signed, notarized by Apple, and attested by GitHub.
[Checking a download](docs/release.md#checking-a-download) has four commands for that. Cortex does not
update itself.

## What is no hole

- That a program in your own account, or an administrator, can read what Cortex has kept.
- That Claude is wrong. But words that open something other than what the table says are one.
- That a password without any sign of being one goes along in a request. But a key of a well-known kind that
  is not taken out is a mistake, and worth a report.
- A known hole in a tool that only builds the extensions. `cortex/security/` lists those that have no fix
  yet, each with a date by which that is looked at again.
