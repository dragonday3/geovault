-- Consent record (DPDP Act s.6, Rules r.3; APP 5): which privacy-notice version the user
-- accepted and when, plus the 18+ declaration (DPDP s.9: under-18s need verifiable parental
-- consent, so the service is for adults only). NULL for accounts created before this record
-- existed: they are asked again on next sign-in.
ALTER TABLE users
    ADD COLUMN notice_version     text CHECK (notice_version ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
    ADD COLUMN consented_at       timestamptz,
    ADD COLUMN adult_confirmed_at timestamptz,
    ADD CONSTRAINT users_consent_complete
        CHECK ((notice_version IS NULL) = (consented_at IS NULL)
               AND (consented_at IS NULL) = (adult_confirmed_at IS NULL));
