package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func sha256Hex(b []byte) string {
	s := sha256.Sum256(b)
	return hex.EncodeToString(s[:])
}

func TestVerifyReleaseAndIPSW(t *testing.T) {
	dir := t.TempDir()
	payloadDir := filepath.Join(dir, "payload")
	if err := os.MkdirAll(payloadDir, 0o755); err != nil {
		t.Fatal(err)
	}
	kernel := []byte("MOCK_XNU_KERNEL_PAYLOAD")
	if err := os.WriteFile(filepath.Join(payloadDir, "kernel.bin"), kernel, 0o644); err != nil {
		t.Fatal(err)
	}

	ipswDir := t.TempDir()
	osDMG := []byte("OS_DMG_DATA")
	sysDMG := []byte("SYS_DMG_DATA")
	appDMG := []byte("APP_DMG")
	kc := []byte("KERNELCACHE_MACHO")
	_ = os.WriteFile(filepath.Join(ipswDir, "os.dmg"), osDMG, 0o644)
	_ = os.WriteFile(filepath.Join(ipswDir, "systemos.dmg"), sysDMG, 0o644)
	_ = os.WriteFile(filepath.Join(ipswDir, "appos.dmg"), appDMG, 0o644)
	_ = os.WriteFile(filepath.Join(ipswDir, "kernelcache.macho"), kc, 0o644)

	manifestObj := map[string]any{
		"volume": "Root",
		"files": map[string]string{
			"payload/kernel.bin": sha256Hex(kernel),
		},
		"ios": map[string]any{
			"ipsw": map[string]any{
				"url":       "https://example.invalid/test.ipsw",
				"zip_bytes": 100,
				"members": map[string]string{
					"os":          "os.dmg.aea",
					"systemos":    "sys.dmg.aea",
					"appos":       "app.dmg",
					"kernelcache": "kernelcache.release.v57",
				},
			},
			"dmg_bytes": map[string]int{
				"os":       len(osDMG),
				"systemos": len(sysDMG),
				"appos":    len(appDMG),
			},
			"kernelcache_bytes":  len(kc),
			"kernelcache_sha256": sha256Hex(kc),
		},
	}
	raw, _ := json.Marshal(manifestObj)
	if err := os.WriteFile(filepath.Join(dir, "manifest.json"), raw, 0o644); err != nil {
		t.Fatal(err)
	}

	m, n, err := VerifyRelease(dir, nil)
	if err != nil || n != 1 {
		t.Fatalf("VerifyRelease failed: n=%d err=%v", n, err)
	}
	checked, err := VerifyIPSWDir(m, ipswDir)
	if err != nil || checked != 4 {
		t.Fatalf("VerifyIPSWDir failed: checked=%d err=%v", checked, err)
	}

	// Tampered file fails SHA check.
	_ = os.WriteFile(filepath.Join(payloadDir, "kernel.bin"), []byte("TAMPERED"), 0o644)
	if _, _, err := VerifyRelease(dir, nil); err == nil {
		t.Fatal("expected SHA-256 mismatch error")
	}

	// Path traversal in manifest.json is rejected.
	outside := filepath.Join(filepath.Dir(dir), "secret.txt")
	_ = os.WriteFile(outside, []byte("outside"), 0o644)
	defer os.Remove(outside)
	manifestObj["files"] = map[string]string{
		"payload/kernel.bin": sha256Hex([]byte("TAMPERED")),
		"../secret.txt":      sha256Hex([]byte("outside")),
	}
	raw, _ = json.Marshal(manifestObj)
	_ = os.WriteFile(filepath.Join(dir, "manifest.json"), raw, 0o644)
	if _, _, err := VerifyRelease(dir, nil); err == nil {
		t.Fatal("expected path traversal rejection")
	}

	// Symlink inside release directory is rejected.
	linkPath := filepath.Join(dir, "evil.bin")
	_ = os.Symlink(outside, linkPath)
	manifestObj["files"] = map[string]string{
		"payload/kernel.bin": sha256Hex([]byte("TAMPERED")),
		"evil.bin":           sha256Hex([]byte("outside")),
	}
	raw, _ = json.Marshal(manifestObj)
	_ = os.WriteFile(filepath.Join(dir, "manifest.json"), raw, 0o644)
	if _, _, err := VerifyRelease(dir, nil); err == nil {
		t.Fatal("expected symlink rejection")
	}
}

func TestFactoryMACValidationAndWrite(t *testing.T) {
	valid := []string{"AA:BB:CC:DD:EE:FF", " 24:11:22:33:44:55\n"}
	for _, v := range valid {
		if _, err := NormalizeFactoryMAC(v); err != nil {
			t.Fatalf("expected valid MAC %q, got %v", v, err)
		}
	}
	invalid := []string{
		"",
		"00:00:00:00:00:00",
		"02:00:00:00:00:00",
		"01:02:03:04:05:06", // multicast bit set
		"ff:ff:ff:ff:ff:ff",
		"aa:bb:cc:dd:ee",
		"gg:00:11:22:33:44",
	}
	for _, v := range invalid {
		if _, err := NormalizeFactoryMAC(v); err == nil {
			t.Fatalf("expected invalid MAC %q to fail", v)
		}
	}
	dst := filepath.Join(t.TempDir(), "mac")
	norm, err := WriteFactoryMAC(dst, "24:AA:BB:CC:DD:EE")
	if err != nil {
		t.Fatalf("WriteFactoryMAC: %v", err)
	}
	if norm != "24:aa:bb:cc:dd:ee" {
		t.Fatalf("unexpected normalized MAC %q", norm)
	}
	st, err := os.Stat(dst)
	if err != nil {
		t.Fatal(err)
	}
	if st.Mode().Perm() != 0o600 {
		t.Fatalf("expected 0600 permissions, got %o", st.Mode().Perm())
	}
	got, err := ReadFactoryMAC(dst)
	if err != nil || got != norm {
		t.Fatalf("ReadFactoryMAC got %q err %v", got, err)
	}
}
