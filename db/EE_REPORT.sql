-- EE_REPORT.sql -- what the book shows (views; only the active entries, never the cancelled ones):
--   EE_BOOK        the book: each entry with its number in its year (Α/Α), category, partner
--   EE_MONTH       income and expenses of each month
--   EE_VAT_PERIOD  the VAT of each month and quarter by rate: of the income (owed) and of the expenses (to deduct)
--   EE_VAT_DUE     the VAT to pay (or carried forward) of each month and quarter
--   EE_CATEGORY_YEAR  each category in each year (with its line of the Ε3), for the accountant
--   EE_RESULT      the result of each year: income minus expenses (net)

create or replace view ee_book as
select row_number() over (partition by extract(year from e.entry_date) order by e.entry_date, e.id) book_no,
       extract(year from e.entry_date) year, e.id, e.kind, e.entry_date, e.doc_type, e.doc_no,
       p.name partner, p.afm, c.name category, c.e3_code, e.descr, e.vat_code, e.net, e.vat, e.gross, e.paid_by,
       e.source, e.partner_id, e.category_id
from ee_entry e
join ee_category c on c.id = e.category_id
left join ee_partner p on p.id = e.partner_id
where e.status = 'A';

create or replace view ee_month as
select extract(year from entry_date) year, extract(month from entry_date) month,
       sum(case kind when 'I' then net else 0 end) income_net,
       sum(case kind when 'I' then vat else 0 end) income_vat,
       sum(case kind when 'E' then net else 0 end) expense_net,
       sum(case kind when 'E' then vat else 0 end) expense_vat,
       sum(case kind when 'I' then net else -net end) result,
       count(*) entries
from ee_entry
where status = 'A'
group by extract(year from entry_date), extract(month from entry_date);

create or replace view ee_vat_period as
select extract(year from e.entry_date) year, extract(month from e.entry_date) month,
       ceil(extract(month from e.entry_date) / 3) quarter, e.vat_code, v.rate, e.kind,
       sum(e.net) net, sum(e.vat) vat, count(*) entries
from ee_entry e
join ee_vat v on v.code = e.vat_code
where e.status = 'A'
group by extract(year from e.entry_date), extract(month from e.entry_date), e.vat_code, v.rate, e.kind;

create or replace view ee_vat_due as
select year, month, quarter,
       sum(case kind when 'I' then vat else 0 end) vat_out,
       sum(case kind when 'E' then vat else 0 end) vat_in,
       sum(case kind when 'I' then vat else -vat end) due
from ee_vat_period
group by year, month, quarter;

create or replace view ee_category_year as
select extract(year from e.entry_date) year, c.kind, c.id category_id, c.name category, c.e3_code,
       sum(e.net) net, sum(e.vat) vat, sum(e.gross) gross, count(*) entries
from ee_entry e
join ee_category c on c.id = e.category_id
where e.status = 'A'
group by extract(year from e.entry_date), c.kind, c.id, c.name, c.e3_code;

create or replace view ee_result as
select year, sum(income_net) income, sum(expense_net) expenses, sum(result) result
from ee_month
group by year;
