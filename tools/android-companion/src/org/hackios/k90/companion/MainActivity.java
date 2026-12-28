package org.hackios.k90.companion;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.widget.Button;
import android.widget.TextView;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Minimal Gradle-free Android root companion for REDMI K90 (annibale) bare-metal dual-boot.
 * Runs read-only slot/partition/firmware checks on demand and switches to the xnuloader slot
 * only after explicit user confirmation.
 */
public final class MainActivity extends Activity {
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private TextView statusView;
    private Button refreshButton;
    private Button rebootButton;
    private RootCommands.SwitchPlan currentPlan;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);
        statusView = findViewById(R.id.status_text);
        refreshButton = findViewById(R.id.btn_refresh);
        rebootButton = findViewById(R.id.btn_reboot_ios);

        refreshButton.setOnClickListener(v -> runProbe());
        rebootButton.setOnClickListener(v -> confirmAndReboot());
        runProbe();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        worker.shutdownNow();
    }

    private void runProbe() {
        refreshButton.setEnabled(false);
        rebootButton.setEnabled(false);
        statusView.setText("Inspecting K90 boot slots and partitions...");
        worker.execute(() -> {
            String activeSlot = runSuText("getprop ro.boot.slot_suffix");
            byte[] bootA = runSuBytes("dd if=/dev/block/by-name/boot_a bs=4096 count=2 2>/dev/null");
            byte[] bootB = runSuBytes("dd if=/dev/block/by-name/boot_b bs=4096 count=2 2>/dev/null");
            RootCommands.BootSlotKind kindA = RootCommands.classifyBootHeader(bootA);
            RootCommands.BootSlotKind kindB = RootCommands.classifyBootHeader(bootB);

            String byName = runSuText("ls /dev/block/by-name 2>/dev/null");
            String mounts = runSuText("cat /proc/mounts 2>/dev/null");
            RootCommands.PartitionReport parts = RootCommands.parsePartitionReport(byName, mounts);

            String otaOut = runSuText("dumpsys android.os.UpdateEngineService 2>/dev/null || true");
            boolean otaBusy = RootCommands.isOtaBusy(otaOut);

            String macOut = runSuText("ethtool -P wlan0 2>/dev/null");
            boolean hasMac = RootCommands.parsePermanentMac(macOut) != null;

            String fwCheck = runSuText(
                    "for p in /dev/block/by-name/modem_a /dev/block/by-name/bluetooth_a "
                    + "/odm/firmware/gen80000_zap.mbn /odm/firmware/vpu35_4v.mbn; do "
                    + "[ -e \"$p\" ] && echo \"OK $p\" || echo \"MISSING $p\"; done");

            RootCommands.SwitchPlan plan = RootCommands.planSwitchToIos(
                    activeSlot, kindA, kindB, otaBusy, parts.darwinVarMounted);

            StringBuilder sb = new StringBuilder();
            sb.append("Active Android slot: ").append(RootCommands.parseSlotSuffix(activeSlot)).append('\n');
            sb.append("boot_a: ").append(kindA).append('\n');
            sb.append("boot_b: ").append(kindB).append('\n');
            sb.append("OTA busy: ").append(otaBusy).append('\n');
            sb.append('\n');
            sb.append("Partitions:\n");
            sb.append("  darwin: ").append(parts.hasDarwin ? "present" : "missing").append('\n');
            sb.append("  darwin_var: ").append(parts.hasDarwinVar ? "present" : "missing")
                    .append(parts.darwinVarMounted ? " (MOUNTED - UNSAFE)" : " (unmounted)").append('\n');
            sb.append("  darwin_nvram: ").append(parts.hasDarwinNvram ? "present" : "missing").append('\n');
            sb.append('\n');
            sb.append("Factory wlan0 MAC readable: ").append(hasMac ? "yes" : "no").append('\n');
            sb.append("Firmware sources:\n").append(fwCheck.trim()).append('\n');
            sb.append('\n');
            sb.append("Switch status: ").append(plan.reason);

            String report = sb.toString();
            runOnUiThread(() -> {
                currentPlan = plan;
                statusView.setText(report);
                refreshButton.setEnabled(true);
                rebootButton.setEnabled(plan.allowed);
            });
        });
    }

    private void confirmAndReboot() {
        RootCommands.SwitchPlan plan = currentPlan;
        if (plan == null || !plan.allowed) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle(R.string.confirm_title)
                .setMessage("Activate slot " + plan.targetSlot + " and reboot into xnuloader / iOS 26?")
                .setNegativeButton(R.string.confirm_no, null)
                .setPositiveButton(R.string.confirm_yes, (d, which) -> worker.execute(() -> {
                    String err = new String(runSuBytes(plan.shellCommand, true), StandardCharsets.UTF_8);
                    if (!err.trim().isEmpty()) {
                        runOnUiThread(() -> statusView.setText("Slot switch command returned:\n" + err));
                    }
                }))
                .show();
    }

    private static byte[] runSuBytes(String cmd) {
        return runSuBytes(cmd, false);
    }

    private static byte[] runSuBytes(String cmd, boolean mergeStderr) {
        try {
            ProcessBuilder pb = new ProcessBuilder("su", "-c", cmd);
            pb.redirectErrorStream(mergeStderr);
            Process p = pb.start();
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            try (InputStream in = p.getInputStream()) {
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) > 0) {
                    baos.write(buf, 0, n);
                    if (baos.size() >= 65536) {
                        break;
                    }
                }
            }
            int rc = p.waitFor();
            if (mergeStderr && rc != 0 && baos.size() == 0) {
                return ("exit code " + rc).getBytes(StandardCharsets.UTF_8);
            }
            return baos.toByteArray();
        } catch (Exception e) {
            return mergeStderr ? e.toString().getBytes(StandardCharsets.UTF_8) : new byte[0];
        }
    }

    private static String runSuText(String cmd) {
        return new String(runSuBytes(cmd), StandardCharsets.UTF_8);
    }
}
