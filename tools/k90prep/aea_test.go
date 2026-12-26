package main

import (
	"bytes"
	"context"
	"crypto/ecdh"
	"crypto/rand"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"os"
	"path/filepath"
	"testing"
)

func TestHPKEBaseP256AndAEAKeyUnwrap(t *testing.T) {
	sk, err := ecdh.P256().GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	symKey := make([]byte, 32)
	_, _ = rand.Read(symKey)
	enc, ct, err := HPKESealBaseP256(sk.PublicKey(), symKey, nil, nil)
	if err != nil {
		t.Fatalf("HPKESealBaseP256: %v", err)
	}
	got, err := HPKEOpenBaseP256(sk, enc, ct, nil, nil)
	if err != nil {
		t.Fatalf("HPKEOpenBaseP256: %v", err)
	}
	if !bytes.Equal(got, symKey) {
		t.Fatal("HPKE unwrapped key mismatch")
	}

	// Tampering with ciphertext must fail GCM authentication.
	badCT := append([]byte(nil), ct...)
	badCT[0] ^= 0xff
	if _, err := HPKEOpenBaseP256(sk, enc, badCT, nil, nil); err == nil {
		t.Fatal("expected tampered HPKE ciphertext failure")
	}

	// Build full synthetic AEA1 auth payload with WKMS URL + wrapped key JSON, then unwrap via local PEM.
	fcsJSON, _ := json.Marshal(map[string]string{
		"enc-request": base64.StdEncoding.EncodeToString(enc),
		"wrapped-key": base64.StdEncoding.EncodeToString(ct),
	})
	authData := append([]byte("com.apple.wkms.fcs-key-url\x00https://wkms-public.apple.com/fcs-keys/TESTKEY==\x00"), fcsJSON...)
	salt := make([]byte, 32)
	_, _ = rand.Read(salt)
	plain := bytes.Repeat([]byte("AEA1_DECRYPT_TEST_BLOCK_0123456789"), 200)
	aeaBlob, err := EncryptAEA1Profile1(plain, authData, symKey, salt, 1024, 3)
	if err != nil {
		t.Fatalf("EncryptAEA1Profile1: %v", err)
	}

	dir := t.TempDir()
	aeaPath := filepath.Join(dir, "test.dmg.aea")
	_ = os.WriteFile(aeaPath, aeaBlob, 0o644)

	pkcs8, err := x509.MarshalPKCS8PrivateKey(sk)
	if err != nil {
		t.Fatal(err)
	}
	pemPath := filepath.Join(dir, "key.pem")
	_ = os.WriteFile(pemPath, pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: pkcs8}), 0o600)

	unwrapped, err := ResolveAEAKey(context.Background(), aeaPath, pemPath, nil)
	if err != nil {
		t.Fatalf("ResolveAEAKey: %v", err)
	}
	if !bytes.Equal(unwrapped, symKey) {
		t.Fatal("ResolveAEAKey returned wrong key")
	}

	outPath := filepath.Join(dir, "test.dmg")
	written, err := DecryptAEAFile(aeaPath, outPath, unwrapped, AEADecryptOptions{})
	if err != nil {
		t.Fatalf("DecryptAEAFile: %v", err)
	}
	if written != int64(len(plain)) {
		t.Fatalf("DecryptAEAFile wrote %d bytes, want %d", written, len(plain))
	}
	gotPlain, err := os.ReadFile(outPath)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(gotPlain, plain) {
		t.Fatal("decrypted plaintext mismatch")
	}
}

func TestAEA1TamperDetection(t *testing.T) {
	symKey := bytes.Repeat([]byte{0x42}, 32)
	salt := bytes.Repeat([]byte{0x19}, 32)
	plain := bytes.Repeat([]byte("SEGMENT_INTEGRITY_CHECK_"), 120)
	blob, err := EncryptAEA1Profile1(plain, []byte("auth-header"), symKey, salt, 512, 2)
	if err != nil {
		t.Fatal(err)
	}

	// Wrong key fails root HMAC.
	wrongKey := bytes.Repeat([]byte{0x43}, 32)
	var out bytes.Buffer
	if _, err := DecryptAEAStream(bytes.NewReader(blob), int64(len(blob)), &out, wrongKey, AEADecryptOptions{}); err == nil {
		t.Fatal("expected root HMAC failure on wrong key")
	}

	// Tampered auth data fails root HMAC.
	tamperedAuth := append([]byte(nil), blob...)
	tamperedAuth[14] ^= 0x01
	if _, err := DecryptAEAStream(bytes.NewReader(tamperedAuth), int64(len(tamperedAuth)), &out, symKey, AEADecryptOptions{}); err == nil {
		t.Fatal("expected root HMAC failure on tampered auth data")
	}

	// Tampered segment byte fails segment HMAC.
	tamperedSeg := append([]byte(nil), blob...)
	tamperedSeg[len(tamperedSeg)-10] ^= 0x80
	if _, err := DecryptAEAStream(bytes.NewReader(tamperedSeg), int64(len(tamperedSeg)), &out, symKey, AEADecryptOptions{}); err == nil {
		t.Fatal("expected segment HMAC failure on tampered segment")
	}

	// Extra trailing padding fails padding HMAC.
	tamperedPad := append(append([]byte(nil), blob...), 0x00)
	if _, err := DecryptAEAStream(bytes.NewReader(tamperedPad), int64(len(blob)), &out, symKey, AEADecryptOptions{}); err == nil {
		t.Fatal("expected padding HMAC failure on trailing byte")
	}
}
