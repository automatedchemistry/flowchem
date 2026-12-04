# Install FlowChem Manager (Windows)

FlowChem Manager is a desktop program for running flowchem without typing any commands. It installs like any other
Windows program and brings everything it needs: you don't have to install Python or flowchem first, and it doesn't
change anything else on your computer.

Use this page if you don't program, or simply prefer clicking to typing commands. If you write Python code,
[install flowchem with pip](installation.md) instead.

```{note}
FlowChem Manager has the same version number as the flowchem it contains: FlowChem Manager 1.2.0 runs flowchem 1.2.0.
```

## What you need

- A computer with Windows 10 or Windows 11 (64-bit).
- About 400 MB of free disk space.
- An internet connection to download the installer. Once it's installed, FlowChem Manager only goes online to check
  for updates.

You don't need administrator rights (see step 2).

## Step 1: Download the installer

1. Open the [FlowChem Manager download page](https://github.com/automatedchemistry/flowchem-qt/releases/latest).
2. Under **Assets**, click the file whose name ends with `-setup.exe`, for example `FlowChem-Manager-1.2.0-setup.exe`.
   Your browser saves it, usually in your **Downloads** folder.

If your browser warns that the file isn't downloaded often, choose to keep it. FlowChem Manager is new, so browsers
don't know it yet.

## Step 2: Install it

1. Double-click the file you downloaded.
2. Windows may show a blue window titled **Windows protected your PC**. It appears because the installer isn't digitally
   signed yet; it doesn't mean that something is wrong. Click **More info**, then **Run anyway**.
3. Choose who can use FlowChem Manager:
   - **Install for all users (recommended)**: everyone who signs in to this computer can use it. You need administrator
     rights, and Windows asks for them.
   - **Install for me only**: only you can use it, and no administrator rights are needed. Choose this if you can't get
     administrator rights.
4. Read the license, select **I accept the agreement**, and click **Next**.
5. Keep the suggested folder and click **Next**.
6. If you want an icon on your desktop, tick **Create a desktop shortcut**. Click **Next**, then **Install**.
7. When the installation is complete, leave **Launch FlowChem Manager** ticked and click **Finish**.

## Step 3: Open FlowChem Manager

Open the **Start** menu and click **FlowChem Manager**, or double-click its desktop icon.

The window has four tabs:

| Tab | What it's for |
| --- | --- |
| **Config editor** | Write and save the configuration file: the list of your devices and how they're connected. |
| **Server** | Start and stop flowchem, and open the API browser: the web page where you control your devices. |
| **Discover** | Look for devices connected to this computer. |
| **Logs** | See what flowchem is doing, including error messages. |

When you close the window, FlowChem Manager keeps running in the notification area, next to the clock, so your devices
stay under control. To quit it, right-click its icon there and choose **Quit**.

## Step 4: Try it without a device

flowchem includes a pretend device for testing. Use it to check that everything works before you connect an
instrument.

1. In the **Config editor** tab, type these two lines into the large text box:

   ```toml
   [device.test-device]
   type = "FakeDevice"
   ```

2. Click **Save**. Choose a folder, for example **Documents**, name the file `flowchem_config.toml`, and click **Save**.
3. In the **Server** tab, click **Start**. At the bottom left, the red dot turns green and reads **Server running**.
4. Click **Open API browser**. Your web browser opens a page that lists `test-device` and the commands it accepts.
5. Back in FlowChem Manager, click **Stop**.

```{note}
The first time the server starts, Windows Firewall may ask whether to allow **Python** on your network. FlowChem Manager
runs flowchem with its own copy of Python, so the question is about FlowChem Manager. Click **Allow access** only if
other computers on your network should control your devices; this can require administrator rights. Otherwise click
**Cancel**: flowchem keeps working on this computer.
```

## Next steps

- Describe your real devices in the configuration file: see [Creating Configuration File](../How-ToGuide/configuration.md)
  and the [supported devices](../reference/devices/supported_devices.md), which lists what each device needs.
- Or let the **Discover** tab look for the devices connected to this computer. Then click **Copy to editor**, and check
  and complete the result before you save it.

```{warning}
Discover communicates with the devices connected to serial ports. Devices that flowchem doesn't support could be
placed in an unsafe state, so read the warning it shows before you continue.
```

## Update

Once a day, FlowChem Manager checks whether a new version is available. When there is one, an update icon appears at
the bottom right of the window, next to the **Light mode** or **Dark mode** button.

1. Point at the icon to see what's new.
2. If the server is running, stop it.
3. Click the icon, then **Yes**. FlowChem Manager downloads the new version, closes, installs it, and opens again.

If FlowChem Manager is installed for all users, Windows asks for administrator approval during the update. Your
configuration files and settings are kept.

## Uninstall

1. Quit FlowChem Manager: right-click its icon next to the clock and choose **Quit**.
2. Open **Settings**, then **Apps**. Find **FlowChem Manager** in the list (**Installed apps** in Windows 11,
   **Apps & features** in Windows 10) and choose **Uninstall**.

Your configuration files stay where you saved them, and FlowChem Manager's settings are kept in case you install it
again.

## Troubleshooting

**Windows says "Windows protected your PC".**
Click **More info**, then **Run anyway**. See step 2.

**FlowChem Manager is gone after I closed its window.**
It keeps running next to the clock: click its icon there (it may be hidden behind the **^** arrow), or open it again
from the Start menu.

**FlowChem Manager closes right after it starts.**
Look at the file `error.log`: in File Explorer, type `%USERPROFILE%\.flowchem-qt` in the address bar and press
**Enter**. Send this file when you ask for help.

**The server doesn't start.**
Open the **Logs** tab: flowchem writes there what went wrong, most often a mistake in the configuration file.

**The installer says the folder's path is too long.**
Go back and keep the suggested folder, or choose a folder with a shorter path.

**Still stuck?**
Ask on [GitHub](https://github.com/automatedchemistry/flowchem-qt/issues): describe what you did and what you saw, and
attach `error.log` if you have it.
