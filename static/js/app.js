document.addEventListener("change", function (event) {
  if (!event.target.matches("select")) return;
  const form = event.target.closest("form.auto-submit");
  if (form) form.requestSubmit();
});

document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll("[data-color-picker]").forEach(function (picker) {
    const form = picker.closest("form");
    if (!form) return;

    const hex = form.querySelector('input[name="cor"]');
    const native = picker.querySelector("[data-color-native]");
    const dot = picker.querySelector("[data-color-dot]");
    const name = picker.querySelector("[data-color-name]");
    const nameInput = form.querySelector('input[name="nome"]');
    const swatches = Array.from(picker.querySelectorAll("[data-color]"));
    const defaultLabel = picker.dataset.defaultLabel || "Novo item";

    let lastValid = "#475569";

    function normalize(value) {
      const texto = String(value || "").trim();
      const comHash = texto.startsWith("#") ? texto : `#${texto}`;
      return /^#[0-9a-fA-F]{6}$/.test(comHash) ? comHash.toLowerCase() : null;
    }

    function updateName() {
      if (!name || !nameInput) return;
      name.textContent = nameInput.value.trim() || defaultLabel;
    }

    function apply(value, updateHex) {
      const cor = normalize(value);
      if (!cor) {
        swatches.forEach(function (swatch) {
          swatch.classList.remove("is-selected");
          swatch.setAttribute("aria-pressed", "false");
        });
        return;
      }

      lastValid = cor;
      if (updateHex && hex) hex.value = cor;
      if (native) native.value = cor;
      if (dot) dot.style.background = cor;

      swatches.forEach(function (swatch) {
        const selecionado = swatch.dataset.color.toLowerCase() === cor;
        swatch.classList.toggle("is-selected", selecionado);
        swatch.setAttribute("aria-pressed", String(selecionado));
      });
    }

    swatches.forEach(function (swatch) {
      swatch.addEventListener("click", function () {
        apply(swatch.dataset.color, true);
        if (hex) hex.focus();
      });
    });

    if (native) {
      native.addEventListener("input", function () {
        apply(native.value, true);
      });
    }

    if (hex) {
      hex.addEventListener("input", function () {
        apply(hex.value, false);
      });
      hex.addEventListener("blur", function () {
        const cor = normalize(hex.value);
        apply(cor || lastValid, true);
      });
    }

    if (nameInput) {
      nameInput.addEventListener("input", updateName);
    }

    updateName();
    apply(hex ? hex.value : lastValid, true);
  });
});
