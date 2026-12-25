# How a release is made and checked

A release begins with a tag. A workflow then builds, signs and checks the app for both
kinds of Mac and leaves it on GitHub as a draft. Somebody tries the draft on a Mac and
writes down what they saw, and only then does a second workflow make it public. Why
there are two of them is in [ADR 0006](adr/0006-traceable-macos-release.md) and
[ADR 0007](adr/0007-tiered-release-assurance.md).

## Making one

1. Set `version` in `cortex/pyproject.toml` and run `make generate`, which writes it
   into both extensions.
2. Give the version a heading in `CHANGELOG.md` that begins with `## [v0.8.0]`. What
   stands below it becomes the release notes.
3. When it is on `main`, tag that commit `v0.8.0` and push the tag.
   [`release.yml`](../.github/workflows/release.yml) begins by itself. It can be started
   again by hand for the same tag.
4. [Try the draft](#what-a-person-tries), and add your record and its evidence to it.
5. Start [*Publish validated macOS release*](../.github/workflows/publish-release.yml)
   with the tag and the tier that your record names.

## What the workflow does

It refuses a tag that names another version or a commit that is not on `main`, then runs
the tests of the app and of both extensions once more, and looks for known holes in
everything they are built from. After that, on one Mac with Apple silicon and one with
Intel:

- **Build**, from the lock files alone. For Intel that includes OpenSSL and `cryptography`,
  from their source: nobody offers them built for these Macs any more.
- **Sign**, from the inside out. The app itself gets one entitlement, for the camera, and
  nothing else in it gets any.
- **Notarize** the app, and then the disk image it is in. Both get Apple's ticket.
- **Look into the finished image**: version, processor and signatures are right, the app
  has at most 140 MB, and no key and no home folder of whoever built it is in it. The
  helper that a browser starts has to answer. The app has to start in an empty home
  without a screen or a camera, say that it is well, and end with nothing left behind.
- **Write down** what is in it, a checksum for every file, and what each check has said.
  GitHub attests which workflow built it, and from which commit.

If both are through, there is a draft. A release that is public is never replaced.

`make dmg` builds an image on your own Mac and looks into it in the same way. Without a
certificate it signs ad hoc, and Apple is not asked. That image is for the Mac it was
built on.

## What it needs

The part that signs runs in the environment `production-release` on GitHub, with these
secrets:

| Secret | What it is |
| --- | --- |
| `APPLE_DEVELOPER_ID_P12_BASE64`, `APPLE_DEVELOPER_ID_P12_PASSWORD` | the certificate *Developer ID Application*, and its password |
| `CORTEX_SIGN_IDENTITY` | the name of that certificate |
| `APPLE_TEMP_KEYCHAIN_PASSWORD` | any password, for a Keychain that exists during the run |
| `APPLE_NOTARY_KEY_P8_BASE64`, `APPLE_NOTARY_KEY_ID`, `APPLE_NOTARY_ISSUER_ID` | a key for App Store Connect |
| `APPLE_ID_USERNAME`, `APPLE_ID_APP_PASSWORD`, `APPLE_TEAM_ID` | or an Apple ID, with a password made for this app |

Of the last two rows it takes one, and all of it. The second workflow runs in an
environment of its own, `production-publish`, and needs no secret. Neither environment
asks anybody for an approval (December 2026): whoever may start the workflow may publish.

## When it stops

The log of the step that failed says why.

- **HTTP 403, "A required agreement is missing or has expired."** Apple has a new
  agreement, and the holder of the developer account has to accept it, on
  [developer.apple.com](https://developer.apple.com/account) and in App Store Connect. Then
  start the workflow again. The releases 0.5.0, 0.5.1 and 0.6.0 stopped here, and were
  never published.
- **`nobody knows who has made …`** A file is about to go into the app that is from no package
  in the lock file, mostly a library of the Mac that builds. Then it would be missing on
  every other one. 0.7.0 stopped here: [`install_python.sh`](../cortex/scripts/install_python.sh)
  says what became of that.
- **Notarization was not accepted.** The step prints the number of the request. Apple's
  log for that number names the file it does not like.
- **`release verification FAILED`.** The line behind it says what was wrong with the image.
- **A known hole in a library.** Update it. For the tools of the browser extension and for
  Intel alone, `cortex/security/` can hold an exception. It has a date, and after that the
  workflow stops again.

## What a person tries

Take the image from the draft, and an account on a Mac that Cortex has never been used
in. The five in the first rows have to pass, or nothing can be published.

| Case | What to try |
| --- | --- |
| `artifact.identity` | The four commands [below](#checking-a-download). |
| `install.launch` | Drag Cortex into Applications, eject the image, open it. macOS has no warning, there is a mark in the Dock and one in the menu bar, and the window takes the keyboard. |
| `browser.chrome_native` | Connect Chrome in Settings. From the popup there pause Cortex, quit it, start it again, and bring its window forward. |
| `runtime.lifecycle_camera_tcc` | Quit and open it three times. Let it look for a minute, and close the lid in the middle. Switch on *Look while I work*, and pause: the light goes out at once. Quit it while the light is on. Afterwards the light is out, no process is left and ports 9472 and 9473 are free. |
| `uninstall.cleanup` | [Remove it](setup.md#removing-it), and look whether anything of it is still there. |
| `onboarding.keyboard_voiceover` | The first steps with the keyboard alone, and once more with VoiceOver. |
| `permissions.deny_grant_revoke` | Refuse the camera, allow it, take it away again. Nothing else is asked for. |
| `credentials.keychain_containment` | Give Cortex a key for Claude. It is in the Keychain, and not in the log or in *Save a copy*. |
| `browser.edge_native` | The same as with Chrome. |
| `editor.vscode` | Connect VS Code, and remove the extension there again. |
| `authority.transaction_restore` | Agree to a suggestion and undo it, in the browser and in the editor. Undo one while the browser is closed: it is taken back when the browser is opened. |
| `fault.recovery` | End Cortex by force while something is being changed, then the browser. What the card says afterwards is true. |
| `update.migration` | Begin with the version before this one, and leave it running. Open this one from its image: it says that the other one still runs, and *Quit the other one* ends that. Then put it into Applications. Days, goals and settings are still there, and nothing is asked twice. |
| `export.delete` | Save a copy, then erase everything. The copy has all of it, and Days is empty. |
| `macs.linked` | Link two Macs through a relay. Pause one while the other is without a network: it is quiet as soon as it is back. Go from one to the other: what you left is offered there. Close the lid of one, and only the other speaks. Unlink one. |
| `sleep.night` | End the day in the evening and close the lid. In the morning the day before is whole, a new one begins, the pause is over, and nothing was measured in the night. |

What was seen goes into `manual-release-evidence-arm64.json`, or `-x86_64`, made from the
[template](release/manual-release-evidence.template.json) after its
[schema](release/manual-release-evidence.schema.json). Each case is `passed`, with a file
that shows it, or `not_run`, with a reason. Anything else stops the release. The files
are called `manual-evidence-arm64-` and something, and contain no names, pages or keys.

There are two tiers, and the release notes say which one it is. For `self-attested` the
person who built it has tried one kind of Mac, and the notes list every case that was
not run. For `independently-reviewed` somebody else has tried both kinds, and every case
has passed.

This says beforehand whether the records will do, with all files of the draft in one
folder:

```sh
uv run --project cortex --locked --extra dev python -m cortex.scripts.validate_release_records \
    --records-dir DRAFT --asset-dir DRAFT --expected-version 0.8.0 --expected-commit "$(git rev-parse HEAD)"
```

## Checking a download

In the folder with the image and the file of checksums:

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS-arm64
codesign --verify --strict --verbose=2 Cortex-0.8.0-macos-arm64.dmg
xcrun stapler validate Cortex-0.8.0-macos-arm64.dmg
spctl -a -vv --type open --context context:primary-signature Cortex-0.8.0-macos-arm64.dmg
```

The last one has to say `source=Notarized Developer ID`. The file of checksums also names
what is in the evidence archive; `--ignore-missing` passes over that. The release notes
have one more command, which asks GitHub who built the file.

## What the words mean

- **Signed**: it comes from whoever has the certificate, and nobody has changed it since.
- **Notarized**: Apple has looked for known malware, and has not tried it out.
- **Attested**: GitHub says which workflow built the file from which commit.
- **Ad hoc**: signed by nobody. For macOS every such build is another program, so it asks
  for the camera anew.

None of them says that the app does what it should. That rests on the tests, and on what
somebody has tried. Two builds of one commit are never the same to the byte, because
each signature carries its time.
