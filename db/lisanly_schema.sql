-- Lisanly database schema (Turso / libSQL). Data is NOT kept in this repo.
CREATE TABLE IF NOT EXISTS words (
  word TEXT PRIMARY KEY,           -- one Lisan al-Dawat word, no harakat
  freq INTEGER NOT NULL DEFAULT 0  -- how often it appears in the source texts (ranks suggestions)
);
CREATE TABLE IF NOT EXISTS house_style (
  old_form TEXT PRIMARY KEY,       -- older spelling to flag
  new_form TEXT NOT NULL           -- spelling used by the newest books (1447-1448H)
);
CREATE TABLE IF NOT EXISTS english (
  en TEXT NOT NULL,                -- English word or phrase, lower case ("air conditioner")
  lisan TEXT NOT NULL,             -- how to write it in Lisan al-Dawat letters
  rank INTEGER NOT NULL DEFAULT 1, -- 1 = first suggestion
  PRIMARY KEY (en, lisan)
);
CREATE TABLE IF NOT EXISTS arabic (
  word TEXT PRIMARY KEY,           -- Arabic word from Lisan al-Arab / al-Qamus (OpenITI text), no harakat
  near TEXT NOT NULL DEFAULT ''    -- common Lisan words one letter away, comma separated: shown as a "did you mean" hint
);
CREATE TABLE IF NOT EXISTS rozat (
  id INTEGER PRIMARY KEY,
  book INTEGER NOT NULL,           -- Raudat e Hadiyah 1, 2 or 3
  num TEXT NOT NULL,               -- number of the kalam in that book
  said_by TEXT NOT NULL,           -- who said it
  arabic TEXT NOT NULL,            -- the kalam, as written in the book
  ld TEXT NOT NULL,                -- meaning in Lisan al-Dawat
  en TEXT NOT NULL                 -- meaning in English
);
-- Al-Bayan (Shabbir's database): only these three tables are used by Lisanly
CREATE TABLE IF NOT EXISTS hadith (id INTEGER PRIMARY KEY, stated_by TEXT, arabic_text TEXT, ld_translation TEXT, english_translation TEXT, sanad TEXT);
CREATE TABLE IF NOT EXISTS nasihat (sr_no INTEGER PRIMARY KEY, band_seq INTEGER, band_text TEXT, matla_text TEXT, author TEXT, topics TEXT);   -- Lisan poems, one band per row
CREATE TABLE IF NOT EXISTS qasaid (sr_no INTEGER PRIMARY KEY, band_seq INTEGER, band_text TEXT, matla_text TEXT, author TEXT, mamduh TEXT);   -- Arabic poems, one bayt per row
