package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
)

// ReleaseManifest mirrors the fields of HackiOS release manifest.json used by assemble.py.
type ReleaseManifest struct {
	Volume                 string            `json:"volume"`
	RequiresFactoryWifiMAC bool              `json:"requires_factory_wifi_mac"`
	Files                  map[string]string `json:"files"`
	IOS                    struct {
		IPSW struct {
			URL      string            `json:"url"`
			ZipBytes int64             `json:"zip_bytes"`
			Members  map[string]string `json:"members"`
		} `json:"ipsw"`
		DMGBytes          map[string]int64 `json:"dmg_bytes"`
		KernelcacheBytes  int64            `json:"kernelcache_bytes"`
		KernelcacheSHA256 string           `json:"kernelcache_sha256"`
	} `json:"ios"`
	Expected struct {
		FirmwareSHA256 map[string]string `json:"firmware_sha256"`
	} `json:"expected"`
}

func LoadManifest(path string) (*ReleaseManifest, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var m ReleaseManifest
	if err := json.Unmarshal(raw, &m); err != nil {
		return nil, fmt.Errorf("parse %s: %w", path, err)
	}
	if len(m.Files) == 0 {
		return nil, fmt.Errorf("%s: files map is empty", path)
	}
	return &m, nil
}

func FileSHA256(path string) (string, int64, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", 0, err
	}
	defer f.Close()
	h := sha256.New()
	n, err := io.Copy(h, f)
	if err != nil {
		return "", 0, err
	}
	return hex.EncodeToString(h.Sum(nil)), n, nil
}

func safeJoinUnder(baseDir, rel string) (string, error) {
	if rel == "" || filepath.IsAbs(rel) || strings.HasPrefix(rel, "/") || strings.HasPrefix(rel, "\\") {
		return "", fmt.Errorf("unsafe absolute or empty path %q", rel)
	}
	clean := filepath.Clean(rel)
	if clean == "." || clean == ".." || strings.HasPrefix(clean, ".."+string(filepath.Separator)) {
		return "", fmt.Errorf("path escapes release directory: %q", rel)
	}
	absBase, err := filepath.Abs(baseDir)
	if err != nil {
		return "", err
	}
	realBase, err := filepath.EvalSymlinks(absBase)
	if err != nil {
		return "", err
	}
	target := filepath.Join(absBase, clean)
	info, err := os.Lstat(target)
	if err != nil {
		return "", err
	}
	if info.Mode()&os.ModeSymlink != 0 {
		return "", fmt.Errorf("%s: symlink not permitted in release manifest", rel)
	}
	if !info.Mode().IsRegular() {
		return "", fmt.Errorf("%s: not a regular file", rel)
	}
	realTarget, err := filepath.EvalSymlinks(target)
	if err != nil {
		return "", err
	}
	relReal, err := filepath.Rel(realBase, realTarget)
	if err != nil || relReal == ".." || strings.HasPrefix(relReal, ".."+string(filepath.Separator)) {
		return "", fmt.Errorf("%s: resolves outside release directory", rel)
	}
	return realTarget, nil
}

// VerifyRelease validates manifest.json and checks every listed file's SHA-256 without leaving releaseDir.
func VerifyRelease(releaseDir string, progress func(done, total int64)) (*ReleaseManifest, int, error) {
	m, err := LoadManifest(filepath.Join(releaseDir, "manifest.json"))
	if err != nil {
		return nil, 0, err
	}
	if _, ok := m.Files["payload/kernel.bin"]; !ok {
		return nil, 0, errors.New("payload/kernel.bin missing from manifest.json")
	}
	keys := make([]string, 0, len(m.Files))
	for rel := range m.Files {
		if rel == "manifest.json" {
			continue
		}
		keys = append(keys, rel)
	}
	sort.Strings(keys)
	total := int64(len(keys))
	for i, rel := range keys {
		want := strings.ToLower(strings.TrimSpace(m.Files[rel]))
		if len(want) != 64 {
			return nil, 0, fmt.Errorf("%s: invalid sha256 %q", rel, want)
		}
		target, err := safeJoinUnder(releaseDir, rel)
		if err != nil {
			return nil, 0, err
		}
		got, _, err := FileSHA256(target)
		if err != nil {
			return nil, 0, fmt.Errorf("%s: %w", rel, err)
		}
		if got != want {
			return nil, 0, fmt.Errorf("%s: SHA-256 mismatch (got %s, want %s)", rel, got, want)
		}
		if progress != nil {
			progress(int64(i+1), total)
		}
	}
	return m, len(keys), nil
}

// VerifyIPSWDir verifies os/systemos/appos DMG sizes and optional kernelcache size/SHA-256.
func VerifyIPSWDir(m *ReleaseManifest, ipswDir string) (int, error) {
	checked := 0
	for _, name := range []string{"os", "systemos", "appos"} {
		want, ok := m.IOS.DMGBytes[name]
		if !ok || want <= 0 {
			continue
		}
		p := filepath.Join(ipswDir, name+".dmg")
		st, err := os.Stat(p)
		if err != nil {
			return checked, fmt.Errorf("%s: %w", p, err)
		}
		if st.Size() != want {
			return checked, fmt.Errorf("%s: size %d differs from manifest (%d)", p, st.Size(), want)
		}
		checked++
	}
	if m.IOS.IPSW.Members["kernelcache"] != "" {
		kc := filepath.Join(ipswDir, "kernelcache.macho")
		st, err := os.Stat(kc)
		if err != nil {
			return checked, fmt.Errorf("%s: %w", kc, err)
		}
		if m.IOS.KernelcacheBytes > 0 && st.Size() != m.IOS.KernelcacheBytes {
			return checked, fmt.Errorf("%s: size %d differs from manifest (%d)", kc, st.Size(), m.IOS.KernelcacheBytes)
		}
		if m.IOS.KernelcacheSHA256 != "" {
			got, _, err := FileSHA256(kc)
			if err != nil {
				return checked, err
			}
			want := strings.ToLower(strings.TrimSpace(m.IOS.KernelcacheSHA256))
			if got != want {
				return checked, fmt.Errorf("%s: SHA-256 mismatch (got %s, want %s)", kc, got, want)
			}
		}
		checked++
	}
	return checked, nil
}

// NormalizeFactoryMAC enforces the same unicast, non-zero rules as xnuloader/wifi_mac.py.
func NormalizeFactoryMAC(text string) (string, error) {
	addr := strings.ToLower(strings.TrimSpace(text))
	parts := strings.Split(addr, ":")
	if len(parts) != 6 {
		return "", errors.New("expected one colon-separated factory Wi-Fi address")
	}
	var b [6]byte
	for i, part := range parts {
		if len(part) != 2 {
			return "", errors.New("expected two hex digits per MAC octet")
		}
		v, err := strconv.ParseUint(part, 16, 8)
		if err != nil {
			return "", errors.New("invalid hex digit in MAC address")
		}
		b[i] = byte(v)
	}
	if b[0]&1 != 0 || addr == "00:00:00:00:00:00" || addr == "02:00:00:00:00:00" {
		return "", errors.New("invalid or unavailable factory Wi-Fi address")
	}
	return addr, nil
}

func ReadFactoryMAC(path string) (string, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return "", err
	}
	return NormalizeFactoryMAC(string(raw))
}

func WriteFactoryMAC(path, text string) (string, error) {
	norm, err := NormalizeFactoryMAC(text)
	if err != nil {
		return "", err
	}
	dir := filepath.Dir(path)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return "", err
	}
	tmp, err := os.CreateTemp(dir, ".wifi-mac-*")
	if err != nil {
		return "", err
	}
	tmpName := tmp.Name()
	cleanup := true
	defer func() {
		if cleanup {
			_ = os.Remove(tmpName)
		}
	}()
	if err := tmp.Chmod(0o600); err != nil {
		_ = tmp.Close()
		return "", err
	}
	if _, err := tmp.WriteString(norm + "\n"); err != nil {
		_ = tmp.Close()
		return "", err
	}
	if err := tmp.Sync(); err != nil {
		_ = tmp.Close()
		return "", err
	}
	if err := tmp.Close(); err != nil {
		return "", err
	}
	if err := os.Rename(tmpName, path); err != nil {
		return "", err
	}
	cleanup = false
	return norm, nil
}
