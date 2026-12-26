package main

import (
	"bytes"
	"context"
	"crypto/aes"
	"crypto/cipher"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
)

const (
	aeaProfileSymmetric uint32 = 1
	aeaCompressionNone  byte   = '-'
	aeaCompressionLZFSE byte   = 'e'
	aeaChecksumNone     byte   = 0
	aeaChecksumSHA256   byte   = 2
	aeaMaxAuthBytes     uint32 = 1 << 20
	aeaMaxSegmentBytes  uint32 = 256 << 20
	aeaMaxPerCluster    uint32 = 256 << 10
)

type LZFSEDecoderFunc func(src []byte, plainSize int) ([]byte, error)

type AEADecryptOptions struct {
	LZFSEDecoder LZFSEDecoderFunc
	Progress     func(done, total int64)
}

func aeaDerive(key, salt, info []byte, length int) ([]byte, error) {
	prk := hkdfExtractSHA256(salt, infoKey(key))
	return hkdfExpandSHA256(prk, info, length)
}

func infoKey(b []byte) []byte { return b }

func aeaHeaderKey(material []byte) (macKey, aesKey, iv []byte) {
	return material[0:32], material[32:64], material[64:80]
}

func aeaCTR(key, iv, data []byte) ([]byte, error) {
	blk, err := aes.NewCipher(key)
	if err != nil {
		return nil, err
	}
	out := make([]byte, len(data))
	cipher.NewCTR(blk, iv).XORKeyStream(out, data)
	return out, nil
}

func aeaMAC(key, data, prefix []byte) []byte {
	m := hmac.New(sha256.New, key)
	m.Write(prefix)
	m.Write(data)
	var lenBuf [8]byte
	binary.LittleEndian.PutUint64(lenBuf[:], uint64(len(prefix)))
	m.Write(lenBuf[:])
	return m.Sum(nil)
}

func aeaInfoTag(prefix string, idx uint32) []byte {
	b := make([]byte, len(prefix)+4)
	copy(b, prefix)
	binary.LittleEndian.PutUint32(b[len(prefix):], idx)
	return b
}

// ResolveAEAKey reads the AEA1 auth header and unwraps the symmetric archive key via RFC 9180 HPKE.
func ResolveAEAKey(ctx context.Context, aeaPath, localPEMPath string, client *http.Client) ([]byte, error) {
	f, err := os.Open(aeaPath)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	var hdr [12]byte
	if _, err := io.ReadFull(f, hdr[:]); err != nil {
		return nil, fmt.Errorf("read AEA1 header: %w", err)
	}
	if string(hdr[0:4]) != "AEA1" {
		return nil, errors.New("not an AEA1 archive")
	}
	authLen := binary.LittleEndian.Uint32(hdr[8:12])
	if authLen == 0 || authLen > aeaMaxAuthBytes {
		return nil, fmt.Errorf("invalid AEA1 auth length %d", authLen)
	}
	auth := make([]byte, authLen)
	if _, err := io.ReadFull(f, auth); err != nil {
		return nil, fmt.Errorf("read AEA1 auth data: %w", err)
	}
	meta, err := ParseAEAFCSMetadata(auth)
	if err != nil {
		return nil, err
	}
	var pemBytes []byte
	if localPEMPath != "" {
		pemBytes, err = os.ReadFile(localPEMPath)
		if err != nil {
			return nil, err
		}
	} else {
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, meta.KeyURL, nil)
		if err != nil {
			return nil, err
		}
		resp, err := client.Do(req)
		if err != nil {
			return nil, err
		}
		defer resp.Body.Close()
		if resp.StatusCode != http.StatusOK {
			return nil, fmt.Errorf("fetch WKMS key: HTTP %d", resp.StatusCode)
		}
		pemBytes, err = io.ReadAll(io.LimitReader(resp.Body, 64<<10))
		if err != nil {
			return nil, err
		}
	}
	sk, err := ParseECPrivateKeyPEM(pemBytes)
	if err != nil {
		return nil, err
	}
	return HPKEOpenBaseP256(sk, meta.EncRequest, meta.WrappedKey, nil, nil)
}

// ExternalLZFSEDecoder invokes the `lzfse` CLI binary if present on PATH (keeping k90prep CGO_ENABLED=0).
func ExternalLZFSEDecoder(explicitPath string) LZFSEDecoderFunc {
	return func(src []byte, plainSize int) ([]byte, error) {
		bin := explicitPath
		if bin == "" {
			var err error
			bin, err = exec.LookPath("lzfse")
			if err != nil {
				return nil, errors.New("LZFSE-compressed AEA segment requires `lzfse` on PATH (or macOS `aea` / `tools/ipsw/aea.py`)")
			}
		}
		cmd := exec.Command(bin, "-decode")
		cmd.Stdin = bytes.NewReader(src)
		var out, stderr bytes.Buffer
		cmd.Stdout = &out
		cmd.Stderr = &stderr
		if err := cmd.Run(); err != nil {
			return nil, fmt.Errorf("lzfse -decode failed: %w (%s)", err, stderr.String())
		}
		if out.Len() != plainSize {
			return nil, fmt.Errorf("lzfse decoded %d bytes, want %d", out.Len(), plainSize)
		}
		return out.Bytes(), nil
	}
}

// DecryptAEAFile authenticates and decrypts an AEA1 Profile 1 file atomically to dstPath.
func DecryptAEAFile(srcPath, dstPath string, key []byte, opts AEADecryptOptions) (int64, error) {
	st, err := os.Stat(srcPath)
	if err != nil {
		return 0, err
	}
	src, err := os.Open(srcPath)
	if err != nil {
		return 0, err
	}
	defer src.Close()
	if err := os.MkdirAll(filepath.Dir(dstPath), 0o755); err != nil {
		return 0, err
	}
	tmp, err := os.CreateTemp(filepath.Dir(dstPath), ".aea-dec-*")
	if err != nil {
		return 0, err
	}
	tmpName := tmp.Name()
	cleanup := true
	defer func() {
		if cleanup {
			_ = os.Remove(tmpName)
		}
	}()
	written, err := DecryptAEAStream(src, st.Size(), tmp, key, opts)
	if err != nil {
		_ = tmp.Close()
		return 0, err
	}
	if err := tmp.Close(); err != nil {
		return 0, err
	}
	if err := os.Rename(tmpName, dstPath); err != nil {
		return 0, err
	}
	cleanup = false
	return written, nil
}

// DecryptAEAStream verifies every AEA1 Profile 1 HMAC and segment checksum while streaming plaintext to dst.
func DecryptAEAStream(src io.Reader, encryptedFileSize int64, dst io.Writer, key []byte, opts AEADecryptOptions) (int64, error) {
	if len(key) != 32 {
		return 0, fmt.Errorf("AEA1 symmetric key must be 32 bytes (got %d)", len(key))
	}
	var hdr [12]byte
	if _, err := io.ReadFull(src, hdr[:]); err != nil {
		return 0, fmt.Errorf("read header: %w", err)
	}
	if string(hdr[0:4]) != "AEA1" {
		return 0, errors.New("not an AEA1 archive")
	}
	profileScrypt := binary.LittleEndian.Uint32(hdr[4:8])
	if profileScrypt&0x00ffffff != aeaProfileSymmetric {
		return 0, fmt.Errorf("unsupported AEA profile %d (only Profile 1 symmetric supported)", profileScrypt&0x00ffffff)
	}
	authLen := binary.LittleEndian.Uint32(hdr[8:12])
	if authLen > aeaMaxAuthBytes {
		return 0, fmt.Errorf("auth data exceeds limit (%d)", authLen)
	}
	auth := make([]byte, authLen)
	if _, err := io.ReadFull(src, auth); err != nil {
		return 0, fmt.Errorf("read auth data: %w", err)
	}
	salt := make([]byte, 32)
	if _, err := io.ReadFull(src, salt); err != nil {
		return 0, fmt.Errorf("read salt: %w", err)
	}
	mainKey, err := aeaDerive(key, salt, aeaInfoTag("AEA_AMK", profileScrypt), len(key))
	if err != nil {
		return 0, err
	}
	rootMAC := make([]byte, 32)
	rootData := make([]byte, 48)
	clusterMAC := make([]byte, 32)
	if _, err := io.ReadFull(src, rootMAC); err != nil {
		return 0, fmt.Errorf("read root MAC: %w", err)
	}
	if _, err := io.ReadFull(src, rootData); err != nil {
		return 0, fmt.Errorf("read root header: %w", err)
	}
	if _, err := io.ReadFull(src, clusterMAC); err != nil {
		return 0, fmt.Errorf("read first cluster MAC: %w", err)
	}
	rhMat, err := aeaDerive(mainKey, nil, []byte("AEA_RHEK"), 80)
	if err != nil {
		return 0, err
	}
	rhMACKey, rhAESKey, rhIV := aeaHeaderKey(rhMat)
	rootPrefix := make([]byte, 0, 32+len(auth))
	rootPrefix = append(rootPrefix, clusterMAC...)
	rootPrefix = append(rootPrefix, auth...)
	if !hmac.Equal(rootMAC, aeaMAC(rhMACKey, rootData, rootPrefix)) {
		return 0, errors.New("root header HMAC verification failed (wrong key or tampered header)")
	}
	rootPlain, err := aeaCTR(rhAESKey, rhIV, rootData)
	if err != nil {
		return 0, err
	}
	fileSize := int64(binary.LittleEndian.Uint64(rootPlain[0:8]))
	encSize := int64(binary.LittleEndian.Uint64(rootPlain[8:16]))
	segSize := binary.LittleEndian.Uint32(rootPlain[16:20])
	perCluster := binary.LittleEndian.Uint32(rootPlain[20:24])
	compression := rootPlain[24]
	checksum := rootPlain[25]
	if encSize != encryptedFileSize {
		return 0, fmt.Errorf("archive size mismatch: file is %d bytes, header declares %d", encryptedFileSize, encSize)
	}
	checksumLen := 0
	switch checksum {
	case aeaChecksumNone:
		checksumLen = 0
	case aeaChecksumSHA256:
		checksumLen = 32
	default:
		return 0, fmt.Errorf("unsupported AEA checksum type %d", checksum)
	}
	if segSize == 0 || segSize > aeaMaxSegmentBytes || perCluster == 0 || perCluster > aeaMaxPerCluster {
		return 0, fmt.Errorf("invalid AEA geometry segment=%d per_cluster=%d", segSize, perCluster)
	}
	entrySize := 8 + checksumLen
	var written int64
	var cluster uint32
	for written < fileSize {
		ck, err := aeaDerive(mainKey, nil, aeaInfoTag("AEA_CK", cluster), 32)
		if err != nil {
			return 0, err
		}
		chMat, err := aeaDerive(ck, nil, []byte("AEA_CHEK"), 80)
		if err != nil {
			return 0, err
		}
		chMACKey, chAESKey, chIV := aeaHeaderKey(chMat)
		headers := make([]byte, entrySize*int(perCluster))
		macs := make([]byte, 32+32*int(perCluster))
		if _, err := io.ReadFull(src, headers); err != nil {
			return 0, fmt.Errorf("cluster %d headers: %w", cluster, err)
		}
		if _, err := io.ReadFull(src, macs); err != nil {
			return 0, fmt.Errorf("cluster %d macs: %w", cluster, err)
		}
		if !hmac.Equal(clusterMAC, aeaMAC(chMACKey, headers, macs)) {
			return 0, fmt.Errorf("cluster %d HMAC verification failed", cluster)
		}
		copy(clusterMAC, macs[0:32])
		headersPlain, err := aeaCTR(chAESKey, chIV, headers)
		if err != nil {
			return 0, err
		}
		prk := hkdfExtractSHA256(nil, ck)
		for idx := uint32(0); idx < perCluster; idx++ {
			off := int(idx) * entrySize
			plainSize := binary.LittleEndian.Uint32(headersPlain[off : off+4])
			storedSize := binary.LittleEndian.Uint32(headersPlain[off+4 : off+8])
			expected := uint32(segSize)
			if rem := fileSize - written; rem < int64(expected) {
				expected = uint32(rem)
			}
			if plainSize != expected {
				return 0, fmt.Errorf("cluster %d segment %d size %d != expected %d", cluster, idx, plainSize, expected)
			}
			if expected == 0 {
				if storedSize != 0 {
					return 0, fmt.Errorf("cluster %d trailing segment %d non-empty", cluster, idx)
				}
				continue
			}
			segData := make([]byte, storedSize)
			if _, err := io.ReadFull(src, segData); err != nil {
				return 0, fmt.Errorf("cluster %d segment %d data: %w", cluster, idx, err)
			}
			sMat, err := hkdfExpandSHA256(prk, aeaInfoTag("AEA_SK", idx), 80)
			if err != nil {
				return 0, err
			}
			sMACKey, sAESKey, sIV := aeaHeaderKey(sMat)
			wantSegMAC := macs[32+32*int(idx) : 64+32*int(idx)]
			if !hmac.Equal(wantSegMAC, aeaMAC(sMACKey, segData, nil)) {
				return 0, fmt.Errorf("cluster %d segment %d HMAC verification failed", cluster, idx)
			}
			plain, err := aeaCTR(sAESKey, sIV, segData)
			if err != nil {
				return 0, err
			}
			if storedSize != plainSize {
				if compression != aeaCompressionLZFSE || opts.LZFSEDecoder == nil {
					return 0, fmt.Errorf("unsupported compressed segment (compression=%q)", compression)
				}
				plain, err = opts.LZFSEDecoder(plain, int(plainSize))
				if err != nil {
					return 0, err
				}
			}
			if checksum == aeaChecksumSHA256 {
				sum := sha256.Sum256(plain)
				wantSum := headersPlain[off+8 : off+40]
				if !bytes.Equal(sum[:], wantSum) {
					return 0, fmt.Errorf("cluster %d segment %d SHA-256 checksum mismatch", cluster, idx)
				}
			}
			if _, err := dst.Write(plain); err != nil {
				return 0, err
			}
			written += int64(len(plain))
			if opts.Progress != nil {
				opts.Progress(written, fileSize)
			}
		}
		cluster++
	}
	pakMat, err := aeaDerive(mainKey, nil, []byte("AEA_PAK"), 80)
	if err != nil {
		return 0, err
	}
	padHMAC := hmac.New(sha256.New, pakMat[0:32])
	if _, err := io.Copy(padHMAC, src); err != nil {
		return 0, fmt.Errorf("read padding: %w", err)
	}
	if !hmac.Equal(clusterMAC, padHMAC.Sum(nil)) {
		return 0, errors.New("padding HMAC verification failed")
	}
	return written, nil
}

// EncryptAEA1Profile1 builds a valid authenticated uncompressed AEA1 Profile 1 archive (used in tests).
func EncryptAEA1Profile1(plain, authData, key, salt []byte, segSize, perCluster uint32) ([]byte, error) {
	if len(key) != 32 || len(salt) != 32 || segSize == 0 || perCluster == 0 {
		return nil, errors.New("invalid EncryptAEA1Profile1 parameters")
	}
	const profileScrypt = aeaProfileSymmetric
	mainKey, err := aeaDerive(key, salt, aeaInfoTag("AEA_AMK", profileScrypt), len(key))
	if err != nil {
		return nil, err
	}
	// Split plain into clusters of perCluster segments.
	var segs [][]byte
	for off := 0; off < len(plain); off += int(segSize) {
		end := off + int(segSize)
		if end > len(plain) {
			end = len(plain)
		}
		segs = append(segs, plain[off:end])
	}
	numClusters := (len(segs) + int(perCluster) - 1) / int(perCluster)
	if numClusters == 0 {
		numClusters = 1
	}

	pakMat, err := aeaDerive(mainKey, nil, []byte("AEA_PAK"), 80)
	if err != nil {
		return nil, err
	}
	nextMAC := hmac.New(sha256.New, pakMat[0:32]).Sum(nil) // empty padding

	entrySize := 8 + 32 // SHA-256 checksum
	clusterBlobs := make([][]byte, numClusters)
	for c := numClusters - 1; c >= 0; c-- {
		ck, err := aeaDerive(mainKey, nil, aeaInfoTag("AEA_CK", uint32(c)), 32)
		if err != nil {
			return nil, err
		}
		chMat, err := aeaDerive(ck, nil, []byte("AEA_CHEK"), 80)
		if err != nil {
			return nil, err
		}
		chMACKey, chAESKey, chIV := aeaHeaderKey(chMat)
		prk := hkdfExtractSHA256(nil, ck)

		headersPlain := make([]byte, entrySize*int(perCluster))
		macs := make([]byte, 32+32*int(perCluster))
		copy(macs[0:32], nextMAC)
		var segPayload bytes.Buffer

		for idx := uint32(0); idx < perCluster; idx++ {
			gIdx := c*int(perCluster) + int(idx)
			if gIdx >= len(segs) {
				continue
			}
			pt := segs[gIdx]
			off := int(idx) * entrySize
			binary.LittleEndian.PutUint32(headersPlain[off:off+4], uint32(len(pt)))
			binary.LittleEndian.PutUint32(headersPlain[off+4:off+8], uint32(len(pt)))
			sum := sha256.Sum256(pt)
			copy(headersPlain[off+8:off+40], sum[:])

			sMat, err := hkdfExpandSHA256(prk, aeaInfoTag("AEA_SK", idx), 80)
			if err != nil {
				return nil, err
			}
			sMACKey, sAESKey, sIV := aeaHeaderKey(sMat)
			ct, err := aeaCTR(sAESKey, sIV, pt)
			if err != nil {
				return nil, err
			}
			copy(macs[32+32*int(idx):64+32*int(idx)], aeaMAC(sMACKey, ct, nil))
			segPayload.Write(ct)
		}
		headersEnc, err := aeaCTR(chAESKey, chIV, headersPlain)
		if err != nil {
			return nil, err
		}
		nextMAC = aeaMAC(chMACKey, headersEnc, macs)
		var cb bytes.Buffer
		cb.Write(headersEnc)
		cb.Write(macs)
		cb.Write(segPayload.Bytes())
		clusterBlobs[c] = cb.Bytes()
	}

	totalSize := int64(12 + len(authData) + 32 + 32 + 48 + 32)
	for _, cb := range clusterBlobs {
		totalSize += int64(len(cb))
	}
	rootPlain := make([]byte, 48)
	binary.LittleEndian.PutUint64(rootPlain[0:8], uint64(len(plain)))
	binary.LittleEndian.PutUint64(rootPlain[8:16], uint64(totalSize))
	binary.LittleEndian.PutUint32(rootPlain[16:20], segSize)
	binary.LittleEndian.PutUint32(rootPlain[20:24], perCluster)
	rootPlain[24] = aeaCompressionNone
	rootPlain[25] = aeaChecksumSHA256

	rhMat, err := aeaDerive(mainKey, nil, []byte("AEA_RHEK"), 80)
	if err != nil {
		return nil, err
	}
	rhMACKey, rhAESKey, rhIV := aeaHeaderKey(rhMat)
	rootEnc, err := aeaCTR(rhAESKey, rhIV, rootPlain)
	if err != nil {
		return nil, err
	}
	rootPrefix := append(append([]byte(nil), nextMAC...), authData...)
	rootMAC := aeaMAC(rhMACKey, rootEnc, rootPrefix)

	var out bytes.Buffer
	out.WriteString("AEA1")
	var u32 [4]byte
	binary.LittleEndian.PutUint32(u32[:], profileScrypt)
	out.Write(u32[:])
	binary.LittleEndian.PutUint32(u32[:], uint32(len(authData)))
	out.Write(u32[:])
	out.Write(authData)
	out.Write(salt)
	out.Write(rootMAC)
	out.Write(rootEnc)
	out.Write(nextMAC)
	for _, cb := range clusterBlobs {
		out.Write(cb)
	}
	return out.Bytes(), nil
}
