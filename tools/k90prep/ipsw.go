package main

import (
	"bytes"
	"compress/flate"
	"context"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"fmt"
	"hash/crc32"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

const (
	zipLocalSig  = 0x04034b50
	zipCDSig     = 0x02014b50
	zipEOCDSig   = 0x06054b50
	zip64EOCDSig = 0x06064b50
	zipMaxTail   = 65536 + 22 + 56
)

type ZipMember struct {
	Name              string
	Method            uint16
	CRC32             uint32
	CompressedSize    int64
	UncompressedSize  int64
	LocalHeaderOffset int64
}

type DownloadOptions struct {
	Attempts     int
	RetryWait    time.Duration
	ExpectSHA256 string
	Progress     func(done, total int64)
}

type DownloadResult struct {
	Bytes  int64
	CRC32  uint32
	SHA256 string
}

func ProbeRemoteSize(ctx context.Context, client *http.Client, urlStr string) (int64, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodHead, urlStr, nil)
	if err != nil {
		return 0, err
	}
	resp, err := client.Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK && resp.StatusCode != http.StatusPartialContent {
		return 0, fmt.Errorf("HEAD %s: status %d", urlStr, resp.StatusCode)
	}
	if resp.ContentLength <= 0 {
		return 0, fmt.Errorf("HEAD %s: missing Content-Length", urlStr)
	}
	return resp.ContentLength, nil
}

func fetchRange(ctx context.Context, client *http.Client, urlStr string, start, end int64) ([]byte, error) {
	if start < 0 || end < start {
		return nil, fmt.Errorf("invalid range %d-%d", start, end)
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, urlStr, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Range", fmt.Sprintf("bytes=%d-%d", start, end))
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusPartialContent {
		return nil, fmt.Errorf("range %d-%d: expected HTTP 206, got %d", start, end, resp.StatusCode)
	}
	if err := verifyContentRangeStart(resp.Header.Get("Content-Range"), start); err != nil {
		return nil, err
	}
	want := end - start + 1
	data, err := io.ReadAll(io.LimitReader(resp.Body, want+1))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) != want {
		return nil, fmt.Errorf("range %d-%d: got %d bytes, want %d", start, end, len(data), want)
	}
	return data, nil
}

func verifyContentRangeStart(hdr string, wantStart int64) error {
	if hdr == "" {
		return nil
	}
	if !strings.HasPrefix(hdr, "bytes ") {
		return fmt.Errorf("unexpected Content-Range %q", hdr)
	}
	span := strings.SplitN(strings.TrimPrefix(hdr, "bytes "), "/", 2)[0]
	bounds := strings.SplitN(span, "-", 2)
	if len(bounds) != 2 {
		return fmt.Errorf("malformed Content-Range %q", hdr)
	}
	gotStart, err := strconv.ParseInt(bounds[0], 10, 64)
	if err != nil || gotStart != wantStart {
		return fmt.Errorf("Content-Range start %q != expected %d", bounds[0], wantStart)
	}
	return nil
}

// ListRemoteZIP reads a remote ZIP64 or ZIP32 central directory via two HTTP Range requests.
func ListRemoteZIP(ctx context.Context, client *http.Client, urlStr string, totalSize int64) ([]ZipMember, error) {
	if totalSize < 22 {
		return nil, fmt.Errorf("archive too small (%d bytes)", totalSize)
	}
	tailLen := int64(zipMaxTail)
	if tailLen > totalSize {
		tailLen = totalSize
	}
	tail, err := fetchRange(ctx, client, urlStr, totalSize-tailLen, totalSize-1)
	if err != nil {
		return nil, fmt.Errorf("read zip tail: %w", err)
	}
	cdOffset, cdSize, err := parseEOCD(tail)
	if err != nil {
		return nil, err
	}
	if cdOffset < 0 || cdSize <= 0 || cdOffset+cdSize > totalSize {
		return nil, fmt.Errorf("invalid central directory bounds offset=%d size=%d total=%d", cdOffset, cdSize, totalSize)
	}
	cd, err := fetchRange(ctx, client, urlStr, cdOffset, cdOffset+cdSize-1)
	if err != nil {
		return nil, fmt.Errorf("read central directory: %w", err)
	}
	return parseCentralDirectory(cd)
}

func parseEOCD(tail []byte) (cdOffset, cdSize int64, err error) {
	// Prefer ZIP64 EOCD when present.
	sig64 := []byte{0x50, 0x4b, 0x06, 0x06}
	if at := bytes.LastIndex(tail, sig64); at >= 0 && at+56 <= len(tail) {
		size64 := binary.LittleEndian.Uint64(tail[at+40 : at+48])
		off64 := binary.LittleEndian.Uint64(tail[at+48 : at+56])
		return int64(off64), int64(size64), nil
	}
	sig32 := []byte{0x50, 0x4b, 0x05, 0x06}
	for at := bytes.LastIndex(tail, sig32); at >= 0; at = bytes.LastIndex(tail[:at], sig32) {
		if at+22 > len(tail) {
			continue
		}
		commentLen := int(binary.LittleEndian.Uint16(tail[at+20 : at+22]))
		if at+22+commentLen == len(tail) {
			size32 := binary.LittleEndian.Uint32(tail[at+12 : at+16])
			off32 := binary.LittleEndian.Uint32(tail[at+16 : at+20])
			if size32 == 0xffffffff || off32 == 0xffffffff {
				return 0, 0, errors.New("ZIP64 sentinel in EOCD without ZIP64 EOCD record")
			}
			return int64(off32), int64(size32), nil
		}
	}
	return 0, 0, errors.New("ZIP end-of-central-directory record not found")
}

func parseCentralDirectory(cd []byte) ([]ZipMember, error) {
	var out []ZipMember
	for p := 0; p < len(cd); {
		if p+46 > len(cd) {
			return nil, fmt.Errorf("truncated central directory entry at offset %d", p)
		}
		if binary.LittleEndian.Uint32(cd[p:p+4]) != zipCDSig {
			return nil, fmt.Errorf("unexpected central directory signature at offset %d", p)
		}
		method := binary.LittleEndian.Uint16(cd[p+10 : p+12])
		crc := binary.LittleEndian.Uint32(cd[p+16 : p+20])
		csize32 := binary.LittleEndian.Uint32(cd[p+20 : p+24])
		usize32 := binary.LittleEndian.Uint32(cd[p+24 : p+28])
		nameLen := int(binary.LittleEndian.Uint16(cd[p+28 : p+30]))
		extraLen := int(binary.LittleEndian.Uint16(cd[p+30 : p+32]))
		commentLen := int(binary.LittleEndian.Uint16(cd[p+32 : p+34]))
		off32 := binary.LittleEndian.Uint32(cd[p+42 : p+46])

		next := p + 46 + nameLen + extraLen + commentLen
		if next > len(cd) {
			return nil, fmt.Errorf("central directory entry overflows buffer at offset %d", p)
		}
		name := string(cd[p+46 : p+46+nameLen])
		extra := cd[p+46+nameLen : p+46+nameLen+extraLen]

		usize := int64(usize32)
		csize := int64(csize32)
		offset := int64(off32)
		for q := 0; q+4 <= len(extra); {
			tag := binary.LittleEndian.Uint16(extra[q : q+2])
			elen := int(binary.LittleEndian.Uint16(extra[q+2 : q+4]))
			if q+4+elen > len(extra) {
				break
			}
			if tag == 0x0001 {
				pos := q + 4
				end := pos + elen
				if usize32 == 0xffffffff && pos+8 <= end {
					usize = int64(binary.LittleEndian.Uint64(extra[pos : pos+8]))
					pos += 8
				}
				if csize32 == 0xffffffff && pos+8 <= end {
					csize = int64(binary.LittleEndian.Uint64(extra[pos : pos+8]))
					pos += 8
				}
				if off32 == 0xffffffff && pos+8 <= end {
					offset = int64(binary.LittleEndian.Uint64(extra[pos : pos+8]))
				}
			}
			q += 4 + elen
		}
		out = append(out, ZipMember{
			Name:              name,
			Method:            method,
			CRC32:             crc,
			CompressedSize:    csize,
			UncompressedSize:  usize,
			LocalHeaderOffset: offset,
		})
		p = next
	}
	return out, nil
}

// DownloadMember streams one ZIP member with Range resume (Method 0) or streaming deflate (Method 8),
// verifying exact length, CRC-32, and optional SHA-256 before atomically publishing outPath.
func DownloadMember(ctx context.Context, client *http.Client, urlStr string, totalSize int64, m ZipMember, outPath string, opts DownloadOptions) (*DownloadResult, error) {
	if m.Method != 0 && m.Method != 8 {
		return nil, fmt.Errorf("%s: unsupported compression method %d", m.Name, m.Method)
	}
	if m.LocalHeaderOffset < 0 || m.LocalHeaderOffset+30 > totalSize {
		return nil, fmt.Errorf("%s: local header offset %d out of bounds", m.Name, m.LocalHeaderOffset)
	}
	hdr, err := fetchRange(ctx, client, urlStr, m.LocalHeaderOffset, m.LocalHeaderOffset+29)
	if err != nil {
		return nil, fmt.Errorf("%s: read local header: %w", m.Name, err)
	}
	if binary.LittleEndian.Uint32(hdr[0:4]) != zipLocalSig {
		return nil, fmt.Errorf("%s: invalid local file header signature", m.Name)
	}
	nameLen := int64(binary.LittleEndian.Uint16(hdr[26:28]))
	extraLen := int64(binary.LittleEndian.Uint16(hdr[28:30]))
	dataOff := m.LocalHeaderOffset + 30 + nameLen + extraLen
	if dataOff+m.CompressedSize > totalSize {
		return nil, fmt.Errorf("%s: member data extends past archive end", m.Name)
	}

	if err := os.MkdirAll(filepath.Dir(outPath), 0o755); err != nil {
		return nil, err
	}
	partPath := outPath + ".part"
	attempts := opts.Attempts
	if attempts <= 0 {
		attempts = 5
	}
	retryWait := opts.RetryWait
	if retryWait <= 0 {
		retryWait = time.Second
	}

	var lastErr error
	for attempt := 1; attempt <= attempts; attempt++ {
		var res *DownloadResult
		if m.Method == 0 {
			res, lastErr = downloadStoredOnce(ctx, client, urlStr, dataOff, m, partPath, opts.Progress)
		} else {
			res, lastErr = downloadDeflatedOnce(ctx, client, urlStr, dataOff, m, partPath, opts.Progress)
		}
		if lastErr == nil {
			if res.Bytes != m.UncompressedSize {
				lastErr = fmt.Errorf("size mismatch: got %d, want %d", res.Bytes, m.UncompressedSize)
			} else if res.CRC32 != m.CRC32 {
				_ = os.Remove(partPath)
				lastErr = fmt.Errorf("CRC-32 mismatch: got %08x, want %08x", res.CRC32, m.CRC32)
			} else if opts.ExpectSHA256 != "" && res.SHA256 != opts.ExpectSHA256 {
				_ = os.Remove(partPath)
				return nil, fmt.Errorf("SHA-256 mismatch: got %s, want %s", res.SHA256, opts.ExpectSHA256)
			} else {
				if err := os.Rename(partPath, outPath); err != nil {
					return nil, err
				}
				return res, nil
			}
		}
		if attempt < attempts {
			select {
			case <-ctx.Done():
				return nil, ctx.Err()
			case <-time.After(retryWait):
			}
		}
	}
	return nil, fmt.Errorf("%s: failed after %d attempts: %w", m.Name, attempts, lastErr)
}

func downloadStoredOnce(ctx context.Context, client *http.Client, urlStr string, dataOff int64, m ZipMember, partPath string, progress func(done, total int64)) (*DownloadResult, error) {
	var have int64
	if st, err := os.Stat(partPath); err == nil {
		have = st.Size()
		if have > m.CompressedSize {
			have = 0
		}
	}
	if have < m.CompressedSize {
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, urlStr, nil)
		if err != nil {
			return nil, err
		}
		req.Header.Set("Range", fmt.Sprintf("bytes=%d-%d", dataOff+have, dataOff+m.CompressedSize-1))
		resp, err := client.Do(req)
		if err != nil {
			return nil, err
		}
		defer resp.Body.Close()
		if resp.StatusCode != http.StatusPartialContent {
			return nil, fmt.Errorf("expected HTTP 206, got %d", resp.StatusCode)
		}
		if err := verifyContentRangeStart(resp.Header.Get("Content-Range"), dataOff+have); err != nil {
			return nil, err
		}
		flags := os.O_CREATE | os.O_WRONLY
		if have > 0 {
			flags |= os.O_APPEND
		} else {
			flags |= os.O_TRUNC
		}
		f, err := os.OpenFile(partPath, flags, 0o644)
		if err != nil {
			return nil, err
		}
		buf := make([]byte, 256<<10)
		written := have
		for {
			n, rerr := resp.Body.Read(buf)
			if n > 0 {
				if _, werr := f.Write(buf[:n]); werr != nil {
					_ = f.Close()
					return nil, werr
				}
				written += int64(n)
				if progress != nil {
					progress(written, m.CompressedSize)
				}
			}
			if rerr == io.EOF {
				break
			}
			if rerr != nil {
				_ = f.Close()
				return nil, rerr
			}
		}
		if err := f.Close(); err != nil {
			return nil, err
		}
		if written != m.CompressedSize {
			return nil, fmt.Errorf("short stored read (%d of %d)", written, m.CompressedSize)
		}
	}
	return hashPartFile(partPath)
}

func downloadDeflatedOnce(ctx context.Context, client *http.Client, urlStr string, dataOff int64, m ZipMember, partPath string, progress func(done, total int64)) (*DownloadResult, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, urlStr, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Range", fmt.Sprintf("bytes=%d-%d", dataOff, dataOff+m.CompressedSize-1))
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusPartialContent {
		return nil, fmt.Errorf("expected HTTP 206, got %d", resp.StatusCode)
	}
	if err := verifyContentRangeStart(resp.Header.Get("Content-Range"), dataOff); err != nil {
		return nil, err
	}
	f, err := os.OpenFile(partPath, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o644)
	if err != nil {
		return nil, err
	}
	fr := flate.NewReader(io.LimitReader(resp.Body, m.CompressedSize))
	defer fr.Close()
	c := crc32.NewIEEE()
	s := sha256.New()
	mw := io.MultiWriter(f, c, s)
	buf := make([]byte, 256<<10)
	var written int64
	for {
		n, rerr := fr.Read(buf)
		if n > 0 {
			if _, werr := mw.Write(buf[:n]); werr != nil {
				_ = f.Close()
				return nil, werr
			}
			written += int64(n)
			if progress != nil {
				progress(written, m.UncompressedSize)
			}
		}
		if rerr == io.EOF {
			break
		}
		if rerr != nil {
			_ = f.Close()
			return nil, rerr
		}
	}
	if err := f.Close(); err != nil {
		return nil, err
	}
	return &DownloadResult{
		Bytes:  written,
		CRC32:  c.Sum32(),
		SHA256: hex.EncodeToString(s.Sum(nil)),
	}, nil
}

func hashPartFile(path string) (*DownloadResult, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	c := crc32.NewIEEE()
	s := sha256.New()
	n, err := io.Copy(io.MultiWriter(c, s), f)
	if err != nil {
		return nil, err
	}
	return &DownloadResult{
		Bytes:  n,
		CRC32:  c.Sum32(),
		SHA256: hex.EncodeToString(s.Sum(nil)),
	}, nil
}
