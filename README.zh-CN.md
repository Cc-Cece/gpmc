# GPMC

[English](README.md) | 简体中文

基于逆向 Google Photos 移动端 API 的客户端。「Mobile」指的是它使用的 API，不是运行平台——GPMC 是跨平台的 Python 库和命令行工具。

本仓库是 [xob0t/gpmc](https://github.com/xob0t/gpmc) 的 PicHarbor 分叉版。上传内核与 CLI 保持与上游兼容；在此之上，本分叉承载了 [PicHarbor](https://github.com/Cc-Cece/PicHarbor) 桌面端、iOS 与安卓三端共享的 Google Photos 协议层。客户端如何使用本代码的锁定快照，见[维护约定](docs/MAINTENANCE.md)与[集成记录](INTEGRATION-LOG.md)。

> [!IMPORTANT]
> 上游 PyPI 包不能替代 PicHarbor 客户端使用的锁定快照。

![CLI 演示](media/gpmc-demo.webp)

## 功能

- 原画质上传且不计配额（可关闭）。
- 可作命令行工具或 Python 库使用，无需 GUI。
- 哈希查重，跳过账号中已存在的文件。
- 可选按文件名查重（`--skip-existing-filenames`），避免 EXIF 被修改过的文件重复上传。
- 上传单个文件或整个目录，支持递归扫描。
- 按目录结构或指定名称创建相册。
- 实时进度显示，并提供带版本号的 NDJSON 进度事件供程序调用。
- 可配置上传线程数（默认 1）。

想要 GUI 客户端可用 [gotohp](https://github.com/xob0t/gotohp)；想要完整的备份客户端可用 PicHarbor。

## PicHarbor 新增部分

在上游上传内核之外，本分叉增加了 PicHarbor 三端共享的协议层：

| 模块 | 用途 |
| --- | --- |
| `gpmc/auth.py` | 凭据交换：把 Embedded Setup 的 `oauth_token` cookie 换成可复用的 auth data |
| `gpmc/protocol.py` | 原生传输分步接口（准备 / 提交 / 确认）、完整云端快照与清理证据查询 |
| `gpmc/live.py` | Live Photo 联合提交与关联查询 |
| `gpmc/deadline.py` | 请求级超时、取消与独立连接 |
| `gpmc/media_access.py` | 受限原件地址校验与访问证据（HEAD / 单字节 GET） |
| `gpmc/errors.py` | 平台无关的错误码分类 |
| `gpmc/harbor_core.py` | 三端共享的备份任务、范围、批次与代理选择决策 |

CLI（`gpmc/cli.py`）与上传管线保持上游兼容，上游协议修复可低冲突合并。本项目有意不提供图库浏览、下载与云端删除功能：GPMC 只是一个上传通道。

## 安装

```bash
pip install --upgrade gpmc
```

## 用法

> [!NOTE]
> 未传 auth_data 时，会使用环境变量 `GP_AUTH_DATA`。

### Python 库

```python
from gpmc import Client

path = "/path/to/media_file.jpg"  # 文件或目录路径
auth_data = "androidId=216e583113f43c75&app=com.google.android.app..."

client = Client(auth_data=auth_data)
output = client.upload(target=path, show_progress=True)

print(output)
# {"/absolute/path/to/media_file.jpg": "google_photos_media_key"}
```

`auth_data` 也可以是 Google Embedded Setup 的 cookie 值：

```python
client = Client(auth_data="PASTE_COOKIE_VALUE_HERE")
```

### 命令行

```bash
gpmc "/path/to/media_file.jpg" --progress --auth_data "androidId=216e583113f43c75&app=com.google.android.app..."
gpmc "/path/to/folder" --recursive --threads 4 --album "旅行"
```

供程序调用时，`--json-progress` 会把带版本号的 JSON 事件逐行（NDJSON）写到 stderr，最终结果仍输出到 stdout：

```bash
gpmc "/path/to/media_file.jpg" --json-progress 2>progress.ndjson
```

每个事件带稳定的类型标识与版本号，例如：

```json
{"version":1,"type":"progress","operation":"upload","phase":"uploading","path":"/path/to/media_file.jpg","filename":"media_file.jpg","bytes_completed":1048576,"bytes_total":8388608}
```

完整参数（相册、代理、画质、文件过滤等）见 `gpmc --help`。

## auth_data 从哪来？

只需获取一次。

### 方法一：浏览器登录

无需安卓设备，用 Google Embedded Setup 的 `oauth_token` cookie 交换凭据。

1. 在浏览器打开 <https://accounts.google.com/EmbeddedSetup>。
2. 登录要使用的 Google 账号并点击**我同意**。登录后页面可能一直停在加载动画。
3. 打开浏览器开发者工具，选择 **Application**（Chrome）或**存储**（Firefox）。
4. 打开 **Cookies**，选择 `https://accounts.google.com`，复制 `oauth_token` cookie 的值。
5. 把该 cookie 作为 `auth_data` 传给 gpmc：

   ```python
   from gpmc import Client

   client = Client(auth_data="PASTE_COOKIE_VALUE_HERE")
   client.upload("/path/to/media_file.jpg")
   ```

   或用命令行：

   ```bash
   gpmc "/path/to/media_file.jpg" --auth_data "PASTE_COOKIE_VALUE_HERE"
   ```

> [!WARNING]
> 请妥善保管该 cookie，它可用于访问你的账号。

从较新 Android 13+ 版 Google Photos 抓取的凭据可能包含 token 绑定字段，需要设备上的对应绑定密钥。当 gpmc 提示 auth token 已加密时，连接已 root 的安卓设备（ADB）后重试。

### 方法二：ReVanced，无需 root

1. 在设备上安装 Google Photos ReVanced。
    - 安装 GmsCore：[https://github.com/ReVanced/GmsCore/releases](https://github.com/ReVanced/GmsCore/releases)
    - 安装修补版 apk：[https://github.com/j-hc/revanced-magisk-module/releases](https://github.com/j-hc/revanced-magisk-module/releases)，或自行修补
2. 通过 ADB 把设备连到电脑。
3. 在电脑终端执行：

    Windows

    ```cmd
    adb logcat | Select-String -SimpleMatch 'auth%2Fphotos.native'
    ```

    Linux/Mac

    ```shell
    adb logcat | grep "auth%2Fphotos.native"
    ```

4. 如果已在用 ReVanced，先从 GmsCore 移除 Google 账号。
5. 打开设备上的 Google Photos ReVanced 并登录账号。
6. 终端会出现一条或多条相同的 GmsCore 日志。
7. 从任意一条日志复制 `androidId=` 到行尾的文本。
8. 完成！

### 方法三：官方 apk，需要 root

<details>
  <summary><strong>点击展开</strong></summary>

1. 准备已 root 的安卓设备或模拟器，推荐 Android 9-13。
2. 通过 ADB 把设备连到电脑。
3. 安装 [HTTP Toolkit](https://httptoolkit.com)。
4. 在 HTTP Toolkit 中选择 Intercept - `Android Device via ADB`，过滤流量：

    ```text
    contains(https://www.googleapis.com/auth/photos.native)
    ```

    旧版 Google Photos 可试：

    ```text
    contains(www.googleapis.com%2Fauth%2Fplus.photos.readwrite)
    ```

5. 打开 Google Photos 应用并登录账号。
6. 会出现一个请求，复制其请求体文本。
   ![http_toolkit_tip](media/image.png)
7. auth_data 到手！

#### 排查

- __未拦截到认证请求__
  1. 退出 Google 账号。
  2. 重新登录。
  3. 试 HTTP Toolkit 的 `Android App via Frida` 拦截方式。

</details>

## 基于 gpmc 的工具

- [PicHarbor](https://github.com/Cc-Cece/PicHarbor) - 基于本分叉的 Google Photos 备份客户端（桌面端、iOS、安卓）
- Docker 文件夹监控 [Google Photos Uploader](https://github.com/giuseppe99barchetta/Google-Photos-Uploader)（@giuseppe99barchetta）

## 上游作者的其他 Google Photos 工具

- Web API Python 客户端：[https://github.com/xob0t/google_photos_web_client](https://github.com/xob0t/google_photos_web_client)
- 把任意文件伪装成媒体存入 GP：[https://github.com/xob0t/gp-file-hide](https://github.com/xob0t/gp-file-hide)
- 图库批量管理：[https://github.com/xob0t/Google-Photos-Toolkit](https://github.com/xob0t/Google-Photos-Toolkit)
