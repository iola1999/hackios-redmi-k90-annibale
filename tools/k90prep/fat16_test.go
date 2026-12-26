package main

import (
	"bytes"
	"compress/gzip"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func buildSyntheticFAT16(tree map[string]any) []byte {
	const (
		bps         = 512
		spc         = 4
		reserved    = 1
		fats        = 2
		rootEntries = 64
		fatSectors  = 4
		clusters    = 64
		csize       = bps * spc
	)
	fat := make([]uint16, 2+clusters)
	fat[0] = 0xfff8
	fat[1] = 0xffff
	data := make([]byte, clusters*csize)
	nxt := uint16(2)

	alloc := func(content []byte) uint16 {
		if len(content) == 0 {
			return 0
		}
		count := (len(content) + csize - 1) / csize
		first := nxt
		for i := 0; i < count; i++ {
			c := nxt
			nxt++
			if i+1 < count {
				fat[c] = c + 1
			} else {
				fat[c] = 0xffff
			}
			start := i * csize
			end := start + csize
			if end > len(content) {
				end = len(content)
			}
			copy(data[int(c-2)*csize:], content[start:end])
		}
		return first
	}

	dirent := func(longName string, short11 []byte, attr byte, cluster uint16, size uint32) []byte {
		var out bytes.Buffer
		var csum byte
		for _, b := range short11 {
			csum = ((csum >> 1) | ((csum & 1) << 7)) + b
		}
		units := make([]uint16, 0, len(longName)+1)
		for _, r := range longName {
			units = append(units, uint16(r))
		}
		units = append(units, 0x0000)
		for len(units)%13 != 0 {
			units = append(units, 0xffff)
		}
		pieces := len(units) / 13
		offs := [13]int{1, 3, 5, 7, 9, 14, 16, 18, 20, 22, 24, 28, 30}
		for idx := pieces; idx >= 1; idx-- {
			var ent [32]byte
			ent[0] = byte(idx)
			if idx == pieces {
				ent[0] |= 0x40
			}
			ent[11] = 0x0f
			ent[13] = csum
			piece := units[(idx-1)*13 : idx*13]
			for k, o := range offs {
				binary.LittleEndian.PutUint16(ent[o:o+2], piece[k])
			}
			out.Write(ent[:])
		}
		var ent [32]byte
		copy(ent[0:11], short11)
		ent[11] = attr
		binary.LittleEndian.PutUint16(ent[26:28], cluster)
		binary.LittleEndian.PutUint32(ent[28:32], size)
		out.Write(ent[:])
		return out.Bytes()
	}

	var buildDir func(map[string]any) []byte
	buildDir = func(node map[string]any) []byte {
		var buf bytes.Buffer
		i := 0
		for name, val := range node {
			short := []byte(fmt.Sprintf("F%06d BIN", i))
			i++
			switch v := val.(type) {
			case map[string]any:
				c := alloc(buildDir(v))
				buf.Write(dirent(name, short, 0x10, c, 0))
			case []byte:
				c := alloc(v)
				buf.Write(dirent(name, short, 0x20, c, uint32(len(v))))
			}
		}
		return buf.Bytes()
	}

	root := buildDir(tree)
	boot := make([]byte, bps)
	binary.LittleEndian.PutUint16(boot[11:13], bps)
	boot[13] = spc
	binary.LittleEndian.PutUint16(boot[14:16], reserved)
	boot[16] = fats
	binary.LittleEndian.PutUint16(boot[17:19], rootEntries)
	boot[21] = 0xf8
	binary.LittleEndian.PutUint16(boot[22:24], fatSectors)

	fatBuf := make([]byte, fatSectors*bps)
	for i, v := range fat {
		binary.LittleEndian.PutUint16(fatBuf[i*2:i*2+2], v)
	}
	rootBuf := make([]byte, rootEntries*32)
	copy(rootBuf, root)

	var img bytes.Buffer
	img.Write(boot)
	for i := 0; i < fats; i++ {
		img.Write(fatBuf)
	}
	img.Write(rootBuf)
	img.Write(data)
	return img.Bytes()
}

func TestFat16ExtractModemAndBluetooth(t *testing.T) {
	dir := t.TempDir()
	amss := bytes.Repeat([]byte("HYPEROS4_WCN7850_AMSS20"), 128)
	modemImg := buildSyntheticFAT16(map[string]any{
		"image": map[string]any{
			"kiwi": map[string]any{
				"amss20.bin": amss,
				"bdwlan.e01": []byte("BDF_ENTRY"),
				"zero.flag":  []byte{},
			},
		},
	})
	modemGzPath := filepath.Join(dir, "modem_a.img.gz")
	var gzBuf bytes.Buffer
	gw := gzip.NewWriter(&gzBuf)
	_, _ = gw.Write(modemImg)
	_ = gw.Close()
	_ = os.WriteFile(modemGzPath, gzBuf.Bytes(), 0o644)

	wifiOut := filepath.Join(dir, "wifi")
	mf, err := ExtractFirmware("modem", modemGzPath, wifiOut)
	if err != nil {
		t.Fatalf("ExtractFirmware modem: %v", err)
	}
	if len(mf.Files) != 3 {
		t.Fatalf("expected 3 wifi files, got %d", len(mf.Files))
	}
	gotAmss, err := os.ReadFile(filepath.Join(wifiOut, "amss20.bin"))
	if err != nil || !bytes.Equal(gotAmss, amss) {
		t.Fatal("amss20.bin content mismatch")
	}
	gotManifestBytes, err := os.ReadFile(filepath.Join(wifiOut, "manifest.json"))
	if err != nil {
		t.Fatal(err)
	}
	var parsed FWManifest
	if err := json.Unmarshal(gotManifestBytes, &parsed); err != nil || len(parsed.Files) != 3 {
		t.Fatalf("manifest.json parse failed: %v", err)
	}

	btImg := buildSyntheticFAT16(map[string]any{
		"image": map[string]any{
			"hmtbtfw20.tlv": []byte("RAMPATCH"),
			"hmtnv20.b01":   []byte("NVM"),
			"other.tlv":     []byte("SKIP"),
		},
	})
	btPath := filepath.Join(dir, "bluetooth_a.img")
	_ = os.WriteFile(btPath, btImg, 0o644)
	btOut := filepath.Join(dir, "bt")
	btMF, err := ExtractFirmware("bluetooth", btPath, btOut)
	if err != nil {
		t.Fatalf("ExtractFirmware bluetooth: %v", err)
	}
	if len(btMF.Files) != 2 {
		t.Fatalf("expected 2 hmt* files, got %d", len(btMF.Files))
	}
}

func TestFat16RejectsFAT32TruncatedAndCycles(t *testing.T) {
	if _, err := ParseFat16(make([]byte, 128)); err == nil || !strings.Contains(err.Error(), "too short") {
		t.Fatalf("expected too-short error, got %v", err)
	}
	fat32 := make([]byte, 2048)
	binary.LittleEndian.PutUint16(fat32[11:13], 512)
	fat32[13] = 8
	binary.LittleEndian.PutUint16(fat32[14:16], 32)
	fat32[16] = 2
	// rootEntries=0, fatSectors=0 -> FAT32
	if _, err := ParseFat16(fat32); err == nil || !strings.Contains(err.Error(), "FAT32 unsupported") {
		t.Fatalf("expected FAT32 error, got %v", err)
	}

	img := buildSyntheticFAT16(map[string]any{"image": map[string]any{"a.bin": []byte("ok")}})
	// Inject 2 -> 3 -> 2 cycle in FAT1 at offset 512.
	binary.LittleEndian.PutUint16(img[512+4:512+6], 3)
	binary.LittleEndian.PutUint16(img[512+6:512+8], 2)
	vol, err := ParseFat16(img)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := vol.ReadChain(2, -1); err == nil || !strings.Contains(err.Error(), "cyclic") {
		t.Fatalf("expected cyclic chain error, got %v", err)
	}
}
