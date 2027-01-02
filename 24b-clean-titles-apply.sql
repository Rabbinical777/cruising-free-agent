-- 24b-clean-titles-apply.sql  (run AFTER you have looked at the step 1 list and are happy to remove those rows)
-- Only touches Potential (agent-found) listings. Verified listings are never touched.
begin;

delete from public.cr_verified_items
where confidence = 'potential'
  and ( title ~* '(conference|\ywinners?\y|awarded|alumn|graduation|congratulat|\yhosts?\y|celebrat|ceremony|webinar|workshop|\ylaunch(es|ed)\y|announc|unveil|donat|partnership with|annual report|year in review|scholarship of )'
        or length(title) > 110 );

update public.cr_verified_items set title = 'The Mandela Rhodes Scholarship'
 where title = 'The Mandela Rhodes Scholarship is a life-changing leadership journey.';
update public.bursary_opportunities set title = 'The Mandela Rhodes Scholarship'
 where title = 'The Mandela Rhodes Scholarship is a life-changing leadership journey.';

commit;
