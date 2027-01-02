# Tele2Drive

Use your Telegram Saved Messages as a network drive on Windows.

**Experimental.** It has had only light testing. Keep another copy of anything
important. Heavy automated use may get a Telegram account limited. This project
is not affiliated with Telegram.

## Setup

1. You need 64-bit Python 3.8 or newer, and the Microsoft Visual C++ Redistributable (x64).
2. Clone or download this project. When you run it, it offers to install Python and the Visual C++ package with `winget`, or gives links.
3. Double-click `Telegram Drive.bat`. On first run a page opens in your browser: enter your
   own `api_id` and `api_hash` (from <https://my.telegram.org>), then your phone
   number, login code and, if you have one, your two-step password.
4. The drive appears as `T:`. Keep the window open. Press Ctrl+C there to stop.

The first run also asks whether to start the drive when you sign in to Windows.
To turn that off, press Win+R, enter `shell:startup` and delete
`Telegram Drive.bat` there. If you move this folder, delete that file and
`data\autostart-asked`, then run the drive again.

Next time, `Telegram Drive.bat` connects without asking. If `T:` is taken, run
`"Telegram Drive.bat" --drive U:`. The `tdlib` folder holds prebuilt TDLib, OpenSSL and zlib
DLLs with their licenses.

## What works

- Copy files to and from the drive, make folders, rename.
- Delete and overwrite are refused, so nothing in Telegram is removed.

## Limits

- Windows blocks downloads over about 50 MB through this kind of drive.
- Large uploads may time out. Editing files directly on the drive is unreliable.
- The size shown for the drive is that of your C: drive.
- Only files added through this tool are listed. In Telegram they appear as `part`.
- Files are not end-to-end encrypted.

## Keep safe

- `data\telegram\session` is your login. Anyone who copies it can use your account.
- `data\telegram\index.db` holds your file names. Back it up while the drive is
  stopped. Without it the files are very hard to put back together.
- Never commit or share the `data` folder.

## Command line

Stop the drive first, and log in with `Telegram Drive.bat` once.

    python tgdrive.py --telegram ls
    python tgdrive.py --telegram put "C:\path\file.txt" "folder/file.txt"
    python tgdrive.py --telegram get "folder/file.txt" copy.txt

## Building TDLib

Built from <https://github.com/tdlib/td> at commit
`9a39f2e94e80979bd874e115c1052b59135afceb` (1.8.73), with Visual Studio 2022
Build Tools, CMake, and gperf, OpenSSL and zlib from vcpkg (x64-windows), in
Release configuration, target `tdjson`. See TDLib's own build instructions.

## Tests

    python -m unittest

## License

MIT for this code. TDLib (Boost), OpenSSL (Apache 2.0) and zlib keep their own.
