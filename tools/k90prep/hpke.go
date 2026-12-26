package main

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"crypto/ecdh"
	"crypto/ecdsa"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base64"
	"encoding/binary"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"regexp"
	"strings"
)

const (
	hpkeKEMIDP256    uint16 = 0x0010
	hpkeKDFIDSHA256  uint16 = 0x0001
	hpkeAEADIDAES256 uint16 = 0x0002
	wkmsURLPrefix           = "https://wkms-public.apple.com/fcs-keys/"
)

var (
	reWKMSURL      = regexp.MustCompile(`https://wkms-public\.apple\.com/fcs-keys/[A-Za-z0-9_+/-]+=*`)
	reFCSResponse  = regexp.MustCompile(`\{"enc-request"[^}]*\}`)
)

type AEAKeyMetadata struct {
	KeyURL     string
	EncRequest []byte
	WrappedKey []byte
}

func hkdfExtractSHA256(salt, ikm []byte) []byte {
	if len(salt) == 0 {
		salt = make([]byte, sha256.Size)
	}
	m := hmac.New(sha256.New, salt)
	m.Write(ikm)
	return m.Sum(nil)
}

func hkdfExpandSHA256(prk, info []byte, length int) ([]byte, error) {
	if length < 0 || length > 255*sha256.Size {
		return nil, fmt.Errorf("invalid HKDF output length %d", length)
	}
	out := make([]byte, 0, length)
	var prev []byte
	for counter := byte(1); len(out) < length; counter++ {
		m := hmac.New(sha256.New, prk)
		m.Write(prev)
		m.Write(info)
		m.Write([]byte{counter})
		prev = m.Sum(nil)
		out = append(out, prev...)
	}
	return out[:length], nil
}

func hpkeLabeledExtract(suiteID, salt, label, ikm []byte) []byte {
	var buf bytes.Buffer
	buf.WriteString("HPKE-v1")
	buf.Write(suiteID)
	buf.Write(label)
	buf.Write(ikm)
	return hkdfExtractSHA256(salt, buf.Bytes())
}

func hpkeLabeledExpand(suiteID, prk, label, info []byte, length int) ([]byte, error) {
	var buf bytes.Buffer
	var l [2]byte
	binary.BigEndian.PutUint16(l[:], uint16(length))
	buf.Write(l[:])
	buf.WriteString("HPKE-v1")
	buf.Write(suiteID)
	buf.Write(label)
	buf.Write(info)
	return hkdfExpandSHA256(prk, buf.Bytes(), length)
}

func hpkeKEMSuiteP256() []byte {
	b := []byte{'K', 'E', 'M', 0, 0}
	binary.BigEndian.PutUint16(b[3:5], hpkeKEMIDP256)
	return b
}

func hpkeSuiteP256AES256() []byte {
	b := make([]byte, 10)
	copy(b[0:4], "HPKE")
	binary.BigEndian.PutUint16(b[4:6], hpkeKEMIDP256)
	binary.BigEndian.PutUint16(b[6:8], hpkeKDFIDSHA256)
	binary.BigEndian.PutUint16(b[8:10], hpkeAEADIDAES256)
	return b
}

func hpkeKeyScheduleBase(sharedSecret, info []byte) (key, nonce []byte, err error) {
	suite := hpkeSuiteP256AES256()
	pskIDHash := hpkeLabeledExtract(suite, nil, []byte("psk_id_hash"), nil)
	infoHash := hpkeLabeledExtract(suite, nil, []byte("info_hash"), info)
	ctx := make([]byte, 0, 1+len(pskIDHash)+len(infoHash))
	ctx = append(ctx, 0x00) // mode_base
	ctx = append(ctx, pskIDHash...)
	ctx = append(ctx, infoHash...)

	secret := hpkeLabeledExtract(suite, sharedSecret, []byte("secret"), nil)
	key, err = hpkeLabeledExpand(suite, secret, []byte("key"), ctx, 32)
	if err != nil {
		return nil, nil, err
	}
	nonce, err = hpkeLabeledExpand(suite, secret, []byte("base_nonce"), ctx, 12)
	if err != nil {
		return nil, nil, err
	}
	return key, nonce, nil
}

// HPKEOpenBaseP256 decrypts an RFC 9180 Base Mode DHKEM(P-256)/HKDF-SHA256/AES-256-GCM ciphertext.
func HPKEOpenBaseP256(skR *ecdh.PrivateKey, enc, ct, info, aad []byte) ([]byte, error) {
	pkE, err := ecdh.P256().NewPublicKey(enc)
	if err != nil {
		return nil, fmt.Errorf("parse ephemeral P-256 key: %w", err)
	}
	dh, err := skR.ECDH(pkE)
	if err != nil {
		return nil, fmt.Errorf("P-256 ECDH: %w", err)
	}
	kemSuite := hpkeKEMSuiteP256()
	eaePRK := hpkeLabeledExtract(kemSuite, nil, []byte("eae_prk"), dh)
	kemContext := append(append([]byte(nil), enc...), skR.PublicKey().Bytes()...)
	shared, err := hpkeLabeledExpand(kemSuite, eaePRK, []byte("shared_secret"), kemContext, 32)
	if err != nil {
		return nil, err
	}
	key, nonce, err := hpkeKeyScheduleBase(shared, info)
	if err != nil {
		return nil, err
	}
	blk, err := aes.NewCipher(key)
	if err != nil {
		return nil, err
	}
	aead, err := cipher.NewGCM(blk)
	if err != nil {
		return nil, err
	}
	pt, err := aead.Open(nil, nonce, ct, aad)
	if err != nil {
		return nil, fmt.Errorf("HPKE AES-256-GCM open: %w", err)
	}
	return pt, nil
}

// HPKESealBaseP256 seals a plaintext for a P-256 recipient (used by unit tests for full round-trip coverage).
func HPKESealBaseP256(pkR *ecdh.PublicKey, pt, info, aad []byte) (enc, ct []byte, err error) {
	skE, err := ecdh.P256().GenerateKey(rand.Reader)
	if err != nil {
		return nil, nil, err
	}
	enc = skE.PublicKey().Bytes()
	dh, err := skE.ECDH(pkR)
	if err != nil {
		return nil, nil, err
	}
	kemSuite := hpkeKEMSuiteP256()
	eaePRK := hpkeLabeledExtract(kemSuite, nil, []byte("eae_prk"), dh)
	kemContext := append(append([]byte(nil), enc...), pkR.Bytes()...)
	shared, err := hpkeLabeledExpand(kemSuite, eaePRK, []byte("shared_secret"), kemContext, 32)
	if err != nil {
		return nil, nil, err
	}
	key, nonce, err := hpkeKeyScheduleBase(shared, info)
	if err != nil {
		return nil, nil, err
	}
	blk, err := aes.NewCipher(key)
	if err != nil {
		return nil, nil, err
	}
	aead, err := cipher.NewGCM(blk)
	if err != nil {
		return nil, nil, err
	}
	return enc, aead.Seal(nil, nonce, pt, aad), nil
}

func ParseECPrivateKeyPEM(pemBytes []byte) (*ecdh.PrivateKey, error) {
	block, _ := pem.Decode(pemBytes)
	if block == nil {
		return nil, errors.New("invalid PEM private key")
	}
	if keyAny, err := x509.ParsePKCS8PrivateKey(block.Bytes); err == nil {
		switch k := keyAny.(type) {
		case *ecdh.PrivateKey:
			return k, nil
		case *ecdsa.PrivateKey:
			return k.ECDH()
		}
	}
	if ecKey, err := x509.ParseECPrivateKey(block.Bytes); err == nil {
		return ecKey.ECDH()
	}
	return nil, errors.New("unsupported PEM EC private key format (expected P-256 PKCS8 or SEC1)")
}

// ParseAEAFCSMetadata extracts WKMS key URL and HPKE wrapped-key JSON from AEA1 auth data.
func ParseAEAFCSMetadata(authData []byte) (*AEAKeyMetadata, error) {
	urlMatch := reWKMSURL.Find(authData)
	if len(urlMatch) == 0 {
		return nil, errors.New("WKMS key URL not found in AEA auth data")
	}
	keyURL := string(urlMatch)
	if !strings.HasPrefix(keyURL, wkmsURLPrefix) {
		return nil, fmt.Errorf("disallowed WKMS key URL %q", keyURL)
	}
	jsonMatch := reFCSResponse.Find(authData)
	if len(jsonMatch) == 0 {
		return nil, errors.New("fcs-response JSON not found in AEA auth data")
	}
	var resp struct {
		EncRequest string `json:"enc-request"`
		WrappedKey string `json:"wrapped-key"`
	}
	if err := json.Unmarshal(jsonMatch, &resp); err != nil {
		return nil, fmt.Errorf("parse fcs-response JSON: %w", err)
	}
	enc, err := base64.StdEncoding.DecodeString(resp.EncRequest)
	if err != nil {
		return nil, fmt.Errorf("decode enc-request: %w", err)
	}
	ct, err := base64.StdEncoding.DecodeString(resp.WrappedKey)
	if err != nil {
		return nil, fmt.Errorf("decode wrapped-key: %w", err)
	}
	return &AEAKeyMetadata{
		KeyURL:     keyURL,
		EncRequest: enc,
		WrappedKey: ct,
	}, nil
}
