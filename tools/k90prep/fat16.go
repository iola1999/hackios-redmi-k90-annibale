package main

import (
	"compress/gzip"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"unicode/utf16"
)

type Fat16Volume struct {
	img          []byte
	clusterBytes int
	fatStart     int
	fatBytes     int
	rootStart    int
	rootBytes    int
	dataStart    int
}

type Fat16Entry struct {
	Name         string
	ShortName    string
	IsDir        bool
	FirstCluster uint16
	Size         uint32
}

type FWManifestEntry struct {
	Name   string `json:"name"`
	Size   int    `json:"size"`
	SHA256 string `json:"sha256"`
}

type FWManifest struct {
	Image string            `json:"image"`
	Files []FWManifestEntry `json:"files"`
}

func OpenFat16Image(path string) (*Fat16Volume, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	var r io.Reader = f
	if strings.HasSuffix(strings.ToLower(path), ".gz") {
		gz, err := gzip.NewReader(f)
		if err != nil {
			return nil, fmt.Errorf("gzip open %s: %w", path, err)
		}
		defer gz.Close()
		r = gz
	}
	raw, err := io.ReadAll(r)
	if err != nil {
		return nil, err
	}
	return ParseFat16(raw)
}

func ParseFat16(img []byte) (*Fat16Volume, error) {
	if len(img) < 512 {
		return nil, fmt.Errorf("image too short for FAT16 boot sector (%d bytes)", len(img))
	}
	bps := int(binary.LittleEndian.Uint16(img[11:13]))
	spc := int(img[13])
	reserved := int(binary.LittleEndian.Uint16(img[14:16]))
	fats := int(img[16])
	rootEntries := int(binary.LittleEndian.Uint16(img[17:19]))
	fatSectors := int(binary.LittleEndian.Uint16(img[22:24]))
	if (bps != 512 && bps != 4096) || spc == 0 || fats == 0 {
		return nil, fmt.Errorf("invalid FAT16 boot sector (bps=%d spc=%d fats=%d)", bps, spc, fats)
	}
	if rootEntries == 0 || fatSectors == 0 {
		return nil, fmt.Errorf("image is not FAT16 (root_entries=%d fat_size=%d; FAT32 unsupported)", rootEntries, fatSectors)
	}
	fatStart := reserved * bps
	fatBytes := fatSectors * bps
	rootStart := fatStart + fats*fatBytes
	rootBytes := rootEntries * 32
	rootAligned := (rootBytes + bps - 1) &^ (bps - 1)
	dataStart := rootStart + rootAligned
	if fatStart < 0 || dataStart < rootStart || dataStart > len(img) {
		return nil, fmt.Errorf("FAT16 image truncated before data area (%d < %d)", len(img), dataStart)
	}
	return &Fat16Volume{
		img:          img,
		clusterBytes: bps * spc,
		fatStart:     fatStart,
		fatBytes:     fatBytes,
		rootStart:    rootStart,
		rootBytes:    rootBytes,
		dataStart:    dataStart,
	}, nil
}

func (v *Fat16Volume) nextCluster(c uint16) (uint16, bool, error) {
	if c < 2 {
		return 0, false, fmt.Errorf("invalid FAT16 cluster %d", c)
	}
	off := v.fatStart + int(c)*2
	if off+2 > v.fatStart+v.fatBytes || off+2 > len(v.img) {
		return 0, false, fmt.Errorf("FAT16 cluster %d out of FAT bounds", c)
	}
	val := binary.LittleEndian.Uint16(v.img[off : off+2])
	if val == 0 || val >= 0xfff8 {
		return 0, false, nil
	}
	return val, true, nil
}

func (v *Fat16Volume) ReadChain(first uint16, limit int) ([]byte, error) {
	if limit == 0 {
		return []byte{}, nil
	}
	var out []byte
	seen := make(map[uint16]struct{})
	cur := first
	for {
		if cur < 2 || cur >= 0xfff8 {
			return nil, fmt.Errorf("corrupt FAT16 cluster %d", cur)
		}
		if _, dup := seen[cur]; dup {
			return nil, fmt.Errorf("cyclic FAT16 cluster chain at %d", cur)
		}
		seen[cur] = struct{}{}
		off := v.dataStart + int(cur-2)*v.clusterBytes
		if off < v.dataStart || off+v.clusterBytes > len(v.img) {
			return nil, fmt.Errorf("FAT16 cluster %d extends past end of image", cur)
		}
		out = append(out, v.img[off:off+v.clusterBytes]...)
		if limit > 0 && len(out) >= limit {
			return out[:limit], nil
		}
		nxt, more, err := v.nextCluster(cur)
		if err != nil {
			return nil, err
		}
		if !more {
			break
		}
		cur = nxt
	}
	if limit > 0 && len(out) > limit {
		return out[:limit], nil
	}
	return out, nil
}

func decodeLFNPiece(ent []byte) string {
	offs := [13]int{1, 3, 5, 7, 9, 14, 16, 18, 20, 22, 24, 28, 30}
	var units []uint16
	for _, o := range offs {
		u := binary.LittleEndian.Uint16(ent[o : o+2])
		if u == 0x0000 || u == 0xffff {
			break
		}
		units = append(units, u)
	}
	return string(utf16.Decode(units))
}

func (v *Fat16Volume) parseDir(buf []byte) []Fat16Entry {
	var out []Fat16Entry
	lfn := make(map[int]string)
	for off := 0; off+32 <= len(buf); off += 32 {
		ent := buf[off : off+32]
		if ent[0] == 0x00 {
			break
		}
		if ent[0] == 0xe5 {
			clear(lfn)
			continue
		}
		if ent[11]&0x0f == 0x0f {
			seq := int(ent[0] & 0x3f)
			lfn[seq] = decodeLFNPiece(ent)
			continue
		}
		if ent[11]&0x08 != 0 {
			clear(lfn)
			continue
		}
		base := strings.TrimRight(string(ent[0:8]), " ")
		ext := strings.TrimRight(string(ent[8:11]), " ")
		shortName := base
		if ext != "" {
			shortName += "." + ext
		}
		name := shortName
		if len(lfn) > 0 {
			orders := make([]int, 0, len(lfn))
			for k := range lfn {
				orders = append(orders, k)
			}
			sort.Ints(orders)
			var sb strings.Builder
			for _, k := range orders {
				sb.WriteString(lfn[k])
			}
			if assembled := strings.SplitN(sb.String(), "\x00", 2)[0]; assembled != "" {
				name = assembled
			}
		}
		out = append(out, Fat16Entry{
			Name:         name,
			ShortName:    shortName,
			IsDir:        ent[11]&0x10 != 0,
			FirstCluster: binary.LittleEndian.Uint16(ent[26:28]),
			Size:         binary.LittleEndian.Uint32(ent[28:32]),
		})
		clear(lfn)
	}
	return out
}

func (v *Fat16Volume) ListDir(dirPath string) ([]Fat16Entry, error) {
	dirBuf := v.img[v.rootStart : v.rootStart+v.rootBytes]
	parts := strings.Split(strings.Trim(dirPath, "/"), "/")
	for _, part := range parts {
		if part == "" {
			continue
		}
		entries := v.parseDir(dirBuf)
		var match *Fat16Entry
		for i := range entries {
			if strings.EqualFold(entries[i].Name, part) || strings.EqualFold(entries[i].ShortName, part) {
				match = &entries[i]
				break
			}
		}
		if match == nil || !match.IsDir {
			return nil, fmt.Errorf("directory %q not found in FAT16 image", dirPath)
		}
		var err error
		dirBuf, err = v.ReadChain(match.FirstCluster, -1)
		if err != nil {
			return nil, err
		}
	}
	return v.parseDir(dirBuf), nil
}

// ExtractFirmware extracts modem (image/kiwi) or bluetooth (image/hmt*) firmware files and writes manifest.json.
func ExtractFirmware(kind, imagePath, dstDir string) (*FWManifest, error) {
	var targetDir, prefix string
	switch kind {
	case "modem":
		targetDir = "image/kiwi"
	case "bluetooth":
		targetDir = "image"
		prefix = "hmt"
	default:
		return nil, fmt.Errorf("unknown firmware source %q (expected modem or bluetooth)", kind)
	}
	vol, err := OpenFat16Image(imagePath)
	if err != nil {
		return nil, err
	}
	entries, err := vol.ListDir(targetDir)
	if err != nil {
		return nil, err
	}
	if err := os.MkdirAll(dstDir, 0o755); err != nil {
		return nil, err
	}
	sort.Slice(entries, func(i, j int) bool { return entries[i].Name < entries[j].Name })
	manifest := &FWManifest{Image: filepath.Base(imagePath)}
	hasTLV := false
	for _, e := range entries {
		if e.IsDir {
			continue
		}
		if prefix != "" && !strings.HasPrefix(e.Name, prefix) {
			continue
		}
		if strings.ContainsAny(e.Name, `/\`) || e.Name == "." || e.Name == ".." {
			return nil, fmt.Errorf("unsafe firmware entry name %q", e.Name)
		}
		data, err := vol.ReadChain(e.FirstCluster, int(e.Size))
		if err != nil {
			return nil, fmt.Errorf("%s: %w", e.Name, err)
		}
		if err := os.WriteFile(filepath.Join(dstDir, e.Name), data, 0o644); err != nil {
			return nil, err
		}
		sum := sha256.Sum256(data)
		manifest.Files = append(manifest.Files, FWManifestEntry{
			Name:   e.Name,
			Size:   len(data),
			SHA256: hex.EncodeToString(sum[:]),
		})
		if strings.HasSuffix(e.Name, ".tlv") {
			hasTLV = true
		}
	}
	if kind == "bluetooth" && !hasTLV {
		return nil, errors.New("bluetooth image missing hmt*.tlv rampatch")
	}
	if len(manifest.Files) == 0 {
		return nil, fmt.Errorf("no %s firmware files found under %s", kind, targetDir)
	}
	encoded, err := json.MarshalIndent(manifest, "", " ")
	if err != nil {
		return nil, err
	}
	encoded = append(encoded, '\n')
	if err := os.WriteFile(filepath.Join(dstDir, "manifest.json"), encoded, 0o644); err != nil {
		return nil, err
	}
	return manifest, nil
}
