# Set up AnyDesk on the helper's device

Run the setup helper with Python 3.9+ from the skill folder. On Windows, substitute `py -3` for `python3`. On mobile, use the official store steps below or generate them from a computer.

```sh
python3 scripts/anydesk_setup.py plan
```

`plan` checks the current OS, CPU, desktop environment, and usual AnyDesk executable locations. Use `--anydesk ABSOLUTE_PATH` before the subcommand for a trusted existing portable client. Use `--target` for another device, and provide its CPU with `--arch` when downloading a desktop package for it. Run the client on the desktop you intend to use. For WSL, finish setup in the native Windows terminal. [Supported operating systems](https://support.anydesk.com/supported-operating-systems)

## Get the matching desktop package

Make an output folder, then run `download` to save the official package. The helper checks the file format and prints its path and SHA-256 digest so you can check that a transferred copy matches. Use your OS's publisher checks or the vendor's signed package repository to verify software before installation. Keep OS installation prompts enabled. [AnyDesk signing guidance](https://support.anydesk.com/how-do-i-make-sure-i-use-anydesk-with-the-new-certificate) · [Vendor installation guide](https://support.anydesk.com/docs/install-anydesk)

```sh
mkdir anydesk-download
python3 scripts/anydesk_setup.py download --out-dir anydesk-download
```

| Target | Setup on that device |
| --- | --- |
| Windows | Open the vendor EXE's **Properties → Digital Signatures** and check the publisher. Run the EXE as a portable client, or choose **Install AnyDesk** in its window. For Windows ARM, use the vendor page to choose the appropriate build. [Windows download](https://anydesk.com/en/downloads/windows) |
| macOS | Open the official DMG in Finder and follow its on-screen instructions. Open the app through Finder and follow any macOS approval prompts. [macOS download](https://anydesk.com/en/downloads/mac-os) · [Apple Gatekeeper guidance](https://support.apple.com/en-us/102445) |
| Linux | The default package is the portable archive. Extract it into a folder you own and open its AnyDesk executable. For a package install, use `download --format deb` on Debian, Ubuntu, or Mint, or `download --format rpm` for supported RPM systems. Install a local package with `sudo apt install ./PACKAGE.deb`, `sudo dnf install ./PACKAGE.rpm`, or `sudo zypper install ./PACKAGE.rpm` as appropriate. Use the actual filename from the helper. For signed repository updates, follow the vendor guides. [DEB repository](https://deb.anydesk.com/howto.html) · [RPM repository](https://rpm.anydesk.com/howto.html) · [Linux desktop requirements](https://support.anydesk.com/docs/anydesk-for-linux-raspberry-pi) |
| Raspberry Pi OS | The script selects the current ARM64 DEB by default. Install it using the Raspberry Pi OS package manager, then open AnyDesk under the normal desktop account. Check the vendor's compatibility table for other Raspberry Pi OS versions and builds. [Raspberry Pi download](https://anydesk.com/en/downloads/raspberry-pi) |
| FreeBSD | The helper selects the vendor-listed archive for x86-64 or i386. Extract it in a folder you own and follow the vendor instructions for that release and desktop. Use the client UI for session setup if desktop CLI commands are unavailable. [FreeBSD download](https://anydesk.com/en/downloads/freebsd) |

To stage a package for another computer, name both its OS and CPU. Use a different output folder if you already have a file with the same name.

```sh
python3 scripts/anydesk_setup.py download --target windows --arch amd64 --out-dir anydesk-download
python3 scripts/anydesk_setup.py download --target raspberry-pi --arch arm64 --out-dir anydesk-download
```

## Mobile, TV, and managed devices

- **Android.** Install the standard client from Google Play or the official Android page. Open it to read the phone's AnyDesk ID. Let AnyDesk identify the matching control plugin if input is needed. The phone owner handles the app's permissions and Android's screen-sharing prompt. [Android download](https://anydesk.com/en/downloads/android) · [Control plugins](https://support.anydesk.com/docs/android-control-plugins)
- **ChromeOS.** Use Google Play on a supported Chromebook. Request access from the administrator on a managed device. AnyDesk supports remote viewing of ChromeOS devices. [ChromeOS download](https://anydesk.com/en/downloads/chrome-os)
- **iOS, iPadOS, and tvOS.** Install from the official App Store. AnyDesk documents viewing limits on iPhone and iPad and outgoing sessions on Apple TV. Use a supported desktop if you need this skill's desktop helper. [Apple mobile and TV support](https://support.anydesk.com/anydesk-for-ios-ipados-tvos)
- **Other operating systems.** Use `plan --target other` for the vendor compatibility link. When there is no compatible client, run AnyDesk on an approved Windows, macOS, or Linux desktop.

Use `plan --target android`, `--target chromeos`, `--target ios`, or `--target tvos` from a computer to generate the relevant setup steps.

## Check the helper before sharing

From the logged-in helper's desktop, open the trusted client and check its readiness. Opening the client does not send a connection request.

```sh
python3 scripts/anydesk_setup.py open-client
python3 scripts/anydesk_help.py doctor
```

If the portable client is outside the usual locations, pass its absolute executable path to both commands. Once the client is online, use `doctor --show-id` in a private terminal and share that caller ID privately with the phone owner. Use interactive access on the phone and follow the [attended AnyDesk workflow](anydesk.md#review-and-open-the-request).

| Finding | Next step |
| --- | --- |
| No matching package | Check the OS and CPU on the device where AnyDesk will run. Re-run with the correct `--target` and `--arch`, or use the official page in the plan. |
| Download failed or returned an unexpected format | Open the official download page in your browser. Retry to a new folder if a file already exists. |
| Executable missing after install | Run from the native desktop under the account that installed it. Pass the absolute executable path for a portable or custom copy. |
| Client opens without an ID | Wait for the client to come online, then run `doctor` again. See the [connection troubleshooter](anydesk.md#recover-a-failed-handoff) for offline or unresponsive clients. |
