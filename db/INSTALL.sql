-- INSTALL.sql -- the database of the book of income and expenses, as its owner (EE), from this folder:
--
--   sqlplus ee/<password>@FREEPDB1 @INSTALL.sql            (the tables, the VAT, the categories)
--   sqlplus ee/<password>@FREEPDB1 @INSTALL.sql demo       (and the demo rows: partners "(lab)", entries)
--
-- The files are UTF-8 (Greek): before sqlplus, NLS_LANG=GREEK_GREECE.AL32UTF8 (Linux: export, Windows: set);
-- if not, the check below stops before anything is written. A second run is safe: what exists stays.
-- The user EE: CREATE_USER.sql, as SYSTEM. UNINSTALL.sql removes everything.
set define on
set verify off
set feedback off
whenever sqlerror exit failure rollback
alter session set ddl_lock_timeout = 60;
alter session set nls_length_semantics = char;

set termout off
column 1 new_value 1
select '' "1" from dual where rownum = 0;
column demo_file new_value demo_file noprint
select case when lower('&1') = 'demo' then 'EE_DEMO.sql' else 'EE_NODEMO.sql' end demo_file from dual;
set termout on
set define off

prompt == the client reads UTF-8
declare
  w varchar2(20 char) := 'Ωμέγα';
begin
  if length(w) <> 5 then
    raise_application_error(-20001, 'the files are UTF-8: set NLS_LANG=GREEK_GREECE.AL32UTF8 and run again');
  end if;
end;
/
prompt == the tables
@EE_TABLES.sql
prompt == the VAT, the kinds of documents, the categories
@EE_BASE.sql
prompt == the packages EE_CORE (the rules), EE_AUTH (the users and their sessions), EE_LINK (the other systems)
prompt == and the views of the reports
@EE_CORE.sql
@EE_AUTH.sql
@EE_REPORT.sql
@EE_LINK.sql
set define on
prompt == &demo_file
@&demo_file
set define off

prompt == the objects
declare
  n number;
begin
  select count(*) into n from user_objects where status <> 'VALID';
  if n > 0 then
    for o in (select object_type, object_name from user_objects where status <> 'VALID') loop
      dbms_output.put_line('   not valid: ' || o.object_type || ' ' || o.object_name);
    end loop;
    raise_application_error(-20002, n || ' objects not valid (show errors)');
  end if;
end;
/
prompt == EE INSTALL OK
exit
