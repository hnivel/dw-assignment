-- S4 fixture for test_warehouse_checks.py. 1 is the Tier-1 creator of the worked example, 2 is promoted Bronze to
-- Gold on 15 Sep, 3 Silver to Gold on 15 Feb (slide 22), 4 has two audit revisions recorded at the same time,
-- 5 joined on 10 Aug 2026 (NEW), 150 is suspended on 10 Sep.

INSERT INTO creator (id, creator_code, handle, display_name, gender, birth_date, province, country, joined_at, manager_email, payout_method, updated_at, is_deleted) VALUES
    (1, 'CR000001', 'mot.vlog', 'Creator Một', 'F', '1995-01-01', 'ha noi', 'viet nam', '2025-01-10 09:00:00', 'pm.lan@example.com', 'bank', '2025-01-10 09:00:00', 0),
    (2, 'CR000002', 'hai.music', 'Creator Hai', 'M', '1990-01-01', 'tp hcm', 'viet nam', '2025-03-01 09:00:00', 'pm.lan@example.com', 'bank', '2025-03-01 09:00:00', 0),
    (3, 'CR000003', 'ba.fun', 'Creator Ba', 'F', '1999-01-01', 'ha noi', 'viet nam', '2025-06-01 09:00:00', 'pm.minh@example.com', 'ewallet', '2025-06-01 09:00:00', 0),
    (4, 'CR000004', 'bon.tech', 'Creator Bốn', 'M', '1992-01-01', 'tp hcm', 'viet nam', '2025-04-01 09:00:00', 'pm.minh@example.com', 'bank', '2025-04-01 09:00:00', 0),
    (5, 'CR000005', 'nam.new', 'Creator Năm', 'F', '2003-01-01', 'ha noi', 'viet nam', '2026-08-10 09:00:00', 'pm.lan@example.com', 'bank', '2026-08-10 09:00:00', 0),
    (150, 'CR000150', 'tram.fake', 'Creator Trăm', 'M', '1900-01-01', 'tp hcm', 'viet nam', '2025-02-01 09:00:00', 'pm.minh@example.com', 'bank', '2025-02-01 09:00:00', 0);

INSERT INTO contract (contract_id, creator_id, tier_name, contract_type, status, start_date, end_date, primary_category, updated_at) VALUES
    ('CT-1', 1, 'Gold', 'exclusive', 'ACTIVE', '2025-01-10', NULL, 'Entertainment', '2025-01-10 09:00:00'),
    ('CT-2', 2, 'Bronze', 'standard', 'ACTIVE', '2025-03-01', NULL, 'Music', '2025-03-01 09:00:00'),
    ('CT-3', 3, 'Silver', 'standard', 'ACTIVE', '2025-06-01', NULL, 'Entertainment', '2025-06-01 09:00:00'),
    ('CT-4', 4, 'Silver', 'standard', 'ACTIVE', '2025-04-01', NULL, 'Technology', '2025-04-01 09:00:00'),
    ('CT-5', 5, 'Bronze', 'standard', 'ACTIVE', '2026-08-10', NULL, 'Entertainment', '2026-08-10 09:00:00'),
    ('CT-150', 150, 'Bronze', 'standard', 'ACTIVE', '2025-02-01', NULL, 'Entertainment', '2025-02-01 09:00:00');
