-- S6 fixture for test_warehouse_checks.py.

INSERT INTO category_mapping (source_system, raw_code, std_category, valid_from, valid_to, note) VALUES
    ('VIDEO_ANALYTICS', '101', 'EDU', '2024-01-01', NULL, NULL),
    ('VIDEO_ANALYTICS', 'ent', 'ENT', '2024-01-01', NULL, NULL),
    ('VIDEO_ANALYTICS', 'music', 'MUSIC', '2024-01-01', NULL, NULL),
    ('VIDEO_ANALYTICS', 'tech', 'TECH', '2024-01-01', NULL, NULL),
    ('VIDEO_ANALYTICS', 'general', 'GENERAL', '2024-01-01', NULL, NULL),
    ('CRM', 'Entertainment', 'ENT', '2024-01-01', NULL, NULL),
    ('CRM', 'Music', 'MUSIC', '2024-01-01', NULL, NULL),
    ('CRM', 'Technology', 'TECH', '2024-01-01', NULL, NULL);

INSERT INTO holiday_calendar (date, holiday_name, is_day_off, season_index) VALUES
    ('2026-09-02', 'Quốc khánh', true, 1.10);

INSERT INTO province_mapping (raw_name, province_code, province_name) VALUES
    ('ha noi', 'HN', 'Hà Nội'),
    ('tp hcm', 'HCM', 'TP. Hồ Chí Minh');

INSERT INTO country_mapping (raw_name, country_code, country_name) VALUES
    ('viet nam', 'VN', 'Việt Nam');
