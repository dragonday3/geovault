// Account: profile, two-step sign-in (MFA), data export, sign out, account deletion.
import { api, forgetSession, loadUser, session } from "../api.js";
import { clear, confirmDialog, copyText, fmt, formError, h, icon, plate, toast } from "../dom.js";

export async function render(ctx) {
  const user = await api("/api/users/me");
  const errorSlot = h("div");
  const name = h("input", { class: "input", maxlength: "60", required: true, value: user.display_name, autocomplete: "nickname" });
  const save = h("button", { class: "btn btn-ghost", type: "submit" }, "Save name");
  const profile = h("form", {}, errorSlot,
    h("label", { class: "field" }, h("span", { text: "Display name" }), name,
      h("small", { class: "hint", text: "The only identity people you share with ever see." })),
    save);
  profile.addEventListener("submit", async (e) => {
    e.preventDefault();
    clear(errorSlot);
    save.disabled = true;
    try {
      await api("/api/users/me", { method: "PATCH", body: { display_name: name.value } });
      await loadUser();
      toast("Display name saved.");
    } catch (err) { clear(errorSlot, formError(err.message)); }
    save.disabled = false;
  });

  async function exportData() {
    try {
      const res = await api("/api/users/me/export", { raw: true });
      const url = URL.createObjectURL(await res.blob());
      const a = h("a", { href: "#", download: "geovault-export.json" });
      a.href = url; // object URL from our own fetch (h() only accepts http(s)/same-origin)
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast("Export downloaded: everything GeoVault holds about you.");
    } catch (err) { toast(err.message, "error"); }
  }

  async function deleteAccount() {
    const password = h("input", { class: "input", type: "password", autocomplete: "current-password", "aria-label": "Your password" });
    const ok = await confirmDialog({
      title: "Delete your account?",
      text: "Every box, note, photo and key is erased. Security records stay, de-identified. This cannot be undone.",
      confirmLabel: "Delete my account",
      danger: true,
      body: h("label", { class: "field" }, h("span", { text: "Confirm with your password" }), password),
    });
    if (!ok) return;
    try {
      await api("/api/users/me", { method: "DELETE", body: { password: password.value } });
      forgetSession();
      toast("Your account and everything in it has been deleted.");
      ctx.navigate("#/hall");
    } catch (err) { toast(err.message, "error"); }
  }

  // ---- two-step sign-in (TOTP) -----------------------------------------------------------
  const mfaHost = h("div");
  const mfaStatus = await api("/api/users/me/mfa");

  function askPassword(title, text, confirmLabel, extra = null) {
    const pw = h("input", { class: "input", type: "password", autocomplete: "current-password", "aria-label": "Your password" });
    return confirmDialog({
      title, text, confirmLabel,
      body: h("div", {}, h("label", { class: "field" }, h("span", { text: "Your password" }), pw), extra),
    }).then((ok) => (ok ? pw.value : null));
  }

  async function startMfa() {
    const password = await askPassword("Turn on two-step sign-in", "Confirm it is you before linking an authenticator app.", "Continue");
    if (password === null) return;
    let setup;
    try {
      setup = await api("/api/users/me/mfa/setup", { method: "POST", body: { password } });
    } catch (err) { toast(err.message, "error"); return; }
    const grouped = setup.secret.match(/.{1,4}/g).join(" ");
    const codeError = h("div");
    const code = h("input", { class: "input mono", inputmode: "numeric", maxlength: "6", autocomplete: "one-time-code", required: true, "aria-label": "6-digit code" });
    const confirm = h("button", { class: "btn btn-brass", type: "submit" }, "Turn on");
    const form = h("form", {}, codeError,
      h("ol", { class: "notice-list" },
        h("li", {}, "In an authenticator app (for example Google Authenticator, Microsoft Authenticator, 1Password or Aegis), add an account by entering this setup key:",
          h("div", { class: "secret-key mono" }, h("span", { text: grouped }), " ",
          h("button", { class: "btn btn-quiet btn-sm", type: "button", onClick: () => { copyText(setup.secret); toast("Setup key copied."); } }, "Copy key"),
          h("button", { class: "btn btn-quiet btn-sm", type: "button", onClick: () => { copyText(setup.otpauth_uri); toast("otpauth link copied."); } }, "Copy otpauth link"))),
        h("li", {}, "Enter the 6-digit code the app shows:")),
      h("label", { class: "field" }, h("span", { text: "Code" }), code), confirm);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      clear(codeError);
      confirm.disabled = true;
      try {
        const res = await api("/api/users/me/mfa/enable", { method: "POST", body: { code: code.value.trim() } });
        showRecovery(res.recovery_codes);
      } catch (err) { clear(codeError, formError(err.message)); confirm.disabled = false; }
    });
    clear(mfaHost, form);
    code.focus();
  }

  function showRecovery(codes) {
    clear(mfaHost,
      h("p", { text: "Two-step sign-in is on. Save these recovery codes now: each works once if you lose your phone. They will not be shown again." }),
      h("ul", { class: "recovery-list mono", "aria-label": "Recovery codes" }, codes.map((c) => h("li", { text: c }))),
      h("div", { class: "actions" },
        h("button", { class: "btn btn-ghost", type: "button", onClick: () => { copyText(codes.join("\n")); toast("Recovery codes copied."); } }, "Copy codes"),
        h("button", { class: "btn btn-brass", type: "button", onClick: () => { forgetSession(); ctx.navigate("#/signin?next=%23%2Faccount"); } },
          "I have saved them: sign in again")));
    toast("Every session was signed out. Sign in again with your code.");
  }

  async function stopMfa() {
    const code = h("input", { class: "input mono", maxlength: "20", autocomplete: "one-time-code", "aria-label": "Authenticator or recovery code" });
    const password = await askPassword("Turn off two-step sign-in?",
      session.isAdmin ? "Administrators cannot use the Register without it." : "Your account will be protected by the password alone.",
      "Turn off", h("label", { class: "field" }, h("span", { text: "Current code or a recovery code" }), code));
    if (password === null) return;
    try {
      await api("/api/users/me/mfa", { method: "DELETE", body: { password, code: code.value.trim() } });
      await loadUser();
      toast("Two-step sign-in is off.");
      ctx.navigate("#/account");
    } catch (err) { toast(err.message, "error"); }
  }

  clear(mfaHost, mfaStatus.enabled
    ? h("div", {},
      h("p", {}, plate("On", "plate-solid"), " ", `${mfaStatus.recovery_codes_remaining} recovery codes left.`),
      h("div", { class: "actions" }, h("button", { class: "btn btn-ghost", type: "button", onClick: stopMfa }, "Turn off")))
    : h("div", {},
      session.isAdmin ? h("p", { class: "form-error", role: "status", text: "Administrators must turn this on to use the Register." }) : null,
      h("p", { class: "muted", text: "After your password, ask for a code from an authenticator app whenever you sign in. A stolen password alone is then not enough." }),
      h("div", { class: "actions" }, h("button", { class: "btn btn-brass", type: "button", onClick: startMfa }, icon("lock", "i i-sm"), "Turn on two-step sign-in"))));

  clear(ctx.body,
    h("div", { class: "view-head" }, h("div", {},
      h("h1", { class: "view-title", text: "Account" }),
      h("p", { class: "view-sub", text: `${user.email} · since ${fmt.date(user.created_at)}` })),
      plate(session.isAdmin ? "Administrator" : "Box holder", session.isAdmin ? "plate-solid" : "")),
    profile,
    h("h2", { class: "section-title", text: "Two-step sign-in" }),
    mfaHost,
    h("h2", { class: "section-title", text: "Your data" }),
    h("p", { class: "muted", text: "Download a JSON file with your profile, every box (with exact coordinates and notes), your keys, photo records, sessions and your own activity." }),
    h("div", { class: "actions" }, h("button", { class: "btn btn-ghost", type: "button", onClick: exportData }, icon("download", "i i-sm"), "Export my data")),
    h("div", { class: "danger-zone" },
      h("p", { class: "fine", text: "Deleting asks for your password, so a stolen session alone cannot erase your account." }),
      h("div", { class: "actions" }, h("button", { class: "btn btn-danger", type: "button", onClick: deleteAccount }, icon("trash", "i i-sm"), "Delete my account"))));
}
