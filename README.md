<p align="center"><img src="src/pestillo/icons/pestillo.svg" width="96" alt=""></p>

<h1 align="center">Pestillo</h1>

<p align="center">Block the apps you choose, for as long as you choose. For Linux.</p>

![Pestillo](docs/screenshot.png)

- **Lists** of apps to block. Comes with Browsers, Games, Messaging and Everything.
- **Timer or pomodoro**, with free breaks in between.
- **Schedules** that start on their own (e.g. weekdays 9:00–13:00).
- **Hard to skip**: closing the window, killing the process or rebooting doesn't end a block. You can add time, not remove it. Strict mode can't be stopped at all.
- **Tray icon** and **stats**: time blocked per day and streak.
- Works with regular apps and Flatpaks. 10 languages.

## Install

```sh
# Arch: sudo pacman -S python-psutil python-pyqt6
# Debian/Ubuntu: sudo apt install python3-psutil python3-pyqt6
# Fedora: sudo dnf install python3-psutil python3-pyqt6
git clone https://github.com/juananzzz/pestillo.git
cd pestillo && ./install.sh
```

No root needed. Remove it with `./uninstall.sh`.

## Use

Open **Pestillo** from your app menu, or from a terminal:

```sh
pestillo start 50                 # block your last list for 50 min
pestillo start 25 -p 4 -b 5       # pomodoro: 4 × 25 min, 5 min breaks
pestillo status
```

`pestillo --help` lists the rest.

## Translations

English, Español, 中文, हिन्दी, العربية, Português, Français, Русский, Deutsch, 日本語.
To add or fix one, edit `src/pestillo/locales/<code>.json` and run `python3 tools/extract_strings.py --check`.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
