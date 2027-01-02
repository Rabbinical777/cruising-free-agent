-- 25-fix-three-titles.sql  (run once in the Supabase SQL Editor)
-- Three real bursaries the agent found with marketing headlines as titles. Gives them proper names.
begin;
update public.cr_verified_items set title = 'Pyrotec Bursary'
  where official_url = 'https://pyrotec.co.za/bursary/';
update public.bursary_opportunities set title = 'Pyrotec Bursary'
  where official_url = 'https://pyrotec.co.za/bursary/';

update public.cr_verified_items set title = 'SANZAF SEED Bursary 2027'
  where official_url = 'https://seed.sanzaf.org.za/';
update public.bursary_opportunities set title = 'SANZAF SEED Bursary 2027'
  where official_url = 'https://seed.sanzaf.org.za/';

update public.cr_verified_items set title = 'Musina Municipality Mayoral Bursary 2027'
  where official_url = 'https://www.musina.gov.za/unlock-your-future-apply-for-the-2027-mayoral-bursary-today/';
update public.bursary_opportunities set title = 'Musina Municipality Mayoral Bursary 2027'
  where official_url = 'https://www.musina.gov.za/unlock-your-future-apply-for-the-2027-mayoral-bursary-today/';
commit;
