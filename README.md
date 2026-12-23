# BVille Retro PS3 catalogue

The app list behind **Crossflow**, a homebrew store for the PlayStation 3. There is no server: this repository is the database, and packages stay with the people who made them.

## Get Crossflow

[Download the latest release](https://github.com/bvilleretro/database-ps3/releases/latest) and install it with Package Manager. You need a PS3 that runs homebrew.

## Ask for an app to be added

1. [Open a request](../../issues/new?template=add-app.yml) and fill in the form.
2. Within a few minutes a bot downloads the package, opens it and replies with what it found. If something is wrong, edit your request and it checks again.
3. The maintainer decides. Accepted apps appear in Crossflow within a few minutes.

Homebrew only. No commercial games, no game dumps, and no packages that contain someone else's game files.
If the app is released on GitHub, new releases appear in the store by themselves, usually within six hours.
**Developers:** to change or remove your app's entry, open an issue.

## For the maintainer

- **Accept:** read the bot's reply, then add the `approved` label. If the request or the package changed after that reply, nothing is published and you are asked to look again.
- **Refuse:** close the issue.
- **Remove an app:** delete `apps/<id>.json`.
- **Feature an app on the home screen:** set `"featured": true` in its file.
- **Rebuild now:** Actions > Build catalogue > Run workflow.

The checks prove that a file is a complete PS3 package with a valid app ID. They cannot tell whether it is safe, legal or any good. That judgement is yours.

## Files

| Path | What it is |
|---|---|
| `apps/` | one file per app, written by the bot or by hand |
| `catalog.json`, `art/`, `cache/` | generated, do not edit |
| `shots/<id>/` | screenshots |
| `database.json` | the earlier list, kept unchanged. Crossflow does not read it |

App names, icons and pictures belong to their owners. Not affiliated with Sony.
