# passbench

a little terminal typing benchmark for a phrase you actually want to remember.

> use a dedicated practice phrase. don't type an account password, recovery phrase, api key, or anything else real. passbench stores a salted verifier; if someone copies it, they can still guess at it offline.

## install

### easy way

```sh
git clone https://github.com/iamanuclearwarhead/passbench
cd passbench
./install.sh
```

It detects your distro, checks Python, and puts Passbench in your user directories. It doesn't need sudo or the network unless Python 3.10+ is missing and you approve installing it. It also installs Bash, Fish, Zsh completions and the man page. Zsh may need the `fpath` line it prints.

If `~/.local/bin/passbench` already exists, the installer stops and leaves it alone. `--force` makes a timestamped backup before replacing it.

```sh
./install.sh status
./install.sh uninstall       # keeps your profiles and stats
./install.sh --prefix ~/apps/passbench
```

### other ways

```sh
pipx install .               # Python 3.10+
makepkg -si                  # Arch, from this checkout
```

## run it

```sh
passbench setup
passbench
passbench play --attempts 5
passbench play --minutes 3
passbench stats
```

Make more profiles with `passbench setup --name short-phrase`, then switch with `passbench config --profile short-phrase`.

Example output with synthetic practice data:

```text
PASSBENCH  profile: demo
Typing 18 chars | 1.6s | 51.0 WPM | 1 correction
Verified  1.57s  4.25 chars/s  51.0 WPM  corrections 1
Personal peak 51.0 WPM | history @
```

## commands

| command | does |
|---|---|
| `passbench setup [--name NAME]` | add or replace a practice profile |
| `passbench play [--profile NAME] [--attempts N] [--minutes N]` | practice |
| `passbench stats` | records, averages, accuracy, corrections, progress |
| `passbench history [--limit N]` | verified attempts |
| `passbench profiles` | profile names |
| `passbench config [--theme auto\|amber\|mono\|ascii]` | show or change settings |
| `passbench export [--format json\|csv] [--file PATH]` | export stats, never verifiers |
| `passbench reset` | remove stats after confirmation |
| `passbench migrate` | copy the old script's verifier after confirmation |

`--setup` and `--reset` still work too. `NO_COLOR` is respected.

## how the score works

The clock starts on the first printable character and stops on the last character still in the submitted phrase. Enter doesn't count. Corrections count each backspace. Wrong phrases count toward accuracy but never become speed records.

`chars/sec = (characters - 1) / seconds` and `WPM = chars/sec * 12` (the usual five-character word). The first key starts the clock, so its startup delay isn't included. One-character phrases aren't useful. WPM consistency is the population standard deviation across recorded attempts.

Terminal timing isn't laboratory timing: scheduling, keyboard repeat, Unicode code points and terminal buffering all affect it. Bracketed paste is ignored when supported; other paste methods aren't always detectable. Attempts under 20 ms aren't recorded.

## data

Settings and salted scrypt verifiers are in `~/.config/passbench-v1/`; stats are in `~/.local/state/passbench-v1/` (both follow XDG overrides). Files are written privately and atomically. Exports contain measurements, timestamps and profile names; no phrase, salt or verifier.

The old script's data stays where it is. `passbench migrate` asks you to type `migrate`, copies only its verifier, and leaves the original config and stats alone. Old aggregate stats can't be turned into attempt history, so they aren't imported.

Passbench doesn't send telemetry or make runtime network requests. The verifier isn't encrypted, and a copied one can be guessed offline. Python can't reliably wipe typed text from memory.

## dev

```sh
python -m pytest
python -m build
```

See [SECURITY.md](SECURITY.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [CHANGELOG.md](CHANGELOG.md).
