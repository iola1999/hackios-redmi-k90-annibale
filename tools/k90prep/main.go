package main

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
)

type progressReporter struct {
	structured bool
	out        io.Writer
}

func (p progressReporter) Step(name string) {
	if p.structured {
		fmt.Fprintf(p.out, "step %s\n", name)
	}
}

func (p progressReporter) Progress(done, total int64) {
	if p.structured {
		fmt.Fprintf(p.out, "progress %d %d\n", done, total)
	}
}

func main() {
	if len(os.Args) < 2 {
		usage(os.Stderr)
		os.Exit(2)
	}
	var err error
	switch os.Args[1] {
	case "verify-release":
		err = cmdVerifyRelease(os.Args[2:])
	case "fetch-ipsw":
		err = cmdFetchIPSW(os.Args[2:])
	case "aea-key":
		err = cmdAEAKey(os.Args[2:])
	case "decrypt-aea":
		err = cmdDecryptAEA(os.Args[2:])
	case "extract-fw":
		err = cmdExtractFW(os.Args[2:])
	case "wifi-mac":
		err = cmdWifiMAC(os.Args[2:])
	case "assemble":
		err = cmdAssemble(os.Args[2:])
	case "-h", "--help", "help":
		usage(os.Stdout)
		return
	default:
		fmt.Fprintf(os.Stderr, "k90prep: unknown subcommand %q\n", os.Args[1])
		usage(os.Stderr)
		os.Exit(2)
	}
	if err != nil {
		fmt.Fprintf(os.Stderr, "k90prep: %v\n", err)
		os.Exit(1)
	}
}

func usage(w io.Writer) {
	fmt.Fprintln(w, `usage: k90prep <command> [flags]

Commands:
  verify-release  Verify an unpacked HackiOS release manifest.json (and optional IPSW dir)
  fetch-ipsw      List or resumable-download members from a remote ZIP64/ZIP32 IPSW via HTTP Range
  aea-key         Unwrap an AEA1 archive key via RFC 9180 HPKE (WKMS URL or local PEM private key)
  decrypt-aea     Authenticate and decrypt an AEA1 Profile 1 archive
  extract-fw      Extract WCN7850 Wi-Fi (modem_a) or Bluetooth (bluetooth_a) FAT16 firmware images
  wifi-mac        Validate and save a factory Wi-Fi MAC address (mode 0600)
  assemble        Run release verification, firmware extraction, and optional assemble.py sealing`)
}

func cmdVerifyRelease(args []string) error {
	fs := flag.NewFlagSet("verify-release", flag.ContinueOnError)
	releaseDir := fs.String("release", ".", "unpacked release directory containing manifest.json")
	ipswDir := fs.String("ipsw", "", "optional IPSW directory to check os/systemos/appos/kernelcache")
	asJSON := fs.Bool("json", false, "print verification summary as JSON")
	prog := fs.Bool("progress", false, "emit machine-readable step/progress lines")
	if err := fs.Parse(args); err != nil {
		return err
	}
	rep := progressReporter{structured: *prog, out: os.Stdout}
	rep.Step("verify-release")
	manifest, count, err := VerifyRelease(*releaseDir, rep.Progress)
	if err != nil {
		return err
	}
	var ipswChecked int
	if *ipswDir != "" {
		rep.Step("verify-ipsw")
		ipswChecked, err = VerifyIPSWDir(manifest, *ipswDir)
		if err != nil {
			return err
		}
	}
	if *asJSON {
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		return enc.Encode(map[string]any{
			"release_dir":  *releaseDir,
			"files_ok":     count,
			"ipsw_checked": ipswChecked,
			"volume":       manifest.Volume,
		})
	}
	fmt.Printf("k90prep: verified %d release files", count)
	if ipswChecked > 0 {
		fmt.Printf(" and %d IPSW artifacts", ipswChecked)
	}
	fmt.Println()
	return nil
}

func cmdFetchIPSW(args []string) error {
	fs := flag.NewFlagSet("fetch-ipsw", flag.ContinueOnError)
	urlStr := fs.String("url", "", "remote IPSW URL")
	size := fs.Int64("size", 0, "total remote archive size in bytes (optional: probed via HEAD if 0)")
	listOnly := fs.Bool("list", false, "list remote ZIP central directory entries")
	member := fs.String("member", "", "single member path to download")
	outPath := fs.String("o", "", "output file (with --member) or directory (with --release)")
	expectSHA := fs.String("sha256", "", "optional expected SHA-256 hex digest for --member")
	releaseDir := fs.String("release", "", "unpacked release directory whose manifest.json names IPSW members")
	attempts := fs.Int("attempts", 10, "maximum download retry attempts")
	prog := fs.Bool("progress", false, "emit machine-readable step/progress lines")
	if err := fs.Parse(args); err != nil {
		return err
	}
	rep := progressReporter{structured: *prog, out: os.Stdout}
	client := &http.Client{Timeout: 120 * time.Second}
	ctx := context.Background()

	if *releaseDir != "" {
		if *outPath == "" {
			return errors.New("fetch-ipsw --release requires -o DIR")
		}
		manifest, err := LoadManifest(filepath.Join(*releaseDir, "manifest.json"))
		if err != nil {
			return err
		}
		if err := os.MkdirAll(*outPath, 0o755); err != nil {
			return err
		}
		rep.Step("fetch-ipsw-dir")
		entries, err := ListRemoteZIP(ctx, client, manifest.IOS.IPSW.URL, manifest.IOS.IPSW.ZipBytes)
		if err != nil {
			return err
		}
		byName := make(map[string]ZipMember, len(entries))
		for _, e := range entries {
			byName[e.Name] = e
		}
		for _, key := range []string{"os", "systemos", "appos", "kernelcache"} {
			mName := manifest.IOS.IPSW.Members[key]
			if mName == "" {
				continue
			}
			m, ok := byName[mName]
			if !ok {
				return fmt.Errorf("member %q (%s) not found in remote archive", mName, key)
			}
			dest := filepath.Join(*outPath, filepath.Base(mName))
			rep.Step("download-" + key)
			opts := DownloadOptions{Attempts: *attempts, Progress: rep.Progress}
			if _, err := DownloadMember(ctx, client, manifest.IOS.IPSW.URL, manifest.IOS.IPSW.ZipBytes, m, dest, opts); err != nil {
				return fmt.Errorf("%s: %w", mName, err)
			}
			fmt.Printf("k90prep: fetched %s (%d bytes)\n", dest, m.UncompressedSize)
		}
		return nil
	}

	if *urlStr == "" {
		return errors.New("fetch-ipsw requires --url URL or --release DIR")
	}
	totalSize := *size
	if totalSize <= 0 {
		var err error
		totalSize, err = ProbeRemoteSize(ctx, client, *urlStr)
		if err != nil {
			return err
		}
	}
	entries, err := ListRemoteZIP(ctx, client, *urlStr, totalSize)
	if err != nil {
		return err
	}
	if *listOnly {
		for _, e := range entries {
			fmt.Printf("%12d  m=%d  crc=%08x  %s\n", e.UncompressedSize, e.Method, e.CRC32, e.Name)
		}
		return nil
	}
	if *member == "" || *outPath == "" {
		return errors.New("fetch-ipsw requires --list or both --member and -o")
	}
	for _, e := range entries {
		if e.Name == *member {
			rep.Step("fetch-ipsw")
			opts := DownloadOptions{
				Attempts:     *attempts,
				ExpectSHA256: strings.ToLower(strings.TrimSpace(*expectSHA)),
				Progress:     rep.Progress,
			}
			got, err := DownloadMember(ctx, client, *urlStr, totalSize, e, *outPath, opts)
			if err != nil {
				return err
			}
			fmt.Printf("k90prep: %s: %d bytes (crc32 %08x, sha256 %s)\n", *outPath, got.Bytes, got.CRC32, got.SHA256)
			return nil
		}
	}
	return fmt.Errorf("member %q not found in archive", *member)
}

func cmdAEAKey(args []string) error {
	fs := flag.NewFlagSet("aea-key", flag.ContinueOnError)
	inPath := fs.String("in", "", "input .aea file")
	pemPath := fs.String("key-pem", "", "optional local PEM private key (skips network WKMS fetch)")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *inPath == "" {
		return errors.New("aea-key requires --in FILE.aea")
	}
	key, err := ResolveAEAKey(context.Background(), *inPath, *pemPath, &http.Client{Timeout: 30 * time.Second})
	if err != nil {
		return err
	}
	fmt.Println(base64.StdEncoding.EncodeToString(key))
	return nil
}

func cmdDecryptAEA(args []string) error {
	fs := flag.NewFlagSet("decrypt-aea", flag.ContinueOnError)
	inPath := fs.String("in", "", "input .aea file")
	outPath := fs.String("o", "", "output decrypted file")
	keyB64 := fs.String("key-b64", "", "base64 symmetric key (optional: unwraps via WKMS/PEM if empty)")
	pemPath := fs.String("key-pem", "", "optional local PEM private key")
	lzfseBin := fs.String("lzfse-bin", "", "optional path to lzfse CLI tool for LZFSE-compressed segments")
	prog := fs.Bool("progress", false, "emit machine-readable step/progress lines")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *inPath == "" || *outPath == "" {
		return errors.New("decrypt-aea requires --in FILE.aea and -o OUT")
	}
	var key []byte
	var err error
	if *keyB64 != "" {
		key, err = base64.StdEncoding.DecodeString(strings.TrimSpace(*keyB64))
		if err != nil {
			return fmt.Errorf("decode --key-b64: %w", err)
		}
	} else {
		key, err = ResolveAEAKey(context.Background(), *inPath, *pemPath, &http.Client{Timeout: 30 * time.Second})
		if err != nil {
			return err
		}
	}
	rep := progressReporter{structured: *prog, out: os.Stdout}
	rep.Step("decrypt-aea")
	written, err := DecryptAEAFile(*inPath, *outPath, key, AEADecryptOptions{
		LZFSEDecoder: ExternalLZFSEDecoder(*lzfseBin),
		Progress:     rep.Progress,
	})
	if err != nil {
		return err
	}
	fmt.Printf("k90prep: decrypted %s (%d bytes)\n", *outPath, written)
	return nil
}

func cmdExtractFW(args []string) error {
	fs := flag.NewFlagSet("extract-fw", flag.ContinueOnError)
	modem := fs.String("modem", "", "modem_a FAT16 image (.img or .img.gz)")
	bt := fs.String("bluetooth", "", "bluetooth_a FAT16 image (.img or .img.gz)")
	outDir := fs.String("o", "", "output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *outDir == "" || ((*modem == "") == (*bt == "")) {
		return errors.New("extract-fw requires exactly one of --modem or --bluetooth and -o DIR")
	}
	kind := "modem"
	src := *modem
	if *bt != "" {
		kind = "bluetooth"
		src = *bt
	}
	manifest, err := ExtractFirmware(kind, src, *outDir)
	if err != nil {
		return err
	}
	fmt.Printf("k90prep: extracted %d %s files into %s\n", len(manifest.Files), kind, *outDir)
	return nil
}

func cmdWifiMAC(args []string) error {
	fs := flag.NewFlagSet("wifi-mac", flag.ContinueOnError)
	addr := fs.String("mac", "", "factory Wi-Fi MAC address (xx:xx:xx:xx:xx:xx)")
	outPath := fs.String("o", "", "output file written atomically with mode 0600")
	checkPath := fs.String("check", "", "existing MAC file to validate")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *checkPath != "" {
		mac, err := ReadFactoryMAC(*checkPath)
		if err != nil {
			return err
		}
		fmt.Println(mac)
		return nil
	}
	if *addr == "" || *outPath == "" {
		return errors.New("wifi-mac requires --check FILE or both --mac ADDR and -o FILE")
	}
	norm, err := WriteFactoryMAC(*outPath, *addr)
	if err != nil {
		return err
	}
	fmt.Printf("k90prep: saved factory Wi-Fi address %s to %s (mode 0600)\n", norm, *outPath)
	return nil
}
