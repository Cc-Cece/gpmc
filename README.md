# GPMC

English | [简体中文](README.zh-CN.md)

Google Photos Mobile Client based on the reverse-engineered mobile API. "Mobile" refers to the API it uses, not the platforms it runs on—GPMC is a cross-platform Python library and CLI.

This repository is the PicHarbor fork of [xob0t/gpmc](https://github.com/xob0t/gpmc). The upload core and CLI stay compatible with upstream; on top of it, this fork carries the shared Google Photos protocol layer used by [PicHarbor](https://github.com/Cc-Cece/PicHarbor) on desktop, iOS and Android. See [maintenance](docs/MAINTENANCE.md) and the [integration record](INTEGRATION-LOG.md) for how the clients consume locked snapshots of this code.

> [!IMPORTANT]
> The upstream PyPI package is not a substitute for the locked consumer snapshots used by PicHarbor clients.

![cli demo](media/gpmc-demo.webp)

## Features

- Unlimited uploads in original quality (can be disabled).
- Use as a CLI tool or Python library—no GUI required.
- Skips files already present in your account (based on hash check).
- Optional filename-based duplicate check (`--skip-existing-filenames`) to prevent re-uploading files with modified EXIF metadata if the filename already exists in the destination.
- Upload individual files or entire directories, with optional recursive scanning.
- Album creation based on directory structure or custom album name.
- Real-time progress tracking, including versioned NDJSON progress events for programmatic consumers.
- Configurable threads for faster uploads (default: 1).

If you'd prefer a GUI client, use [gotohp](https://github.com/xob0t/gotohp), or PicHarbor for a full backup client.

## PicHarbor additions

Beyond the upstream upload core, this fork adds the protocol layer PicHarbor clients share:

| Module | Purpose |
| --- | --- |
| `gpmc/auth.py` | Credential exchange: turn an Embedded Setup `oauth_token` cookie into reusable auth data |
| `gpmc/protocol.py` | Step-wise native transfer (prepare / submit / confirm), full cloud snapshot and cleanup-evidence queries |
| `gpmc/live.py` | Live Photo joint submission and association lookup |
| `gpmc/deadline.py` | Per-request timeouts, cancellation and isolated connections |
| `gpmc/media_access.py` | Restricted original-URL validation and access evidence (HEAD / single-byte GET) |
| `gpmc/errors.py` | Platform-independent error-code classification |
| `gpmc/harbor_core.py` | Backup task, scope, batch and proxy-selection decisions shared by the clients |

The CLI (`gpmc/cli.py`) and the upload pipeline remain upstream-compatible, so upstream protocol fixes merge with minimal conflict. There is intentionally no library browsing, download or cloud-deletion feature: GPMC is an upload channel.

## Installation

```bash
pip install --upgrade gpmc
```

## Usage

> [!NOTE]
> If auth_data is omitted, the `GP_AUTH_DATA` env variable will be used.

### Python Client

```python
from gpmc import Client

path = "/path/to/media_file.jpg"  # file or dir path
auth_data = "androidId=216e583113f43c75&app=com.google.android.app..."

client = Client(auth_data=auth_data)
output = client.upload(target=path, show_progress=True)

print(output)
# {"/absolute/path/to/media_file.jpg": "google_photos_media_key"}
```

`auth_data` may also be the cookie value copied from Google Embedded Setup:

```python
client = Client(auth_data="PASTE_COOKIE_VALUE_HERE")
```

### CLI

```bash
gpmc "/path/to/media_file.jpg" --progress --auth_data "androidId=216e583113f43c75&app=com.google.android.app..."
gpmc "/path/to/folder" --recursive --threads 4 --album "Trip"
```

For programmatic consumers, `--json-progress` writes one versioned JSON object per line (NDJSON) to stderr while keeping the final result on stdout:

```bash
gpmc "/path/to/media_file.jpg" --json-progress 2>progress.ndjson
```

Each event has a stable discriminator and version, for example:

```json
{"version":1,"type":"progress","operation":"upload","phase":"uploading","path":"/path/to/media_file.jpg","filename":"media_file.jpg","bytes_completed":1048576,"bytes_total":8388608}
```

Run `gpmc --help` for the full option list (albums, proxy, quality, file filters and more).

## auth_data? Where Do I Get Mine?

You only need to do this once.

### Option 1 - Browser sign-in

You can get a credential without an Android device by exchanging the `oauth_token` cookie from Google Embedded Setup.

1. Open <https://accounts.google.com/EmbeddedSetup> in your browser.
2. Sign in to the Google account you want to use and click **I agree**. The page may remain on a loading spinner after sign-in.
3. Open your browser developer tools and select **Application** (Chrome) or **Storage** (Firefox).
4. Open **Cookies**, select `https://accounts.google.com`, and copy the value of the `oauth_token` cookie.
5. Pass the cookie to gpmc as `auth_data`:

   ```python
   from gpmc import Client

   client = Client(auth_data="PASTE_COOKIE_VALUE_HERE")
   client.upload("/path/to/media_file.jpg")
   ```

   Or with the CLI:

   ```bash
   gpmc "/path/to/media_file.jpg" --auth_data "PASTE_COOKIE_VALUE_HERE"
   ```

> [!WARNING]
> Keep the cookie private because it can be used to access your account.

Credentials captured from newer Android 13+ Google Photos builds can include token-binding fields. Those credentials require the corresponding binding key from the device. Connect the rooted Android device over ADB and retry when gpmc reports that the auth token is encrypted.

### Option 2 - ReVanced. No root required

1. Install Google Photos ReVanced on your device.
    - Install GmsCore [https://github.com/ReVanced/GmsCore/releases](https://github.com/ReVanced/GmsCore/releases)
    - Install patched apk [https://github.com/j-hc/revanced-magisk-module/releases](https://github.com/j-hc/revanced-magisk-module/releases) or patch it yourself
2. Connect the device to your PC via ADB.
3. Open the terminal on your PC and execute

    Windows

    ```cmd
    adb logcat | Select-String -SimpleMatch 'auth%2Fphotos.native'
    ```

    Linux/Mac

    ```shell
    adb logcat | grep "auth%2Fphotos.native"
    ```

4. If you are already using ReVanced - remove Google Account from GmsCore.
5. Open Google Photos ReVanced on your device and log into your account.
6. One or more identical GmsCore logs should appear in the terminal.
7. Copy text from `androidId=` to the end of the line from any log.
8. That's it!

### Option 3 - Official apk. Root required

<details>
  <summary><strong>Click to expand</strong></summary>

1. Get a rooted android device or an emulator. Recommended Android versions 9-13
2. Connect the device to your PC via ADB.
3. Install [HTTP Toolkit](https://httptoolkit.com)
4. In HTTP Toolkit, select Intercept - `Android Device via ADB`. Filter traffic with

    ```text
    contains(https://www.googleapis.com/auth/photos.native)
    ```

    Or if you have an older version of Google Photos, try

    ```text
    contains(www.googleapis.com%2Fauth%2Fplus.photos.readwrite)
    ```

5. Open Google Photos app and login with your account.
6. A single request should appear.
   Copy request body as text.
   ![http_toolkit_tip](media/image.png)
7. Now you've got yourself your auth_data!

#### Troubleshooting

- __No Auth Request Intercepted__
  1. Log out of your Google account.
  2. Log in again.
  3. Try `Android App via Frida` interception method in HTTP Toolkit.

</details>

## Tools based on gpmc

- [PicHarbor](https://github.com/Cc-Cece/PicHarbor) - Google Photos backup client for desktop, iOS and Android, built on this fork
- Dockerized folder monitoring [Google Photos Uploader](https://github.com/giuseppe99barchetta/Google-Photos-Uploader) by @giuseppe99barchetta

## Upstream author's other Google Photos tools

- Web api python client: [https://github.com/xob0t/google_photos_web_client](https://github.com/xob0t/google_photos_web_client)
- Disguise any file as media for GP to accept and store it: [https://github.com/xob0t/gp-file-hide](https://github.com/xob0t/gp-file-hide)
- Manage library with bulk operations: [https://github.com/xob0t/Google-Photos-Toolkit](https://github.com/xob0t/Google-Photos-Toolkit)
