# Bluefold desktop

[Download Bluefold 0.3.0](https://github.com/bluefold-ai/bluefold/releases/tag/v0.3.0) for your operating system. The app includes Python, uv and the Bluefold interface. You can open it and work with local files without first setting up a development environment.

Training packages, model weights and third-party agents are separate. The first sample run installs a training tool and downloads a 272 MB base model. The training tool can take considerably more space than the model. For offline training, [prepare a kit](../README.md#without-internet) on a compatible machine.

## Check your download

Download [SHA256SUMS](https://github.com/bluefold-ai/bluefold/releases/download/v0.3.0/SHA256SUMS) from the same release. Run the command for your platform in the download folder, substituting the exact filename you downloaded.

| System | Command |
| --- | --- |
| macOS | `shasum -a 256 Bluefold-0.3.0-mac-arm64.dmg` |
| Windows PowerShell | `Get-FileHash -Algorithm SHA256 .\Bluefold-0.3.0-win-x64.exe` |
| Linux | `sha256sum Bluefold-0.3.0-linux-x64.AppImage` |

Compare the full hash with the line for your filename. Letter case is immaterial. If the values differ, stop and download the file again from the release page.

The macOS app is ad hoc signed and has no Apple notarization. The Windows installer is unsigned. A checksum verifies that the file matches the release manifest. It cannot establish the publisher’s identity. If your system blocks installation, keep the security settings in place. Use the [CLI](#command-line) if your policy allows it, or ask your administrator.

## macOS

The app requires macOS 13 or newer. Choose the [Apple silicon DMG](https://github.com/bluefold-ai/bluefold/releases/download/v0.3.0/Bluefold-0.3.0-mac-arm64.dmg) for an M-series Mac or the [Intel DMG](https://github.com/bluefold-ai/bluefold/releases/download/v0.3.0/Bluefold-0.3.0-mac-x64.dmg) for an Intel Mac. Open the disk image, drag Bluefold to Applications and launch it from there.

Local training requires Apple silicon. TRL requires macOS 14 or later and MLX-LM requires macOS 15 or later. On Intel, you can compare evaluation files and monitor logs. Use the Apple silicon build on an M-series Mac so the trainers see its native architecture.

## Windows

Run the [Windows x64 installer](https://github.com/bluefold-ai/bluefold/releases/download/v0.3.0/Bluefold-0.3.0-win-x64.exe) and open Bluefold. It starts in native Windows mode. WSL is optional for working with existing data and results.

| Task | Where to start |
| --- | --- |
| Create or reopen a local project | Select **New project** or **Open a folder** from the project menu. |
| Prepare SFT or DPO data | In **Prepare data**, drop one file to split it into training, practice and test files, or check separate files. Copy the output paths from the results. |
| Compare evaluations | In **Compare**, select **Before** and **After** files for the same questions, then choose **Compare**. |
| Inspect a running job | In **Watch**, enter a log path such as `C:\Training\logs`. With a project open, choose **Keep as a run** to save its metrics under **Runs**. |
| Browse integrations | **Tools** shows the catalog. Installation, training and agent planning require a supported training backend. |

### Train with WSL 2

The desktop app can start its bundled Linux backend in your **default x86-64 WSL 2 distribution**. You need an existing distribution with localhost forwarding enabled. Bluefold does not install WSL or change the default distribution.

1. In PowerShell, run `wsl --list --verbose`. Check that the default distribution, marked with an asterisk, uses version 2. Run `wsl --exec uname -m` and check for `x86_64`.
2. Choose **Bluefold → Restart with WSL 2**. On first use, Bluefold copies the bundled Linux runtime into your Linux home directory. The window title shows **(WSL 2)** once connected.
3. Create a project in the Linux environment. Choose **Train on the sample** for a first run. GPU training requires a compatible GPU and drivers available to the distribution.
4. Choose **Bluefold → Restart in Windows** to return to native mode.

Windows and Linux use separate home directories and project lists. Use paths that the active backend can read. For example, if Windows drive C is mounted at `/mnt/c`, the Linux path for `C:\Training\scores.csv` is `/mnt/c/Training/scores.csv`. Switching modes leaves your original project in place.

If the app cannot connect, reopen Bluefold in Windows mode. Check that your default WSL 2 distribution starts, can read the installation folder and forwards local ports to Windows. You can also install the CLI inside your distribution and use `bluefold open --no-browser` to print the local address.

## Linux

Choose one package for x86-64 Linux.

- **[AppImage](https://github.com/bluefold-ai/bluefold/releases/download/v0.3.0/Bluefold-0.3.0-linux-x64.AppImage)**. After checking the file, run `chmod +x Bluefold-0.3.0-linux-x64.AppImage`, then `./Bluefold-0.3.0-linux-x64.AppImage` from the same folder.
- **[Debian or Ubuntu package](https://github.com/bluefold-ai/bluefold/releases/download/v0.3.0/Bluefold-0.3.0-linux-x64.deb)**. Open the file in your package manager, install it and launch Bluefold from the applications menu.

The AppImage keeps a copy of its Python runtime under `$XDG_DATA_HOME/bluefold` (normally `~/.local/share/bluefold`) so training environments still work after the image unmounts.

For a machine without a graphical desktop, use the CLI or [connect to it over SSH](../README.md#a-graphics-card-of-your-own) from a training-capable Bluefold client.

## Command line

To install the standalone CLI, use Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) in the environment where you plan to work. For training on Windows, run these commands inside WSL 2.

```sh
uv tool install git+https://github.com/bluefold-ai/bluefold.git@v0.3.0
bluefold --version
bluefold
```

The last command opens the interface in your default browser. See the [terminal walkthrough](../README.md#command-line) for a complete sample run. You can use the desktop app without installing this separate CLI.

## Local files

- Bluefold creates new projects under `~/Bluefold`, or `%USERPROFILE%\Bluefold` in native Windows mode. **Open a folder** lets you choose a different location.
- The local backend keeps settings, tool environments and downloaded models under `~/.bluefold` by default. The `BLUEFOLD_HOME` environment variable changes this location.
- WSL 2 stores the bundled Linux runtime under `~/.local/share/bluefold` inside the distribution.

The desktop window connects to a local service on `127.0.0.1`. The app keeps its session cookie in memory. Closing the window ends the service it started. A service already running from the terminal remains under the terminal’s control. Detached training jobs can continue after the window closes. To stop training, use **Stop** on the run page.

Back up your project folders before removing a runtime or moving to another computer. Keep the local service address and any URLs containing a session key private.
