-- S6 fixture for test_etl.py: hand-maintained values with extra spaces, mixed case and two Unicode forms.

INSERT INTO category_mapping (source_system, raw_code, std_category, valid_from, valid_to, note) VALUES
    ('VIDEO_ANALYTICS', '101', 'EDU', '2024-01-01', NULL, 'legacy numeric code'),
    (' video_analytics', 'ENT', 'ent ', '2024-01-01', NULL, NULL),
    ('VIDEO_ANALYTICS', 'music', 'MUSIC', '2024-01-01', NULL, NULL),
    ('VIDEO_ANALYTICS', 'tech', 'TECH', '2024-01-01', NULL, NULL),
    ('VIDEO_ANALYTICS', 'general', 'GENERAL', '2024-01-01', NULL, NULL),
    ('CRM', 'Entertainment', 'ENT', '2024-01-01', NULL, NULL),
    ('CRM', 'Education', 'EDU', '2024-01-01', NULL, NULL);

INSERT INTO holiday_calendar (date, holiday_name, is_day_off, season_index) VALUES
    ('2026-01-01', 'Tết Dương lịch', true, 1.10),
    ('2026-02-16', 'Tết Nguyên Đán', true, 1.80),
    ('2026-02-17', 'Tết Nguyên Đán', true, 1.80),
    ('2026-02-18', 'Tết Nguyên Đán', true, 1.80),
    ('2026-02-19', 'Tết Nguyên Đán', true, 1.80),
    ('2026-02-20', 'Tết Nguyên Đán', true, 1.80);

-- The first name is decomposed (NFD) on purpose; the CRM writes the composed form.
INSERT INTO province_mapping (raw_name, province_code, province_name) VALUES
    (U&' Ha\0300 No\0323\0302i ', 'hn', 'Hà Nội'),
    ('ha noi', 'HN', 'Hà Nội'),
    ('TP. Hồ Chí Minh', 'HCM', 'TP. Hồ Chí Minh'),
    ('tp hcm', 'HCM', 'TP. Hồ Chí Minh');

INSERT INTO country_mapping (raw_name, country_code, country_name) VALUES
    ('Vietnam', 'VN', 'Việt Nam'),
    ('viet nam', 'VN', 'Việt Nam'),
    ('Việt Nam', 'VN', 'Việt Nam');
