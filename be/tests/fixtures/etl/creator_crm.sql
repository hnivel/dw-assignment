-- S4 fixture for test_etl.py: 123 joined 1 Nov 2025 on a Silver contract, 205 is an older Gold creator, 150 is new.

INSERT INTO creator (id, creator_code, handle, display_name, gender, birth_date, province, country, joined_at, manager_email, payout_method, updated_at, is_deleted) VALUES
    (123, 'CR000123', 'an.vlog', 'Nguyễn An', 'Nữ', '1998-05-01', 'HÀ NỘI', 'Viet Nam', '2025-11-01 09:00:00', 'pm.lan@example.com', 'bank', '2025-11-01 09:00:00', 0),
    (205, 'CR000205', 'binh.comedy', 'Trần Bình', 'M', '1900-01-01', ' tp   hcm ', 'vietnam', '2025-01-10 08:00:00', 'pm.minh@example.com', 'ewallet', '2025-01-10 08:00:00', 0),
    (150, 'CR000150', 'co.toan', 'Lê Chi', 'F', '2001-03-09', 'ha noi', 'Việt Nam', '2026-01-20 10:00:00', 'pm.lan@example.com', 'bank', '2026-01-20 10:00:00', 0);

INSERT INTO contract (contract_id, creator_id, tier_name, contract_type, status, start_date, end_date, primary_category, updated_at) VALUES
    ('CT-123', 123, 'Silver', 'standard', 'ACTIVE', '2025-11-01', NULL, 'Entertainment', '2025-11-01 09:00:00'),
    ('CT-205', 205, 'Gold', 'exclusive', 'ACTIVE', '2025-01-10', NULL, 'Entertainment', '2025-01-10 08:00:00'),
    ('CT-150', 150, 'Bronze', 'standard', 'ACTIVE', '2026-01-20', NULL, 'Education', '2026-01-20 10:00:00');
