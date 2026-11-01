-- Relabel "opens" that were mail-security scanners, not readers: a page view or PDF click within 120 seconds of an
-- email being sent becomes a link_scan, and firms whose only "views" were scans go back from viewed to sent.
-- Safe to run more than once; it touches outreach tracking only.
begin;

update outreach_events e
set kind = 'link_scan',
    meta = e.meta || jsonb_build_object('link', case when e.kind = 'pdf_download' then 'pdf' else 'page' end, 'reclassified', true)
from outreach_messages m
where m.prospect_id = e.prospect_id
  and m.status = 'sent'
  and e.kind in ('page_view', 'pdf_download')
  and e.at >= m.sent_at
  and e.at < m.sent_at + interval '120 seconds';

update prospects p
set status = 'sent'
where p.status = 'viewed'
  and not exists (select 1 from outreach_events e where e.prospect_id = p.id and e.kind = 'page_view');

commit;

select status, count(*) from prospects where channel = 'email' group by 1 order by 1;
select kind, count(*) from outreach_events group by 1 order by 1;
