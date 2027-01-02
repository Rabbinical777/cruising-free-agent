-- 24-clean-titles.sql  (run in the Supabase SQL Editor)
-- Step 1 is READ-ONLY: it lists agent listings that look like news lines or sentences. Look at the result first.
-- Step 2 removes the news-style Potential listings from what students see. The listing stays in the
-- agent's records, so the agent does not add it again. Step 3 fixes the Mandela Rhodes title.

-- STEP 1: preview (safe)
select kind, title, official_url
from public.cr_verified_items
where confidence = 'potential'
  and ( title ~* '(conference|\ywinners?\y|awarded|alumn|graduation|congratulat|\yhosts?\y|celebrat|ceremony|webinar|workshop|\ylaunch(es|ed)\y|announc|unveil|donat|partnership with|annual report|year in review|scholarship of )'
        or length(title) > 110 or title ~ '[.!]$' )
order by title;
