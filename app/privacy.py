"""The privacy notice version users consent to.

The notice text itself is the #/privacy view (frontend/js/views/privacy.js), which must state
this same version; a test keeps the two in step. Changing the notice means changing this date:
every account is then asked to read and accept the new version on next sign-in.
"""

NOTICE_VERSION = "2026-11-29"
