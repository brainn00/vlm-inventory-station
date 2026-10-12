# Python 3.9 test environment (developer tool, not part of the station)

This folder is a complete Python 3.9.25 environment with tkinter (Tk 8.6).
It was used to prove the station runs on Python 3.9, the version on the work
laptop until IT installs 3.12. All tests pass on it.

**The station does not need this folder.** It runs on any normal Python 3.9 or
newer. Nothing in `station/`, `app.py`, or `scripts/` uses it.

## How it was made

Created with Anaconda on a personal PC, on 2026-10-11:

```
conda create -p <folder> python=3.9 tk
```

Then copied here unchanged (5,649 files, about 144 MB).

## Use it

From the project folder:

```
tools\python39-env\python.exe -m unittest discover tests
tools\python39-env\python.exe app.py
```

## Read before using

- **Work computers:** do not install or run this on an RTX machine. Software there comes from the Software Catalog or an IT ticket. Copying Python from GitHub skips that process.
- **Licensing:** these packages come from Anaconda's default channel. Anaconda's terms require a paid license for organizations with 200 or more employees. Fine for personal use. Check before any work use.
- **Portable only in part:** conda environments record the folder they were created in. It ran correctly after being copied here, but some tools inside may still point to the old location. If anything misbehaves, recreate it with the command above.
- **Windows 64-bit only.**
- Python 3.9 reached end of life in October 2025. It gets no security fixes.
