# Development and existing installations

Use an isolated Home Assistant configuration for development and install tagged releases in your household system. Marketplace installs into the same `custom_components/gwf_meter` folder as a manual installation. An update replaces the contents of that folder. Keep working changes in a Git checkout.

## Switch an existing manual installation

1. Back up Home Assistant, the custom component folder, the reader YAML and the SQLite archive. Record the existing entry and pulse-source entity.
2. Keep the configured integration entry. Add this repository in Marketplace and install the release. If installation reports a conflicting managed repository, resolve which repository owns the domain before proceeding.
3. Restart if prompted. Check the pulse source, last manual reading, tariff and the two Energy statistics. The archive path, domain, entry and unique IDs from the 1.2.0 prototype are retained. An existing entity can keep its old registry ID even though the displayed name is now English.
4. A release of the Home Assistant integration does not update the Feather. An existing 1.2.0 reader can continue using the original firmware. For a new build, flash the English example. If you later replace a working ESPHome configuration, preserve device name, keys, pulse storage and source entity mapping.

For a development instance, copy or symlink the integration directory into the test configuration. Use synthetic data or a separate archive. Run the model suite with `python -m unittest discover -s tests -v`. With Home Assistant Core 2026.12.0 and its runtime dependencies installed, run `python tests/ha_core_smoke.py` for setup, historical statistics, UI actions and a cold restart. The smoke test creates its own temporary configuration.

### Update the raw sensor on an existing reader

For a reader that already counts pulses in `id(wasserimpulse)`, record the current raw water entity ID. Replace its `total_increasing` template sensor block with the following package at the top level of the node YAML. If the file already has a `packages` section, add the entry there. This installs the released sensor definition alongside the reader's own network settings, thresholds and pulse counter.

```yaml
packages:
  raw_consumption:
    url: https://github.com/cloakedch/gwf-water-meter
    ref: v1.2.3
    files: [esphome/packages/raw-consumption.yaml]
```

Validate and install the firmware in ESPHome Device Builder. If Home Assistant discovers the renamed sensor under a new entity ID, assign it the previous raw entity ID once ESPHome has released it. Verify that the sensor reports m³ and that its earlier history is visible.

## Releases

Use a lowercase `v` prefix for every Git tag and GitHub release title (for example, `v1.2.1`). The integration manifest contains the matching numeric version (`1.2.1`). Run the model suite, Home Assistant smoke test, Hassfest and HACS validation. Publish a full release from the tested commit. The Marketplace installs only the integration directory; the CAD, instructions and ESPHome source stay in GitHub. See the [official publishing guide](https://contributors.home-assistant.io/marketplace/guides/integrations/).
