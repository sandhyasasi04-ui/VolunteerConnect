(function () {
  const wrap = document.getElementById("toasts");
  function dismiss(el) {
    el.classList.add("leave");
    setTimeout(() => el.remove(), 400);
  }
  function toast(text, kind) {
    if (!wrap) return;
    const el = document.createElement("div");
    el.className = "toast " + (kind || "info");
    el.textContent = text;
    wrap.appendChild(el);
    setTimeout(() => dismiss(el), 5000);
  }
  document.querySelectorAll(".toast").forEach((el) => setTimeout(() => dismiss(el), 5000));
  window.VC = { toast };
})();
