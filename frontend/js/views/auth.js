// Sign in / register.
import { register, signIn, signInMfa } from "../api.js";
import { clear, formError, h, icon } from "../dom.js";
import { NOTICE_VERSION } from "./privacy.js";

export async function render(ctx, params) {
  const isRegister = params.mode === "register";
  const next = params.query.get("next");
  const target = next && next.startsWith("#/") ? next : "#/vault";

  const errorSlot = h("div");
  const email = h("input", { class: "input", type: "email", name: "email", autocomplete: "email", required: true, maxlength: "254" });
  const password = h("input", {
    class: "input", type: "password", name: "password", required: true, maxlength: "128",
    autocomplete: isRegister ? "new-password" : "current-password", minlength: isRegister ? "12" : null,
    "aria-describedby": isRegister ? "pw-hint" : null,
  });
  const name = isRegister ? h("input", { class: "input", type: "text", name: "display_name", required: true, maxlength: "60", autocomplete: "nickname" }) : null;
  // Explicit consent: both boxes start unticked and the server refuses registration without them.
  const accept = isRegister ? h("input", { type: "checkbox", name: "accept_notice", required: true }) : null;
  const adult = isRegister ? h("input", { type: "checkbox", name: "adult", required: true }) : null;
  const submit = h("button", { class: "btn btn-brass btn-block", type: "submit" }, icon(isRegister ? "plus" : "vault", "i i-sm"), isRegister ? "Create my vault" : "Open my vault");

  const form = h("form", { novalidate: false },
    errorSlot,
    name ? h("label", { class: "field" }, h("span", { text: "Display name" }), name, h("small", { class: "hint", text: "Shown to people you share with. Your email never is." })) : null,
    h("label", { class: "field" }, h("span", { text: "Email" }), email),
    h("label", { class: "field" }, h("span", { text: "Password" }), password,
      isRegister ? h("small", { id: "pw-hint", class: "hint", text: "12 or more characters. Passwords found in known breaches are refused." }) : null),
    isRegister ? h("label", { class: "check" }, accept, h("span", {}, "I have read the ",
      h("a", { href: "#/privacy", target: "_blank", rel: "noopener", text: "privacy notice" }), " and agree to GeoVault handling my information as it describes.")) : null,
    isRegister ? h("label", { class: "check" }, adult, h("span", { text: "I am 18 or older." })) : null,
    submit);

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clear(errorSlot);
    submit.disabled = true;
    try {
      if (isRegister) await register(email.value.trim(), password.value, name.value.trim(), NOTICE_VERSION);
      const result = await signIn(email.value.trim(), password.value);
      if (result.mfaTicket) { showCodeStep(result.mfaTicket); return; }
      ctx.navigate(target);
    } catch (err) {
      // Login failures are deliberately generic: the server never says whether the email exists.
      clear(errorSlot, formError(err.message));
      submit.disabled = false;
      password.select();
    }
  });

  // Second step for accounts with MFA: a 6-digit code from the authenticator, or a recovery code.
  function showCodeStep(ticket) {
    const codeError = h("div");
    const code = h("input", {
      class: "input mono", name: "code", required: true, maxlength: "20", autocomplete: "one-time-code",
      inputmode: "numeric", "aria-describedby": "code-hint",
    });
    const verify = h("button", { class: "btn btn-brass btn-block", type: "submit" }, icon("lock", "i i-sm"), "Verify and open");
    const step = h("form", {}, codeError,
      h("label", { class: "field" }, h("span", { text: "Authentication code" }), code,
        h("small", { id: "code-hint", class: "hint", text: "The 6-digit code from your authenticator app, or one of your recovery codes." })),
      verify);
    step.addEventListener("submit", async (e) => {
      e.preventDefault();
      clear(codeError);
      verify.disabled = true;
      try {
        await signInMfa(ticket, code.value.trim());
        ctx.navigate(target);
      } catch (err) {
        clear(codeError, formError(err.message));
        verify.disabled = false;
        code.select();
      }
    });
    clear(ctx.body,
      h("div", { class: "auth-intro" },
        h("h1", { class: "view-title", text: "Two-step sign-in" }),
        h("p", { text: "Your password was right. Enter the code from your authenticator to finish signing in." })),
      step);
    code.focus();
  }

  clear(ctx.body,
    h("div", { class: "auth-intro" },
      h("h1", { class: "view-title", text: isRegister ? "Create your vault" : "Open your vault" }),
      h("p", { text: isRegister
        ? "Keep your own places (home, work, a favourite stall) with exact coordinates only you can see."
        : "Sign in to see your boxes, keys and notes." })),
    form,
    h("p", { class: "switch-line" }, isRegister ? "Already have a vault? " : "New here? ",
      h("a", { href: isRegister ? "#/signin" : "#/register", text: isRegister ? "Sign in" : "Create a vault" }),
      " · ", h("a", { href: "#/privacy", text: "Privacy notice" })),
    h("ul", { class: "promise", "aria-label": "How your places are protected" },
      h("li", {}, icon("lock"), h("span", { text: "Exact coordinates are shown only to you. Anyone else gets the same answer as for a box that does not exist." })),
      h("li", {}, icon("cell"), h("span", { text: "When you share, the server snaps the location to a 100 m, 500 m or 1 km grid cell." })),
      h("li", {}, icon("photo"), h("span", { text: "Photos are rebuilt from pixels on upload, so GPS and camera metadata are gone." }))));
  (name || email).focus();
}
