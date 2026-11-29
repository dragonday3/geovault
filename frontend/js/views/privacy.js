// The privacy notice (APP 1 and 5; DPDP Act s.5, Rules r.3) and the consent step.
//   #/privacy  - read the notice (anyone)
//   #/consent  - signed-in users who accepted an older notice (or none) must accept this one
// The version below is what users consent to; a test keeps it equal to app/privacy.py.
import { acceptNotice, api, session, signOut } from "../api.js";
import { clear, formError, h, icon, toast } from "../dom.js";

export const NOTICE_VERSION = "2026-11-29";

const RETENTION = [
  ["Your places, notes and photos", "Until you delete them or your account. Deletion is immediate, photo files included."],
  ["Your email and display name", "Until you delete your account. They are then replaced with anonymous values at once."],
  ["Sign-in sessions", "14 days, then deleted the day after they expire."],
  ["Shares and links", "Until they expire or you revoke them, then deleted 30 days later."],
  ["Security log (what happened, when, from which IP address and browser)", "IP address and browser are removed after 1 year; the record itself after 400 days. Indian law requires security logs to be kept for at least a year."],
];

function section(title, ...body) {
  return h("section", { class: "notice-section" }, h("h2", { class: "section-title", text: title }), ...body);
}

const p = (text) => h("p", { text });
const list = (items) => h("ul", { class: "notice-list" }, items.map((t) => h("li", { text: t })));

function noticeBody(contact) {
  return [
    section("Who we are",
      p("GeoVault is a demonstration app built as a security and privacy portfolio. The person running this GeoVault instance is responsible for your information (the \"data fiduciary\" under India's DPDP Act).")),
    section("What we collect, and why",
      list([
        "Email address and password: to give you an account. The password is stored only as a one-way hash.",
        "Display name: shown to people you share with. Your email never is.",
        "The places you save, with their exact location, label and private note: this is what the app is for.",
        "Photos you attach: GPS and camera details are removed when you upload, by rebuilding the image from its pixels.",
        "The IP address and browser of security-relevant actions (sign-in, sharing, deletion): to detect and investigate misuse.",
      ]),
      p("We do not ask for anything else. There is no advertising, no analytics, no tracking and no selling of data.")),
    section("Who can see what",
      list([
        "Exact locations and notes: only you.",
        "People you share a place with, or anyone with a share link: the place's label (as you wrote it), your display name and a location snapped to a 100 m, 500 m or 1 km grid square, never the exact spot.",
        "Public places you choose to list: other signed-in users, also snapped to the grid.",
        "Administrators: account details and the security log, to run the service.",
      ]),
      p("Labels are shown exactly as you write them, so don't put an address or a person's name in a label you share.")),
    section("Other services your browser talks to",
      list([
        "OpenStreetMap's tile servers send the map images. They receive your IP address and which part of the map you are looking at, under the OpenStreetMap Foundation's privacy policy.",
        "ISRO Bhuvan, only if you choose to open a place there (Indian cities).",
      ])),
    section("Where your information is stored",
      p("On the server running this GeoVault instance. The planned cloud deployment is in Amazon Web Services' Mumbai region (India), including for Melbourne users.")),
    section("How long we keep it",
      h("table", { class: "notice-table" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col", text: "Information" }), h("th", { scope: "col", text: "Kept" }))),
        h("tbody", {}, RETENTION.map(([what, how]) => h("tr", {}, h("th", { scope: "row", text: what }), h("td", { text: how })))))),
    section("Your rights and choices",
      list([
        "See everything we hold: Account → Export my data.",
        "Correct it: edit your display name, labels and notes at any time.",
        "Withdraw consent and erase it: Account → Delete my account. Making a place private stops all sharing of it at once.",
        "Ask a question or complain: use the contact below. If you are not satisfied, you can complain to the Office of the Australian Information Commissioner (Australia) or the Data Protection Board of India.",
      ])),
    section("Adults only",
      p("GeoVault is for people aged 18 or over. Do not create an account if you are under 18.")),
    section("Contact",
      p(contact
        ? `Privacy questions, requests and complaints: ${contact}. We aim to respond within 30 days.`
        : "This GeoVault instance has no privacy contact configured (a local demonstration). The operator sets it with GEOVAULT_PRIVACY_CONTACT.")),
    section("Changes to this notice",
      p(`Version ${NOTICE_VERSION}. If this notice changes, you will be asked to read and accept the new version the next time you sign in.`)),
  ];
}

export async function render(ctx, params) {
  let contact = null;
  try { contact = (await api("/api/privacy-notice", { auth: false })).contact; } catch { /* notice still readable */ }

  const consentMode = params.mode === "consent";
  if (!consentMode) {
    clear(ctx.body,
      h("div", { class: "auth-intro" },
        h("h1", { class: "view-title", text: "Privacy notice" }),
        h("p", { class: "fine", text: `Version ${NOTICE_VERSION}` })),
      ...noticeBody(contact));
    return;
  }

  if (!session.signedIn) { ctx.navigate("#/signin"); return; }
  const next = params.query.get("next");
  const target = next && next.startsWith("#/") && next !== "#/consent" ? next : "#/vault";
  const errorSlot = h("div");
  const accept = h("input", { type: "checkbox", name: "accept_notice", required: true });
  const adult = h("input", { type: "checkbox", name: "adult", required: true });
  const submit = h("button", { class: "btn btn-brass btn-block", type: "submit" }, icon("lock", "i i-sm"), "Accept and continue");
  const form = h("form", {},
    errorSlot,
    h("label", { class: "check" }, accept, h("span", { text: "I have read this privacy notice and agree to GeoVault handling my information as it describes." })),
    h("label", { class: "check" }, adult, h("span", { text: "I am 18 or older." })),
    submit,
    h("button", {
      class: "btn btn-quiet btn-block", type: "button",
      onClick: async () => { await signOut(); toast("Signed out."); ctx.navigate("#/hall"); },
    }, "Not now: sign out"));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clear(errorSlot);
    submit.disabled = true;
    try {
      await acceptNotice(NOTICE_VERSION);
      ctx.navigate(target);
    } catch (err) {
      clear(errorSlot, formError(err.message));
      submit.disabled = false;
    }
  });
  clear(ctx.body,
    h("div", { class: "auth-intro" },
      h("h1", { class: "view-title", text: "Please review our privacy notice" }),
      h("p", { text: "It is new or has changed since you last accepted it. Read it and accept to keep using your vault." })),
    form,
    ...noticeBody(contact));
}
