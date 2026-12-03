/**
 * SISTER-PTK Global Shell Controller (Sidebar, Logout, Unread Badge, UAT Guide Modal, PWA SW)
 */
document.addEventListener("DOMContentLoaded", () => {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  const menuBtn = document.getElementById("mobile-menu-btn");
  const sidebar = document.getElementById("sidebar");
  if (menuBtn && sidebar) {
    menuBtn.addEventListener("click", () => sidebar.classList.toggle("open"));
  }

  const logoutBtn = document.getElementById("btn-logout");
  if (logoutBtn) {
    logoutBtn.addEventListener("click", async () => {
      await PTK.api("/api/auth/logout", { method: "POST" });
      window.location.href = "/login";
    });
  }

  const uatBtn = document.getElementById("btn-open-uat");
  const uatModal = document.getElementById("uat-modal");
  if (uatBtn && uatModal) {
    uatBtn.addEventListener("click", () => uatModal.classList.add("open"));
    uatModal.querySelectorAll("[data-close-modal]").forEach((el) => {
      el.addEventListener("click", () => uatModal.classList.remove("open"));
    });
  }

  // Load unread ROP/Approval notification badge
  const badge = document.getElementById("nav-alert-badge");
  if (badge) {
    PTK.api("/api/alerts/notifications/unread-count")
      .then((res) => {
        if (res.unread > 0) {
          badge.textContent = res.unread;
          badge.style.display = "inline-block";
        }
      })
      .catch(() => {});
  }
});
