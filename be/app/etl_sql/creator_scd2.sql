-- creator_scd2.sql: creator history (SCD type 2) from the latest CRM copy (stg_crm_creator_state).
-- A change starts a new version on the Vietnam day of greatest(creator.updated_at, contract.updated_at).
-- Parameters: batch_id (String)

-- First version of a creator not seen before, from the day they joined.
INSERT INTO dim_creator
SELECT (SELECT max(creator_key) FROM dim_creator) + row_number() OVER (ORDER BY creator_id, joined_date),
       creator_id, tier, 'NEW', joined_date, toDate('2100-01-01'), true,
       crm_internal_id, handle, contract_id, contract_type, contract_status, contract_start_date, contract_end_date,
       primary_category_id, joined_at, joined_date, province_code, province_name, country_code, partner_manager,
       payout_method, is_deleted, source_changed_at, {batch_id:String}, now64(3), 1
FROM stg_crm_creator_state
WHERE creator_id NOT IN (SELECT creator_id FROM dim_creator);

-- New version from the change day; a change dated on or before the current version's start corrects that version.
INSERT INTO dim_creator
SELECT if(change_date > current_from,
          (SELECT max(creator_key) FROM dim_creator) + row_number() OVER (ORDER BY creator_id, change_date),
          current_key),
       creator_id, tier, if(greatest(change_date, current_from) < joined_date + 90, 'NEW', tier),
       greatest(change_date, current_from), toDate('2100-01-01'), true,
       crm_internal_id, handle, contract_id, contract_type, contract_status, contract_start_date, contract_end_date,
       primary_category_id, joined_at, joined_date, province_code, province_name, country_code, partner_manager,
       payout_method, is_deleted, source_changed_at, {batch_id:String}, now64(3),
       if(change_date > current_from, 1, current_version + 1)
FROM stg_crm_creator_change;

-- Close the replaced version on the change day.
INSERT INTO dim_creator
SELECT d.* REPLACE (c.change_date AS valid_to, false AS is_current,
                    {batch_id:String} AS _batch_id, now64(3) AS _ingested_at, d._version + 1 AS _version)
FROM (SELECT * FROM dim_creator FINAL WHERE is_current) AS d
INNER JOIN stg_crm_creator_change AS c ON c.current_key = d.creator_key
WHERE c.change_date > c.current_from;

-- Personal data of the creators copied in this batch.
INSERT INTO dim_creator_pii
SELECT creator_id, display_name, gender, birth_year, {batch_id:String}, now64(3), toUnixTimestamp64Milli(updated_at)
FROM stg_crm_creator
WHERE _batch_id = {batch_id:String} AND reject_rule = '';
