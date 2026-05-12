ALTER TABLE users
    ADD COLUMN profile_bio VARCHAR(2000) NOT NULL DEFAULT '',
    ADD COLUMN avatar_url VARCHAR(1000) NOT NULL DEFAULT '',
    ADD COLUMN theme VARCHAR(16) NOT NULL DEFAULT 'light';

ALTER TABLE users
    ADD CONSTRAINT chk_users_theme CHECK (theme IN ('light', 'dark'));
