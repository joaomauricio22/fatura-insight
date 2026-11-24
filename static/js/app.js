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

document.addEventListener("DOMContentLoaded", function () {
  const links = Array.from(document.querySelectorAll(".bar-link[data-tooltip]"));
  if (!links.length) return;

  const tooltip = document.createElement("div");
  tooltip.className = "bar-tooltip";
  tooltip.id = "bar-tooltip";
  tooltip.setAttribute("role", "tooltip");
  tooltip.setAttribute("aria-hidden", "true");
  document.body.appendChild(tooltip);

  let activeLink = null;
  let hideTimer = null;

  function clearHideTimer() {
    if (hideTimer !== null) {
      window.clearTimeout(hideTimer);
      hideTimer = null;
    }
  }

  function hide() {
    clearHideTimer();
    tooltip.classList.remove("is-visible");
    tooltip.setAttribute("aria-hidden", "true");
    if (activeLink) {
      activeLink.removeAttribute("aria-describedby");
      activeLink = null;
    }
  }

  function scheduleHide() {
    if (activeLink === document.activeElement) return;
    clearHideTimer();
    hideTimer = window.setTimeout(hide, 120);
  }

  function show(link) {
    clearHideTimer();
    if (activeLink && activeLink !== link) {
      activeLink.removeAttribute("aria-describedby");
    }
    activeLink = link;
    link.setAttribute("aria-describedby", tooltip.id);
    tooltip.textContent = link.dataset.tooltip;
    tooltip.classList.add("is-visible");
    tooltip.setAttribute("aria-hidden", "false");

    const rect = link.getBoundingClientRect();
    const width = tooltip.offsetWidth;
    const height = tooltip.offsetHeight;
    const left = Math.max(
      8,
      Math.min(rect.left + rect.width / 2 - width / 2, window.innerWidth - width - 8)
    );
    const above = rect.top > height + 12;
    const top = Math.max(
      8,
      Math.min(
        above ? rect.top - height - 8 : rect.bottom + 8,
        window.innerHeight - height - 8
      )
    );
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }

  links.forEach(function (link) {
    link.addEventListener("mouseenter", function () {
      show(link);
    });
    link.addEventListener("mouseleave", scheduleHide);
    link.addEventListener("focus", function () {
      show(link);
    });
    link.addEventListener("blur", hide);
    link.addEventListener("click", hide);
  });

  tooltip.addEventListener("mouseenter", clearHideTimer);
  tooltip.addEventListener("mouseleave", scheduleHide);
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") hide();
  });
  window.addEventListener("scroll", hide, { passive: true, capture: true });
  window.addEventListener("resize", hide);
});
