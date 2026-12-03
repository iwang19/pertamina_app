document.addEventListener("DOMContentLoaded", () => {
  PTK.initTabs();

  document.querySelectorAll("[data-demo-email]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById("login-email").value = btn.dataset.demoEmail;
      document.getElementById("login-password").value = "Pertamina2026!";
      PTK.toast(`Akun demo ${btn.querySelector("strong").textContent} siap masuk.`);
    });
  });

  document.getElementById("form-login").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await PTK.api("/api/auth/login", {
        method: "POST",
        body: {
          email: document.getElementById("login-email").value,
          password: document.getElementById("login-password").value,
        },
      });
      window.location.href = "/";
    } catch (err) {
      PTK.toast(err.message, "error");
    }
  });

  document.getElementById("form-reset-req").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const email = document.getElementById("reset-email").value;
      const res = await PTK.api("/api/auth/reset-password/request", {
        method: "POST",
        body: { email },
      });
      const hint = document.getElementById("reset-token-hint");
      hint.style.display = "block";
      hint.innerHTML = `Token reset terkirim ke <b>${PTK.esc(email)}</b>. Token demo: <span class="mono"><b>${PTK.esc(res.demo_reset_token)}</b></span>`;
      document.getElementById("reset-token").value = res.demo_reset_token;
      PTK.toast("Token reset kata sandi berhasil dibuat.");
    } catch (err) {
      PTK.toast(err.message, "error");
    }
  });

  document.getElementById("form-reset-confirm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await PTK.api("/api/auth/reset-password/confirm", {
        method: "POST",
        body: {
          email: document.getElementById("reset-email").value,
          reset_token: document.getElementById("reset-token").value,
          new_password: document.getElementById("reset-new-pw").value,
        },
      });
      PTK.toast("Kata sandi berhasil direset. Silakan masuk.");
    } catch (err) {
      PTK.toast(err.message, "error");
    }
  });

  document.getElementById("form-activate").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await PTK.api("/api/auth/activate", {
        method: "POST",
        body: {
          email: document.getElementById("act-email").value,
          activation_token: document.getElementById("act-token").value,
        },
      });
      PTK.toast(res.message);
    } catch (err) {
      PTK.toast(err.message, "error");
    }
  });
});
