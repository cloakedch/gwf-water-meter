# Development and existing installations

Use an isolated Home Assistant configuration for development and install tagged releases in your household system. Marketplace installs into the same `custom_components/gwf_meter` folder as a manual installation. An update replaces the contents of that folder. Keep working changes in a Git checkout.

## Switch an existing manual installation

1. Back up Home Assistant, the custom component folder, the reader YAML and the SQLite archive. Record the existing entry and pulse-source entity.
2. Keep the configured integration entry. Add this repository in Marketplace and install the release. If installation reports a conflicting managed repository, resolve which repository owns the domain before proceeding.
3. Restart if prompted. Check the pulse source, last manual reading, tariff and the two Energy statistics. Version 1.3.0 migrates the archive and registry entries in place.
4. The reader firmware has its own update procedure below.

For a development instance, copy or symlink the integration directory into the test configuration. Use synthetic data or a separate archive. Run the model suite with `python -m unittest discover -s tests -v`. With Home Assistant Core 2026.12.0 and its runtime dependencies installed, run `python tests/ha_core_smoke.py` for setup, historical statistics, UI actions and a cold restart. The smoke test creates its own temporary configuration.

### Update an existing reader

Record its raw counter and pulse-source entity. Keep the board, network configuration, API encryption, OTA settings and calibrated thresholds. Replace the old reader logic and raw sensor with the complete tagged package. Do not load a second copy of its sensor or pulse counter.

```yaml
packages:
  reader:
    url: https://github.com/cloakedch/gwf-water-meter
    ref: v1.4.0
    files: [esphome/packages/reader.yaml]
```

The default node name is `water-meter-reader` and its friendly name is `Water Meter Reader`. If renaming an existing node, use its current address for the first OTA installation. The package restores the old reader's flash checkpoint before polling the magnetic sensor. Verify the raw counter after reboot. The integration follows renames of the same registry entry. If a replacement reader creates a different pulse-source entity, use **Reconfigure** on the existing GWF Water Meter entry and select **Water pulse data**. Check the raw sensor's history and update any local dashboard or automation references to renamed reader entities.

## Releases

Use a lowercase `v` prefix for every Git tag and GitHub release title (for example, `v1.2.1`). The integration manifest contains the matching numeric version (`1.2.1`). Run the model suite, Home Assistant smoke test, Hassfest and HACS validation. Wait for the model suite, cold-upgrade smoke test, firmware compilation, Hassfest and HACS checks on the release commit to pass before publishing its tag and release. The Marketplace installs only the integration directory; the CAD, instructions and ESPHome source stay in GitHub. See the [official publishing guide](https://contributors.home-assistant.io/marketplace/guides/integrations/).
