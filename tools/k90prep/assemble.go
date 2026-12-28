package main

import (
	"errors"
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

func cmdAssemble(args []string) error {
	fs := flag.NewFlagSet("assemble", flag.ContinueOnError)
	releaseDir := fs.String("release", ".", "unpacked HackiOS release directory")
	ipswDir := fs.String("ipsw", "", "directory holding os.dmg, systemos.dmg, appos.dmg (and kernelcache.macho)")
	modem := fs.String("modem", "", "modem_a partition image (.img or .img.gz)")
	bt := fs.String("bluetooth", "", "bluetooth_a partition image (.img or .img.gz)")
	zap := fs.String("zap", "", "gen80000_zap.mbn file")
	iris := fs.String("iris", "", "optional vpu35_4v.mbn file")
	camera := fs.String("camera", "", "optional camera sensor/tuning directory")
	wifiMAC := fs.String("wifi-mac-file", "", "optional factory Wi-Fi MAC file")
	header := fs.Int("header-version", 1, "Android boot header version (1, 3 or 4)")
	outDir := fs.String("o", "out", "output directory for root.apfs and boot-ios.img")
	skipPython := fs.Bool("skip-python", false, "verify inputs and extract firmware only, skipping assemble.py sealing")
	prog := fs.Bool("progress", false, "emit machine-readable step/progress lines")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *header != 1 && *header != 3 && *header != 4 {
		return fmt.Errorf("unsupported Android boot header version %d", *header)
	}
	if *ipswDir == "" || *modem == "" || *bt == "" || *zap == "" {
		return errors.New("assemble requires --ipsw, --modem, --bluetooth, and --zap")
	}
	rep := progressReporter{structured: *prog, out: os.Stdout}

	rep.Step("verify-release")
	manifest, count, err := VerifyRelease(*releaseDir, rep.Progress)
	if err != nil {
		return err
	}
	fmt.Printf("k90prep: release manifest verified (%d files)\n", count)

	if manifest.RequiresFactoryWifiMAC {
		if *wifiMAC == "" {
			return errors.New("release requires --wifi-mac-file")
		}
		if _, err := ReadFactoryMAC(*wifiMAC); err != nil {
			return fmt.Errorf("wifi-mac-file: %w", err)
		}
	}

	rep.Step("verify-ipsw")
	if _, err := VerifyIPSWDir(manifest, *ipswDir); err != nil {
		return err
	}

	stageDir, err := os.MkdirTemp("", "k90prep-fw-*")
	if err != nil {
		return err
	}
	defer os.RemoveAll(stageDir)

	rep.Step("extract-modem")
	modemMF, err := ExtractFirmware("modem", *modem, filepath.Join(stageDir, "fw-modem"))
	if err != nil {
		return fmt.Errorf("modem: %w", err)
	}
	rep.Step("extract-bluetooth")
	btMF, err := ExtractFirmware("bluetooth", *bt, filepath.Join(stageDir, "fw-bt"))
	if err != nil {
		return fmt.Errorf("bluetooth: %w", err)
	}
	if _, err := os.Stat(*zap); err != nil {
		return fmt.Errorf("zap: %w", err)
	}
	if *iris != "" {
		if _, err := os.Stat(*iris); err != nil {
			return fmt.Errorf("iris: %w", err)
		}
	}
	fwHashes := make(map[string]string, len(modemMF.Files)+len(btMF.Files))
	for _, f := range modemMF.Files {
		fwHashes[f.Name] = f.SHA256
	}
	for _, f := range btMF.Files {
		fwHashes[f.Name] = f.SHA256
	}
	var changed []string
	for name, want := range manifest.Expected.FirmwareSHA256 {
		if got, ok := fwHashes[name]; ok && got != want {
			changed = append(changed, name)
		}
	}
	if len(changed) > 0 {
		fmt.Printf("k90prep: note: device firmware differs from tested release in %s\n", strings.Join(changed, ", "))
	}
	if *skipPython {
		rep.Step("done")
		fmt.Printf("k90prep: preflight passed (%d modem files, %d bluetooth files)\n", len(modemMF.Files), len(btMF.Files))
		return nil
	}

	assemblePy := filepath.Join(*releaseDir, "tools", "release", "assemble.py")
	if _, err := os.Stat(assemblePy); err != nil {
		return fmt.Errorf("missing %s: %w", assemblePy, err)
	}
	pyArgs := []string{
		assemblePy, "build",
		"--ipsw", *ipswDir,
		"--modem", *modem,
		"--bluetooth", *bt,
		"--zap", *zap,
		"-o", *outDir,
	}
	if *header != 1 {
		pyArgs = append(pyArgs, "--header-version", fmt.Sprint(*header))
	}
	if *iris != "" {
		pyArgs = append(pyArgs, "--iris", *iris)
	}
	if *camera != "" {
		pyArgs = append(pyArgs, "--camera", *camera)
	}
	if *wifiMAC != "" {
		pyArgs = append(pyArgs, "--wifi-mac-file", *wifiMAC)
	}
	rep.Step("seal-images")
	cmd := exec.Command("python3", pyArgs...)
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("assemble.py build failed: %w", err)
	}
	rep.Step("done")
	return nil
}
