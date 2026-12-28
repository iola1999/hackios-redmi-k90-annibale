# k90prep

`k90prep` 是面向 REDMI K90（`annibale`）发布包准备流程的单文件纯 Go 工具（零第三方依赖、`CGO_ENABLED=0` 可交叉编译至 macOS、Linux、Windows），与现有 `tools/release/assemble.py` 并行工作。

## 1. 功能与子命令

- `k90prep verify-release --release DIR [--ipsw DIR] [--json]`：校验解压发布包内 `manifest.json` 声明的全部文件 SHA-256（拒绝目录穿越与符号链接逃逸），并可选核对本地 IPSW 镜像长度与哈希。
- `k90prep fetch-ipsw --url URL [--size N] [--list | --member NAME -o OUT]` 或 `--release DIR -o DIR`：经 HTTP `Range` 读取远端 ZIP64／ZIP32 中央目录，支持未压缩成员断点续传（`.part` 临时文件）与 Deflate 流式解压，完成字节长度、CRC-32 与可选 SHA-256 校验后原子落盘。
- `k90prep aea-key --in FILE.aea [--key-pem FILE]`：内置纯 Go RFC 9180 HPKE Base Mode（`DHKEM(P-256, HKDF-SHA256)` + `HKDF-SHA256` + `AES-256-GCM`），从 WKMS 公钥接口或本地 PEM 解包 AEA1 归档密钥。
- `k90prep decrypt-aea --in FILE.aea -o OUT [--key-b64 KEY | --key-pem FILE]`：完整校验并解密 AEA1 Profile 1 归档（验证根头、每簇头、每分段、尾部填充 HMAC-SHA256 与分段 SHA-256）；未压缩分段纯 Go 直接解密，LZFSE 分段可经外部 `lzfse` 可执行程序或现有 `tools/ipsw/aea.py` 处理。
- `k90prep extract-fw (--modem IMG | --bluetooth IMG) -o DIR`：纯 Go FAT16 提取器（支持 `.img` 与 `.img.gz`），包含 BPB 合法性检查、FAT32 显式拒绝、0 字节文件支持与簇链成环检测，输出与 `mk-fw-wifi.py`／`mk-fw-bt.py` 同格式的 `manifest.json`。
- `k90prep wifi-mac (--mac ADDR -o FILE | --check FILE)`：按 `xnuloader/wifi_mac.py` 规则校验单播非零出厂 MAC 并以 `0600` 权限原子写入。
- `k90prep assemble --release DIR --ipsw DIR --modem IMG --bluetooth IMG --zap FILE [...]`：串联发布包核验、固件提取和 `tools/release/assemble.py build`，支持 `--progress` 结构化进度行输出。默认使用 v1，临时启动使用 v3 或 v4 时指定 `--header-version 3` 或 `--header-version 4`。

## 2. 编译与测试

```sh
cd tools/k90prep
go test -race ./...
CGO_ENABLED=0 go build -o ../../out/k90prep .
```

跨平台交叉编译验证可通过宿主测试入口执行：`python3 tools/run-host-tests.py k90prep`。
