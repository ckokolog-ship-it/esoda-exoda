-- UNINSTALL.sql -- ALL the book removed (its entries too), as its owner EE:
--
--   sqlplus ee/<password>@FREEPDB1 @UNINSTALL.sql
--
-- Not to be undone: a backup first. The user EE stays (drop user ee cascade, as SYSTEM, for it too).
set feedback off
whenever sqlerror continue
drop view ee_bank_move_v;
drop view ee_result;
drop view ee_category_year;
drop view ee_vat_due;
drop view ee_vat_period;
drop view ee_month;
drop view ee_book;
drop package ee_core;
drop package ee_auth;
drop package ee_link;
drop table ee_bank_move purge;
drop table ee_bank_account purge;
drop table ee_link_run purge;
drop table ee_session purge;
drop table ee_user purge;
drop table ee_entry purge;
drop table ee_period purge;
drop table ee_partner purge;
drop table ee_category purge;
drop table ee_doc_type purge;
drop table ee_vat purge;
drop table ee_setting purge;
prompt == EE UNINSTALL OK
exit
