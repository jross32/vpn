// VPN App — client-side helpers

/**
 * Dismiss flash alerts after 5 seconds.
 */
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".alert").forEach(el => {
    setTimeout(() => {
      el.style.transition = "opacity .5s";
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 500);
    }, 5000);
  });

  // Pre-fill interface name from location selection on add_peer page
  const locSelect = document.getElementById("location_id");
  const ifaceInput = document.getElementById("interface");
  if (locSelect && ifaceInput) {
    locSelect.addEventListener("change", () => {
      const val = locSelect.value;
      if (val && !ifaceInput.value) {
        // Derive a sane interface name: e.g. us-nyc → wg-us-nyc
        ifaceInput.value = "wg-" + val;
      }
    });
    // Fire once on load if pre-selected
    if (locSelect.value && !ifaceInput.value) {
      ifaceInput.value = "wg-" + locSelect.value;
    }
  }
});
