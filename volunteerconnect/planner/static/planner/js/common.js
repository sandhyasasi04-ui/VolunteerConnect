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
/* VolunteerConnect login enhancements */

(function () {

  const login = document.querySelector(".vc-login");
  if (!login) return;

  // Dark and light theme

  const themeButton = document.getElementById("vc-theme");

  function applyTheme(theme) {
    const light = theme === "light";

    document.body.classList.toggle("vc-light", light);

    if (themeButton) {
      themeButton.textContent = light
        ? "☾ Dark mode"
        : "☀ Light mode";
    }
  }

  let savedTheme = "dark";

  try {
    savedTheme = localStorage.getItem("vc-theme") || "dark";
  } catch (error) {}

  applyTheme(savedTheme);

  if (themeButton) {
    themeButton.addEventListener("click", function () {

      const theme = document.body.classList.contains("vc-light")
        ? "dark"
        : "light";

      applyTheme(theme);

      try {
        localStorage.setItem("vc-theme", theme);
      } catch (error) {}

    });
  }

  // Show and hide password

  const password = login.querySelector('input[name="password"]');
  const toggle = document.getElementById("vc-password-toggle");

  if (password && toggle) {
    toggle.addEventListener("click", function () {

      const visible = password.type === "password";

      password.type = visible ? "text" : "password";
      toggle.textContent = visible ? "Hide" : "Show";
      toggle.setAttribute("aria-pressed", String(visible));

    });
  }

  // Automatic feature carousel

  const slides = login.querySelectorAll(".vc-slide");
  const dots = login.querySelectorAll(".vc-dot");

  let current = 0;

  function showSlide(index) {

    current = index;

    slides.forEach(function (slide, i) {
      slide.hidden = i !== index;
      slide.classList.toggle("active", i === index);
    });

    dots.forEach(function (dot, i) {
      dot.classList.toggle("active", i === index);
      dot.setAttribute("aria-pressed", String(i === index));
    });

  }

  dots.forEach(function (dot, i) {
    dot.addEventListener("click", function () {
      showSlide(i);
    });
  });

  if (slides.length > 0) {
    showSlide(0);

    if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setInterval(function () {
        if (!document.hidden && !login.querySelector(".vc-showcase:hover") &&
            !login.querySelector(".vc-showcase:focus-within")) {
          showSlide((current + 1) % slides.length);
        }
      }, 5000);
    }
  }

})();
/* VolunteerConnect dashboard theme */

(function () {
  const button = document.getElementById("vc-dash-theme");

  if (!button) return;

  function applyTheme(theme) {
    const light = theme === "light";

    document.body.classList.toggle("vc-light", light);

    button.textContent = light
      ? "☾ Dark mode"
      : "☀ Light mode";
  }

  let theme = "dark";

  try {
    theme = localStorage.getItem("vc-theme") || "dark";
  } catch (error) {}

  applyTheme(theme);

  button.addEventListener("click", function () {
    theme = document.body.classList.contains("vc-light")
      ? "dark"
      : "light";

    applyTheme(theme);

    try {
      localStorage.setItem("vc-theme", theme);
    } catch (error) {}
  });
})();
