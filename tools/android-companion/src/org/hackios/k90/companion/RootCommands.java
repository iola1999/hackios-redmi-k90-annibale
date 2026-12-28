package org.hackios.k90.companion;

import java.nio.charset.StandardCharsets;
import java.util.Locale;

/**
 * Pure-Java command builders and safety validators for REDMI K90 (annibale) bare-metal dual-boot.
 * Kept free of android.* imports so host unit tests can verify every slot and safety invariant
 * directly with standard javac/java.
 */
public final class RootCommands {
    private static final byte[] ANDROID_BOOT_MAGIC = "ANDROID!".getBytes(StandardCharsets.US_ASCII);

    public enum BootSlotKind {
        ANDROID_V4,
        XNULOADER_V1_GZIP,
        UNKNOWN
    }

    public static final class SwitchPlan {
        public final boolean allowed;
        public final String targetSlot;
        public final int targetSlotIndex;
        public final String shellCommand;
        public final String reason;

        public SwitchPlan(boolean allowed, String targetSlot, int targetSlotIndex, String shellCommand, String reason) {
            this.allowed = allowed;
            this.targetSlot = targetSlot;
            this.targetSlotIndex = targetSlotIndex;
            this.shellCommand = shellCommand;
            this.reason = reason;
        }
    }

    public static final class PartitionReport {
        public final boolean hasDarwin;
        public final boolean hasDarwinVar;
        public final boolean hasDarwinNvram;
        public final boolean darwinVarMounted;

        public PartitionReport(boolean hasDarwin, boolean hasDarwinVar, boolean hasDarwinNvram, boolean darwinVarMounted) {
            this.hasDarwin = hasDarwin;
            this.hasDarwinVar = hasDarwinVar;
            this.hasDarwinNvram = hasDarwinNvram;
            this.darwinVarMounted = darwinVarMounted;
        }
    }

    private RootCommands() {}

    /** Normalize ro.boot.slot_suffix ("_a", "_b", "a", "b") to "a" or "b", or null if unrecognized. */
    public static String parseSlotSuffix(String raw) {
        if (raw == null) {
            return null;
        }
        String s = raw.trim().toLowerCase(Locale.ROOT);
        if (s.startsWith("_")) {
            s = s.substring(1);
        }
        if ("a".equals(s) || "b".equals(s)) {
            return s;
        }
        return null;
    }

    private static int readLE32(byte[] buf, int off) {
        return (buf[off] & 0xff)
                | ((buf[off + 1] & 0xff) << 8)
                | ((buf[off + 2] & 0xff) << 16)
                | ((buf[off + 3] & 0xff) << 24);
    }

    /**
     * Classify a boot_a / boot_b header dump using the same rule as xnuloader (dual-boot-setup.md §5):
     * header v1 with gzip-compressed kernel payload at page 1 is xnuloader; header v4 is stock Android.
     */
    public static BootSlotKind classifyBootHeader(byte[] head) {
        if (head == null || head.length < 44) {
            return BootSlotKind.UNKNOWN;
        }
        for (int i = 0; i < ANDROID_BOOT_MAGIC.length; i++) {
            if (head[i] != ANDROID_BOOT_MAGIC[i]) {
                return BootSlotKind.UNKNOWN;
            }
        }
        int headerVersion = readLE32(head, 40);
        if (headerVersion == 4) {
            return BootSlotKind.ANDROID_V4;
        }
        if (headerVersion == 1) {
            int pageSize = readLE32(head, 36);
            if (pageSize >= 2048 && pageSize + 2 <= head.length
                    && (head[pageSize] & 0xff) == 0x1f
                    && (head[pageSize + 1] & 0xff) == 0x8b) {
                return BootSlotKind.XNULOADER_V1_GZIP;
            }
        }
        return BootSlotKind.UNKNOWN;
    }

    /**
     * Build the root shell command to switch to the xnuloader slot and reboot.
     * Prefers Stable AIDL IBootControl (tx 9 setActiveBootSlot + tx 1 getActiveBootSlot readback,
     * since `service call` exits 0 even on Binder errors) and falls back to legacy HIDL bootctl.
     */
    public static String buildSlotSwitchCommand(int slotIndex) {
        if (slotIndex != 0 && slotIndex != 1) {
            throw new IllegalArgumentException("slotIndex must be 0 (a) or 1 (b)");
        }
        String hexSlot = String.format(Locale.ROOT, "%08x", slotIndex);
        return "svc=android.hardware.boot.IBootControl/default; "
                + "{ { service call \"$svc\" 9 i32 " + slotIndex
                + " 2>/dev/null | grep -qiE 'Parcel\\(00000000([^0-9a-fA-F]|$)'; }"
                + " && { service call \"$svc\" 1"
                + " 2>/dev/null | grep -qiE 'Parcel\\(00000000[[:space:]]+" + hexSlot + "([^0-9a-fA-F]|$)'; }"
                + " || bootctl set-active-boot-slot " + slotIndex + "; } && reboot";
    }

    /**
     * Decide whether switching to iOS is safe and return the exact command or refusal reason.
     */
    public static SwitchPlan planSwitchToIos(
            String activeSlot,
            BootSlotKind slotA,
            BootSlotKind slotB,
            boolean otaBusy,
            boolean darwinVarMounted) {
        String cur = parseSlotSuffix(activeSlot);
        if (cur == null) {
            return new SwitchPlan(false, null, -1, null, "Active Android boot slot is unknown.");
        }
        if (otaBusy) {
            return new SwitchPlan(false, null, -1, null, "Android Virtual A/B OTA is in progress; wait for merge.");
        }
        if (darwinVarMounted) {
            return new SwitchPlan(false, null, -1, null, "darwin_var is mounted in Android; unmount before switching.");
        }
        boolean aIsLoader = slotA == BootSlotKind.XNULOADER_V1_GZIP;
        boolean bIsLoader = slotB == BootSlotKind.XNULOADER_V1_GZIP;
        if (aIsLoader && bIsLoader) {
            return new SwitchPlan(false, null, -1, null, "Both boot_a and boot_b contain xnuloader; refusing ambiguous switch.");
        }
        if (!aIsLoader && !bIsLoader) {
            return new SwitchPlan(false, null, -1, null, "No xnuloader image found in boot_a or boot_b.");
        }
        String target = aIsLoader ? "a" : "b";
        int idx = aIsLoader ? 0 : 1;
        if (target.equals(cur)) {
            return new SwitchPlan(false, target, idx, null, "Target slot matches current Android slot; refusing.");
        }
        return new SwitchPlan(true, target, idx, buildSlotSwitchCommand(idx),
                "Ready to activate slot " + target + " (index " + idx + ") and reboot into xnuloader.");
    }

    /** Parse `ethtool -P wlan0` output and enforce the same unicast/non-zero rules as xnuloader/wifi_mac.py. */
    public static String parsePermanentMac(String stdout) {
        if (stdout == null) {
            return null;
        }
        String line = stdout.trim();
        String prefix = "Permanent address: ";
        if (!line.startsWith(prefix) || line.indexOf('\n') >= 0 || line.indexOf('\r') >= 0) {
            return null;
        }
        String addr = line.substring(prefix.length()).trim().toLowerCase(Locale.ROOT);
        String[] parts = addr.split(":", -1);
        if (parts.length != 6) {
            return null;
        }
        int firstOctet = -1;
        for (int i = 0; i < 6; i++) {
            if (parts[i].length() != 2) {
                return null;
            }
            int val;
            try {
                val = Integer.parseInt(parts[i], 16);
            } catch (NumberFormatException e) {
                return null;
            }
            if (i == 0) {
                firstOctet = val;
            }
        }
        if ((firstOctet & 1) != 0
                || "00:00:00:00:00:00".equals(addr)
                || "02:00:00:00:00:00".equals(addr)) {
            return null;
        }
        return addr;
    }

    /** Inspect `/dev/block/by-name` listing and `/proc/mounts` for HackiOS dual-boot partitions. */
    public static PartitionReport parsePartitionReport(String byNameListing, String procMounts) {
        boolean hasDarwin = false;
        boolean hasVar = false;
        boolean hasNvram = false;
        if (byNameListing != null) {
            for (String raw : byNameListing.split("\\r?\\n")) {
                String name = raw.trim();
                if ("darwin".equals(name)) {
                    hasDarwin = true;
                } else if ("darwin_var".equals(name)) {
                    hasVar = true;
                } else if ("darwin_nvram".equals(name)) {
                    hasNvram = true;
                }
            }
        }
        boolean varMounted = false;
        if (procMounts != null) {
            for (String line : procMounts.split("\\r?\\n")) {
                String[] cols = line.trim().split("\\s+");
                if (cols.length >= 2 && (cols[0].contains("darwin_var") || cols[1].contains("darwin_var"))) {
                    varMounted = true;
                    break;
                }
            }
        }
        return new PartitionReport(hasDarwin, hasVar, hasNvram, varMounted);
    }

    /** Detect active Virtual A/B snapshot merge from `update_engine_client` / `snapshotctl` output. */
    public static boolean isOtaBusy(String statusOutput) {
        if (statusOutput == null) {
            return false;
        }
        String lower = statusOutput.toLowerCase(Locale.ROOT);
        return lower.contains("update_status_downloading")
                || lower.contains("update_status_verifying")
                || lower.contains("update_status_finalizing")
                || lower.contains("update_status_updated_need_reboot")
                || lower.contains("merging");
    }
}
