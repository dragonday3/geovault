-- Default share precision 100 m -> 500 m (P3-5 re-identification experiment).
-- In the synthetic study, a home shared at 100 m was re-identified against the whole city
-- population 80-97 % of the time, at 500 m 20-44 %, while a 1 km "nearby" search still
-- overlapped 80 % with the exact one. The UI already defaulted to 500 m; this makes API
-- clients that omit the field get the same safer default. Existing rows are unchanged:
-- their owners chose their precision.
ALTER TABLE favourites ALTER COLUMN share_precision_m SET DEFAULT 500;
