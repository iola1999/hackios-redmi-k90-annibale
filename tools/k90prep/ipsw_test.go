package main

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/binary"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func buildTestZIP(t *testing.T, forceZIP64 bool) ([]byte, map[string][]byte) {
	t.Helper()
	files := map[string][]byte{
		"stored.dmg":   bytes.Repeat([]byte("STORED_PAYLOAD_0123456789ABCDEF!"), 2048),
		"deflated.bin": bytes.Repeat([]byte("DEFLATED_TEXT_LINE_FOR_IPSW_TEST\n"), 512),
	}
	var buf bytes.Buffer
	zw := zip.NewWriter(&buf)
	for _, name := range []string{"stored.dmg", "deflated.bin"} {
		hdr := &zip.FileHeader{Name: name}
		if name == "stored.dmg" {
			hdr.Method = zip.Store
		} else {
			hdr.Method = zip.Deflate
		}
		w, err := zw.CreateHeader(hdr)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write(files[name]); err != nil {
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	raw := buf.Bytes()
	if !forceZIP64 {
		return raw, files
	}
	// Wrap the standard archive's central directory with an explicit ZIP64 EOCD record so we test ZIP64 parsing too.
	cdOff, cdSize, err := parseEOCD(raw)
	if err != nil {
		t.Fatal(err)
	}
	var z64 bytes.Buffer
	z64.Write(raw[:cdOff+cdSize])
	z64Off := uint64(z64.Len())
	var eocd64 [56]byte
	binary.LittleEndian.PutUint32(eocd64[0:4], zip64EOCDSig)
	binary.LittleEndian.PutUint64(eocd64[4:12], 44)
	binary.LittleEndian.PutUint16(eocd64[12:14], 45)
	binary.LittleEndian.PutUint16(eocd64[14:16], 45)
	binary.LittleEndian.PutUint64(eocd64[24:32], uint64(len(files)))
	binary.LittleEndian.PutUint64(eocd64[32:40], uint64(len(files)))
	binary.LittleEndian.PutUint64(eocd64[40:48], uint64(cdSize))
	binary.LittleEndian.PutUint64(eocd64[48:56], uint64(cdOff))
	z64.Write(eocd64[:])
	var loc [20]byte
	binary.LittleEndian.PutUint32(loc[0:4], 0x07064b50)
	binary.LittleEndian.PutUint64(loc[8:16], z64Off)
	binary.LittleEndian.PutUint32(loc[16:20], 1)
	z64.Write(loc[:])
	var eocd32 [22]byte
	binary.LittleEndian.PutUint32(eocd32[0:4], zipEOCDSig)
	binary.LittleEndian.PutUint32(eocd32[12:16], 0xffffffff)
	binary.LittleEndian.PutUint32(eocd32[16:20], 0xffffffff)
	z64.Write(eocd32[:])
	return z64.Bytes(), files
}

func newRangeServer(t *testing.T, blob []byte, dropFirstStoredAt int) (*httptest.Server, *atomic.Int32) {
	t.Helper()
	var dropped atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodHead {
			w.Header().Set("Content-Length", strconv.Itoa(len(blob)))
			w.Header().Set("Accept-Ranges", "bytes")
			w.WriteHeader(http.StatusOK)
			return
		}
		rng := r.Header.Get("Range")
		if !strings.HasPrefix(rng, "bytes=") {
			http.Error(w, "missing range", http.StatusBadRequest)
			return
		}
		parts := strings.SplitN(strings.TrimPrefix(rng, "bytes="), "-", 2)
		start, err1 := strconv.Atoi(parts[0])
		end, err2 := strconv.Atoi(parts[1])
		if err1 != nil || err2 != nil || start < 0 || end >= len(blob) || start > end {
			http.Error(w, "bad range", http.StatusRequestedRangeNotSatisfiable)
			return
		}
		slice := blob[start : end+1]
		w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(blob)))
		w.Header().Set("Content-Length", strconv.Itoa(len(slice)))
		w.WriteHeader(http.StatusPartialContent)
		if dropFirstStoredAt > 0 && end < len(blob)-50 && len(slice) > dropFirstStoredAt && dropped.CompareAndSwap(0, 1) {
			// Simulate abrupt TCP disconnect mid-stream during the stored member download (not tail/CD).
			_, _ = w.Write(slice[:dropFirstStoredAt])
			if fl, ok := w.(http.Flusher); ok {
				fl.Flush()
			}
			if hj, ok := w.(http.Hijacker); ok {
				if conn, _, err := hj.Hijack(); err == nil {
					_ = conn.Close()
					return
				}
			}
			return
		}
		_, _ = w.Write(slice)
	}))
	t.Cleanup(srv.Close)
	return srv, &dropped
}

func TestRemoteZIPResumeAndVerify(t *testing.T) {
	for _, isZIP64 := range []bool{false, true} {
		name := "zip32"
		if isZIP64 {
			name = "zip64"
		}
		t.Run(name, func(t *testing.T) {
			blob, want := buildTestZIP(t, isZIP64)
			srv, dropped := newRangeServer(t, blob, 16384)
			client := srv.Client()
			ctx := context.Background()

			size, err := ProbeRemoteSize(ctx, client, srv.URL)
			if err != nil || size != int64(len(blob)) {
				t.Fatalf("ProbeRemoteSize got %d err %v", size, err)
			}
			members, err := ListRemoteZIP(ctx, client, srv.URL, size)
			if err != nil || len(members) != 2 {
				t.Fatalf("ListRemoteZIP got %d members err %v", len(members), err)
			}

			outDir := t.TempDir()
			for _, m := range members {
				outPath := filepath.Join(outDir, m.Name)
				res, err := DownloadMember(ctx, client, srv.URL, size, m, outPath, DownloadOptions{
					Attempts:     4,
					RetryWait:    10 * time.Millisecond,
					ExpectSHA256: sha256Hex(want[m.Name]),
				})
				if err != nil {
					t.Fatalf("DownloadMember(%s): %v", m.Name, err)
				}
				got, err := os.ReadFile(outPath)
				if err != nil {
					t.Fatal(err)
				}
				if !bytes.Equal(got, want[m.Name]) {
					t.Fatalf("%s content mismatch", m.Name)
				}
				if res.Bytes != int64(len(want[m.Name])) {
					t.Fatalf("%s length mismatch: %d", m.Name, res.Bytes)
				}
			}
			if dropped.Load() != 1 {
				t.Fatalf("expected simulated mid-stream drop to exercise Range resume, dropped=%d", dropped.Load())
			}

			// Wrong SHA-256 must fail and leave no published output file.
			badOut := filepath.Join(outDir, "bad.dmg")
			_, err = DownloadMember(ctx, client, srv.URL, size, members[0], badOut, DownloadOptions{
				Attempts:     1,
				RetryWait:    time.Millisecond,
				ExpectSHA256: strings.Repeat("0", 64),
			})
			if err == nil {
				t.Fatal("expected SHA-256 mismatch error")
			}
			if _, statErr := os.Stat(badOut); !os.IsNotExist(statErr) {
				t.Fatalf("corrupted output %s should not exist", badOut)
			}
		})
	}
}
